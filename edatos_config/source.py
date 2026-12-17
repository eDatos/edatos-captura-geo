"""The contract consumers depend on, plus an in-memory implementation.

Applications should type their configuration against `PropertySource`, never against
`ConfigurationService`: that way tests (and any deployment without a common metadata
database) can hand over an `InMemoryPropertySource` with no further changes.
"""

from __future__ import annotations

from typing import Callable, Mapping, Protocol, runtime_checkable

from edatos_config.encryptor import decrypt
from edatos_config.errors import ConfigurationError, DecryptionError, PropertyNotFoundError


PASSWORD_KEY_SUFFIX = ".password"

_TRUE_VALUES = frozenset({"true", "yes", "on", "1"})
_FALSE_VALUES = frozenset({"false", "no", "off", "0"})


@runtime_checkable
class PropertySource(Protocol):
    """Read-only access to a set of configuration properties."""

    def find_property(self, key: str) -> str | None:
        """Value of `key`, or `None` when it is absent or empty."""

    def retrieve_property(self, key: str) -> str:
        """Value of `key`, raising `PropertyNotFoundError` when it is absent or empty."""

    # Strict typed reads: no default, so a missing or malformed value stops the caller.
    def retrieve_int(self, key: str) -> int: ...

    def retrieve_float(self, key: str) -> float: ...

    def retrieve_bool(self, key: str) -> bool: ...

    # Tolerant reads, for consumers that do want a fallback.
    def get(self, key: str, default: str) -> str: ...

    def get_int(self, key: str, default: int) -> int: ...

    def get_float(self, key: str, default: float) -> float: ...

    def get_bool(self, key: str, default: bool) -> bool: ...

    def properties(self) -> Mapping[str, str]:
        """Snapshot of every property, with the prefix already stripped."""

    def unprefixed(self) -> "PropertySource":
        """View of the same properties without the application prefix."""

    def reload(self) -> None:
        """Discard the cache so the next read sees the current values."""


class BasePropertySource:
    """Typed getters shared by every source; subclasses only provide `find_property`."""

    def find_property(self, key: str) -> str | None:  # pragma: no cover - overridden
        raise NotImplementedError

    def properties(self) -> Mapping[str, str]:  # pragma: no cover - overridden
        raise NotImplementedError

    def reload(self) -> None:
        """No-op by default: only sources backed by a database have something to discard."""

    def unprefixed(self) -> "PropertySource":
        """View of the same properties with no application prefix.

        A handful of keys belong to the platform and not to any single application
        (`metamac.internationalization.languages`, `metamac.api.style.header.url`): they
        are stored with no `edatos.<app>.` prefix and every application reads the very
        same value. Returning `self` is the right answer for a source that has no prefix
        to begin with; the prefixed ones override this.
        """
        return self

    def qualified_key(self, key: str) -> str:
        """The key as it is stored, prefix included. Only used to report errors.

        Callers ask for the short key (`db.url`), but whoever has to fix the problem works
        on the shared table, where the same short key belongs to several applications. So
        every message names the full one.
        """
        return key

    def retrieve_property(self, key: str) -> str:
        value = self.find_property(key)
        if value is None:
            raise PropertyNotFoundError(self.qualified_key(key))
        return value

    def retrieve_int(self, key: str) -> int:
        return self._convert(key, int, "an integer")

    def retrieve_float(self, key: str) -> float:
        return self._convert(key, float, "a decimal number")

    def retrieve_bool(self, key: str) -> bool:
        raw = self.retrieve_property(key).strip().lower()
        if raw in _TRUE_VALUES:
            return True
        if raw in _FALSE_VALUES:
            return False
        raise ConfigurationError(
            f"Configuration property {self.qualified_key(key)} must be a boolean "
            f"({', '.join(sorted(_TRUE_VALUES | _FALSE_VALUES))}) but was {raw!r}"
        )

    def _convert(self, key: str, converter, expected: str):
        """Convert a required value, failing loudly when it is malformed.

        No fallback on purpose: the caller asked for this property because it has no
        sensible substitute, so a typo in the configuration table has to surface at
        startup instead of being papered over.
        """
        raw = self.retrieve_property(key)
        try:
            return converter(raw.strip())
        except ValueError as error:
            raise ConfigurationError(
                f"Configuration property {self.qualified_key(key)} must be {expected} "
                f"but was {raw!r}"
            ) from error

    def get(self, key: str, default: str) -> str:
        value = self.find_property(key)
        return default if value is None else value

    def get_int(self, key: str, default: int) -> int:
        return self._parse(key, default, int)

    def get_float(self, key: str, default: float) -> float:
        return self._parse(key, default, float)

    def get_bool(self, key: str, default: bool) -> bool:
        value = self.find_property(key)
        if value is None:
            return default
        normalized = value.strip().lower()
        if normalized in _TRUE_VALUES:
            return True
        if normalized in _FALSE_VALUES:
            return False
        return default

    def _parse(self, key: str, default, converter):
        """Fall back to the default on a missing or malformed value.

        Only for the tolerant `get_*` family: a consumer that passes a default is saying
        it can live without the property, so a typo keeps it running with a sensible
        value and the wrong one stays visible in the configuration table. The `retrieve_*`
        family does the opposite and fails.
        """
        value = self.find_property(key)
        if value is None:
            return default
        try:
            return converter(value.strip())
        except ValueError:
            return default


class InMemoryPropertySource(BasePropertySource):
    """Source backed by a plain dictionary.

    A drop-in replacement for `ConfigurationService`, so it honours the same two rules:
    keys are stored with the application `prefix` and looked up without it, and values
    under a `.password` key are decrypted on read. That lets a test feed exactly what the
    shared table would hold. Pass `decrypt_passwords=False` to store plaintext instead.
    """

    def __init__(
        self,
        values: Mapping[str, str],
        *,
        prefix: str = "",
        decrypt_passwords: bool = True,
    ) -> None:
        self._values = {key: value for key, value in values.items()}
        self._prefix = prefix
        self._decrypt_passwords = decrypt_passwords

    @property
    def prefix(self) -> str:
        return self._prefix

    def qualified_key(self, key: str) -> str:
        return self._prefix + key

    def find_property(self, key: str) -> str | None:
        return resolve_value(
            self.qualified_key(key),
            self._values.get(self._prefix + key),
            decrypt_passwords=self._decrypt_passwords,
        )

    def properties(self) -> Mapping[str, str]:
        return {
            key[len(self._prefix) :]: value
            for key, value in self._values.items()
            if key.startswith(self._prefix)
        }

    def unprefixed(self) -> PropertySource:
        return _UnprefixedView(
            lambda: self._values, decrypt_passwords=self._decrypt_passwords
        )


class _UnprefixedView(BasePropertySource):
    """Reads the platform-wide keys of a source that otherwise carries a prefix.

    It works over the owner's snapshot instead of taking its own: those keys live in the
    very same table, so reading them must not open a second connection nor see a
    different photo of it. Everything else is inherited — the strict `retrieve_*` family,
    the tolerant `get_*` one and the identity `qualified_key`, which is already the full
    key because these have no prefix to add.
    """

    def __init__(
        self,
        snapshot: Callable[[], Mapping[str, str]],
        *,
        decrypt_passwords: bool = True,
    ) -> None:
        self._snapshot = snapshot
        self._decrypt_passwords = decrypt_passwords

    def find_property(self, key: str) -> str | None:
        return resolve_value(
            key, self._snapshot().get(key), decrypt_passwords=self._decrypt_passwords
        )

    def properties(self) -> Mapping[str, str]:
        """Every key of the table, application prefixes included: nothing is stripped."""
        return dict(self._snapshot())


def resolve_value(key: str, value: str | None, *, decrypt_passwords: bool = True) -> str | None:
    """Normalize a raw value: empty means absent, and `.password` keys are decrypted.

    The suffix convention comes from the platform: `ConfigurationServiceImpl.findProperty`
    decrypts any key ending in `.password` and leaves everything else untouched.
    """
    if value is None or not value.strip():
        return None
    if decrypt_passwords and key.endswith(PASSWORD_KEY_SUFFIX):
        try:
            return decrypt(value)
        except DecryptionError as error:
            raise DecryptionError(key) from error
    return value
