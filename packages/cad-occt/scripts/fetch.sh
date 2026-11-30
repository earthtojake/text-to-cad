#!/usr/bin/env bash
# Clone a source the builds take, at the commit scripts/occt-config.sh pins: OCCT at the tag VERSION names, zlib at
# the tag of Emscripten's zlib port. Refuses, in one line, a clone whose commit is another (a tag moved upstream).
# Usage: fetch.sh occt|zlib DIR      (DIR already a checkout: only checked)
set -euo pipefail
WHAT=$1 DIR=$2
HERE=$(cd "$(dirname "$0")/.." && pwd)
source "$HERE/scripts/occt-config.sh"
case "$WHAT" in
  occt) URL=https://github.com/Open-Cascade-SAS/OCCT.git TAG=$("$HERE/scripts/version.sh" --tag) COMMIT=$OCCT_COMMIT ;;
  zlib) URL=https://github.com/madler/zlib.git TAG=$ZLIB_TAG COMMIT=$ZLIB_COMMIT ;;
  *) echo "fetch.sh: no source $WHAT (occt, zlib)" >&2; exit 2 ;;
esac
[ -d "$DIR" ] || git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$TAG" "$URL" "$DIR"
check_commit "$WHAT $TAG" "$DIR" "$COMMIT"
