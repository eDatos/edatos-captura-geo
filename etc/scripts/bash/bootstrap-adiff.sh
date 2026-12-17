#!/usr/bin/env bash
# Semilla IDEMPOTENTE del pipeline de augmented diffs (osmdbt + osmx). Pasos de UNA vez por
# despliegue (rehacer tras 'down -v'). Requiere el stack custom-osm ya levantado (up.sh).
#
#   bash etc/scripts/bash/bootstrap-adiff.sh           # entorno local
#   bash etc/scripts/bash/bootstrap-adiff.sh prod      # otro entorno
set -euo pipefail
# EDATOS-5926: docker exec POR ETIQUETA de compose (no 'compose --env-file exec') y sin conversión de
# rutas MSYS, para que las rutas de contenedor (/osmdbt, /mnt/...) sobrevivan bajo Git Bash en Windows.
export MSYS_NO_PATHCONV=1
ENV_NAME="${1:-local}"

cid() { docker ps -q -f "label=com.docker.compose.project=custom-osm" -f "label=com.docker.compose.service=$1" | head -n1; }
DB="$(cid db)"; RJ="$(cid replication-job)"; AB="$(cid adiff-builder)"
[ -n "$DB" ] && [ -n "$RJ" ] && [ -n "$AB" ] || { echo "ERROR: el stack custom-osm no está levantado (bash etc/scripts/bash/up.sh $ENV_NAME)."; exit 1; }

# Credenciales de la apidb desde el propio contenedor db (fuente de verdad del stack en marcha).
APIDB_NAME="$(docker exec "$DB" printenv POSTGRES_DB)"
APIDB_USER="$(docker exec "$DB" printenv POSTGRES_USER)"
APIDB_PASSWORD="$(docker exec "$DB" printenv POSTGRES_PASSWORD)"

# 1) Feed por minuto (osmdbt): crear state.txt inicial si falta.
if docker exec "$RJ" sh -c 'test -f /mnt/data/state.txt'; then
  echo "[bootstrap] /mnt/data/state.txt ya existe; omito osmdbt-create-diff."
else
  echo "[bootstrap] creando state.txt inicial (osmdbt-create-diff -s 1)..."
  docker exec "$RJ" /osmdbt/build/src/osmdbt-create-diff -c /osmdbt-config.yaml -s 1
  # EDATOS-5926: sin logs pendientes (apidb VACÍA) osmdbt sale con 0 sin escribir state.txt; lo inicializamos
  # a seq 1 para que el pipeline arranque y la PRIMERA edición (seq 2) ya genere su adiff.
  if ! docker exec "$RJ" sh -c 'test -f /mnt/data/state.txt'; then
    echo "[bootstrap] sin cambios pendientes (apidb vacía): escribo state.txt inicial (seq 1)."
    docker exec "$RJ" sh -c 'printf "sequenceNumber=1\ntimestamp=%s\n" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > /mnt/data/state.txt'
  fi
fi
SEQ="$(docker exec "$RJ" sh -c 'grep sequenceNumber= /mnt/data/state.txt | cut -d= -f2' | tr -d '\r')"
echo "[bootstrap] sequenceNumber=$SEQ"

# 2) Espejo OSMExpress (planet.osmx) si falta.
if docker exec "$AB" sh -c 'test -f /mnt/osmx/planet.osmx'; then
  echo "[bootstrap] /mnt/osmx/planet.osmx ya existe; omito la semilla osmx."
else
  echo "[bootstrap] volcando apidb -> PBF (osmosis)..."
  docker exec "$RJ" osmosis --read-apidb-current \
    "host=db" "database=$APIDB_NAME" "user=$APIDB_USER" "password=$APIDB_PASSWORD" \
    validateSchemaVersion=no --write-pbf file=/mnt/osmx/seed.osm.pbf
  echo "[bootstrap] osmx expand -> planet.osmx..."
  docker exec "$AB" osmx expand /mnt/osmx/seed.osm.pbf /mnt/osmx/planet.osmx
  docker exec "$AB" sh -c 'printf "<osmChange version=\"0.6\"></osmChange>" > /mnt/osmx/empty.osc'
  echo "[bootstrap] fijando seqnum del espejo = $SEQ..."
  docker exec "$AB" osmx update /mnt/osmx/planet.osmx /mnt/osmx/empty.osc "$SEQ" 2026-01-01T00:00:00Z --commit
fi

# EDATOS-5926: adiff-builder cachea el estado del seed al arrancar; reiniciarlo para que lo recoja.
echo "[bootstrap] reiniciando adiff-builder..."
docker restart "$AB" >/dev/null

echo "[bootstrap] hecho. Los changesets NUEVOS generarán su .adiff (los previos a la semilla no)."
