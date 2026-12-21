"""Request and response models for ORBITAL's physics (REST now, MCP from M4).

Units are SI and are part of every field name. Inputs reject unknown fields
and non-finite numbers; physical limits that depend on several inputs (an
orbit below 100 km, beyond Earth's sphere of influence) are checked by
``orbital.core.validity`` and reported in the same error format.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Vector3 = tuple[float, float, float]
Severity = Literal["info", "warning"]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


# ---------------------------------------------------------------- inputs


class CircularOrbit(InputModel):
    """A circular Earth orbit."""

    radius_m: float = Field(
        gt=0,
        description="Distance from Earth's center (m). Altitude + 6,378,137 m.",
        examples=[6_678_137.0],
    )
    inclination_deg: float = Field(
        default=0.0, ge=0, le=180, description="Inclination to the equator (degrees)."
    )


class TransferRequest(InputModel):
    initial: CircularOrbit
    target: CircularOrbit
    raan_deg: float = Field(
        default=0.0,
        ge=0,
        lt=360,
        description="Right ascension of the ascending node, shared by both orbits (degrees).",
    )
    include_trajectory: bool = Field(
        default=True, description="Include sampled ECI positions for drawing the maneuver."
    )


class HohmannRequest(TransferRequest):
    """Coplanar transfer: both orbits must have the same inclination."""


class BiEllipticRequest(TransferRequest):
    intermediate_radius_m: float = Field(
        gt=0,
        description="Apoapsis r_b of the two transfer ellipses (m): at least the larger radius.",
        examples=[768_800_000.0],
    )


class PlaneChangeRequest(TransferRequest):
    """Transfer with an inclination change; the orbits' inclinations must differ."""

    strategy: Literal["separate", "combined_at_apoapsis"] = Field(
        default="combined_at_apoapsis",
        description=(
            "`combined_at_apoapsis`: merge the plane change with the burn at the transfer's "
            "apoapsis. `separate`: its own burn on the larger circular orbit."
        ),
    )


class HohmannSpec(InputModel):
    kind: Literal["hohmann"]
    key: str | None = Field(default=None, max_length=40)


class BiEllipticSpec(InputModel):
    kind: Literal["bi_elliptic"]
    key: str | None = Field(default=None, max_length=40)
    intermediate_radius_m: float = Field(gt=0)


class PlaneChangeSpec(InputModel):
    kind: Literal["plane_change"]
    key: str | None = Field(default=None, max_length=40)
    strategy: Literal["separate", "combined_at_apoapsis"] = "combined_at_apoapsis"


StrategySpec = Annotated[
    HohmannSpec | BiEllipticSpec | PlaneChangeSpec, Field(discriminator="kind")
]


class CompareRequest(TransferRequest):
    strategies: list[StrategySpec] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def unique_keys(self) -> CompareRequest:
        keys = [s.key for s in self.strategies if s.key is not None]
        if len(keys) != len(set(keys)):
            raise ValueError("strategy keys must be unique")
        return self

    def resolved_keys(self) -> list[str]:
        return [s.key or f"strategy-{n}" for n, s in enumerate(self.strategies, start=1)]


class BiEllipticSweepRequest(InputModel):
    initial: CircularOrbit
    target: CircularOrbit
    points: int = Field(default=48, ge=8, le=200, description="Number of r_b values, log-spaced.")


class OrbitElements(InputModel):
    """Classical elements of a closed Earth orbit."""

    semi_major_axis_m: float = Field(gt=0, examples=[6_798_137.0])
    eccentricity: float = Field(ge=0, lt=1, examples=[0.0005])
    inclination_deg: float = Field(default=0.0, ge=0, le=180)
    raan_deg: float = Field(default=0.0, ge=0, lt=360)
    arg_periapsis_deg: float = Field(default=0.0, ge=0, lt=360)


class OrbitPropertiesRequest(InputModel):
    elements: OrbitElements
    true_anomaly_deg: float = Field(
        default=0.0, ge=0, lt=360, description="Where on the orbit to report the state (degrees)."
    )


class OrbitSampleRequest(InputModel):
    elements: OrbitElements
    max_turn_deg: float = Field(
        default=2.0,
        ge=0.25,
        le=10,
        description="Largest change of direction between consecutive samples (degrees).",
    )


# ---------------------------------------------------------------- outputs


class Notice(BaseModel):
    """Something the user should know about a result. Never an error."""

    code: str
    severity: Severity
    message: str


class CentralBody(BaseModel):
    name: Literal["Earth"] = "Earth"
    mu_m3s2: float
    radius_m: float


class ModelInfo(BaseModel):
    """The physical model behind a result: show it next to the numbers."""

    dynamics: str
    frame: str
    central_body: CentralBody
    assumptions: list[str]
    notices: list[Notice]


class ConicElements(BaseModel):
    semi_major_axis_m: float
    eccentricity: float
    inclination_deg: float
    raan_deg: float
    arg_periapsis_deg: float


class BurnOut(BaseModel):
    role: Literal["departure", "intermediate", "arrival", "plane_change"]
    time_s: float = Field(description="Seconds after the first burn.")
    argument_of_latitude_deg: float = Field(description="Where the burn happens, from the node.")
    radius_m: float
    delta_v_ms: float
    plane_change_deg: float = Field(description="Plane rotation done by this burn (0 if none).")
    position_m: Vector3 = Field(description="ECI position of the burn.")
    delta_v_vector_ms: Vector3 = Field(description="ECI velocity change.")


class CoastOut(BaseModel):
    start_time_s: float
    duration_s: float
    elements: ConicElements


class TransferResult(BaseModel):
    strategy: Literal["hohmann", "bi_elliptic", "plane_change", "pure_plane_change"]
    plane_change_strategy: Literal["separate", "combined_at_apoapsis"] | None
    intermediate_radius_m: float | None
    delta_v_total_ms: float
    time_of_flight_s: float = Field(description="From the first burn to the last.")
    burns: list[BurnOut]
    coasts: list[CoastOut]


class PolylineOut(BaseModel):
    """ECI positions for drawing, rounded to the millimeter."""

    t_s: list[float] = Field(description="Seconds from the start of this polyline.")
    positions_m: list[Vector3]


class TransferTrajectory(BaseModel):
    frame: Literal["ECI"] = "ECI"
    initial_orbit: PolylineOut
    target_orbit: PolylineOut
    transfer_arcs: list[PolylineOut]


class TransferResponse(BaseModel):
    result: TransferResult
    trajectory: TransferTrajectory | None
    model: ModelInfo


class ErrorOut(BaseModel):
    code: str
    message: str
    loc: list[str | int]


class StrategyOutcome(BaseModel):
    key: str
    kind: Literal["hohmann", "bi_elliptic", "plane_change"]
    result: TransferResult | None = None
    transfer_arcs: list[PolylineOut] | None = None
    notices: list[Notice] = Field(default_factory=list)
    error: ErrorOut | None = Field(
        default=None, description="Why this strategy cannot be computed."
    )


class ReferenceOrbits(BaseModel):
    frame: Literal["ECI"] = "ECI"
    initial_orbit: PolylineOut
    target_orbit: PolylineOut


class CompareResponse(BaseModel):
    outcomes: list[StrategyOutcome]
    lowest_delta_v_key: str | None
    shortest_time_key: str | None
    reference_orbits: ReferenceOrbits | None
    model: ModelInfo


class SweepPoint(BaseModel):
    intermediate_radius_m: float
    delta_v_total_ms: float
    time_of_flight_s: float


class SweepBaseline(BaseModel):
    strategy: Literal["hohmann", "plane_change", "pure_plane_change"]
    delta_v_total_ms: float
    time_of_flight_s: float


class BiEllipticSweepResponse(BaseModel):
    baseline: SweepBaseline = Field(description="The cheapest Hohmann-family transfer.")
    points: list[SweepPoint]
    lowest_delta_v: SweepPoint
    model: ModelInfo


class OrbitState(BaseModel):
    true_anomaly_deg: float
    position_m: Vector3
    velocity_ms: Vector3
    radius_m: float
    altitude_m: float
    speed_ms: float
    flight_path_angle_deg: float
    time_since_periapsis_s: float


class OrbitProperties(BaseModel):
    period_s: float
    mean_motion_rad_s: float
    periapsis_radius_m: float
    apoapsis_radius_m: float
    periapsis_altitude_m: float
    apoapsis_altitude_m: float
    periapsis_speed_ms: float
    apoapsis_speed_ms: float
    specific_energy_j_kg: float
    specific_angular_momentum_m2_s: float
    state: OrbitState


class OrbitPropertiesResponse(BaseModel):
    result: OrbitProperties
    model: ModelInfo


class OrbitSampleResponse(BaseModel):
    period_s: float
    polyline: PolylineOut = Field(description="One full orbit, starting at periapsis.")
    model: ModelInfo


class ModelConstant(BaseModel):
    name: str
    symbol: str
    value: float
    unit: str
    source: str


class FeatureModel(BaseModel):
    feature: str
    dynamics: str
    assumptions: list[str]
    not_modeled: list[str]


class ValidityLimit(BaseModel):
    code: str
    severity: Literal["error", "warning", "info"]
    condition: str
    explanation: str


class ModelCard(BaseModel):
    version: str
    disclaimer: str
    frame: str
    constants: list[ModelConstant]
    features: list[FeatureModel]
    validity_limits: list[ValidityLimit]


# ---------------------------------------------------------------- propellant


class PropellantRequest(InputModel):
    """Tsiolkovsky's rocket equation for a sequence of burns."""

    delta_vs_ms: list[float] = Field(
        min_length=1, max_length=20, description="Each burn's Δv, in order (m/s)."
    )
    mass_kg: float = Field(
        ge=0.001, le=1e7, description="Spacecraft mass (kg), 1 g to 10,000 t.", examples=[1000.0]
    )
    mass_is: Literal["start", "final"] = Field(
        default="start",
        description="`start`: the mass before the first burn. `final`: after the last one "
        "(dry mass and payload): the propellant to carry is found.",
    )
    isp_s: float = Field(
        gt=0,
        le=20_000,
        description="Specific impulse (s): 220 for hydrazine, 320 biprop.",
        examples=[320.0],
    )

    @field_validator("delta_vs_ms")
    @classmethod
    def _non_negative(cls, values: list[float]) -> list[float]:
        if any(v < 0 for v in values):
            raise ValueError("every Δv is zero or more")
        return values


class BurnPropellantOut(BaseModel):
    delta_v_ms: float
    mass_before_kg: float
    propellant_kg: float
    mass_after_kg: float


class PropellantResult(BaseModel):
    burns: list[BurnPropellantOut]
    start_mass_kg: float
    final_mass_kg: float
    propellant_kg: float
    propellant_fraction: float = Field(description="Propellant over the starting mass.")
    mass_ratio: float = Field(description="Starting mass over final mass.")
    exhaust_velocity_ms: float = Field(description="Isp times standard gravity.")


class PropellantResponse(BaseModel):
    result: PropellantResult
    model: ModelInfo
