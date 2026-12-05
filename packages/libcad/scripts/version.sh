#!/usr/bin/env bash
# The OCCT release the core builds on. VERSION holds it (8.0.1), and nothing else: the core is no distribution of its
# own (cad's wheel carries it), so it has no version but cad's. Bumping OCCT is bumping that one value (and
# OCCT_COMMIT beside it, scripts/occt-config.sh); every build script and CI job reads it here, and OCCT's builds are
# cached by its tag.
# Usage: version.sh             OCCT's release (8.0.1)
#        version.sh --occt      the same
#        version.sh --tag       OCCT's tag in its repository (V8_0_1)
#        version.sh --check DIR refuse, in one line, an OCCT source or install (DIR/include/opencascade) of another
#                               release than VERSION names
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
OCCT=$(tr -d '[:space:]' <"$HERE/VERSION")
case "${1:-}" in
  ""|--occt) echo "$OCCT" ;;
  --tag) echo "V${OCCT//./_}" ;;
  --check)
    DIR=$2
    if [ -f "$DIR/adm/cmake/version.cmake" ]; then
      found=$(sed -nE 's/^set \(OCC_VERSION_(MAJOR|MINOR|MAINTENANCE) *([0-9]*) *\)/\2/p' "$DIR/adm/cmake/version.cmake" | paste -sd. -)
    elif [ -f "$DIR/include/opencascade/Standard_Version.hxx" ]; then
      found=$(sed -n 's/^#define OCC_VERSION_COMPLETE "\(.*\)"/\1/p' "$DIR/include/opencascade/Standard_Version.hxx")
    else
      echo "version.sh: $DIR is no OCCT source or install" >&2; exit 1
    fi
    if [ "$found" != "$OCCT" ]; then
      echo "version.sh: $DIR is OCCT $found, and VERSION names $OCCT" >&2; exit 1
    fi ;;
  *) echo "version.sh: no option $1 (--occt, --tag, --check DIR)" >&2; exit 2 ;;
esac
