"""Service health: liveness plus a check of the computational core."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field

from orbital import __version__
from orbital.dependencies import TRACKED_PACKAGES, native_core_ok, package_version

router = APIRouter(tags=["system"])


class DependencyVersion(BaseModel):
    """An installed dependency and its version."""

    name: str
    version: str | None = Field(description="Installed version, or null if not installed.")


class HealthResponse(BaseModel):
    """Health of the ORBITAL API."""

    status: Literal["ok", "degraded"] = Field(
        description="`degraded` when the computational core is unusable."
    )
    service: Literal["orbital-api"] = "orbital-api"
    version: str = Field(description="Version of the ORBITAL API.")
    native_core: bool = Field(
        description="aerospace-mcp's compiled orbital core loads and passes a sanity check."
    )
    dependencies: list[DependencyVersion]


@router.get(
    "/health",
    operation_id="getHealth",
    summary="Service health",
    response_model=HealthResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": HealthResponse,
            "description": "The service runs but its computational core is unusable.",
        }
    },
)
def get_health(response: Response) -> HealthResponse:
    """Report the API version, dependency versions and whether the core works."""
    native = native_core_ok()
    if not native:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if native else "degraded",
        version=__version__,
        native_core=native,
        dependencies=[
            DependencyVersion(name=name, version=package_version(name)) for name in TRACKED_PACKAGES
        ],
    )
