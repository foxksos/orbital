"""What every router that writes or downloads shares: the same-site rule,
the error shape, and a downloader wired to the app's settings."""

from __future__ import annotations

import math
import sqlite3
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status

from orbital.ingest import DisallowedURL, Downloader, FetchFailed, Refused


def problem(
    status_code: int, code: str, message: str, headers: dict[str, str] | None = None
) -> HTTPException:
    """An error in the API's one format: ``{"detail": [{"type", "loc", "msg"}]}``."""
    return HTTPException(status_code, [{"type": code, "loc": [], "msg": message}], headers=headers)


def same_site_only(request: Request) -> None:
    """Refuse what a browser sends on behalf of another site.

    ``Sec-Fetch-Site`` (forwarded by the web app's /api proxy) or an
    ``Origin`` that is not this host gives such requests away, so a web page
    elsewhere cannot change ORBITAL's data or make it download from a source.
    """
    fetch_site = request.headers.get("sec-fetch-site")
    origin = request.headers.get("origin")
    foreign_origin = origin is not None and urlsplit(origin).netloc != request.headers.get("host")
    if fetch_site in {"cross-site", "same-site"} or foreign_origin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            [{"type": "cross_site", "loc": [], "msg": "Requests from other sites are refused."}],
        )


def downloader_for(request: Request, conn: sqlite3.Connection) -> Downloader:
    state = request.app.state
    return Downloader(
        conn,
        state.data_dir,
        transport=getattr(state, "transport", None),
        sleep=getattr(state, "sleep", None) or time.sleep,
    )


def download_problem(error: Exception) -> HTTPException:
    """A download layer error as an HTTP error (a refusal says when to retry)."""
    if isinstance(error, Refused):
        wait = max(1, math.ceil(error.retry_at - time.time()))
        return problem(429, "source_refused", str(error), {"Retry-After": str(wait)})
    if isinstance(error, DisallowedURL):
        return problem(400, "disallowed_url", str(error))
    if isinstance(error, FetchFailed):
        return problem(502, "source_failed", str(error))
    return problem(502, "source_error", str(error))
