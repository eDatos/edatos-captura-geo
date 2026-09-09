#!/usr/bin/env bash
# EDATOS-5926: resuelve la configuración desde el common metadata y escribe
# .runtime/deploy.env.<entorno>, cuya ruta imprime por STDOUT. Ver CLAUDE.md.
#
#   ENVF="$(bash etc/scripts/bash/resolve-config.sh local)"
#
# Se resuelve SIEMPRE contra la tabla: nunca se reutiliza lo extraído en una ejecución previa.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"

IMAGE="edatos-config:v1"

ENV_NAME="${1:-local}"
case "$ENV_NAME" in
  -*) echo "opción desconocida: $ENV_NAME" >&2; exit 2 ;;
esac

ENVF="$ROOT/deploy.env.$ENV_NAME"
[ -f "$ENVF" ] || ENVF="$ROOT/deploy.env"
if [ ! -f "$ENVF" ]; then
  echo "ERROR: no existe $ROOT/deploy.env.$ENV_NAME ni $ROOT/deploy.env" >&2
  echo "Crea uno:  cp \"$ROOT/deploy.env.example\" \"$ROOT/deploy.env.$ENV_NAME\"" >&2
  exit 1
fi

# De este fichero sólo se usa el bloque EDATOS_CONFIGURATION_*: dónde está la tabla.
set -a; . "$ENVF"; set +a

if [ -z "${EDATOS_CONFIGURATION_DB_URL:-}" ] \
   || [ -z "${EDATOS_CONFIGURATION_DB_USERNAME:-}" ] \
   || [ -z "${EDATOS_CONFIGURATION_DB_PASSWORD:-}" ]; then
  echo "ERROR: falta la conexión al common metadata en ${ENVF##*/}." >&2
  echo "       EDATOS_CONFIGURATION_DB_URL, _USERNAME y _PASSWORD son obligatorias: toda la" >&2
  echo "       configuración del montaje sale de la tabla tb_data_configurations." >&2
  echo "       La contraseña va cifrada:" >&2
  echo "         docker run --rm $IMAGE python -m edatos_config encrypt \"la contraseña\"" >&2
  exit 1
fi

mkdir -p "$ROOT/.runtime"

# Build context = etc/edatos-config, not the repo root (which would drag in the 8 submodules).
echo "[config] resolviendo parámetros desde el common metadata..." >&2
( cd "$ROOT/etc/edatos-config" && docker build -q -t "$IMAGE" . >/dev/null )

# pwd -W gives the Windows path under Git Bash; MSYS_NO_PATHCONV keeps it from rewriting /app.
HOST_REPO="$(cd "$ROOT" && { pwd -W 2>/dev/null || pwd; })"

# The container only reads: the host writes the file, umask 077 because it holds secrets.
OUT="$ROOT/.runtime/deploy.env.$ENV_NAME"
TMP="$ROOT/.runtime/.deploy.env.$ENV_NAME.tmp"
umask 077
if MSYS_NO_PATHCONV=1 docker run --rm \
     -v "$HOST_REPO:/app:ro" -w /app \
     -e EDATOS_CONFIGURATION_DB_URL \
     -e EDATOS_CONFIGURATION_DB_USERNAME \
     -e EDATOS_CONFIGURATION_DB_PASSWORD \
     -e EDATOS_CONFIGURATION_DB_DRIVER_NAME \
     -e EDATOS_CONFIGURATION_DB_SCHEMA \
     -e EDATOS_CONFIGURATION_TABLE \
     -e EDATOS_CONFIGURATION_CONNECT_TIMEOUT_SECONDS \
     "$IMAGE" python -m config.deploy_env > "$TMP"; then
  mv -f "$TMP" "$OUT"
else
  # Se borra el parcial: nadie debe poder arrancar con una extracción a medias.
  rm -f "$TMP" "$OUT"
  echo "ERROR: no se pudo resolver la configuración desde el common metadata." >&2
  echo "       Revisa el bloque EDATOS_CONFIGURATION_* de ${ENVF##*/} y que la clave que falta esté en la tabla." >&2
  exit 1
fi

echo "[config] ${OUT##*/} generado desde el common metadata." >&2
printf '%s\n' "$OUT"
