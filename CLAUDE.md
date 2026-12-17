# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> Language convention: documentation, code, and comments in this project are written in **English**.
> **Commit messages may be in Spanish** (ISTAC / ARTE Consultores team). Keep this convention when
> writing docs, comments, and script output.

## What this repository is

Meta-repository (**git superproject**) of the **e-capturaGeo** project: a private OpenStreetMap with
the **iD** editor and the **OSMCha** review console (before/after map via augmented diffs). It is
brought up with Docker Compose as **two groups** of cooperating containers:

- **`custom-osm`** (Compose project) — the private OSM: web + Rails API, CGImap, the apidb database,
  the iD editor, and the replication pipeline that feeds OSMCha. Lives in `osm-seed/`.
- **`osmcha`** (Compose project) — the changeset review console. Lives in `osmcha-django/`.

**Key architectural point:** this repo **does not contain the code** of the components. Each
top-level subfolder (`iD`, `openstreetmap-website`, `openstreetmap-cgimap`, `osm-seed`, `osmcha`,
`osmcha-django`, `osmcha-frontend`, `osmx-adiff-builder`) is a **git submodule** pinned to a specific
commit of its ISTAC fork. The application code lives in the submodules; this meta-repo provides
**orchestration only**: scripts (`setup-submodules.sh`, `up.sh`, `down.sh`, `bootstrap-adiff.sh`,
`resolve-config.sh`), the client that reads the environment's configuration from the eDatos common
metadata (`edatos_config/`, `config/deploy_env.py`, `etc/`), and the override/template files that
adapt each submodule without touching its upstream.

## Commands

The scripts live in `etc/scripts/bash/` (the Windows-native ones in `etc/scripts/cmd/`) and are
always run from the **repo root** with `bash` — they resolve it from their own location, so the paths
below are the invocation, not a `cd`. The `.sh` files are LF; on Windows use Git Bash.

```bash
# Once per clone: 'upstream' remote on the 8 submodules + cgimap's core.autocrlf (idempotent)
bash etc/scripts/bash/setup-submodules.sh

# First boot: build the images from the submodules' current code
bash etc/scripts/bash/up.sh local --build

# Subsequent boots (no code changes)
bash etc/scripts/bash/up.sh                  # equivalent to: up.sh local

# Other environment (reads deploy.env.prod)
bash etc/scripts/bash/up.sh prod

# Frontend hot-reload: same web in RAILS_ENV=development, edit HTML/CSS live (see "Frontend hot-reload")
bash etc/scripts/bash/up.sh local --dev

# EDATOS-5941: + single-origin proxy on :8090 with the deployment path prefixes (needs public URLs
# with a path in the common metadata; see README.md, "Validar el prefijo en local")
bash etc/scripts/bash/up.sh local --build --prefix

# Seed the augmented-diff pipeline — ONCE per deployment (and after 'down -v').
# Requires the custom-osm stack already up. It is idempotent.
bash etc/scripts/bash/bootstrap-adiff.sh local

# Stop (data preserved in named volumes)
bash etc/scripts/bash/down.sh
# Stop and DELETE volumes (forces re-seeding adiffs afterwards)
bash etc/scripts/bash/down.sh -v

# Container status of each group
cd osm-seed      && docker compose -p custom-osm -f compose/web.yml    -f compose/override.local.yml ps
cd osmcha-django && docker compose -p osmcha      -f docker-compose.yml -f override.local.yml         ps

# Configuration (see "How configuration fits together"): resolve it from the common metadata
# without starting anything — prints the path of the effective env file and writes .runtime/.
bash etc/scripts/bash/resolve-config.sh local

# Encrypt a '.password' value for the common metadata (EDatosEncryptor format). Any run of
# resolve-config.sh or up.sh builds the image first, even one that aborts.
docker run --rm edatos-config:v1 python -m edatos_config encrypt "la contraseña"
```

There is no test suite or linter at the meta-repo level: it is deployment infrastructure. Tests (if
you need them) live inside each submodule and run with their own tooling (e.g. Rails in
`openstreetmap-website`, Django in `osmcha-django`).

### Default local environment access

| What | Where | Access |
|---|---|---|
| OSM (web + API + iD) | http://localhost:8088 | CAS login (SSO) — see "Authentication via CAS" |
| iD editor | http://localhost:8088/edit | |
| OSMCha | http://localhost:8000 | CAS login through OSM (roles ADMINISTRADOR/TECNICO_DIFUSION) |
| Augmented diffs | http://localhost:8083 | `/changesets/<id>.adiff` |
| Internal feeds | :8082 (changesets) · :8084 (minutely) | |

> The OSM web host port is set by `WEB_PORT` in `deploy.env` (local default: **8088**; the upstream
> default is 80). When you change it, `OSM_PUBLIC_URL` **and** `OSM_INTERNAL_URL` must carry that same
> port — OSMCha reaches the OSM through the host-published port (see "How OSMCha reaches the OSM").

### Frontend hot-reload (development mode, `up.sh --dev`)

`up.sh <env> --dev` runs the **same `web` service** in `RAILS_ENV=development` (`rails server` instead
of Apache/Passenger) and bind-mounts the host code, so HTML/CSS edits show up on a browser reload with
**no rebuild**. Everything else is identical to production — same `WEB_PORT` (8088), CAS login, and
DB/memcache — because the dev branch of `osm-seed/images/web/start.sh` reuses the same
`setup_env_vars()`. Toggle: `up.sh local --dev` ↔ `up.sh local` (the flag just adds
`osm-seed/compose/override.dev.yml` as a 3rd `-f`; without it the command is unchanged).

- **What reloads:** `openstreetmap-website/app/views` (ERB, re-read per request) and
  `app/assets/stylesheets` (SCSS, recompiled on demand by `dartsass-sprockets`). Both are bind-mounted
  **granularly** (not the whole `app/`) so baked-in artifacts under `app/assets/javascripts` (i18n
  exports) are not shadowed; add mounts in `override.dev.yml` to also hot-edit JS/helpers.
- **Applies with no rebuild:** `override.dev.yml` also mounts the edited `start.sh` over the baked one.
  A later `--build` bakes it in (the mount is then redundant but harmless). One exception: the image
  must ship `git` (the `:development` gem group — `overcommit`/`danger` — runs it at load time), which
  the web Dockerfile now installs, so the **first** switch to dev needs a one-time `up.sh local --dev --build`.
- **Caveats:** no Apache ⇒ no fcgi-proxy to CGImap, so `/api/0.6/map` is served by Rails (slower on
  heavy map loads; irrelevant for HTML/CSS); assets compile on demand — the dev initializer forces
  `resolve_assets_with = [:environment]` so sprockets-rails resolves asset URLs through the live
  Sprockets environment (compiling the bind-mounted sources) instead of the build's frozen digested
  manifest (its default `[:manifest, :environment]` serves the baked files, so `.scss`/`.js` edits never
  show; first load per asset slower); Rails 8 host
  authorization is cleared in dev via a runtime-only initializer (`config.hosts.clear`) so OSMCha can
  still reach the OSM at `host.docker.internal`.
- **Needs the repo on local disk** for the bind-mount. On the usual Windows setup the folder is at a
  physical `C:\…` path (the `W:` drive is a local `subst`, not a network share), so bind-mounts work and
  the network-drive caveat under "Why named volumes" does not apply there.

## How configuration fits together (read this before touching anything environment-related)

The **single source of truth** for all environment-specific config (URLs, ports, credentials, OAuth
keys) is the eDatos **common metadata**: the shared `tb_data_configurations` table, under the
`edatos.captura-geo.` prefix. The local `deploy.env.<environment>` only says **where that table
is** — the same criterion as every other eDatos application (`edatos-registries`,
`ipc-calculator`). It is *gitignored*; only `deploy.env.example` is versioned.

Flow run by `up.sh`:

1. `resolve-config.sh <environment>` reads the `EDATOS_CONFIGURATION_*` block of
   `deploy.env.<environment>`, resolves every parameter from the common metadata and writes
   `.runtime/deploy.env.<environment>` (mode 600, gitignored — it holds decrypted secrets). It
   prints the path of that file on stdout; that is what `up.sh` uses.
2. `source` that file.
3. **Renders** the `.dev.*` templates → real `.env*` files that the compose files read, substituting
   `${VAR}` with the values. Templates: `osm-seed/envs/.dev.web`, `osm-seed/envs/.dev.db`,
   `osmcha-django/.dev.osmcha`. The generated `.env*` files are **not edited by hand** (the next
   `up.sh` overwrites them).
4. Passes it as `--env-file` to `docker compose` (interpolates the ports in the overrides).

So, to change a port, a URL, or a credential you **change the row in `tb_data_configurations`** and
re-run `up.sh`; never the compose files, the generated `.env*` or `.runtime/deploy.env.*`.

**No local override, no cache.** The bootstrap block is mandatory: without it `up.sh` aborts before
touching a container, and there is no way to supply a value from the local file. Every run
re-extracts from the table — `down.sh` and `bootstrap-adiff.sh` too — so a stale
`.runtime/deploy.env.*` is never reused. `down.sh` is the one exception to failing hard: if the
table is unreachable it stops the stack anyway, without `--env-file`.

Consequence for local work: there is no offline mode. Point `deploy.env.local` at a common metadata
seeded with `01-edatos-captura-geo-import-data.sql`, filling its `FILL_*` with the Docker Desktop
values (`localhost`, `host.docker.internal`, the published ports).

### The client (`edatos_config/` + `config/deploy_env.py`)

- **`edatos_config/`** is the platform client, vendored **unchanged** from `ipc-calculator` (its
  README declares it self-contained and extractable). It handles the JDBC URL parsing, the
  `EDatosEncryptor`-compatible decryption, the read-only guarantee (`readonly=True` + only
  `SELECT`s), the cache and the `unprefixed()` view. Do not fork it: fixes belong upstream in the
  shared library.
- **`config/deploy_env.py`** is the only consumer: one `Property(variable, key)` row per
  `deploy.env` variable, in the order of `deploy.env.example`. Adding a parameter = a row in the
  table plus a line here. Everything is read with `retrieve_*` (**no defaults**): a missing key
  aborts `up.sh` naming the full key, before a single container is touched.
- Values are emitted **single-quoted**, so a `$` inside a password is not expanded when the file is
  sourced. A value containing `'` aborts naming its key: bash needs the `'\''` escape, which
  `docker compose --env-file` cannot read. The table is expected to hold complete values; it does not interpolate (neither does the
  Java `ConfigurationService`).
- Two keys hold a **JDBC URL** (`osm.db.url`, `osmcha.db.url`) as the rest of the platform does;
  only the database name is projected onto `APIDB_NAME` / `OSMCHA_DB_NAME`, because the host and
  port inside the compose network are pinned by the (unversioned) `.dev.db` template.
- The client runs in a throwaway container built from `etc/edatos-config/Dockerfile`, so no host
  Python is needed. The code is copied in through the named build contexts `edatoscfg=config` and
  `edatoslib=edatos_config` (as in the Swarm images), and it writes to stdout. `resolve-config.sh`
  builds the image before any check, so the `encrypt` command works even when that run aborts.
- **Container mode (EDATOS-5941).** `--target=<service>` (`web`, `cgimap`, `changeset-replication`,
  `replication`, `osmcha-api`) prints `export VAR='value'` lines with the names **the container**
  reads. That `TARGETS` table is the versioned copy of the renaming the gitignored `.dev.*` templates
  do locally (`APIDB_*` → `POSTGRES_*`, `OSMCHA_DB_*` → `PG*`, `OSMCHA_PUBLIC_URL` → `OSMCHA_URL` +
  `OAUTH_REDIRECT_URI`, …), plus host/port from the JDBC URLs and the path prefixes derived from the
  public URLs. Each target reads only its own keys; `--target=all --check` validates them all.
  `CONTAINER_PROPERTIES` holds the four keys only Swarm reads (`osm.secret_key_base.password`,
  `osmcha.secret_key.password`, `osm.replication.username|password`), so local `up.sh` neither emits
  nor requires them. The only addition to `deploy.env` is `OSM_BASE_PATH`/`OSMCHA_BASE_PATH`, derived
  from the public URLs (empty locally). See "Deployment (Swarm)".

### Platform-wide keys (not ours to seed)

Three values come from keys the whole platform shares, defined by `edatos-core-utils` and read with
`unprefixed()`. Our seed script **deliberately omits them**, exactly as `edatos-registries` does:

| Shared key | Variable | Notes |
|---|---|---|
| `metamac.navbar.url` | `EDATOS_NAVBAR_URL` | required |
| `metamac.app.style.css.url` | `EDATOS_THEME_CSS_URL` | required; in `edatos-registries` it is documented as the remote Alisios stylesheet whose domain also feeds the CSP header — exactly our use |
| `metamac.security.cas_service_logout_url` | `CAS_SERVICE_LOGOUT_URL` | **optional**: absent, the OSM derives it from `cas.oidc.issuer_uri` (see "Single logout") |

### Seeding the table

`etc/db/common-metadata/postgresql/01-create/` holds the script, same folder layout as
`edatos-registries` and `ipc-calculator`: `01-edatos-captura-geo-import-data.sql`, a template with
`FILL_*` and a commented `-- Ejemplo DESARROLLO:` insert under each key. It is **run by hand** by
whoever administers the common metadata, is single-shot (plain inserts abort on a duplicate key),
and never by `up.sh`: this repo only reads. Environment-specific values (local included) are filled
in on the spot, not versioned here: the table is the source of truth, and credentials never enter
the repo.

Encrypt a `.password` value (the only keys that travel encrypted, per platform convention — OAuth
and OIDC secrets are stored plain, as in `edatos-registries`):

```bash
docker run --rm edatos-config:v1 python -m edatos_config encrypt "la contraseña"
```

### Default map view (`DEFAULT_MAP_*`)

The map view shown when OSM is opened without a `#map=zoom/lat/lon` hash, a saved `_osm_location`
cookie, a user home, or an IP-derived `OSM.location` is set by `DEFAULT_MAP_LAT` / `DEFAULT_MAP_LON` /
`DEFAULT_MAP_ZOOM` in `deploy.env` (region default: Gran Canaria, i.e. the equivalent of
`map=9/28.500/-15.800`; leave empty to keep the upstream London default). Unlike a plain `settings.yml`
value, this is **not** read from the precompiled `osm.js.erb` asset (assets are baked at image build
under `RAILS_ENV=production`); instead `osm-seed/images/web/start.sh` renders the value into
`config/settings.local.yml` and it is served at **request time** via `application_data` →
`OSM.defaultLocation` (consumed as the last fallback in `OSM.mapParams`). Consequence: after the initial
`--build`, changing the values only needs `up.sh <env>` (recreates `web`), **no rebuild**.

### OAuth 2 applications (`OSM_ID_KEY`, `OSM_WEB_CLIENT_ID`/`OSM_WEB_KEY`, `OSMCHA_OAUTH_KEY`/`OSMCHA_OAUTH_SECRET`)

OSM is an OAuth2 **provider** (Doorkeeper) for three built-in clients: the **iD** editor
(`id_application` = `OSM_ID_KEY`), the **web site** itself (`oauth_application`/`oauth_key` =
`OSM_WEB_CLIENT_ID`/`OSM_WEB_KEY`) and **OSMCha** (`OSMCHA_OAUTH_KEY`/`OSMCHA_OAUTH_SECRET`). Their
uid/secret are **fixed values in the common metadata** (plain, not `.password`), keeping the metadata
the single source of truth.

EDATOS-5926: at every boot `osm-seed/images/web/start.sh` (`setup_oauth_apps`) runs
`rails oauth:edatos_seed_apps` (`openstreetmap-website/lib/tasks/edatos_seed_oauth_apps.rake`), which
**deterministically (re)creates the three `oauth_applications` with exactly those fixed uid/secret**,
owned by the seeded `admin`, idempotently (find-or-create by uid). This replaced upstream's
`oauth:register_apps`, which generated **random** uids and only wrote them to
`config/settings.local.yml` — so the metadata values were ignored, iD/web worked only via that shadow
file (which `start.sh` wipes each boot), and OSMCha's app was never created (→ `invalid_client`). Now
the apps in the apidb match the metadata in `settings.yml`, so recreating `web` is safe.

- iD and the web site never do a redirect flow — their token is minted server-side by
  `User#oauth_token` — so their `redirect_uri` is a native OOB placeholder. OSMCha *is* a real redirect
  client: its `redirect_uri` is `${OSMCHA_PUBLIC_URL}/authorized` and must match what OSMCha sends.
  Because `OSMCHA_OAUTH_*` and `OSMCHA_PUBLIC_URL` are needed to seed that app, they are also passed
  into the `web` container (`osm-seed/compose/override.local.yml`), not only into `osmcha-django`.
- To let that `http://localhost:<port>/…` redirect register in local **production** mode, a
  Custom-OSM-owned initializer (`config/initializers/edatos_oauth_localhost_redirect.rb`) re-exempts
  `localhost` from Doorkeeper's `force_ssl_in_redirect_uri` (upstream only exempts `127.0.0.1`/`::1`);
  it is inert on real https deployments. `doorkeeper.rb` stays byte-identical to upstream.
- Changing a uid/secret = change the metadata row and `up.sh` (recreates `web`; the seeder reconciles
  the app). Registering apps by hand in `/oauth2/applications` is **no longer needed**.

## Inviolable principle: do not modify upstream

The submodules are forks of external projects; the goal is to be able to rebase onto upstream. Every
adaptation to the Custom-OSM environment is done **without editing upstream files**, via three
mechanisms:

- **`override.local.yml`** in each group (`osm-seed/compose/override.local.yml`,
  `osmcha-django/override.local.yml`), applied as a second `-f` on top of the base compose.
- **`!override`** from Compose to *replace* (not merge) lists — used to substitute the hardcoded
  ports and volume lists from the base compose.
- **`.dev.*` templates** (not upstream) rendered into the `.env*` files.

If you need a behavior change in a component, first try to achieve it from the
override / entrypoint / env. Modifying the submodule's code is an **evolutivo** (see below) and only
for changes that cannot be parameterized.

### Inside a submodule: own files + `prepend`, not inline edits

When an evolutivo *does* need code, keep it out of the upstream files too. In
`openstreetmap-website` the CAS integration is the reference implementation of the pattern (see
"Authentication via CAS"): all the logic lives in **new files of ours** (`lib/cas.rb`,
`lib/cas/*_patch.rb`, `app/views/sessions/cas_*.html.erb`) and is installed from **our own
initializer** (`config/initializers/cas.rb`) with `Module#prepend` inside `to_prepare`, so
`users_controller.rb`, `sessions_controller.rb`, `sessions/new.html.erb` and `lib/auth.rb` stay
byte-identical to upstream. The patched method does its work and then calls `super`, letting
upstream's own code run unchanged (e.g. the CAS user is provisioned *before* `super`, so upstream's
`auth_success` simply finds it by `auth_provider`/`auth_uid`).

Rule of thumb: if the change can be expressed as "do something before/after/instead of an upstream
method", it goes in a prepended module; only touch an upstream file when there is no seam (e.g. the
`Gemfile`, or the `OmniAuth::Builder` provider list).

### Why named volumes (not bind-mounts)

The project is usually cloned on a network/mapped drive, and Docker Desktop **cannot bind-mount from
network paths**. That is why the overrides reassign **all** persistent storage to Docker-managed
*named volumes* (they live inside the Docker VM). In `osm-seed/compose/override.local.yml` the
volumes with the same `target` **replace** the `../data/*` ones from the base compose; in
`osmcha-django/override.local.yml` the `.:/app` code bind-mount is removed (the `/app` baked into the
image is used instead).

## The augmented-diff pipeline (data flow)

This is the least obvious part of the architecture — all of these services are defined in
`osm-seed/compose/override.local.yml` and share data through named volumes:

1. **`db`** (PostgreSQL apidb) runs with `wal_level=logical` (prerequisite for minutely replication).
2. **`changeset-replication`** reads the apidb and produces the changeset feed (`state.yaml` +
   `.osm.gz`), served by **`feeds-web`** on `:8082`.
3. **`replication-job`** (osmdbt) reads Postgres logical replication and produces the **minutely**
   feed (`state.txt` with `sequenceNumber=` + `.osc.gz`), served by **`feeds-web`** on `:8084`.
4. **`adiff-builder`** (`osmx-adiff-builder`) consumes the minutely feed (`http://feeds-web:8084`),
   maintains an OSMExpress mirror (`/mnt/osmx/planet.osmx`), generates a split-adiff per changeset with
   `osmx-rs`, merges them (`merge_adiffs.py` / `merge.mk`), and writes the final `.adiff` files.
5. **`feeds-web`** also serves the `.adiff` files (gzip + CORS) on `:8083`, which is the
   `OSMCHA_ADIFF_SERVICE_URL` that OSMCha consumes to draw the before/after map.

> **`feeds-web`** (EDATOS-5926) is a single `nginx:alpine` (built from `osm-seed/images/feeds-web`,
> config in `nginx.conf`) that replaces the three former per-feed nginx (`replication-web`, `minute-web`,
> `adiff-web`). It listens on `:8082`/`:8083`/`:8084` with the **same ports and paths** as before, so no
> consumer URL changes; the upstream `osmx-adiff-builder/Dockerfile.nginx` is left untouched (just unused).

`bootstrap-adiff.sh` seeds (1) the initial `state.txt` of the minutely feed and (2) the
`planet.osmx` mirror by dumping the apidb to PBF and pinning its `sequenceNumber`. **Only changesets
created after the seed generate `.adiff`.** In OSMCha, **`fetcher`** (a loop in the
`osmcha-django` override) calls `fetch_latest` every 60 s to ingest the changesets from the `:8082`
feed.

### How OSMCha reaches the OSM (browser/container split)

Locally, `osmcha-django` needs to reach the OSM both server-to-server (OAuth token) and from the
browser (authorize). That forces `OSM_INTERNAL_URL=http://host.docker.internal:8088`, distinct from
`OSM_PUBLIC_URL` (both carry the host-published `WEB_PORT`, since OSMCha reaches the OSM through it,
so the internal URL must include that port). The `django` override rewrites with `sed` the hardcoded
`api.openstreetmap.org` URLs in the `social_core` backend to point them at `OSM_SERVER_URL` (that is
why that service runs as `user: root`). **On a real domain with HTTPS, `OSM_INTERNAL_URL == OSM_PUBLIC_URL`** and this split
disappears (see the header of `deploy.env.example`).

## Deployment (Swarm) — EDATOS-5941

Deployed environments (only `arte/dev` so far) run the stack `captura-geo` on Docker Swarm through the
platform convention: `sistemas` (`gitlab-ci/.gitlab-ci-e-capturageo.yml`) builds and pushes the images
and triggers `edatos-stack`, which renders `captura-geo-compose.yml.j2` and runs `docker stack deploy`.
The full plan, with every decision and its reason, is `EDATOS-5941-plan-despliegue.md`.

- **Configuration is resolved inside each container.** The only thing Swarm hands over is the
  pointer to the common metadata, a `docker config` mounted at `/run/configs/captura-geo-bootstrap.env`.
  `config/with-config.sh` (the `ENTRYPOINT` of web, cgimap, changeset-replication and replication, and
  the `entrypoint:` of django/fetcher in the template) sources it, runs
  `python -m config.deploy_env --target=$EDATOS_CONFIG_TARGET` from `/opt/edatos-config` and `exec`s
  the original command. Without that file (local Compose) it just `exec`s, so local is unchanged.
  The resolver reaches the images as two narrow named build contexts, `edatoscfg=config` and
  `edatoslib=edatos_config`, declared in the local compose files too. Healthchecks do **not** see the
  resolved variables: they must not depend on `POSTGRES_*` (hence `pgrep`, not `liveness.sh`).
- **Path prefix.** In arte the OSM lives under `/cuestionarios-geoespaciales` and OSMCha under
  `/cuestionarios-geoespaciales-internal`. The prefix is the path of `osm.public_url` /
  `osmcha.public_url` (`OSM_BASE_PATH` / `OSMCHA_BASE_PATH`, empty at the root, so local is unchanged).
  It has **three owners that must agree**: the inventory (Traefik; passed as `EXPECTED_BASE_PATH`, the
  resolver aborts on a mismatch), the common metadata, and the `web` image, whose assets are compiled
  for one prefix (`--build-arg RAILS_RELATIVE_URL_ROOT`, set in the `sistemas` pipeline; `start.sh`
  refuses to serve under another one). How each piece honours it:
  - **OSM.** `start.sh` renders `/etc/apache2/edatos-base-path.conf` (included by `production.conf`):
    Passenger sub-URI (`Alias` + `PassengerBaseURI`) and prefixed copies of the CGImap rules that strip
    the prefix, plus `ProxyFCGISetEnvIf` on `REQUEST_URI` (CGImap routes by it), so CGImap is unchanged.
    Rails gets `RAILS_RELATIVE_URL_ROOT`; the JS reads the prefix per request (`data-base-path` on
    `<head>`) through `OSM.path()` / `OSM.unprefix()` in `osm.js.erb`. `OSM.Router` matches app paths
    without the prefix and writes history with it; every other root-relative URL goes through
    `OSM.path()`. iD derives its API root from its own URL (`<prefix>/id`).
  - **OSMCha.** Traefik strips the prefix. The SPA is built with Vite `base: './'`, gets
    `<base href>` from `docker/90-write-env-to-json.sh` and a router `basename`; Django re-adds it
    (`config/settings/edatos_base_path.py`: `FORCE_SCRIPT_NAME`, `STATIC_URL`, cookie paths).
  - **Upstream files touched.** JS cannot be `prepend`ed, so this is the one evolutivo that edits
    upstream JS: the logic is concentrated in `OSM.path`/`OSM.Router` and each change is a mechanical
    `OSM.path(...)`. After every upstream sync run `bash etc/scripts/bash/check-root-paths.sh`, which
    fails on new root-relative literals. The work was done on the pre-sync base and will need a pass
    after the sync.
- **Databases** live outside the stack, in a dedicated PostgreSQL instance (both DBs, one host:port,
  `wal_level=logical`, `osm-logical`, PostGIS). Every script now honours `POSTGRES_PORT`/`PGPORT`.
  osmdbt runs as its own `REPLICATION` role (`osm.replication.*`), never as the apidb owner.
- **OSMCha** runs `config.settings.edatos_production` (upstream production + mandatory
  `DJANGO_SECRET_KEY`, `osmchadjango/users/backends.py` instead of the `sed` over `social_core`, prefix
  in `FORCE_SCRIPT_NAME`/`STATIC_URL`/cookie paths) and `compose/django/edatos-start.sh`
  (`django`: migrate + `collectstatic --clear` + gunicorn; `fetcher`: loop with a heartbeat file).
  `config.settings.edatos` stays for local.
- **Rails secret.** `SECRET_KEY_BASE` comes from `osm.secret_key_base.password`; the key baked into the
  image by the build is no longer what signs sessions in Swarm.
- **`www.` redirect** of `production.conf` is now opt-in (`WWW_REDIRECT=true` → `-DWWW_REDIRECT`): on
  the shared domain it would 301 every request to a host that does not exist.
- **Adiff seed** runs from the entrypoints when `ADIFF_SEED=true` (Swarm only; locally it is still
  `bootstrap-adiff.sh`): `replication-job` writes `state.txt` and dumps the apidb to
  `/mnt/osmx/seed.osm.pbf` + `seed.osm.pbf.done` (with the `sequenceNumber`); `adiff-builder` waits for
  that sentinel, expands, pins the sequence and writes `planet.osmx.done`.
- **Reseeding** (lost `minute/`, `osmx/` or `adiff/`, a restored apidb or an invalidated slot): the three
  directories are one unit. Stop `replication` and `adiff-builder`, empty the three directories, drop
  the slot (`SELECT pg_drop_replication_slot('osm_repl')`), and restart both: the entrypoints reseed.
  Changesets before the seed keep no adiff.
- **Re-reading the common metadata**: `docker service update --force edatos_captura_geo_<svc>`; a
  redeploy with an unchanged spec does not restart tasks. Rotating a secret = change its row, then force
  the services that read it (`web` for the Rails/OAuth/CAS keys, `django`+`fetcher` for OSMCha's,
  `replication` for the replication role).
- **Before enabling the stack in another client**: a node variable for `node_constraint` and the
  directories on that node, the mirrored images promoted there, its own dedicated instance, that
  client's HAProxy/`paths.map`, Traefik without TLS in istac/ibestat/riojastat (trust of
  `X-Forwarded-Proto`), and `*_apps_path` concatenated into the seeded `public_url`s.

## Authentication via CAS (OIDC) — EDATOS-5806

Login to OSM and OSMCha is delegated to the corporate **CAS** (Apereo, OpenID Connect mode).

- **OSM is the only CAS client.** `openstreetmap-website` registers an OpenID Connect provider named
  `cas` (`config/initializers/omniauth.rb`, gem `omniauth_openid_connect`) and **auto-provisions** the
  OSM account on first login (`Cas::UsersControllerPatch`, prepended to `UsersController#auth_success`).
  OSMCha is **unchanged**: it keeps authenticating via OAuth2 against the OSM (token + changeset
  comment-back intact), so its login is also behind CAS by delegation.
- **Where the CAS code lives (not in upstream files).** Everything is in files of ours:
  `lib/cas.rb` (domain logic: `acl` parsing, provisioning, role reconciliation, `logout_url`),
  `lib/cas/{users,sessions}_controller_patch.rb` and `lib/cas/auth_patch.rb` (modules *prepended* to
  `UsersController`, `SessionsController` and `Auth` from `config/initializers/cas.rb`), and the views
  `app/views/sessions/cas_redirect.html.erb` (transparent bounce to CAS) and `cas_login.html.erb`
  (login page in CAS mode, rendered instead of upstream's `sessions/new`). Upstream's controllers,
  `sessions/new.html.erb` and `lib/auth.rb` are **untouched**; the only upstream files the evolutivo
  still edits are `Gemfile`, `config/initializers/omniauth.rb` (provider list), `config/settings.yml`
  (documented defaults) and the `en`/`es` locales. See "Inside a submodule: own files + `prepend`".
- **Access control via the `acl` claim.** The CAS token carries an `acl` list of `CAPTURA_GEO#<ROLE>`
  strings. No `CAPTURA_GEO` role ⇒ login is rejected (before upstream's `auth_success` runs).
- **CAS → OSM role mapping** (then OSMCha derives its access from the OSM role):
  `ADMINISTRADOR` → OSM `administrator`+`moderator` (OSMCha staff+superuser); `TECNICO_DIFUSION` →
  OSM `moderator` (OSMCha reviewer); `TECNICO_PRODUCCION` → no OSM role (map editing only, **no** OSMCha).
- **Where the config lives.** All CAS params are parametrizable from `deploy.env` (`CAS_OIDC_*`,
  `CAS_APP_CODE`, `CAS_ACL_CLAIM`, `CAS_ROLE_*`, and OSMCha's `OSMCHA_ACCESS_OSM_ROLES` /
  `OSMCHA_ADMIN_OSM_ROLE`). `osm-seed/images/web/start.sh` renders the CAS block into
  `config/settings.local.yml`; the provider is registered only when `cas_oidc_issuer` is present.
  OSMCha's gate lives in `SocialAuthAPIView.get_user_token` (`osmcha-django`): the social_core OSM
  backend's `user_data` drops the `roles`, so it fetches them from `/api/0.6/user/details.json` with
  the access token (`fetch_osm_roles`) and applies `osm_access_allowed` / `osm_is_admin`
  (`osmchadjango/users/utils.py`). The OAuth **authorize** redirect targets `OSM_BROWSER_URL` (public,
  browser-reachable) while the server-side **token** exchange keeps `OSM_SERVER_URL` (internal).
- **OSMCha's API only accepts its own token (EDATOS-5926).** Since OAuth2-against-OSM is the *only*
  way in, DRF's `DEFAULT_AUTHENTICATION_CLASSES` are cut down to `TokenAuthentication` in
  `config/settings/edatos.py` — a file of ours that is just `config.settings.local` plus that
  override, pointed at by `DJANGO_SETTINGS_MODULE` in `override.local.yml` (both as a build arg and
  in the `django`/`fetcher` env, since the `.dev.osmcha` template is gitignored). Upstream's dev
  settings list `BasicAuthentication` first, which made DRF answer every 401 with an HTTP Basic
  challenge that the browser resolved with its own login dialog, bypassing CAS entirely (upstream's
  own `production.py` already drops it). Complementing it, `handleUnauthorized`
  (`osmcha-frontend/src/utils/session.ts`, called from `handleResponse`) drops a rejected token and
  re-enters the normal flow, so a token the backend no longer knows cannot lock the user out.
- **Single logout (SLO).** Logout must terminate the **CAS** SSO session, not just the local one;
  otherwise the next login silently re-authenticates the previous user. When CAS is enabled, OSM's
  `/logout` (`Cas::SessionsControllerPatch#destroy`) clears the local session and redirects the browser
  to the **CAS global (CAS-protocol) logout** — `<endpoint>?service=<OSM home>` — which destroys the
  CAS SSO ticket (TGT). Since EDATOS-5926 that endpoint is the platform-wide
  **`metamac.security.cas_service_logout_url`** key of the common metadata (`CAS_SERVICE_LOGOUT_URL`
  → `settings.local.yml:cas_service_logout_url`), so it is decided once for the whole platform. When
  the key is absent, `Cas.logout_url` (`lib/cas.rb`) **derives** it from `CAS_OIDC_ISSUER` as before
  — strip the trailing `/oidc`, append `/logout` — so SLO keeps working in an environment where the
  shared key has not been seeded. In CAS
  mode `/logout` acts on **GET too** (not only POST) so OSMCha can cascade. OSMCha's frontend
  `handleLogout` (`navbar_sidebar.tsx`, `user.tsx`) clears its token and then navigates to
  `${osmUrl}/logout` (`config/constants.ts:osmLogoutUrl`, derived from `OSMCHA_OSM_URL`), so OSMCha
  logout kills the OSM session **and** the CAS session in one cascade. With CAS disabled, the upstream
  password-logout behaviour is untouched (so an OSMCha logout in that dev-only mode lands on OSM's
  plain logout-confirmation page).
  - **Why not OIDC `end_session` (`/oidc/oidcLogout`)?** It was tried first (RP-initiated logout with
    `id_token_hint` + `post_logout_redirect_uri`, resolved via OIDC discovery). In this Apereo CAS the
    browser reached `oidcLogout` with a **valid `id_token_hint`** but the CAS **did not destroy the SSO
    session** (it redirected back and the next login was still silent). The CAS-protocol global
    `/logout` destroys the TGT reliably, hence the switch. If the CAS is later configured so OIDC
    `end_session` terminates SSO, this can be reverted to the standard RP-initiated logout.
- **Rebuild required.** Changing `Gemfile` or `start.sh` means `up.sh local --build` (`bundle install`
  resolves the new gem at build time). To **disable** CAS for local dev: leave `CAS_OIDC_ISSUER`
  empty (OSM falls back to password login) and `OSMCHA_ACCESS_OSM_ROLES` empty (OSMCha role gate off).
- **CAS side:** register the client with `redirect_uri = ${OSM_PUBLIC_URL}/auth/cas/callback`, release
  scopes `openid profile groups` and the `acl` claim. For the post-logout **return** to OSM, the CAS
  must allow the global-logout `service` redirect (`follow-service-redirects` + `${OSM_PUBLIC_URL}/`
  as an authorized service); if it is not, the CAS still logs out but shows its own logout page
  instead of returning to OSM (the SSO session is terminated either way, which is the goal).

## Working with submodules (evolutivos)

The code lives in the submodule; the meta-repo only moves the pointer. The development branch of all
forks is **`develop`**. After cloning, each submodule is in *detached HEAD*. A code change is **two
commits**:

```bash
cd <module>                          # e.g. openstreetmap-website
git checkout develop                 # leave detached HEAD
# ...edit, commit...
git push origin develop              # origin = internal GitLab fork
cd .. && git add <module> && git commit -m "<module> -> <sha>" && git push   # advance the pointer
```

### Commit message convention

Commit messages follow this structure:

    EDATOS-XXXX - type(scope): Short summary

    - Change 1
    - Change 2
    - ...
    - Change N

Where:

- `EDATOS-XXXX` is the ticket number **alone**, not the full branch slug. It is the ticket the change
  actually belongs to, which is not necessarily the one the current branch is named after.
- `type` is a short tag: `(feat)`, `(fix)`, `(ref)` (refactor).
- `scope` in parentheses and in lowercase. It is added optionally if more context is required; for example, to indicate the modified modules in a multi-module project.
- The summary and the bullets are written in Spanish, impersonally (`Se añade…`, `Se corrige…`).
- Bullets use `-` and explain the *why* when it is not obvious from the diff, not just the *what*.
```

- A multi-module evolutivo = branches in each affected submodule + **a single commit** in the
  meta-repo that advances all the pointers.
- Advance the modules to what is published on the current branch, then commit the new pointers:
  `git submodule update --remote --merge` (see "Syncing the submodules" below).
- Each submodule has `origin` = internal GitLab fork (`git.arte-consultores.com`, group
  `istac/e-capturaGeo`) and `upstream` = official GitHub repo. The URLs in `.gitmodules` are
  **relative** (`../<repo>.git`) and define **only** `origin`: `upstream` is what makes rebasing onto
  upstream possible, and it is added once per clone by `setup-submodules.sh`.
- Recommended config (once): `git config --global submodule.recurse true` and
  `git config --global push.recurseSubmodules on-demand`.

### Syncing the submodules (`branch = .`)

EDATOS-5926: `.gitmodules` declares `branch = .` for the 8 modules, so `submodule update --remote`
follows **the branch with the same name as the meta-repo's current one** — on `develop` it tracks
each fork's `develop`, on `master` each fork's `master`. Nothing else reads that key:
`clone --recursive`, plain `git submodule update` and the CI (`GIT_SUBMODULE_STRATEGY: recursive`)
always check out the **pinned commit**, so a pointer never floats and `up.sh` is unaffected.

Three gestures, all from the repo root:

```bash
# The exact stack this meta-repo commit pins (the combination that was built and tested together)
git submodule update --init --recursive

# What is published on the branch of the current ticket (needs that branch in the 8 forks)
git submodule update --remote --merge

# The latest develop, merged into each module's current branch (does not read .gitmodules)
git submodule foreach 'git fetch -q origin && git merge --no-edit origin/develop'
```

- **Be on a branch inside each module before merging or committing.** `submodule.recurse = true`
  re-detaches all 8 at the pinned commit on every `git pull`/`git switch` of the meta-repo, and a
  commit made on a detached HEAD is orphaned by the next checkout:
  `git submodule foreach 'git switch <branch>'`.
- `--remote` resolves a **literal** ref name, so it fails on the forks where that branch is missing.
  `master` and `develop` exist in all 8; a ticket branch normally does not. Either create it
  everywhere, from each module's pinned commit —
  `git submodule foreach 'git switch -c "$(git -C "$toplevel" symbolic-ref --short HEAD)" && git push -u origin HEAD'`
  — or skip `--remote` on ticket branches, as the other two gestures cover the same ground.
- `.` cannot resolve with the meta-repo in **detached HEAD** (`checkout <tag|sha>`, `git bisect`, the
  GitLab runner), which are precisely the moments when you want the pins and not the tips. A local
  override wins over `.gitmodules` if you ever need one:
  `git config submodule.<module>.branch develop`.

### Comment budget: two lines, and only when needed

**Comments are the exception, not the rule.** Keep them to a strict maximum of **two lines per
block** — file headers, docstrings and section banners included — and write one only when the code
cannot carry the meaning itself. A clearer name, a smaller function or an explicit constant beats a
paragraph. Never restate what the next line already says.

- **The *why*, not the *what*.** If a line is not surprising, it needs no comment.
- **Prose belongs in the docs.** Rationale, alternatives considered, operating instructions and
  background go in `README.md` or this file, and the comment just points there (`see CLAUDE.md,
  "…"`). Do not grow explanatory blocks inside the code.
- Applies to every language in the repo, and to the SQL of `etc/db/` as well.

### Comment convention (evolutivo markers)

Every comment we add to mark a Custom-OSM change (an *evolutivo*) begins with `EDATOS-XXXX:` — the
task that introduced the change (e.g. `# EDATOS-5806: single logout via the CAS global logout`). This
is the single accepted form: do **not** use the old `Custom-OSM (EDATOS-XXXX):` prefix nor any bare
`Custom-OSM …` label (the whole repo is Custom-OSM; only the task number carries signal).

- **First line only.** In a multi-line comment, only the first line carries the `EDATOS-XXXX:`
  prefix; continuation lines stay as-is.
- **Standalone comments.** The marker goes on standalone comment lines (block or section header), not
  on inline trailing annotations after code, and not on decorative `####`/`---` dividers.
- **Upstream files.** In files modified from upstream, the marker goes **only** on the lines we add,
  so our changes stand out for rebasing; never prefix upstream's own comments.
- **Attribution stays.** Keep any third-party license/attribution (e.g. `Adapted from … (CC0).`); the
  `EDATOS-XXXX:` prefix replaces only the `Custom-OSM …` organisational label, not the attribution.

## Building images from the local clones

`web` and `cgimap` build directly from the local submodule clones: the Docker build **context** is
the submodule's own working tree (`osm-seed/compose/web.yml` → `context: ../../openstreetmap-website`;
`osm-seed/compose/override.local.yml` → `context: ../../openstreetmap-cgimap`), the same approach
already used for `osmcha-django`/`osmcha-frontend`/`osmx-adiff-builder`. Neither submodule ships a
Dockerfile suited to this stack, so the `Dockerfile` itself still lives in `osm-seed/images/web` and
`osm-seed/images/cgimap` and is referenced from outside its own build context via the compose
`dockerfile:` path (`../osm-seed/images/<web|cgimap>/Dockerfile`, relative to the new `context:`).

A build always picks up **whatever is currently checked out** in the submodule, including uncommitted
edits — no need to commit just to test a change with `up.sh --build`. The evolutivo itself is only
"done" once it's committed + pushed and the meta-repo pointer is advanced (see "Working with
submodules" above).

**iD (EDATOS-5926).** The editor served at `/edit` is the **`iD` submodule's**, not the npm release.
`openstreetmap-website` consumes iD as the `@openstreetmap/id` package (`package.json`), and its
Sprockets wiring points at that package's `dist/`: `config/initializers/assets.rb` adds
`node_modules/@openstreetmap/id/dist` to the asset paths, `app/assets/config/manifest.js` links its
`img`/`data`/`locales`/`mapillary-js`/`pannellum` trees, `lib/id.rb` reads the locales from there, and
`app/assets/javascripts/id.js` + `app/assets/stylesheets/id.css` require `dist/iD.js` / `dist/iD.css`.
So the seam is that one directory: `osm-seed/compose/web.yml` passes `iD/dist` as the named build
context `id`, and the web Dockerfile **replaces** the yarn-installed `dist/` with it (`rm -rf` then
`COPY --from=id`) right after `yarn install` and before `assets:precompile`. The submodule pointer
therefore decides the version, and no upstream file is touched — `@openstreetmap/id` deliberately
stays in `package.json` because it is what creates the directory all of the above already point at
(the npm tarball is downloaded and then overwritten; that is the price of not patching upstream).

- **Only `dist/` is consumed.** iD commits its build output (upstream force-adds it on each release,
  which is also exactly what the npm tarball ships), so editing `iD/modules/**` has no effect until
  you regenerate it: `npm install && npm run all` inside `iD/`, then `up.sh <env> --build`. Building
  iD inside the Docker build was rejected on purpose: it would add iD's own ~790-package `npm
  install` (its `package-lock.json`) to every uncached rebuild.
- **No hot-reload, not even with `--dev`.** `override.dev.yml` bind-mounts only `app/views`,
  `app/assets/stylesheets` and `start.sh`, and `start.sh` never re-runs `yarn`/`assets:precompile`,
  so iD always needs `--build`.

`openstreetmap-website` ships its own `.gitattributes` (`eol=lf`), so its working tree is always LF
regardless of the local `core.autocrlf`. `openstreetmap-cgimap` does not, so on Windows with the
default `core.autocrlf=true` it can check out CRLF — the same bug class already seen with
`osmx-adiff-builder` (see Known gotchas). Fixed once per clone by `setup-submodules.sh`
(`git -C openstreetmap-cgimap config core.autocrlf false`).

## Known gotchas

| Symptom | Cause / fix |
|---|---|
| `web` in a restart loop after suspending the machine | Stale Apache PID file; already fixed in `images/web/start.sh`. Workaround: `up.sh` + recreate `web`. |
| OSM login → 422 (CSRF) | `OPENSTREETMAP_memcache_servers` must be `memcache:11211` (without it sessions do not persist). |
| A change in `iD` does not show up at `/edit` | Only `iD/dist/` is consumed, so a source edit needs iD's own build first (`npm install && npm run all` inside `iD/`), then `up.sh <env> --build`. There is no hot-reload even with `--dev` (`node_modules` is not bind-mounted). See "Building images from the local clones". |
| OSM home → 500 (`scopes for nil`) | `id_application`/`oauth_application` points at a uid with no `oauth_applications` row (`User#oauth_token` calls `.scopes` on `nil`). Since EDATOS-5926 the apps are seeded deterministically from the metadata (`oauth:edatos_seed_apps`), so this should not happen; if it does, the metadata uid/secret and the apidb disagree — re-run `up.sh` (re-seeds) and check `oauth_applications`. |
| A `--bs-*` colour override in `alisios.scss` does not reach links (or `.text-*`, tables…) | Bootstrap 5.3 paints from the **`-rgb` triplet**, not from the colour var: `_reboot.scss` has `a { color: rgba(var(--bs-link-color-rgb), …) }` and `a:hover { --bs-link-color-rgb: var(--bs-link-hover-color-rgb) }`, so `--bs-link-color`/`--bs-link-hover-color` only reach `.btn-link`, `.nav-link` and `.pagination`; likewise `--bs-primary-rgb` (`.text-*`, `.bg-*`, focus rings) and `--bs-emphasis-color-rgb` (striped/hover tables, `navbar-light`). A triplet holds a bare `r, g, b` list, which cannot be derived from a design token: CSS has no operation that splits a `var()` colour (relative colour syntax and `color-mix()` return colours) and Sass never sees the runtime value — hence the literal triplets in `alisios.scss`. Miss one and Bootstrap's own dark-mode value leaks in even with the light theme forced. |
| OSMCha login → 401 | the `django` override rewrites `api.openstreetmap.org` → `OSM_INTERNAL_URL` with sed (requires `user: root`). |
| No CAS button / still asking for password | `CAS_OIDC_ISSUER` did not reach the `web` container; check `deploy.env`, re-render with `up.sh`, and **rebuild** (`--build`) since `Gemfile`/`start.sh` changed. |
| CAS login → "Access denied: your account has no role" | the CAS `acl` has no `CAPTURA_GEO#<ROLE>`; check the claim release and the user's roles in CAS. |
| After logout, next login re-enters as the previous user (no prompt) | CAS SSO session (TGT) not terminated. OSM redirects logout to the CAS **global** `/logout`, from `metamac.security.cas_service_logout_url` or, absent that, derived from `CAS_OIDC_ISSUER`; confirm that URL is the real CAS logout. Note: the OIDC `end_session`/`oidcLogout` did **not** kill the SSO in this Apereo CAS even with a valid `id_token_hint` — that's why the global logout is used. See "Single logout (SLO)". |
| `up.sh` aborts with `Configuration property not found: edatos.captura-geo.…` | that key is not in `tb_data_configurations`. By design there are no defaults: seed it with the script in `etc/db/common-metadata/…/01-create/`. Nothing was started, so just add the row and re-run. |
| `up.sh` aborts with `Could not decrypt the configuration value for property …` | a `.password` key holds something that is not an `EDatosEncryptor` ciphertext (a plaintext password, typically). Re-generate it: `docker run --rm edatos-config:v1 python -m edatos_config encrypt "…"`. |
| `up.sh` aborts with `Error trying to connect to the common metadata database` | the bootstrap block of `deploy.env.<env>` is wrong or the table is unreachable. Check `EDATOS_CONFIGURATION_DB_*`; remember the password there is **encrypted** too. The URL is read from **inside the resolver's container**, so a database on the developer's own machine is `host.docker.internal`, never `localhost`. |
| A change in the table does not reach the containers | the running containers hold the values of their last start. Re-run `up.sh <env>`, which re-extracts (no `--build` needed unless `start.sh`/`Gemfile` changed). |
| OSMCha → 403 with a valid user | a `TECNICO_PRODUCCION` (no `moderator`/`administrator`) — by design has no OSMCha access; reviewing needs `TECNICO_DIFUSION`/`ADMINISTRADOR`. |
| OSMCha pops the **browser's own** user/password dialog (not the CAS page) | a stale OSMCha token in `localStorage` (typically issued before a `down.sh -v`). It is not the token that breaks things: upstream's dev settings put `BasicAuthentication` first in DRF's `DEFAULT_AUTHENTICATION_CLASSES`, so **every** 401 carried `WWW-Authenticate: Basic realm="api"` and the browser answered it itself — including the 401 on the open `POST /api/v1/social-auth/`, which sends the token too (DRF authenticates before checking permissions), so even "Sign in" was dead. Since EDATOS-5926 `config/settings/edatos.py` leaves only `TokenAuthentication` and the frontend clears the rejected token and bounces to OSM → CAS. See "Authentication via CAS". |
| OSMCha → 502 on `/api/...` after `--build` | the frontend nginx cached the old `django` container IP (recreated by the build). `up.sh --build` restarts the frontend; otherwise `docker restart osmcha-frontend-1`. |
| `adiff-builder` restart loop (`$'\r'`, `syntax error`) | scripts checked out with CRLF (`git core.autocrlf=true` on Windows). The image Dockerfile normalizes to LF; prefer `git config --global core.autocrlf input`. |
| `cgimap` build fails / odd runtime errors after touching its source | `openstreetmap-cgimap` ships no `.gitattributes`, so on Windows it can check out CRLF like `adiff-builder` did. Fix once: `git -C openstreetmap-cgimap config core.autocrlf false`. |
| `cgimap` not responding after restarting `db` | restart `cgimap`. |
| `db:migrate` aborts on `enable_extension("postgis")`, or dev → 500 `PendingMigrationError` | the apidb image must ship PostGIS (the OSM code now has a postgis migration); installed in `images/db/Dockerfile` (`postgresql-17-postgis-3`). Rebuild the db (`up.sh --build`), then **restart `web`** (`docker restart custom-osm-web-1`) so it re-runs `db:migrate` against the rebuilt db — a `--build` that only changes the db image won't recreate `web` — and restart `cgimap`. Non-destructive: the extension is created on the existing DB, no data loss. Affects production too (there the later migrations just stay silently unapplied). |

> EDATOS-5926: the OAuth2 apps (iD, web, OSMCha) are **seeded deterministically** from the fixed
> uid/secret in the common metadata on every boot (`oauth:edatos_seed_apps`); you do **not** register
> them by hand in `/oauth2/applications`. See "OAuth 2 applications" under "How configuration fits together".

## CI

The `.gitlab-ci.yml` **lives in an external project**, not in this repo. For the runner to check out
the 8 submodules at their pinned commits, the pipeline needs `GIT_SUBMODULE_STRATEGY: recursive` and
`GIT_SUBMODULE_FORCE_HTTPS: "true"`, and the CI job token must be authorized to read this meta-repo
**and** each of the 8 forks (allowlist in *Settings → CI/CD → Job token permissions*). Detail in the
"Integración continua" section of `README.md`.
