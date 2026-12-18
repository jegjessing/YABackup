"""Secret storage (repository passwords, cloud keys) via the system keyring."""

from __future__ import annotations

from typing import Protocol

SERVICE = "yabackup"
PASSWORD_FIELD = "password"


class SecretError(RuntimeError):
    pass


class SecretStore(Protocol):
    def get(self, repository_id: str, field: str) -> str | None: ...

    def set(self, repository_id: str, field: str, value: str) -> None: ...

    def delete(self, repository_id: str, field: str) -> None: ...


def _key(repository_id: str, field: str) -> str:
    return f"{repository_id}:{field}"


class KeyringSecretStore:
    """Stores secrets in the system keyring.

    Linux: Secret Service (GNOME Keyring, KeePassXC) or KWallet. macOS: the login
    Keychain. Windows: Credential Manager. The `keyring` package picks the backend.
    """

    def __init__(self) -> None:
        try:
            import keyring  # optional at import time
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise SecretError("The 'keyring' package is not installed.") from exc
        self._keyring = keyring

    def get(self, repository_id: str, field: str) -> str | None:
        try:
            return self._keyring.get_password(SERVICE, _key(repository_id, field))
        except Exception as exc:  # keyring raises backend specific errors
            raise SecretError(f"Could not read from keyring: {exc}") from exc

    def set(self, repository_id: str, field: str, value: str) -> None:
        try:
            self._keyring.set_password(SERVICE, _key(repository_id, field), value)
        except Exception as exc:
            raise SecretError(f"Could not write to keyring: {exc}") from exc

    def delete(self, repository_id: str, field: str) -> None:
        try:
            self._keyring.delete_password(SERVICE, _key(repository_id, field))
        except self._keyring.errors.PasswordDeleteError:
            pass
        except Exception as exc:
            raise SecretError(f"Could not delete from keyring: {exc}") from exc


class MemorySecretStore:
    """In-memory store, used by tests."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, repository_id: str, field: str) -> str | None:
        return self.values.get(_key(repository_id, field))

    def set(self, repository_id: str, field: str, value: str) -> None:
        self.values[_key(repository_id, field)] = value

    def delete(self, repository_id: str, field: str) -> None:
        self.values.pop(_key(repository_id, field), None)
