"""Ephemerides for the 3D view: sampled SGP4 states that the browser interpolates."""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Iterator
from pathlib import Path

import httpx
import numpy as np
import pytest
from astropy import units as u
from astropy.time import Time
from fastapi.testclient import TestClient
from test_catalog import FIXTURE, CelesTrak

from orbital.analysis import ephemeris
from orbital.analysis.ephemeris import (
    SampleLimitError,
    default_step_s,
    hermite,
    period_s,
    sample,
)
from orbital.analysis.propagation import omm_fields, propagate, satrec
from orbital.catalog.gp import parse_omm_csv
from orbital.main import create_app

ROOT = Path(__file__).resolve().parents[3]
HEADER = (
    "OBJECT_NAME,OBJECT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,"
    "ARG_OF_PERICENTER,MEAN_ANOMALY,EPHEMERIS_TYPE,CLASSIFICATION_TYPE,NORAD_CAT_ID,"
    "ELEMENT_SET_NO,REV_AT_EPOCH,BSTAR,MEAN_MOTION_DOT,MEAN_MOTION_DDOT"
)
# One orbit of each kind the step rule has to serve (the ISS line is the fixture's).
ORBITS = {
    "iss": "ISS,1998-067A,2026-12-19T09:12:58.042368,15.49923112,.0006919,51.6317,103.4869,"
    "144.9440,215.2005,0,U,25544,999,60046,.74167E-4,.3768E-4,0",
    "gps": "GPS,2010-022A,2026-12-19T12:00:00.000000,2.00563,0.0097,55.0,10,20,30,0,U,36585,"
    "999,100,0.0,0.0,0",
    "geo": "GEO,2016-071A,2026-12-19T12:00:00.000000,1.00272,0.0002,0.05,10,20,30,0,U,41866,"
    "999,100,0.0,0.0,0",
    "molniya": "MOLNIYA,2004-005A,2026-12-19T12:00:00.000000,2.00610,0.72,63.4,10,270,30,0,U,"
    "28163,999,100,0.0,0.0,0",
    "mms": "MMS,2015-011C,2026-12-19T12:00:00.000000,0.28524,0.8205,28.0,10,270,330,0,U,40484,999,"
    "100,0.0,0.0,0",
    "tess": "TESS,2018-038A,2026-12-19T12:00:00.000000,0.0726,0.6,40,10,270,30,0,U,43435,999,"
    "100,0.0,0.0,0",
}


def _sat(name: str):  # type: ignore[no-untyped-def]
    record = parse_omm_csv(f"{HEADER}\n{ORBITS[name]}\n".encode())[0]
    return satrec(omm_fields(record)), Time(record.epoch.removesuffix("Z"), scale="utc")


def test_the_step_adapts_to_the_orbit() -> None:
    iss, _ = _sat("iss")
    assert period_s(iss) == pytest.approx(1440 / 15.49923112 * 60, rel=1e-3)
    assert default_step_s(iss) == pytest.approx(period_s(iss) / 50, rel=2e-3)  # about 111 s
    geo, _ = _sat("geo")
    assert default_step_s(geo) == 600.0  # the cap
    molniya, _ = _sat("molniya")
    # A fiftieth of a turn at perigee's angular rate, n sqrt(1 + e) / (1 - e)^1.5, and
    # shorter for a perigee above a low orbit's radius (by the fourth root of the ratio).
    perigee_km = molniya.a * molniya.radiusearthkm * 0.28
    assert default_step_s(molniya) == pytest.approx(
        period_s(molniya) / 50 * 0.28**1.5 / 1.72**0.5 * (6800 / perigee_km) ** 0.25, rel=1e-6
    )


@pytest.mark.parametrize("name", sorted(ORBITS))
def test_interpolation_stays_within_metres_of_sgp4(name: str) -> None:
    sat, epoch = _sat(name)
    eph = sample(sat, epoch, 48.0)
    # Checked independently of the ephemeris's own measurement, and at other points.
    i = np.arange(len(eph.t_s) - 1)
    for fraction in (0.1, 0.25, 0.5, 0.9):
        t = eph.t_s[i] + fraction * eph.step_s
        truth = propagate(sat, eph.start + t * u.s).r_km
        guess = hermite(
            eph.t_s[i],
            eph.r_km[i],
            eph.v_km_s[i],
            eph.t_s[i + 1],
            eph.r_km[i + 1],
            eph.v_km_s[i + 1],
            t,
        )
        error = float(np.linalg.norm(guess - truth, axis=1).max())
        assert error < 0.010, f"{name}: {error * 1000:.2f} m at {fraction} of a step"
        if fraction in (0.25, 0.5):
            assert error <= eph.interpolation_error_km
    assert eph.interpolation_error_km < 0.010


def test_the_rates_are_the_derivative_of_the_positions() -> None:
    """Not SGP4's velocity output, which leaves out the rates of its deep-space terms."""
    sat, epoch = _sat("tess")
    eph = sample(sat, epoch, 48.0)
    sgp4_v = propagate(sat, eph.start + eph.t_s * u.s).v_km_s
    assert np.linalg.norm(sgp4_v - eph.v_km_s, axis=1).max() > 0.005  # metres per second
    dt = 1.0
    numeric = (
        propagate(sat, eph.start + (eph.t_s + dt) * u.s).r_km
        - propagate(sat, eph.start + (eph.t_s - dt) * u.s).r_km
    ) / (2 * dt)
    assert np.abs(numeric - eph.v_km_s).max() < 2e-6  # rounding to mm/s


def test_the_window_is_covered() -> None:
    sat, epoch = _sat("iss")
    plain = sample(sat, epoch, 3.0)
    assert plain.start == epoch
    assert plain.t_s[0] == 0
    assert 3 * 3600 <= plain.t_s[-1] < 3 * 3600 + plain.step_s
    padded = sample(sat, epoch, 3.0, pad=True)
    half = period_s(sat) / 2
    assert (epoch - padded.start).to_value(u.s) == pytest.approx(half, abs=1e-3)
    assert padded.t_s[-1] >= 3 * 3600 + 2 * half


def test_the_served_times_are_the_sample_times() -> None:
    """The API rounds t_s to the millisecond: the step is whole milliseconds, so no sample is
    served off its real time (0.5 ms would be 4 m in low orbit)."""
    sat, epoch = _sat("iss")
    eph = sample(sat, epoch, 24.0, pad=True)
    assert eph.step_s == round(eph.step_s, 3)
    assert np.abs(np.round(eph.t_s, 3) - eph.t_s).max() < 1e-6


def test_the_sample_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    sat, epoch = _sat("iss")
    with pytest.raises(SampleLimitError, match="longer step"):
        sample(sat, epoch, 240.0, step_s=10.0)
    monkeypatch.setattr(ephemeris, "MAX_SAMPLES", 500)
    widened = sample(sat, epoch, 48.0)  # the default step widens instead
    assert len(widened.t_s) <= 500
    assert widened.step_s > default_step_s(sat)
    assert widened.t_s[-1] >= 48 * 3600


# ---------------------------------------------------------------- the endpoint


@pytest.fixture
def api(isolated_data_dir: Path) -> Iterator[TestClient]:
    celestrak = CelesTrak()
    celestrak.queue(FIXTURE)
    app = create_app(isolated_data_dir, transport=httpx.MockTransport(celestrak.handle))
    app.state.sleep = lambda _seconds: None
    with TestClient(app) as client:
        assert client.post("/v1/data/groups/stations/refresh").status_code == 200
        yield client


def test_the_ephemeris_endpoint(api: TestClient) -> None:
    body = api.get(
        "/v1/analysis/satellites/25544/ephemeris",
        params={"start": "2026-12-19T09:12:58Z", "hours": 3, "pad": "false"},
    ).json()
    assert body["element_set"]["object_name"] == "ISS (ZARYA)"
    assert body["frame"] == "TEME"
    assert body["start"].startswith("2026-12-19T09:12:58")
    assert body["step_s"] == pytest.approx(111.4, abs=0.1)
    count = len(body["t_s"])
    assert count == len(body["r_km"]) == len(body["v_km_s"])
    assert body["t_s"][-1] >= 3 * 3600
    assert 6700 < float(np.linalg.norm(body["r_km"][0])) < 6850
    assert 0 < body["interpolation_error_m"] < 10
    assert "SGP4" in body["model"]["propagator"]

    padded = api.get(
        "/v1/analysis/satellites/25544/ephemeris",
        params={"start": "2026-12-19T09:12:58Z", "hours": 3},
    ).json()
    assert padded["start"] < body["start"]  # half a period earlier
    assert len(padded["t_s"]) > count


def test_ephemeris_errors(api: TestClient) -> None:
    too_many = api.get(
        "/v1/analysis/satellites/25544/ephemeris", params={"hours": 240, "step_s": 10}
    )
    assert too_many.status_code == 422
    assert too_many.json()["detail"][0]["type"] == "too_many_samples"
    missing = api.get("/v1/analysis/satellites/1/ephemeris")
    assert missing.status_code == 404
    assert (
        api.get("/v1/analysis/satellites/25544/ephemeris", params={"hours": 0}).status_code == 422
    )


# ---------------------------------------------------------------- the browser's parity file


def _parity_script():  # type: ignore[no-untyped-def]
    path = ROOT / "services" / "api" / "scripts" / "derive_satellite_parity.py"
    spec = importlib.util.spec_from_file_location("derive_satellite_parity", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_parity_file_is_current() -> None:
    """packages/golden/satellite_parity.json is what the backend computes today; regenerate it
    with scripts/derive_satellite_parity.py when this fails."""
    script = _parity_script()
    committed = script.OUTPUT.read_text(encoding="utf-8")
    assert committed == script.render()
    data = json.loads(committed)
    assert data["norad_id"] == 25544
    assert data["interpolation_error_m"] / 1000 < data["tolerance"]["teme_km"]
