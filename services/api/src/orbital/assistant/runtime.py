"""The agent loop: Claude on the Messages API, tools over the MCP bridge.

One user message is one *turn*. A turn sends the conversation to Claude,
streams the answer, runs the tools Claude asks for and sends their results
back, until Claude answers without a tool call (docs/adr/0005). Each request:

- ``claude-opus-5-5`` with adaptive thinking (it cannot be turned off on this
  model) and an explicit effort;
- streamed, with every tool input streamed as generated
  (``eager_input_streaming``). The API then does not validate tool inputs, so
  the loop re-parses each input strictly and the bridge validates it;
- the same tools (sorted) and the same frozen system prompt, with automatic
  prompt caching on the growing history;
- server-side refusal fallbacks (``fallbacks: "default"``).

The history is append-only. A turn that fails (refusal, API error, too many
tool rounds, cancellation) is removed as a whole, so the next turn starts from
the last good state; earlier turns are never edited.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

import anthropic
from anthropic import AsyncAnthropic

from orbital.assistant.bridge import ToolCatalog, ToolOutcome, compact_json
from orbital.assistant.prompts import SYSTEM_PROMPT
from orbital.assistant.sessions import Session, SessionStore
from orbital.assistant.settings import (
    BETAS,
    AssistantSettings,
    price_for,
    worst_case_request_usd,
)

logger = logging.getLogger(__name__)

#: Blocks of a declined attempt that must not be echoed back after a fallback.
_DECLINED_ATTEMPT_TYPES: Final = frozenset(
    {"thinking", "redacted_thinking", "tool_use", "server_tool_use"}
)
#: Fields the SDK adds to response blocks that are not part of the request shape.
_SDK_ONLY_FIELDS: Final = frozenset({"parsed_output"})


@dataclass(frozen=True)
class Event:
    """A server-sent event for the browser."""

    name: str
    data: dict[str, Any]

    def sse(self) -> str:
        return f"event: {self.name}\ndata: {compact_json(self.data)}\n\n"


class TurnError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cost_usd: float = 0.0
    requests: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_creation_input_tokens": self.cache_creation_input_tokens,
            "cache_read_input_tokens": self.cache_read_input_tokens,
            "requests": self.requests,
            "estimated_cost_usd": round(self.cost_usd, 5),
        }


def _tokens(entry: Any, name: str) -> int:
    value = getattr(entry, name, None)
    return int(value) if isinstance(value, int) else 0


def estimate_cost(usage: Any, model: str) -> float:
    """Estimated USD for one response, counting every attempt of a fallback chain."""
    entries: Sequence[Any] = getattr(usage, "iterations", None) or [usage]
    total = 0.0
    for entry in entries:
        price_in, price_out, price_write, price_read = price_for(
            getattr(entry, "model", None) or model
        )
        total += (
            _tokens(entry, "input_tokens") * price_in
            + _tokens(entry, "output_tokens") * price_out
            + _tokens(entry, "cache_creation_input_tokens") * price_write
            + _tokens(entry, "cache_read_input_tokens") * price_read
        ) / 1e6
    return total


def fallback_used(usage: Any) -> bool:
    return any(
        getattr(entry, "type", None) == "fallback_message"
        for entry in getattr(usage, "iterations", None) or []
    )


def _last_fallback(content: Sequence[Any]) -> int:
    """Index of the last ``fallback`` block, or -1."""
    indices = [i for i, block in enumerate(content) if block.type == "fallback"]
    return indices[-1] if indices else -1


def history_blocks(content: Sequence[Any]) -> list[dict[str, Any]]:
    """The assistant turn as request dicts, for an append-only history.

    After a fallback mid-output, the declined attempt's thinking and tool-use
    blocks before the last ``fallback`` block are dropped; the ``fallback``
    block itself stays where it was, and text before it is kept (the API
    passed it to the fallback model as context).
    """
    boundary = _last_fallback(content)
    blocks = []
    for index, block in enumerate(content):
        if index < boundary and block.type in _DECLINED_ATTEMPT_TYPES:
            continue
        dumped = block.model_dump(mode="json", by_alias=True, exclude_none=True)
        blocks.append({k: v for k, v in dumped.items() if k not in _SDK_ONLY_FIELDS})
    return blocks


class _InvalidInput:
    """Marker for a tool input that is not strict JSON."""


INVALID_INPUT: Final = _InvalidInput()


def strict_input(raw: str | None, parsed: Any) -> Any:
    """The tool input, parsed strictly from the streamed JSON fragments.

    With eager input streaming the SDK's tolerant parser can return a partial
    object for malformed JSON; only a strict parse of the raw text is trusted.
    A tool without inputs may stream no fragments at all.
    """
    if raw is None or raw.strip() == "":
        return parsed if parsed == {} else INVALID_INPUT
    try:
        return json.loads(raw)
    except ValueError:
        return INVALID_INPUT


MISSING_CREDENTIALS: Final = (
    "No Anthropic credentials were found on the server: set ANTHROPIC_API_KEY, or sign in "
    "with `ant auth login`, and restart it."
)


def missing_credentials(error: BaseException) -> bool:
    """The SDK found no usable credential.

    With none at all it raises a plain ``TypeError`` before sending; a sign-in
    profile that is missing or unreadable raises ``CredentialsError``.
    """
    if isinstance(error, anthropic.CredentialsError):
        return True
    return isinstance(error, TypeError) and "Could not resolve authentication method" in str(error)


def api_error(error: anthropic.APIError) -> TurnError:
    if isinstance(error, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return TurnError("not_configured", "The server's Anthropic credentials were rejected.")
    if isinstance(error, anthropic.RateLimitError):
        return TurnError("upstream_rate_limited", "Claude is rate-limited; try again in a minute.")
    if isinstance(error, anthropic.BadRequestError):
        return TurnError("bad_request", "Claude could not process this request.")
    if isinstance(error, anthropic.APIConnectionError):
        return TurnError("unavailable", "ORBITAL could not reach Claude; try again shortly.")
    if isinstance(error, anthropic.APIStatusError) and error.status_code >= 500:
        return TurnError("unavailable", "Claude is overloaded or unavailable; try again shortly.")
    return TurnError("upstream_error", "Claude returned an unexpected error.")


@dataclass
class _Turn:
    session: Session
    snapshot: int
    previous_view: str | None
    usage: Usage = field(default_factory=Usage)
    fallback: bool = False
    committed: bool = False


class ClaudeRuntime:
    """Runs turns. Implements the ``AgentRuntime`` role of docs/adr/0001."""

    def __init__(
        self,
        client: AsyncAnthropic,
        catalog: ToolCatalog,
        store: SessionStore,
        settings: AssistantSettings,
    ) -> None:
        self._client = client
        self._catalog = catalog
        self._store = store
        self._settings = settings
        # Built once: byte-identical in every request (the cached prefix).
        self._tools = catalog.definitions()
        self._system = [{"type": "text", "text": SYSTEM_PROMPT}]

    def request_params(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        s = self._settings
        return {
            "model": s.model,
            "max_tokens": s.max_tokens,
            "system": self._system,
            "tools": self._tools,
            "messages": messages,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": s.effort},
            # Automatic breakpoint on the last cacheable block: each request
            # reads the whole earlier conversation from the cache.
            "cache_control": {"type": "ephemeral"},
            "betas": list(BETAS),
            "fallbacks": "default",
        }

    async def run_turn(
        self, session: Session, text: str, view_text: str | None
    ) -> AsyncIterator[Event]:
        """Stream one turn's events; the history changes only if the turn succeeds."""
        turn = _Turn(session, len(session.messages), session.last_view)
        try:
            session.messages.append({"role": "user", "content": [{"type": "text", "text": text}]})
            if view_text is not None and view_text != session.last_view:
                session.messages.append({"role": "system", "content": view_text})
                session.last_view = view_text
            async with self._catalog.connect(timeout_s=self._settings.tool_timeout_s) as bridge:
                async for event in self._rounds(turn, bridge):
                    yield event
        except TurnError as error:
            yield Event("error", {"code": error.code, "message": error.message})
        except anthropic.APIError as error:
            logger.warning("Claude API error: %s", error)
            failure = api_error(error)
            yield Event("error", {"code": failure.code, "message": failure.message})
        except Exception as error:
            if missing_credentials(error):
                logger.error("no Anthropic credentials: %s", error)
                yield Event("error", {"code": "not_configured", "message": MISSING_CREDENTIALS})
            else:
                logger.exception("assistant turn failed")
                yield Event("error", {"code": "internal_error", "message": "The assistant failed."})
        finally:
            if not turn.committed:
                del session.messages[turn.snapshot :]
                session.last_view = turn.previous_view

    async def _rounds(self, turn: _Turn, bridge: Any) -> AsyncIterator[Event]:
        session = turn.session
        for round_number in range(1, self._settings.max_rounds + 1):
            raw_inputs: dict[int, str] = {}
            params = self.request_params(session.messages)
            prompt_chars = len(
                compact_json(
                    {
                        "system": params["system"],
                        "tools": params["tools"],
                        "messages": params["messages"],
                    }
                )
            )
            reservation = worst_case_request_usd(self._settings, prompt_chars)
            if not self._store.reserve(session, reservation):
                raise TurnError(
                    "budget_exhausted",
                    "The assistant's budget does not cover another request.",
                )
            settled = False
            try:
                async with self._client.beta.messages.stream(**params) as stream:
                    async for event in stream:
                        if event.type == "text" and event.text:
                            yield Event("text", {"delta": event.text})
                        elif (
                            event.type == "content_block_delta"
                            and event.delta.type == "input_json_delta"
                        ):
                            raw_inputs[event.index] = (
                                raw_inputs.get(event.index, "") + event.delta.partial_json
                            )
                    final = await stream.get_final_message()
                cost = estimate_cost(final.usage, final.model)
                self._store.settle(session, reservation, cost)
                settled = True
            except ValueError as error:
                # Tool-input JSON the SDK could not parse at all.
                raise TurnError(
                    "malformed_tool_input", "Claude sent a malformed tool call; ask again."
                ) from error
            finally:
                if not settled:
                    self._store.release(session, reservation)

            self._account(turn, final, round_number)
            if final.stop_reason == "refusal":
                raise TurnError(
                    "refusal", "Claude declined to answer this. Try rephrasing the question."
                )
            boundary = _last_fallback(final.content)
            tool_uses = [
                (index, block)
                for index, block in enumerate(final.content)
                if block.type == "tool_use" and index > boundary
            ]
            if final.stop_reason == "max_tokens" and tool_uses:
                raise TurnError("cut_off", "Claude's answer was cut off; ask a narrower question.")

            session.messages.append({"role": "assistant", "content": history_blocks(final.content)})
            if final.stop_reason == "pause_turn":
                continue
            if final.stop_reason != "tool_use" or not tool_uses:
                turn.committed = True
                yield Event(
                    "done",
                    {
                        "stop_reason": final.stop_reason,
                        "truncated": final.stop_reason == "max_tokens",
                        "model": final.model,
                        "fallback": turn.fallback,
                        "rounds": round_number,
                        "usage": turn.usage.as_dict(),
                    },
                )
                return

            results = []
            for index, block in tool_uses:
                arguments = strict_input(raw_inputs.get(index), block.input)
                shown = block.input if arguments is INVALID_INPUT else arguments
                yield Event("tool_call", {"id": block.id, "name": block.name, "arguments": shown})
                if arguments is INVALID_INPUT:
                    outcome = ToolOutcome(
                        tool=block.name,
                        server="none",
                        arguments=shown,
                        ok=False,
                        content="invalid_json: the tool input was not valid JSON; send the "
                        "call again with a complete JSON object.",
                    )
                else:
                    outcome = await bridge.call(block.name, arguments)
                yield Event("tool_result", self._trace(block.id, outcome))
                if outcome.scene is not None:
                    yield Event(
                        "scene", {"id": block.id, "tool": block.name, "directive": outcome.scene}
                    )
                result: dict[str, Any] = {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": outcome.content,
                }
                if not outcome.ok:
                    result["is_error"] = True
                results.append(result)
            session.messages.append({"role": "user", "content": results})

        raise TurnError(
            "too_many_rounds",
            f"Claude needed more than {self._settings.max_rounds} tool rounds; "
            "try splitting the question.",
        )

    def _account(self, turn: _Turn, final: Any, round_number: int) -> None:
        usage, u = final.usage, turn.usage
        cost = estimate_cost(usage, final.model)
        u.input_tokens += _tokens(usage, "input_tokens")
        u.output_tokens += _tokens(usage, "output_tokens")
        u.cache_creation_input_tokens += _tokens(usage, "cache_creation_input_tokens")
        u.cache_read_input_tokens += _tokens(usage, "cache_read_input_tokens")
        u.cost_usd += cost
        u.requests += 1
        turn.fallback = turn.fallback or fallback_used(usage)
        turn.session.context_tokens = (
            _tokens(usage, "input_tokens")
            + _tokens(usage, "cache_creation_input_tokens")
            + _tokens(usage, "cache_read_input_tokens")
        )
        logger.info(
            "assistant request: round=%d model=%s stop=%s input=%d cache_read=%d "
            "cache_write=%d output=%d cost=$%.4f",
            round_number,
            final.model,
            final.stop_reason,
            _tokens(usage, "input_tokens"),
            _tokens(usage, "cache_read_input_tokens"),
            _tokens(usage, "cache_creation_input_tokens"),
            _tokens(usage, "output_tokens"),
            cost,
        )

    @staticmethod
    def _trace(tool_use_id: str, outcome: ToolOutcome) -> dict[str, Any]:
        trace: dict[str, Any] = {
            "id": tool_use_id,
            "name": outcome.tool,
            "server": outcome.server,
            "ok": outcome.ok,
            "duration_ms": round(outcome.duration_ms, 1),
        }
        if outcome.ok:
            trace["result"] = outcome.data
        else:
            trace["error"] = outcome.content
        return trace
