#!/usr/bin/env bash
# Levanta TODO el entorno (custom-osm + osmcha) con un comando, renderizando la
# configuración del entorno elegido (deploy.env[.<entorno>]) sobre las plantillas .dev.*.
#
#   ./up.sh                # usa deploy.env.local (o deploy.env si no hay sufijo)
#   ./up.sh prod           # usa deploy.env.prod
#   ./up.sh local --build  # reconstruye imágenes con el código actual de los submódulos
#   ./up.sh local --dev    # arranca el web en modo desarrollo (hot-reload de HTML/CSS)
#
# No modifica ningún fichero upstream: los puertos se sobreescriben con !override en los
# override.local.yml propios y se interpolan vía --env-file.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

ENV_NAME="local"
DO_BUILD=0
DEV_MODE=0
for a in "$@"; do
  case "$a" in
    --build) DO_BUILD=1 ;;
    --dev)   DEV_MODE=1 ;;
    -*)      echo "opción desconocida: $a" >&2; exit 2 ;;
    *)       ENV_NAME="$a" ;;
  esac
done

ENVF="$HERE/deploy.env.$ENV_NAME"
[ -f "$ENVF" ] || ENVF="$HERE/deploy.env"
if [ ! -f "$ENVF" ]; then
  echo "ERROR: no existe $HERE/deploy.env.$ENV_NAME ni $HERE/deploy.env" >&2
  echo "Crea uno:  cp \"$HERE/deploy.env.example\" \"$HERE/deploy.env.$ENV_NAME\"  (y rellena credenciales)" >&2
  exit 1
fi
echo "[up] entorno: $ENVF"

set -a; . "$ENVF"; set +a

# --- Render de plantillas .dev.* -> .env* (sustituye SOLO variables de deploy.env) ----
mapfile -t VARS < <(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "$ENVF" | sed 's/=.*//')
render() {  # render <plantilla> <salida>
  local tmpl="$1" out="$2" v esc
  local -a args=()
  for v in "${VARS[@]}"; do
    esc=$(printf '%s' "${!v-}" | sed -e 's/[\\&|]/\\&/g')
    args+=(-e "s|\${$v}|$esc|g")
  done
  sed "${args[@]}" "$tmpl" > "$out"
}

render "$HERE/osm-seed/envs/.dev.web" "$HERE/osm-seed/envs/.env.web"
render "$HERE/osm-seed/envs/.dev.db"  "$HERE/osm-seed/envs/.env.db"
cp -f  "$HERE/osm-seed/envs/.dev.db-utils" "$HERE/osm-seed/envs/.env.db-utils"
render "$HERE/osmcha-django/.dev.osmcha" "$HERE/osmcha-django/.env"
echo "[up] .env* renderizados desde las plantillas .dev.*"

CUSTOM=(docker compose --env-file "$ENVF" -p custom-osm -f compose/web.yml -f compose/override.local.yml)
# EDATOS-5774: modo desarrollo (--dev) -> añade un 3er -f que arranca el 'web' con rails server
# -e development y bind-mount del código (hot-reload de HTML/CSS). Mismo puerto, CAS y DB que
# producción; todo lo no fijado ahí se hereda de override.local.yml. Sin --dev el comando es idéntico.
if [ "$DEV_MODE" -eq 1 ]; then
  CUSTOM+=(-f compose/override.dev.yml)
  echo "[up] modo DESARROLLO: 'web' en rails server -e development con hot-reload de HTML/CSS"
fi
OSMCHA=(docker compose --env-file "$ENVF" -p osmcha    -f docker-compose.yml -f override.local.yml)

UP_ARGS=(up -d)
if [ "$DO_BUILD" -eq 1 ]; then
  UP_ARGS=(up -d --build)
fi

echo "[up] levantando custom-osm..."
( cd "$HERE/osm-seed"      && "${CUSTOM[@]}" "${UP_ARGS[@]}" )
echo "[up] levantando osmcha..."
( cd "$HERE/osmcha-django" && "${OSMCHA[@]}" "${UP_ARGS[@]}" )

# EDATOS-5806: el nginx del frontend de osmcha resuelve la IP del contenedor 'django' al arrancar y la cachea.
# Con --build, el contenedor django se recrea (nueva IP) pero el frontend no, así que se queda con la
# IP vieja y /api responde 502. Forzamos que el frontend vuelva a resolver.
if [ "$DO_BUILD" -eq 1 ]; then
  echo "[up] refrescando el frontend de osmcha (re-resolver 'django')..."
  ( cd "$HERE/osmcha-django" && "${OSMCHA[@]}" restart frontend >/dev/null 2>&1 || true )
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
