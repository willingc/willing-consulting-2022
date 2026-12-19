#!/bin/sh
# Proof of concept only: copy the site's image folders into the Zola project.
# Zola refuses to process images outside its project directory (so symlinks
# don't work). The copies are git-ignored. At switch-over these folders move
# for real (git mv static static/static, git mv images static/images).
set -e
cd "$(dirname "$0")/../.."
rsync -a --delete static/ _zola/static/static/
rsync -a --delete images/ _zola/static/images/
