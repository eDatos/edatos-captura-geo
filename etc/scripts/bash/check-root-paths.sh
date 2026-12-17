#!/usr/bin/env bash
# EDATOS-5941: fails if openstreetmap-website's JS gains a root-relative path that ignores the deployment
# prefix (run after every upstream sync). See CLAUDE.md, "Deployment (Swarm)", path prefix.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
JS="$ROOT/openstreetmap-website/app/assets/javascripts"

# Accepted: prefixed already, handed to something that prefixes (router, loadSidebarContent), comments,
# the router's own route table and docs, external hosts and path fragments appended to a prefixed base.
allowed=(
  'OSM\.(path|unprefix)\('
  'OSM\.router\.(route|replace|click)\('
  'OSM\.loadSidebarContent\('
  'routeWithLatLon\('
  '^[^:]+:[0-9]+:\s*(//|\*)'
  '^[^:]+:[0-9]+:\s*"/[^"]*": OSM\.'
  '^router\.js:'
  'https?://|remoteEditHost|req_path|styles/'
  'url \+= "/|"/" \+ (apiType|object\.version)|mapParams\.object\.type \+ "/"'
  'const search = params\.get\("query"\)'
)

hits="$(cd "$JS" && grep -rnE "[\"'\`]/[A-Za-z0-9_?]" --include=*.js --include=*.erb . | sed 's|^\./||' | grep -v '^i18n/' || true)"
for pattern in "${allowed[@]}"; do
  hits="$(printf '%s\n' "$hits" | grep -vE "$pattern" || true)"
done

if [ -n "$hits" ]; then
  echo "Root-relative paths without OSM.path():" >&2
  printf '%s\n' "$hits" >&2
  exit 1
fi
echo "OK: no unprefixed root-relative paths in app/assets/javascripts"
