"""General perturbations (GP) element sets, as CelesTrak publishes them in OMM CSV.

GP elements are *mean* elements made for the SGP4 propagator (TEME frame,
WGS-72 constants), not osculating elements. The quantities derived here come
from the ``sgp4`` library's own initialization of each element set, the same
step SGP4 runs before it propagates:

- the semi-major axis is SGP4's Brouwer mean semi-major axis (the "un-Kozai"
  recovery from the published mean motion);
- perigee and apogee heights are that axis times (1 - e) and (1 + e), minus
  the WGS-72 equatorial radius (6378.135 km);
- the period is 1440 minutes over the published mean motion (rev/day), the
  convention of CelesTrak's and Space-Track's catalogs (it differs from the
  period of the Brouwer mean motion by about 0.01 %).

They are mean values: the instantaneous altitude of a satellite differs by
up to some kilometres (J2 short-period terms, Earth's flattening), and more
as the element set ages. Regimes follow ``regime()``.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from sgp4 import omm
from sgp4.api import WGS72, Satrec

#: Columns of CelesTrak's OMM CSV (FORMAT=csv), in its order.
OMM_COLUMNS: Final = (
    "OBJECT_NAME",
    "OBJECT_ID",
    "EPOCH",
    "MEAN_MOTION",
    "ECCENTRICITY",
    "INCLINATION",
    "RA_OF_ASC_NODE",
    "ARG_OF_PERICENTER",
    "MEAN_ANOMALY",
    "EPHEMERIS_TYPE",
    "CLASSIFICATION_TYPE",
    "NORAD_CAT_ID",
    "ELEMENT_SET_NO",
    "REV_AT_EPOCH",
    "BSTAR",
    "MEAN_MOTION_DOT",
    "MEAN_MOTION_DDOT",
)

#: Regime limits. Heights are mean perigee/apogee heights above the WGS-72
#: equatorial radius; GEO is told by its mean motion (one revolution a
#: sidereal day), so inclined geosynchronous orbits count as GEO.
LEO_MAX_APOGEE_KM: Final = 2_000.0
GEO_HEIGHT_KM: Final = 35_786.0
GEO_MEAN_MOTION: Final = (0.99, 1.01)  # rev/day
GEO_MAX_ECCENTRICITY: Final = 0.01
HEO_MIN_ECCENTRICITY: Final = 0.25

REGIMES: Final = ("LEO", "MEO", "GEO", "HEO", "Other")


class GpError(ValueError):
    """The data is not OMM CSV ORBITAL can read."""


@dataclass(frozen=True)
class GpRecord:
    norad_id: int
    object_name: str
    object_id: str | None  # international designator (COSPAR), e.g. 1998-067A
    epoch: str  # ISO 8601, UTC
    epoch_unix: float
    mean_motion: float  # rev/day (Kozai, as published)
    eccentricity: float
    inclination_deg: float
    raan_deg: float
    arg_pericenter_deg: float
    mean_anomaly_deg: float
    bstar: float | None  # 1/Earth radii
    mean_motion_dot: float | None  # rev/day²  (as published: ṅ/2)
    mean_motion_ddot: float | None  # rev/day³ (as published: n̈/6)
    ephemeris_type: int | None
    classification: str | None
    element_set_no: int | None
    rev_at_epoch: int | None
    # Derived (None when SGP4 rejects the element set, e.g. a decayed orbit)
    semimajor_axis_km: float | None
    perigee_km: float | None
    apogee_km: float | None
    period_min: float | None
    regime: str | None


def regime(perigee_km: float, apogee_km: float, eccentricity: float, mean_motion: float) -> str:
    """LEO, MEO, GEO, HEO or Other, from mean elements.

    - GEO: 0.99 to 1.01 rev/day and e < 0.01 (geosynchronous, near-circular);
    - HEO: e ≥ 0.25 (highly elliptical: Molniya, Tundra, transfer orbits);
    - LEO: apogee below 2,000 km;
    - MEO: perigee at or above 2,000 km and apogee below 35,786 km;
    - Other: the rest (beyond GEO, or moderately eccentric across regimes).
    """
    low, high = GEO_MEAN_MOTION
    if low <= mean_motion <= high and eccentricity < GEO_MAX_ECCENTRICITY:
        return "GEO"
    if eccentricity >= HEO_MIN_ECCENTRICITY:
        return "HEO"
    if apogee_km < LEO_MAX_APOGEE_KM:
        return "LEO"
    if perigee_km >= LEO_MAX_APOGEE_KM and apogee_km < GEO_HEIGHT_KM:
        return "MEO"
    return "Other"


def _float(value: str | None) -> float | None:
    text = (value or "").strip()
    return float(text) if text else None


def _int(value: str | None) -> int | None:
    text = (value or "").strip()
    return int(text) if text else None


def _epoch(text: str) -> datetime:
    parsed = datetime.fromisoformat(text.strip().removesuffix("Z"))
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _derive(fields: dict[str, str]) -> tuple[float, float, float] | None:
    """Semi-major axis, perigee and apogee heights in km, from SGP4's initialization."""
    sat = Satrec()
    epoch = fields["EPOCH"].strip().removesuffix("Z")
    if "." not in epoch:  # the sgp4 OMM reader wants fractional seconds
        epoch += ".0"
    try:
        omm.initialize(sat, {**fields, "EPOCH": epoch}, WGS72)
    except (ValueError, KeyError):
        return None
    if sat.error or sat.a <= 0:
        return None
    radius = sat.radiusearthkm
    return sat.a * radius, sat.altp * radius, sat.alta * radius


def parse_omm_csv(content: bytes) -> list[GpRecord]:
    """Every element set in a CelesTrak OMM CSV download."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise GpError("the download is not UTF-8 text") from error
    reader = csv.DictReader(io.StringIO(text))
    missing = [
        c
        for c in ("OBJECT_NAME", "EPOCH", "MEAN_MOTION", "NORAD_CAT_ID")
        if c not in (reader.fieldnames or [])
    ]
    if missing:
        first = text.strip().splitlines()[0][:120] if text.strip() else "(empty)"
        raise GpError(f"not OMM CSV (no {', '.join(missing)} column): {first}")
    records: list[GpRecord] = []
    for row_number, fields in enumerate(reader, start=2):
        try:
            records.append(_record({k: (v or "") for k, v in fields.items() if k}))
        except (ValueError, KeyError) as error:
            raise GpError(f"row {row_number} is not a valid element set: {error}") from error
    return records


def _record(fields: dict[str, str]) -> GpRecord:
    epoch = _epoch(fields["EPOCH"])
    mean_motion = float(fields["MEAN_MOTION"])
    eccentricity = float(fields["ECCENTRICITY"])
    derived = _derive(fields)
    a = perigee = apogee = None
    kind = None
    if derived is not None:
        a, perigee, apogee = derived
        kind = regime(perigee, apogee, eccentricity, mean_motion)
    object_id = fields.get("OBJECT_ID", "").strip() or None
    return GpRecord(
        norad_id=int(fields["NORAD_CAT_ID"]),
        object_name=" ".join(fields["OBJECT_NAME"].split()),
        object_id=object_id,
        epoch=epoch.isoformat().replace("+00:00", "Z"),
        epoch_unix=epoch.timestamp(),
        mean_motion=mean_motion,
        eccentricity=eccentricity,
        inclination_deg=float(fields["INCLINATION"]),
        raan_deg=float(fields["RA_OF_ASC_NODE"]),
        arg_pericenter_deg=float(fields["ARG_OF_PERICENTER"]),
        mean_anomaly_deg=float(fields["MEAN_ANOMALY"]),
        bstar=_float(fields.get("BSTAR")),
        mean_motion_dot=_float(fields.get("MEAN_MOTION_DOT")),
        mean_motion_ddot=_float(fields.get("MEAN_MOTION_DDOT")),
        ephemeris_type=_int(fields.get("EPHEMERIS_TYPE")),
        classification=fields.get("CLASSIFICATION_TYPE", "").strip() or None,
        element_set_no=_int(fields.get("ELEMENT_SET_NO")),
        rev_at_epoch=_int(fields.get("REV_AT_EPOCH")),
        semimajor_axis_km=a,
        perigee_km=perigee,
        apogee_km=apogee,
        period_min=1440.0 / mean_motion if mean_motion > 0 else None,
        regime=kind,
    )
