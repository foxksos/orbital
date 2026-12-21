"""Version 1 of ORBITAL's calculation API. Physics lives in ``orbital.core``."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from orbital.core import service
from orbital.core.model_card import model_card
from orbital.core.models import (
    BiEllipticRequest,
    BiEllipticSweepRequest,
    BiEllipticSweepResponse,
    CompareRequest,
    CompareResponse,
    HohmannRequest,
    ModelCard,
    OrbitPropertiesRequest,
    OrbitPropertiesResponse,
    OrbitSampleRequest,
    OrbitSampleResponse,
    PlaneChangeRequest,
    PropellantRequest,
    PropellantResponse,
    TransferResponse,
)

router = APIRouter(prefix="/v1")

_UNPROCESSABLE = (
    "The request is malformed, or outside what the model can answer. Each item's `type` is a "
    "stable code (for example `outside_earth_soi`), `loc` names the field and `msg` explains."
)
_ERRORS: dict[int | str, dict[str, Any]] = {422: {"description": _UNPROCESSABLE}}


@router.get(
    "/model-card",
    operation_id="getModelCard",
    summary="Constants, assumptions and validity limits",
    tags=["model"],
)
def get_model_card() -> ModelCard:
    """What ORBITAL models, with which constants, and where it stops being valid."""
    return model_card()


@router.post(
    "/orbits/properties",
    operation_id="getOrbitProperties",
    summary="Properties of an orbit and the state at a true anomaly",
    tags=["orbits"],
    responses=_ERRORS,
)
def post_orbit_properties(request: OrbitPropertiesRequest) -> OrbitPropertiesResponse:
    return service.orbit_properties(request)


@router.post(
    "/orbits/sample",
    operation_id="sampleOrbit",
    summary="One orbit as ECI positions for drawing",
    tags=["orbits"],
    responses=_ERRORS,
)
def post_orbit_sample(request: OrbitSampleRequest) -> OrbitSampleResponse:
    return service.orbit_sample(request)


@router.post(
    "/maneuvers/hohmann",
    operation_id="planHohmann",
    summary="Coplanar Hohmann transfer between circular orbits",
    tags=["maneuvers"],
    responses=_ERRORS,
)
def post_hohmann(request: HohmannRequest) -> TransferResponse:
    return service.hohmann(request)


@router.post(
    "/maneuvers/bi-elliptic",
    operation_id="planBiElliptic",
    summary="Three-burn bi-elliptic transfer through r_b",
    tags=["maneuvers"],
    responses=_ERRORS,
)
def post_bi_elliptic(request: BiEllipticRequest) -> TransferResponse:
    return service.bi_elliptic(request)


@router.post(
    "/maneuvers/bi-elliptic/sweep",
    operation_id="sweepBiElliptic",
    summary="Bi-elliptic Δv and flight time across r_b",
    tags=["maneuvers"],
    responses=_ERRORS,
)
def post_bi_elliptic_sweep(request: BiEllipticSweepRequest) -> BiEllipticSweepResponse:
    return service.bi_elliptic_sweep(request)


@router.post(
    "/maneuvers/plane-change",
    operation_id="planPlaneChange",
    summary="Transfer with an inclination change",
    tags=["maneuvers"],
    responses=_ERRORS,
)
def post_plane_change(request: PlaneChangeRequest) -> TransferResponse:
    return service.plane_change(request)


@router.post(
    "/maneuvers/compare",
    operation_id="compareTransfers",
    summary="Several strategies for the same pair of orbits",
    tags=["maneuvers"],
    responses=_ERRORS,
)
def post_compare(request: CompareRequest) -> CompareResponse:
    return service.compare(request)


@router.post(
    "/maneuvers/propellant",
    operation_id="propellantBudget",
    summary="Propellant for a sequence of burns, by the rocket equation",
    tags=["maneuvers"],
    responses=_ERRORS,
)
def post_propellant(request: PropellantRequest) -> PropellantResponse:
    return service.propellant(request)
