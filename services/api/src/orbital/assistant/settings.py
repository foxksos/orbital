"""Assistant configuration: model request settings, guardrails and budgets.

Every field can be overridden with an environment variable named after it,
for example ``ORBITAL_ASSISTANT_DAILY_BUDGET_USD=5``. The API key never passes
through here: the Anthropic SDK reads ``ANTHROPIC_API_KEY`` (or another of
its credential sources) on the server, and nothing sends it to the browser.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from typing import Final, Literal

Effort = Literal["low", "medium", "high", "xhigh", "max"]

MODEL: Final = "claude-opus-5-5"

#: Beta features each request uses: server-side refusal fallbacks.
BETAS: Final = ("server-side-fallback-2026-07-01",)

#: List prices in USD per million tokens (input, output, 5-minute cache write,
#: cache read), checked 2026-12. Used only to estimate spend against the
#: budgets below; the Anthropic Console has the real bill. Unknown models
#: (for example a refusal fallback) are priced at ``FALLBACK_PRICE``, which is
#: higher than every model the fallback can route to.
PRICES_PER_MTOK: Final[dict[str, tuple[float, float, float, float]]] = {
    "claude-opus-5-5": (4.0, 20.0, 5.0, 0.20),
}
FALLBACK_PRICE: Final = (5.0, 25.0, 6.25, 0.50)


@dataclass(frozen=True)
class AssistantSettings:
    model: str = MODEL
    #: Opus 5.5 defaults to medium; set explicitly. The eval decides whether
    #: harder requests justify "high" (docs/adr/0005).
    effort: Effort = "medium"
    max_tokens: int = 16_000
    #: Model requests per user message (each tool round is one request).
    max_rounds: int = 8
    max_message_chars: int = 4_000
    #: Seconds a whole turn may take, tool rounds included.
    turn_timeout_s: float = 240.0
    tool_timeout_s: float = 10.0
    #: Seconds between SSE keep-alive comments while Claude is thinking.
    heartbeat_s: float = 10.0
    session_ttl_s: float = 2 * 3600.0
    max_sessions: int = 500
    max_turns_per_session: int = 40
    #: Stop a conversation whose prompt has grown past this many tokens.
    max_context_tokens: int = 150_000
    session_budget_usd: float = 1.0
    daily_budget_usd: float = 10.0
    #: At most this many messages per session in any ``rate_window_s``.
    rate_limit_messages: int = 6
    rate_window_s: float = 60.0
    max_concurrent_turns: int = 4

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> AssistantSettings:
        environ = os.environ if environ is None else environ
        settings = cls()
        changes: dict[str, object] = {}
        for item in fields(cls):
            raw = environ.get(f"ORBITAL_ASSISTANT_{item.name.upper()}")
            if raw is None or raw.strip() == "":
                continue
            current = getattr(settings, item.name)
            if isinstance(current, bool):
                changes[item.name] = raw.strip().lower() in {"1", "true", "yes"}
            elif isinstance(current, int):
                changes[item.name] = int(raw)
            elif isinstance(current, float):
                changes[item.name] = float(raw)
            else:
                changes[item.name] = raw.strip()
        return replace(settings, **changes)  # type: ignore[arg-type]


def credentials_configured(environ: Mapping[str, str] | None = None) -> bool:
    """Whether the server appears to have Anthropic credentials.

    ``ORBITAL_ASSISTANT_ENABLED`` overrides the check: ``0`` turns the assistant
    off, ``1`` turns it on for credential sources not visible in the
    environment (an ``ant auth login`` profile, for example).
    """
    environ = os.environ if environ is None else environ
    forced = environ.get("ORBITAL_ASSISTANT_ENABLED", "").strip().lower()
    if forced in {"0", "false", "no"}:
        return False
    if forced in {"1", "true", "yes"}:
        return True
    return any(
        environ.get(name, "").strip()
        for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")
    )


def price_for(model: str) -> tuple[float, float, float, float]:
    return PRICES_PER_MTOK.get(model, FALLBACK_PRICE)


def worst_case_request_usd(settings: AssistantSettings, prompt_chars: int) -> float:
    """Conservatively estimate one request's list-price cost in USD.

    Each price component takes the maximum of the configured model and
    ``FALLBACK_PRICE`` so a routed fallback cannot be underpriced. Prompt
    tokens are estimated as half the compact JSON character count, and are
    priced at the higher of input and cache-write rates to account for cache
    creation. Output is budgeted at ``max_tokens`` and the total is doubled
    because a refusal fallback can bill both the declined and fallback
    attempts.
    """
    model_prices = price_for(settings.model)
    prices = tuple(
        max(model, fallback) for model, fallback in zip(model_prices, FALLBACK_PRICE, strict=True)
    )
    prompt_tokens = prompt_chars / 2
    cost = (prompt_tokens * max(prices[0], prices[2]) + settings.max_tokens * prices[1]) / 1_000_000
    return cost * 2
