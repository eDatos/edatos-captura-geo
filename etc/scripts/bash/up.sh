#!/usr/bin/env bash
# Levanta TODO el entorno (custom-osm + osmcha) con un comando, renderizando la
# configuración del entorno elegido (deploy.env[.<entorno>]) sobre las plantillas .dev.*.
#
# Se lanza desde la raíz del repo:
#   bash etc/scripts/bash/up.sh                # usa deploy.env.local (o deploy.env si no hay sufijo)
#   bash etc/scripts/bash/up.sh prod           # usa deploy.env.prod
#   bash etc/scripts/bash/up.sh local --build  # reconstruye con el código actual de los submódulos
#   bash etc/scripts/bash/up.sh local --dev    # arranca el web en desarrollo (hot-reload HTML/CSS)
#   bash etc/scripts/bash/up.sh local --prefix # + proxy en :8090 con los prefijos de despliegue
#
# No modifica ningún fichero upstream: los puertos se sobreescriben con !override en los
# override.local.yml propios y se interpolan vía --env-file.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"

ENV_NAME="local"
DO_BUILD=0
DEV_MODE=0
PREFIX_MODE=0
for a in "$@"; do
  case "$a" in
    --build) DO_BUILD=1 ;;
    --dev)   DEV_MODE=1 ;;
    --prefix) PREFIX_MODE=1 ;;
    -*)      echo "opción desconocida: $a" >&2; exit 2 ;;
    *)       ENV_NAME="$a" ;;
  esac
done

# EDATOS-5926: la configuración se extrae del common metadata en CADA arranque. Mismo formato y
# mismos nombres de variable, así que el resto de up.sh no cambia.
ENVF="$(bash "$HERE/resolve-config.sh" "$ENV_NAME")"
echo "[up] entorno: $ENVF"

set -a; . "$ENVF"; set +a

# EDATOS-5941: --prefix only makes sense when the common metadata's public URLs carry the path.
if [ "$PREFIX_MODE" -eq 1 ] && { [ -z "${OSM_BASE_PATH:-}" ] || [ -z "${OSMCHA_BASE_PATH:-}" ]; }; then
  echo "[up] ERROR: --prefix pide URLs públicas con path en el common metadata (README.md, \"Validar el prefijo en local\")." >&2
  exit 1
fi

# --- Render de plantillas .dev.* -> .env* (sustituye SOLO variables de deploy.env) ----
mapfile -t VARS < <(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "$ENVF" | sed 's/=.*//')
# EDATOS-5941: Git Bash rewrites exported values that look like POSIX paths (OSM_BASE_PATH='/x' ->
# 'C:/Program Files/Git/x') when it launches docker.exe; keep the configuration values verbatim.
export MSYS2_ENV_CONV_EXCL="$(IFS=';'; echo "${VARS[*]}")"
render() {  # render <plantilla> <salida>
  local tmpl="$1" out="$2" v esc
  local -a args=()
  for v in "${VARS[@]}"; do
    esc=$(printf '%s' "${!v-}" | sed -e 's/[\\&|]/\\&/g')
    args+=(-e "s|\${$v}|$esc|g")
  done
  sed "${args[@]}" "$tmpl" > "$out"
}

render "$ROOT/osm-seed/envs/.dev.web" "$ROOT/osm-seed/envs/.env.web"
render "$ROOT/osm-seed/envs/.dev.db"  "$ROOT/osm-seed/envs/.env.db"
cp -f  "$ROOT/osm-seed/envs/.dev.db-utils" "$ROOT/osm-seed/envs/.env.db-utils"
render "$ROOT/osmcha-django/.dev.osmcha" "$ROOT/osmcha-django/.env"
echo "[up] .env* renderizados desde las plantillas .dev.*"

CUSTOM=(docker compose --env-file "$ENVF" -p custom-osm -f compose/web.yml -f compose/override.local.yml)
# EDATOS-5774: modo desarrollo (--dev) -> añade un 3er -f que arranca el 'web' con rails server
# -e development y bind-mount del código (hot-reload de HTML/CSS). Mismo puerto, CAS y DB que
# producción; todo lo no fijado ahí se hereda de override.local.yml. Sin --dev el comando es idéntico.
if [ "$DEV_MODE" -eq 1 ]; then
  CUSTOM+=(-f compose/override.dev.yml)
  echo "[up] modo DESARROLLO: 'web' en rails server -e development con hot-reload de HTML/CSS"
fi
# EDATOS-5941: --prefix adds the single-origin proxy (profile "prefix" of override.local.yml).
if [ "$PREFIX_MODE" -eq 1 ]; then
  CUSTOM+=(--profile prefix)
fi
OSMCHA=(docker compose --env-file "$ENVF" -p osmcha    -f docker-compose.yml -f override.local.yml)

UP_ARGS=(up -d)
if [ "$DO_BUILD" -eq 1 ]; then
  UP_ARGS=(up -d --build)
fi

echo "[up] levantando custom-osm..."
( cd "$ROOT/osm-seed"      && "${CUSTOM[@]}" "${UP_ARGS[@]}" )
if [ "$PREFIX_MODE" -eq 0 ]; then
  # EDATOS-5941: without --prefix, drop a proxy left over from a previous --prefix run.
  ( cd "$ROOT/osm-seed" && "${CUSTOM[@]}" --profile prefix rm -sf prefix-proxy >/dev/null 2>&1 || true )
fi
echo "[up] levantando osmcha..."
( cd "$ROOT/osmcha-django" && "${OSMCHA[@]}" "${UP_ARGS[@]}" )

# EDATOS-5806: el nginx del frontend de osmcha resuelve la IP del contenedor 'django' al arrancar y la cachea.
# Con --build, el contenedor django se recrea (nueva IP) pero el frontend no, así que se queda con la
# IP vieja y /api responde 502. Forzamos que el frontend vuelva a resolver.
if [ "$DO_BUILD" -eq 1 ]; then
  echo "[up] refrescando el frontend de osmcha (re-resolver 'django')..."
  ( cd "$ROOT/osmcha-django" && "${OSMCHA[@]}" restart frontend >/dev/null 2>&1 || true )
fi

cat <<EOF

[up] Listo (entorno: ${ENVF##*/}).
  OSM (web/API/iD):  ${OSM_PUBLIC_URL}
  OSMCha:            ${OSMCHA_PUBLIC_URL}
  Augmented diffs:   ${ADIFF_PUBLIC_URL}/changesets/<id>.adiff
  Feed changesets:   ${OSM_PLANET_BASE_URL}state.yaml
  Login OSM:         usuario admin (${ADMIN_MAIL})

En un despliegue NUEVO o tras 'down -v', siembra el pipeline de adiffs:
  bash "$HERE/bootstrap-adiff.sh" $ENV_NAME
EOF
if [ "$PREFIX_MODE" -eq 1 ]; then
  echo "  Proxy de prefijos: http://localhost:${PREFIX_PROXY_PORT:-8090} (para con 'up.sh $ENV_NAME' o down.sh)"
fi
