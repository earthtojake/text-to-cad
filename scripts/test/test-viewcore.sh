#!/usr/bin/env bash
# The view core held to cad's engine (packages/viewcore): fixture models (packages/viewcore/tools/fixtures) built by
# this checkout's engine in a folder of their own, with a server of their own, then read three ways -- by the engine
# (bench/reference.py, and `cad export` to STEP, STL, 3MF and GLB), by the core's native build (tools/smoke.py) and by
# its two WebAssembly modules under Node (tools/dump.mjs: the lean one and the step one) -- and compared
# (tools/compare.py): the native build to the engine byte for byte, exports too, and each module to the native build
# within the parity bar, the step module's STEP byte for byte. The modules and the native library are built first
# (packages/viewcore/README.md says how; CI's viewcore job builds them).
#
#   scripts/test/test-viewcore.sh LEAN.wasm STEP.wasm NATIVE.so
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
cd "$REPO_ROOT"

if [ "$#" -ne 3 ]; then
  echo "usage: scripts/test/test-viewcore.sh LEAN.wasm STEP.wasm NATIVE.so" >&2
  exit 2
fi
absolute() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }
LEAN=$(absolute "$1") STEP=$(absolute "$2") NATIVE=$(absolute "$3")
CORE=packages/viewcore

WORK=$(mktemp -d "${TMPDIR:-/tmp}/viewcore-parity-XXXXXX")
export CAD_ENGINE_DIR="$WORK/cad/engine" CAD_STATE_DIR="$WORK/cad/state" CAD_CACHE_DIR="$WORK/cad/cache"
export CAD_UPDATE_CHECK=0 PYTHONPATH="$REPO_ROOT/${PACKAGE_SOURCES[0]}${PYTHONPATH:+:$PYTHONPATH}"
cad() { "$PYTHON_BIN" -m cad_server.cli "$@"; }
stop() {
  cad server stop >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap stop EXIT

echo "==> fixtures, built by this checkout's engine"
mkdir -p "$WORK/models"
cp "$CORE"/tools/fixtures/*.py "$WORK/models/"
cad server start
files=()
for script in "$WORK"/models/*.py; do
  (cd "$WORK/models" && "$PYTHON_BIN" "$(basename "$script")")
  files+=("${script%.py}.xbf")
done

echo "==> the engine's answers"
"$PYTHON_BIN" "$CORE/bench/reference.py" "$WORK/engine" "${files[@]}"
for file in "${files[@]}"; do
  stem=$(basename "$file" .xbf)
  mkdir -p "$WORK/engine/$stem/exports"
  for format in step stl 3mf glb; do
    cad export "$file" "$WORK/engine/$stem/export.$format"
    mv "$WORK/engine/$stem/export.$format" "$WORK/engine/$stem/exports/${format/3mf/threemf}"
  done
done

echo "==> the native build's"
"$PYTHON_BIN" "$CORE/tools/smoke.py" --native "$NATIVE" --exports "$WORK/native" "${files[@]}"

echo "==> the modules', under Node"
node "$CORE/tools/dump.mjs" --wasm "$LEAN" --exports "$WORK/lean" "${files[@]}"
node "$CORE/tools/dump.mjs" --wasm "$STEP" --exports "$WORK/step" "${files[@]}"

echo "==> the native build against the engine, byte for byte"
"$PYTHON_BIN" "$CORE/tools/compare.py" --exact "$WORK/engine" "$WORK/native"
echo "==> the lean module against the native build"
"$PYTHON_BIN" "$CORE/tools/compare.py" "$WORK/native" "$WORK/lean"
echo "==> the step module against the native build"
"$PYTHON_BIN" "$CORE/tools/compare.py" "$WORK/native" "$WORK/step"
