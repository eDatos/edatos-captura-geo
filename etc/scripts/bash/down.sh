#!/usr/bin/env bash
# Para TODO el entorno (osmcha + custom-osm) con un comando. Los datos persisten en
# named volumes salvo que pases -v/--volumes.
#
# Se lanza desde la raíz del repo:
#   bash etc/scripts/bash/down.sh              # para ambos stacks (datos conservados)
#   bash etc/scripts/bash/down.sh -v           # para y BORRA los named volumes (re-sembrar adiffs)
#   bash etc/scripts/bash/down.sh prod -v      # idem para otro entorno
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"

ENV_NAME="local"
EXTRA=()
for a in "$@"; do
  case "$a" in
    -v|--volumes) EXTRA=(-v); echo "[down] AVISO: -v borra los named volumes; habrá que re-sembrar adiffs (bootstrap-adiff.sh)." ;;
    -*)           echo "opción desconocida: $a" >&2; exit 2 ;;
    *)            ENV_NAME="$a" ;;
  esac
done

# EDATOS-5926: se resuelve de nuevo, nunca se reutiliza una extracción previa. Si el common
# metadata no responde se para igual, sin --env-file: 'down' no necesita esos valores y los
# compose traen por defecto los puertos.
EF=()
ENVF="$(bash "$HERE/resolve-config.sh" "$ENV_NAME" || true)"
[ -n "$ENVF" ] && [ -f "$ENVF" ] && EF=(--env-file "$ENVF")

echo "[down] parando osmcha..."
( cd "$ROOT/osmcha-django" && docker compose "${EF[@]}" -p osmcha    -f docker-compose.yml -f override.local.yml down "${EXTRA[@]}" )
echo "[down] parando custom-osm..."
( cd "$ROOT/osm-seed"      && docker compose "${EF[@]}" -p custom-osm -f compose/web.yml -f compose/override.local.yml --profile prefix down "${EXTRA[@]}" )
echo "[down] hecho."
