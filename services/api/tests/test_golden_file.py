"""The shared golden file parses and is internally consistent."""

from __future__ import annotations

import math

from golden_vectors import load_golden


def test_golden_file_parses_with_unique_ids() -> None:
    golden = load_golden()
    ids = [c.id for c in golden.cases]
    assert len(ids) == len(set(ids))
    assert golden.cases, "golden file has no cases"


def test_golden_constants_match_the_model_card() -> None:
    constants = load_golden().constants
    assert constants["mu_earth_m3s2"] == 3.986004418e14
    assert constants["r_earth_m"] == 6_378_137.0
    assert constants["j2_earth"] == 1.08262668e-3


def test_golden_expected_values_are_finite() -> None:
    for case in load_golden().cases:
        for field, value in (case.expected or {}).items():
            assert math.isfinite(value), f"{case.id}.{field} is not finite"
