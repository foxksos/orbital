from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import settings

from orbital.main import create_app

# Reproducible property tests: the same examples run locally and in CI.
settings.register_profile("orbital", derandomize=True, deadline=None, max_examples=150)
settings.load_profile("orbital")


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every test gets its own data directory; nothing is written to services/api/data."""
    directory = tmp_path / "data"
    monkeypatch.setenv("ORBITAL_DATA_DIR", str(directory))
    # No scheduled downloads in tests (test_catalog_api turns them on where wanted).
    monkeypatch.setenv("ORBITAL_AUTO_REFRESH", "0")
    return directory


@pytest.fixture
def client(isolated_data_dir: Path) -> Iterator[TestClient]:
    with TestClient(create_app(isolated_data_dir)) as test_client:
        yield test_client
