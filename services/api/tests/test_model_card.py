"""The model card stays in sync with the code that applies it."""

from __future__ import annotations

import re
from pathlib import Path

from aerospace_mcp.integrations import orbits as aerospace

from orbital.core import constants
from orbital.core.model_card import model_card

CORE = Path(constants.__file__).parent


def test_constants_are_aerospace_mcp_values() -> None:
    by_symbol = {c.symbol: c.value for c in model_card().constants}
    assert by_symbol["μ⊕"] == aerospace.MU_EARTH
    assert by_symbol["R⊕"] == aerospace.R_EARTH
    assert by_symbol["J2"] == aerospace.J2_EARTH
    assert by_symbol["ω⊕"] == aerospace.OMEGA_EARTH


def test_every_notice_and_validity_error_is_documented() -> None:
    documented = {limit.code for limit in model_card().validity_limits}
    source = (CORE / "validity.py").read_text() + (CORE / "service.py").read_text()
    notice_codes = set(re.findall(r'code="([a-z_]+)"', source))
    validity_errors = set(
        re.findall(r'DomainError\(\s*"([a-z_]+)"', (CORE / "validity.py").read_text())
    )
    assert notice_codes, "found no notice codes: has the code layout changed?"
    assert validity_errors == {
        "below_minimum_altitude",
        "outside_earth_soi",
        "mass_ratio_out_of_range",
    }
    assert (notice_codes | validity_errors) <= documented
    assert documented <= notice_codes | validity_errors, "the card documents a code nothing emits"


def test_every_feature_states_assumptions_and_omissions() -> None:
    for feature in model_card().features:
        assert feature.assumptions, feature.feature
        assert feature.not_modeled, feature.feature
