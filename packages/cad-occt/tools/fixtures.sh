#!/usr/bin/env bash
# The checks' fixture models (tools/fixtures), built by this checkout's engine in a folder of their own, with a server
# of their own, each as an .xbf and exported by the engine to STEP: the documents CI's other platforms, which have no
# engine, read with the package's library (.github/workflows/cad-occt.yml).
# Usage: tools/fixtures.sh OUT_DIR [MODEL ...]     every model in tools/fixtures but the helpers (_*.py) by default
# OUT_DIR then holds MODEL.xbf and MODEL.step for each.
set -euo pipefail
OUT=$1
shift
HERE=$(cd "$(dirname "$0")/.." && pwd)
source "$HERE/../../scripts/test/common.sh"
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
MODELS=("$@")
if [ "${#MODELS[@]}" -eq 0 ]; then
  for script in "$HERE"/tools/fixtures/*.py; do
    case "$(basename "$script")" in _*) ;; *) MODELS+=("$(basename "$script" .py)") ;; esac
  done
fi

WORK=$(mktemp -d "${TMPDIR:-/tmp}/cad-occt-fixtures-XXXXXX")
export CAD_ENGINE_DIR="$WORK/cad/engine" CAD_STATE_DIR="$WORK/cad/state" CAD_CACHE_DIR="$WORK/cad/cache"
export CAD_UPDATE_CHECK=0 PYTHONPATH="$REPO_ROOT/${PACKAGE_SOURCES[0]}${PYTHONPATH:+:$PYTHONPATH}"
cad() { "$PYTHON_BIN" -m cad_server.cli "$@"; }
stop() {
  (cd "$WORK" && cad server stop >/dev/null 2>&1) || true
  rm -rf "$WORK"
}
trap stop EXIT

cp "$HERE"/tools/fixtures/*.py "$WORK/"
cd "$WORK"
cad server start
for model in "${MODELS[@]}"; do
  "$PYTHON_BIN" "$model.py"
  cad export "$model.xbf" "$model.step"
  cp "$model.xbf" "$model.step" "$OUT/"
done
ls -l "$OUT"
