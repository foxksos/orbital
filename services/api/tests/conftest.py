from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from hypothesis import settings

from orbital.main import create_app

# Reproducible property tests: the same examples run locally and in CI.
settings.register_profile("orbital", derandomize=True, deadline=None, max_examples=150)
settings.load_profile("orbital")


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client
