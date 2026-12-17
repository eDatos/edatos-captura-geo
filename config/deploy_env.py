"""Renders `deploy.env` (local) or one container's environment (`--target`, Swarm) from the common metadata.

See CLAUDE.md, "How configuration fits together" and "Deployment (Swarm)".
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit

from edatos_config import (
    ConfigurationError,
    PropertySource,
    build_service_from_env,
    parse_jdbc_url,
)


KEY_PREFIX = "edatos.captura-geo."

# Platform-wide keys: no prefix, read through unprefixed(), never seeded by this repo.
PLATFORM_NAVBAR_URL_KEY = "metamac.navbar.url"
PLATFORM_THEME_CSS_URL_KEY = "metamac.app.style.css.url"
PLATFORM_CAS_LOGOUT_URL_KEY = "metamac.security.cas_service_logout_url"


def _integer(value: str) -> None:
    int(value)


def _boolean(value: str) -> None:
    if value.strip().lower() not in ("true", "false", "yes", "no", "on", "off", "1", "0"):
        raise ValueError("expected a boolean (true/false)")


def _decimal(value: str) -> None:
    float(value)


def _database_name(value: str) -> str:
    """Only the name: host and port of that JDBC URL are pinned by the `.dev.db` template."""
    return parse_jdbc_url(value).database


def _database_host(value: str) -> str:
    return parse_jdbc_url(value).host


def _database_port(value: str) -> str:
    return str(parse_jdbc_url(value).port)


def _url_path(value: str) -> str:
    """The prefix an application is served under: `https://h/a/b/` -> `/a/b`; a root URL -> ``."""
    return urlsplit(value).path.rstrip("/")


def _suffix(suffix: str) -> Callable[[str], str]:
    return lambda value: value.rstrip("/") + suffix


@dataclass(frozen=True)
class Property:
    """One `deploy.env` variable and the common-metadata key it is resolved from."""

    variable: str
    key: str
    #: Header emitted above this variable in the generated file.
    section: str = ""
    #: Read without the application prefix, through `unprefixed()`.
    platform: bool = False
    #: A missing or empty value is tolerated and emitted as an empty string.
    optional: bool = False
    #: Fails fast on a malformed value; the raw string is emitted either way.
    check: Callable[[str], None] | None = None
    #: Projects the stored value onto the variable (only the two JDBC URLs need it).
    transform: Callable[[str], str] | None = None


# Adding a parameter = a row in the table plus a line here, in deploy.env.example's order.
PROPERTIES: tuple[Property, ...] = (
    Property("OSM_PUBLIC_URL", "osm.public_url", section="Public URLs (browser side)"),
    Property("OSMCHA_PUBLIC_URL", "osmcha.public_url"),
    Property("ADIFF_PUBLIC_URL", "adiff.public_url"),
    # EDATOS-5941: path prefix of each application, derived from its public URL (empty at the root).
    Property("OSM_BASE_PATH", "osm.public_url", transform=_url_path),
    Property("OSMCHA_BASE_PATH", "osmcha.public_url", transform=_url_path),
    Property("OSM_INTERNAL_URL", "osm.internal_url", section="OSM URL used by OSMCha (equal to the public one on a real domain)"),
    Property("OSM_PLANET_BASE_URL", "osm.planet_base_url"),
    Property("SERVER_URL", "osm.server_host", section="Rails Port: host (no scheme) and protocol the OSM announces itself with"),
    Property("SERVER_PROTOCOL", "osm.server_protocol"),
    Property("WEB_PORT", "osm.web_port", section="Host ports published by docker compose", check=_integer),
    Property("OSMCHA_PORT", "osmcha.web_port", check=_integer),
    Property("FEED_PORT", "feed.web_port", check=_integer),
    Property("ADIFF_PORT", "adiff.web_port", check=_integer),
    Property("MINUTE_PORT", "minute.web_port", check=_integer),
    Property("OSM_DB_PORT", "osm.db_port", check=_integer),
    Property("OSMCHA_DB_PORT", "osmcha.db_port", check=_integer),
    Property("OAUTHLIB_INSECURE_TRANSPORT", "oauth.insecure_transport", section="OAuth / security (1 allows OAuth2 over http locally; 0 on HTTPS)", check=_integer),
    Property("APIDB_NAME", "osm.db.url", section="OSM database (apidb) and administrator user", transform=_database_name),
    Property("APIDB_USER", "osm.db.username"),
    Property("APIDB_PASSWORD", "osm.db.password"),
    Property("ADMIN_MAIL", "osm.admin.mail"),
    Property("ADMIN_PASSWORD", "osm.admin.password"),
    Property("OSMCHA_DB_NAME", "osmcha.db.url", section="OSMCha database", transform=_database_name),
    Property("OSMCHA_DB_USER", "osmcha.db.username"),
    Property("OSMCHA_DB_PASSWORD", "osmcha.db.password"),
    Property("OSM_ID_KEY", "osm.oauth.id_client_id", section="OAuth2 applications registered in the OSM (uid/secret; per instance)"),
    Property("OSM_WEB_CLIENT_ID", "osm.oauth.web_client_id"),
    Property("OSM_WEB_KEY", "osm.oauth.web_client_secret"),
    Property("OSMCHA_OAUTH_KEY", "osmcha.oauth.client_id"),
    Property("OSMCHA_OAUTH_SECRET", "osmcha.oauth.client_secret"),
    Property("CAS_OIDC_ISSUER", "cas.oidc.issuer_uri", section="CAS / OIDC authentication. The OSM is the only CAS client"),
    Property("CAS_OIDC_CLIENT_ID", "cas.oidc.client_id"),
    Property("CAS_OIDC_CLIENT_SECRET", "cas.oidc.client_secret"),
    Property("CAS_OIDC_REDIRECT_URI", "cas.oidc.redirect_uri"),
    Property("CAS_OIDC_SCOPE", "cas.oidc.scopes"),
    Property("CAS_APP_CODE", "cas.app_code"),
    Property("CAS_ACL_CLAIM", "cas.acl_claim"),
    Property("CAS_ROLE_ADMIN", "cas.role.admin"),
    Property("CAS_ROLE_OSMCHA", "cas.role.osmcha"),
    Property("CAS_ROLE_MAPPER", "cas.role.mapper"),
    # Optional: without it the OSM derives the endpoint (see Cas.logout_url).
    Property(
        "CAS_SERVICE_LOGOUT_URL",
        PLATFORM_CAS_LOGOUT_URL_KEY,
        section="CAS logout (platform-wide shared key)",
        platform=True,
        optional=True,
    ),
    Property("OSMCHA_ACCESS_OSM_ROLES", "osmcha.access_osm_roles", section="OSMCha: access control by OSM role"),
    Property("OSMCHA_ADMIN_OSM_ROLE", "osmcha.admin_osm_role"),
    Property("OSMCHA_AUTOGOOD_OSM_ROLES", "osmcha.autogood_osm_roles", section="OSMCha: review automation"),
    Property("OSMCHA_ENABLE_REVERT", "osmcha.enable_revert", check=_boolean),
    Property("DEFAULT_MAP_LAT", "osm.default_map.lat", section="OSM: default map view", check=_decimal),
    Property("DEFAULT_MAP_LON", "osm.default_map.lon", check=_decimal),
    Property("DEFAULT_MAP_ZOOM", "osm.default_map.zoom", check=_integer),
    Property("ALISIOS_THEME", "osm.alisios_theme", section="OSM: corporate Alisios theme", check=_boolean),
    Property(
        "EDATOS_NAVBAR_URL",
        PLATFORM_NAVBAR_URL_KEY,
        section="Shared eDatos services (platform-wide keys)",
        platform=True,
    ),
    Property("EDATOS_THEME_CSS_URL", PLATFORM_THEME_CSS_URL_KEY, platform=True),
)

# EDATOS-5941: keys only the deployed containers read, kept out of `deploy.env` so that local
# `up.sh` does not need them seeded. See CLAUDE.md, "Deployment (Swarm)".
CONTAINER_PROPERTIES: tuple[Property, ...] = (
    Property("SECRET_KEY_BASE", "osm.secret_key_base.password"),
    Property("DJANGO_SECRET_KEY", "osmcha.secret_key.password"),
    Property("OSM_REPLICATION_USER", "osm.replication.username"),
    Property("OSM_REPLICATION_PASSWORD", "osm.replication.password"),
)

_KEYS: dict[str, Property] = {}
for _entry in PROPERTIES + CONTAINER_PROPERTIES:
    _KEYS.setdefault(_entry.key, _entry)


@dataclass(frozen=True)
class Export:
    """One variable a container reads, projected from a common-metadata key."""

    variable: str
    key: str
    transform: Callable[[str], str] | None = None


@dataclass(frozen=True)
class Target:
    """What one service reads: the renaming the gitignored `.dev.*` templates do in Compose."""

    exports: tuple[Export, ...]
    #: Exported prefix that must match the inventory's `EXPECTED_BASE_PATH` when that is set.
    base_path: str = ""


def _apidb(username_key: str, password_key: str) -> tuple[Export, ...]:
    return (
        Export("POSTGRES_HOST", "osm.db.url", _database_host),
        Export("POSTGRES_PORT", "osm.db.url", _database_port),
        Export("PGPORT", "osm.db.url", _database_port),
        Export("POSTGRES_DB", "osm.db.url", _database_name),
        Export("POSTGRES_USER", username_key),
        Export("POSTGRES_PASSWORD", password_key),
    )


_OSM_APIDB = _apidb("osm.db.username", "osm.db.password")

TARGETS: dict[str, Target] = {
    "web": Target(
        _OSM_APIDB
        + (
            Export("SERVER_URL", "osm.server_host"),
            Export("SERVER_PROTOCOL", "osm.server_protocol"),
            Export("OSM_BASE_PATH", "osm.public_url", _url_path),
            Export("SECRET_KEY_BASE", "osm.secret_key_base.password"),
            Export("OPENSTREETMAP_id_key", "osm.oauth.id_client_id"),
            Export("OAUTH_CLIENT_ID", "osm.oauth.web_client_id"),
            Export("OAUTH_KEY", "osm.oauth.web_client_secret"),
            Export("OSMCHA_OAUTH_KEY", "osmcha.oauth.client_id"),
            Export("OSMCHA_OAUTH_SECRET", "osmcha.oauth.client_secret"),
            Export("OSMCHA_PUBLIC_URL", "osmcha.public_url"),
            Export("ADMIN_MAIL", "osm.admin.mail"),
            Export("ADMIN_PASSWORD", "osm.admin.password"),
            Export("CAS_OIDC_ISSUER", "cas.oidc.issuer_uri"),
            Export("CAS_OIDC_CLIENT_ID", "cas.oidc.client_id"),
            Export("CAS_OIDC_CLIENT_SECRET", "cas.oidc.client_secret"),
            Export("CAS_OIDC_REDIRECT_URI", "cas.oidc.redirect_uri"),
            Export("CAS_OIDC_SCOPE", "cas.oidc.scopes"),
            Export("CAS_APP_CODE", "cas.app_code"),
            Export("CAS_ACL_CLAIM", "cas.acl_claim"),
            Export("CAS_ROLE_ADMIN", "cas.role.admin"),
            Export("CAS_ROLE_OSMCHA", "cas.role.osmcha"),
            Export("CAS_ROLE_MAPPER", "cas.role.mapper"),
            Export("CAS_SERVICE_LOGOUT_URL", PLATFORM_CAS_LOGOUT_URL_KEY),
            Export("DEFAULT_MAP_LAT", "osm.default_map.lat"),
            Export("DEFAULT_MAP_LON", "osm.default_map.lon"),
            Export("DEFAULT_MAP_ZOOM", "osm.default_map.zoom"),
            Export("ALISIOS_THEME", "osm.alisios_theme"),
            Export("EDATOS_NAVBAR_URL", PLATFORM_NAVBAR_URL_KEY),
            Export("EDATOS_THEME_CSS_URL", PLATFORM_THEME_CSS_URL_KEY),
        ),
        base_path="OSM_BASE_PATH",
    ),
    "cgimap": Target(_OSM_APIDB),
    "changeset-replication": Target(_OSM_APIDB),
    # osmdbt's slot and the adiff seed's dump run as the REPLICATION role, never as the owner.
    "replication": Target(_apidb("osm.replication.username", "osm.replication.password")),
    "osmcha-api": Target(
        (
            Export("PGHOST", "osmcha.db.url", _database_host),
            Export("PGPORT", "osmcha.db.url", _database_port),
            Export("PGDATABASE", "osmcha.db.url", _database_name),
            Export("PGUSER", "osmcha.db.username"),
            Export("PGPASSWORD", "osmcha.db.password"),
            Export("DJANGO_SECRET_KEY", "osmcha.secret_key.password"),
            Export("OAUTH2_OSM_KEY", "osmcha.oauth.client_id"),
            Export("OAUTH2_OSM_SECRET", "osmcha.oauth.client_secret"),
            Export("OSM_SERVER_URL", "osm.internal_url"),
            Export("OSM_BROWSER_URL", "osm.public_url"),
            Export("OSMCHA_OSM_URL", "osm.public_url"),
            Export("OSMCHA_URL", "osmcha.public_url"),
            Export("OAUTH_REDIRECT_URI", "osmcha.public_url", _suffix("/authorized")),
            Export("OSMCHA_BASE_PATH", "osmcha.public_url", _url_path),
            Export("OAUTHLIB_INSECURE_TRANSPORT", "oauth.insecure_transport"),
            Export("OSM_PLANET_BASE_URL", "osm.planet_base_url"),
            Export("OSMCHA_ACCESS_OSM_ROLES", "osmcha.access_osm_roles"),
            Export("OSMCHA_ADMIN_OSM_ROLE", "osmcha.admin_osm_role"),
            Export("OSMCHA_AUTOGOOD_OSM_ROLES", "osmcha.autogood_osm_roles"),
            Export("OSMCHA_ENABLE_REVERT", "osmcha.enable_revert"),
        ),
        base_path="OSMCHA_BASE_PATH",
    ),
}


HEADER = """\
# EDATOS-5926: GENERATED by resolve-config.sh from '{prefix}*' in the common
# metadata - do not edit, up.sh rewrites it. Decrypted secrets: mode 600.
"""


def resolve(configuration: PropertySource) -> dict[str, str]:
    """Every `deploy.env` property, in the declared order. Raises naming the first key that is wrong."""
    return {entry.variable: _read(configuration, entry, entry.transform) for entry in PROPERTIES}


def resolve_target(configuration: PropertySource, name: str) -> dict[str, str]:
    """Only the keys one container reads, so a bad row elsewhere in the table cannot stop it."""
    target = TARGETS[name]
    values = {
        export.variable: _read(configuration, _KEYS[export.key], export.transform)
        for export in target.exports
    }
    expected = os.environ.get("EXPECTED_BASE_PATH")
    if target.base_path and expected is not None and expected.rstrip("/") != values[target.base_path]:
        raise ConfigurationError(
            f"{target.base_path}={values[target.base_path]!r} (path of the public URL in the common "
            f"metadata) differs from the deployment's EXPECTED_BASE_PATH={expected!r}"
        )
    return values


def _read(
    configuration: PropertySource,
    entry: Property,
    transform: Callable[[str], str] | None,
) -> str:
    source = configuration.unprefixed() if entry.platform else configuration
    if entry.optional:
        raw = source.find_property(entry.key) or ""
    else:
        raw = source.retrieve_property(entry.key)

    try:
        if raw and entry.check is not None:
            entry.check(raw)
        return transform(raw) if raw and transform else raw
    except (ValueError, ConfigurationError) as error:
        raise ConfigurationError(
            f"Configuration property {_stored_key(entry)} is malformed "
            f"for {entry.variable}: {raw!r} ({error})"
        ) from error


def _stored_key(entry: Property) -> str:
    """The key as stored: the same short key belongs to several applications."""
    return entry.key if entry.platform else KEY_PREFIX + entry.key


def render(values: dict[str, str]) -> str:
    """One `VAR='value'` per line. Single-quoted, so a `$` in a password is not expanded."""
    lines = [HEADER.format(prefix=KEY_PREFIX)]
    for entry in PROPERTIES:
        if entry.section:
            lines.append(f"\n# --- {entry.section} ---")
        value = values[entry.variable]
        # This file also goes to `docker compose --env-file`, which cannot read the '\'' escape.
        if "'" in value:
            raise ConfigurationError(
                f"Configuration property {_stored_key(entry)} for {entry.variable} contains "
                "a single quote ('), which docker compose --env-file cannot read"
            )
        lines.append(f"{entry.variable}={_quote(value)}")
    return "\n".join(lines) + "\n"


def _quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


def render_exports(values: dict[str, str]) -> str:
    """`export VAR='value'` lines, for the container entrypoint (`with-config.sh`) to `eval`."""
    return "".join(f"export {name}={_quote(value)}\n" for name, value in values.items())


def main(argv: list[str] | None = None) -> int:
    """`deploy.env` to the given path (or stdout); `--target` prints a container's exports instead."""
    parser = argparse.ArgumentParser(prog="python -m config.deploy_env")
    parser.add_argument("path", nargs="?", help="write deploy.env here (mode 600) instead of stdout")
    parser.add_argument("--target", choices=[*TARGETS, "all"], help="emit one container's environment")
    parser.add_argument("--check", action="store_true", help="with --target: resolve and print nothing")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.target == "all" and not args.check:
        parser.error("--target=all needs --check")

    try:
        configuration = build_service_from_env(KEY_PREFIX)
        if args.target:
            names = list(TARGETS) if args.target == "all" else [args.target]
            exports = {name: resolve_target(configuration, name) for name in names}
        else:
            contents = render(resolve(configuration))
    except ConfigurationError as error:
        print(f"[config] {error}", file=sys.stderr)
        return 1

    if args.target:
        if args.check:
            print(f"[config] OK: {', '.join(exports)}", file=sys.stderr)
        else:
            sys.stdout.write(render_exports(exports[args.target]))
        return 0

    if not args.path:
        sys.stdout.write(contents)
        return 0

    # 0600 from the start: never world-readable, not even between creation and a chmod.
    path = args.path
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(contents)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
