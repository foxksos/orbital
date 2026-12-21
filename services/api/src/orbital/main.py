"""FastAPI application factory."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI

from orbital import __version__
from orbital.api import analysis, catalog, errors, figures, health, library, reports, sources, v1
from orbital.catalog.refresh import Refresher
from orbital.dependencies import native_core_ok
from orbital.storage import data_dir as configured_data_dir
from orbital.storage import open_database

logger = logging.getLogger(__name__)

DESCRIPTION = (
    "ORBITAL, an aerospace research and analysis platform: orbital-mechanics calculations "
    "and public-data ingestion.\n\n"
    "**Educational use only.** Results come from idealized models (see the model card); "
    "they are not mission-planning, navigation or operations data."
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Load the native core at startup so the first request does not pay for it.
    logger.info("aerospace-mcp native core %s", "ready" if native_core_ok() else "UNAVAILABLE")
    # Migrate the database once. If storage fails, calculations still work and
    # /health reports the problem.
    try:
        open_database(app.state.data_dir).close()
        app.state.storage_error = None
        logger.info("storage ready in %s", app.state.data_dir)
    except Exception as error:
        app.state.storage_error = f"{type(error).__name__}: {error}"
        logger.exception("storage unavailable in %s", app.state.data_dir)
    # Tracked CelesTrak groups are refreshed as CelesTrak updates them (every
    # 2 h), within its rules. ORBITAL_AUTO_REFRESH=0 turns this off.
    app.state.refresher = None
    enabled = os.environ.get("ORBITAL_AUTO_REFRESH", "1").strip().lower() not in {
        "0",
        "false",
        "no",
    }
    if enabled and app.state.storage_error is None:
        app.state.refresher = Refresher(app.state.data_dir, app.state.transport)
        app.state.refresher.start()
    try:
        yield
    finally:
        if app.state.refresher is not None:
            app.state.refresher.stop()


def create_app(
    data_dir: Path | None = None, transport: httpx.BaseTransport | None = None
) -> FastAPI:
    """Build the app; ``data_dir`` defaults to ``ORBITAL_DATA_DIR`` (or ``./data``).

    ``transport`` replaces the network for downloads (tests use a scripted one).
    """
    app = FastAPI(
        title="ORBITAL API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
    )
    app.state.data_dir = data_dir or configured_data_dir()
    app.state.storage_error = None
    app.state.transport = transport
    app.include_router(health.router)
    app.include_router(v1.router)
    app.include_router(sources.router)
    app.include_router(library.router)
    app.include_router(catalog.router)
    app.include_router(analysis.router)
    app.include_router(figures.router)
    app.include_router(reports.router)
    errors.install(app)
    return app


def openapi_json() -> str:
    """The OpenAPI document as committed to ``openapi.json`` (stable formatting)."""
    return json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n"


app = create_app()
