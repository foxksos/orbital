"""The assistant's event stream as a fixture shared with the web tests.

OpenAPI cannot describe Server-Sent Events, so the browser's event types are
written by hand. This test records one turn's stream (with volatile values
normalized) into packages/golden/assistant-stream.sse and fails when the
stream changes; the web suite parses the same file.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from fake_claude import FakeClaude, Reply, text, thinking, tool_use
from fastapi.testclient import TestClient

from orbital.main import create_app

FIXTURE = Path(__file__).resolve().parents[3] / "packages" / "golden" / "assistant-stream.sse"


def record() -> str:
    fake = FakeClaude(
        Reply(
            [
                thinking(),
                tool_use(
                    "toolu_1",
                    "hohmann_transfer",
                    {"initial_altitude_km": 300, "target_altitude_km": 35_786},
                ),
                tool_use(
                    "toolu_2",
                    "show_transfer",
                    {
                        "initial_altitude_km": 300,
                        "target_altitude_km": 35_786,
                        "strategy": "hohmann",
                    },
                ),
            ],
            "tool_use",
        ),
        Reply([text("A Hohmann transfer needs **3,892.6 m/s** in total.")]),
    )
    with TestClient(create_app(anthropic_client=fake.client())) as api:
        body = api.post("/v1/assistant/messages", json={"message": "300 km to GEO altitude?"}).text
    body = re.sub(r'"session_id":"[^"]+"', '"session_id":"SESSION"', body)
    return re.sub(r'"duration_ms":[0-9.]+', '"duration_ms":0.0', body)


def test_event_stream_matches_the_shared_fixture() -> None:
    recorded = record()
    if os.environ.get("ORBITAL_UPDATE_FIXTURES") == "1":
        FIXTURE.write_text(recorded, encoding="utf-8")
    assert FIXTURE.read_text(encoding="utf-8") == recorded, (
        "the assistant's events changed: update apps/web/src/assistant/events.ts, then run "
        "`ORBITAL_UPDATE_FIXTURES=1 uv run pytest tests/test_assistant_contract.py`"
    )


def test_fixture_covers_every_event_kind() -> None:
    names = re.findall(r"^event: (\w+)$", FIXTURE.read_text(encoding="utf-8"), re.MULTILINE)
    assert set(names) == {"session", "text", "tool_call", "tool_result", "scene", "done"}
    for line in FIXTURE.read_text(encoding="utf-8").splitlines():
        if line.startswith("data: "):
            json.loads(line[6:])
