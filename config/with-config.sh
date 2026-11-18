#!/bin/sh
# EDATOS-5941: entrypoint wrapper - with the Swarm bootstrap file, loads this service's config from the
# common metadata before exec'ing the command; without it (local Compose) just execs. See CLAUDE.md.
set -eu

bootstrap="${EDATOS_BOOTSTRAP_FILE:-/run/configs/captura-geo-bootstrap.env}"
if [ -f "$bootstrap" ]; then
  set -a
  . "$bootstrap"
  set +a
  resolved="$(cd /opt/edatos-config && "${EDATOS_CONFIG_PYTHON:-/opt/edatos-config/venv/bin/python}" \
    -m config.deploy_env --target="${EDATOS_CONFIG_TARGET:?EDATOS_CONFIG_TARGET not set in the image}")"
  eval "$resolved"
  unset resolved EDATOS_CONFIGURATION_DB_URL EDATOS_CONFIGURATION_DB_USERNAME EDATOS_CONFIGURATION_DB_PASSWORD
  echo "[with-config] ${EDATOS_CONFIG_TARGET}: configuration resolved from the common metadata" >&2
fi

exec "$@"
