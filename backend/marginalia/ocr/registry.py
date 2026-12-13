"""Build the active OCR engine from the provider catalogue and settings."""

from __future__ import annotations

from marginalia.config import ProviderConfig, load_providers, resolve_provider_credentials
from marginalia.ocr.anthropic import DEFAULT_CLAUDE_MODEL, AnthropicEngine
from marginalia.ocr.engine import EngineKind, OCREngine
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


def provider_for_selection(provider_id: str, account_id: str | None) -> ProviderConfig:
    """Validate a provider/account choice against the catalogue without contacting it."""
    provider = next((entry for entry in load_providers() if entry.id == provider_id), None)
    if provider is None:
        raise ProviderSelectionError("The selected OCR provider is unavailable. Restore it or select another provider.")
    if provider.requires_account and account_id is None:
        raise ProviderSelectionError("The OCR job needs an account. Connect an account and choose it in Review.")
    if not provider.requires_account and account_id is not None:
        raise ProviderSelectionError("This OCR provider does not support account selection.")
    return provider


def engine_for_selection(provider_id: str, model: str, *, account_id: str | None = None) -> OCREngine:
    """Open an engine for an exact job selection, without using current settings."""
    provider = provider_for_selection(provider_id, account_id)
    if not model.strip():
        raise ProviderSelectionError("Choose an OCR model before continuing.")
    try:
        return build_engine(resolve_provider_credentials(provider), model, account_id=account_id)
    except ProviderSelectionError:
        raise
    except ValueError:
        raise ProviderSelectionError("The saved OCR provider is not configured for this model.") from None
