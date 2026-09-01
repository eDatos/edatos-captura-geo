"""Renders `deploy.env` from the eDatos common metadata: one line per variable below.

See CLAUDE.md, "How configuration fits together", for the flow and the design decisions.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Callable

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


HEADER = """\
# EDATOS-5926: GENERATED by resolve-config.sh from '{prefix}*' in the common
# metadata - do not edit, up.sh rewrites it. Decrypted secrets: mode 600.
"""


def resolve(configuration: PropertySource) -> dict[str, str]:
    """Every property, in the declared order. Raises naming the first key that is wrong."""
    platform = configuration.unprefixed()

    values: dict[str, str] = {}
    for entry in PROPERTIES:
        source = platform if entry.platform else configuration
        if entry.optional:
            raw = source.find_property(entry.key) or ""
        else:
            raw = source.retrieve_property(entry.key)

        # Name the key as stored: the same short key belongs to several applications.
        stored_key = entry.key if entry.platform else KEY_PREFIX + entry.key
        try:
            if raw and entry.check is not None:
                entry.check(raw)
            values[entry.variable] = entry.transform(raw) if raw and entry.transform else raw
        except (ValueError, ConfigurationError) as error:
            raise ConfigurationError(
                f"Configuration property {stored_key} is malformed "
                f"for {entry.variable}: {raw!r} ({error})"
            ) from error

    return values


def render(values: dict[str, str]) -> str:
    """One `VAR='value'` per line. Single-quoted, so a `$` in a password is not expanded."""
    lines = [HEADER.format(prefix=KEY_PREFIX)]
    for entry in PROPERTIES:
        if entry.section:
            lines.append(f"\n# --- {entry.section} ---")
        lines.append(f"{entry.variable}={_quote(values[entry.variable])}")
    return "\n".join(lines) + "\n"


def _quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


def main(argv: list[str] | None = None) -> int:
    """Write the rendered `deploy.env` to the given path, or to stdout when none is given."""
    args = sys.argv[1:] if argv is None else argv
    try:
        contents = render(resolve(build_service_from_env(KEY_PREFIX)))
    except ConfigurationError as error:
        print(f"[config] {error}", file=sys.stderr)
        return 1

    if not args:
        sys.stdout.write(contents)
        return 0

    # 0600 from the start: never world-readable, not even between creation and a chmod.
    path = args[0]
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(contents)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
