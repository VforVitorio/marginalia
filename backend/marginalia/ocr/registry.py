"""Build the active OCR engine from the provider catalogue and settings."""

from __future__ import annotations

from marginalia.config import ProviderConfig, Settings, load_providers, load_settings, resolve_provider_credentials
from marginalia.ocr.anthropic import DEFAULT_CLAUDE_MODEL, AnthropicEngine
from marginalia.ocr.engine import EngineKind, OCREngine, OCRSelection
from marginalia.ocr.openai_compat import OpenAICompatEngine


class ProviderSelectionError(ValueError):
    """The selected OCR provider, model, or account is unavailable."""


def build_engine(provider: ProviderConfig, model: str | None = None, *, account_id: str | None = None) -> OCREngine:
    """Create the engine for a catalogue provider."""
    if account_id is not None:
        raise ProviderSelectionError("This OCR provider does not support account selection.")
    chosen_model = model or provider.default_model
    if provider.id == "claude":
        return AnthropicEngine(
            model=chosen_model or DEFAULT_CLAUDE_MODEL, display_name=provider.display_name, api_key=provider.api_key
        )
    if not provider.base_url:
        raise ValueError(f"Provider '{provider.id}' needs a base_url (it is not Claude).")
    if not chosen_model:
        raise ValueError(f"Provider '{provider.id}' needs a model (none configured).")
    kind: EngineKind = "cloud" if provider.kind == "cloud" else "local"
    return OpenAICompatEngine(
        id=provider.id,
        display_name=provider.display_name,
        kind=kind,
        base_url=provider.base_url,
        model=chosen_model,
        api_key=provider.api_key,
    )


def selected_binding(settings: Settings | None = None) -> OCRSelection | None:
    """Read the effective provider/model selection without consulting remote providers."""
    settings = settings or load_settings()
    providers = load_providers()
    if settings.active_provider:
        provider = _find_provider(settings.active_provider, providers)
    elif providers:
        provider = providers[0]
    else:
        return None

    model = settings.active_model or provider.default_model
    if not model and provider.id == "claude":
        model = DEFAULT_CLAUDE_MODEL
    account_id = settings.active_provider_account_id if provider.requires_account else None
    if not model or (provider.requires_account and not account_id):
        return None
    return OCRSelection(provider_id=provider.id, model=model, account_id=account_id)


def _find_provider(provider_id: str, providers: list[ProviderConfig]) -> ProviderConfig:
    for provider in providers:
        if provider.id == provider_id:
            return provider
    raise ProviderSelectionError("The saved OCR provider is unavailable. Restore it or select another provider.")


def engine_for_selection(provider_id: str, model: str, *, account_id: str | None = None) -> OCREngine:
    """Open an engine for an exact job selection, without using current settings."""
    provider = _find_provider(provider_id, load_providers())
    if provider.requires_account and account_id is None:
        raise ProviderSelectionError("The OCR job needs an account. Connect an account and choose it in Review.")
    if not model.strip():
        raise ProviderSelectionError("Choose an OCR model before continuing.")
    try:
        return build_engine(resolve_provider_credentials(provider), model, account_id=account_id)
    except ProviderSelectionError:
        raise
    except ValueError:
        raise ProviderSelectionError("The saved OCR provider is not configured for this model.") from None
