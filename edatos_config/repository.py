"""Read-only access to the `tb_data_configurations` table of the common metadata.

READ-ONLY CONTRACT: this module never modifies the common metadata. The table belongs to
the platform and is shared by every eDatos application, so writing to it from a consumer
is out of the question. Three layers enforce it:

  1. Every session is opened with `readonly=True`, so PostgreSQL itself rejects any write
     with `cannot execute ... in a read-only transaction`.
  2. The only two statements in this file are `SELECT`s.
  3. `tests/test_edatos_config.py` asserts both of the above, and scans the package for
     write statements.

The recommended deployment also gives the application a role with `SELECT` and nothing
else, so the guarantee does not rest on the client alone.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from edatos_config.bootstrap import BootstrapConfig
from edatos_config.errors import ConfigurationError


# Only `conf_key` and `conf_value` are read: the rest of the columns (audit, versioning,
# `system_property`, `externally_published`) are the platform's own bookkeeping.
_SELECT_PROPERTIES = "select conf_key, conf_value from {table}"

# Change detection, identical to the Java implementation's polling query.
_SELECT_LAST_UPDATED = "select max(last_updated) from {table} where last_updated is not null"


@runtime_checkable
class ConfigurationRepository(Protocol):
    """Where the properties come from. Implement it to back the service with anything."""

    def load_all(self) -> dict[str, str]:
        """Every `conf_key` -> `conf_value` pair, still encrypted where applicable."""

    def last_updated(self) -> datetime | None:
        """Most recent modification timestamp, or `None` when the table tracks none."""


class PostgresConfigurationRepository:
    """`tb_data_configurations` on PostgreSQL, read through psycopg2.

    psycopg2 is imported lazily so the rest of the package (encryptor, in-memory source)
    works with no database driver installed.
    """

    def __init__(self, bootstrap: BootstrapConfig) -> None:
        self._bootstrap = bootstrap
        self._table = _validate_table_name(bootstrap.table)

    def load_all(self) -> dict[str, str]:
        rows = self._query(_SELECT_PROPERTIES.format(table=self._table))
        return {key: value for key, value in rows if key and value is not None}

    def last_updated(self) -> datetime | None:
        rows = self._query(_SELECT_LAST_UPDATED.format(table=self._table))
        return rows[0][0] if rows else None

    def _query(self, statement: str) -> list[tuple]:
        """Run one SELECT on a fresh read-only connection and close it.

        Connections are not pooled: the configuration is read a handful of times over the
        life of the process, and holding a connection open against another application's
        database for hours buys nothing.
        """
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(statement)
                return cursor.fetchall()

    def _connect(self):
        import psycopg2  # noqa: PLC0415 - optional dependency, only needed here

        location = self._bootstrap.location
        options = f"-c search_path={self._bootstrap.schema}" if self._bootstrap.schema else None

        try:
            connection = psycopg2.connect(
                host=location.host,
                port=location.port,
                dbname=location.database,
                user=self._bootstrap.username,
                password=self._bootstrap.password,
                connect_timeout=self._bootstrap.connect_timeout_seconds,
                **({"options": options} if options else {}),
            )
        except Exception as error:
            raise ConfigurationError(
                "Error trying to connect to the common metadata database and properties "
                f"cannot be configured: {location.host}:{location.port}/{location.database}"
            ) from error

        # Belt and braces: the server refuses writes even if this client had a bug.
        connection.set_session(readonly=True, autocommit=True)
        return connection


def _validate_table_name(table: str) -> str:
    """Guard the only identifier that reaches the SQL text by interpolation.

    The table name comes from the environment, not from user input, but it is still
    concatenated into the statement (identifiers cannot be bound as parameters), so it is
    restricted to a plain optionally-qualified name.
    """
    parts = table.split(".")
    if len(parts) > 2 or not all(part and part.replace("_", "").isalnum() for part in parts):
        raise ConfigurationError(f"Invalid configuration table name: {table}")
    return table
