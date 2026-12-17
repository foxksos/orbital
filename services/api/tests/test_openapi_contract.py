"""The committed openapi.json is the contract the web app's types come from."""

from __future__ import annotations

import json
from pathlib import Path

from orbital.main import openapi_json

COMMITTED = Path(__file__).resolve().parents[1] / "openapi.json"


def test_committed_openapi_matches_the_app() -> None:
    assert COMMITTED.read_text(encoding="utf-8") == openapi_json(), (
        "openapi.json is stale: run `uv run python scripts/export_openapi.py` in services/api, "
        "then `pnpm --filter web gen:api`"
    )


def test_health_documents_both_outcomes() -> None:
    operation = json.loads(openapi_json())["paths"]["/health"]["get"]
    assert operation["operationId"] == "getHealth"
    assert {"200", "503"} <= set(operation["responses"])
