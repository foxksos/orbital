"""What the user is looking at, told to Claude as a mid-conversation system message.

The browser sends its view (page, orbits, selected strategy) with each
message. Only numbers and fixed choices are accepted, and the server writes
the sentence itself, so no text from the browser reaches the system role.
The message is appended after the user's turn and never edited, which keeps
the cached prefix intact (docs/ARCHITECTURE.md §5).
"""

from __future__ import annotations

from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

ALTITUDE = Field(ge=0, le=1_000_000)
INCLINATION = Field(ge=0, le=180)
ANGLE = Field(ge=0, lt=360)


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TransferView(_View):
    page: Literal["transfer"]
    initial_altitude_km: Annotated[float, ALTITUDE]
    initial_inclination_deg: Annotated[float, INCLINATION]
    target_altitude_km: Annotated[float, ALTITUDE]
    target_inclination_deg: Annotated[float, INCLINATION]
    raan_deg: Annotated[float, ANGLE] = 0.0
    intermediate_radius_km: Annotated[float, Field(gt=0, le=2_000_000)]
    selected: Literal["hohmann", "plane-separate", "plane-combined", "bi-elliptic"]


class CustomOrbit(_View):
    periapsis_altitude_km: Annotated[float, ALTITUDE]
    apoapsis_altitude_km: Annotated[float, ALTITUDE]
    inclination_deg: Annotated[float, INCLINATION] = 0.0
    raan_deg: Annotated[float, ANGLE] = 0.0
    arg_periapsis_deg: Annotated[float, ANGLE] = 0.0


PresetId = Literal["iss", "geo", "molniya", "gps"]


class OrbitsView(_View):
    page: Literal["orbits"]
    visible: Annotated[list[PresetId], Field(max_length=4)] = Field(default_factory=list)
    custom: CustomOrbit | None = None


class OtherView(_View):
    page: Literal["model", "status"]


ViewContext = Annotated[TransferView | OrbitsView | OtherView, Field(discriminator="page")]

PRESET_TEXT: Final[dict[str, str]] = {
    "iss": "ISS-like orbit (near-circular, 420 km altitude, i = 51.64°)",
    "geo": "GEO (circular, radius 42,164 km, i = 0°)",
    "molniya": "Molniya orbit (e = 0.74, a = 26,600 km, i = 63.4°)",
    "gps": "GPS-like constellation (6 planes of 4 satellites, a = 26,560 km, i = 55°)",
}
STRATEGY_TEXT: Final[dict[str, str]] = {
    "hohmann": "Hohmann",
    "plane-separate": "Hohmann + separate plane change",
    "plane-combined": "Hohmann, plane change combined at apoapsis",
    "bi-elliptic": "Bi-elliptic",
}


def _n(value: float) -> str:
    """Up to three decimals, thousands separators, no trailing zeros."""
    text = f"{value:,.3f}".rstrip("0").rstrip(".")
    return "0" if text in {"-0", ""} else text


def describe(view: TransferView | OrbitsView | OtherView) -> str:
    head = "[Current view, from ORBITAL's UI] "
    if isinstance(view, TransferView):
        return head + (
            f"The user is on the Transfers workbench. Initial orbit: circular, "
            f"{_n(view.initial_altitude_km)} km altitude, i = {_n(view.initial_inclination_deg)}°. "
            f"Target orbit: circular, {_n(view.target_altitude_km)} km altitude, "
            f"i = {_n(view.target_inclination_deg)}°. RAAN {_n(view.raan_deg)}°. "
            f"Bi-elliptic intermediate apoapsis radius r_b: {_n(view.intermediate_radius_km)} km "
            f"from Earth's center. Highlighted strategy: {STRATEGY_TEXT[view.selected]}."
        )
    if isinstance(view, OrbitsView):
        shown = [PRESET_TEXT[p] for p in dict.fromkeys(view.visible)]
        if view.custom is not None:
            c = view.custom
            shown.append(
                f"an orbit from the assistant (periapsis {_n(c.periapsis_altitude_km)} km, "
                f"apoapsis {_n(c.apoapsis_altitude_km)} km, i = {_n(c.inclination_deg)}°, "
                f"RAAN {_n(c.raan_deg)}°, ω = {_n(c.arg_periapsis_deg)}°)"
            )
        listing = "; ".join(shown) if shown else "no orbits"
        return head + f"The user is on the orbit viewer, showing: {listing}."
    page = "model card" if view.page == "model" else "systems check"
    return head + f"The user is on the {page} page."
