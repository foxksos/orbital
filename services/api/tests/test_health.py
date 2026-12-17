from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from orbital import __version__, dependencies


def test_health_reports_version_and_working_core(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "orbital-api"
    assert body["version"] == __version__
    assert body["native_core"] is True
    versions = {dep["name"]: dep["version"] for dep in body["dependencies"]}
    assert versions["aerospace-mcp"] == "0.2.0"
    assert versions["fastmcp"] == "4.2.10"


def test_health_is_degraded_when_core_is_unusable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("orbital.api.health.native_core_ok", lambda: False)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["native_core"] is False


def test_missing_package_version_is_none() -> None:
    assert dependencies.package_version("definitely-not-an-installed-package") is None
