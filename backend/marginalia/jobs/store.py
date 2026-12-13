"""On-disk workspace for jobs — the single source of a job's live state.

Each job is a directory ``data/jobs/{id}/`` holding ``job.json`` (state, pages, paths) plus one
``page_{n}.png`` and the edited ``page_{n}.md`` text inside the record per page (docs/ARCHITECTURE.md
§6). No database: files survive restarts and are trivially inspectable.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from threading import RLock
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from marginalia.config import DATA_DIR, write_text_atomic
from marginalia.ingest.pdf import Notebook
from marginalia.ocr.engine import OCRSelection

# job_id reaches the filesystem from the URL, so it must be exactly the shape create() produces
# (uuid4().hex). Anything else (path separators, "..", absolute paths) is rejected — path-traversal guard.
JOB_ID_PATTERN = r"^[0-9a-f]{32}$"
_JOB_ID_RE = re.compile(JOB_ID_PATTERN)
JobStatus = Literal["pending", "running", "stopped", "done", "error"]

# A single local process can have multiple store instances. Serialize their job record mutations.
_JOB_MUTATION_LOCK = RLock()


class PageEditConflictError(ValueError):
    """The OCR state no longer permits the manual edit."""


class JobResumeConflictError(ValueError):
    """The saved job changed or needs an explicit OCR selection."""


def _validate_job_id(job_id: str) -> str:
    if not _JOB_ID_RE.fullmatch(job_id):
        raise ValueError(f"Invalid job id: {job_id!r}")
    return job_id


class JobPage(BaseModel):
    """One page of a job: its number, the (editable) transcription, and whether OCR finished it."""

    index: int
    markdown: str = ""
    done: bool = False


class JobRecord(BaseModel):
    """A job's full state, persisted as ``job.json``. The page images live beside it as PNG files."""

    job_id: str
    name: str
    source_rel_path: str
    status: JobStatus = "pending"
    pages: list[JobPage] = Field(default_factory=list)
    provider_id: str | None = None
    model: str | None = None
    account_id: str | None = None

    @property
    def binding(self) -> OCRSelection | None:
        """Return the saved provider selection when it is complete."""
        if self.provider_id is None or self.model is None:
            return None
        return OCRSelection(provider_id=self.provider_id, model=self.model, account_id=self.account_id)


class JobStore:
    """Reads and writes job workspaces under a root directory (default ``data/jobs``)."""

    def __init__(self, root: Path = DATA_DIR / "jobs") -> None:
        self._root = root

    def create(
        self, notebook: Notebook, binding: OCRSelection | None = None, *, status: JobStatus = "pending"
    ) -> JobRecord:
        """Create a job from a rendered notebook: persist the page images and the initial record."""
        job_id = uuid4().hex
        job_dir = self._job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        for page in notebook.pages:
            (job_dir / f"page_{page.index}.png").write_bytes(page.image_png)
        record = JobRecord(
            job_id=job_id,
            name=notebook.name,
            source_rel_path=notebook.source_rel_path,
            status=status,
            pages=[JobPage(index=page.index) for page in notebook.pages],
        )
        if binding is not None:
            record.provider_id = binding.provider_id
            record.model = binding.model
            record.account_id = binding.account_id
        self._write(record)
        return record

    def prepare_review(self, job_id: str) -> JobRecord:
        """Restore legacy jobs with no provider selection as paused or complete."""
        with _JOB_MUTATION_LOCK:
            record = self.load(job_id)
            if record.binding is None and record.status != "done":
                status: JobStatus = "done" if all(page.done for page in record.pages) else "stopped"
                if record.status != status:
                    record.status = status
                    self._write(record)
            return record

    def resume(self, expected: JobRecord, binding: OCRSelection | None = None) -> JobRecord:
        """Set a stopped or failed job pending, optionally with an explicit selection."""
        with _JOB_MUTATION_LOCK:
            record = self.load(expected.job_id)
            if record.status != expected.status or record.binding != expected.binding:
                raise JobResumeConflictError("The job changed. Reload Review before resuming OCR.")
            if record.status == "done":
                return record
            if record.status == "running" or (binding is not None and record.status == "pending"):
                raise JobResumeConflictError("Stop OCR before changing or resuming this job.")
            selection = binding or record.binding
            if selection is None:
                raise JobResumeConflictError("Choose a provider and model before resuming this job.")
            record.provider_id = selection.provider_id
            record.model = selection.model
            record.account_id = selection.account_id
            record.status = "pending"
            self._write(record)
            return record

    def load(self, job_id: str) -> JobRecord:
        """Read a job's record from disk."""
        return JobRecord.model_validate_json(self._record_path(job_id).read_text(encoding="utf-8"))

    def list_jobs(self) -> list[JobRecord]:
        """List every job record under the root directory (BE-13).

        Lets a job be rediscovered after a browser refresh, since today the id lives only in
        frontend memory. A directory that isn't a valid job (bad id shape, missing/corrupt
        ``job.json``) is skipped rather than raising, so one broken job doesn't break the whole
        listing. Ordering is by directory name (uuid4 hex — not chronological); callers that need
        recency should sort by a field on the record.
        """
        if not self._root.is_dir():
            return []
        records: list[JobRecord] = []
        for entry in sorted(self._root.iterdir()):
            if not entry.is_dir() or not _JOB_ID_RE.fullmatch(entry.name):
                continue
            try:
                records.append(self.load(entry.name))
            except (OSError, ValueError):
                continue
        return records

    def delete(self, job_id: str) -> bool:
        """Delete a job's entire workspace directory: ``job.json`` and every page PNG (BE-13).

        Keeps ``data/jobs/`` from growing unbounded (each job holds full-resolution page images).
        Returns ``True`` if the job existed and was removed, ``False`` if there was nothing to
        delete — idempotent, so callers can retry without checking existence first.
        """
        job_dir = self._job_dir(job_id)
        with _JOB_MUTATION_LOCK:
            if not job_dir.is_dir():
                return False
            shutil.rmtree(job_dir)
            return True

    def read_image(self, job_id: str, index: int) -> bytes:
        """Read one page's rendered PNG."""
        return self.page_image_path(job_id, index).read_bytes()

    def page_image_path(self, job_id: str, index: int) -> Path:
        """Filesystem path of a page's PNG (the API serves it as an image)."""
        return self._job_dir(job_id) / f"page_{index}.png"

    def set_status(self, job_id: str, status: JobStatus) -> JobRecord:
        """Update and persist a job's status."""
        with _JOB_MUTATION_LOCK:
            record = self.load(job_id)
            record.status = status
            self._write(record)
            return record

    def save_page_markdown(
        self,
        job_id: str,
        index: int,
        markdown: str,
        done: bool = False,
        *,
        expected_done: bool | None = None,
        expected_text: str | None = None,
    ) -> JobRecord:
        """Persist a page's transcription (from OCR or from a manual edit in the review UI)."""
        with _JOB_MUTATION_LOCK:
            record = self.load(job_id)
            for page in record.pages:
                if page.index == index:
                    if expected_done is not None:
                        if page.done != expected_done:
                            raise PageEditConflictError("OCR changed this page. Reload Review before editing it again.")
                        if not page.done and record.status in ("pending", "running"):
                            raise PageEditConflictError("Stop OCR or wait for this page to finish before editing.")
                        if page.markdown != expected_text:
                            if page.markdown == markdown:
                                return record
                            raise PageEditConflictError("Saved text changed. Reload Review before editing it again.")
                    page.markdown = markdown
                    page.done = done or page.done
                    self._write(record)
                    return record
            raise ValueError(f"Page {index} not found in job {job_id}")

    def _job_dir(self, job_id: str) -> Path:
        return self._root / _validate_job_id(job_id)

    def _record_path(self, job_id: str) -> Path:
        return self._job_dir(job_id) / "job.json"

    def _write(self, record: JobRecord) -> None:
        write_text_atomic(self._record_path(record.job_id), record.model_dump_json(indent=2))
