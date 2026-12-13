"""Store Marginalia secrets in the current user's operating system credential store."""

from __future__ import annotations

import os
import sys
from hashlib import sha256
from pathlib import Path

from keyring.backend import KeyringBackend


class CredentialStoreUnavailable(RuntimeError):
    """The operating system could not complete a credential operation."""


def _backend() -> KeyringBackend:
    # Select only native backends. keyring's automatic selection also loads third-party plugins.
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring

        return WinVaultKeyring()
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring

        return Keyring()
    if sys.platform == "linux":
        from keyring.backends.SecretService import Keyring

        return Keyring()
    raise CredentialStoreUnavailable("No supported credential store for this platform.")


def _service() -> str:
    home = Path(os.environ.get("MARGINALIA_HOME") or ".").resolve()
    installation = sha256(os.path.normcase(str(home)).encode()).hexdigest()[:24]
    return f"marginalia-{installation}"


def read_secret(name: str) -> str | None:
    """Return a secret for this installation, or None when it is absent."""
    try:
        return _backend().get_password(_service(), name)
    except Exception:
        raise CredentialStoreUnavailable("Unlock or enable your OS credential store.") from None


def write_secret(name: str, secret: str) -> None:
    """Store or replace a secret, failing if the protected store cannot write it."""
    try:
        _backend().set_password(_service(), name, secret)
    except Exception:
        raise CredentialStoreUnavailable("Unlock or enable your OS credential store.") from None


def delete_secret(name: str) -> None:
    """Remove a stored secret if it exists."""
    try:
        backend = _backend()
        service = _service()
        if backend.get_password(service, name) is not None:
            backend.delete_password(service, name)
    except Exception:
        raise CredentialStoreUnavailable("Unlock or enable your OS credential store.") from None
