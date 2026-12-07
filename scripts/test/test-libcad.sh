#!/usr/bin/env bash
# libcad held to cad's engine (packages/libcad): fixture models (packages/libcad/tools/fixtures) built by this
# checkout's engine in a folder of their own, with a server of their own, and each exported to STEP by it too; then
# every .xbf and STEP read three ways -- by the engine (bench/reference.py, and `cad export` to STEP, STL, 3MF and
# GLB), by the core's native build (tools/smoke.py) and by its WebAssembly module under Node (tools/dump.mjs) -- and
# compared (tools/compare.py): the native build to the engine byte for byte, exports too, and to itself where it opens
# each document with no file, from what the engine says of the same build and its parts given by key
# (tools/describe.py, tools/smoke.py --parts), byte for byte, exports too; the engine's again on
# two other BLAS kernels (which its own arithmetic does not reach), and the module to the native build within the parity
# bar, its structure and its STEP export byte for byte; a STEP's read by the module across the two
# builds' C maths libraries (compare.py --libm: a part's geometry moved a last bit counted, everything else held);
# the bars themselves held to the far fixture's mesh (compare.py --bars: a last bit apart passes; a node moved, every
# normal turned and a face turned over fail); the acceptance parity (tools/accept.py: every fixture, eight
# one-character variants of each STEP and an .xbf with bytes after its tree, read by the engine and the core: what the
# engine opens sane, the core opens the same, its parts, names, keys, boxes and volumes; and an .xbf of cad's earlier
# format, xbf/8, which both refuse in the same words). Last, damaged files (tools/mutate.mjs): seeded mutations of every fixture's .xbf and STEP, the fixtures
# made for the core under seeds 1 and 7 and cad's sample parts under seeds 3 and 11, each read by a fresh instance,
# where every outcome is opened, refused or trapped -- never an answer that is no JSON, a module past 320 MiB or a
# crashed thread -- and no more of the reads trap, or hang past 10 s, than the ceilings allow (MOST_*, SAMPLE_*); and
# drawings (tools/dxf_fixtures.py, written by ezdxf): each drawn by the module and by the package's library, the same
# bytes, then mutated as the documents are, none trapping or hanging (MOST_*_DXF); and mesh files
# (tools/mesh_fixtures.py), each converted to the other two kinds by the module and the native build, the same bytes;
# and each STEP written as an .xbf (cad_xbf) by the native build, the bytes `cad export FILE.step OUT.xbf` writes, and by
# the module (tools/xbfs.mjs), which the native build reads back to the same structure, its parts' keys aside; and
# the canonical form of a part's shape bytes, the module held to the vectors every build answers
# (tools/canonical.mjs: byte for byte, as the unit tests hold the native library). And
# the core as it ships, in cad's wheel: installed into a fresh environment, which answers a document there; the core's
# unit tests (tests/python/packages/libcad/) against the library it installed; and that library held to the native
# build as the module is, by the same bars. The module, the native build on the engine's kernel (tools/native.sh) and
# cad's wheel for this machine (scripts/release/wheel_contents.py build, the library inside) are built first
# (packages/libcad/README.md says how; CI's libcad job builds them). Without WHEEL, the module alone is held.
#
#   scripts/test/test-libcad.sh MODULE.wasm NATIVE.so [WHEEL]
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
cd "$REPO_ROOT"

if [ "$#" -ne 2 ] && [ "$#" -ne 3 ]; then
  echo "usage: scripts/test/test-libcad.sh MODULE.wasm NATIVE.so [WHEEL]" >&2
  exit 2
fi
absolute() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }
MODULE=$(absolute "$1") NATIVE=$(absolute "$2") WHEEL=
[ "$#" -eq 3 ] && WHEEL=$(absolute "$3")
CORE=packages/libcad
# The share of damaged reads that may trap, and that may hang, per format: ceilings over the rates reached on these
# fixtures and seeds (README.md, "Damaged files"). They detect a regression on this corpus; they are no bound on what
# any other file does. Each is contained to its instance; a STEP's traps are where the engine segfaults. A ceiling
# falls when the reader improves, and is measured again when the fixtures' bytes change: a mutation is placed by its
# file's length, so an .xbf of another length is another sample of damage under the same seeds.
# The .xbf ceilings were measured again when the build record every .xbf holds changed: the reader did not change,
# its sample did (the STEPs and the drawings hold no record, and read as before). An .xbf's length also moves, four
# bytes at a time, with the text its record holds: the Python's version and the release's. So an .xbf ceiling holds
# the most that the samples measured reached -- this release built on Python 3.13 and on 3.14, and the next release
# on 3.14 -- and two reads more: of 1680 reads 5, 8 and 6 trapped and 9, 10 and 4 hung.
# A hang's ceiling holds, besides, the reads that end in 3 to 9.5 s where this was measured, which a slower machine
# stops (three of the 1680, four of the sample parts' 720): a damaged part meshed until its memory budget refuses it,
# or exported. The count moves with the machine.
# The STEP traps' ceilings were measured again when a model that returns one part came to be written as one product,
# with no assembly holding it: the STEP of every fixture that is one part lost that product and its occurrence (1.5
# to 1.8 KB; eight of the thirteen, three of them here and five among the sample parts), so the same seeds damage
# other bytes. The reader did not change -- the same module traps 356 of 1680 and 196 of 720 on the earlier bytes
# again, each file, seed and kind of damage as it did -- and on the new ones 388 and 221 (25 of the 32 more, and 11 of
# the 25, where a number is changed); each ceiling adds two reads, as the .xbf ceilings do. The five fixtures whose
# bytes held read as before.
MOST_TRAPS_XBF=0.006 MOST_HANGS_XBF=0.009 MOST_TRAPS_STEP=0.2322 MOST_HANGS_STEP=0.002
# ... and for cad's sample parts under their seeds, which reach more (measured, of 720 reads each: .xbf 3, 3 and 2
# traps, under the ceiling it had, and 18, 19 and 12 hangs on those three samples; STEP 0.0014 hangs). Their STEP
# traps' ceiling was first measured again when `cad export` began writing a STEP's canonical text (a direction's -0.
# is 0.): every sample STEP's length moved, and the same reader went from 179 of 720 to 196.
SAMPLE_TRAPS_XBF=0.010 SAMPLE_HANGS_XBF=0.035 SAMPLE_TRAPS_STEP=0.3098 SAMPLE_HANGS_STEP=0.004
# ... and for the DXF fixtures (tools/dxf_fixtures.py), whose reader calls OCCT for its B-splines alone: none traps or
# hangs (measured: 2400 reads, 270 open, 2130 refused, 0 trapped, 0 hung).
MOST_TRAPS_DXF=0 MOST_HANGS_DXF=0
# cad's sample parts among the fixtures (tools/fixtures), mutated under their own seeds.
SAMPLES=(gusset_plate flywheel_disk keyed_shaft_hub pulley_wheel hinged_box_showcase radial_engine_cylinder)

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

echo "==> the module's, under Node"
node "$CORE/tools/dump.mjs" --wasm "$MODULE" --exports "$WORK/module" "${files[@]}"
node "$CORE/tools/dump.mjs" --wasm "$MODULE" --exports "$WORK/module-step" "${steps[@]}"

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
echo "==> the module against the native build"
"$PYTHON_BIN" "$CORE/tools/compare.py" "$WORK/native" "$WORK/module"
"$PYTHON_BIN" "$CORE/tools/compare.py" --libm "$WORK/native-step" "$WORK/module-step"
if [ -n "$WHEEL" ]; then
  echo "==> the package's library against the native build, by the module's bars"
  "$PYTHON_BIN" "$CORE/tools/compare.py" "$WORK/native" "$WORK/library"
  "$PYTHON_BIN" "$CORE/tools/compare.py" --libm "$WORK/native-step" "$WORK/library-step"
fi
echo "==> what the engine opens, the core opens: the fixtures and damaged variants; an earlier format both refuse"
"$PYTHON_BIN" "$CORE/tools/accept.py" --wasm "$MODULE" --variants 8 "${files[@]}" "${steps[@]}" \
  --refuse tests/python/packages/cad/engine/fixtures/xbf8_materials.xbf
echo "==> the parity bars, on a part far from the origin"
"$PYTHON_BIN" "$CORE/tools/compare.py" --bars "$WORK/native/far/parts/0/mesh.xbm"
echo "==> the canonical form of a part's shape bytes: the module answers every vector, byte for byte"
node "$CORE/tools/canonical.mjs" --wasm "$MODULE" tests/python/packages/libcad/fixtures/canonical.json
echo "==> damaged files: each read opened, refused, trapped or stopped, and no more of either than its ceiling"
# The fixtures made for the core, under seeds 1 and 7; cad's sample parts, under seeds 3 and 11 (half as many each).
own_x=() own_s=() samples_x=() samples_s=()
for file in "${files[@]}"; do
  if [[ " ${SAMPLES[*]} " == *" $(basename "$file" .xbf) "* ]]; then samples_x+=("$file") samples_s+=("${file%.xbf}.step")
  else own_x+=("$file") own_s+=("${file%.xbf}.step"); fi
done
mutate() {
  node "$CORE/tools/mutate.mjs" --wasm "$1" --format "$2" --count "$3" --seeds "$4" --most-traps "$5" --most-hangs "$6" "${@:7}"
}
mutate "$MODULE" xbf 120 1,7 "$MOST_TRAPS_XBF" "$MOST_HANGS_XBF" "${own_x[@]}"
mutate "$MODULE" xbf 60 3,11 "$SAMPLE_TRAPS_XBF" "$SAMPLE_HANGS_XBF" "${samples_x[@]}"
mutate "$MODULE" step 120 1,7 "$MOST_TRAPS_STEP" "$MOST_HANGS_STEP" "${own_s[@]}"
mutate "$MODULE" step 60 3,11 "$SAMPLE_TRAPS_STEP" "$SAMPLE_HANGS_STEP" "${samples_s[@]}"
echo "==> drawings: each DXF fixture drawn by the module and, where a wheel is given, by the package's library, the same"
"$PYTHON_BIN" "$CORE/tools/dxf_fixtures.py" "$WORK/dxf" >/dev/null
node "$CORE/tools/drawings.mjs" --wasm "$MODULE" --out "$WORK/drawings-module" "$WORK"/dxf/*.dxf
if [ -n "$WHEEL" ]; then
  mkdir -p "$WORK/drawings-library"
  env -u PYTHONPATH "$VENV_PYTHON" -I -c '
import pathlib, sys, cad._libcad
out = pathlib.Path(sys.argv[1])
for name in sys.argv[2:]:
    path = pathlib.Path(name)
    try:
        with cad._libcad.open(path.read_bytes(), format="dxf") as drawing:
            answer = drawing.drawing()
    except cad._libcad.Refused as error:
        answer = f"refused: {error}\n".encode()
    (out / f"{path.name}.json").write_bytes(answer)
' "$WORK/drawings-library" "$WORK"/dxf/*.dxf
  diff -r "$WORK/drawings-module" "$WORK/drawings-library"
fi
echo "==> damaged drawings: each read opened or refused, none trapped or hung"
mutate "$MODULE" dxf 120 1,7 "$MOST_TRAPS_DXF" "$MOST_HANGS_DXF" "$WORK"/dxf/*.dxf
echo "==> mesh files: each fixture converted to the other two kinds by the module and by the native build, the same bytes"
"$PYTHON_BIN" "$CORE/tools/mesh_fixtures.py" "$WORK/meshes" >/dev/null
node "$CORE/tools/meshes.mjs" --wasm "$MODULE" --out "$WORK/meshes-module" "$WORK"/meshes/*
mkdir -p "$WORK/meshes-native"
"$PYTHON_BIN" -I -c '
import ctypes, pathlib, sys
lib = ctypes.CDLL(sys.argv[1])
lib.cad_convert_mesh.restype = ctypes.c_void_p
lib.cad_convert_mesh.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                                ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
lib.cad_last_error.restype = ctypes.c_char_p
lib.cad_free.argtypes = [ctypes.c_void_p]
out = pathlib.Path(sys.argv[2])
for name in sys.argv[3:]:
    path = pathlib.Path(name)
    source = path.suffix[1:].lower()
    for to in ("stl", "3mf", "glb"):
        if to == source:
            continue
        data, said, size = path.read_bytes(), path.name.encode(), ctypes.c_uint32()
        at = lib.cad_convert_mesh(data, len(data), source.encode(), to.encode(), said, len(said), ctypes.byref(size))
        target = out / f"{path.name}.{to}"
        if not at:
            (out / f"{target.name}.refused").write_text(lib.cad_last_error().decode() + "\n")
            continue
        target.write_bytes(ctypes.string_at(at, size.value))
        lib.cad_free(at)
' "$NATIVE" "$WORK/meshes-native" "$WORK"/meshes/*
diff -r "$WORK/meshes-module" "$WORK/meshes-native"
echo "==> a STEP's .xbf: the native build's are cad export's bytes, the module's read back as the native build's reads"
RELEASE=$("$PYTHON_BIN" -c 'from cad._engine.previous import version; print(version())')
mkdir -p "$WORK/xbf-cad" "$WORK/xbf-native"
for file in "${steps[@]}"; do cad export "$file" "$WORK/xbf-cad/$(basename "${file%.*}").xbf"; done
node "$CORE/tools/xbfs.mjs" --wasm "$MODULE" --release "$RELEASE" --out "$WORK/xbf-module" "${steps[@]}"
"$PYTHON_BIN" -I -c '
import ctypes, json, pathlib, sys
sys.path.insert(0, sys.argv[1])
from compare import diff
lib = ctypes.CDLL(sys.argv[2])
u32p = ctypes.POINTER(ctypes.c_uint32)
for name in ("cad_open_step", "cad_open_xbf"):
    getattr(lib, name).argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32]
lib.cad_xbf.argtypes = [ctypes.c_int32, ctypes.c_char_p, ctypes.c_uint32, u32p]
lib.cad_structure.argtypes = [ctypes.c_int32, u32p]
lib.cad_xbf.restype = lib.cad_structure.restype = ctypes.c_void_p
lib.cad_last_error.restype = ctypes.c_char_p
lib.cad_free.argtypes = [ctypes.c_void_p]
lib.cad_close.argtypes = [ctypes.c_int32]
release, work = sys.argv[3].encode(), pathlib.Path(sys.argv[4])

def answer(at, size):
    if not at:
        raise SystemExit(lib.cad_last_error().decode())
    try:
        return ctypes.string_at(at, size.value)
    finally:
        lib.cad_free(at)

def opened(data, kind, stem):
    doc = getattr(lib, f"cad_open_{kind}")(data, len(data), stem.encode(), len(stem.encode()))
    if not doc:
        raise SystemExit(lib.cad_last_error().decode())
    return doc

def structure(data, stem):
    doc, size = opened(data, "xbf", stem), ctypes.c_uint32()
    try:
        found = json.loads(answer(lib.cad_structure(doc, ctypes.byref(size)), size))
    finally:
        lib.cad_close(doc)
    for prototype in found["prototypes"]:
        prototype.pop("key")  # the geometry key: a last bit the C maths libraries move moves it
    return found

for name in sys.argv[5:]:
    path = pathlib.Path(name)
    doc, size = opened(path.read_bytes(), "step", path.stem), ctypes.c_uint32()
    try:
        made = answer(lib.cad_xbf(doc, release, len(release), ctypes.byref(size)), size)
    finally:
        lib.cad_close(doc)
    (work / "xbf-native" / f"{path.stem}.xbf").write_bytes(made)
    module = (work / "xbf-module" / f"{path.stem}.xbf").read_bytes()
    found = diff(structure(made, path.stem), structure(module, path.stem), 1e-12, 1e-9, ordered=False)
    wrote = "the same bytes" if module == made else "other bytes"
    read = found or "the same"
    print(f"{path.stem}: the module wrote {wrote}, read back {read}")
    if found:
        raise SystemExit(1)
' "$CORE/tools" "$NATIVE" "$RELEASE" "$WORK" "${steps[@]}"
diff -r "$WORK/xbf-cad" "$WORK/xbf-native"
