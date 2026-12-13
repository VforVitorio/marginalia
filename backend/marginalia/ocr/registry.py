"""Build the active OCR engine from the provider catalogue and settings."""

from __future__ import annotations

import logging

from marginalia.config import ProviderConfig, Settings, load_providers, load_settings, resolve_provider_credentials
from marginalia.ocr.anthropic import DEFAULT_CLAUDE_MODEL, AnthropicEngine
from marginalia.ocr.engine import EngineKind, OCREngine
from marginalia.ocr.openai_compat import OpenAICompatEngine

logger = logging.getLogger(__name__)


def build_engine(provider: ProviderConfig, model: str | None = None) -> OCREngine:
    """Create the engine for a catalogue provider."""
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


def active_engine(
    settings: Settings | None = None,
    providers: list[ProviderConfig] | None = None,
) -> OCREngine:
    """Resolve the active engine from ``settings.json`` + ``providers.toml``."""
    settings = settings or load_settings()
    providers = providers if providers is not None else load_providers()
    if not providers:
        raise ValueError("No providers configured (is providers.toml missing?).")
    chosen = _pick_provider(settings.active_provider, providers)
    return build_engine(resolve_provider_credentials(chosen), settings.active_model)


def _pick_provider(active_id: str | None, providers: list[ProviderConfig]) -> ProviderConfig:
    if active_id:
        match = next((p for p in providers if p.id == active_id), None)
        if match is not None:
            return match
        # BE-18: the saved active provider is gone from the catalogue (renamed/removed in providers.toml).
        # Fall back to the first entry, but say so — a silent switch would OCR with the wrong provider.
        logger.warning("Active provider %r not in the catalogue; falling back to %r.", active_id, providers[0].id)
    return providers[0]  # ponytail: with no user selection, the first in the catalogue
