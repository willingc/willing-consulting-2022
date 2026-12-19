#!/bin/sh
# Netlify build (production and Deploy Previews; see netlify.toml).
# Zola itself is installed by Netlify's build image from ZOLA_VERSION.
set -eu
cd "$(dirname "$0")/.."

zola --version

# Image and page URLs must point at this deploy: production on main,
# the preview's own URL for Deploy Previews.
if [ "${CONTEXT:-}" = "production" ]; then
  BASE_URL="https://www.willingconsulting.com"
else
  BASE_URL="${DEPLOY_PRIME_URL:-https://www.willingconsulting.com}"
fi
zola build --base-url "$BASE_URL"

# Search index (Pagefind) for /search/.
npx --yes pagefind@1.6.0 --site public

echo "Built site for $BASE_URL"
