"""OpenAI-compatible chat-completions payloads and streamed transcription outcomes."""

from pathlib import Path

import httpx
import pytest

from marginalia.ingest.pdf import Notebook, Page
from marginalia.jobs.service import run_ocr
from marginalia.jobs.store import JobStore
from marginalia.ocr.openai_compat import OpenAICompatEngine

_PROVIDER_ERROR = 'data: {"error":{"message":"private provider diagnostic"}}\n\n'
_STOP = 'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
_DONE = "data: [DONE]\n\n"


def test_payload_includes_system_prompt_and_image() -> None:
    engine = OpenAICompatEngine(id="x", display_name="X", kind="local", base_url="http://h/v1", model="m")
    payload = engine._build_payload(b"PNGDATA", "go")
    assert payload["messages"][0]["role"] == "system"
    user_content = payload["messages"][1]["content"]
    types = {block["type"] for block in user_content}
    assert {"text", "image_url"} <= types


@pytest.mark.parametrize(
    ("failed_tail", "successful_tail"),
    [
        pytest.param(_PROVIDER_ERROR, _DONE, id="error-object"),
        pytest.param("event: error\ndata: service unavailable\n\n", _STOP, id="named-error-event"),
        pytest.param("", _STOP, id="premature-eof"),
        pytest.param(_STOP + _PROVIDER_ERROR, _STOP + _DONE, id="error-after-stop"),
        pytest.param(
            'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n' + _DONE,
            _DONE,
            id="token-limit",
        ),
    ],
)
async def test_run_ocr_retries_incomplete_provider_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failed_tail: str, successful_tail: str
) -> None:
    store = JobStore(root=tmp_path)
    notebook = Notebook(
        name="notebook",
        source_rel_path="notebook.pdf",
        pages=[Page(index=1, image_png=b"page-one"), Page(index=2, image_png=b"page-two")],
    )
    job_id = store.create(notebook).job_id
    store.save_page_markdown(job_id, 1, "Already reviewed", done=True)
    response_texts = iter(
        (
            'data: {"choices":[{"delta":{"content":"Partial"}}]}\n\n' + failed_tail,
            ": keep-alive\n\n"
            "data: {malformed json}\n\n"
            'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"Complete"}}]}\n\n' + successful_tail,
        )
    )
    client_class = httpx.AsyncClient

    def handle_request(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(200, text=next(response_texts), headers={"content-type": "text/event-stream"})

    def make_client(**kwargs) -> httpx.AsyncClient:
        return client_class(transport=httpx.MockTransport(handle_request), **kwargs)

    engine = OpenAICompatEngine(id="x", display_name="X", kind="local", base_url="http://provider/v1", model="m")
    monkeypatch.setattr(httpx, "AsyncClient", make_client)
    monkeypatch.setattr(engine, "models", lambda: ["m"])

    failed_events = [event async for event in run_ocr(store, engine, job_id)]
    assert failed_events == [
        {"type": "page_started", "index": 2},
        {"type": "page_delta", "index": 2, "text": "Partial"},
        {
            "type": "error",
            "message": "The OCR provider didn't finish the page. Check the provider, then choose Retry OCR.",
        },
    ]
    failed_job = store.load(job_id)
    assert failed_job.status == "error"
    assert not failed_job.pages[1].done
    assert failed_job.pages[1].markdown == ""

    retried_events = [event async for event in run_ocr(store, engine, job_id)]
    assert retried_events == [
        {"type": "page_started", "index": 2},
        {"type": "page_delta", "index": 2, "text": "Complete"},
        {"type": "page_done", "index": 2, "markdown": "Complete"},
        {"type": "job_done"},
    ]
    completed_job = store.load(job_id)
    assert completed_job.status == "done"
    assert completed_job.pages[0].markdown == "Already reviewed"
    assert completed_job.pages[1].done
    assert completed_job.pages[1].markdown == "Complete"
