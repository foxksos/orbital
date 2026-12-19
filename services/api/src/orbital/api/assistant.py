"""Assistant endpoints: status, and messages answered as a Server-Sent Events stream.

Each message is admitted (session, rate and budget checks) before the stream
starts, so refusals are ordinary HTTP errors in the API's error format. Once
admitted, the response is ``text/event-stream`` with these events:

========== ===================================================================
session    ``{session_id}``: always first; send it back with the next message
text       ``{delta}``: answer text as it is generated
tool_call  ``{id, name, arguments}``: a tool Claude called
tool_result ``{id, name, server, ok, duration_ms, result | error}``
scene      ``{id, tool, directive}``: a scenario the user can open in the 3D view
done       ``{stop_reason, truncated, model, fallback, rounds, usage}``: success
error      ``{code, message}``: the turn failed and was not kept
========== ===================================================================

Comment lines (``: keep-alive``) keep idle connections open while Claude thinks.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from orbital.assistant.runtime import Event
from orbital.assistant.service import AssistantService
from orbital.assistant.sessions import Session
from orbital.assistant.view import ViewContext, describe

router = APIRouter(prefix="/v1/assistant", tags=["assistant"])


class AssistantLimits(BaseModel):
    max_message_chars: int
    max_turns_per_session: int
    rate_limit_messages: int
    rate_window_s: float


class AssistantStatus(BaseModel):
    """Whether the assistant can answer, and the limits a client should respect."""

    available: bool
    reason: str | None = Field(description="Why the assistant is unavailable, if it is.")
    model: str
    prompt_version: str
    tools: list[str] = Field(description="Tools Claude may call, sorted by name.")
    limits: AssistantLimits


class AssistantMessage(BaseModel):
    """One user message. Omit ``session_id`` to start a conversation."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(
        default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"
    )
    message: str = Field(min_length=1, max_length=20_000)
    view: ViewContext | None = Field(
        default=None, description="What the user is looking at, for questions about it."
    )


class ProblemDetail(BaseModel):
    type: str
    loc: list[str | int]
    msg: str


class Problem(BaseModel):
    detail: list[ProblemDetail]


def _service(request: Request) -> AssistantService:
    service: AssistantService = request.app.state.assistant
    return service


def _problem(
    status_code: int, code: str, message: str, retry_after_s: int | None = None
) -> JSONResponse:
    headers = {"Retry-After": str(retry_after_s)} if retry_after_s else None
    body = {"detail": [{"type": code, "loc": [], "msg": message}]}
    return JSONResponse(status_code=status_code, content=body, headers=headers)


@router.get(
    "/status",
    operation_id="getAssistantStatus",
    summary="Assistant availability and limits",
    response_model=AssistantStatus,
)
def get_status(request: Request) -> dict[str, Any]:
    return _service(request).status()


_STREAM_DOC: dict[int | str, dict[str, Any]] = {
    status.HTTP_200_OK: {
        "description": "Server-Sent Events: session, text, tool_call, tool_result, scene, "
        "done, error (see the module documentation).",
        "content": {"text/event-stream": {"schema": {"type": "string"}}},
    },
    status.HTTP_404_NOT_FOUND: {"model": Problem, "description": "The session expired."},
    status.HTTP_409_CONFLICT: {"model": Problem, "description": "A turn is still running."},
    status.HTTP_429_TOO_MANY_REQUESTS: {
        "model": Problem,
        "description": "Rate, message or budget limit of this conversation.",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": Problem,
        "description": "The assistant is unavailable, busy or out of daily budget.",
    },
}


@router.post(
    "/messages",
    operation_id="postAssistantMessage",
    summary="Ask the assistant (streamed answer)",
    response_class=StreamingResponse,
    responses=_STREAM_DOC,
)
async def post_message(body: AssistantMessage, request: Request) -> Response:
    service = _service(request)
    if service.runtime is None:
        return _problem(503, "assistant_unavailable", service.unavailable_reason or "Unavailable.")
    text = body.message.strip()
    limit = service.settings.max_message_chars
    if not text:
        return _problem(422, "empty_message", "The message is empty.")
    if len(text) > limit:
        return _problem(422, "message_too_long", f"Messages are limited to {limit:,} characters.")
    if body.session_id is None:
        session = service.store.create()
    else:
        found = service.store.get(body.session_id)
        if found is None:
            return _problem(404, "session_expired", "This conversation expired; start a new one.")
        session = found
    refusal = service.store.admit(session)
    if refusal is not None:
        return _problem(refusal.status, refusal.code, refusal.message, refusal.retry_after_s)
    view_text = describe(body.view) if body.view is not None else None
    return StreamingResponse(
        _events(service, session, text, view_text),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


async def _events(
    service: AssistantService, session: Session, text: str, view_text: str | None
) -> AsyncIterator[str]:
    """Run the turn in its own task and relay its events, with keep-alives.

    If the client goes away, the task is cancelled and the turn is dropped
    from the history (``ClaudeRuntime.run_turn``).
    """
    runtime = service.runtime
    assert runtime is not None
    settings = service.settings
    queue: asyncio.Queue[Event | None] = asyncio.Queue()

    async def produce() -> None:
        try:
            async with asyncio.timeout(settings.turn_timeout_s):
                async for event in runtime.run_turn(session, text, view_text):
                    await queue.put(event)
        except TimeoutError:
            await queue.put(
                Event("error", {"code": "timeout", "message": "The answer took too long."})
            )
        finally:
            service.store.finish(session)
            queue.put_nowait(None)

    task = asyncio.create_task(produce())
    try:
        yield Event("session", {"session_id": session.id}).sse()
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=settings.heartbeat_s)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if event is None:
                break
            yield event.sse()
    finally:
        if not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
