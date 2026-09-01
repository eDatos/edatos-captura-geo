"""Bootstrap connection to the eDatos *common metadata* configuration database.

This is the only configuration an application keeps in its own file: where the shared
configuration table lives. It mirrors the four Spring properties the Java
`ConfigurationServiceImpl` reads (`environment.edatos.configuration.db.{url,username,
password,driverName}`), expressed as environment variables.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import unquote, urlsplit

from edatos_config.encryptor import decrypt
from edatos_config.errors import ConfigurationError


ENV_URL = "EDATOS_CONFIGURATION_DB_URL"
ENV_USERNAME = "EDATOS_CONFIGURATION_DB_USERNAME"
ENV_PASSWORD = "EDATOS_CONFIGURATION_DB_PASSWORD"
ENV_DRIVER_NAME = "EDATOS_CONFIGURATION_DB_DRIVER_NAME"
ENV_SCHEMA = "EDATOS_CONFIGURATION_DB_SCHEMA"
ENV_TABLE = "EDATOS_CONFIGURATION_TABLE"
ENV_REFRESH_SECONDS = "EDATOS_CONFIGURATION_REFRESH_SECONDS"
ENV_CONNECT_TIMEOUT_SECONDS = "EDATOS_CONFIGURATION_CONNECT_TIMEOUT_SECONDS"

DEFAULT_TABLE = "tb_data_configurations"
DEFAULT_PORT = 5432
DEFAULT_CONNECT_TIMEOUT_SECONDS = 10

_JDBC_PREFIX = "jdbc:"


@dataclass(frozen=True)
class DatabaseLocation:
    """Where a PostgreSQL database lives, as parsed from a JDBC-style URL."""

    host: str
    port: int
    database: str


@dataclass(frozen=True)
class BootstrapConfig:
    """Everything needed to open the read-only connection to the configuration table."""

    url: str
    username: str
    password: str
    driver_name: str = ""
    schema: str = ""
    table: str = DEFAULT_TABLE
    refresh_seconds: int = 0
    connect_timeout_seconds: int = DEFAULT_CONNECT_TIMEOUT_SECONDS

    @property
    def location(self) -> DatabaseLocation:
        return parse_jdbc_url(self.url)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "BootstrapConfig":
        """Build the configuration from environment variables.

        The password arrives encrypted (`EDatosEncryptor`) and is decrypted here, the
        same way the Java implementation does before opening its pool. Url, username and
        password are mandatory: without any of them there is no configuration at all, so
        the application must fail fast instead of starting half configured.
        """
        env = os.environ if environ is None else environ

        url = _clean(env.get(ENV_URL))
        username = _clean(env.get(ENV_USERNAME))
        encrypted_password = _clean(env.get(ENV_PASSWORD))

        missing = [
            name
            for name, value in ((ENV_URL, url), (ENV_USERNAME, username), (ENV_PASSWORD, encrypted_password))
            if not value
        ]
        if missing:
            raise ConfigurationError(
                "The connection to the eDatos common metadata is not configured: "
                f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} required"
            )

        # Validate the URL now so the error points at the configuration, not at psycopg2.
        parse_jdbc_url(url)

        return cls(
            url=url,
            username=username,
            password=decrypt(encrypted_password),
            driver_name=_clean(env.get(ENV_DRIVER_NAME)),
            schema=_clean(env.get(ENV_SCHEMA)),
            table=_clean(env.get(ENV_TABLE)) or DEFAULT_TABLE,
            refresh_seconds=_positive_int(env.get(ENV_REFRESH_SECONDS), 0),
            connect_timeout_seconds=_positive_int(
                env.get(ENV_CONNECT_TIMEOUT_SECONDS), DEFAULT_CONNECT_TIMEOUT_SECONDS
            ),
        )


def parse_jdbc_url(url: str) -> DatabaseLocation:
    """Split `jdbc:postgresql://host:port/database` into its parts.

    The platform stores JDBC URLs because most eDatos applications are Java ones; the
    plain `postgresql://` form is accepted too. Query parameters are ignored: psycopg2
    takes its options as keyword arguments.
    """
    raw = _clean(url)
    if raw.startswith(_JDBC_PREFIX):
        raw = raw[len(_JDBC_PREFIX) :]

    parts = urlsplit(raw)
    if parts.scheme not in ("postgresql", "postgres"):
        raise ConfigurationError(f"Unsupported database URL, expected a PostgreSQL one: {url}")

    database = unquote(parts.path).lstrip("/")
    try:
        host, port = parts.hostname, parts.port
    except ValueError as error:
        # `urlsplit` defers validation to attribute access: a non-numeric port (an unfilled
        # FILL_ME_WITH_PORT placeholder, typically) only blows up here.
        raise ConfigurationError(f"Database URL with an invalid port: {url}") from error

    if not host or not database:
        raise ConfigurationError(f"Database URL without host or database name: {url}")

    return DatabaseLocation(host=host, port=port or DEFAULT_PORT, database=database)


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _positive_int(value: str | None, default: int) -> int:
    raw = _clean(value)
    if not raw:
        return default
    try:
        parsed = int(raw)
    except ValueError:
        return default
    return parsed if parsed >= 0 else default
