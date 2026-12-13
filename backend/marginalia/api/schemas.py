"""Pydantic request/response models for the ``/api`` contract (see AGENTS.md section 7)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from marginalia.jobs.store import JobStatus
from marginalia.ocr.engine import OCRSelection
from marginalia.structure.mapper import Strategy


class SettingsUpdate(BaseModel):
    """Partial settings update from the UI; unset fields are left unchanged."""

    vault_path: str | None = None
    scan_folder: str | None = None
    active_provider: str | None = None
    active_model: str | None = None
    active_provider_account_id: str | None = None
    strategies: list[str] | None = None


class ProviderOut(BaseModel):
    """Summary of one provider for the catalogue list (models omitted — fetched on demand)."""

    id: str
    display_name: str
    kind: str
    current_model: str | None
    models: list[str]


class ProvidersOut(BaseModel):
    """Full provider catalogue with the currently active provider id."""

    providers: list[ProviderOut]
    active: str | None


class ChatGPTAccountOut(BaseModel):
    """Public metadata for one saved registration."""

    id: str
    label: str
    signed_in: bool
    plan_enabled: bool


class ProviderStatus(BaseModel):
    """Live status of one provider as seen by the UI.

    ``state`` vocabulary: ``ready`` | ``no_model`` | ``unreachable`` | ``needs_key`` | ``invalid_key`` |
    ``key_store_unavailable`` | ``key_migration_pending`` | ``unknown``.
    ``hint`` is a human-readable next step shown when the provider is not ready.
    """

    id: str
    display_name: str
    kind: str
    reachable: bool
    models: list[str]
    current_model: str | None
    state: str
    hint: str
    requires_account: bool = False
    accounts: list[ChatGPTAccountOut] = Field(default_factory=list)
    model_names: dict[str, str] = Field(default_factory=dict)
    plan_notice: bool = False


class ProvidersStatusOut(BaseModel):
    """Live status for every configured provider."""

    providers: list[ProviderStatus]
    active: str | None = None
    active_account_id: str | None = None
    settings_readable: bool = True


class SelectProvider(BaseModel):
    """Request body for ``POST /providers/select``."""

    provider_id: str
    model: str | None = None
    account_id: str | None = None


class ChatGPTSignInBody(BaseModel):
    """Start a new registration or reauthorize an existing one."""

    account_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    reconsent: bool = False


class ChatGPTSignInStart(BaseModel):
    """Public browser URL and opaque attempt identifier."""

    attempt_id: str
    authorization_url: str


class ChatGPTSignInStatus(BaseModel):
    """Public result of a ChatGPT authorization attempt."""

    status: str
    message: str
    account_id: str | None


class ChatGPTSignOut(BaseModel):
    """Whether OpenAI confirmed revocation after local sign-out."""

    revocation_confirmed: bool


class PullBody(BaseModel):
    """Request body for ``POST /providers/{id}/pull`` and ``POST /providers/{id}/load``."""

    model: str


class KeyBody(BaseModel):
    """Request body for ``POST /providers/{id}/key``."""

    api_key: SecretStr


class ScannedPdfOut(BaseModel):
    """One PDF found in the scan folder: its path relative to the scan root and its notebook name."""

    rel_path: str
    name: str


class ScanOut(BaseModel):
    """Response for ``GET /scan``: the PDFs under the configured Scribe scan folder."""

    pdfs: list[ScannedPdfOut]


class CreateJobOut(BaseModel):
    """Response for ``POST /jobs``: the new job id and the number of pages detected."""

    job_id: str
    name: str
    pages: int


class JobPageOut(BaseModel):
    """One page as returned by the review API: its index, image URL, transcript, and done flag."""

    index: int
    image_url: str
    markdown: str
    done: bool


class JobOut(BaseModel):
    """Full job state as returned by ``GET /jobs/{id}``."""

    job_id: str
    name: str
    status: JobStatus
    pages: list[JobPageOut]
    provider_id: str | None = None
    model: str | None = None
    account_id: str | None = None


class ResumeJobBody(BaseModel):
    """Resume the displayed binding or replace it with an explicit selection."""

    model_config = ConfigDict(extra="forbid")

    expected_binding: OCRSelection | None
    selection: OCRSelection | None = None


class PageEdit(BaseModel):
    """Request body for ``PUT /jobs/{id}/pages/{index}``."""

    markdown: str
    expected_done: bool
    expected_text: str


class ExportBody(BaseModel):
    """Request body for ``POST /jobs/{id}/export``."""

    vault_path: str
    # BE-19: a validating Literal (not free-text str) — Pydantic 422s a typo'd strategy instead of
    # silently dropping it, so `jobs.py` no longer needs to `cast` the request body to `Strategy`.
    strategies: list[Strategy]
    target_dir: str = ""  # destination subfolder for loose uploads (ignored for scanned notebooks)


class ExportConflictBody(BaseModel):
    """Compare a blocked transcript in the folder saved in settings."""

    model_config = ConfigDict(extra="forbid")

    target_dir: str = ""


class ExportCopyBody(ExportConflictBody):
    """Confirm a previously reviewed export conflict."""

    preview_token: str = Field(pattern=r"^[a-f0-9]{64}$")


class ExportOut(BaseModel):
    """Response for ``POST /jobs/{id}/export``: absolute paths of the written Markdown files."""

    written: list[str]
