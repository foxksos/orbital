"""The MCP bridge: Claude's tools, served by MCP servers in this process.

ORBITAL's assistant reaches its calculation tools over MCP (docs/ARCHITECTURE.md
§4). The bridge is the one place that decides what Claude may call and what it
sees back:

- **Allowlist.** Each server exposes only the tools named for it; a missing
  one fails at startup rather than in a conversation.
- **Stable definitions.** Tools are sorted by name and built once, so the
  tool block at the front of every request is byte-identical and stays in
  the prompt cache.
- **Strict arguments.** An adapter can replace an upstream tool's loose
  schema with a strict model, which also checks Claude's arguments before
  the call (streamed tool inputs are not validated by the API).
- **Honest errors.** aerospace-mcp reports failures as successful results
  with text such as ``"Error: unknown unit"``. Every result must be JSON; any
  other text, an ``"error"`` key or an MCP error becomes ``is_error``.
- **Bounds.** Each call has a timeout and a result-size cap.
- **Trace.** Every call returns a ``ToolOutcome`` with its arguments, result
  and duration, which the assistant streams to the UI.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Final

from fastmcp import Client, FastMCP
from mcp.types import TextContent
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

#: A result longer than this is not sent to Claude (it would crowd the context).
MAX_RESULT_CHARS: Final = 24_000
DEFAULT_TIMEOUT_S: Final = 10.0

_PYDANTIC_URL = re.compile(r"^\s*For further information visit .*$", re.MULTILINE)


class BridgeConfigError(RuntimeError):
    """The servers do not offer what the bridge is configured to expose."""


@dataclass(frozen=True)
class ToolAdapter:
    """A stricter face for an upstream tool; each part is optional.

    ``arguments`` is the schema Claude sees and the model its arguments must
    pass; ``to_upstream`` turns the validated model into the upstream tool's
    arguments; ``description`` replaces the upstream description; ``result``
    reshapes the upstream result (units, field names, float noise).
    """

    arguments: type[BaseModel] | None = None
    to_upstream: Callable[[Any], dict[str, Any]] | None = None
    description: str | None = None
    result: Callable[[Any], Any] | None = None


@dataclass(frozen=True)
class ServerSpec:
    name: str
    server: FastMCP
    allowlist: frozenset[str]
    adapters: Mapping[str, ToolAdapter] = field(default_factory=dict)
    #: Tools whose results carry a ``scene`` directive for the 3D view.
    scene_tools: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ExposedTool:
    name: str
    server: str
    description: str
    input_schema: dict[str, Any]
    scene: bool
    adapter: ToolAdapter | None

    def definition(self) -> dict[str, Any]:
        """The Claude tool definition. Inputs stream as generated; the bridge
        validates them (see ``Bridge.call``)."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "eager_input_streaming": True,
        }


@dataclass(frozen=True)
class ToolOutcome:
    """One tool call, as Claude and the trace see it."""

    tool: str
    server: str
    arguments: Any
    ok: bool
    #: The text Claude receives: compact JSON on success, a message on error.
    content: str
    #: The parsed result on success.
    data: Any = None
    #: A scene directive (scene tools only).
    scene: dict[str, Any] | None = None
    duration_ms: float = 0.0


def _without_titles(schema: Any) -> Any:
    """Pydantic's generated titles ("Position Km") add tokens and no meaning."""
    if isinstance(schema, dict):
        return {k: _without_titles(v) for k, v in schema.items() if k != "title"}
    if isinstance(schema, list):
        return [_without_titles(v) for v in schema]
    return schema


def compact_json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _clean_error(text: str) -> str:
    """Error text for Claude: no documentation links, bounded length."""
    cleaned = _PYDANTIC_URL.sub("", text).strip()
    cleaned = re.sub(r"\n{2,}", "\n", cleaned)
    return cleaned[:2_000] or "The tool failed without a message."


def _validation_message(error: ValidationError) -> str:
    parts = []
    for item in error.errors(include_url=False):
        where = ".".join(str(p) for p in item["loc"]) or "arguments"
        parts.append(f"{where}: {item['msg']}")
    return "invalid_arguments: " + "; ".join(parts)


class ToolCatalog:
    """The exposed tools of every server, sorted by name. Build with ``load``."""

    def __init__(self, specs: Iterable[ServerSpec], tools: list[ExposedTool]) -> None:
        self._specs = {spec.name: spec for spec in specs}
        self._tools = {tool.name: tool for tool in tools}
        self.tools = tools

    @classmethod
    async def load(cls, specs: Iterable[ServerSpec]) -> ToolCatalog:
        specs = list(specs)
        exposed: list[ExposedTool] = []
        for spec in specs:
            async with Client(spec.server) as client:
                listed = {tool.name: tool for tool in await client.list_tools()}
            missing = spec.allowlist - listed.keys()
            if missing:
                raise BridgeConfigError(f"{spec.name} does not offer {sorted(missing)}")
            unknown = (set(spec.adapters) | spec.scene_tools) - spec.allowlist
            if unknown:
                raise BridgeConfigError(f"{spec.name}: not allowlisted: {sorted(unknown)}")
            for name in sorted(spec.allowlist):
                tool = listed[name]
                adapter = spec.adapters.get(name)
                schema = dict(tool.input_schema)
                description = tool.description or name
                if adapter is not None and adapter.arguments is not None:
                    schema = _without_titles(adapter.arguments.model_json_schema())
                if adapter is not None and adapter.description is not None:
                    description = adapter.description
                exposed.append(
                    ExposedTool(
                        name=name,
                        server=spec.name,
                        description=description.strip(),
                        input_schema=schema,
                        scene=name in spec.scene_tools,
                        adapter=adapter,
                    )
                )
        names = [tool.name for tool in exposed]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise BridgeConfigError(f"tool names exposed twice: {duplicates}")
        exposed.sort(key=lambda tool: tool.name)
        return cls(specs, exposed)

    def definitions(self) -> list[dict[str, Any]]:
        """Claude tool definitions, in a stable order (prompt-cache friendly)."""
        return [tool.definition() for tool in self.tools]

    def get(self, name: str) -> ExposedTool | None:
        return self._tools.get(name)

    @asynccontextmanager
    async def connect(self, *, timeout_s: float = DEFAULT_TIMEOUT_S) -> AsyncIterator[Bridge]:
        """Open one MCP client per server for the duration of a conversation turn."""
        async with AsyncExitStack() as stack:
            clients = {
                name: await stack.enter_async_context(Client(spec.server))
                for name, spec in self._specs.items()
            }
            yield Bridge(self, clients, timeout_s)


class Bridge:
    """Calls exposed tools through open MCP clients. Never raises for a tool failure."""

    def __init__(
        self, catalog: ToolCatalog, clients: Mapping[str, Client[Any]], timeout_s: float
    ) -> None:
        self._catalog = catalog
        self._clients = clients
        self._timeout_s = timeout_s

    async def call(self, name: str, arguments: Any) -> ToolOutcome:
        started = time.perf_counter()
        tool = self._catalog.get(name)
        server = tool.server if tool else "unknown"

        def done(ok: bool, content: str, data: Any = None, scene: Any = None) -> ToolOutcome:
            return ToolOutcome(
                tool=name,
                server=server,
                arguments=arguments,
                ok=ok,
                content=content,
                data=data,
                scene=scene,
                duration_ms=(time.perf_counter() - started) * 1e3,
            )

        if tool is None:
            return done(False, f"unknown_tool: {name!r} is not one of ORBITAL's tools.")
        if not isinstance(arguments, dict):
            return done(False, "invalid_arguments: the tool input must be a JSON object.")

        upstream_arguments: dict[str, Any] = arguments
        if tool.adapter is not None and tool.adapter.arguments is not None:
            try:
                validated = tool.adapter.arguments.model_validate(arguments)
            except ValidationError as error:
                return done(False, _validation_message(error))
            if tool.adapter.to_upstream is not None:
                upstream_arguments = tool.adapter.to_upstream(validated)
            else:
                upstream_arguments = validated.model_dump()

        try:
            async with asyncio.timeout(self._timeout_s):
                result = await self._clients[tool.server].call_tool(
                    name, upstream_arguments, raise_on_error=False
                )
        except TimeoutError:
            return done(False, f"timeout: {name} did not finish within {self._timeout_s:g} s.")
        except Exception:
            logger.exception("MCP call to %s failed", name)
            return done(False, f"tool_failed: {name} could not be run.")

        text = "\n".join(block.text for block in result.content if isinstance(block, TextContent))
        if result.is_error:
            return done(False, _clean_error(text))
        try:
            data = json.loads(text)
        except ValueError:
            # aerospace-mcp's error-as-success: plain text instead of JSON.
            return done(False, _clean_error(text))
        if isinstance(data, dict) and isinstance(data.get("error"), str):
            return done(False, _clean_error(data["error"]))
        if tool.adapter is not None and tool.adapter.result is not None:
            try:
                data = tool.adapter.result(data)
            except (KeyError, TypeError, ValueError):
                logger.exception("unexpected result shape from %s", name)
                return done(False, f"invalid_result: {name} returned an unexpected result.")
        try:
            content = compact_json(data)
        except ValueError:
            return done(False, f"invalid_result: {name} returned a non-finite number.")
        if len(content) > MAX_RESULT_CHARS:
            return done(False, f"result_too_large: {name} returned {len(content):,} characters.")
        scene = data.get("scene") if tool.scene and isinstance(data, dict) else None
        return done(True, content, data, scene if isinstance(scene, dict) else None)
