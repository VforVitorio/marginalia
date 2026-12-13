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
from typing import Never

from pydantic import BaseModel, Field

from marginalia.credentials import CredentialStoreUnavailable, read_secret, write_secret

logger = logging.getLogger(__name__)
_settings_lock = Lock()
PLACEHOLDER_API_KEY_PREFIX = "PUT_YOUR"
CHATGPT_PROVIDER_ID = "chatgpt"
CHATGPT_PROVIDER_NAME = "ChatGPT plan"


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
    requires_account: bool = False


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
    active_provider_account_id: str | None = None
    strategies: list[str] = Field(default_factory=lambda: ["mirror"])


def load_providers(path: Path = PROVIDERS_PATH) -> list[ProviderConfig]:
    """Read configured providers and append the built-in ChatGPT plan provider."""
    raw = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    providers = [
        ProviderConfig(**entry) for entry in raw.get("providers", []) if entry.get("id") != CHATGPT_PROVIDER_ID
    ]
    for provider in providers:
        if provider.id == "claude" and provider.display_name == "Claude (cloud, subscription)":
            provider.display_name = "Claude (cloud)"
    providers.append(
        ProviderConfig(id=CHATGPT_PROVIDER_ID, display_name=CHATGPT_PROVIDER_NAME, kind="cloud", requires_account=True)
    )
    return providers


def provider_key_name(provider_id: str) -> str:
    """Return the credential name for a provider's user-supplied API key."""
    return f"api-key:{provider_id}"


def resolve_provider_credentials(provider: ProviderConfig) -> ProviderConfig:
    """Overlay a protected UI key on the catalogue's optional manually configured key."""
    if provider.kind != "cloud" or provider.id == CHATGPT_PROVIDER_ID:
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


class SettingsFileError(OSError):
    """Existing settings are invalid or cannot be read or written."""


def _reject_json_constant(_: str) -> Never:
    raise ValueError("Non-standard JSON value in settings.")


def _read_settings_file(path: Path) -> tuple[Settings, dict]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        if path.is_symlink():
            raise SettingsFileError("The settings link points to a missing file.") from None
        return Settings(), {}
    except (OSError, UnicodeError):
        raise SettingsFileError("Could not read the settings file.") from None

    try:
        raw = json.loads(text, parse_constant=_reject_json_constant)
        if not isinstance(raw, dict):
            raise ValueError("Expected a JSON object in settings.")
        keys = raw.get("api_keys", {})
        if not isinstance(keys, dict) or not all(isinstance(value, str) for value in keys.values()):
            raise ValueError("Invalid legacy provider keys in settings.")
        return Settings.model_validate(raw), raw
    except (ValueError, RecursionError):
        raise SettingsFileError("Malformed settings file.") from None


def has_pending_api_key_migration(provider_id: str, path: Path = SETTINGS_PATH) -> bool:
    """Check for a legacy key without exposing it to provider resolution."""
    try:
        _, raw = _read_settings_file(path)
    except SettingsFileError:
        return False

    key = raw.get("api_keys", {}).get(provider_id, "").strip()
    return bool(key) and not key.startswith(PLACEHOLDER_API_KEY_PREFIX)


def migrate_legacy_api_keys(path: Path = SETTINGS_PATH) -> None:
    """Move legacy UI keys into protected storage before rewriting the settings file."""
    with _settings_lock:
        try:
            _, raw = _read_settings_file(path)
        except SettingsFileError:
            logger.warning("Skipped OCR key migration. Recover data/settings.json before restarting.")
            return

        if "api_keys" not in raw:
            return

        try:
            for provider_id, key in raw["api_keys"].items():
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
    """Read settings. Use defaults until an unreadable or damaged file can be recovered."""
    settings, _ = load_settings_snapshot(path)
    return settings


def load_settings_snapshot(path: Path = SETTINGS_PATH) -> tuple[Settings, bool]:
    """Return settings and distinguish a missing file from an unreadable file."""
    try:
        settings, _ = _read_settings_file(path)
    except SettingsFileError:
        logger.warning("Could not load settings.json. Using defaults without modifying the file.")
        return Settings(), False
    return settings, True


def save_settings(settings: Settings, path: Path = SETTINGS_PATH) -> None:
    """Persist preferences, preserving unreadable settings and unmigrated legacy keys."""
    with _settings_lock:
        _, existing = _read_settings_file(path)
        data = settings.model_dump()
        if "api_keys" in existing:
            # Settings edits must not discard legacy keys after a failed migration.
            data["api_keys"] = existing["api_keys"]
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_text_atomic(path, json.dumps(data, indent=2))
        except OSError:
            raise SettingsFileError("Could not write the settings file.") from None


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
