"""FastAPI dependency for the shared job store."""

from __future__ import annotations

from marginalia.jobs.store import JobStore

_store = JobStore()


def get_store() -> JobStore:
    """The process-wide job store (workspace under ``data/jobs``)."""
    return _store
