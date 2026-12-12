"""Durable-persistence coverage for jobs/store.py: list/delete and atomic writes (#143).

Covers BE-13 (jobs are immortal: no list, no delete, no cleanup) and the job.json half of BE-12
(atomic writes). test_jobs.py already covers create/load/save_page_markdown/path-traversal; this
file is additive, not a replacement.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from threading import Event

import pytest

from marginalia import config
from marginalia.ingest.pdf import Notebook, Page
from marginalia.jobs.store import JobRecord, JobStore


def _notebook(name: str = "nb") -> Notebook:
    return Notebook(name=name, source_rel_path=f"{name}.pdf", pages=[Page(index=1, image_png=b"\x89PNGfake")])


def test_list_jobs_empty_when_root_missing(tmp_path) -> None:
    store = JobStore(root=tmp_path / "jobs")  # root directory never created
    assert store.list_jobs() == []


def test_list_jobs_returns_every_created_job(tmp_path) -> None:
    store = JobStore(root=tmp_path)
    first = store.create(_notebook("first"))
    second = store.create(_notebook("second"))
    listed_ids = {record.job_id for record in store.list_jobs()}
    assert listed_ids == {first.job_id, second.job_id}


def test_list_jobs_skips_directory_with_missing_job_json(tmp_path) -> None:
    store = JobStore(root=tmp_path)
    good = store.create(_notebook("good"))
    bad_dir = tmp_path / ("a" * 32)  # valid uuid4-hex shape, but empty — no job.json inside
    bad_dir.mkdir()
    records = store.list_jobs()
    assert [record.job_id for record in records] == [good.job_id]


def test_list_jobs_skips_corrupt_job_json(tmp_path) -> None:
    store = JobStore(root=tmp_path)
    good = store.create(_notebook("good"))
    bad_dir = tmp_path / ("b" * 32)
    bad_dir.mkdir()
    (bad_dir / "job.json").write_text("not valid json", encoding="utf-8")
    records = store.list_jobs()
    assert [record.job_id for record in records] == [good.job_id]


def test_list_jobs_ignores_non_job_entries(tmp_path) -> None:
    store = JobStore(root=tmp_path)
    good = store.create(_notebook("good"))
    (tmp_path / "not-a-job-id").mkdir()
    (tmp_path / "stray-file.txt").write_text("noise", encoding="utf-8")
    records = store.list_jobs()
    assert [record.job_id for record in records] == [good.job_id]


def test_delete_removes_job_directory(tmp_path) -> None:
    store = JobStore(root=tmp_path)
    record = store.create(_notebook())
    assert store.delete(record.job_id) is True
    assert not (tmp_path / record.job_id).exists()
    with pytest.raises(FileNotFoundError):
        store.load(record.job_id)


def test_delete_removed_job_is_absent_from_list(tmp_path) -> None:
    store = JobStore(root=tmp_path)
    keep = store.create(_notebook("keep"))
    gone = store.create(_notebook("gone"))
    store.delete(gone.job_id)
    assert [record.job_id for record in store.list_jobs()] == [keep.job_id]


def test_delete_is_idempotent_for_missing_job(tmp_path) -> None:
    store = JobStore(root=tmp_path)
    assert store.delete("a" * 32) is False


def test_delete_rejects_path_traversal_job_id(tmp_path) -> None:
    store = JobStore(root=tmp_path)
    for bad in ("../../etc", "..", "a/b", "nothex"):
        with pytest.raises(ValueError):
            store.delete(bad)


def test_write_atomic_cleans_up_after_failed_job_replace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = JobStore(root=tmp_path)
    record = store.create(_notebook())
    job_dir = tmp_path / record.job_id

    def reject_replace(src: Path, dst: Path) -> None:
        assert src.parent == dst.parent == job_dir
        raise OSError("could not replace job record")

    monkeypatch.setattr(config.os, "replace", reject_replace)

    with pytest.raises(OSError, match="could not replace job record"):
        store.save_page_markdown(record.job_id, 1, "won't be saved", done=True)

    reloaded = store.load(record.job_id)
    assert reloaded.pages[0].markdown == ""
    assert reloaded.pages[0].done is False
    assert {path.name for path in job_dir.iterdir()} == {"job.json", "page_1.png"}


@pytest.mark.parametrize("concurrent_update", ["page", "status"])
def test_concurrent_job_saves_preserve_both_updates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, concurrent_update: str
) -> None:
    store = JobStore(root=tmp_path)
    other_store = JobStore(root=tmp_path)
    notebook = _notebook()
    notebook.pages.append(Page(index=2, image_png=b"page-two"))
    job_id = store.create(notebook).job_id
    store.set_status(job_id, "running")

    first_write_ready = Event()
    release_first_write = Event()
    other_update_started = Event()
    original_write = store._write

    def pause_first_write(record: JobRecord) -> None:
        first_write_ready.set()
        assert release_first_write.wait(timeout=5)
        original_write(record)

    def update_from_other_thread() -> JobRecord:
        other_update_started.set()
        if concurrent_update == "page":
            return other_store.save_page_markdown(job_id, 2, "Second page")
        return other_store.set_status(job_id, "done")

    monkeypatch.setattr(store, "_write", pause_first_write)
    with ThreadPoolExecutor(max_workers=2) as workers:
        ocr_save = workers.submit(store.save_page_markdown, job_id, 1, "First page", done=True)
        try:
            assert first_write_ready.wait(timeout=5)
            other_save = workers.submit(update_from_other_thread)
            assert other_update_started.wait(timeout=5)
            # Give an unprotected update the opportunity to finish while OCR holds a stale snapshot.
            wait([other_save], timeout=0.1)
        finally:
            release_first_write.set()
        ocr_save.result(timeout=5)
        other_save.result(timeout=5)

    final = store.load(job_id)
    assert final.pages[0].markdown == "First page"
    assert final.pages[0].done
    if concurrent_update == "page":
        assert final.pages[1].markdown == "Second page"
        assert final.status == "running"
    else:
        assert final.status == "done"
