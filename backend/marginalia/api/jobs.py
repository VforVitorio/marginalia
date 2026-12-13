"""Job lifecycle endpoints: create, fetch, page image, OCR stream (SSE), edit, export.

Thin router: each route delegates to the ingest / jobs / export services and shapes the response.
"""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from marginalia.api.chatgpt import require_chatgpt_local
from marginalia.api.deps import get_store
from marginalia.api.schemas import (
    CreateJobOut,
    ExportBody,
    ExportConflictBody,
    ExportCopyBody,
    ExportOut,
    JobOut,
    JobPageOut,
    PageEdit,
    ResumeJobBody,
    ScannedPdfOut,
    ScanOut,
)
from marginalia.api.sse import sse_stream
from marginalia.chatgpt_accounts import ChatGPTError
from marginalia.config import CHATGPT_PROVIDER_ID, load_settings
from marginalia.export.service import (
    ExportCollisionError,
    ExportConflictPreview,
    export_notes,
    preview_export_conflict,
    save_export_copy,
)
from marginalia.ingest.pdf import Notebook, load_notebook, render_pdf
from marginalia.ingest.scan import scan_pdfs
from marginalia.jobs.runner import get_runner, stop_runner, tail_job
from marginalia.jobs.store import JOB_ID_PATTERN, JobRecord, JobResumeConflictError, JobStore, PageEditConflictError
from marginalia.ocr.engine import OCRSelection, has_ocr_model
from marginalia.ocr.registry import ProviderSelectionError, engine_for_selection, provider_for_selection
from marginalia.structure.mapper import NoteSource

router = APIRouter()
_LOOPBACK_HOST = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", re.IGNORECASE)
ExportConflictJobId = Annotated[str, PathParam(pattern=JOB_ID_PATTERN, max_length=32)]


def _require_local_host(request: Request) -> None:
    if _LOOPBACK_HOST.fullmatch(request.headers.get("host", "")) is None:
        raise HTTPException(status_code=403, detail="Open Marginalia on localhost to compare or save an export copy.")


@router.get("/scan")
def scan() -> ScanOut:
    """List the PDFs under the configured Scribe scan folder, for the synced-folder import flow.

    Feeds the Import step: each entry's ``rel_path`` is what a later ``POST /jobs`` sends back to
    ingest that notebook (and carries the folder hierarchy to export). 400 if no scan folder is set.
    """
    root = _scan_root()
    pdfs = [ScannedPdfOut(rel_path=ref.rel_path, name=PurePosixPath(ref.rel_path).stem) for ref in scan_pdfs(root)]
    return ScanOut(pdfs=pdfs)


@router.post("/jobs")
async def create_job(
    request: Request,
    file: UploadFile | None = File(default=None),
    rel_path: str | None = Form(default=None),
    provider_id: str | None = Form(default=None),
    model: str | None = Form(default=None),
    account_id: str | None = Form(default=None),
    store: JobStore = Depends(get_store),
) -> CreateJobOut:
    """Create a job from an uploaded PDF (``file``) or a scanned one (``rel_path``)."""
    if provider_id == CHATGPT_PROVIDER_ID:
        require_chatgpt_local(request)
    binding = await run_in_threadpool(_import_binding, provider_id, model, account_id)
    notebook = await _notebook_from_request(file, rel_path)
    # BE-05: store.create writes every page PNG + job.json; off the loop so it can't stall live SSE streams.
    record = await run_in_threadpool(store.create, notebook, binding, status="pending" if binding else "stopped")
    return CreateJobOut(job_id=record.job_id, name=record.name, pages=len(record.pages))


def _import_binding(provider_id: str | None, model: str | None, account_id: str | None) -> OCRSelection | None:
    if provider_id is None and model is None and account_id is None:
        return None
    try:
        binding = OCRSelection.model_validate({"provider_id": provider_id, "model": model, "account_id": account_id})
        provider_for_selection(binding.provider_id, binding.account_id)
    except ValidationError:
        raise HTTPException(status_code=422, detail="Choose a valid OCR provider and model before importing.") from None
    except ProviderSelectionError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    return binding


@router.get("/jobs/{job_id}")
def get_job(job_id: str, store: JobStore = Depends(get_store)) -> JobOut:
    record = _load_or_404(store, job_id, for_review=True)
    return _job_out(record)


@router.get("/jobs/{job_id}/pages/{index}/image")
def get_page_image(job_id: str, index: int, store: JobStore = Depends(get_store)) -> FileResponse:
    _load_or_404(store, job_id)  # validates the job id (it builds a filesystem path) and that the job exists
    path = store.page_image_path(job_id, index)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Page image not found.")
    return FileResponse(path, media_type="image/png")


@router.get("/jobs/{job_id}/stream")
async def stream_job(
    job_id: str,
    request: Request,
    store: JobStore = Depends(get_store),
) -> StreamingResponse:
    """Send current page state and subscribe to the shared OCR runner."""
    record = _load_or_404(store, job_id)  # 404 for a missing/invalid job id before opening the stream
    if record.provider_id == CHATGPT_PROVIDER_ID:
        require_chatgpt_local(request)
    return StreamingResponse(sse_stream(tail_job(store, None, job_id)), media_type="text/event-stream")


@router.post("/jobs/{job_id}/stop")
async def stop_job(job_id: str, store: JobStore = Depends(get_store)) -> JobOut:
    """Stop the background OCR run and return the saved progress once it has stopped."""
    _load_or_404(store, job_id)
    record = await stop_runner(store, job_id)
    return _job_out(record)


@router.post("/jobs/{job_id}/resume")
async def resume_job(
    job_id: str, body: ResumeJobBody, request: Request, store: JobStore = Depends(get_store)
) -> JobOut:
    """Allow the stream to start OCR again for a stopped or failed job."""
    record = _load_or_404(store, job_id, for_review=True)
    if body.expected_binding != record.binding:
        raise HTTPException(status_code=409, detail="The job's OCR selection changed. Review it before resuming.")
    if record.status == "done":
        if body.selection is not None:
            raise HTTPException(status_code=409, detail="This OCR job is already complete.")
        return _job_out(record)
    _require_idle_job(record)
    if body.selection is not None and record.status == "pending":
        raise HTTPException(status_code=409, detail="Stop OCR before changing its provider or model.")
    selection = body.selection or record.binding
    if selection is None:
        raise HTTPException(status_code=409, detail="Choose a provider and model before resuming this job.")
    if CHATGPT_PROVIDER_ID in {record.provider_id, selection.provider_id}:
        require_chatgpt_local(request)
    try:
        await run_in_threadpool(_validate_resume_selection, selection, check_model=body.selection is not None)
        _require_idle_job(record)
        resumed = store.resume(record, body.selection)
    except (ChatGPTError, JobResumeConflictError, ProviderSelectionError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    return _job_out(resumed)


def _require_idle_job(record: JobRecord) -> None:
    if record.status == "running" or get_runner(record.job_id) is not None:
        raise HTTPException(status_code=409, detail="Stop OCR before changing or resuming this job.")


def _validate_resume_selection(selection: OCRSelection, *, check_model: bool) -> None:
    engine = engine_for_selection(selection.provider_id, selection.model, account_id=selection.account_id)
    if check_model and not has_ocr_model(selection.provider_id, selection.model, engine.models()):
        raise ProviderSelectionError("This OCR model is unavailable. Check the provider or select another model.")


@router.put("/jobs/{job_id}/pages/{index}")
def edit_page(
    job_id: str,
    index: int,
    body: PageEdit,
    store: JobStore = Depends(get_store),
) -> JobPageOut:
    _load_or_404(store, job_id)
    try:
        record = store.save_page_markdown(
            job_id, index, body.markdown, expected_done=body.expected_done, expected_text=body.expected_text
        )
    except PageEditConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except ValueError:
        raise HTTPException(status_code=404, detail="Page not found.") from None
    page = next(entry for entry in record.pages if entry.index == index)
    return _page_out(job_id, page.index, page.markdown, page.done)


@router.post("/jobs/{job_id}/export")
def export_job(job_id: str, body: ExportBody, store: JobStore = Depends(get_store)) -> ExportOut:
    source = _export_source(store, job_id, body.target_dir)
    try:
        written = export_notes([source], body.strategies, Path(body.vault_path))
    except ExportCollisionError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except ValueError:
        raise HTTPException(status_code=400, detail="Export path escapes the vault.") from None
    return ExportOut(written=[str(path) for path in written])


@router.post("/jobs/{job_id}/export/conflict", dependencies=[Depends(_require_local_host)])
def export_conflict(
    job_id: ExportConflictJobId, body: ExportConflictBody, response: Response, store: JobStore = Depends(get_store)
) -> ExportConflictPreview:
    """Compare the original and the generated transcript without changing either file."""
    source = _export_source(store, job_id, body.target_dir)
    try:
        preview = preview_export_conflict(source, _saved_export_vault())
    except ExportCollisionError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except ValueError:
        raise HTTPException(status_code=400, detail="Export path escapes the vault.") from None
    response.headers["Cache-Control"] = "no-store"
    return preview


@router.post("/jobs/{job_id}/export/copy", dependencies=[Depends(_require_local_host)])
def export_copy(job_id: ExportConflictJobId, body: ExportCopyBody, store: JobStore = Depends(get_store)) -> ExportOut:
    """Create the reviewed copy without replacing an existing note."""
    source = _export_source(store, job_id, body.target_dir)
    try:
        written = save_export_copy(source, Path(_saved_export_vault()), body.preview_token)
    except ExportCollisionError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except ValueError:
        raise HTTPException(status_code=400, detail="Export path escapes the vault.") from None
    return ExportOut(written=[str(written)])


def _saved_export_vault() -> str:
    vault_path = load_settings().vault_path
    if not vault_path or not vault_path.strip():
        raise HTTPException(status_code=409, detail="Save an export folder before comparing or saving a copy.")
    return vault_path


def _export_source(store: JobStore, job_id: str, target_dir: str) -> NoteSource:
    record = _load_or_404(store, job_id)
    if record.status not in ("stopped", "done"):
        raise HTTPException(status_code=409, detail="Complete or stop OCR before exporting.")
    if record.status == "stopped" and not any(page.done or page.markdown.strip() for page in record.pages):
        raise HTTPException(status_code=409, detail="There is no saved transcription to export.")
    return _note_source(record, target_dir)


async def _notebook_from_request(file: UploadFile | None, rel_path: str | None) -> Notebook:
    if file is not None:
        data = await file.read()
        filename = file.filename or "upload.pdf"
        try:
            # BE-05: PyMuPDF rasterizes every page (CPU-bound); off the loop so it can't stall live SSE streams.
            pages = await run_in_threadpool(render_pdf, data)
        # pymupdf raises FileDataError (a RuntimeError) / ValueError on a non-PDF — a client error, not a 500.
        except (ValueError, RuntimeError):
            raise HTTPException(status_code=400, detail="Could not read the PDF.") from None
        # Basename only: a loose upload must never define folders (that's target_dir's job), and a
        # crafted "../" filename must not reach the export path as a traversal.
        return Notebook(name=Path(filename).stem, source_rel_path=Path(filename).name, pages=pages)
    if rel_path:
        root = _scan_root()
        path = _safe_join(root, rel_path)
        # BE-05: load_notebook rasterizes the scanned PDF; off the loop so it can't stall live SSE streams.
        return await run_in_threadpool(load_notebook, path, root)
    raise HTTPException(status_code=400, detail="Provide a file or a rel_path.")


def _scan_root() -> Path:
    settings = load_settings()
    if not settings.scan_folder:
        raise HTTPException(status_code=400, detail="No scan folder configured.")
    return Path(settings.scan_folder)


def _safe_join(root: Path, rel_path: str) -> Path:
    """Resolve ``rel_path`` under ``root``, rejecting anything that escapes it (path traversal)."""
    target = (root / rel_path).resolve()
    if not target.is_relative_to(root.resolve()):
        raise HTTPException(status_code=400, detail="Path escapes the scan folder.")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="PDF not found.")
    return target


def _note_source(record: JobRecord, target_dir: str = "") -> NoteSource:
    rel = PurePosixPath(record.source_rel_path)
    mirror_dir = "" if str(rel.parent) == "." else str(rel.parent)
    # Scanned notebooks mirror their source folder; loose uploads use the user-chosen target folder.
    source_rel_dir = mirror_dir or target_dir.strip("/")
    return NoteSource(
        name=rel.stem,
        source_rel_dir=source_rel_dir,
        pages_markdown=[page.markdown for page in record.pages],
    )


def _job_out(record: JobRecord) -> JobOut:
    pages = [_page_out(record.job_id, page.index, page.markdown, page.done) for page in record.pages]
    return JobOut(
        job_id=record.job_id,
        name=record.name,
        status=record.status,
        pages=pages,
        provider_id=record.provider_id,
        model=record.model,
        account_id=record.account_id,
    )


def _page_out(job_id: str, index: int, markdown: str, done: bool) -> JobPageOut:
    return JobPageOut(
        index=index,
        image_url=f"/api/jobs/{job_id}/pages/{index}/image",
        markdown=markdown,
        done=done,
    )


def _load_or_404(store: JobStore, job_id: str, *, for_review: bool = False) -> JobRecord:
    try:
        return store.prepare_review(job_id) if for_review else store.load(job_id)
    except (FileNotFoundError, ValueError):  # missing job, or an invalid (path-traversal) job id
        raise HTTPException(status_code=404, detail="Job not found.") from None
