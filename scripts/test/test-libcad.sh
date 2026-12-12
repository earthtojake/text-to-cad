#!/usr/bin/env bash
# libcad held to cad's engine (packages/libcad): fixture models (packages/libcad/tools/fixtures) built by this
# checkout's engine in a folder of their own, with a server of their own, and each exported to STEP by it too; then
# every .xbf and STEP read two ways -- by the engine (bench/reference.py, and `cad export` to STEP, STL, 3MF and GLB)
# and by the core's native build (tools/smoke.py) -- and compared (tools/compare.py): the native build to the engine
# byte for byte, exports too, and to itself where it opens each document with no file, from what the engine says of
# the same build and its parts given by key (tools/describe.py, tools/smoke.py --parts), byte for byte, exports too;
# the engine's again on two other BLAS kernels (which its own arithmetic does not reach); the bars themselves held to
# the far fixture's mesh (compare.py --bars: a last bit apart passes; a node moved, every normal turned and a face
# turned over fail); the acceptance parity (tools/accept.py: every fixture, eight one-character variants of each STEP
# and an .xbf with bytes after its tree, read by the engine and the native build: what the engine opens sane, the core
# opens the same, its parts, names, keys, boxes and volumes; and an .xbf of cad's earlier format, xbf/8, which both
# refuse in the same words); and each STEP written as an .xbf (cad_xbf) by the native build, the bytes `cad export
# FILE.step OUT.xbf` writes. And the core as it ships, in cad's wheel: installed into a fresh environment, which
# answers a document there; the core's unit tests (tests/python/packages/libcad/) against the library it installed;
# and that library held to the native build by the parity bars. The native build on the engine's kernel
# (tools/native.sh) and cad's wheel for this machine (scripts/release/wheel_contents.py build, the library inside) are
# built first (packages/libcad/README.md says how; CI's libcad job builds them). Without WHEEL, the native build alone
# is held.
#
#   scripts/test/test-libcad.sh NATIVE.so [WHEEL]
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
cd "$REPO_ROOT"

if [ "$#" -ne 1 ] && [ "$#" -ne 2 ]; then
  echo "usage: scripts/test/test-libcad.sh NATIVE.so [WHEEL]" >&2
  exit 2
fi
absolute() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }
NATIVE=$(absolute "$1") WHEEL=
[ "$#" -eq 2 ] && WHEEL=$(absolute "$2")
CORE=packages/libcad

WORK=$(mktemp -d "${TMPDIR:-/tmp}/libcad-parity-XXXXXX")
export CAD_RUNTIME_DIR="$WORK/cad/runtime" CAD_STATE_DIR="$WORK/cad/state" CAD_CACHE_DIR="$WORK/cad/cache"
export CAD_UPDATE_CHECK=0 PYTHONPATH="$REPO_ROOT/${PACKAGE_SOURCES[0]}${PYTHONPATH:+:$PYTHONPATH}"
cad() { "$PYTHON_BIN" -m cad._cli "$@"; }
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
  case "$(basename "$script")" in _*) continue ;; esac  # a helper the fixtures import, no model of its own
  (cd "$WORK/models" && "$PYTHON_BIN" "$(basename "$script")")
  files+=("${script%.py}.xbf")
  cad export "${script%.py}.xbf" "${script%.py}.step"
  steps+=("${script%.py}.step")
done

if [ -n "$WHEEL" ]; then
  echo "==> cad's wheel, installed into a fresh environment"
  "$PYTHON_BIN" -m venv "$WORK/venv"
  VENV_PYTHON="$WORK/venv/bin/python"
  [ -x "$VENV_PYTHON" ] || VENV_PYTHON="$WORK/venv/Scripts/python.exe"
  # Without its dependencies: the core's loader and what it loads import none of them.
  env -u PYTHONPATH "$VENV_PYTHON" -m pip install --quiet --no-index --no-deps --disable-pip-version-check "$WHEEL"
  (cd "$WORK" && env -u PYTHONPATH "$VENV_PYTHON" -I -c '
import json, sys, cad._libcad
with cad._libcad.open(open(sys.argv[1], "rb").read()) as doc:
    parts = len(json.loads(doc.structure())["prototypes"])
print(f"libcad (OCCT {cad._libcad.occt_version()}) answers {sys.argv[1]}: {parts} parts")
' "${files[0]}")
  LIBRARY=$(env -u PYTHONPATH "$VENV_PYTHON" -I -c 'import cad._libcad; print(cad._libcad.library())')
  INSTALLED=$(env -u PYTHONPATH "$VENV_PYTHON" -I -c 'import cad._libcad, pathlib; print(pathlib.Path(cad._libcad.__file__).parent)')
  echo "==> libcad's unit tests, on the library cad's wheel installed"
  # This checkout's cad with the installed cad/_libcad/ in place of its own: the loader and the files beside it.
  OVERLAY="$WORK/installed"
  mkdir -p "$OVERLAY/cad"
  for entry in "$REPO_ROOT/${PACKAGE_SOURCES[0]}"/*; do [ "$(basename "$entry")" = cad ] || ln -s "$entry" "$OVERLAY/"; done
  for entry in "$REPO_ROOT/${PACKAGE_SOURCES[0]}"/cad/*; do
    [ "$(basename "$entry")" = _libcad ] || ln -s "$entry" "$OVERLAY/cad/"
  done
  cp -R "$INSTALLED" "$OVERLAY/cad/_libcad"
  PYTHONPATH="$OVERLAY:$PYTHONPATH" "$PYTHON_BIN" -m unittest -v tests/python/packages/libcad/test_libcad.py \
    tests/python/packages/libcad/test_canonical_documents.py
fi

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

echo "==> the native build's again, each document opened from its build's description and parts, with no file"
# Every fixture the engine builds: occt_plain's .xbf is plain OCCT's, the document of no build.
built=() scripts=() names=()
for file in "${files[@]}"; do
  name=$(basename "$file" .xbf)
  [ "$name" = occt_plain ] && continue
  built+=("$file") scripts+=("${file%.xbf}.py") names+=("$name")
done
"$PYTHON_BIN" "$CORE/tools/describe.py" "$WORK/described" "${scripts[@]}"
"$PYTHON_BIN" "$CORE/tools/smoke.py" --native "$NATIVE" --exports --parts "$WORK/described" "$WORK/native-parts" "${built[@]}"
echo "==> a document of parts against the one read from its .xbf, byte for byte, exports too"
"$PYTHON_BIN" "$CORE/tools/compare.py" --exact "$WORK/native" "$WORK/native-parts" "${names[@]}"

if [ -n "$WHEEL" ]; then
  echo "==> the package's library's"
  "$PYTHON_BIN" "$CORE/tools/smoke.py" --native "$LIBRARY" --exports "$WORK/library" "${files[@]}"
  "$PYTHON_BIN" "$CORE/tools/smoke.py" --native "$LIBRARY" --exports "$WORK/library-step" "${steps[@]}"
fi

echo "==> the native build against the engine, byte for byte"
"$PYTHON_BIN" "$CORE/tools/compare.py" --exact "$WORK/engine" "$WORK/native"
"$PYTHON_BIN" "$CORE/tools/compare.py" --exact "$WORK/engine-step" "$WORK/native-step"
# The engine's answers are its own arithmetic, never its BLAS kernel's (cad/_engine/arithmetic.py), so they are the same
# bytes again on others than the runner's CPU picks: OpenBLAS's AVX2 one (Haswell: its sums and LAPACK in another order
# than AVX-512's) and its SSE3 one (Prescott: no fused multiply-add at all). Each one's exports in one process, the
# kernel loaded once.
for kernel in Haswell Prescott; do
  echo "==> the engine's answers again on another BLAS kernel (OPENBLAS_CORETYPE=$kernel), byte for byte"
  other="$WORK/engine-$kernel"
  OPENBLAS_CORETYPE=$kernel "$PYTHON_BIN" "$CORE/bench/reference.py" "$other" "${files[@]}"
  OPENBLAS_CORETYPE=$kernel "$PYTHON_BIN" "$CORE/bench/reference.py" "$other-step" "${steps[@]}"
  OPENBLAS_CORETYPE=$kernel "$PYTHON_BIN" -c '
import pathlib, sys
from cad._engine.api import export
for name in sys.argv[2:]:
    path = pathlib.Path(name)
    out = pathlib.Path(sys.argv[1] + ("-step" if path.suffix == ".step" else "")) / path.stem
    (out / "exports").mkdir(parents=True, exist_ok=True)
    for suffix, kind in (("step", "step"), ("stl", "stl"), ("3mf", "threemf"), ("glb", "glb")):
        export(str(path), str(out / f"export.{suffix}"), daemon=False, log=lambda line: None)
        (out / f"export.{suffix}").replace(out / "exports" / kind)
' "$other" "${files[@]}" "${steps[@]}"
  "$PYTHON_BIN" "$CORE/tools/compare.py" --exact "$other" "$WORK/native"
  "$PYTHON_BIN" "$CORE/tools/compare.py" --exact "$other-step" "$WORK/native-step"
done
if [ -n "$WHEEL" ]; then
  echo "==> the package's library against the native build, by the parity bars"
  "$PYTHON_BIN" "$CORE/tools/compare.py" "$WORK/native" "$WORK/library"
  "$PYTHON_BIN" "$CORE/tools/compare.py" --libm "$WORK/native-step" "$WORK/library-step"
fi
echo "==> what the engine opens, the core opens: the fixtures and damaged variants; an earlier format both refuse"
"$PYTHON_BIN" "$CORE/tools/accept.py" --library "$NATIVE" --variants 8 "${files[@]}" "${steps[@]}" \
  --refuse tests/python/packages/cad/engine/fixtures/xbf8_materials.xbf
echo "==> the parity bars, on a part far from the origin"
"$PYTHON_BIN" "$CORE/tools/compare.py" --bars "$WORK/native/far/parts/0/mesh.xbm"
echo "==> a STEP's .xbf: the native build's are cad export's bytes"
RELEASE=$("$PYTHON_BIN" -c 'from cad._engine.previous import version; print(version())')
mkdir -p "$WORK/xbf-cad" "$WORK/xbf-native"
for file in "${steps[@]}"; do cad export "$file" "$WORK/xbf-cad/$(basename "${file%.*}").xbf"; done
"$PYTHON_BIN" -I -c '
import ctypes, pathlib, sys
lib = ctypes.CDLL(sys.argv[1])
u32p = ctypes.POINTER(ctypes.c_uint32)
lib.cad_open_step.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32]
lib.cad_xbf.argtypes = [ctypes.c_int32, ctypes.c_char_p, ctypes.c_uint32, u32p]
lib.cad_xbf.restype = ctypes.c_void_p
lib.cad_last_error.restype = ctypes.c_char_p
lib.cad_free.argtypes = [ctypes.c_void_p]
lib.cad_close.argtypes = [ctypes.c_int32]
release, out = sys.argv[2].encode(), pathlib.Path(sys.argv[3])
for name in sys.argv[4:]:
    path = pathlib.Path(name)
    data, stem = path.read_bytes(), path.stem.encode()
    doc = lib.cad_open_step(data, len(data), stem, len(stem))
    if not doc:
        raise SystemExit(lib.cad_last_error().decode())
    size = ctypes.c_uint32()
    try:
        at = lib.cad_xbf(doc, release, len(release), ctypes.byref(size))
        if not at:
            raise SystemExit(lib.cad_last_error().decode())
        (out / f"{path.stem}.xbf").write_bytes(ctypes.string_at(at, size.value))
        lib.cad_free(at)
    finally:
        lib.cad_close(doc)
' "$NATIVE" "$RELEASE" "$WORK/xbf-native" "${steps[@]}"
diff -r "$WORK/xbf-cad" "$WORK/xbf-native"
