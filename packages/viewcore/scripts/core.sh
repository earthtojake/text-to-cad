#!/usr/bin/env bash
# Compile the view core and link it with OCCT's static libraries into its two modules (prototype recipe).
# Usage: core.sh EMSDK_DIR OCCT_INSTALL_DIR [BUILD [DEFINE...]]
#   EMSDK_DIR         an activated emsdk (the prototype used Emscripten 7.0.1)
#   OCCT_INSTALL_DIR  what scripts/occt.sh installed (include/opencascade, lib/libTK*.a)
#   BUILD             lean (dist/viewcore.wasm: an .xbf read, everything the page shows, STL, 3MF and GLB; no STEP
#                     toolkit), step (dist/viewcore-step.wasm: lean's and a STEP opened and written), or all (the
#                     default: both). VC_NAME=NAME names the module dist/NAME.wasm instead (tools/variants.sh).
#   DEFINE...         measurement builds only (src/profile.hpp): -DVC_PROFILE, which also exports vc_profile, and the
#                     variants' switches (-DVC_SHARED_PART, -DVC_NO_CHECK, ...). None is in the default build.
# The flags are OCCT's own (occt.sh): wasm exceptions in the legacy encoding (Emscripten 7's LLVM compiles OCCT with
# them; it crashes asked for exnref), which every browser that runs WebAssembly exceptions loads, the same defines
# (no signal conversion), no threads, no SIMD. The linked module is a standalone reactor, PURE_WASI so that it imports
# WASI alone (src/wasi_only.cpp answers the few non-WASI calls OCCT's linked code names), exporting every vc_*
# function of its build and its memory; Binaryen then optimizes it, given the module's features by name (README.md,
# "In the page", says which browsers they ask for): with -all it would also write proposals' encodings that engines
# do not parse. zlib (the 3MF's deflate) is Emscripten's port, which Emscripten downloads; where it cannot,
# ZLIB_SRC=DIR names a checkout of github.com/madler/zlib (the port's tag, v1.4 for Emscripten 7.0.1), whose sources
# are compiled here instead.
set -euo pipefail
EMSDK_DIR=$1 OCCT=$2 BUILD=${3:-all}
DEFINES=("${@:4}")
HERE=$(cd "$(dirname "$0")/.." && pwd)
case "$BUILD" in
  all)
    "$0" "$EMSDK_DIR" "$OCCT" lean ${DEFINES[@]+"${DEFINES[@]}"}
    exec "$0" "$EMSDK_DIR" "$OCCT" step ${DEFINES[@]+"${DEFINES[@]}"} ;;
  lean) NAME=${VC_NAME:-viewcore} ;;
  step) NAME=${VC_NAME:-viewcore-step}; DEFINES+=(-DVC_STEP) ;;
  *) echo "core.sh: BUILD is lean, step or all, not $BUILD" >&2; exit 2 ;;
esac
source "$EMSDK_DIR/emsdk_env.sh" >/dev/null 2>&1
OUT="$HERE/dist"
OBJ="$OUT/obj-$NAME"
mkdir -p "$OBJ"
rm -f "$OBJ"/*.o

ZLIB=(-sUSE_ZLIB=1)
if [ -n "${ZLIB_SRC:-}" ]; then
  ZLIB=(-I"$ZLIB_SRC")
  mkdir -p "$OBJ/zlib"
  for source in adler32 crc32 deflate trees zutil; do
    emcc -O2 -c "$ZLIB_SRC/$source.c" -o "$OBJ/zlib/$source.o"
  done
fi
CXXFLAGS=(-std=c++17 -O2 -ffp-contract=off -fwasm-exceptions -include mutex -DOCCT_NO_PLUGINS -DVC_ALLOCATION_LIMIT "${ZLIB[@]}"
          -I"$OCCT/include/opencascade" -Wall -Wno-deprecated-declarations ${DEFINES[@]+"${DEFINES[@]}"})
pids=()
# The STEP sources (src/step*.cpp) are the step build's alone.
SOURCES=("$HERE"/src/*.cpp)
[ "$BUILD" = lean ] && SOURCES=($(ls "$HERE"/src/*.cpp | grep -v '/step[^/]*\.cpp$'))
for source in "${SOURCES[@]}"; do
  em++ "${CXXFLAGS[@]}" -c "$source" -o "$OBJ/$(basename "$source" .cpp).o" & pids+=($!)
done
for pid in "${pids[@]}"; do wait "$pid"; done

# The ABI's functions (include/viewcore.h): a declaration marked /* step */ is the step build's alone.
DECLARED=$(cat "$HERE/include/viewcore.h")
[ "$BUILD" = lean ] && DECLARED=$(grep -v '/\* step \*/' "$HERE/include/viewcore.h")
EXPORTS=$(grep -o 'vc_[a-z0-9_]*(' <<<"$DECLARED" | tr -d '(' | sort -u | sed 's/^/_/' | paste -sd, -)
case " ${DEFINES[*]-} " in *" -DVC_PROFILE "*) EXPORTS="$EXPORTS,_vc_profile" ;; esac
# The toolkits the core's code reaches, each for (README.md, "What the modules link"): no visualization -- the
# document is read by a plain application with BinXCAF's drivers, not XCAFApp_Application, whose presentation driver
# would link AIS, PrsDim, HLR and fonts -- and in the lean build no STEP: TKDESTEP and TKXSBase are the step build's
# (of TKShHealing the lean module holds the wire analysis BRepMesh asks for).
LIBS=(TKBinXCAF TKXCAF TKService TKBin TKBinL TKCAF TKLCAF TKCDF TKMesh TKShHealing TKBO TKTopAlgo TKGeomAlgo TKBRep
      TKGeomBase TKG3d TKG2d TKMath TKernel)
[ "$BUILD" = step ] && LIBS=(TKDESTEP TKXSBase "${LIBS[@]}")
LINK_ZLIB=(-sUSE_ZLIB=1)
[ -n "${ZLIB_SRC:-}" ] && LINK_ZLIB=("$OBJ"/zlib/*.o)
em++ -O2 -fwasm-exceptions "${LINK_ZLIB[@]}" -sSTANDALONE_WASM -sPURE_WASI --no-entry -sALLOW_MEMORY_GROWTH=1 -sMAXIMUM_MEMORY=4GB \
  -sSTACK_SIZE=8MB -sEXPORTED_FUNCTIONS="$EXPORTS" -Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc,--wrap=memalign,--wrap=aligned_alloc,--wrap=posix_memalign,--wrap=free,--wrap=__cxa_allocate_exception,--wrap=sbrk \
  "$OBJ"/*.o -L"$OCCT/lib" "${LIBS[@]/#/-l}" -o "$OUT/$NAME.linked.wasm"
FEATURES=(--enable-exception-handling --enable-reference-types --enable-bulk-memory --enable-bulk-memory-opt
          --enable-sign-ext --enable-nontrapping-float-to-int --enable-mutable-globals --enable-multivalue
          --enable-call-indirect-overlong)
"$EMSDK_DIR/upstream/bin/wasm-opt" "${FEATURES[@]}" -O2 "$OUT/$NAME.linked.wasm" -o "$OUT/$NAME.wasm"
rm -f "$OUT/$NAME.linked.wasm"
# The module is OCCT's too: its licence texts lie beside it wherever it goes from here.
cp "$HERE"/licenses/LICENSE_LGPL_21.txt "$HERE"/licenses/OCCT_LGPL_EXCEPTION.txt "$OUT/"
ls -l "$OUT/$NAME.wasm"
