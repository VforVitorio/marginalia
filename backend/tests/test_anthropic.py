"""Exercise Anthropic's real HTTP message and SSE framing against a local provider."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pymupdf
import pytest
from fastapi.testclient import TestClient

from marginalia.api.main import app
from marginalia.ocr import anthropic
from marginalia.ocr.anthropic import AnthropicEngine
from marginalia.ocr.engine import OCRStreamError
from marginalia.ocr.prompts import SYSTEM_PROMPT

_PREFIX = (
    b'event: ping\ndata: {"type":"ping"}\n\n'
    b"event: content_block_delta\n"
    b'data: {"type":"content_block_delta",\n'
    b'data: "delta":{"type":"text_delta","text":"notes"}}\n\n'
)
_END_TURN = b'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn"}}\n\n'
_STOP = b'event: message_stop\ndata: {"type":"message_stop"}\n\n'


@pytest.fixture
def claude_mock_server(monkeypatch) -> Iterator[dict]:
    state: dict = {"text": b"", "calls": [], "model_status": 200}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            state["calls"].append((self.path, dict(self.headers)))
            self.send_response(state["model_status"])
            self.end_headers()
            self.wfile.write(b'{"id":"claude-sonnet-4-6"}')

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            state["calls"].append((self.path, dict(self.headers), json.loads(raw)))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(state["text"])

        def log_message(self, _format: str, *args: object) -> None:
            return

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setattr(anthropic, "_API_URL", f"http://127.0.0.1:{server.server_port}/v1")
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield state
        finally:
            server.shutdown()
            thread.join()


def _engine(key: str | None = "test-claude-key") -> AnthropicEngine:
    return AnthropicEngine(model="claude-sonnet-4-6", display_name="Claude", api_key=key)


async def test_requests_image_and_streams_only_transcription(claude_mock_server) -> None:
    claude_mock_server["text"] = _PREFIX + _END_TURN + _STOP
    engine = _engine()
    assert engine.models() == ["claude-sonnet-4-6"]
    output = [text async for text in engine.transcribe_page(b"fake png", "Read the page")]
    assert output == ["notes"]
    get, post = claude_mock_server["calls"]
    assert get[0] == "/v1/models/claude-sonnet-4-6"
    path, headers, payload = post
    assert path == "/v1/messages"
    assert headers["x-api-key"] == "test-claude-key"
    assert headers["anthropic-version"] == "2026-10-21"
    assert payload["stream"] is True
    assert payload["model"] == "claude-sonnet-4-6"
    assert payload["system"] == SYSTEM_PROMPT
    image, prompt = payload["messages"][0]["content"]
    assert image == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(b"fake png").decode()},
    }
    assert prompt == {"type": "text", "text": "Read the page"}


@pytest.mark.parametrize(
    "tail",
    (
        _END_TURN,
        b'event: error\ndata: {"type":"error","error":{"message":"private diagnostic"}}\n\n',
        _END_TURN.replace(b"end_turn", b"refusal") + _STOP,
        _END_TURN.replace(b"end_turn", b"max_tokens") + _STOP,
    ),
)
async def test_incomplete_stream_never_confirms_page(claude_mock_server, tail: bytes) -> None:
    claude_mock_server["text"] = _PREFIX + tail
    output = []
    with pytest.raises(OCRStreamError) as failure:
        async for part in _engine().transcribe_page(b"png", "Read"):
            output.append(part)
    assert output == ["notes"]
    assert "private diagnostic" not in str(failure.value)


async def test_no_key_means_no_claude_requests(claude_mock_server) -> None:
    engine = _engine(key=None)
    assert engine.models() == []
    with pytest.raises(OCRStreamError, match="requires an Anthropic API key"):
        await anext(engine.transcribe_page(b"png", "Read"))
    assert claude_mock_server["calls"] == []


@pytest.mark.parametrize("complete", (True, False))
def test_ocr_job_requires_a_complete_anthropic_stream(tmp_path, monkeypatch, claude_mock_server, complete) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "providers.toml").write_text(
        '[[providers]]\nid="claude"\ndisplay_name="Claude"\nkind="cloud"\napi_key="test-key"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("marginalia.config.read_secret", lambda _name: None)
    claude_mock_server["text"] = _PREFIX + _END_TURN + (_STOP if complete else b"")
    with pymupdf.open() as pdf:
        pdf.new_page()
        data = pdf.tobytes()

    with TestClient(app) as client:
        created = client.post(
            "/api/jobs",
            files={"file": ("sample.pdf", data, "application/pdf")},
            data={"provider_id": "claude", "model": "claude-sonnet-4-6"},
        )
        assert created.status_code == 200
        job_url = f"/api/jobs/{created.json()['job_id']}"
        events = client.get(f"{job_url}/stream").text
        job = client.get(job_url).json()
        assert '"type": "page_delta"' in events
        assert ('"type": "page_done"' in events) is complete
        assert job["pages"][0]["done"] is complete
        if complete:
            assert job["pages"][0]["markdown"] == "notes"
        else:
            assert job["status"] == "error"
