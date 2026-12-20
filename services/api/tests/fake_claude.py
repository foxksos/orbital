"""A scripted Claude: the real Anthropic SDK client over a mock HTTP transport.

Each scripted ``Reply`` becomes one Messages API streaming response (SSE), so
the assistant's loop runs through the real SDK stream parser. Requests are
recorded for assertions about what the loop sends.
"""

from __future__ import annotations

import asyncio
import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import anthropic
import httpx2

DEFAULT_USAGE = {
    "input_tokens": 120,
    "output_tokens": 0,
    "cache_creation_input_tokens": 0,
    "cache_read_input_tokens": 4_000,
}


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value}


def thinking(value: str = "") -> dict[str, Any]:
    return {"type": "thinking", "thinking": value, "signature": "sig-" + str(len(value))}


def tool_use(
    tool_id: str, name: str, arguments: dict[str, Any], raw: str | None = None
) -> dict[str, Any]:
    """``raw`` overrides the streamed JSON text (to send malformed input)."""
    return {"type": "tool_use", "id": tool_id, "name": name, "input": arguments, "raw": raw}


def fallback(source: str = "claude-opus-5-5", target: str = "claude-opus-5") -> dict[str, Any]:
    return {
        "type": "fallback",
        "from": {"model": source},
        "to": {"model": target},
        "trigger": {"type": "refusal", "category": "cyber"},
    }


@dataclass
class Reply:
    blocks: list[dict[str, Any]] = field(default_factory=list)
    stop_reason: str = "end_turn"
    output_tokens: int = 40
    usage: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_USAGE))
    model: str = "claude-opus-5-5"
    #: Extra usage fields for ``message_delta`` (for example ``iterations``).
    final_usage: dict[str, Any] = field(default_factory=dict)
    #: An HTTP error instead of a stream: (status, error type).
    error: tuple[int, str] | None = None
    #: Seconds to wait before answering (keep-alive tests).
    delay_s: float = 0.0


def _chunks(value: str) -> list[str]:
    middle = max(1, len(value) // 2)
    return [part for part in (value[:middle], value[middle:]) if part]


def _events(reply: Reply) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_fake",
                "type": "message",
                "role": "assistant",
                "model": reply.model,
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {**reply.usage, "output_tokens": 1},
            },
        }
    ]
    for index, block in enumerate(reply.blocks):
        kind = block["type"]
        if kind == "text":
            start = {"type": "text", "text": ""}
            deltas = [{"type": "text_delta", "text": c} for c in _chunks(block["text"])]
        elif kind == "thinking":
            start = {"type": "thinking", "thinking": "", "signature": ""}
            deltas = [{"type": "thinking_delta", "thinking": c} for c in _chunks(block["thinking"])]
            deltas.append({"type": "signature_delta", "signature": block["signature"]})
        elif kind == "tool_use":
            start = {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}
            raw = block["raw"] if block["raw"] is not None else json.dumps(block["input"])
            deltas = [{"type": "input_json_delta", "partial_json": c} for c in _chunks(raw)]
        else:
            start, deltas = block, []
        events.append({"type": "content_block_start", "index": index, "content_block": start})
        events.extend({"type": "content_block_delta", "index": index, "delta": d} for d in deltas)
        events.append({"type": "content_block_stop", "index": index})
    events.append(
        {
            "type": "message_delta",
            "delta": {"stop_reason": reply.stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": reply.output_tokens, **reply.final_usage},
        }
    )
    events.append({"type": "message_stop"})
    return events


class FakeClaude:
    def __init__(
        self,
        *replies: Reply,
        repeat_last: bool = False,
        model_lookup_error: tuple[int, str] | None = None,
    ) -> None:
        self._replies = deque(replies)
        self._repeat_last = repeat_last
        self._model_lookup_error = model_lookup_error
        #: Messages API request bodies, in order.
        self.requests: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []
        #: Model ids looked up through the (free) Models API.
        self.model_lookups: list[str] = []

    def add(self, *replies: Reply) -> None:
        self._replies.extend(replies)

    def client(self) -> anthropic.AsyncAnthropic:
        return anthropic.AsyncAnthropic(
            api_key="test-key",
            base_url="http://claude.test",
            max_retries=0,
            http_client=anthropic.DefaultAsyncHttpxClient(
                transport=httpx2.MockTransport(self._handle)
            ),
        )

    async def _handle(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET" and request.url.path.startswith("/v1/models/"):
            model_id = request.url.path.rsplit("/", 1)[-1]
            self.model_lookups.append(model_id)
            if self._model_lookup_error is not None:
                status, kind = self._model_lookup_error
                return httpx2.Response(
                    status, json={"type": "error", "error": {"type": kind, "message": "scripted"}}
                )
            return httpx2.Response(
                200,
                json={
                    "type": "model",
                    "id": model_id,
                    "display_name": "Scripted model",
                    "created_at": "2026-11-01T00:00:00Z",
                    "lifecycle": "active",
                },
            )
        self.requests.append(json.loads(request.content))
        self.headers.append(dict(request.headers))
        if not self._replies:
            raise AssertionError("FakeClaude: no reply scripted for this request")
        reply = self._replies[0] if self._repeat_last and len(self._replies) == 1 else None
        reply = reply or self._replies.popleft()
        if reply.delay_s:
            await asyncio.sleep(reply.delay_s)
        if reply.error is not None:
            status, kind = reply.error
            return httpx2.Response(
                status, json={"type": "error", "error": {"type": kind, "message": "scripted"}}
            )
        body = "".join(
            f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in _events(reply)
        )
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, content=body.encode()
        )


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    """``(event, data)`` pairs of a Server-Sent Events body; comments are skipped."""
    events = []
    for chunk in body.split("\n\n"):
        lines = [line for line in chunk.splitlines() if line and not line.startswith(":")]
        if not lines:
            continue
        name = next(line[7:] for line in lines if line.startswith("event: "))
        data = "".join(line[6:] for line in lines if line.startswith("data: "))
        events.append((name, json.loads(data)))
    return events
