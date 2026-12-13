"""Regression coverage for the provider selection stored with OCR jobs."""

import asyncio
import json
from pathlib import Path

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient

from marginalia.api.main import app
from marginalia.jobs.runner import get_runner
from marginalia.ocr.engine import EngineInfo
from marginalia.ocr.registry import ProviderSelectionError

_FIRST = {"provider_id": "first", "model": "vision-v1"}
_ACCOUNT_A = {"provider_id": "account", "model": "vision-v2", "account_id": "registration-a"}


class FixtureEngine:
    def __init__(self, provider, model, account_id):
        self.info = EngineInfo(provider.id, provider.display_name, "local", model)
        self.account_id = account_id

    def models(self):
        return ["vision-v1", "vision-v2"]

    async def transcribe_page(self, image_png, prompt):
        yield f"{self.info.id}/{self.info.current_model}/{self.account_id}"


@pytest.fixture
def catalogue(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    entries = [
        '[[providers]]\nid="first"\ndisplay_name="First"\nkind="local"\ndefault_model="vision-v1"\n',
        '[[providers]]\nid="account"\ndisplay_name="Account"\nkind="cloud"\nrequires_account=true\n',
    ]
    path = tmp_path / "providers.toml"
    path.write_text("\n".join(entries), encoding="utf-8")
    monkeypatch.setattr("marginalia.ocr.registry.build_engine", FixtureEngine)
    return path


def _upload(pages=1):
    with pymupdf.open() as pdf:
        for _ in range(pages):
            pdf.new_page(width=100, height=100)
        return {"file": ("notes.pdf", pdf.tobytes(), "application/pdf")}


def _legacy_record(job_id):
    path = Path("data", "jobs", job_id, "job.json")
    record = json.loads(path.read_text(encoding="utf-8"))
    for field in ("provider_id", "model", "account_id"):
        del record[field]
    return path, record


def test_job_uses_importing_tabs_provider_model_and_account_after_global_change(catalogue):
    client = TestClient(app)
    other_tab = TestClient(app)
    assert client.post("/api/providers/select", json=_ACCOUNT_A).status_code == 200
    snapshot = client.get("/api/providers/status").json()
    shown_provider = next(provider for provider in snapshot["providers"] if provider["id"] == snapshot["active"])
    visible = {
        "provider_id": shown_provider["id"],
        "model": shown_provider["current_model"],
        "account_id": snapshot["active_account_id"],
    }
    assert visible == _ACCOUNT_A
    assert other_tab.post("/api/providers/select", json=_FIRST).status_code == 200
    upload = client.post("/api/jobs", files=_upload(), data=visible)
    assert upload.status_code == 200
    job_url = f"/api/jobs/{upload.json()['job_id']}"
    assert client.post(f"{job_url}/stop").status_code == 200
    assert client.post("/api/providers/select", json={**_ACCOUNT_A, "account_id": "registration-b"}).status_code == 200
    assert client.post("/api/providers/select", json={"provider_id": "first"}).status_code == 200

    resumed = client.post(f"{job_url}/resume", json={"expected_binding": visible}).json()
    assert {key: resumed[key] for key in visible} == visible
    stream = client.get(f"{job_url}/stream")
    assert "account/vision-v2/registration-a" in stream.text
    assert "registration-b" not in stream.text
    assert '"type": "job_done"' in stream.text


def test_stale_resume_refuses_a_rebound_job_even_when_it_is_stopped(catalogue, monkeypatch):
    tab_a = TestClient(app)
    tab_b = TestClient(app)
    job_id = tab_a.post("/api/jobs", files=_upload(), data=_FIRST).json()["job_id"]
    job_url = f"/api/jobs/{job_id}"
    assert tab_a.post(f"{job_url}/stop").status_code == 200
    second = _ACCOUNT_A
    assert tab_b.post(f"{job_url}/resume", json={"expected_binding": _FIRST, "selection": second}).status_code == 200
    assert tab_b.post(f"{job_url}/stop").status_code == 200
    before = tab_b.get(job_url).json()
    assert before["provider_id"] == second["provider_id"]
    assert before["model"] == second["model"]
    assert before["account_id"] == second["account_id"]

    def unexpected_engine(*args, **kwargs):
        pytest.fail("A stale resume must not construct an engine.")

    monkeypatch.setattr("marginalia.ocr.registry.build_engine", unexpected_engine)
    conflict = tab_a.post(f"{job_url}/resume", json={"expected_binding": _FIRST})
    assert conflict.status_code == 409
    assert "OCR selection changed" in conflict.text
    assert tab_a.get(job_url).json() == before


@pytest.mark.parametrize("corrupt", [False, True])
def test_import_without_visible_selection_stays_idle(catalogue, tmp_path, monkeypatch, corrupt):
    if corrupt:
        settings = tmp_path / "data" / "settings.json"
        settings.parent.mkdir()
        settings.write_text('{"active_provider":"first"', encoding="utf-8")
    client = TestClient(app)
    snapshot = client.get("/api/providers/status").json()
    assert snapshot["settings_readable"] is not corrupt
    assert snapshot["active"] is None

    def unexpected_engine(*args, **kwargs):
        pytest.fail("An unbound import must not construct an OCR engine.")

    monkeypatch.setattr("marginalia.ocr.registry.build_engine", unexpected_engine)
    created = client.post("/api/jobs", files=_upload())
    assert created.status_code == 200
    job_url = f"/api/jobs/{created.json()['job_id']}"
    job = client.get(job_url).json()
    assert job["provider_id"] is None
    assert job["status"] == "stopped"
    assert "page_started" not in client.get(f"{job_url}/stream").text


@pytest.mark.parametrize("model", ["", "  ", "vision\nmodel"])
def test_invalid_import_model_returns_actionable_client_error(catalogue, model):
    response = TestClient(app).post("/api/jobs", files=_upload(), data={"provider_id": "first", "model": model})
    assert response.status_code == 422
    assert "Choose a valid OCR provider and model" in response.text
    assert not Path("data", "jobs").exists()


def test_provider_status_reports_missing_required_account(catalogue):
    client = TestClient(app)
    selection = {"provider_id": "account", "model": "vision-v2"}
    assert client.post("/api/providers/select", json=selection).status_code == 200
    snapshot = client.get("/api/providers/status").json()
    assert snapshot["active"] == "account"
    assert snapshot["active_account_id"] is None
    assert next(provider for provider in snapshot["providers"] if provider["id"] == "account")["requires_account"]
    response = client.post("/api/jobs", files=_upload(), data=selection)
    assert response.status_code == 409
    assert "needs an account" in response.text


def test_missing_provider_or_account_preserves_the_saved_job(catalogue, monkeypatch):
    client = TestClient(app)
    selection = {"provider_id": "account", "model": "vision-v1", "account_id": "registration-a"}
    assert client.post("/api/providers/select", json=selection).status_code == 200
    job_id = client.post("/api/jobs", files=_upload(), data=selection).json()["job_id"]
    job_url = f"/api/jobs/{job_id}"
    catalogue.write_text(catalogue.read_text(encoding="utf-8").split("\n\n")[0], encoding="utf-8")
    assert client.post("/api/jobs", files=_upload(), data=selection).status_code == 409
    stream = client.get(f"{job_url}/stream")
    assert "selected OCR provider is unavailable" in stream.text
    assert "page_started" not in stream.text
    assert client.get(job_url).json()["status"] == "stopped"
    assert client.post(f"{job_url}/resume", json={"expected_binding": selection}).status_code == 409

    catalogue.write_text(
        '[[providers]]\nid="account"\ndisplay_name="Account"\nkind="cloud"\nrequires_account=true\n', encoding="utf-8"
    )

    def disconnected(_provider, _model, *, account_id):
        assert account_id == "registration-a"
        raise ProviderSelectionError("Connect the saved account again.")

    monkeypatch.setattr("marginalia.ocr.registry.build_engine", disconnected)
    resumed = client.post(f"{job_url}/resume", json={"expected_binding": selection})
    assert resumed.status_code == 409
    assert "Connect the saved account again" in resumed.text
    saved = client.get(job_url).json()
    assert saved["account_id"] == "registration-a"
    assert saved["status"] == "stopped"
    assert saved["pages"][0]["markdown"] == ""


def test_legacy_job_requires_explicit_choice_and_preserves_partial_export(catalogue, tmp_path):
    client = TestClient(app)
    new = client.post("/api/jobs", files=_upload(2)).json()
    path, record = _legacy_record(new["job_id"])
    job_url = f"/api/jobs/{new['job_id']}"
    record["status"] = "running"
    record["pages"] = [
        {"index": 1, "markdown": "Page one saved by user", "done": True},
        {"index": 2, "markdown": "Partial page two", "done": False},
    ]
    path.write_text(json.dumps(record), encoding="utf-8")

    saved = client.get(job_url).json()
    assert saved["status"] == "stopped"
    assert saved["provider_id"] is None
    assert saved["model"] is None
    assert saved["account_id"] is None
    assert "page_started" not in client.get(f"{job_url}/stream").text
    assert client.post(f"{job_url}/resume", json={"expected_binding": None}).status_code == 409
    copy = client.post(f"{job_url}/export", json={"vault_path": str(tmp_path / "vault"), "strategies": ["mirror"]})
    assert copy.status_code == 200
    partial = Path(copy.json()["written"][0]).read_text(encoding="utf-8")
    assert "Page one saved by user" in partial and "Partial page two" in partial

    assert (
        client.post(
            f"{job_url}/resume",
            json={"expected_binding": None, "selection": {"provider_id": "first", "model": "missing"}},
        ).status_code
        == 409
    )
    bound = client.post(f"{job_url}/resume", json={"expected_binding": None, "selection": _FIRST})
    assert bound.status_code == 200
    assert bound.json()["pages"] == saved["pages"]
    assert bound.json()["model"] == "vision-v1"
    stream = client.get(f"{job_url}/stream").text
    assert "first/vision-v1/None" in stream
    assert client.get(job_url).json()["pages"][0]["markdown"] == "Page one saved by user"


@pytest.mark.asyncio
async def test_live_runner_keeps_its_engine_when_reconnecting(catalogue, monkeypatch):
    page_started = asyncio.Event()
    finish = asyncio.Event()
    constructed = []

    class PausedEngine(FixtureEngine):
        def __init__(self, provider, model, *, account_id):
            super().__init__(provider, model, account_id)
            constructed.append(provider.id)

        async def transcribe_page(self, image_png, prompt):
            page_started.set()
            yield "current text"
            await finish.wait()
            yield " complete"

    monkeypatch.setattr("marginalia.ocr.registry.build_engine", PausedEngine)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        job_id = (await client.post("/api/jobs", files=_upload(), data=_FIRST)).json()["job_id"]
        job_url = f"/api/jobs/{job_id}"
        initial = asyncio.create_task(client.get(f"{job_url}/stream"))
        await asyncio.wait_for(page_started.wait(), 3)
        reconnect = None
        try:
            catalogue.unlink()
            assert (
                await client.post(f"{job_url}/resume", json={"expected_binding": _FIRST, "selection": _ACCOUNT_A})
            ).status_code == 409
            reconnect = asyncio.create_task(client.get(f"{job_url}/stream"))
            async with asyncio.timeout(3):
                state = get_runner(job_id)
                while len(state.subscribers) < 2:
                    await asyncio.sleep(0)
        finally:
            finish.set()
            original = await asyncio.wait_for(initial, 3)
            replay = await asyncio.wait_for(reconnect, 3) if reconnect is not None else None
        assert constructed == ["first"]
        assert '"type": "job_done"' in original.text
        assert replay is not None and "current text" in replay.text


def test_completed_legacy_job_can_export_without_provider_catalogue(catalogue, tmp_path):
    client = TestClient(app)
    job_id = client.post("/api/jobs", files=_upload()).json()["job_id"]
    path, record = _legacy_record(job_id)
    catalogue.unlink()
    record["status"] = "done"
    record["pages"][0].update(done=True, markdown="Completed legacy transcription")
    path.write_text(json.dumps(record), encoding="utf-8")
    job_url = f"/api/jobs/{job_id}"
    assert client.get(job_url).json()["status"] == "done"
    assert '"type": "job_done"' in client.get(f"{job_url}/stream").text
    export = client.post(f"{job_url}/export", json={"vault_path": str(tmp_path / "vault"), "strategies": ["mirror"]})
    assert export.status_code == 200
    assert "Completed legacy transcription" in Path(export.json()["written"][0]).read_text(encoding="utf-8")
