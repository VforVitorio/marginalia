"""Handle short-lived Sign in with ChatGPT attempts on a separate loopback listener."""

from __future__ import annotations

import base64
import re
import secrets
import time
from dataclasses import dataclass, field
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Lock, Thread
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt

from marginalia.chatgpt_accounts import (
    ISSUER,
    PLAN_SCOPE,
    RESOURCE,
    Account,
    ChatGPTError,
    accounts,
    parse_tokens,
    token_request,
)

DYNAMIC_CLIENT_ID = "dynamic_agent_client"
CALLBACK_PATH = "/auth/callback"
ATTEMPT_TIMEOUT = 180.0
SCOPES = f"openid profile email offline_access resource.invoke {PLAN_SCOPE}"
_CLIENT_ID = re.compile(r"[a-zA-Z0-9_-]{1,256}")
_JWKS = jwt.PyJWKClient(f"{ISSUER}/.well-known/jwks.json", timeout=10)


@dataclass
class _Attempt:
    id: str
    host_id: str
    previous: Account | None
    verifier: str = field(repr=False)
    state: str = field(repr=False)
    nonce: str = field(repr=False)
    deadline: float
    status: str = "pending"
    message: str = ""
    account_id: str | None = None


class _CallbackServer(HTTPServer):
    timeout = 0.25
    attempt: _Attempt
    owner: SignIn

    @property
    def redirect_uri(self) -> str:
        return f"http://127.0.0.1:{self.server_port}{CALLBACK_PATH}"

    def handle_error(self, request: object, client_address: object) -> None:
        """Do not log a potentially credential-bearing callback request."""


class _CallbackHandler(BaseHTTPRequestHandler):
    server: _CallbackServer
    timeout = 2.0

    def log_message(self, format: str, *args: object) -> None:
        """The callback query is sensitive and never goes to the access log."""

    def do_GET(self) -> None:
        """Accept only the expected loopback path and hostname."""
        try:
            callback = urlsplit(self.path)
        except ValueError:
            self._send_page(400)
            return
        if (
            callback.path != CALLBACK_PATH
            or callback.netloc
            or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
        ):
            self._send_page(404)
            return
        result = self.server.owner.complete(self.server.attempt, callback.query, self.server.redirect_uri)
        self._send_page(200 if result else 400)

    def _send_page(self, status: int) -> None:
        page = (
            b"<!doctype html><html lang=en><meta charset=utf-8>"
            b"<title>Marginalia</title><p>Return to Marginalia to see your sign-in status.</p></html>"
        )
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(page)


class SignIn:
    """Run one browser sign-in at a time without routing callbacks through Uvicorn."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._attempt: _Attempt | None = None

    def start(self, account_id: str | None, *, reconsent: bool) -> tuple[str, str]:
        """Start the listener and return an attempt ID and a public authorization URL."""
        with self._lock:
            if self._attempt and self._pending(self._attempt):
                raise ChatGPTError("chatgpt_sign_in_pending", "Finish or cancel the current ChatGPT sign-in first.")
            if reconsent and account_id is None:
                raise ChatGPTError("chatgpt_auth_rejected", "Choose a saved ChatGPT account to enable plan use.")
            host_id, previous = accounts.prepare_sign_in(account_id)
            attempt = _Attempt(
                id=secrets.token_urlsafe(24),
                host_id=host_id,
                previous=previous.model_copy(update={"tokens": None}) if previous else None,
                verifier=secrets.token_urlsafe(48),
                state=secrets.token_urlsafe(32),
                nonce=secrets.token_urlsafe(32),
                deadline=time.monotonic() + ATTEMPT_TIMEOUT,
            )
            try:
                server = _CallbackServer(("127.0.0.1", 0), _CallbackHandler)
            except OSError:
                raise ChatGPTError(
                    "chatgpt_unavailable", "Could not open the local ChatGPT callback listener.", 503
                ) from None
            server.attempt = attempt
            server.owner = self
            self._attempt = attempt
            Thread(target=self._serve, args=(server,), daemon=True).start()
            return attempt.id, _authorization_url(attempt, server.redirect_uri, reconsent=reconsent)

    def _serve(self, server: _CallbackServer) -> None:
        with server:
            try:
                while True:
                    with self._lock:
                        if not self._pending(server.attempt):
                            return
                    server.handle_request()
            finally:
                with self._lock:
                    server.attempt.verifier = server.attempt.state = server.attempt.nonce = ""
                    server.attempt.previous = None

    def _pending(self, attempt: _Attempt) -> bool:
        if attempt.status in {"pending", "exchanging"} and time.monotonic() >= attempt.deadline:
            attempt.status = "expired"
            attempt.message = "ChatGPT sign-in expired. Start sign-in again."
        return attempt.status in {"pending", "exchanging"}

    def status(self, attempt_id: str, *, cancel: bool = False) -> tuple[str, str, str | None]:
        """Return the public attempt state and optionally cancel a pending attempt."""
        with self._lock:
            attempt = self._attempt
            if not attempt or attempt.id != attempt_id:
                raise ChatGPTError("chatgpt_sign_in_missing", "ChatGPT sign-in attempt not found.", 404)
            if self._pending(attempt):
                if not cancel:
                    return "pending", "", None
                attempt.status = "cancelled"
                attempt.message = "ChatGPT sign-in cancelled."
            return attempt.status, attempt.message, attempt.account_id

    def complete(self, attempt: _Attempt, query: str, redirect_uri: str) -> bool:
        """Claim a callback once and commit credentials only after validation."""
        with self._lock:
            if self._attempt is not attempt or not self._pending(attempt) or attempt.status != "pending":
                return False
            attempt.status = "exchanging"
        try:
            account = _exchange_callback(attempt, query, redirect_uri)
            with self._lock:
                if not self._pending(attempt):
                    return False
                saved = accounts.save_sign_in(account, attempt.previous, attempt.host_id)
                attempt.status = "connected" if saved.plan_enabled else "permission_required"
                attempt.account_id = saved.id
                if not saved.plan_enabled:
                    attempt.message = "Enable ChatGPT plan use for this account to run OCR."
            return True
        except ChatGPTError as exc:
            with self._lock:
                if self._pending(attempt):
                    attempt.status = "failed"
                    attempt.message = str(exc)
            return False


def _authorization_url(attempt: _Attempt, redirect_uri: str, *, reconsent: bool) -> str:
    challenge = base64.urlsafe_b64encode(sha256(attempt.verifier.encode()).digest()).decode().rstrip("=")
    fields = {
        "client_id": attempt.previous.client_id if attempt.previous else DYNAMIC_CLIENT_ID,
        "ext_agent_host_id": attempt.host_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "resource": RESOURCE,
        "scope": SCOPES,
        "state": attempt.state,
        "nonce": attempt.nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if attempt.previous is None:
        fields["agent_name_hint"] = "Marginalia"
    elif attempt.previous.email:
        fields["login_hint"] = attempt.previous.email
    if reconsent:
        fields["prompt"] = "consent"
    return f"{ISSUER}/api/accounts/authorize?{urlencode(fields)}"


def _callback_error() -> ChatGPTError:
    return ChatGPTError("chatgpt_auth_rejected", "Could not validate ChatGPT sign-in. Start sign-in again.")


def _exchange_callback(attempt: _Attempt, query: str, redirect_uri: str) -> Account:
    try:
        fields = parse_qs(query, keep_blank_values=True, max_num_fields=16)
    except ValueError:
        raise _callback_error() from None
    if any(len(values) != 1 for values in fields.values()):
        raise _callback_error()
    state = fields.get("state", [""])[0]
    if not secrets.compare_digest(state.encode(), attempt.state.encode()):
        raise _callback_error()
    if "error" in fields:
        raise ChatGPTError("chatgpt_auth_rejected", "ChatGPT sign-in was declined or interrupted.")
    previous = attempt.previous
    client_id = fields.get("client_id", [previous.client_id if previous else ""])[0]
    code = fields.get("code", [""])[0]
    if (
        not code
        or not _CLIENT_ID.fullmatch(client_id)
        or client_id == DYNAMIC_CLIENT_ID
        or (previous and previous.client_id != client_id)
    ):
        raise _callback_error()
    grant = token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "resource": RESOURCE,
            "code_verifier": attempt.verifier,
        }
    )
    tokens = parse_tokens(grant)
    subject, email = _validate_identity(tokens.identity, client_id, attempt.nonce)
    if previous and previous.subject != subject:
        raise _callback_error()
    return Account(
        client_id=client_id, subject=subject, email=email, slot=previous.slot if previous else 0, tokens=tokens
    )


def _validate_identity(token: str, client_id: str, nonce: str) -> tuple[str, str | None]:
    try:
        signing_key = _JWKS.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=ISSUER,
            audience=client_id,
            options={"require": ["iss", "aud", "exp", "sub", "nonce"]},
        )
    except (jwt.PyJWTError, TypeError, ValueError, OverflowError):
        raise _callback_error() from None
    subject = claims["sub"]
    returned_nonce = claims["nonce"]
    audience = claims["aud"]
    authorized_party = claims.get("azp")
    if (
        not isinstance(subject, str)
        or not subject.strip()
        or not isinstance(returned_nonce, str)
        or not secrets.compare_digest(returned_nonce.encode(), nonce.encode())
        or (authorized_party is not None and authorized_party != client_id)
        or (isinstance(audience, list) and len(audience) > 1 and authorized_party != client_id)
    ):
        raise _callback_error()
    email = claims.get("email")
    return subject, email if isinstance(email, str) and email.isprintable() else None


sign_in = SignIn()
