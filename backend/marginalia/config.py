"""Read the provider catalogue and user settings.

Provider definitions and optional manually configured keys live in providers.toml.
The UI writes its preferences to settings.json and stores API keys in the OS credential store.
"""

from __future__ import annotations

import json
import logging
import os
import tomllib
from pathlib import Path
from tempfile import mkstemp
from threading import Lock

from pydantic import BaseModel, Field, ValidationError

from marginalia.credentials import CredentialStoreUnavailable, read_secret, write_secret

logger = logging.getLogger(__name__)
_settings_lock = Lock()
PLACEHOLDER_API_KEY_PREFIX = "PUT_YOUR"


def _resolve_home_dir(env_value: str | None) -> Path | None:
    """Pure resolution of the ``MARGINALIA_HOME`` env var.

    ``None`` (unset or empty) means "stay CWD-relative" — the historical, still-default
    behavior that lets tests isolate ``data/`` and ``providers.toml`` with
    ``monkeypatch.chdir(tmp_path)`` (see ``backend/tests/test_api.py``). Only a non-empty
    value anchors the paths to a fixed directory, for running the installed console script
    from outside the repo checkout (BE-11).
    """
    return Path(env_value) if env_value else None


def _resolve_paths(home: Path | None) -> tuple[Path, Path, Path]:
    """Derive ``(data_dir, settings_path, providers_path)`` from an optional anchor dir.

    ``home=None`` keeps every path relative, resolved against the process CWD at each
    filesystem call — exactly the pre-``MARGINALIA_HOME`` behavior.
    """
    data_dir = (home / "data") if home else Path("data")
    settings_path = data_dir / "settings.json"
    providers_path = (home / "providers.toml") if home else Path("providers.toml")
    return data_dir, settings_path, providers_path


_MARGINALIA_HOME = _resolve_home_dir(os.environ.get("MARGINALIA_HOME"))
DATA_DIR, SETTINGS_PATH, PROVIDERS_PATH = _resolve_paths(_MARGINALIA_HOME)


class ProviderConfig(BaseModel):
    """An OCR backend from the catalogue (``providers.toml``)."""

    id: str
    display_name: str
    kind: str  # "local" | "cloud"
    base_url: str | None = None
    api_key: str | None = Field(default=None, repr=False)
    credentials_unavailable: bool = False
    default_model: str | None = None


# ponytail: curated list; fetch from the API if it drifts. Gemini's own ``/models`` endpoint lists
# dozens of models unrelated to OCR (embeddings, text-only, deprecated previews), so the picker
# offers this hand-picked, vision-capable subset instead of the raw probe result (issue #148).
CLOUD_MODELS: dict[str, list[str]] = {
    "gemini": [
        "gemini-2.5-flash",
        "gemini-2.5-pro",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
    ],
}


class Settings(BaseModel):
    """The user's live choices (``data/settings.json``), editable from the UI."""

    vault_path: str | None = None
    scan_folder: str | None = None
    active_provider: str | None = None
    active_model: str | None = None
    strategies: list[str] = Field(default_factory=lambda: ["mirror"])


def load_providers(path: Path = PROVIDERS_PATH) -> list[ProviderConfig]:
    """Read the provider catalogue. Empty list if the file does not exist yet."""
    if not path.exists():
        return []
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    providers = [ProviderConfig(**entry) for entry in raw.get("providers", [])]
    for provider in providers:
        if provider.id == "claude" and provider.display_name == "Claude (cloud, subscription)":
            provider.display_name = "Claude (cloud)"
    return providers


def provider_key_name(provider_id: str) -> str:
    """Return the credential name for a provider's user-supplied API key."""
    return f"api-key:{provider_id}"


def resolve_provider_credentials(provider: ProviderConfig) -> ProviderConfig:
    """Overlay a protected UI key on the catalogue's optional manually configured key."""
    if provider.kind != "cloud":
        return provider
    static_key = provider.api_key
    if static_key and static_key.startswith(PLACEHOLDER_API_KEY_PREFIX):
        provider = provider.model_copy(update={"api_key": None})
    try:
        key = read_secret(provider_key_name(provider.id))
    except CredentialStoreUnavailable:
        return provider.model_copy(update={"credentials_unavailable": True})
    if not key or key.startswith(PLACEHOLDER_API_KEY_PREFIX):
        return provider
    return provider.model_copy(update={"api_key": key})


def _read_settings_object(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def migrate_legacy_api_keys(path: Path = SETTINGS_PATH) -> None:
    """Move legacy UI keys into protected storage before rewriting the settings file."""
    with _settings_lock:
        try:
            raw = _read_settings_object(path)
            keys = raw.get("api_keys")
            if not isinstance(keys, dict):
                return
            for provider_id, key in keys.items():
                if not isinstance(key, str):
                    return  # Keep a malformed legacy key for manual recovery.
                if key:
                    name = provider_key_name(provider_id)
                    # Preserve newer values from earlier partial migrations or credential updates.
                    if read_secret(name) is None:
                        write_secret(name, key)
            del raw["api_keys"]
            write_text_atomic(path, json.dumps(raw, indent=2))
        except (CredentialStoreUnavailable, OSError):
            logger.warning("Legacy OCR keys could not be migrated. Enable the OS credential store and restart.")


def load_settings(path: Path = SETTINGS_PATH) -> Settings:
    """Read the user's choices. Defaults if nothing has been saved yet, or if the file is corrupt.

    BE-12: every route that touches settings calls this, so a malformed ``settings.json`` (a crash
    mid-write predating ``write_text_atomic``, or manual editing) must not 500 every endpoint in the
    app. ``model_validate_json`` raises ``ValidationError`` for both invalid JSON syntax and schema
    mismatches (pydantic v2 wraps the JSON parser's errors the same way), so catching just that one
    exception type covers both failure shapes. Losing the user's saved choices is an acceptable
    trade for keeping the app usable — the alternative is bricking it until they hand-delete a file
    they were promised never to touch.
    """
    if not path.exists():
        return Settings()
    try:
        return Settings.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError:
        logger.warning("Corrupt settings.json at %s — falling back to defaults.", path)
        return Settings()


def save_settings(settings: Settings, path: Path = SETTINGS_PATH) -> None:
    """Persist the user's choices (the UI calls this whenever something changes)."""
    with _settings_lock:
        data = settings.model_dump()
        legacy = _read_settings_object(path)
        if "api_keys" in legacy:
            # Settings edits must not discard legacy keys after a failed migration.
            data["api_keys"] = legacy["api_keys"]
        path.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(path, json.dumps(data, indent=2))


def write_text_atomic(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Replace a text file through a unique sibling temporary file."""
    descriptor, temporary_name = mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding=encoding) as temporary_file:
            temporary_file.write(text)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)
