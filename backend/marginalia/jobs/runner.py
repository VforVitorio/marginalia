"""Run OCR independently of SSE connections and share progress with connected clients.

Each job has one background task. New subscribers receive a page snapshot before the
live events, and disconnecting removes only the subscriber. Stop cancels the shared task.

# ponytail: in-process registry (a module-level dict), fine for marginalia's single-user,
# single-worker posture (docs/ARCHITECTURE.md). A real broker (Redis pub/sub, a separate worker
# process) would replace this if marginalia ever became multi-worker or multi-user.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Final, cast

from marginalia.jobs.service import PAGE_TIMEOUT_S, run_ocr
from marginalia.jobs.store import JobRecord, JobStore
from marginalia.ocr.engine import OCREngine, OCRSelection
from marginalia.ocr.registry import ProviderSelectionError, engine_for_selection

# Marks the end of a runner's event stream for every subscriber. A plain ``object()`` (not a dict)
# so it can never collide with a real job event, which is always a dict with a "type" key.
_SENTINEL: Final[object] = object()


@dataclass
class RunnerState:
    """Track one OCR task, its current page, and the queues receiving its events."""

    task: asyncio.Task[None] = field(init=False)
    subscribers: set[asyncio.Queue[object]] = field(default_factory=set)
    active_page: int | None = None
    active_chunks: list[str] = field(default_factory=list)
    started: bool = False
    stopping: bool = False


_runners: dict[str, RunnerState] = {}


def get_runner(job_id: str) -> RunnerState | None:
    """Return the live runner for a job, or ``None`` if no OCR run is currently in flight for it."""
    return _runners.get(job_id)


def start_runner(
    store: JobStore,
    engine: OCREngine | OCRSelection,
    job_id: str,
    prompt: str | None = None,
    page_timeout: float = PAGE_TIMEOUT_S,
) -> RunnerState:
    """Start an OCR run or return the existing task, including while it is stopping."""
    existing = _runners.get(job_id)
    if existing is not None and not existing.task.done():
        return existing
    state = RunnerState()
    state.task = asyncio.create_task(_run_and_publish(store, engine, job_id, prompt, page_timeout, state))
    _runners[job_id] = state
    return state


async def stop_runner(store: JobStore, job_id: str) -> JobRecord:
    """Wait for cancellation and return the persisted state of the stopped job."""
    state = get_runner(job_id)
    if state is not None:
        if not state.stopping:
            state.stopping = True
            # A task cancelled before its coroutine starts cannot run its cleanup.
            if state.started:
                state.task.cancel()
        await asyncio.shield(state.task)
        return store.load(job_id)
    record = store.load(job_id)
    if record.status in ("pending", "running"):
        return store.set_status(job_id, "stopped")
    return record


async def _run_and_publish(
    store: JobStore,
    engine: OCREngine | OCRSelection,
    job_id: str,
    prompt: str | None,
    page_timeout: float,
    state: RunnerState,
) -> None:
    state.started = True
    try:
        if not state.stopping:
            try:
                if isinstance(engine, OCRSelection):
                    engine = await asyncio.to_thread(
                        engine_for_selection, engine.provider_id, engine.model, account_id=engine.account_id
                    )
                async with aclosing(run_ocr(store, engine, job_id, prompt, page_timeout)) as events:
                    async for event in events:
                        _track_page(state, event)
                        if state.stopping:
                            break
                        if event["type"] == "error":
                            event = {**event, "pages": _snapshot(store.load(job_id))}
                        _publish(state, event)
            except asyncio.CancelledError:
                if not state.stopping:
                    raise
            except ProviderSelectionError as error:
                stopped = store.set_status(job_id, "stopped")
                _publish(state, {"type": "job_stopped", "pages": _snapshot(stopped), "message": str(error)})
        if state.stopping:
            _publish_stopped(store, job_id, state)
    finally:
        _publish(state, _SENTINEL)
        current = _runners.get(job_id)
        if current is state:
            del _runners[job_id]


def _track_page(state: RunnerState, event: dict) -> None:
    if event["type"] == "page_started":
        state.active_page = event["index"]
        state.active_chunks.clear()
    elif event["type"] == "page_delta":
        state.active_chunks.append(event["text"])
    elif event["type"] == "page_done":
        state.active_page = None
        state.active_chunks.clear()


def _publish(state: RunnerState, event: object) -> None:
    for queue in state.subscribers:
        queue.put_nowait(event)


def _snapshot(record: JobRecord, state: RunnerState | None = None) -> list[dict]:
    active_page = state.active_page if state is not None else None
    prefix = "".join(state.active_chunks) if state is not None else ""
    return [
        {
            "index": page.index,
            "markdown": prefix if page.index == active_page else page.markdown,
            "done": page.done,
            "streaming": page.index == active_page,
        }
        for page in record.pages
    ]


def _publish_stopped(store: JobStore, job_id: str, state: RunnerState) -> None:
    if state.active_page is None:
        record = store.load(job_id)
    else:
        record = store.save_page_markdown(job_id, state.active_page, "".join(state.active_chunks))
    if record.status == "done":
        _publish(state, {"type": "job_done"})
    else:
        stopped = store.set_status(job_id, "stopped")
        _publish(state, {"type": "job_stopped", "pages": _snapshot(stopped)})


async def tail_job(store: JobStore, engine: OCREngine | None, job_id: str) -> AsyncGenerator[dict, None]:
    """Send current page state, then observe live OCR events until the run ends."""
    record = store.load(job_id) if engine is not None else store.prepare_review(job_id)
    if record.status == "stopped":
        yield {"type": "job_stopped", "pages": _snapshot(record)}
        return
    if record.status == "done":
        yield {"type": "job_snapshot", "pages": _snapshot(record)}
        yield {"type": "job_done"}
        return
    if record.status == "error":
        yield {"type": "error", "message": "OCR failed. Choose Retry OCR to try again.", "pages": _snapshot(record)}
        return

    state = get_runner(job_id)
    if state is None:
        binding = engine if engine is not None else record.binding
        if binding is None:
            yield {"type": "job_stopped", "pages": _snapshot(record)}
            return
        state = start_runner(store, binding, job_id)
    queue: asyncio.Queue[object] = asyncio.Queue()
    state.subscribers.add(queue)
    try:
        # Snapshot and subscription share an event-loop turn, so buffered deltas start
        # immediately after the prefix captured here.
        yield {"type": "job_snapshot", "pages": _snapshot(record, state)}
        while True:
            item = await queue.get()
            if item is _SENTINEL:
                return
            event = cast(dict, item)
            yield event
            if event["type"] in ("job_done", "job_stopped", "error"):
                return
    finally:
        state.subscribers.discard(queue)
