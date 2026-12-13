"""API flow: settings, create-from-upload, fetch, page image, edit, export, and the OCR stream."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from starlette.types import Receive, Scope, Send

from marginalia.api.main import app
from marginalia.config import CLOUD_MODELS
from marginalia.credentials import CredentialStoreUnavailable
from marginalia.ocr.engine import EngineInfo

_FAKE_SELECTION = {"provider_id": "fake", "model": "m"}


class _FakeEngine:
    info = EngineInfo(id="fake", display_name="Fake", kind="local", current_model="m")

    def models(self) -> list[str]:
        return ["m"]

    async def transcribe_page(self, image_png: bytes, prompt: str) -> AsyncIterator[str]:
        yield "transcribed"


def _use_fake_engine(monkeypatch, engine: _FakeEngine | None = None) -> None:
    engine = engine or _FakeEngine()
    Path("providers.toml").write_text(
        '[[providers]]\nid="fake"\ndisplay_name="Fake"\nkind="local"\ndefault_model="m"\n'
        'base_url="http://127.0.0.1:1/v1"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("marginalia.ocr.registry.build_engine", lambda *_args, **_kwargs: engine)


def _one_page_pdf() -> bytes:
    doc = pymupdf.open()
    doc.new_page()
    data = doc.tobytes()
    doc.close()
    return data


def _create_stopped_lecture(client: TestClient, markdown: str) -> str:
    created = client.post("/api/jobs", files={"file": ("lecture.pdf", _one_page_pdf(), "application/pdf")})
    assert created.status_code == 200
    job_id = created.json()["job_id"]
    stopped = client.post(f"/api/jobs/{job_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "stopped"
    saved = client.put(
        f"/api/jobs/{job_id}/pages/1",
        json={"markdown": markdown, "expected_done": False, "expected_text": ""},
    )
    assert saved.status_code == 200
    assert saved.json()["markdown"] == markdown
    return job_id


def test_full_api_flow(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)  # isolate data/ and providers.toml under tmp
    _use_fake_engine(monkeypatch)
    client = TestClient(app)

    assert client.get("/api/settings").json()["strategies"] == ["mirror"]
    vault = str(tmp_path / "vault")
    assert client.put("/api/settings", json={"vault_path": vault}).json()["vault_path"] == vault

    created = client.post(
        "/api/jobs", files={"file": ("notes.pdf", _one_page_pdf(), "application/pdf")}, data=_FAKE_SELECTION
    ).json()
    job_id = created["job_id"]
    assert created["pages"] == 1

    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["pages"][0]["image_url"].endswith(f"/api/jobs/{job_id}/pages/1/image")

    image = client.get(f"/api/jobs/{job_id}/pages/1/image")
    assert image.status_code == 200
    assert image.content.startswith(b"\x89PNG")

    assert '"type": "job_done"' in client.get(f"/api/jobs/{job_id}/stream").text
    edit = {"markdown": "# Edited", "expected_done": True, "expected_text": "transcribed"}
    assert client.put(f"/api/jobs/{job_id}/pages/1", json=edit).status_code == 200
    assert client.get(f"/api/jobs/{job_id}").json()["pages"][0]["markdown"] == "# Edited"

    written = client.post(f"/api/jobs/{job_id}/export", json={"vault_path": vault, "strategies": ["mirror"]}).json()[
        "written"
    ]
    assert written
    assert Path(written[0]).read_text(encoding="utf-8")


def test_unknown_job_is_404(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app)
    assert client.get("/api/jobs/does-not-exist").status_code == 404


def test_select_provider_rejects_blank_model(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _use_fake_engine(monkeypatch)
    client = TestClient(app)

    response = client.post("/api/providers/select", json={"provider_id": "fake", "model": "   "})

    assert response.status_code == 422
    settings = client.get("/api/settings").json()
    assert settings["active_provider"] is None
    assert settings["active_model"] is None


def test_scan_lists_pdfs_in_scan_folder(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app)

    # No scan folder configured yet → 400 (not a 404 or a silent empty list).
    assert client.get("/api/scan").status_code == 400

    scan_root = tmp_path / "scribe"
    (scan_root / "Math").mkdir(parents=True)
    (scan_root / "Math" / "Calculus.pdf").write_bytes(_one_page_pdf())
    (scan_root / "loose.pdf").write_bytes(_one_page_pdf())
    client.put("/api/settings", json={"scan_folder": str(scan_root)})

    pdfs = client.get("/api/scan").json()["pdfs"]
    listed = {entry["rel_path"]: entry["name"] for entry in pdfs}
    assert listed == {"Math/Calculus.pdf": "Calculus", "loose.pdf": "loose"}


def test_loose_upload_exports_under_target_dir(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _use_fake_engine(monkeypatch)
    client = TestClient(app)
    vault = str(tmp_path / "vault")
    job_id = client.post(
        "/api/jobs", files={"file": ("memo.pdf", _one_page_pdf(), "application/pdf")}, data=_FAKE_SELECTION
    ).json()["job_id"]
    assert '"type": "job_done"' in client.get(f"/api/jobs/{job_id}/stream").text
    written = client.post(
        f"/api/jobs/{job_id}/export",
        json={"vault_path": vault, "strategies": ["mirror"], "target_dir": "inbox"},
    ).json()["written"]
    assert any("inbox" in path and path.endswith("memo.md") for path in written)


def test_separate_scanned_job_exports_preserve_both_transcripts_and_the_index(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app)
    scan_root = tmp_path / "scribe"
    scanned_folder = scan_root / "Algebra"
    scanned_folder.mkdir(parents=True)
    pdf = _one_page_pdf()
    (scanned_folder / "Algebra.pdf").write_bytes(pdf)
    (scanned_folder / "Leccion 2.pdf").write_bytes(pdf)
    assert client.put("/api/settings", json={"scan_folder": str(scan_root)}).status_code == 200
    vault = tmp_path / "vault"
    index = vault / "Algebra" / "Algebra (index).md"
    first_note = vault / "Algebra" / "Algebra.md"
    first_note_bytes = b""

    for name in ("Algebra", "Leccion 2"):
        created = client.post("/api/jobs", data={"rel_path": f"Algebra/{name}.pdf"})
        assert created.status_code == 200
        job_id = created.json()["job_id"]
        stopped = client.post(f"/api/jobs/{job_id}/stop")
        assert stopped.status_code == 200
        assert stopped.json()["status"] == "stopped"
        edited = client.put(
            f"/api/jobs/{job_id}/pages/1",
            json={"markdown": f"Transcript of {name}", "expected_done": False, "expected_text": ""},
        )
        assert edited.status_code == 200
        exported = client.post(
            f"/api/jobs/{job_id}/export",
            json={"vault_path": str(vault), "strategies": ["wikilinks"]},
        )
        assert exported.status_code == 200
        note = vault / "Algebra" / f"{name}.md"
        assert [Path(path) for path in exported.json()["written"]] == [note, index]
        assert f"Transcript of {name}" in note.read_text(encoding="utf-8")
        if note == first_note:
            first_note_bytes = first_note.read_bytes()

    assert first_note.read_bytes() == first_note_bytes
    assert index.read_text(encoding="utf-8").splitlines()[1:-1] == ["- [[Algebra]]", "- [[Leccion 2]]"]


@pytest.mark.parametrize(
    "existing",
    [
        b"# My own transcript\r\n",
        b"---\r\nsource: Math/lecture\r\npages: 1\r\n---\r\n\r\n",
        b"---\r\nsource: Math/lecture\r\npages: 2\r\n---\r\n\r\n## Page 1\r\n\r\nMy text\r\n\r\n",
        b"---\nsource: Math/lecture\npages: 1\n---\n\n## Page 1\n\nLegacy transcript\n\n",
        b"---\nsource: Math/lecture\npages: 1\n---\n\n<!-- marginalia:transcript -->\n\n## Page 1\n\nLegacy\n\n",
    ],
)
def test_export_returns_conflict_for_existing_vault_note(tmp_path, monkeypatch, existing: bytes) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app)
    vault = tmp_path / "vault"
    folder = vault / "Math"
    folder.mkdir(parents=True)
    note = folder / "lecture.md"
    note.write_bytes(existing)
    job_id = _create_stopped_lecture(client, "Transcript to preserve")

    response = client.post(
        f"/api/jobs/{job_id}/export",
        json={"vault_path": str(vault), "strategies": ["wikilinks"], "target_dir": "Math"},
    )

    assert response.status_code == 409
    assert "Math/lecture.md" in response.json()["detail"]
    assert note.read_bytes() == existing
    assert list(folder.iterdir()) == [note]


def test_reexport_preserves_transcript_edited_in_vault(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app)
    vault = tmp_path / "vault"
    folder = vault / "Math"
    note = folder / "lecture.md"
    index = folder / "Math.md"
    job_id = _create_stopped_lecture(client, "original transcript")
    url = f"/api/jobs/{job_id}/export"
    payload = {"vault_path": str(vault), "strategies": ["wikilinks"], "target_dir": "Math"}

    first_export = client.post(url, json=payload)
    assert first_export.status_code == 200
    assert [Path(path) for path in first_export.json()["written"]] == [note, index]
    original = note.read_bytes()
    assert b"<!-- marginalia:transcript sha256=" in original
    assert b"original transcript" in original

    assert client.post(url, json=payload).status_code == 200
    assert note.read_bytes() == original
    index_bytes = index.read_bytes()
    edited = original + b"\n# Annotation added in Obsidian\n"
    note.write_bytes(edited)

    response = client.post(url, json=payload)

    assert response.status_code == 409
    assert "Math/lecture.md" in response.json()["detail"]
    assert note.read_bytes() == edited
    assert index.read_bytes() == index_bytes


def test_preview_and_copy_preserve_original_and_index(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1")
    folder = tmp_path / "vault" / "Math"
    folder.mkdir(parents=True)
    note = folder / "lecture.md"
    index = folder / "Math.md"
    occupied = folder / "lecture (copy).md"
    note.write_bytes(b"# Original\r\nMy edited note\r\n")
    index.write_bytes(b"# My index\n")
    occupied.write_bytes(b"# An earlier copy\n")
    files_before = {path: path.read_bytes() for path in folder.iterdir()}
    job_id = _create_stopped_lecture(client, "New transcript")
    url = f"/api/jobs/{job_id}/export"
    body = {"vault_path": str(folder.parent), "strategies": ["mirror", "wikilinks"], "target_dir": "Math"}
    assert client.post(url, json=body).status_code == 409
    assert client.put("/api/settings", json={"vault_path": str(folder.parent)}).status_code == 200

    response = client.post(f"{url}/conflict", json={"target_dir": "Math"})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    preview = response.json()
    assert preview["vault_path"] == str(folder.parent)
    assert preview["path"] == "Math/lecture.md"
    assert preview["copy_path"] == "Math/lecture (copy 2).md"
    assert preview["existing"].encode("utf-8") == files_before[note]
    assert "New transcript" in preview["generated"]
    assert "-My edited note" in preview["diff"]
    assert "+New transcript" in preview["diff"]
    assert {path: path.read_bytes() for path in folder.iterdir()} == files_before

    copy = folder.parent / preview["copy_path"]
    confirmation = {"target_dir": "Math", "preview_token": preview["token"]}
    saved = client.post(f"{url}/copy", json=confirmation)
    assert saved.status_code == 200
    assert saved.json()["written"] == [str(copy)]
    assert copy.read_bytes() == preview["generated"].encode("utf-8")
    assert all(path.read_bytes() == data for path, data in files_before.items())
    assert client.post(f"{url}/copy", json=confirmation).status_code == 409
    assert set(folder.iterdir()) == {*files_before, copy}


@pytest.mark.parametrize("changed", ["existing", "generated", "copy_path"])
def test_copy_refuses_stale_preview(tmp_path, monkeypatch, changed) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app, base_url="http://localhost:8000")
    vault = tmp_path / "vault"
    vault.mkdir()
    note = vault / "lecture.md"
    note.write_text("Existing note", encoding="utf-8")
    job_id = _create_stopped_lecture(client, "Initial transcription")
    job_url = f"/api/jobs/{job_id}"
    assert client.put("/api/settings", json={"vault_path": str(vault)}).status_code == 200
    preview = client.post(f"{job_url}/export/conflict", json={}).json()
    if changed == "existing":
        note.write_text("Edited after preview", encoding="utf-8")
    elif changed == "generated":
        edited = client.put(
            f"{job_url}/pages/1",
            json={"markdown": "New edit", "expected_done": False, "expected_text": "Initial transcription"},
        )
        assert edited.status_code == 200
    elif changed == "copy_path":
        (vault / preview["copy_path"]).write_text("Someone else's copy", encoding="utf-8")
    files_before = {path: path.read_bytes() for path in vault.iterdir()}

    stale = client.post(f"{job_url}/export/copy", json={"preview_token": preview["token"]})

    assert stale.status_code == 409
    assert {path: path.read_bytes() for path in vault.iterdir()} == files_before
    fresh = client.post(f"{job_url}/export/conflict", json={})
    assert fresh.status_code == 200
    assert fresh.json()["token"] != preview["token"]


def test_export_copy_refuses_preview_of_previous_vault(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1")
    first, second = tmp_path / "first", tmp_path / "second"
    original = b"# Same note in both folders\n"
    for folder in (first, second):
        folder.mkdir()
        (folder / "lecture.md").write_bytes(original)
    job_id = _create_stopped_lecture(client, "New transcription")
    url = f"/api/jobs/{job_id}/export"
    assert client.put("/api/settings", json={"vault_path": str(first)}).status_code == 200
    preview = client.post(f"{url}/conflict", json={}).json()
    assert preview["vault_path"] == str(first)

    assert client.put("/api/settings", json={"vault_path": str(second)}).status_code == 200
    assert client.post(f"{url}/copy", json={"preview_token": preview["token"]}).status_code == 409
    for folder in (first, second):
        assert {file.name: file.read_bytes() for file in folder.iterdir()} == {"lecture.md": original}
    fresh = client.post(f"{url}/conflict", json={}).json()
    assert fresh["vault_path"] == str(second)
    assert fresh["token"] != preview["token"]
    assert fresh["existing"] == preview["existing"]
    assert fresh["generated"] == preview["generated"]


@pytest.mark.parametrize("target_dir", ["../vault", "../other", "nested\\other", "C:notes"])
def test_export_conflict_routes_reject_invalid_subfolders(tmp_path, monkeypatch, target_dir: str) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1")
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "lecture.md").write_text("Existing note", encoding="utf-8")
    job_id = _create_stopped_lecture(client, "New transcription")
    url = f"/api/jobs/{job_id}/export"
    assert client.put("/api/settings", json={"vault_path": str(vault)}).status_code == 200
    body = {"target_dir": target_dir}
    assert client.post(f"{url}/conflict", json=body).status_code == 400
    assert client.post(f"{url}/copy", json={**body, "preview_token": "0" * 64}).status_code == 400
    assert sorted(path.name for path in vault.iterdir()) == ["lecture.md"]


@pytest.mark.parametrize("endpoint", ["conflict", "copy"])
def test_export_conflict_routes_require_a_saved_folder_and_reject_body_paths(tmp_path, monkeypatch, endpoint) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1")
    vault = tmp_path / "vault"
    vault.mkdir()
    job_id = _create_stopped_lecture(client, "New transcription")
    url = f"/api/jobs/{job_id}/export/{endpoint}"
    request = {"preview_token": "0" * 64} if endpoint == "copy" else {}
    missing_folder = client.post(url, json=request)
    assert missing_folder.status_code == 409
    assert "Save an export folder" in missing_folder.json()["detail"]
    assert client.post(url, json={**request, "vault_path": str(vault)}).status_code == 422
    assert list(vault.iterdir()) == []


@pytest.mark.parametrize("endpoint", ["conflict", "copy"])
def test_export_copy_routes_reject_nonlocal_http_hosts(tmp_path, monkeypatch, endpoint) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app, base_url="http://example.test")
    vault = tmp_path / "vault"
    vault.mkdir()
    job_id = _create_stopped_lecture(client, "New transcription")
    assert client.put("/api/settings", json={"vault_path": str(vault)}).status_code == 200
    response = client.post(
        f"/api/jobs/{job_id}/export/{endpoint}",
        json={"preview_token": "0" * 64} if endpoint == "copy" else {},
    )
    assert response.status_code == 403
    assert list(vault.iterdir()) == []


@pytest.mark.parametrize("endpoint", ["conflict", "copy"])
@pytest.mark.parametrize("job_id", ["a" * 31, "a" * 33, "A" * 32, "a" * 31 + "-", "a" * 32 + "%0A"])
def test_export_conflict_routes_validate_job_id_before_store_access(tmp_path, monkeypatch, endpoint, job_id) -> None:
    monkeypatch.chdir(tmp_path)

    def unexpected_load(*args: object) -> None:
        pytest.fail("The route attempted to load an invalid job ID.")

    monkeypatch.setattr("marginalia.jobs.store.JobStore.load", unexpected_load)
    client = TestClient(app, base_url="http://127.0.0.1")
    response = client.post(
        f"/api/jobs/{job_id}/export/{endpoint}",
        json={"preview_token": "0" * 64} if endpoint == "copy" else {},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["path", "job_id"]


@pytest.mark.parametrize("linked_folder", [False, True])
def test_conflict_preview_refuses_linked_destination(tmp_path, monkeypatch, linked_folder) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1")
    vault = tmp_path / "vault"
    real_folder = vault / "real"
    real_folder.mkdir(parents=True)
    original = real_folder / "lecture.md"
    original.write_text("Original note", encoding="utf-8")
    link = vault / ("linked" if linked_folder else "lecture.md")
    try:
        link.symlink_to(real_folder if linked_folder else original, target_is_directory=linked_folder)
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        pytest.skip("Creating symlinks requires an additional Windows privilege")
    job_id = _create_stopped_lecture(client, "New transcription")
    url = f"/api/jobs/{job_id}/export"
    assert client.put("/api/settings", json={"vault_path": str(vault)}).status_code == 200
    body = {"target_dir": "linked" if linked_folder else ""}
    assert client.post(f"{url}/conflict", json=body).status_code == 409
    assert client.post(f"{url}/copy", json={**body, "preview_token": "0" * 64}).status_code == 409
    assert original.read_text(encoding="utf-8") == "Original note"
    assert sorted(vault.iterdir()) == sorted((real_folder, link))
    assert list(real_folder.iterdir()) == [original]


@pytest.mark.parametrize(
    ("blocked", "destination"),
    [("lecture.md", "Math/lecture.md"), ("Math", "Math/lecture.md"), ("Math.md", "Math/Math.md")],
)
def test_export_returns_conflict_for_circular_symlinks(tmp_path, monkeypatch, blocked: str, destination: str) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app)
    vault = tmp_path / "vault"
    folder = vault / "Math"
    if blocked == "Math":
        vault.mkdir()
        link = folder
    else:
        folder.mkdir(parents=True)
        link = folder / blocked
    try:
        link.symlink_to(link, target_is_directory=blocked == "Math")
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        pytest.skip("Creating symlinks requires an additional Windows privilege")

    fallback = folder / "Math (index).md"
    if blocked == "Math.md":
        fallback.write_bytes(b"# A user note\n")
    job_id = _create_stopped_lecture(client, "Saved transcript")

    response = client.post(
        f"/api/jobs/{job_id}/export",
        json={"vault_path": str(vault), "strategies": ["wikilinks"], "target_dir": "Math"},
    )

    assert response.status_code == 409
    assert destination in response.json()["detail"]
    assert link.is_symlink()
    if blocked == "Math.md":
        assert fallback.read_bytes() == b"# A user note\n"
        assert sorted(folder.iterdir()) == sorted((link, fallback))
    else:
        assert list(link.parent.iterdir()) == [link]


def test_export_rejects_unknown_strategy(tmp_path, monkeypatch) -> None:
    """BE-19: a typo'd strategy (free text) must 422, not silently export mirror-only."""
    monkeypatch.chdir(tmp_path)
    client = TestClient(app)
    vault = str(tmp_path / "vault")
    job_id = client.post("/api/jobs", files={"file": ("n.pdf", _one_page_pdf(), "application/pdf")}).json()["job_id"]
    response = client.post(
        f"/api/jobs/{job_id}/export",
        json={"vault_path": vault, "strategies": ["wikilnks"]},  # typo
    )
    assert response.status_code == 422


def test_corrupt_settings_json_falls_back_instead_of_500ing(tmp_path, monkeypatch) -> None:
    """BE-12: a malformed settings.json must be handled, not surfaced as an unhandled 500."""
    monkeypatch.chdir(tmp_path)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "settings.json").write_text("{not valid json", encoding="utf-8")
    client = TestClient(app)
    response = client.get("/api/settings")
    assert response.status_code == 200
    assert response.json()["strategies"] == ["mirror"]  # defaults, not a crash


def test_providers_status_reports_state(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="ollama"\ndisplay_name="Ollama"\nkind="local"\nbase_url="http://127.0.0.1:1"\n\n'
        '[[providers]]\nid="gemini"\ndisplay_name="Gemini"\nkind="cloud"\nbase_url="https://x/v1"\napi_key="PUT_YOUR_KEY"\n\n'
        '[[providers]]\nid="claude"\ndisplay_name="Claude"\nkind="cloud"\ndefault_model="claude-sonnet-4-6"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("marginalia.config.read_secret", lambda _name: None)
    client = TestClient(app)
    by_id = {p["id"]: p for p in client.get("/api/providers/status").json()["providers"]}
    assert by_id["ollama"]["state"] == "unreachable"  # nothing on 127.0.0.1:1
    assert by_id["gemini"]["state"] == "needs_key"  # placeholder key
    assert by_id["claude"]["state"] == "needs_key"


@pytest.fixture
def provider_keys(monkeypatch) -> dict[str, str]:
    keys: dict[str, str] = {}
    monkeypatch.setattr("marginalia.config.read_secret", keys.get)
    monkeypatch.setattr("marginalia.config.write_secret", keys.__setitem__)
    monkeypatch.setattr("marginalia.api.providers.write_secret", keys.__setitem__)
    return keys


@pytest.mark.parametrize("status", (200, 401, 404, 503))
def test_claude_provider_reports_api_key_and_model_status(tmp_path, monkeypatch, provider_keys, status) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="claude"\ndisplay_name="Claude (cloud, subscription)"\nkind="cloud"\n',
        encoding="utf-8",
    )

    def get_model(key: str, model: str) -> str:
        assert key == "claude-test-key"
        assert model == "claude-sonnet-4-6"
        if status != 200:
            request = httpx.Request("GET", "https://api.anthropic.com/v1/models/claude-sonnet-4-6")
            response = httpx.Response(status, request=request)
            response.raise_for_status()
        return model

    monkeypatch.setattr("marginalia.api.providers.get_claude_model", get_model)
    client = TestClient(app)
    assert client.get("/api/providers/status").json()["providers"][0]["state"] == "needs_key"
    response = client.post("/api/providers/claude/key", json={"api_key": "claude-test-key"})
    assert response.status_code == 200
    assert provider_keys["api-key:claude"] == "claude-test-key"
    assert "claude-test-key" not in response.text
    result = response.json()
    assert result["display_name"] == "Claude (cloud)"
    assert result["state"] == {200: "ready", 401: "invalid_key", 404: "no_model", 503: "unreachable"}[status]


def test_legacy_api_keys_migrate_at_startup_without_leaking(tmp_path, monkeypatch, provider_keys) -> None:
    monkeypatch.chdir(tmp_path)
    settings = tmp_path / "data" / "settings.json"
    settings.parent.mkdir()
    settings.write_text(
        json.dumps({"api_keys": {"gemini": "legacy-gemini"}, "scan_folder": "folder"}), encoding="utf-8"
    )
    with TestClient(app) as client:
        for response in (
            client.get("/api/settings"),
            client.put("/api/settings", json={"scan_folder": "new-folder"}),
            client.post("/api/providers/select", json={"provider_id": "gemini"}),
        ):
            assert response.status_code == 200
            assert "api_keys" not in response.json()
            assert "legacy-gemini" not in response.text
    assert provider_keys["api-key:gemini"] == "legacy-gemini"
    assert "legacy-gemini" not in settings.read_text(encoding="utf-8")


def test_bom_settings_are_read_and_migrated(tmp_path, monkeypatch, provider_keys) -> None:
    monkeypatch.chdir(tmp_path)
    settings = tmp_path / "data" / "settings.json"
    settings.parent.mkdir()
    original = {"api_keys": {"gemini": "legacy-gemini"}, "scan_folder": "original-folder"}
    settings.write_text(json.dumps(original), encoding="utf-8-sig")

    assert TestClient(app).get("/api/settings").json()["scan_folder"] == "original-folder"
    with TestClient(app) as client:
        response = client.get("/api/settings")
        assert response.json()["scan_folder"] == "original-folder"
        assert "legacy-gemini" not in response.text

    assert provider_keys["api-key:gemini"] == "legacy-gemini"
    assert json.loads(settings.read_text(encoding="utf-8")) == {"scan_folder": "original-folder"}


@pytest.mark.parametrize(
    "original",
    (
        b'{"api_keys": {"gemini": "truncated-secret"}',
        b'[{"api_keys": {"gemini":"malformed-root"}}]',
        b'{"scan_folder": [], "api_keys": {"gemini":"malformed-settings"}}',
        b'{"api_keys": {"gemini": {"value":"malformed-keys"}}}',
        b'{"api_keys":{"gemini":"bad-encoding"}}\xff',
        b'{"api_keys":{"gemini":"non-standard-json"}, "extra": NaN}',
    ),
)
def test_settings_writes_protect_invalid_files(tmp_path, monkeypatch, provider_keys, original) -> None:
    monkeypatch.chdir(tmp_path)
    settings = tmp_path / "data" / "settings.json"
    settings.parent.mkdir()
    settings.write_bytes(original)

    with TestClient(app) as client:
        assert client.get("/api/settings").json()["scan_folder"] is None
        _assert_settings_write_conflicts(client)
    assert provider_keys == {}
    assert settings.read_bytes() == original


def test_settings_writes_protect_unreadable_files(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    settings = tmp_path / "data" / "settings.json"
    settings.parent.mkdir()
    original = b'{"scan_folder":"old"}'
    settings.write_bytes(original)
    read_text = Path.read_text

    def inaccessible(path, *args, **kwargs):
        if path.resolve() == settings:
            raise PermissionError("fixture settings cannot be read")
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", inaccessible)
    with TestClient(app) as client:
        assert client.get("/api/settings").json()["scan_folder"] is None
        _assert_settings_write_conflicts(client)
    assert settings.read_bytes() == original


def test_settings_writes_preserve_readable_file_on_replace_failure(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    settings = tmp_path / "data" / "settings.json"
    settings.parent.mkdir()
    original = b'{"scan_folder":"old"}'
    settings.write_bytes(original)

    def prevent_replace(_source, _destination):
        raise PermissionError("fixture settings cannot be replaced")

    monkeypatch.setattr("marginalia.config.os.replace", prevent_replace)
    with TestClient(app) as client:
        assert client.get("/api/settings").json()["scan_folder"] == "old"
        _assert_settings_write_conflicts(client)
    assert settings.read_bytes() == original
    assert list(settings.parent.iterdir()) == [settings]


def _assert_settings_write_conflicts(client: TestClient) -> None:
    for body in ({"scan_folder": "new"}, {"vault_path": "new"}):
        response = client.put("/api/settings", json=body)
        assert response.status_code == 409
        assert "back up" in response.json()["detail"]
    response = client.post("/api/providers/select", json={"provider_id": "gemini"})
    assert response.status_code == 409
    assert "back up" in response.json()["detail"]


def test_provider_status_reports_a_pending_key_migration(tmp_path, monkeypatch, provider_keys) -> None:
    monkeypatch.chdir(tmp_path)
    settings = tmp_path / "data" / "settings.json"
    settings.parent.mkdir()
    original = b'{"api_keys":{"claude":"legacy-claude-secret"}}'
    settings.write_bytes(original)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="claude"\ndisplay_name="Claude"\nkind="cloud"\n',
        encoding="utf-8",
    )

    def unavailable(*_args):
        raise CredentialStoreUnavailable("fixture store is read-only")

    monkeypatch.setattr("marginalia.config.write_secret", unavailable)
    with TestClient(app) as client:
        response = client.get("/api/providers/status")
        status = response.json()["providers"][0]
        assert status["state"] == "key_migration_pending"
        assert "restart" in status["hint"]
        assert "legacy-claude-secret" not in response.text
        assert "legacy-claude-secret" not in client.get("/api/settings").text

    assert provider_keys == {}
    assert settings.read_bytes() == original


def test_key_validation_and_unavailable_store_never_echo_secrets(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="claude"\ndisplay_name="Claude"\nkind="cloud"\n',
        encoding="utf-8",
    )

    def unavailable(*_args):
        raise CredentialStoreUnavailable("private diagnostic")

    monkeypatch.setattr("marginalia.config.read_secret", unavailable)
    monkeypatch.setattr("marginalia.api.providers.write_secret", unavailable)
    client = TestClient(app)
    status = client.get("/api/providers/status")
    assert status.json()["providers"][0]["state"] == "key_store_unavailable"
    invalid = client.post("/api/providers/claude/key", json={"api_key": {"value": "malformed-secret"}})
    assert invalid.status_code == 422
    assert "malformed-secret" not in invalid.text
    failed = client.post("/api/providers/claude/key", json={"api_key": "valid-secret"})
    assert failed.status_code == 503
    assert "valid-secret" not in failed.text and "private diagnostic" not in failed.text
    assert not (tmp_path / "data" / "settings.json").exists()


def test_set_cloud_key_makes_gemini_ready(tmp_path, monkeypatch, provider_keys) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="gemini"\ndisplay_name="Gemini"\nkind="cloud"\nbase_url="https://x/v1"\n',
        encoding="utf-8",
    )
    # BE-07: once a key is present the status probe actually calls the provider — stub it so the
    # test stays offline/deterministic while still exercising the "key accepted" branch.
    monkeypatch.setattr("marginalia.api.providers.runtime_status", lambda provider: (True, ["gemini-2.0-flash"]))
    client = TestClient(app)
    assert client.get("/api/providers/status").json()["providers"][0]["state"] == "needs_key"
    saved = client.post("/api/providers/gemini/key", json={"api_key": "a-real-key"}).json()
    assert saved["state"] == "ready"  # key entered in the UI, then confirmed valid by the probe
    # #148: the curated model list, not the raw probe result — the picker offers a hand-picked,
    # vision-capable set instead of whatever Gemini's own catalogue endpoint happens to return.
    assert saved["models"] == CLOUD_MODELS["gemini"]
    assert len(saved["models"]) > 1  # a real picker, not just the default model
    assert provider_keys["api-key:gemini"] == "a-real-key"
    # The protected store supplies the key to subsequent requests.
    assert client.get("/api/providers/status").json()["providers"][0]["state"] == "ready"


def test_uncurated_cloud_provider_falls_back_to_probed_models(tmp_path, monkeypatch) -> None:
    """#148: a cloud provider without a curated entry still gets *some* model list (the raw probe)."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="other-cloud"\ndisplay_name="Other"\nkind="cloud"\nbase_url="https://x/v1"\n'
        'api_key="a-real-key"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("marginalia.api.providers.runtime_status", lambda provider: (True, ["model-a", "model-b"]))
    client = TestClient(app)
    status = client.get("/api/providers/status").json()["providers"][0]
    assert status["state"] == "ready"
    assert status["models"] == ["model-a", "model-b"]


def test_gemini_bad_key_reports_invalid_key(tmp_path, monkeypatch) -> None:
    """BE-07: a *present* key that the provider rejects must not show as green/ready."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="gemini"\ndisplay_name="Gemini"\nkind="cloud"\nbase_url="https://x/v1"\n'
        'api_key="a-revoked-key"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("marginalia.api.providers.runtime_status", lambda provider: (False, []))
    client = TestClient(app)
    gemini = client.get("/api/providers/status").json()["providers"][0]
    assert gemini["state"] == "invalid_key"
    assert gemini["reachable"] is False
    assert "rejected the api key" in gemini["hint"].lower()


def test_providers_status_probes_concurrently(tmp_path, monkeypatch) -> None:
    """BE-16: N slow provider probes should take ~1 probe's time, not N * that time, to answer."""
    monkeypatch.chdir(tmp_path)
    provider_count = 4
    probe_delay = 0.2
    (tmp_path / "providers.toml").write_text(
        "\n".join(
            f'[[providers]]\nid="p{i}"\ndisplay_name="P{i}"\nkind="local"\nbase_url="http://127.0.0.1:{9000 + i}"\n'
            for i in range(provider_count)
        ),
        encoding="utf-8",
    )

    def _slow_unreachable(provider) -> tuple[bool, list[str]]:
        time.sleep(probe_delay)
        return False, []

    monkeypatch.setattr("marginalia.api.providers.runtime_status", _slow_unreachable)
    client = TestClient(app)

    start = time.perf_counter()
    response = client.get("/api/providers/status")
    elapsed = time.perf_counter() - start

    assert response.status_code == 200
    # Sequential probing would take >= provider_count * probe_delay (~0.8s); concurrent probing
    # bounds it near a single probe. Generous margin to stay robust on a loaded CI runner.
    assert elapsed < probe_delay * (provider_count - 1)


def test_set_key_rejected_for_local_provider(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="ollama"\ndisplay_name="Ollama"\nkind="local"\n', encoding="utf-8"
    )
    client = TestClient(app)
    assert client.post("/api/providers/ollama/key", json={"api_key": "x"}).status_code == 400


def test_load_on_unsupported_provider_is_501(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="ollama"\ndisplay_name="Ollama"\nkind="local"\nbase_url="http://127.0.0.1:1"\n',
        encoding="utf-8",
    )
    client = TestClient(app)
    assert client.post("/api/providers/ollama/load", json={"model": "x"}).status_code == 501


def test_path_suggestion_endpoints_return_lists(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app)
    assert isinstance(client.get("/api/paths/vaults").json(), list)
    assert isinstance(client.get("/api/paths/scan-folders").json(), list)


def test_non_pdf_upload_is_400(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(app)
    response = client.post("/api/jobs", files={"file": ("x.pdf", b"not a pdf", "application/pdf")})
    assert response.status_code == 400


def test_ocr_stream_with_fake_engine(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _use_fake_engine(monkeypatch)
    client = TestClient(app)
    job_id = client.post(
        "/api/jobs", files={"file": ("n.pdf", _one_page_pdf(), "application/pdf")}, data=_FAKE_SELECTION
    ).json()["job_id"]
    body = client.get(f"/api/jobs/{job_id}/stream").text
    assert "page_started" in body
    assert "transcribed" in body
    assert "job_done" in body


async def test_running_export_is_rejected_and_confirmed_stop_exports_saved_prefix(tmp_path, monkeypatch) -> None:
    class PausedEngine(_FakeEngine):
        def __init__(self) -> None:
            self.waiting = asyncio.Event()
            self.finish_page = asyncio.Event()
            self.calls = 0

        async def transcribe_page(self, image_png: bytes, prompt: str) -> AsyncIterator[str]:
            self.calls += 1
            yield "saved partial prefix"
            self.waiting.set()
            await self.finish_page.wait()
            yield " and final suffix"

    monkeypatch.chdir(tmp_path)
    engine = PausedEngine()
    _use_fake_engine(monkeypatch, engine)
    transport = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
        httpx.AsyncClient(transport=transport, base_url="http://test") as stale_tab,
    ):
        created = await client.post(
            "/api/jobs", files={"file": ("n.pdf", _one_page_pdf(), "application/pdf")}, data=_FAKE_SELECTION
        )
        job_url = f"/api/jobs/{created.json()['job_id']}"
        vault = tmp_path / "vault"
        export_body = {"vault_path": str(vault), "strategies": ["mirror"]}
        assert (await client.post(f"{job_url}/export", json=export_body)).status_code == 409

        live_stream = asyncio.create_task(client.get(f"{job_url}/stream"))
        try:
            await asyncio.wait_for(engine.waiting.wait(), timeout=3)
            assert (await client.get(job_url)).json()["status"] == "running"
            active_export = await client.post(f"{job_url}/export", json=export_body)
            assert active_export.status_code == 409
            assert not vault.exists()

            stop = await client.post(f"{job_url}/stop")
            assert stop.status_code == 200
            assert stop.json()["status"] == "stopped"
            assert stop.json()["pages"][0]["markdown"] == "saved partial prefix"
            assert stop.json()["pages"][0]["done"] is False
        finally:
            engine.finish_page.set()
            live_response = await asyncio.wait_for(live_stream, timeout=3)

        assert '"type": "job_stopped"' in live_response.text
        assert (await client.get(job_url)).json()["status"] == "stopped"
        reattached_stream = await client.get(f"{job_url}/stream")
        assert '"type": "job_stopped"' in reattached_stream.text
        assert "page_started" not in reattached_stream.text
        assert engine.calls == 1

        stopped_export = await client.post(f"{job_url}/export", json=export_body)
        assert stopped_export.status_code == 200
        markdown = Path(stopped_export.json()["written"][0]).read_text(encoding="utf-8")
        assert "\n\nsaved partial prefix\n" in markdown
        assert "final suffix" not in markdown

        stale_state = (await stale_tab.get(job_url)).json()
        assert stale_state["status"] == "stopped"
        assert stale_state["pages"][0]["done"] is False
        edit = {"markdown": "stale tab edit", "expected_done": False, "expected_text": "saved partial prefix"}
        resumed = await client.post(f"{job_url}/resume", json={"expected_binding": _FAKE_SELECTION})
        assert resumed.json()["status"] == "pending"
        assert (await stale_tab.put(f"{job_url}/pages/1", json=edit)).status_code == 409

        engine.waiting.clear()
        engine.finish_page.clear()
        resumed_task = asyncio.create_task(client.get(f"{job_url}/stream"))
        try:
            await asyncio.wait_for(engine.waiting.wait(), timeout=3)
            assert (await client.get(job_url)).json()["status"] == "running"
            assert (await stale_tab.put(f"{job_url}/pages/1", json=edit)).status_code == 409
            assert (await client.get(job_url)).json()["pages"][0]["markdown"] == "saved partial prefix"
        finally:
            engine.finish_page.set()
            resumed_stream = await asyncio.wait_for(resumed_task, timeout=3)

        assert '"type": "job_done"' in resumed_stream.text
        assert engine.calls == 2
        assert (await client.get(job_url)).json()["pages"][0]["markdown"] == "saved partial prefix and final suffix"


async def test_failed_job_keeps_saved_correction_until_explicit_retry(tmp_path, monkeypatch) -> None:
    class FailOnceEngine(_FakeEngine):
        def __init__(self) -> None:
            self.calls = 0

        async def transcribe_page(self, image_png: bytes, prompt: str) -> AsyncIterator[str]:
            self.calls += 1
            if self.calls == 1:
                yield "partial before failure"
                raise ValueError("provider failed")
            yield "new transcript"

    monkeypatch.chdir(tmp_path)
    engine = FailOnceEngine()
    _use_fake_engine(monkeypatch, engine)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/api/jobs", files={"file": ("error.pdf", _one_page_pdf(), "application/pdf")}, data=_FAKE_SELECTION
        )
        job_url = f"/api/jobs/{created.json()['job_id']}"
        failed = await client.get(f"{job_url}/stream")
        assert '"type": "error"' in failed.text
        assert engine.calls == 1

        correction = "saved correction after failure"
        edited = await client.put(
            f"{job_url}/pages/1", json={"markdown": correction, "expected_done": False, "expected_text": ""}
        )
        assert edited.status_code == 200
        observer = await client.get(f"{job_url}/stream")
        assert correction in observer.text
        assert '"type": "page_started"' not in observer.text
        assert engine.calls == 1
        assert (await client.get(job_url)).json()["status"] == "error"

        assert (await client.post(f"{job_url}/resume", json={"expected_binding": _FAKE_SELECTION})).json()[
            "status"
        ] == "pending"
        retried = await client.get(f"{job_url}/stream")
        assert '"type": "job_done"' in retried.text
        assert engine.calls == 2


async def test_edit_started_on_incomplete_page_conflicts_if_ocr_finishes_before_put(tmp_path, monkeypatch) -> None:
    put_arrived = asyncio.Event()
    release_put = asyncio.Event()

    async def hold_put(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] == "PUT":
            put_arrived.set()
            await release_put.wait()
        await app(scope, receive, send)

    monkeypatch.chdir(tmp_path)
    _use_fake_engine(monkeypatch)
    async with (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ocr_tab,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=hold_put), base_url="http://test") as editing_tab,
    ):
        created = await ocr_tab.post(
            "/api/jobs", files={"file": ("note.pdf", _one_page_pdf(), "application/pdf")}, data=_FAKE_SELECTION
        )
        job_url = f"/api/jobs/{created.json()['job_id']}"
        assert (await ocr_tab.post(f"{job_url}/stop")).json()["status"] == "stopped"
        draft = (await editing_tab.get(job_url)).json()["pages"][0]
        assert draft["done"] is False
        pending_edit = asyncio.create_task(
            editing_tab.put(
                f"{job_url}/pages/1",
                json={
                    "markdown": "stale manual draft",
                    "expected_done": draft["done"],
                    "expected_text": draft["markdown"],
                },
            )
        )

        try:
            await asyncio.wait_for(put_arrived.wait(), timeout=3)
            assert (await ocr_tab.post(f"{job_url}/resume", json={"expected_binding": _FAKE_SELECTION})).json()[
                "status"
            ] == "pending"
            assert '"type": "job_done"' in (await ocr_tab.get(f"{job_url}/stream")).text
        finally:
            release_put.set()
            rejected_edit = await asyncio.wait_for(pending_edit, timeout=3)

        assert rejected_edit.status_code == 409
        assert "OCR changed this page" in rejected_edit.json()["detail"]
        completed = (await ocr_tab.get(job_url)).json()["pages"][0]
        assert (completed["done"], completed["markdown"]) == (True, "transcribed")

        export_body = {"vault_path": str(tmp_path / "vault"), "strategies": ["mirror"]}
        exported = await ocr_tab.post(f"{job_url}/export", json=export_body)
        assert exported.status_code == 200
        note = Path(exported.json()["written"][0]).read_text(encoding="utf-8")
        assert "transcribed" in note
        assert "stale manual draft" not in note


@pytest.mark.parametrize("completed", [True, False], ids=["completed", "stopped"])
async def test_second_edit_from_same_snapshot_is_rejected(tmp_path, monkeypatch, completed: bool) -> None:
    monkeypatch.chdir(tmp_path)
    _use_fake_engine(monkeypatch)
    transport = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(transport=transport, base_url="http://test") as first_tab,
        httpx.AsyncClient(transport=transport, base_url="http://test") as second_tab,
    ):
        created = await first_tab.post(
            "/api/jobs", files={"file": ("note.pdf", _one_page_pdf(), "application/pdf")}, data=_FAKE_SELECTION
        )
        job_url = f"/api/jobs/{created.json()['job_id']}"
        page_url = f"{job_url}/pages/1"
        if completed:
            assert '"type": "job_done"' in (await first_tab.get(f"{job_url}/stream")).text
        else:
            assert (await first_tab.post(f"{job_url}/stop")).json()["status"] == "stopped"
        first_snapshot = (await first_tab.get(job_url)).json()["pages"][0]
        second_snapshot = (await second_tab.get(job_url)).json()["pages"][0]
        assert first_snapshot == second_snapshot
        assert first_snapshot["done"] is completed
        expected = {"expected_done": first_snapshot["done"], "expected_text": first_snapshot["markdown"]}

        first = await first_tab.put(page_url, json={"markdown": "First correction", **expected})
        assert first.status_code == 200
        repeat = await first_tab.put(page_url, json={"markdown": "First correction", **expected})
        assert repeat.status_code == 200
        stale = await second_tab.put(page_url, json={"markdown": "Second correction", **expected})
        assert stale.status_code == 409
        assert (await first_tab.get(job_url)).json()["pages"][0]["markdown"] == "First correction"
        export_body = {"vault_path": str(tmp_path / "vault"), "strategies": ["mirror"]}
        exported = await first_tab.post(f"{job_url}/export", json=export_body)
        assert exported.status_code == 200
        markdown = Path(exported.json()["written"][0]).read_text(encoding="utf-8")
        assert "First correction" in markdown
        assert "Second correction" not in markdown
