#!/bin/sh
# Proof of concept only: copy the site's image folders into the Zola project.
# Zola refuses to process images outside its project directory (so symlinks
# don't work). The copies are git-ignored. At switch-over these folders move
# for real (git mv static static/static, git mv images static/images).
# Plain cp (not rsync) so it also runs in Netlify's build image.
set -eu
cd "$(dirname "$0")/../.."
rm -rf _zola/static/static _zola/static/images
cp -R static _zola/static/static
cp -R images _zola/static/images
