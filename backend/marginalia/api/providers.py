"""Settings, provider selection, status, and model-admin endpoints (thin: delegate to services)."""

from __future__ import annotations

import asyncio

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from marginalia import config
from marginalia.api.chatgpt import is_chatgpt_local, require_chatgpt_local
from marginalia.api.schemas import (
    ChatGPTAccountOut,
    KeyBody,
    ProviderOut,
    ProvidersOut,
    ProvidersStatusOut,
    ProviderStatus,
    PullBody,
    SelectProvider,
    SettingsUpdate,
)
from marginalia.api.sse import sse_stream
from marginalia.chatgpt_accounts import ChatGPTError, accounts
from marginalia.config import (
    CHATGPT_PROVIDER_ID,
    PLACEHOLDER_API_KEY_PREFIX,
    ProviderConfig,
    Settings,
    has_pending_api_key_migration,
    load_providers,
    load_settings,
    load_settings_snapshot,
    provider_key_name,
    resolve_provider_credentials,
    save_settings,
)
from marginalia.credentials import CredentialStoreUnavailable, write_secret
from marginalia.models_admin import (
    cloud_models,
    ensure_loaded,
    ensure_runtime_ready,
    list_models,
    loadable_models,
    pull_model,
    runtime_status,
    supports_load,
    supports_pull,
)
from marginalia.ocr.anthropic import DEFAULT_CLAUDE_MODEL, get_claude_model
from marginalia.ocr.chatgpt import list_chatgpt_models

router = APIRouter()


def _save_settings(settings: Settings) -> None:
    try:
        save_settings(settings)
    except config.SettingsFileError:
        raise HTTPException(
            status_code=409,
            detail="Could not save settings. Repair or back up and move data/settings.json, then try again.",
        ) from None


@router.get("/settings")
def read_settings() -> Settings:
    return load_settings()


@router.put("/settings")
def write_settings(update: SettingsUpdate, request: Request) -> Settings:
    current = load_settings()
    data = current.model_dump()
    changes = update.model_dump(exclude_none=True)
    if update.active_provider and update.active_provider != current.active_provider:
        data.update(active_model=None, active_provider_account_id=None)
    if (
        "active_provider_account_id" in update.model_fields_set
        and update.active_provider_account_id != current.active_provider_account_id
    ):
        data["active_model"] = None
    data.update(changes)
    if "active_provider_account_id" in update.model_fields_set:
        data["active_provider_account_id"] = update.active_provider_account_id
    settings = Settings(**data)
    if settings.active_provider == CHATGPT_PROVIDER_ID and (
        current.active_provider != CHATGPT_PROVIDER_ID
        or settings.active_provider_account_id != current.active_provider_account_id
        or settings.active_model != current.active_model
    ):
        require_chatgpt_local(request)
        _validate_chatgpt_selection(settings.active_provider_account_id, settings.active_model)
    _save_settings(settings)
    return settings


@router.get("/providers")
def list_provider_catalogue() -> ProvidersOut:
    settings = load_settings()
    providers = [
        ProviderOut(
            id=provider.id,
            display_name=provider.display_name,
            kind=provider.kind,
            current_model=_current_model(provider, settings),
            models=[],  # fetched on demand via /providers/{id}/models — keeps this endpoint non-blocking
        )
        for provider in load_providers()
    ]
    return ProvidersOut(providers=providers, active=settings.active_provider)


@router.get("/providers/status")
async def providers_status(request: Request) -> ProvidersStatusOut:
    """Live per-provider status: runtime reachable? which models loaded? what's the next step?

    BE-16: probes run concurrently, not sequentially — with several local runtimes down plus an
    unreachable cloud key, sequential probing sums every provider's timeout; concurrent probing
    bounds the worst case to the single slowest probe.
    """
    settings, settings_readable = load_settings_snapshot()
    providers = load_providers()
    allow_chatgpt = is_chatgpt_local(request)
    statuses = await asyncio.gather(
        *(
            asyncio.to_thread(_provider_status, provider, settings, allow_chatgpt=allow_chatgpt)
            for provider in providers
        )
    )
    return ProvidersStatusOut(
        providers=list(statuses),
        active=settings.active_provider,
        active_account_id=settings.active_provider_account_id,
        settings_readable=settings_readable,
    )


def _provider_status(provider: ProviderConfig, settings: Settings, *, allow_chatgpt: bool = True) -> ProviderStatus:
    if provider.id == CHATGPT_PROVIDER_ID:
        return _chatgpt_status(provider, settings, allowed=allow_chatgpt)
    provider = resolve_provider_credentials(provider)
    current = _current_model(provider, settings)

    def status(reachable: bool, models: list[str], state: str, hint: str) -> ProviderStatus:
        return ProviderStatus(
            id=provider.id,
            display_name=provider.display_name,
            kind=provider.kind,
            current_model=current,
            reachable=reachable,
            models=models,
            state=state,
            hint=hint,
            requires_account=provider.requires_account,
        )

    if provider.kind == "cloud":
        if not provider.api_key:
            if provider.credentials_unavailable:
                return status(False, [], "key_store_unavailable", "Unlock or enable your OS credential store.")
            if has_pending_api_key_migration(provider.id):
                return status(
                    False,
                    [],
                    "key_migration_pending",
                    "Unlock or enable your OS credential store, then restart to migrate your saved key.",
                )
            return status(False, [], "needs_key", "Add your API key.")
        if provider.id == "claude":
            state, models, hint = _probe_claude(provider.api_key, current or DEFAULT_CLAUDE_MODEL)
            return status(state in {"ready", "no_model"}, models, state, hint)
        # BE-07: a key being *present* isn't the same as being *valid* — probe it with the same
        # cheap GET /models call the local branch already makes (no tokens spent), so a
        # revoked/typo'd key is caught here instead of failing later at OCR time.
        reachable, probed_models = runtime_status(provider)
        if not reachable:
            return status(False, [], "invalid_key", f"{provider.display_name} rejected the API key.")
        # #148: offer the curated model list (falls back to the probe) so the picker shows more
        # than just the default model — the same "pick from a list" UX local providers already have.
        models = cloud_models(provider, probed_models)
        return status(True, models or ([current] if current else []), "ready", "")
    reachable, models = runtime_status(provider)
    if not reachable:
        return status(False, [], "unreachable", f"Start {provider.display_name} — its server isn't reachable.")
    if not models:
        return status(True, [], "no_model", "Running, but no model loaded.")
    return status(True, models, "ready", "")


def _chatgpt_status(provider: ProviderConfig, settings: Settings, *, allowed: bool) -> ProviderStatus:
    current = _current_model(provider, settings)
    status = ProviderStatus(
        id=provider.id,
        display_name=provider.display_name,
        kind=provider.kind,
        requires_account=True,
        current_model=current,
        models=[],
        reachable=False,
        state="needs_chatgpt_sign_in",
        hint="Connect a ChatGPT account.",
    )
    if not allowed:
        status.hint = "Open Marginalia on localhost to use a ChatGPT plan."
        return status
    try:
        saved, status.plan_notice = accounts.snapshot()
        status.accounts = [
            ChatGPTAccountOut(
                id=account.id,
                label=account.label,
                signed_in=account.tokens is not None,
                plan_enabled=account.plan_enabled,
            )
            for account in saved
        ]
        account_id = settings.active_provider_account_id if settings.active_provider == provider.id else None
        if account_id is None:
            if saved:
                status.hint = "Choose a saved ChatGPT account."
            return status
        status.model_names = list_chatgpt_models(account_id)
        status.models = list(status.model_names)
        status.reachable = True
        if not status.models:
            status.state = "no_model"
            status.hint = "This ChatGPT account has no models available for selection."
        elif current and current not in status.model_names:
            status.state = "no_model"
            status.hint = "The saved model is unavailable for this ChatGPT account. Choose another."
        else:
            status.state = "ready"
            status.hint = "" if current else "Choose a ChatGPT model."
    except ChatGPTError as exc:
        status.state = exc.state
        status.hint = str(exc)
    return status


def _probe_claude(api_key: str, model: str) -> tuple[str, list[str], str]:
    try:
        return "ready", [get_claude_model(api_key, model)], ""
    except ValueError:
        return "no_model", [], "Check the configured Claude model ID."
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code in {401, 403}:
            return "invalid_key", [], "Claude rejected the API key or its workspace permissions."
        if code == 404:
            return "no_model", [], "Claude did not report the configured model."
    except httpx.HTTPError:
        pass
    return "unreachable", [], "Could not check the Claude API. Check the connection and try again."


@router.post("/providers/select")
def select_provider(body: SelectProvider, request: Request) -> Settings:
    settings = load_settings()
    model = body.model.strip() if body.model is not None else None
    if body.model is not None and not model:
        raise HTTPException(status_code=422, detail="Choose a non-empty OCR model.")
    provider_changed = settings.active_provider != body.provider_id
    account_changed = "account_id" in body.model_fields_set and settings.active_provider_account_id != body.account_id
    if provider_changed or account_changed:
        settings.active_model = None
    if provider_changed:
        settings.active_provider_account_id = None
    settings.active_provider = body.provider_id
    if model is not None:
        settings.active_model = model
    if "account_id" in body.model_fields_set:
        settings.active_provider_account_id = body.account_id
    if body.provider_id == CHATGPT_PROVIDER_ID:
        require_chatgpt_local(request)
        _validate_chatgpt_selection(settings.active_provider_account_id, settings.active_model)
    _save_settings(settings)
    return settings


@router.get("/providers/{provider_id}/models")
def provider_models(provider_id: str, request: Request) -> list[str]:
    settings = load_settings()
    provider = _provider_or_404(provider_id)
    if provider.id == CHATGPT_PROVIDER_ID:
        require_chatgpt_local(request)
        return _chatgpt_status(provider, settings, allowed=True).models
    if provider.id == "claude":
        return _provider_status(provider, settings).models
    return list_models(resolve_provider_credentials(provider))


@router.get("/providers/{provider_id}/loadable")
def loadable(provider_id: str) -> list[str]:
    """Downloaded models the app can load headless (LM Studio); empty for other providers.

    Returns 503 (not an empty list) when LM Studio can't be reached/started, so the UI can say
    "open LM Studio" instead of the misleading "no models downloaded".
    """
    provider = _provider_or_404(provider_id)
    if not supports_load(provider):
        return []
    if not ensure_runtime_ready(provider):
        raise HTTPException(
            status_code=503,
            detail="LM Studio isn't running and couldn't be started automatically. "
            "Open the LM Studio app (or enable 'run server on login' in its settings), then try again.",
        )
    return loadable_models(provider)


@router.post("/providers/{provider_id}/pull")
async def pull(provider_id: str, body: PullBody) -> StreamingResponse:
    provider = _provider_or_404(provider_id)
    if not supports_pull(provider):
        raise HTTPException(status_code=501, detail="This provider does not support pulling models.")
    return StreamingResponse(sse_stream(pull_model(provider, body.model)), media_type="text/event-stream")


@router.post("/providers/{provider_id}/load")
async def load(provider_id: str, body: PullBody) -> ProviderStatus:
    """Load a model into a local runtime that supports headless loading (LM Studio, issue #44)."""
    settings = load_settings()
    provider = _provider_or_404(provider_id)
    if not supports_load(provider):
        raise HTTPException(status_code=501, detail="This provider cannot load models from the app.")
    loaded = await asyncio.to_thread(ensure_loaded, provider, body.model)
    if not loaded:
        raise HTTPException(
            status_code=502,
            detail=f"Could not load '{body.model}'. Open the LM Studio app (headless start can fail when "
            "the GUI is closed), make sure `lms` is installed (`lmstudio install-cli`), then try again.",
        )
    return _provider_status(provider, settings)


@router.post("/providers/{provider_id}/key")
def set_key(provider_id: str, body: KeyBody) -> ProviderStatus:
    """Save a cloud API key to the OS credential store and return its public status."""
    settings = load_settings()
    provider = _provider_or_404(provider_id)
    if provider.kind != "cloud" or provider.id == CHATGPT_PROVIDER_ID:
        raise HTTPException(status_code=400, detail="This provider does not take an API key.")
    key = body.api_key.get_secret_value().strip()
    if not key or key.startswith(PLACEHOLDER_API_KEY_PREFIX) or any(not 33 <= ord(char) <= 126 for char in key):
        raise HTTPException(status_code=400, detail="Enter a valid API key.")
    try:
        write_secret(provider_key_name(provider_id), key)
    except CredentialStoreUnavailable:
        raise HTTPException(
            status_code=503, detail="Unlock or enable your OS credential store, then try again."
        ) from None
    return _provider_status(provider, settings)


def _current_model(provider: ProviderConfig, settings: Settings) -> str | None:
    if settings.active_provider == provider.id and settings.active_model:
        return settings.active_model
    return provider.default_model or (DEFAULT_CLAUDE_MODEL if provider.id == "claude" else None)


def _validate_chatgpt_selection(account_id: str | None, model: str | None) -> None:
    if not account_id:
        raise HTTPException(422, "Choose a saved ChatGPT account.")
    try:
        if model is not None:
            if model not in list_chatgpt_models(account_id):
                raise ChatGPTError("no_model", "This model is unavailable for the selected ChatGPT account.")
        else:
            account = accounts.session(account_id, require_plan=False)
            if account.plan_enabled:
                list_chatgpt_models(account_id)
    except ChatGPTError as exc:
        raise HTTPException(exc.status, str(exc)) from None


def _provider_or_404(provider_id: str) -> ProviderConfig:
    """Look up a provider in the catalogue."""
    provider = next((entry for entry in load_providers() if entry.id == provider_id), None)
    if provider is None:
        raise HTTPException(status_code=404, detail="Unknown provider.")
    return provider
