# EDATOS-5926: runs the common-metadata client. resolve-config.sh mounts the repo read-only at
# /app, so the code is not copied in. Versions pinned to ipc-calculator's, for interoperability.
FROM python:3.12-slim

RUN pip install --no-cache-dir \
      psycopg2-binary==2.9.10 \
      cryptography==46.0.3

WORKDIR /app
