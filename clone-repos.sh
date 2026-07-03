#!/usr/bin/env bash
# Clonado de los forks ISTAC desde el GitLab interno (grupo istac/e-capturaGeo).
# Cada repo: origin = fork GitLab, upstream = repo oficial de GitHub.
# Rama clonada = rama de trabajo: EDATOS-5784-Montaje_inicial_OSM donde existe (lleva nuestros
# cambios propios), develop en el resto (= commit base del estudio).
# Requiere credenciales del GitLab interno. Uso: ./clone-repos.sh [directorio-destino]
set -euo pipefail
DEST="${1:-.}"
mkdir -p "$DEST" && cd "$DEST"
GITLAB="https://git.arte-consultores.com/istac/e-capturaGeo"
EDATOS="EDATOS-5784-Montaje_inicial_OSM"

clone_fork () { # repo  branch  upstream-url
  local repo="$1" branch="$2" upstream="$3"
  git clone -b "$branch" "$GITLAB/$repo.git" "$repo"
  git -C "$repo" remote add upstream "$upstream"
}

clone_fork openstreetmap-website develop   https://github.com/openstreetmap/openstreetmap-website.git
clone_fork iD                    develop   https://github.com/openstreetmap/iD.git
clone_fork osmcha-django         "$EDATOS" https://github.com/OSMCha/osmcha-django.git
clone_fork osmcha-frontend       develop   https://github.com/OSMCha/osmcha-frontend.git
clone_fork osmcha                develop   https://github.com/OSMCha/osmcha.git
clone_fork osmx-adiff-builder    "$EDATOS" https://github.com/OSMCha/osmx-adiff-builder.git
clone_fork osm-seed              "$EDATOS" https://github.com/developmentseed/osm-seed.git
clone_fork openstreetmap-cgimap  develop   https://github.com/zerebubuth/openstreetmap-cgimap.git

# openstreetmap-cgimap ships no .gitattributes; on Windows it would otherwise inherit the global
# core.autocrlf and check out CRLF (web/cgimap build directly from this working tree, see CLAUDE.md).
git -C openstreetmap-cgimap config core.autocrlf false

echo "Hecho. Forks clonados (origin=GitLab, upstream=GitHub)."
