"""SGP4 propagation, frames and passes, against published references."""

from __future__ import annotations

import re
from datetime import timedelta
from importlib.resources import files
from pathlib import Path

import httpx
import numpy as np
import pytest
from astropy import units as u
from astropy.time import Time
from sgp4.api import WGS72, Satrec
from sgp4.exporter import export_omm

from orbital.analysis import frames
from orbital.analysis.oem import OemError, parse_oem
from orbital.analysis.passes import find_passes, ground_track, sample_step_s
from orbital.analysis.propagation import PropagationError, omm_fields, propagate, satrec
from orbital.analysis.validation import compare, ric
from orbital.catalog.gp import parse_omm_csv

STATIONS = (Path(__file__).parent / "fixtures" / "celestrak_stations.csv").read_bytes()
ISS = parse_omm_csv(STATIONS)[0]
GREENWICH = frames.Station(51.4779, -0.0015, 46.0)


def _verification_cases() -> list[tuple[str, str, np.ndarray]]:
    """Vallado's SGP4 verification set, shipped with the sgp4 package:
    SGP4-VER.TLE (inputs) and tcppver.out (the reference C++ code's output)."""
    tles = files("sgp4").joinpath("SGP4-VER.TLE").read_text().splitlines()
    expected: dict[int, list[list[float]]] = {}
    satnum = None
    for line in files("sgp4").joinpath("tcppver.out").read_text().splitlines():
        if match := re.match(r"^\s*(\d+) xx", line):
            satnum = int(match.group(1))
            expected[satnum] = []
        elif satnum is not None and len(parts := line.split()) >= 7:
            expected[satnum].append([float(x) for x in parts[:7]])
    cases = []
    for i, line1 in enumerate(tles):
        if line1.startswith("1 "):
            line2 = tles[i + 1][:69]
            cases.append((line1, line2, np.array(expected[int(line1[2:7])])))
    return cases


def _omm(line1: str, line2: str) -> tuple[Satrec, dict[str, str]]:
    reference = Satrec.twoline2rv(line1, line2, WGS72)
    if not reference.intldesg.strip():  # a few test cases have none; it is not used
        reference.intldesg = "00001A"
    return reference, {k: str(v) for k, v in export_omm(reference, "TEST").items()}


def test_sgp4_matches_vallados_verification_vectors() -> None:
    """Every case through ORBITAL's own path: an OMM record in, absolute UTC times."""
    compared = 0
    for line1, line2, rows in _verification_cases():
        reference, fields = _omm(line1, line2)
        if reference.satnum == 33334:  # built to trigger error 3: rejected, as by the library
            with pytest.raises(PropagationError, match="perturbed eccentricity"):
                satrec(fields)
            continue
        sat = satrec(fields)
        times = Time(
            reference.jdsatepoch,
            reference.jdsatepochF + rows[:, 0] / 1440.0,
            format="jd",
            scale="utc",
        )
        states = propagate(sat, times)
        ok = states.ok
        assert ok.any()
        # OMM epochs carry microseconds, TLE epochs a day fraction: millimetres apart.
        np.testing.assert_allclose(states.r_km[ok], rows[ok, 1:4], atol=5e-5)  # 5 cm
        np.testing.assert_allclose(states.v_km_s[ok], rows[ok, 4:7], atol=5e-8)  # 0.05 mm/s
        compared += int(ok.sum())
    assert compared >= 700


def test_teme_to_itrs_matches_vallados_example() -> None:
    """Vallado et al. 2006, "Revisiting Spacetrack Report #3", satellite 5 at 3 days."""
    t = Time(["2004-04-06T07:51:28.386009"], scale="utc")
    r_teme = np.array([[5094.18016210, 6127.64465950, 6380.34453270]])
    v_teme = np.array([[-4.746131487, 0.785818041, 5.531931288]])
    itrf = frames.itrs(t, r_teme)[0]
    # Vallado's EOP for that day differ slightly from IERS's final values: 0.3 m.
    np.testing.assert_allclose(itrf, [-1033.4793830, 7901.2952754, 6380.3565958], atol=1e-3)
    r, v = frames.gcrs(t, r_teme, v_teme)
    np.testing.assert_allclose(r[0], [5102.50895790, 6123.01140070, 6378.13692820], atol=1e-5)
    np.testing.assert_allclose(v[0], [-4.743220157, 0.790536497, 5.533755727], atol=1e-7)


def test_geodetic_and_look_angles() -> None:
    where = frames.geodetic(np.array([[6378.137, 0.0, 0.0], [0.0, 0.0, 6356.7523142 + 100.0]]))
    np.testing.assert_allclose(where.lat_deg, [0.0, 90.0], atol=1e-9)
    np.testing.assert_allclose(where.height_km, [0.0, 100.0], atol=1e-6)
    station = frames.Station(0.0, 0.0, 0.0)
    overhead = frames.look_angles(station, np.array([[6378.137 + 400.0, 0.0, 0.0]]))
    assert overhead.elevation_deg[0] == pytest.approx(90.0)
    assert overhead.range_km[0] == pytest.approx(400.0)
    east = frames.look_angles(station, np.array([[6378.137, 1000.0, 0.0]]))
    assert east.azimuth_deg[0] == pytest.approx(90.0)
    assert east.elevation_deg[0] == pytest.approx(0.0, abs=1e-9)


def test_a_decayed_element_set_is_an_error() -> None:
    fields = omm_fields(ISS)
    fields["MEAN_MOTION"] = "17.5"  # below the Earth's surface
    with pytest.raises(PropagationError):
        propagate(satrec(fields), Time(ISS.epoch.removesuffix("Z"), scale="utc") + [0, 1] * u.day)


def test_passes_agree_with_a_one_second_scan() -> None:
    sat = satrec(omm_fields(ISS))
    start = Time(ISS.epoch.removesuffix("Z"), scale="utc")
    passes = find_passes(sat, GREENWICH, start, 0.5, 10.0)
    seconds = np.arange(0, 43_200)
    states = propagate(sat, start + seconds * u.s)
    look = frames.look_angles(GREENWICH, frames.itrs(states.times, states.r_km))
    above = look.elevation_deg >= 10.0
    rises = np.nonzero(~above[:-1] & above[1:])[0] + 1
    sets = np.nonzero(above[:-1] & ~above[1:])[0] + 1
    assert len(passes) == len(rises) == len(sets) >= 1
    for p, rise, set_ in zip(passes, rises, sets, strict=True):
        assert p.rise is not None
        assert p.set is not None
        assert (
            abs((p.rise - (start + rise * u.s).to_datetime(timezone=p.rise.tzinfo)).total_seconds())
            <= 1
        )
        assert (
            abs((p.set - (start + set_ * u.s).to_datetime(timezone=p.set.tzinfo)).total_seconds())
            <= 1
        )
        top = rise + int(np.argmax(look.elevation_deg[rise:set_]))
        assert p.max_elevation_deg == pytest.approx(look.elevation_deg[top], abs=0.01)
        assert p.duration_s is not None
        assert 60 < p.duration_s < 700  # an ISS pass above 10° lasts minutes


def test_a_window_that_starts_inside_a_pass() -> None:
    sat = satrec(omm_fields(ISS))
    start = Time(ISS.epoch.removesuffix("Z"), scale="utc")
    first = find_passes(sat, GREENWICH, start, 0.5, 10.0)[0]
    assert first.culmination is not None
    inside = Time(first.culmination) - 10 * u.s
    (p, *_) = find_passes(sat, GREENWICH, inside, 0.01, 10.0)
    assert p.rise is None  # already above 10° when the window opens
    assert p.set is not None
    assert p.duration_s is None


def test_ground_track() -> None:
    sat = satrec(omm_fields(ISS))
    start = Time(ISS.epoch.removesuffix("Z"), scale="utc")
    track = ground_track(sat, start, 93, 60)
    assert len(track) == 94
    assert track[1].time - track[0].time == timedelta(seconds=60)
    lats = [p.lat_deg for p in track]
    assert max(lats) == pytest.approx(51.6, abs=0.3)  # the ISS's inclination bounds its latitude
    assert min(lats) == pytest.approx(-51.6, abs=0.3)
    assert all(405 < p.height_km < 440 for p in track)
    assert 25 < sample_step_s(sat) < 45


# ---------------------------------------------------------------- an independent reference

OEM_TEXT = (Path(__file__).parent / "fixtures" / "iss_oem_excerpt.txt").read_text()


def test_parse_nasas_iss_ephemeris() -> None:
    oem = parse_oem(OEM_TEXT)
    assert (oem.originator, oem.creation_date) == ("NASA/JSC/FOD/TOPO", "2026-12-18T16:54:39.482")
    (segment,) = oem.segments
    assert (segment.object_name, segment.ref_frame, segment.time_system) == (
        "ISS",
        "EME2000",
        "UTC",
    )
    assert len(segment.times) == 361
    assert segment.times[0].isot == "2026-12-18T12:00:00.000"
    assert 6_700 < np.linalg.norm(segment.r_km[0]) < 6_850
    assert 7.5 < np.linalg.norm(segment.v_km_s[0]) < 7.8


def test_oems_orbital_cannot_use_are_refused() -> None:
    with pytest.raises(OemError, match="not a CCSDS OEM"):
        parse_oem("hello")
    with pytest.raises(OemError, match="UTC"):
        parse_oem(OEM_TEXT.replace("TIME_SYSTEM          = UTC", "TIME_SYSTEM          = TT"))
    with pytest.raises(OemError, match="no state vectors"):
        parse_oem(OEM_TEXT.split("COMMENT Source")[0])


def test_covariance_blocks_and_segments() -> None:
    first, rest = OEM_TEXT.split("META_START", 1)
    body = "META_START" + rest
    lines = body.splitlines()
    data_start = next(i for i, line in enumerate(lines) if line[:4].isdigit())
    two = "\n".join(
        [
            first + "\n".join(lines[: data_start + 3]),
            "COVARIANCE_START",
            "EPOCH = 2026-12-18T12:00:00.000",
            "1.0e-3",
            "COVARIANCE_STOP",
            "\n".join(lines[:data_start])
            + "\n"
            + "\n".join(lines[data_start + 3 : data_start + 5]),
        ]
    )
    oem = parse_oem(two)
    assert [len(s.times) for s in oem.segments] == [3, 2]


def test_ric_components() -> None:
    r_ref = np.array([[7000.0, 0.0, 0.0]])
    v_ref = np.array([[0.0, 7.5, 0.0]])
    radial, in_track, cross = ric(r_ref, v_ref, np.array([[7001.0, 2.0, -3.0]]))
    assert (radial[0], in_track[0], cross[0]) == pytest.approx((1.0, 2.0, -3.0))


def test_sgp4_agrees_with_nasas_iss_ephemeris_to_its_claimed_accuracy() -> None:
    """GP elements (CelesTrak, 2026-12-19T09:13Z) against NASA's own ISS ephemeris.

    SGP4 claims about a kilometre at epoch, growing by a few kilometres a day,
    almost all of it along the track."""
    comparison = compare(satrec(omm_fields(ISS)), parse_oem(OEM_TEXT))
    near = comparison.within(0.5)
    assert len(near.times) > 100
    assert near.distance_km.max() < 2.5
    assert np.sqrt(np.mean(near.distance_km**2)) < 1.2
    assert np.sqrt(np.mean(near.radial_km**2)) < 0.3
    assert np.sqrt(np.mean(near.cross_track_km**2)) < 0.4
    later = comparison.age_days >= 1.5
    assert later.any()
    assert np.sqrt(np.mean(comparison.in_track_km[later] ** 2)) > np.sqrt(
        np.mean(near.in_track_km**2)
    )  # the error grows with the element set's age, along the track


def test_the_analysis_commands(isolated_data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from orbital.cli import main

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "celestrak.org":
            return httpx.Response(200, content=STATIONS, headers={"content-type": "text/plain"})
        assert str(request.url).endswith("ISS.OEM_J2K_EPH.txt")
        return httpx.Response(
            200, content=OEM_TEXT.encode(), headers={"content-type": "text/plain"}
        )

    transport = httpx.MockTransport(answer)
    assert main(["analysis", "where", "25544"], transport) == 4  # nothing in the catalog yet
    assert main(["data", "refresh", "stations"], transport) == 0
    assert main(["analysis", "where", "25544", "--at", "2026-12-19T12:00:00"], transport) == 0
    out = capsys.readouterr().out
    assert "ISS (ZARYA) (25544): element set of 2026-12-19T09:12:58Z" in out
    assert "element set age 0.12 days" in out
    assert main(["analysis", "validate-iss"], transport) == 0
    out = capsys.readouterr().out
    assert "NASA ephemeris created 2026-12-18T16:54:39.482 by NASA/JSC/FOD/TOPO" in out
    assert "-1 to  +0" in out
    figure = isolated_data_dir / "iss-check.svg"
    assert main(["analysis", "validate-iss", "--figure", str(figure)], transport) == 0
    assert figure.read_bytes().startswith(b"<?xml")
    assert f"figure: {figure}" in capsys.readouterr().out
    png = isolated_data_dir / "iss-check.png"
    assert main(["analysis", "validate-iss", "--figure", str(png)], transport) == 0
    assert png.read_bytes().startswith(b"\x89PNG")
    assert main(["analysis", "validate-iss", "--figure", "iss.pdf"], transport) == 2
