"""FastAPI application factory."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from anthropic import AsyncAnthropic
from fastapi import FastAPI

from orbital import __version__
from orbital.api import assistant, errors, health, v1
from orbital.assistant.service import AssistantService
from orbital.assistant.settings import AssistantSettings
from orbital.dependencies import native_core_ok

logger = logging.getLogger(__name__)

DESCRIPTION = (
    "Orbital-mechanics calculations for the ORBITAL mission design environment.\n\n"
    "**Educational use only.** Results come from idealized models (see the model card); "
    "they are not mission-planning, navigation or operations data."
)


def create_app(
    *,
    anthropic_client: AsyncAnthropic | None = None,
    assistant_settings: AssistantSettings | None = None,
) -> FastAPI:
    """Build the app. Tests pass ``anthropic_client`` (a client on a mock transport)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Load the native core at startup so the first request does not pay for it.
        logger.info("aerospace-mcp native core %s", "ready" if native_core_ok() else "UNAVAILABLE")
        settings = assistant_settings or AssistantSettings.from_env()
        app.state.assistant = await AssistantService.start(settings, anthropic_client)
        try:
            yield
        finally:
            await app.state.assistant.close()

    app = FastAPI(
        title="ORBITAL API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
    )
    app.include_router(health.router)
    app.include_router(v1.router)
    app.include_router(assistant.router)
    errors.install(app)
    return app


def openapi_json() -> str:
    """The OpenAPI document as committed to ``openapi.json`` (stable formatting)."""
    return json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n"


app = create_app()
