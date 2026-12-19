#!/bin/sh
# Netlify Deploy Preview build for the Zola proof of concept
# (see [context.deploy-preview] in netlify.toml). Production still builds
# the Quarto site.
#
# Zola itself is installed by Netlify's build image from ZOLA_VERSION.
set -eu
cd "$(dirname "$0")/../.."

zola --version
_zola/scripts/sync_images.sh

# Image and page URLs must point at this deploy, not production.
BASE_URL="${DEPLOY_PRIME_URL:-${DEPLOY_URL:-https://www.willingconsulting.com}}"
(cd _zola && zola build --base-url "$BASE_URL")

# Search index (Pagefind) for /search/.
npx --yes pagefind@1.6.0 --site _zola/public

# Same response headers (CSP, caching) as production, plus
# 'wasm-unsafe-eval' in script-src, which Pagefind's WebAssembly search
# needs. (At switch-over this goes into _headers itself.)
sed "s/script-src 'self'/script-src 'self' 'wasm-unsafe-eval'/" _headers > _zola/public/_headers
grep -q "wasm-unsafe-eval" _zola/public/_headers
echo "Built Zola preview for $BASE_URL"
