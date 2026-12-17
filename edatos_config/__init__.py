"""Client for the eDatos *common metadata* configuration database.

Self-contained on purpose: nothing here imports from the hosting application, so the
package can be extracted as a standalone library. See `README.md` for the contract.

Typical use:

    from edatos_config import build_service_from_env

    configuration = build_service_from_env("edatos.ipc-calculator.")
    database_url = configuration.retrieve_property("db.url")
    password = configuration.retrieve_property("db.password")  # decrypted automatically
"""

from __future__ import annotations

from typing import Mapping

from edatos_config.bootstrap import BootstrapConfig, DatabaseLocation, parse_jdbc_url
from edatos_config.encryptor import decrypt, encrypt
from edatos_config.errors import ConfigurationError, DecryptionError, PropertyNotFoundError
from edatos_config.repository import ConfigurationRepository, PostgresConfigurationRepository
from edatos_config.service import ConfigurationService
from edatos_config.source import (
    PASSWORD_KEY_SUFFIX,
    BasePropertySource,
    InMemoryPropertySource,
    PropertySource,
)


__all__ = [
    "PASSWORD_KEY_SUFFIX",
    "BasePropertySource",
    "BootstrapConfig",
    "ConfigurationError",
    "ConfigurationRepository",
    "ConfigurationService",
    "DatabaseLocation",
    "DecryptionError",
    "InMemoryPropertySource",
    "PostgresConfigurationRepository",
    "PropertyNotFoundError",
    "PropertySource",
    "build_service_from_env",
    "decrypt",
    "encrypt",
    "parse_jdbc_url",
]


def build_service_from_env(
    prefix: str = "",
    environ: Mapping[str, str] | None = None,
) -> ConfigurationService:
    """Wire the PostgreSQL-backed service from the `EDATOS_CONFIGURATION_*` variables.

    Raises `ConfigurationError` when the bootstrap connection is not configured; the
    database is not contacted until the first property is read.
    """
    bootstrap = BootstrapConfig.from_env(environ)
    return ConfigurationService(
        PostgresConfigurationRepository(bootstrap),
        prefix=prefix,
        refresh_seconds=bootstrap.refresh_seconds,
    )
