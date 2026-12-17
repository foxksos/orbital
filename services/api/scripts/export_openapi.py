"""Write the API's OpenAPI document to services/api/openapi.json.

The web app generates its TypeScript types from that file
(``pnpm --filter web gen:api``), and CI fails if either is stale.
"""

from pathlib import Path

from orbital.main import openapi_json

OUTPUT = Path(__file__).resolve().parents[1] / "openapi.json"

if __name__ == "__main__":
    OUTPUT.write_text(openapi_json(), encoding="utf-8")
    print(f"wrote {OUTPUT}")
