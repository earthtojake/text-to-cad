#!/usr/bin/env bash
# The view core held to cad's engine (packages/viewcore): fixture models (packages/viewcore/tools/fixtures) built by
# this checkout's engine in a folder of their own, with a server of their own, and each exported to STEP by it too;
# then every .xbf and STEP read three ways -- by the engine (bench/reference.py, and `cad export` to STEP, STL, 3MF and
# GLB), by the core's native build (tools/smoke.py) and by its two WebAssembly modules under Node (tools/dump.mjs: the
# lean one reads the .xbf files, the step one both) -- and compared (tools/compare.py): the native build to the engine
# byte for byte, exports too, and each module to the native build within the parity bar, the step module's STEP export
# byte for byte; a STEP's read by the module across the two builds' C maths libraries (compare.py --libm: a part's
# geometry moved a last bit counted, everything else held); the bars themselves held to the far fixture's mesh
# (compare.py --bars: a last bit apart passes; a node moved, every normal turned and a face turned over fail); the
# acceptance parity (tools/accept.py: every fixture, cad's previous document format, eight one-character variants of
# each STEP and an .xbf with bytes after its tree, read by the engine and the core: what the engine opens sane, the
# core opens the same, its parts, names, keys, boxes and volumes). Last,
# damaged files (tools/mutate.mjs): seeded mutations of every fixture's .xbf (the lean module) and STEP (the step
# module) under two seeds, each read by a fresh instance, where every outcome is opened, refused or trapped -- never
# an answer that is no JSON, a module past 320 MiB or a crashed thread -- and no more of the reads trap, or hang past
# 10 s, than the rates reached (MOST_TRAPS_*, MOST_HANGS_*). The modules and the native library are built first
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
# The share of damaged reads that may trap, and of STEPs that may hang, per format: the rates reached, which may only
# fall (README.md, "Damaged files"). Each is contained to its instance; a STEP's traps are where the engine segfaults.
# A hang's ceiling holds two or three reads above the rate measured: a few damaged files the engine reads in 17 to 23 s
# finish near the 10 s bar, and the count moves with the machine.
MOST_TRAPS_XBF=0.004 MOST_HANGS_XBF=0.008 MOST_TRAPS_STEP=0.22 MOST_HANGS_STEP=0.002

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
files=() steps=()
for script in "$WORK"/models/*.py; do
  (cd "$WORK/models" && "$PYTHON_BIN" "$(basename "$script")")
  files+=("${script%.py}.xbf")
  cad export "${script%.py}.xbf" "${script%.py}.step"
  steps+=("${script%.py}.step")
done

echo "==> the engine's answers"
"$PYTHON_BIN" "$CORE/bench/reference.py" "$WORK/engine" "${files[@]}"
"$PYTHON_BIN" "$CORE/bench/reference.py" "$WORK/engine-step" "${steps[@]}"
for file in "${files[@]}" "${steps[@]}"; do
  answers="$WORK/engine/$(basename "${file%.*}")"
  [ "${file##*.}" = step ] && answers="$WORK/engine-step/$(basename "${file%.*}")"
  mkdir -p "$answers/exports"
  for format in step stl 3mf glb; do
    cad export "$file" "$answers/export.$format"
    mv "$answers/export.$format" "$answers/exports/${format/3mf/threemf}"
  done
done

echo "==> the native build's"
"$PYTHON_BIN" "$CORE/tools/smoke.py" --native "$NATIVE" --exports "$WORK/native" "${files[@]}"
"$PYTHON_BIN" "$CORE/tools/smoke.py" --native "$NATIVE" --exports "$WORK/native-step" "${steps[@]}"

echo "==> the modules', under Node"
node "$CORE/tools/dump.mjs" --wasm "$LEAN" --exports "$WORK/lean" "${files[@]}"
node "$CORE/tools/dump.mjs" --wasm "$STEP" --exports "$WORK/step" "${files[@]}"
node "$CORE/tools/dump.mjs" --wasm "$STEP" --exports "$WORK/step-step" "${steps[@]}"

echo "==> the native build against the engine, byte for byte"
"$PYTHON_BIN" "$CORE/tools/compare.py" --exact "$WORK/engine" "$WORK/native"
"$PYTHON_BIN" "$CORE/tools/compare.py" --exact "$WORK/engine-step" "$WORK/native-step"
echo "==> the lean module against the native build"
"$PYTHON_BIN" "$CORE/tools/compare.py" "$WORK/native" "$WORK/lean"
echo "==> the step module against the native build"
"$PYTHON_BIN" "$CORE/tools/compare.py" "$WORK/native" "$WORK/step"
"$PYTHON_BIN" "$CORE/tools/compare.py" --libm "$WORK/native-step" "$WORK/step-step"
echo "==> what the engine opens, the core opens: the fixtures, cad's previous document format, and damaged variants"
"$PYTHON_BIN" "$CORE/tools/accept.py" --lean "$LEAN" --step "$STEP" --variants 8 "${files[@]}" "${steps[@]}" \
  tests/python/packages/cad/engine/fixtures/xbf8_materials.xbf
echo "==> the parity bars, on a part far from the origin"
"$PYTHON_BIN" "$CORE/tools/compare.py" --bars "$WORK/native/far/parts/0/mesh.xbm"
echo "==> damaged files: each read opened, refused or trapped, and no more trapping than before"
node "$CORE/tools/mutate.mjs" --wasm "$LEAN" --format xbf --count 120 --seeds 1,7 --most-traps "$MOST_TRAPS_XBF" \
  --most-hangs "$MOST_HANGS_XBF" "${files[@]}"
node "$CORE/tools/mutate.mjs" --wasm "$STEP" --format step --count 120 --seeds 1,7 --most-traps "$MOST_TRAPS_STEP" \
  --most-hangs "$MOST_HANGS_STEP" "${steps[@]}"
