"""Service health: liveness, the computational core and local storage."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, Field

from orbital import __version__
from orbital.dependencies import TRACKED_PACKAGES, native_core_ok, package_version
from orbital.storage import connect, database_path, schema_version

router = APIRouter(tags=["system"])


class DependencyVersion(BaseModel):
    """An installed dependency and its version."""

    name: str
    version: str | None = Field(description="Installed version, or null if not installed.")


class StorageStatus(BaseModel):
    """The local database (papers, datasets and the download log)."""

    ok: bool
    schema_version: int | None = Field(description="Applied migrations, or null if unavailable.")


class HealthResponse(BaseModel):
    """Health of the ORBITAL API."""

    status: Literal["ok", "degraded"] = Field(
        description="`degraded` when the computational core or local storage is unusable."
    )
    service: Literal["orbital-api"] = "orbital-api"
    version: str = Field(description="Version of the ORBITAL API.")
    native_core: bool = Field(
        description="aerospace-mcp's compiled orbital core loads and passes a sanity check."
    )
    dependencies: list[DependencyVersion]
    storage: StorageStatus


@router.get(
    "/health",
    operation_id="getHealth",
    summary="Service health",
    response_model=HealthResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": HealthResponse,
            "description": "The service runs but its core or its storage is unusable.",
        }
    },
)
def get_health(request: Request, response: Response) -> HealthResponse:
    """Report the API version, dependency versions, the core and local storage."""
    native = native_core_ok()
    storage = _storage(request)
    if not (native and storage.ok):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if native and storage.ok else "degraded",
        version=__version__,
        native_core=native,
        dependencies=[
            DependencyVersion(name=name, version=package_version(name)) for name in TRACKED_PACKAGES
        ],
        storage=storage,
    )


def _storage(request: Request) -> StorageStatus:
    if getattr(request.app.state, "storage_error", None):
        return StorageStatus(ok=False, schema_version=None)
    try:
        conn = connect(database_path(request.app.state.data_dir))
        try:
            return StorageStatus(ok=True, schema_version=schema_version(conn))
        finally:
            conn.close()
    except Exception:
        return StorageStatus(ok=False, schema_version=None)
