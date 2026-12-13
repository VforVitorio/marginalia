"""Native credential dispatch and lossless legacy settings migration."""

from __future__ import annotations

import json

import pytest

from marginalia import credentials
from marginalia.config import migrate_legacy_api_keys, provider_key_name, save_settings
from marginalia.credentials import CredentialStoreUnavailable, delete_secret, read_secret, write_secret


class MemoryKeyring:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.items.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.items[service, username] = password

    def delete_password(self, service: str, username: str) -> None:
        del self.items[service, username]


@pytest.fixture
def keyring_store(monkeypatch, tmp_path) -> MemoryKeyring:
    store = MemoryKeyring()
    monkeypatch.setattr(credentials, "_backend", lambda: store)
    monkeypatch.setenv("MARGINALIA_HOME", str(tmp_path))
    return store


def test_secrets_are_isolated_by_installation(monkeypatch, tmp_path, keyring_store) -> None:
    write_secret("provider", "first")
    write_secret("provider", "replacement")
    assert read_secret("provider") == "replacement"

    with monkeypatch.context() as settings:
        settings.setenv("MARGINALIA_HOME", str(tmp_path / "other-install"))
        assert read_secret("provider") is None
        write_secret("provider", "other")
        assert read_secret("provider") == "other"

    delete_secret("provider")
    delete_secret("provider")
    assert read_secret("provider") is None
    assert len(keyring_store.items) == 1


def test_secret_operations_sanitize_backend_errors(monkeypatch) -> None:
    def fails():
        raise ValueError("private secret from a native backend")

    monkeypatch.setattr(credentials, "_backend", fails)
    for operation in (lambda: read_secret("name"), lambda: write_secret("name", "key"), lambda: delete_secret("name")):
        with pytest.raises(CredentialStoreUnavailable) as failure:
            operation()
        assert "private secret" not in str(failure.value)
        assert failure.value.__suppress_context__


def test_failed_migration_retains_keys_through_settings_update(monkeypatch, tmp_path, keyring_store) -> None:
    from marginalia.config import Settings

    path = tmp_path / "settings.json"
    old_keys = {"gemini": "legacy-gemini", "claude": "legacy-claude"}
    path.write_text(json.dumps({"api_keys": old_keys, "scan_folder": "initial"}), encoding="utf-8")
    original_contents = path.read_bytes()
    original_write = MemoryKeyring.set_password

    def write_one_then_fail(service: str, username: str, password: str) -> None:
        if username == provider_key_name("claude"):
            raise ValueError("locked")
        original_write(keyring_store, service, username, password)

    with monkeypatch.context() as outage:
        outage.setattr(keyring_store, "set_password", write_one_then_fail)
        migrate_legacy_api_keys(path)
        assert path.read_bytes() == original_contents
        save_settings(Settings(scan_folder="updated"), path)
        assert json.loads(path.read_text(encoding="utf-8"))["api_keys"] == old_keys

    write_secret(provider_key_name("gemini"), "updated-gemini")
    migrate_legacy_api_keys(path)
    migrate_legacy_api_keys(path)
    settings = json.loads(path.read_text(encoding="utf-8"))
    assert settings["scan_folder"] == "updated"
    assert "api_keys" not in settings
    assert read_secret(provider_key_name("gemini")) == "updated-gemini"
    assert read_secret(provider_key_name("claude")) == "legacy-claude"
