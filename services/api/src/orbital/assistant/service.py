"""The assistant as the API sees it: built at startup, asked for status and turns."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from anthropic import AsyncAnthropic

from orbital.assistant.bridge import ToolCatalog
from orbital.assistant.prompts import PROMPT_VERSION
from orbital.assistant.runtime import ClaudeRuntime
from orbital.assistant.sessions import SessionStore
from orbital.assistant.settings import AssistantSettings, credentials_configured
from orbital.assistant.tools import load_catalog

logger = logging.getLogger(__name__)


@dataclass
class AssistantService:
    settings: AssistantSettings
    store: SessionStore
    catalog: ToolCatalog | None
    runtime: ClaudeRuntime | None
    #: Why the assistant is unavailable (``None`` when it is available).
    unavailable_reason: str | None
    owns_client: bool
    client: AsyncAnthropic | None

    @classmethod
    async def start(
        cls, settings: AssistantSettings, client: AsyncAnthropic | None = None
    ) -> AssistantService:
        store = SessionStore(settings)
        try:
            catalog: ToolCatalog | None = await load_catalog()
        except Exception:
            logger.exception("assistant tools failed to load")
            catalog = None
        owns_client = False
        if client is None and credentials_configured():
            client = AsyncAnthropic(max_retries=2)
            owns_client = True
        reason = None
        if catalog is None:
            reason = "The assistant's calculation tools failed to load (see the server log)."
        elif client is None:
            reason = (
                "No Anthropic credentials on the server. Set ANTHROPIC_API_KEY for the API "
                "service and restart it."
            )
        runtime = (
            ClaudeRuntime(client, catalog, store, settings)
            if client is not None and catalog is not None
            else None
        )
        logger.info("assistant %s", "ready" if runtime else f"unavailable: {reason}")
        return cls(settings, store, catalog, runtime, reason, owns_client, client)

    async def close(self) -> None:
        if self.owns_client and self.client is not None:
            await self.client.close()

    def status(self) -> dict[str, Any]:
        s = self.settings
        return {
            "available": self.runtime is not None,
            "reason": self.unavailable_reason,
            "model": s.model,
            "prompt_version": PROMPT_VERSION,
            "tools": [t.name for t in self.catalog.tools] if self.catalog else [],
            "limits": {
                "max_message_chars": s.max_message_chars,
                "max_turns_per_session": s.max_turns_per_session,
                "rate_limit_messages": s.rate_limit_messages,
                "rate_window_s": s.rate_window_s,
            },
        }
