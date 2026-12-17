#!/usr/bin/env bash
# Configura los 8 clones de submódulo tras clonar el meta-repo: remoto `upstream` = repo oficial de
# GitHub (el clonado solo crea `origin`) y el core.autocrlf de cgimap. Idempotente. Ver CLAUDE.md.
set -euo pipefail
cd "$(cd "$(dirname "$0")/../../.." && pwd)"

# EDATOS-5926: no toca el checkout de los submódulos a propósito: 'submodule update' los re-detacha
# al commit fijado, así que este script se puede relanzar a mitad de un evolutivo sin perder nada.
if git submodule status | grep -q '^-'; then
  echo "Hay submódulos sin inicializar. Ejecuta: git submodule update --init --recursive" >&2
  exit 1
fi

set_upstream () { # modulo  url
  local m="$1" url="$2"
  if git -C "$m" remote get-url upstream >/dev/null 2>&1; then
    git -C "$m" remote set-url upstream "$url"
  else
    git -C "$m" remote add upstream "$url"
  fi
  echo "  $m: upstream = $url"
}

set_upstream openstreetmap-website https://github.com/openstreetmap/openstreetmap-website.git
set_upstream iD                    https://github.com/openstreetmap/iD.git
set_upstream osmcha-django         https://github.com/OSMCha/osmcha-django.git
set_upstream osmcha-frontend       https://github.com/OSMCha/osmcha-frontend.git
set_upstream osmcha                https://github.com/OSMCha/osmcha.git
set_upstream osmx-adiff-builder    https://github.com/OSMCha/osmx-adiff-builder.git
set_upstream osm-seed              https://github.com/developmentseed/osm-seed.git
set_upstream openstreetmap-cgimap  https://github.com/zerebubuth/openstreetmap-cgimap.git

# openstreetmap-cgimap ships no .gitattributes; on Windows it would otherwise inherit the global
# core.autocrlf and check out CRLF (web/cgimap build directly from this working tree, see CLAUDE.md).
git -C openstreetmap-cgimap config core.autocrlf false

echo "Hecho. Los 8 submódulos tienen 'origin' = fork GitLab y 'upstream' = GitHub oficial."
