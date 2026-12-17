# EDATOS-5926: runs the common-metadata client, copied in from the named contexts edatoscfg/edatoslib
# (as in the Swarm images). Versions pinned to ipc-calculator's, for interoperability.
FROM python:3.12-slim

RUN pip install --no-cache-dir \
      psycopg2-binary==2.9.10 \
      cryptography==46.0.3

WORKDIR /app
COPY --from=edatoscfg __init__.py deploy_env.py config/
COPY --from=edatoslib *.py edatos_config/
