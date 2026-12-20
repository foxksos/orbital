"""CCSDS Orbit Ephemeris Messages (OEM, KVN text form), as NASA publishes the ISS's.

Only what a comparison needs is read: the header, each segment's metadata
(object, frame, time system) and its state vectors. Covariance blocks and
comments are skipped. Positions in km, velocities in km/s (the OEM units).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
from astropy.time import Time
from numpy.typing import NDArray

#: Inertial frames ORBITAL compares against (GCRS to within ~20 mas of each).
INERTIAL_FRAMES = frozenset({"EME2000", "GCRF", "ICRF"})
_KEY = re.compile(r"^\s*([A-Z_]+)\s*=\s*(.*?)\s*$")


class OemError(ValueError):
    """Not an OEM ORBITAL can use."""


@dataclass
class OemSegment:
    object_name: str
    object_id: str
    ref_frame: str
    time_system: str
    times: Time
    r_km: NDArray[np.float64]
    v_km_s: NDArray[np.float64]


@dataclass
class Oem:
    originator: str
    creation_date: str
    segments: list[OemSegment] = field(default_factory=list)


def parse_oem(text: str) -> Oem:
    lines = text.splitlines()
    if not lines or not lines[0].startswith("CCSDS_OEM_VERS"):
        raise OemError("not a CCSDS OEM (no CCSDS_OEM_VERS line)")
    header: dict[str, str] = {}
    oem = Oem(originator="", creation_date="")
    meta: dict[str, str] | None = None
    rows: list[tuple[str, list[float]]] = []
    in_meta = in_covariance = False

    def close() -> None:
        if meta is None or not rows:
            return
        frame = meta.get("REF_FRAME", "")
        system = meta.get("TIME_SYSTEM", "")
        if system != "UTC":
            raise OemError(f"time system {system!r}: ORBITAL reads UTC ephemerides only")
        values = np.array([r[1] for r in rows], dtype=float)
        oem.segments.append(
            OemSegment(
                object_name=meta.get("OBJECT_NAME", ""),
                object_id=meta.get("OBJECT_ID", ""),
                ref_frame=frame,
                time_system=system,
                times=Time([r[0] for r in rows], format="isot", scale="utc"),
                r_km=values[:, 0:3],
                v_km_s=values[:, 3:6],
            )
        )

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("COMMENT"):
            continue
        if stripped == "META_START":
            close()
            meta, rows, in_meta = {}, [], True
            continue
        if stripped == "META_STOP":
            in_meta = False
            continue
        if stripped == "COVARIANCE_START":
            in_covariance = True
            continue
        if stripped == "COVARIANCE_STOP":
            in_covariance = False
            continue
        if in_covariance:
            continue
        key = _KEY.match(stripped)
        if key:
            (meta if in_meta and meta is not None else header)[key.group(1)] = key.group(2)
            continue
        parts = stripped.split()
        if meta is not None and len(parts) >= 7:
            try:
                rows.append((parts[0], [float(x) for x in parts[1:7]]))
            except ValueError as error:
                raise OemError(f"unreadable state vector: {stripped[:80]}") from error
    close()
    oem.originator = header.get("ORIGINATOR", "")
    oem.creation_date = header.get("CREATION_DATE", "")
    if not oem.segments:
        raise OemError("the OEM holds no state vectors")
    return oem
