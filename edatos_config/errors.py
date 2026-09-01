"""Exceptions raised by the eDatos configuration client."""

from __future__ import annotations


class ConfigurationError(Exception):
    """Base error: the configuration could not be bootstrapped or read.

    Mirrors the failures the Java `ConfigurationServiceImpl` signals with
    `IllegalArgumentException` (incomplete bootstrap) and `IllegalStateException`
    (unreachable or empty configuration table).
    """


class PropertyNotFoundError(ConfigurationError):
    """A required property is missing or empty in the configuration table."""

    def __init__(self, key: str) -> None:
        super().__init__(f"Configuration property not found: {key}")
        self.key = key


class DecryptionError(ConfigurationError):
    """A `.password` property could not be decrypted."""

    def __init__(self, key: str | None = None) -> None:
        target = f" for property {key}" if key else ""
        super().__init__(f"Could not decrypt the configuration value{target}")
        self.key = key
