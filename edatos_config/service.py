"""The configuration service: a cached, prefixed, read-only view of the shared table."""

from __future__ import annotations

import threading
import time
from typing import Mapping

from edatos_config.errors import ConfigurationError
from edatos_config.repository import ConfigurationRepository
from edatos_config.source import (
    BasePropertySource,
    PropertySource,
    _UnprefixedView,
    resolve_value,
)


class ConfigurationService(BasePropertySource):
    """Reads the properties of one application from the eDatos common metadata.

    Every application owns a prefix (`edatos.<app>.`), so callers ask for the short key
    (`db.url`) and the prefix is applied here. The keys the whole platform shares carry
    no prefix and are read through `unprefixed()`. The whole table is loaded once and
    cached: the Java implementation does the same, because the alternative is a query per
    lookup on a database shared by the entire platform.

    With `refresh_seconds > 0` the cache is revalidated lazily: at most once per interval
    the service compares `max(last_updated)` with the value seen at load time and reloads
    only when it changed. There is no background thread; refreshing happens on the read
    that finds the cache stale.
    """

    def __init__(
        self,
        repository: ConfigurationRepository,
        *,
        prefix: str = "",
        refresh_seconds: int = 0,
    ) -> None:
        self._repository = repository
        self._prefix = prefix
        self._refresh_seconds = max(0, refresh_seconds)
        self._lock = threading.Lock()
        self._values: dict[str, str] | None = None
        self._last_updated = None
        self._checked_at = 0.0

    @property
    def prefix(self) -> str:
        return self._prefix

    def qualified_key(self, key: str) -> str:
        return self._prefix + key

    def find_property(self, key: str) -> str | None:
        values = self._ensure_loaded()
        return resolve_value(self.qualified_key(key), values.get(self._prefix + key))

    def properties(self) -> Mapping[str, str]:
        """Snapshot of this application's properties, with the prefix stripped.

        Values are returned raw: `.password` entries stay encrypted, so dumping this for
        diagnostics cannot leak a secret.
        """
        values = self._ensure_loaded()
        return {
            key[len(self._prefix) :]: value
            for key, value in values.items()
            if key.startswith(self._prefix)
        }

    def unprefixed(self) -> PropertySource:
        """Reader for the platform-wide keys, sharing this service's cache and refresh."""
        return _UnprefixedView(self._ensure_loaded)

    def reload(self) -> None:
        with self._lock:
            self._load()

    def _ensure_loaded(self) -> dict[str, str]:
        with self._lock:
            if self._values is None:
                self._load()
            elif self._is_due_for_check():
                self._refresh_if_changed()
            return self._values

    def _load(self) -> None:
        values = self._repository.load_all()
        if not values:
            raise ConfigurationError(
                "The common metadata configuration table is empty and properties cannot "
                "be configured"
            )
        self._values = values
        self._last_updated = self._repository.last_updated()
        self._checked_at = time.monotonic()

    def _is_due_for_check(self) -> bool:
        if not self._refresh_seconds:
            return False
        return time.monotonic() - self._checked_at >= self._refresh_seconds

    def _refresh_if_changed(self) -> None:
        """Reload only when the table moved; a failed check keeps the cached values.

        The configuration database being briefly unreachable must not break an already
        running application, so a refresh error is swallowed and retried next interval.
        """
        self._checked_at = time.monotonic()
        try:
            if self._repository.last_updated() != self._last_updated:
                self._load()
        except ConfigurationError:
            pass
