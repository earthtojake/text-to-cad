#!/usr/bin/env bash
# Compile the view core and link it with OCCT's static libraries into its module, dist/libcad.wasm: an .xbf or a
# STEP read, everything the page shows, and the STEP, STL, 3MF and GLB written (prototype recipe).
# Usage: core.sh EMSDK_DIR OCCT_INSTALL_DIR [DEFINE...]
#   EMSDK_DIR         an activated emsdk (the prototype used Emscripten 7.0.1)
#   OCCT_INSTALL_DIR  what scripts/occt.sh installed (include/opencascade, lib/libTK*.a)
#   DEFINE...         measurement builds only (src/base/profile.hpp): -DCAD_PROFILE, which also exports cad_profile, and the
#                     variants' switches (-DCAD_SHARED_PART, -DCAD_NO_CHECK, ...). None is in the default build.
#                     LIBCAD_NAME=NAME names such a module dist/NAME.wasm instead (tools/variants.sh).
# The flags are OCCT's own (occt.sh): wasm exceptions in the legacy encoding (Emscripten 7's LLVM compiles OCCT with
# them; it crashes asked for exnref), which every browser that runs WebAssembly exceptions loads, the same defines
# (no signal conversion), no threads, no SIMD. The linked module is a standalone reactor, PURE_WASI so that it imports
# WASI alone (src/base/wasi_only.cpp answers the few non-WASI calls OCCT's linked code names), exporting every cad_*
# function and its memory; Binaryen then optimizes it, given the module's features by name (README.md,
# "In the page", says which browsers they ask for): with -all it would also write proposals' encodings that engines
# do not parse. zlib (the 3MF's deflate and inflate) is Emscripten's port, which Emscripten downloads; where it cannot,
# ZLIB_SRC=DIR names a checkout of github.com/madler/zlib (the port's tag, v1.4 for Emscripten 7.0.1), whose sources
# are compiled here instead.
set -euo pipefail
EMSDK_DIR=$1 OCCT=$2
DEFINES=("${@:3}")
HERE=$(cd "$(dirname "$0")/.." && pwd)
NAME=${LIBCAD_NAME:-libcad}
source "$EMSDK_DIR/emsdk_env.sh" >/dev/null 2>&1
"$HERE/scripts/version.sh" --check "$OCCT"
OUT="$HERE/dist"
OBJ="$OUT/obj-$NAME"
mkdir -p "$OBJ"
rm -f "$OBJ"/*.o

ZLIB=(-sUSE_ZLIB=1)
if [ -n "${ZLIB_SRC:-}" ]; then
  source "$HERE/scripts/occt-config.sh"
  check_commit zlib "$ZLIB_SRC" "$ZLIB_COMMIT"
  ZLIB=(-I"$ZLIB_SRC")
  mkdir -p "$OBJ/zlib"
  for source in adler32 crc32 deflate trees zutil inflate inftrees inffast; do
    emcc -O2 -c "$ZLIB_SRC/$source.c" -o "$OBJ/zlib/$source.o"
  done
fi
source "$HERE/scripts/flags.sh"
CXXFLAGS=("${CORE_FLAGS[@]}" -fwasm-exceptions -include mutex -DOCCT_NO_PLUGINS -DCAD_ALLOCATION_LIMIT "${ZLIB[@]}"
          -I"$OCCT/include/opencascade" -Wall -Wno-deprecated-declarations ${DEFINES[@]+"${DEFINES[@]}"})
pids=()
# The sources of each of src/'s folders, each object named by its path under src/.
for source in "$HERE"/src/*/*.cpp; do
  object=${source#"$HERE"/src/}
  em++ "${CXXFLAGS[@]}" -c "$source" -o "$OBJ/${object//\//_}.o" & pids+=($!)
done
for pid in "${pids[@]}"; do wait "$pid"; done

# The ABI's functions (include/libcad.h).
EXPORTS=$(grep -o 'cad_[a-z0-9_]*(' "$HERE/include/libcad.h" | tr -d '(' | sort -u | sed 's/^/_/' | paste -sd, -)
case " ${DEFINES[*]-} " in *" -DCAD_PROFILE "*) EXPORTS="$EXPORTS,_cad_profile" ;; esac
# The toolkits (scripts/occt-config.sh).
source "$HERE/scripts/occt-config.sh"
LIBS=("${OCCT_TOOLKITS[@]}")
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
