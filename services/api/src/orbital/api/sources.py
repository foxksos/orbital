"""Public data sources and the download log (read-only).

Downloads run from the ``orbital ingest`` command, never from a page view, so
these endpoints only report: each source's rules and current state, and the
log of what was downloaded, when and under what license.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from orbital.ingest import POLICIES, SourcePolicy, source_state
from orbital.storage import connect, database_path

router = APIRouter(prefix="/v1", tags=["data"])

Outcome = Literal["downloaded", "not_modified", "cached", "refused", "http_error", "network_error"]


class SourceRules(BaseModel):
    min_interval_s: float = Field(description="Least time between two requests to the source.")
    fresh_for_s: float = Field(description="A URL fetched more recently is served locally.")
    stop_statuses: list[int] = Field(description="HTTP statuses the source says not to retry.")
    stop_for_s: float
    server_error_pause_s: float = Field(description="Pause after an HTTP 5xx.")
    max_errors: int
    error_window_s: float


class SourceStatus(BaseModel):
    status: Literal["ready", "paused"]
    last_request_at: datetime | None
    paused_until: datetime | None
    paused_reason: str | None
    recent_errors: int


class Source(BaseModel):
    name: str
    title: str
    provides: str
    hosts: list[str]
    rules: SourceRules
    license: str
    citation: str
    rules_url: str
    notes: str
    state: SourceStatus


class SourcesResponse(BaseModel):
    sources: list[Source]


class Fetch(BaseModel):
    id: int
    source: str
    url: str
    requested_at: datetime
    outcome: Outcome
    http_status: int | None
    bytes: int | None
    sha256: str | None
    content_type: str | None
    license: str
    detail: str | None


class FetchesResponse(BaseModel):
    fetches: list[Fetch] = Field(description="Newest first.")
    total: int = Field(description="Entries matching the filter.")


def _when(seconds: float | None) -> datetime | None:
    return None if seconds is None else datetime.fromtimestamp(seconds, UTC)


def database(request: Request) -> Iterator[sqlite3.Connection]:
    """A connection to the app's database (migrated at startup)."""
    if getattr(request.app.state, "storage_error", None):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "ORBITAL's local storage is unavailable."
        )
    conn = connect(database_path(request.app.state.data_dir))
    try:
        yield conn
    finally:
        conn.close()


Database = Annotated[sqlite3.Connection, Depends(database)]


def _source(policy: SourcePolicy, conn: sqlite3.Connection, now: float) -> Source:
    state = source_state(conn, policy, now)
    return Source(
        name=policy.name,
        title=policy.title,
        provides=policy.provides,
        hosts=sorted(policy.hosts),
        rules=SourceRules(
            min_interval_s=policy.min_interval_s,
            fresh_for_s=policy.fresh_for_s,
            stop_statuses=sorted(policy.stop_statuses),
            stop_for_s=policy.stop_for_s,
            server_error_pause_s=policy.server_error_pause_s,
            max_errors=policy.max_errors,
            error_window_s=policy.error_window_s,
        ),
        license=policy.license,
        citation=policy.citation,
        rules_url=policy.rules_url,
        notes=policy.notes,
        state=SourceStatus(
            status="paused" if state.paused_until else "ready",
            last_request_at=_when(state.last_request_at),
            paused_until=_when(state.paused_until),
            paused_reason=state.paused_reason,
            recent_errors=state.recent_errors,
        ),
    )


@router.get(
    "/sources",
    operation_id="listSources",
    summary="Public data sources, their rules and their state",
    response_model=SourcesResponse,
)
def list_sources(conn: Database) -> SourcesResponse:
    now = time.time()
    return SourcesResponse(sources=[_source(p, conn, now) for p in POLICIES.values()])


@router.get(
    "/fetches",
    operation_id="listFetches",
    summary="The download log",
    response_model=FetchesResponse,
)
def list_fetches(
    conn: Database,
    source: Annotated[str | None, Query(description="Only this source.")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> FetchesResponse:
    where, params = ("WHERE source = ?", (source,)) if source else ("", ())
    total = conn.execute(f"SELECT count(*) FROM fetches {where}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM fetches {where} ORDER BY id DESC LIMIT ?", (*params, limit)
    ).fetchall()
    return FetchesResponse(
        fetches=[
            Fetch(
                id=row["id"],
                source=row["source"],
                url=row["url"],
                requested_at=datetime.fromtimestamp(row["requested_at"], UTC),
                outcome=row["outcome"],
                http_status=row["http_status"],
                bytes=row["bytes"],
                sha256=row["sha256"],
                content_type=row["content_type"],
                license=row["license"],
                detail=row["detail"],
            )
            for row in rows
        ],
        total=total,
    )
