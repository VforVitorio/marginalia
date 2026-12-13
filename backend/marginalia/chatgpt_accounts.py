"""Protect local ChatGPT account registrations and renew their sessions."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from hashlib import sha256
from threading import Event, Lock
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from marginalia import config
from marginalia.credentials import CredentialStoreUnavailable, read_secret, write_secret

ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
TOKEN_URL = f"{ISSUER}/api/accounts/oauth/token"
DISCOVERY_URL = f"{ISSUER}/.well-known/openid-configuration"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
KEY_NAME = "chatgpt-account-vault"
_TERMINAL_REFRESH_CODES = {
    "invalid_grant",
    "invalid_refresh_token",
    "token_expired",
    "refresh_token_expired",
    "refresh_token_invalidated",
    "refresh_token_reused",
}


class ChatGPTError(RuntimeError):
    """A public, credential-free explanation of an unavailable ChatGPT operation."""

    def __init__(self, state: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.state = state
        self.status = status


class Tokens(BaseModel):
    """Private token set. A valid identity-only grant may omit renewable credentials."""

    model_config = ConfigDict(frozen=True)
    access: str | None = Field(default=None, repr=False)
    refresh: str | None = Field(default=None, repr=False)
    identity: str = Field(repr=False)
    expires_at: float = 0
    scopes: list[str] = Field(default_factory=list)


class Account(BaseModel):
    """One verified registration and its current session revision."""

    model_config = ConfigDict(frozen=True)
    client_id: str
    subject: str = Field(repr=False)
    email: str | None
    slot: int
    revision: str = Field(default_factory=lambda: uuid4().hex)
    tokens: Tokens | None = Field(default=None, repr=False)

    @property
    def id(self) -> str:
        """Return the opaque identifier shared by jobs and settings."""
        return sha256(f"{self.client_id}\0{self.subject}".encode()).hexdigest()

    @property
    def label(self) -> str:
        """Show a stable registration number even when email addresses coincide."""
        return f"{self.email or 'ChatGPT account'} · {self.slot}"

    @property
    def plan_enabled(self) -> bool:
        """Report whether this registration has a token with direct plan-use permission."""
        return bool(self.tokens and self.tokens.access and PLAN_SCOPE in self.tokens.scopes)


class _Vault(BaseModel):
    host_id: str
    accounts: dict[str, Account] = Field(default_factory=dict)
    plan_notice: str = "unseen"


def _session_required() -> ChatGPTError:
    return ChatGPTError(
        "needs_chatgpt_sign_in",
        "Sign in to the saved ChatGPT account or explicitly choose another OCR provider in Review.",
    )


def _storage_error() -> ChatGPTError:
    return ChatGPTError(
        "key_store_unavailable",
        "ChatGPT credential storage is unavailable. Unlock the OS credential store or restore the account vault.",
        503,
    )


def _cipher(key: str | None) -> Fernet:
    if not key or not re.fullmatch(r"[a-zA-Z0-9_-]{43}=", key):
        raise _storage_error()
    return Fernet(key.encode("ascii"))


class PlanRequest:
    """Track an account request until its transport has closed."""

    def __init__(self, cancel: Callable[[], None] | None = None) -> None:
        self.cancel = cancel
        self.stopped = Event()
        self.closed = Event()

    def check_active(self) -> None:
        """Reject work after sign-out has stopped this request."""
        if self.stopped.is_set():
            raise _session_required()


class AccountStore:
    """Read and atomically update the encrypted account vault."""

    def __init__(self) -> None:
        # One vault in the local Uvicorn process. Network requests never hold this lock.
        self._file_lock = Lock()
        self._refresh_locks: dict[str, Lock] = {}
        self._plan_requests: dict[str, set[PlanRequest]] = {}
        self._signing_out: dict[str, list[str]] = {}

    def _read(self) -> tuple[_Vault | None, Fernet | None]:
        path = config.DATA_DIR / "chatgpt" / "accounts.enc"
        try:
            ciphertext = path.read_bytes()
        except FileNotFoundError:
            return None, None
        except OSError:
            raise _storage_error() from None
        try:
            cipher = _cipher(read_secret(KEY_NAME))
            vault = _Vault.model_validate_json(cipher.decrypt(ciphertext))
        except (CredentialStoreUnavailable, InvalidToken, ValueError):
            raise _storage_error() from None
        if any(account.id != account_id for account_id, account in vault.accounts.items()):
            raise _storage_error()
        return vault, cipher

    def _write(self, vault: _Vault, cipher: Fernet) -> None:
        path = config.DATA_DIR / "chatgpt" / "accounts.enc"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            ciphertext = cipher.encrypt(vault.model_dump_json().encode())
            config.write_text_atomic(path, ciphertext.decode("ascii"))
        except OSError:
            raise _storage_error() from None

    def prepare_sign_in(self, account_id: str | None) -> tuple[str, Account | None]:
        """Ensure protected storage is available and the host ID is saved before OAuth."""
        with self._file_lock:
            if account_id is not None and account_id in self._signing_out:
                raise _session_required()
            vault, cipher = self._read()
            if vault is None:
                if account_id is not None:
                    raise _session_required()
                try:
                    key = read_secret(KEY_NAME)
                    if key is None:
                        key = Fernet.generate_key().decode("ascii")
                        write_secret(KEY_NAME, key)
                        if read_secret(KEY_NAME) != key:
                            raise _storage_error()
                    cipher = _cipher(key)
                except (CredentialStoreUnavailable, ValueError):
                    raise _storage_error() from None
                vault = _Vault(host_id=uuid4().urn)
                self._write(vault, cipher)
            account = vault.accounts.get(account_id) if account_id is not None else None
            if account_id is not None and account is None:
                raise _session_required()
            return vault.host_id, account

    def snapshot(self) -> tuple[list[Account], bool]:
        """Return the current accounts and whether the first plan-use notice is pending."""
        with self._file_lock:
            vault, _ = self._read()
            return (list(vault.accounts.values()), vault.plan_notice == "pending") if vault else ([], False)

    def acknowledge_plan_notice(self) -> None:
        """Remember the user has read the one-time plan-use confirmation."""
        with self._file_lock:
            vault, cipher = self._read()
            if vault and cipher and vault.plan_notice == "pending":
                vault.plan_notice = "acknowledged"
                self._write(vault, cipher)

    def _get_account_locked(self, account_id: str) -> Account:
        vault, _ = self._read()
        account = vault.accounts.get(account_id) if vault else None
        if account is None:
            raise _session_required()
        return account

    def get(self, account_id: str) -> Account:
        """Get an existing registration, including signed-out registrations."""
        with self._file_lock:
            return self._get_account_locked(account_id)

    @contextmanager
    def plan_request(self, account_id: str, request: PlanRequest) -> Iterator[None]:
        """Admit a plan request unless sign-out is in progress."""
        with self._file_lock:
            if account_id in self._signing_out:
                raise _session_required()
            active = self._plan_requests.setdefault(account_id, set())
            active.add(request)
        try:
            yield
        finally:
            with self._file_lock:
                active.remove(request)
                if not active:
                    del self._plan_requests[account_id]
                request.closed.set()

    def save_sign_in(self, account: Account, previous: Account | None, host_id: str) -> Account:
        """Save OAuth credentials only if the underlying registration was not changed."""
        with self._file_lock:
            vault, cipher = self._read()
            if not vault or not cipher or vault.host_id != host_id:
                raise _storage_error()
            current = vault.accounts.get(account.id)
            current_revision = current.revision if current else None
            previous_revision = previous.revision if previous else None
            if account.id in self._signing_out or current_revision != previous_revision:
                raise ChatGPTError("session_changed", "The ChatGPT account changed. Start sign-in again.")
            if previous is None:
                account = account.model_copy(update={"slot": len(vault.accounts) + 1})
            if account.plan_enabled and vault.plan_notice == "unseen":
                vault.plan_notice = "pending"
            vault.accounts[account.id] = account
            self._write(vault, cipher)
            return account

    def _update_tokens(self, original: Account, tokens: Tokens | None, *, signing_out: bool = False) -> bool:
        with self._file_lock:
            if original.id in self._signing_out and not signing_out:
                return False
            vault, cipher = self._read()
            if not vault or not cipher or vault.accounts.get(original.id) != original:
                return False
            revision = original.revision if tokens else uuid4().hex
            vault.accounts[original.id] = original.model_copy(update={"tokens": tokens, "revision": revision})
            self._write(vault, cipher)
            return True

    def session(self, account_id: str, *, require_plan: bool = True) -> Account:
        """Return the current signed-in account after refreshing an expiring access token."""
        with self._file_lock:
            if account_id in self._signing_out:
                raise _session_required()
            refresh_lock = self._refresh_locks.setdefault(account_id, Lock())
        with refresh_lock:
            with self._file_lock:
                if account_id in self._signing_out:
                    raise _session_required()
                current = self._get_account_locked(account_id)
            tokens = current.tokens
            if tokens is None:
                raise _session_required()
            if not current.plan_enabled:
                if require_plan:
                    raise ChatGPTError("needs_chatgpt_permission", "Enable ChatGPT plan use for this account.")
                return current
            if time.time() + 60 < tokens.expires_at:
                return current
            return self._refresh(current, tokens, require_plan=require_plan)

    def _refresh(self, current: Account, tokens: Tokens, *, require_plan: bool) -> Account:
        if not tokens.refresh:
            self._update_tokens(current, None)
            raise _session_required()
        data = {
            "grant_type": "refresh_token",
            "client_id": current.client_id,
            "refresh_token": tokens.refresh,
            "resource": RESOURCE,
        }
        try:
            replacement = parse_tokens(token_request(data), previous=tokens)
        except ChatGPTError as exc:
            if exc.state == "needs_chatgpt_sign_in":
                self._update_tokens(current, None)
            raise
        if not self._update_tokens(current, replacement):
            self._discard_refresh(current, replacement.refresh)
            raise ChatGPTError("session_changed", "The ChatGPT account changed. Try again.")
        latest = self.get(current.id)
        if latest.tokens is None:
            raise _session_required()
        if require_plan and not latest.plan_enabled:
            raise ChatGPTError("needs_chatgpt_permission", "Enable ChatGPT plan use for this account.")
        return latest

    def _discard_refresh(self, account: Account, refresh_token: str | None) -> None:
        if refresh_token is None:
            return
        with self._file_lock:
            pending_revocations = self._signing_out.get(account.id)
            if pending_revocations is not None:
                if refresh_token not in pending_revocations:
                    pending_revocations.append(refresh_token)
                return
            latest = self._get_account_locked(account.id)
        if latest.tokens is None:
            _revoke(account.client_id, refresh_token)

    def sign_out(self, account_id: str) -> bool:
        """Stop account requests, attempt revocation, then remove local tokens."""
        with self._file_lock:
            if account_id in self._signing_out:
                raise ChatGPTError("session_changed", "This ChatGPT account is already signing out.")
            account = self._get_account_locked(account_id)
            refresh_token = account.tokens.refresh if account.tokens else None
            pending_revocations = [refresh_token] if refresh_token else []
            self._signing_out[account_id] = pending_revocations
            refresh_lock = self._refresh_locks.setdefault(account_id, Lock())
            active_requests = tuple(self._plan_requests.get(account_id, ()))
            for request in active_requests:
                request.stopped.set()

        try:
            for request in active_requests:
                if request.cancel is not None:
                    request.cancel()
            for request in active_requests:
                request.closed.wait()

            with refresh_lock:
                # Any in-flight refresh has now handed over its result.
                refresh_tokens = tuple(pending_revocations)
            try:
                confirmations = [_revoke(account.client_id, token) for token in refresh_tokens]
                return all(confirmations)
            finally:
                if account.tokens is not None and not self._update_tokens(account, None, signing_out=True):
                    raise ChatGPTError("session_changed", "The ChatGPT account changed. Try signing out again.")
        finally:
            with self._file_lock:
                del self._signing_out[account_id]


def _revoke(client_id: str, refresh_token: str) -> bool:
    try:
        with httpx.Client(timeout=8) as client:
            discovery = client.get(DISCOVERY_URL)
            discovery.raise_for_status()
            metadata = discovery.json()
            endpoint = metadata.get("revocation_endpoint") if isinstance(metadata, dict) else None
            if not isinstance(endpoint, str) or not endpoint.startswith(f"{ISSUER}/"):
                return False
            form = {"client_id": client_id, "token": refresh_token, "token_type_hint": "refresh_token"}
            for attempt in range(2):
                try:
                    response = client.post(endpoint, data=form)
                    if response.status_code == 200:
                        return True
                    if response.status_code < 500:
                        return False
                except httpx.RequestError:
                    pass
                if attempt == 0:
                    time.sleep(0.5)
    except (httpx.HTTPError, ValueError):
        pass
    return False


class _TokenResponse(BaseModel):
    access_token: str | None = Field(default=None, min_length=1, repr=False)
    refresh_token: str | None = Field(default=None, min_length=1, repr=False)
    id_token: str | None = Field(default=None, min_length=1, repr=False)
    token_type: str | None = None
    expires_in: float = Field(default=0, ge=0, allow_inf_nan=False)
    scope: str | None = None


def token_request(data: dict[str, str]) -> _TokenResponse:
    """Exchange a code or refresh token using the public OpenAI OAuth client."""
    try:
        response = httpx.post(TOKEN_URL, data=data, timeout=10)
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        raise ChatGPTError("chatgpt_unavailable", "Could not reach ChatGPT sign-in. Try again shortly.", 503) from None
    if not response.is_success:
        error = payload.get("error") if isinstance(payload, dict) else None
        if data["grant_type"] == "refresh_token" and isinstance(error, str) and error in _TERMINAL_REFRESH_CODES:
            raise _session_required()
        if response.status_code >= 500 or response.status_code == 429:
            raise ChatGPTError(
                "chatgpt_unavailable", "ChatGPT sign-in is temporarily unavailable. Try again shortly.", 503
            )
        raise ChatGPTError("chatgpt_auth_rejected", "OpenAI rejected the ChatGPT sign-in. Start sign-in again.")
    try:
        return _TokenResponse.model_validate(payload)
    except ValidationError:
        raise ChatGPTError("chatgpt_auth_rejected", "OpenAI returned an invalid ChatGPT session.") from None


def parse_tokens(grant: _TokenResponse, *, previous: Tokens | None = None) -> Tokens:
    """Validate token response fields and preserve unchanged refresh-grant scopes."""
    scopes = grant.scope.split() if grant.scope is not None else (previous.scopes if previous else [])
    identity = previous.identity if previous else grant.id_token
    access = grant.access_token
    refresh = grant.refresh_token or (previous.refresh if previous else None)
    bearer = grant.token_type and grant.token_type.lower() == "bearer"
    if not identity or (access and (not bearer or any(not 33 <= ord(char) <= 126 for char in access))):
        raise ChatGPTError("chatgpt_auth_rejected", "OpenAI returned an invalid ChatGPT session.")
    if (previous or PLAN_SCOPE in scopes) and (not access or grant.expires_in <= 0 or not refresh):
        raise ChatGPTError("chatgpt_auth_rejected", "OpenAI returned an incomplete ChatGPT session.")
    return Tokens(
        access=access, refresh=refresh, identity=identity, expires_at=time.time() + grant.expires_in, scopes=scopes
    )


accounts = AccountStore()
