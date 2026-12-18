"""Kepler motion over time and sidereal time against the golden propagation vectors.

The browser animator (apps/web/src/physics) is held to the same file, so the
satellites it moves stay on the orbits the backend draws.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
from aerospace_mcp.integrations import frames

from orbital.core.kepler import Conic, eccentric_from_mean, mean_from_eccentric

GOLDEN = json.loads(
    (Path(__file__).resolve().parents[3] / "packages" / "golden" / "propagation.json").read_text()
)


def conic(elements: dict[str, float]) -> Conic:
    return Conic(
        elements["semi_major_axis_m"],
        elements["eccentricity"],
        math.radians(elements["inclination_deg"]),
        math.radians(elements["raan_deg"]),
        math.radians(elements["arg_periapsis_deg"]),
    )


@pytest.mark.parametrize("case", GOLDEN["kepler"], ids=lambda c: c["id"])
def test_state_at_time_matches_golden_over_ten_orbits(case: dict[str, Any]) -> None:
    orbit = conic(case["elements"])
    m0 = math.radians(case["elements"]["mean_anomaly_at_epoch_deg"])
    tolerance = case["tolerance"]
    assert orbit.period_s == pytest.approx(case["period_s"], rel=1e-12)
    for sample in case["samples"]:
        position, velocity = orbit.state_at_time(m0, sample["t_s"])
        assert position == pytest.approx(sample["position_m"], abs=tolerance["position_m"])
        assert velocity == pytest.approx(sample["velocity_ms"], abs=tolerance["velocity_ms"])


@pytest.mark.parametrize("e", [0.0, 0.0005, 0.3, 0.74, 0.95, 0.99])
@pytest.mark.parametrize("mean", [-7.0, -0.1, 0.0, 1e-9, 1.0, math.pi, 4.0, 25.0])
def test_kepler_solver_inverts_keplers_equation(mean: float, e: float) -> None:
    eccentric = eccentric_from_mean(mean, e)
    assert mean_from_eccentric(eccentric, e) == pytest.approx(mean, abs=1e-12)


@pytest.mark.parametrize("case", GOLDEN["gmst"], ids=lambda c: c["id"])
def test_aerospace_mcp_gmst_matches_golden(case: dict[str, Any]) -> None:
    """aerospace-mcp drops the IAU-1982 T² and T³ terms (its linear form); that costs
    under 1e-4° before 2050, far below anything the 3D view can show."""
    actual = math.degrees(frames._gmst_rad(case["utc"]))
    difference = math.remainder(actual - case["gmst_deg"], 360.0)
    assert abs(difference) < 1e-4
