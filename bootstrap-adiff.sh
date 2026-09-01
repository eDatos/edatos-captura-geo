#!/usr/bin/env bash
# Semilla IDEMPOTENTE del pipeline de augmented diffs (osmdbt + osmx). Pasos de UNA vez por
# despliegue (rehacer tras 'down -v'). Requiere el stack custom-osm ya levantado (./up.sh).
# Antes era 100% manual (ENTORNO-LOCAL §"Bootstrap/semilla"); esto lo automatiza.
#
#   ./bootstrap-adiff.sh           # entorno local
#   ./bootstrap-adiff.sh prod      # otro entorno
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

ENV_NAME="${1:-local}"
# EDATOS-5926: las credenciales de la apidb se extraen del common metadata, como en up.sh.
ENVF="$(bash "$HERE/resolve-config.sh" "$ENV_NAME")"
set -a; . "$ENVF"; set +a
: "${APIDB_NAME:=openstreetmap}"
: "${APIDB_USER:=postgres}"
: "${APIDB_PASSWORD:=1234}"

cd "$HERE/osm-seed"
EF=(); [ -f "$ENVF" ] && EF=(--env-file "$ENVF")
DC=(docker compose "${EF[@]}" -p custom-osm -f compose/web.yml -f compose/override.local.yml)
RJ=("${DC[@]}" exec -T replication-job)
AB=("${DC[@]}" exec -T adiff-builder)

# 1) Bootstrap del feed por minuto (osmdbt): crear state.txt inicial si falta.
if "${RJ[@]}" sh -c 'test -f /mnt/data/state.txt'; then
  echo "[bootstrap] /mnt/data/state.txt ya existe; omito osmdbt-create-diff."
else
  echo "[bootstrap] creando state.txt inicial (osmdbt-create-diff -s 1)..."
  "${RJ[@]}" /osmdbt/build/src/osmdbt-create-diff -c /osmdbt-config.yaml -s 1
fi
SEQ="$("${RJ[@]}" sh -c 'grep sequenceNumber= /mnt/data/state.txt | cut -d= -f2' | tr -d '\r')"
echo "[bootstrap] sequenceNumber=$SEQ"

# 2) Semilla del espejo OSMExpress (planet.osmx) si falta.
if "${AB[@]}" sh -c 'test -f /mnt/osmx/planet.osmx'; then
  echo "[bootstrap] /mnt/osmx/planet.osmx ya existe; omito la semilla osmx."
else
  echo "[bootstrap] volcando apidb -> PBF (osmosis)..."
  "${RJ[@]}" osmosis --read-apidb-current \
    "host=db" "database=$APIDB_NAME" "user=$APIDB_USER" "password=$APIDB_PASSWORD" \
    validateSchemaVersion=no --write-pbf file=/mnt/osmx/seed.osm.pbf
  echo "[bootstrap] osmx expand -> planet.osmx..."
  "${AB[@]}" osmx expand /mnt/osmx/seed.osm.pbf /mnt/osmx/planet.osmx
  "${AB[@]}" sh -c 'printf "<osmChange version=\"0.6\"></osmChange>" > /mnt/osmx/empty.osc'
  echo "[bootstrap] fijando seqnum del espejo = $SEQ..."
  "${AB[@]}" osmx update /mnt/osmx/planet.osmx /mnt/osmx/empty.osc "$SEQ" 2026-01-01T00:00:00Z --commit
fi

echo "[bootstrap] hecho. Los changesets NUEVOS generarán su .adiff (los previos a la semilla no)."
