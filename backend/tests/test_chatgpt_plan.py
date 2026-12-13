"""Verify ChatGPT OAuth, protected sessions, and OCR through local fixture endpoints."""

from __future__ import annotations

import asyncio
import base64
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import aclosing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Lock, Thread
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import jwt
import pymupdf
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from marginalia import chatgpt_accounts as vault
from marginalia import chatgpt_oauth as oauth
from marginalia.api.main import app
from marginalia.credentials import CredentialStoreUnavailable
from marginalia.ocr import chatgpt as inference


@pytest.fixture
def keyring(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(vault.config, "DATA_DIR", tmp_path / "data")
    secrets = {}
    monkeypatch.setattr(vault, "read_secret", secrets.get)
    monkeypatch.setattr(vault, "write_secret", secrets.__setitem__)
    return secrets


@pytest.fixture
def openai(keyring, monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    invalid_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    jwk.update(kid="fixture", alg="RS256")
    fixture = {
        "claims": {},
        "scope": oauth.SCOPES,
        "signing_key": private_key,
        "wrong_key": invalid_key,
        "forms": [],
        "requests": [],
        "stream": (
            'data: {"type":"response.output_text.delta","delta":"Page transcript"}\n\n'
            'data: {"type":"response.completed","response":{"status":"completed"}}\n\n'
        ),
        "status": 200,
    }

    class OpenAIHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def send_json(self, payload, status=200):
            self.send_body(json.dumps(payload).encode(), status)

        def send_body(self, body, status=200, content_type="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/jwks":
                self.send_json({"keys": [jwk]})
            elif self.path == "/models":
                auth = self.headers.get("Authorization", "")
                fixture["requests"].append((self.path, auth, None))
                self.send_json(
                    {
                        "models": [
                            {"visibility": "list", "slug": f"vision-{auth[-1]}", "display_name": f"Vision {auth[-1]}"},
                            {"visibility": "hidden", "slug": "hidden", "display_name": "Hidden"},
                            {"visibility": "list", "slug": "second", "display_name": "Second Vision"},
                        ],
                    }
                )
            else:
                self.send_error(404)

        def do_POST(self):
            content = self.rfile.read(int(self.headers["Content-Length"])).decode()
            if self.path == "/token":
                form = {key: values[0] for key, values in parse_qs(content).items()}
                fixture["forms"].append(form)
                client = form["client_id"]
                signed = jwt.encode(
                    fixture["claims"], fixture["signing_key"], algorithm="RS256", headers={"kid": "fixture"}
                )
                self.send_json(
                    {
                        "id_token": signed,
                        "access_token": f"private-access-{client[-1]}",
                        "refresh_token": f"private-refresh-{client[-1]}",
                        "token_type": "Bearer",
                        "expires_in": 3_600,
                        "scope": fixture["scope"],
                    }
                )
            elif self.path == "/responses":
                fixture["requests"].append((self.path, self.headers["Authorization"], json.loads(content)))
                self.send_body(fixture["stream"].encode(), fixture["status"], "text/event-stream")
            else:
                self.send_error(404)

    with ThreadingHTTPServer(("127.0.0.1", 0), OpenAIHandler) as server:
        base = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setattr(vault, "TOKEN_URL", f"{base}/token")
        monkeypatch.setattr(oauth, "_JWKS", jwt.PyJWKClient(f"{base}/jwks", timeout=2))
        monkeypatch.setattr(inference, "RESOURCE", base)
        listener = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        listener.start()
        try:
            yield fixture
        finally:
            server.shutdown()
            listener.join(timeout=3)


def _browser_callback(fixture, url, *, client_id="oaiapp_A", subject="subject-A", query=None, claims=None):
    auth = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
    fixture["claims"] = {
        "iss": vault.ISSUER,
        "aud": client_id,
        "sub": subject,
        "email": "same@example.com",
        "exp": int(time.time()) + 600,
        "nonce": auth["nonce"],
        **(claims or {}),
    }
    callback = {"state": auth["state"], "code": "private-authorization-code", "client_id": client_id}
    callback.update(query or {})
    query = urlencode({key: value for key, value in callback.items() if value is not None})
    response = httpx.get(f"{auth['redirect_uri']}?{query}", timeout=3)
    return auth, response


def _connect(client, fixture, client_id="oaiapp_A", subject="subject-A"):
    start = client.post("/api/providers/chatgpt/sign-in", json={})
    assert start.status_code == 200
    sign_in = start.json()
    _, callback = _browser_callback(fixture, sign_in["authorization_url"], client_id=client_id, subject=subject)
    assert callback.status_code == 200
    result = client.get(f"/api/providers/chatgpt/sign-in/{sign_in['attempt_id']}")
    assert result.status_code == 200
    return result.json()["account_id"]


def test_oauth_permission_decline_and_explicit_reconsent(openai, capsys):
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    openai["scope"] = "openid email profile"
    initial = client.post("/api/providers/chatgpt/sign-in", json={})
    assert initial.headers["cache-control"] == "no-store"
    attempt = initial.json()
    auth, callback = _browser_callback(openai, attempt["authorization_url"])
    assert callback.status_code == 200
    assert callback.headers["cache-control"] == "no-store"
    assert callback.headers["referrer-policy"] == "no-referrer"
    assert auth["client_id"] == "dynamic_agent_client"
    assert auth["agent_name_hint"] == "Marginalia"
    assert auth["ext_agent_host_id"].startswith("urn:uuid:")
    assert auth["redirect_uri"].startswith("http://127.0.0.1:")
    assert urlsplit(auth["redirect_uri"]).path == "/auth/callback"
    assert "id_token_hint" not in auth
    grant = openai["forms"][0]
    assert grant["client_id"] == "oaiapp_A" and grant["redirect_uri"] == auth["redirect_uri"]
    expected_challenge = base64.urlsafe_b64encode(sha256(grant["code_verifier"].encode()).digest()).decode().rstrip("=")
    assert auth["code_challenge"] == expected_challenge and auth["code_challenge_method"] == "S256"
    url = f"/api/providers/chatgpt/sign-in/{attempt['attempt_id']}"
    result = client.get(url).json()
    assert result["status"] == "permission_required"
    account_id = result["account_id"]
    with pytest.raises(vault.ChatGPTError, match="Enable ChatGPT plan use"):
        vault.accounts.session(account_id)
    with pytest.raises(httpx.TransportError):
        httpx.get(f"{auth['redirect_uri']}?state={auth['state']}&code=replayed", timeout=1)

    returning = client.post("/api/providers/chatgpt/sign-in", json={"account_id": account_id}).json()
    returning_auth, returning_callback = _browser_callback(
        openai, returning["authorization_url"], query={"client_id": "unexpected-client"}
    )
    assert returning_callback.status_code == 400
    assert "prompt" not in returning_auth and "agent_name_hint" not in returning_auth
    assert len(openai["forms"]) == 1
    assert not vault.accounts.get(account_id).plan_enabled

    openai["scope"] = oauth.SCOPES
    reconsent = client.post("/api/providers/chatgpt/sign-in", json={"account_id": account_id, "reconsent": True}).json()
    consent_auth, consent_callback = _browser_callback(
        openai, reconsent["authorization_url"], query={"client_id": None}
    )
    assert consent_callback.status_code == 200
    assert consent_auth["prompt"] == "consent"
    assert vault.PLAN_SCOPE in consent_auth["scope"].split()
    assert consent_auth["client_id"] == "oaiapp_A"
    assert consent_auth["ext_agent_host_id"] == auth["ext_agent_host_id"]
    assert vault.accounts.get(account_id).plan_enabled
    assert vault.accounts.snapshot()[1]
    assert client.post("/api/providers/chatgpt/plan-notice").status_code == 204
    assert not vault.accounts.snapshot()[1]

    public = client.get("/api/providers/status").text + client.get("/api/settings").text + capsys.readouterr().err
    for private in (auth["state"], grant["code"], grant["code_verifier"], "private-access-A", "private-refresh-A"):
        assert private not in public
    encrypted = (vault.config.DATA_DIR / "chatgpt/accounts.enc").read_bytes()
    assert b"private-access-A" not in encrypted and b"same@example.com" not in encrypted
    assert client.post("/api/providers/chatgpt/key", json={"api_key": "test-key"}).status_code == 400


@pytest.mark.parametrize("failure", ["state", "signature", "iss", "aud", "nonce", "exp", "sub"])
def test_oauth_rejects_an_invalid_callback_without_replacing_saved_tokens(openai, failure):
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    account_id = _connect(client, openai)
    previous = vault.accounts.get(account_id)
    start = client.post("/api/providers/chatgpt/sign-in", json={"account_id": account_id}).json()
    invalid = {"iss": "https://wrong.example", "aud": "wrong", "nonce": "wrong", "exp": 0, "sub": "other-subject"}
    if failure == "signature":
        openai["signing_key"] = openai["wrong_key"]
    _, callback = _browser_callback(
        openai,
        start["authorization_url"],
        query={"state": "wrong"} if failure == "state" else None,
        claims={failure: invalid[failure]} if failure in invalid else None,
    )
    assert callback.status_code == 400
    assert client.get(f"/api/providers/chatgpt/sign-in/{start['attempt_id']}").json()["status"] == "failed"
    assert vault.accounts.get(account_id) == previous


def test_callback_cancellation_expiry_and_cross_site_rejection(keyring, monkeypatch):
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    cross_site = {"Origin": "https://external.example", "Sec-Fetch-Site": "cross-site"}
    assert client.post("/api/providers/chatgpt/sign-in", json={}, headers=cross_site).status_code == 403
    start = client.post("/api/providers/chatgpt/sign-in", json={}).json()
    attempt_path = f"/api/providers/chatgpt/sign-in/{start['attempt_id']}"
    assert client.delete(attempt_path).json()["status"] == "cancelled"
    monkeypatch.setattr(oauth, "ATTEMPT_TIMEOUT", 0)
    expiring = client.post("/api/providers/chatgpt/sign-in", json={}).json()
    assert client.get(f"/api/providers/chatgpt/sign-in/{expiring['attempt_id']}").json()["status"] == "expired"
    assert vault.accounts.snapshot() == ([], False)


@pytest.mark.parametrize("failure", ["missing-key", "corrupt-key", "corrupt-file", "unavailable"])
def test_protected_storage_preserves_unreadable_vault(keyring, monkeypatch, failure):
    vault.accounts.prepare_sign_in(None)
    path = vault.config.DATA_DIR / "chatgpt/accounts.enc"
    if failure == "missing-key":
        keyring.clear()
    elif failure == "corrupt-key":
        keyring[vault.KEY_NAME] += "!"
    elif failure == "corrupt-file":
        path.write_bytes(b"corrupt")
    else:

        def unavailable(_name):
            raise CredentialStoreUnavailable()

        monkeypatch.setattr(vault, "read_secret", unavailable)
    original = path.read_bytes()
    original_keys = keyring.copy()
    with pytest.raises(vault.ChatGPTError, match="credential storage"):
        vault.accounts.prepare_sign_in(None)
    assert path.read_bytes() == original
    assert keyring == original_keys


def test_unavailable_keyring_rejects_new_connection(keyring, monkeypatch):
    def unavailable(_name, _secret):
        raise CredentialStoreUnavailable()

    monkeypatch.setattr(vault, "write_secret", unavailable)
    with pytest.raises(vault.ChatGPTError, match="credential storage"):
        vault.accounts.prepare_sign_in(None)
    assert not (vault.config.DATA_DIR / "chatgpt/accounts.enc").exists()


def _seed_account(client_id, expiry):
    host_id, _ = vault.accounts.prepare_sign_in(None)
    session = vault.Tokens(
        access=f"initial-{client_id}",
        refresh=f"refresh-{client_id}",
        identity="private-id-token",
        expires_at=expiry,
        scopes=[vault.PLAN_SCOPE],
    )
    account = vault.Account(client_id=client_id, subject="verified", email="same@example.com", slot=0, tokens=session)
    return vault.accounts.save_sign_in(account, None, host_id)


def test_sign_out_revokes_using_discovery(keyring, monkeypatch):
    first = _seed_account("oaiapp_A", time.time() + 3_600)
    second = _seed_account("oaiapp_B", time.time() + 3_600)
    revocation_url = f"{vault.ISSUER}/api/accounts/oauth/revoke"
    requested = []

    def openai(request):
        if str(request.url) == vault.DISCOVERY_URL:
            return httpx.Response(200, json={"revocation_endpoint": revocation_url})
        assert str(request.url) == revocation_url and request.method == "POST"
        requested.append(parse_qs(request.content.decode()))
        return httpx.Response(200)

    client = httpx.Client
    with monkeypatch.context() as patch:
        patch.setattr(vault.httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(openai), **kwargs))
        assert vault.accounts.sign_out(first.id)
    assert requested == [
        {"client_id": [first.client_id], "token": ["refresh-oaiapp_A"], "token_type_hint": ["refresh_token"]}
    ]
    assert vault.accounts.get(first.id).tokens is None
    assert vault.accounts.get(second.id) == second


async def test_sign_out_closes_an_active_chatgpt_stream(keyring, monkeypatch):
    account = _seed_account("oaiapp_A", time.time() + 3_600)
    engine = inference.ChatGPTEngine(account.id, "vision-A")
    loop = asyncio.get_running_loop()
    release_tail = asyncio.Event()
    revocation_started = asyncio.Event()
    finish_revocation = Event()
    closed = Event()
    requests = []
    revocations = []

    class ActiveResponse(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"type":"response.output_text.delta","delta":"first"}\n\n'
            await release_tail.wait()
            yield b'data: {"type":"response.output_text.delta","delta":"late"}\n\n'
            yield b'data: {"type":"response.completed","response":{"status":"completed"}}\n\n'

        async def aclose(self):
            closed.set()

    def responses(request):
        requests.append((request.method, request.url.path, request.headers["Authorization"]))
        return httpx.Response(200, stream=ActiveResponse())

    def revoke(client_id, token):
        revocations.append((client_id, token, closed.is_set(), vault.accounts.get(account.id).tokens))
        loop.call_soon_threadsafe(revocation_started.set)
        assert finish_revocation.wait(timeout=3)
        return False

    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        inference.httpx,
        "AsyncClient",
        lambda **kwargs: async_client(transport=httpx.MockTransport(responses), **kwargs),
    )
    monkeypatch.setattr(vault, "_revoke", revoke)

    async with (
        async_client(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as client,
        aclosing(engine.transcribe_page(b"fake png", "Read the handwriting")) as stream,
    ):
        assert await asyncio.wait_for(anext(stream), timeout=3) == "first"
        sign_out = asyncio.create_task(client.delete(f"/api/providers/chatgpt/accounts/{account.id}/session"))
        try:
            await asyncio.wait_for(revocation_started.wait(), timeout=3)
            async with aclosing(engine.transcribe_page(b"fake png", "Read the handwriting")) as new_stream:
                with pytest.raises(vault.ChatGPTError, match="Sign in"):
                    await asyncio.wait_for(anext(new_stream), timeout=3)
        finally:
            finish_revocation.set()
            result = await asyncio.wait_for(sign_out, timeout=3)
            release_tail.set()

        assert result.status_code == 200 and result.json() == {"revocation_confirmed": False}
        with pytest.raises(vault.ChatGPTError, match="Sign in"):
            await asyncio.wait_for(anext(stream), timeout=3)

    assert requests == [("POST", "/v1/responses", "Bearer initial-oaiapp_A")]
    assert revocations == [(account.client_id, "refresh-oaiapp_A", True, account.tokens)]
    assert vault.accounts.get(account.id).tokens is None


def test_refresh_serializes_same_account(keyring, monkeypatch):
    first = _seed_account("oaiapp_A", 0)
    second = _seed_account("oaiapp_B", time.time() + 3_600)
    started = Event()
    resume = Event()
    grants = []

    def refresh(data):
        grants.append(data)
        started.set()
        assert resume.wait(timeout=3)
        return vault._TokenResponse(
            access_token="fresh", refresh_token="rotated", expires_in=3_600, token_type="Bearer"
        )

    monkeypatch.setattr(vault, "token_request", refresh)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(vault.accounts.session, first.id)
        try:
            assert started.wait(timeout=3)
            other = pool.submit(vault.accounts.session, first.id)
            _seed_account("oaiapp_C", time.time() + 3_600)
        finally:
            resume.set()
        assert future.result(timeout=3).tokens.refresh == "rotated"
        assert other.result(timeout=3).tokens.access == "fresh"
        assert vault.accounts.get(first.id).tokens.refresh == "rotated"
    assert len(grants) == 1
    assert grants[0]["client_id"] == first.client_id and "scope" not in grants[0]
    assert vault.accounts.get(second.id) == second
    assert len(vault.accounts.snapshot()[0]) == 3


def test_sign_out_waits_for_refresh_and_reports_unconfirmed_rotated_token_revocation(keyring, monkeypatch):
    first = _seed_account("oaiapp_A", 0)
    second = _seed_account("oaiapp_B", time.time() + 3_600)
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    refresh_started = Event()
    finish_refresh = Event()
    sign_out_waiting = Event()
    refresh_lock = Lock()
    revoked = []

    class ObservedRefreshLock:
        def __enter__(self):
            if refresh_lock.locked():
                sign_out_waiting.set()
            refresh_lock.acquire()

        def __exit__(self, *_):
            refresh_lock.release()

    def refresh(_data):
        refresh_started.set()
        assert finish_refresh.wait(timeout=3)
        return vault._TokenResponse(
            access_token="fresh", refresh_token="rotated", expires_in=3_600, token_type="Bearer"
        )

    def revoke(client_id, token):
        revoked.append((client_id, token))
        assert vault.accounts.get(first.id) == first
        return token == "refresh-oaiapp_A"

    monkeypatch.setitem(vault.accounts._refresh_locks, first.id, ObservedRefreshLock())
    monkeypatch.setattr(vault, "token_request", refresh)
    monkeypatch.setattr(vault, "_revoke", revoke)
    with ThreadPoolExecutor(max_workers=2) as pool:
        refreshing = pool.submit(vault.accounts.session, first.id)
        try:
            assert refresh_started.wait(timeout=3)
            signing_out = pool.submit(client.delete, f"/api/providers/chatgpt/accounts/{first.id}/session")
            assert sign_out_waiting.wait(timeout=3)
            assert not signing_out.done()
            assert revoked == []
            with pytest.raises(vault.ChatGPTError, match="Sign in"):
                vault.accounts.session(first.id)
        finally:
            finish_refresh.set()
        with pytest.raises(vault.ChatGPTError, match="account changed"):
            refreshing.result(timeout=3)
        response = signing_out.result(timeout=3)

    assert response.status_code == 200 and response.json() == {"revocation_confirmed": False}
    assert revoked == [(first.client_id, "refresh-oaiapp_A"), (first.client_id, "rotated")]
    assert vault.accounts.get(first.id).tokens is None
    assert vault.accounts.get(second.id) == second


@pytest.mark.parametrize(
    ("stream", "status", "expected"),
    [
        ('data: {"type":"response.failed"}\n\n', 200, "did not complete"),
        ('data: {"type":"response.incomplete"}\n\n', 200, "did not complete"),
        ('data: {"type":"response.refusal.delta","delta":"refused"}\n\n', 200, "declined"),
        ('data: {"type":"response.output_text.delta","delta":"partial"}\n\n', 200, "did not complete"),
        ("event: error\n\n", 200, "did not complete"),
        ('{"error":{"code":"subscription_sharing_usage_limit_exceeded"}}', 429, "usage limit"),
        ('{"error":{"code":"subscription_sharing_usage_unavailable"}}', 503, "could not check"),
        ('{"error":{"code":"subscription_sharing_user_not_eligible"}}', 403, "ineligible"),
    ],
)
async def test_chatgpt_stream_rejects_incomplete_or_denied_ocr(openai, stream, status, expected):
    account = _seed_account("oaiapp_A", time.time() + 3_600)
    engine = inference.ChatGPTEngine(account.id, "vision-A")
    openai.update(stream=stream, status=status)
    with pytest.raises(vault.ChatGPTError, match=expected):
        async for _ in engine.transcribe_page(b"fake png", "Read the handwriting"):
            pass
    assert vault.accounts.get(account.id) == account


def test_pdf_uses_bound_chatgpt_registration_and_model_after_switch(openai, tmp_path):
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    first = _connect(client, openai)
    second = _connect(client, openai, client_id="oaiapp_B", subject="subject-B")
    assert first != second

    def choose(account_id, model):
        return client.post(
            "/api/providers/select", json={"provider_id": "chatgpt", "account_id": account_id, "model": model}
        )

    assert choose(first, "vision-A").status_code == 200
    status = client.get("/api/providers/status").json()["providers"][0]
    assert status["models"] == ["vision-A", "second"]
    assert status["model_names"] == {"vision-A": "Vision A", "second": "Second Vision"}
    assert len({account["label"] for account in status["accounts"]}) == 2
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Fixture page")
        data = pdf.tobytes()
    job = client.post(
        "/api/jobs",
        files={"file": ("sample.pdf", data, "application/pdf")},
        data={"provider_id": "chatgpt", "model": "vision-A", "account_id": first},
    ).json()["job_id"]
    completed = openai["stream"]
    openai["stream"] = 'data: {"type":"response.output_text.delta","delta":"partial"}\n\n'
    interrupted = client.get(f"/api/jobs/{job}/stream").text
    assert "page_delta" in interrupted and "page_done" not in interrupted and "job_done" not in interrupted
    assert client.get(f"/api/jobs/{job}").json()["pages"][0]["done"] is False
    assert choose(second, "vision-A").status_code == 409
    assert choose(second, "vision-B").status_code == 200
    assert client.get("/api/providers/status").json()["providers"][0]["models"] == ["vision-B", "second"]
    openai["stream"] = completed
    expected = {"provider_id": "chatgpt", "model": "vision-A", "account_id": first}
    assert client.post(f"/api/jobs/{job}/resume", json={"expected_binding": expected}).status_code == 200
    stream = client.get(f"/api/jobs/{job}/stream").text
    assert "page_delta" in stream and "page_done" in stream and "job_done" in stream
    saved = client.get(f"/api/jobs/{job}").json()
    assert saved["account_id"] == first and saved["model"] == "vision-A"
    assert saved["pages"][0]["markdown"] == "Page transcript"
    requests = [request for request in openai["requests"] if request[0] == "/responses"]
    assert len(requests) == 2
    assert all(request[1] == "Bearer private-access-A" and request[2]["model"] == "vision-A" for request in requests)
    _, _, payload = requests[0]
    assert payload["model"] == "vision-A" and payload["store"] is False and payload["stream"] is True
    assert payload["input"][0]["content"][1]["image_url"].startswith("data:image/png;base64,")
    assert set(payload) == {"model", "instructions", "input", "store", "stream"}
    target = tmp_path / "vault"
    target.mkdir()
    exported = client.post(f"/api/jobs/{job}/export", json={"vault_path": str(target), "strategies": ["mirror"]})
    assert exported.status_code == 200
    assert "Page transcript" in (target / "sample.md").read_text(encoding="utf-8")
