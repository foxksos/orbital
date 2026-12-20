"""Ingestion from public sources: their rules, the download log and local copies."""

from orbital.ingest.downloader import (
    USER_AGENT,
    DisallowedURL,
    Downloader,
    FetchFailed,
    FetchResult,
    IngestError,
    Refused,
    SourceState,
    source_state,
)
from orbital.ingest.sources import POLICIES, SourcePolicy

__all__ = [
    "POLICIES",
    "USER_AGENT",
    "DisallowedURL",
    "Downloader",
    "FetchFailed",
    "FetchResult",
    "IngestError",
    "Refused",
    "SourcePolicy",
    "SourceState",
    "source_state",
]
