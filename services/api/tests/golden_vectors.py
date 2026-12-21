"""Typed access to the shared golden vectors in packages/golden/transfers.json."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic import BaseModel, ConfigDict, model_validator

GOLDEN_FILE = Path(__file__).resolve().parents[3] / "packages" / "golden" / "transfers.json"

Kind = Literal[
    "hohmann",
    "bi_elliptic",
    "plane_change",
    "orbit_period",
    "j2_raan_drift",
    "j2_secular",
    "rocket_equation",
]


class Tolerance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    abs: float | None = None
    rel: float | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> Tolerance:
        if (self.abs is None) == (self.rel is None):
            raise ValueError("a tolerance is either abs or rel")
        return self


class GoldenCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    kind: Kind
    description: str
    inputs: dict[str, Any]
    expected: dict[str, float] | None = None
    tolerance: Tolerance | None = None
    expected_error: str | None = None
    implemented_by: Literal["aerospace-mcp", "orbital-core"]
    source: str

    @model_validator(mode="after")
    def outcome(self) -> GoldenCase:
        if (self.expected is None) == (self.expected_error is None):
            raise ValueError(f"{self.id}: exactly one of expected / expected_error")
        if self.expected is not None and self.tolerance is None:
            raise ValueError(f"{self.id}: expected values need a tolerance")
        return self

    def approx(self, field: str) -> Any:
        """``pytest.approx`` for one expected field, with this case's tolerance."""
        assert self.expected is not None
        assert self.tolerance is not None
        if self.tolerance.abs is not None:
            return pytest.approx(self.expected[field], abs=self.tolerance.abs)
        return pytest.approx(self.expected[field], rel=self.tolerance.rel)


class GoldenFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    description: str
    constants: dict[str, float]
    cases: list[GoldenCase]


@cache
def load_golden() -> GoldenFile:
    return GoldenFile.model_validate_json(GOLDEN_FILE.read_text(encoding="utf-8"))


def cases(kind: str, implemented_by: str) -> list[GoldenCase]:
    return [c for c in load_golden().cases if c.kind == kind and c.implemented_by == implemented_by]
