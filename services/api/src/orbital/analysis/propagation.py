"""SGP4 propagation of GP element sets, with the sgp4 library (Vallado's code).

An element set from the catalog is initialized exactly as CelesTrak's OMM
publishes it (WGS-72, "improved" operation mode) and propagated to absolute
UTC times. States come out in TEME, the frame SGP4 works in; ``frames``
converts them.

Accuracy is SGP4's, not this code's: about a kilometre at the element set's
epoch, growing by a few kilometres a day in low orbit (more for objects that
manoeuvre or decay fast). Every result names the element set and its age.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np
from astropy.time import Time
from numpy.typing import NDArray
from sgp4 import omm
from sgp4.api import WGS72, Satrec

from orbital.catalog.gp import GpRecord

#: sgp4's error codes, in words (Vallado, "Revisiting Spacetrack Report #3").
SGP4_ERRORS: Final = {
    1: "the mean eccentricity left the range 0 to 1",
    2: "the mean motion became negative",
    3: "the perturbed eccentricity left the range 0 to 1",
    4: "the semi-latus rectum became negative",
    5: "the epoch elements are sub-orbital",
    6: "the satellite has decayed",
}


class PropagationError(ValueError):
    """SGP4 cannot propagate this element set (at all, or at these times)."""


def omm_fields(record: GpRecord) -> dict[str, str]:
    """The OMM fields of a stored element set, as sgp4's OMM reader takes them."""
    epoch = record.epoch.removesuffix("Z")
    if "." not in epoch:
        epoch += ".0"
    return {
        "OBJECT_NAME": record.object_name,
        "OBJECT_ID": record.object_id or "",
        "EPOCH": epoch,
        "MEAN_MOTION": repr(record.mean_motion),
        "ECCENTRICITY": repr(record.eccentricity),
        "INCLINATION": repr(record.inclination_deg),
        "RA_OF_ASC_NODE": repr(record.raan_deg),
        "ARG_OF_PERICENTER": repr(record.arg_pericenter_deg),
        "MEAN_ANOMALY": repr(record.mean_anomaly_deg),
        "EPHEMERIS_TYPE": str(record.ephemeris_type or 0),
        "CLASSIFICATION_TYPE": record.classification or "U",
        "NORAD_CAT_ID": str(record.norad_id),
        "ELEMENT_SET_NO": str(record.element_set_no or 0),
        "REV_AT_EPOCH": str(record.rev_at_epoch or 0),
        "BSTAR": repr(record.bstar or 0.0),
        "MEAN_MOTION_DOT": repr(record.mean_motion_dot or 0.0),
        "MEAN_MOTION_DDOT": repr(record.mean_motion_ddot or 0.0),
    }


def satrec(fields: dict[str, str]) -> Satrec:
    """An initialized SGP4 satellite from OMM fields."""
    sat = Satrec()
    try:
        omm.initialize(sat, fields, WGS72)
    except (KeyError, ValueError) as error:
        raise PropagationError(f"not a usable element set: {error}") from error
    if sat.error:
        raise PropagationError(SGP4_ERRORS.get(sat.error, f"SGP4 error {sat.error}"))
    return sat


@dataclass(frozen=True)
class States:
    """Positions and velocities in TEME at the given times (NaN where SGP4 failed)."""

    times: Time
    r_km: NDArray[np.float64]  # (N, 3)
    v_km_s: NDArray[np.float64]  # (N, 3)
    errors: NDArray[np.int_]  # (N,), 0 = fine

    @property
    def ok(self) -> NDArray[np.bool_]:
        return np.asarray(self.errors == 0)


def propagate(sat: Satrec, times: Time) -> States:
    """SGP4 at each UTC time. Raises if SGP4 fails at every one of them."""
    utc = Time(np.atleast_1d(times.utc.jd1), np.atleast_1d(times.utc.jd2), format="jd", scale="utc")
    errors, r, v = sat.sgp4_array(
        np.asarray(utc.jd1, dtype=float), np.asarray(utc.jd2, dtype=float)
    )
    errors = np.asarray(errors)
    if errors.size and np.all(errors != 0):
        code = int(errors[0])
        raise PropagationError(SGP4_ERRORS.get(code, f"SGP4 error {code}"))
    return States(utc, np.asarray(r, dtype=float), np.asarray(v, dtype=float), errors)


def epoch_age_days(sat: Satrec, times: Time) -> NDArray[np.float64]:
    """Days from the element set's epoch to each time (negative: before it)."""
    utc = times.utc
    return np.asarray((utc.jd1 - sat.jdsatepoch) + (utc.jd2 - sat.jdsatepochF), dtype=float)
