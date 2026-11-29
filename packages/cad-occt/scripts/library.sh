#!/usr/bin/env bash
# Link the core natively, with OCCT inside, into one shared library: the step build (everything both modules answer,
# and a STEP read and written), which cad_occt loads (python/cad_occt).
# Usage: library.sh OCCT_INSTALL_DIR [OUT]
#   OCCT_INSTALL_DIR  what scripts/occt-native.sh installed (include/opencascade, lib/libTK*.a), of the release
#                     VERSION names
#   OUT               the library (default dist/ and the platform's name: libcad_occt.so, libcad_occt.dylib,
#                     cad_occt.dll)
# The flags are the modules' (scripts/core.sh) where they mean the same natively: C++17, -O2, floating-point
# contraction off, OCCT's checks on (no No_Exception), no signal conversion, no plugins. The library exports the ABI's
# functions alone (include/viewcore.h's VC_API, and the linker's export list besides): everything else is local,
# OCCT's (built hidden) and the C++ runtime's (linked statically) included, so it shares nothing with another OCCT
# or C++ runtime in the same process. zlib (the 3MF's deflate) is the system's, or, with ZLIB_SRC=DIR (a checkout
# of github.com/madler/zlib), compiled in.
set -euo pipefail
OCCT=$1
HERE=$(cd "$(dirname "$0")/.." && pwd)
"$HERE/scripts/version.sh" --check "$OCCT"
case "$(uname -s)" in
  Linux) PLATFORM=linux NAME=libcad_occt.so ;;
  Darwin) PLATFORM=macos NAME=libcad_occt.dylib ;;
  MINGW*|MSYS*|CYGWIN*) PLATFORM=windows NAME=cad_occt.dll ;;
  *) echo "library.sh: no recipe for $(uname -s)" >&2; exit 2 ;;
esac
OUT=${2:-$HERE/dist/$NAME}
CXX=${CXX:-c++} CC=${CC:-cc}
OBJ=$(dirname "$OUT")/obj-cad-occt-native
mkdir -p "$OBJ"
rm -rf "${OBJ:?}"/*

ZLIB=() LINK_ZLIB=(-lz)
if [ -n "${ZLIB_SRC:-}" ]; then
  ZLIB=(-I"$ZLIB_SRC") LINK_ZLIB=()
  mkdir -p "$OBJ/zlib"
  for source in adler32 crc32 deflate trees zutil; do
    "$CC" -O2 -fPIC -fvisibility=hidden -c "$ZLIB_SRC/$source.c" -o "$OBJ/zlib/$source.o"
    LINK_ZLIB+=("$OBJ/zlib/$source.o")
  done
fi
# OCCT_STATIC_BUILD: OCCT's headers declare nothing imported from a DLL (Windows); VC_BUILDING_LIBRARY: the
# header's VC_API exports the ABI (__declspec(dllexport) on Windows, default visibility elsewhere), and everything
# else is hidden.
CXXFLAGS=(-std=c++17 -O2 -ffp-contract=off -fPIC -fvisibility=hidden -fvisibility-inlines-hidden -DOCCT_NO_PLUGINS
          -DOCCT_STATIC_BUILD -DVC_BUILDING_LIBRARY -DVC_STEP ${ZLIB[@]+"${ZLIB[@]}"} -I"$OCCT/include/opencascade" -Wall -Wno-deprecated-declarations)
# Every source but the WebAssembly build's own (src/wasi_only.cpp).
SOURCES=($(ls "$HERE"/src/*.cpp | grep -v '/wasi_only\.cpp$'))
pids=()
for source in "${SOURCES[@]}"; do
  "$CXX" "${CXXFLAGS[@]}" -c "$source" -o "$OBJ/$(basename "$source" .cpp).o" & pids+=($!)
done
for pid in "${pids[@]}"; do wait "$pid"; done

# The ABI's functions, by the header, as core.sh exports them; each platform's linker told to export those alone.
FUNCTIONS=$(grep -o 'vc_[a-z0-9_]*(' "$HERE/include/viewcore.h" | tr -d '(' | sort -u)
source "$HERE/scripts/occt-config.sh"
LIBS=("${OCCT_STEP_TOOLKITS[@]}")
case "$PLATFORM" in
  linux)
    { echo "{ global:"; sed 's/$/;/' <<<"$FUNCTIONS"; echo "local: *; };"; } >"$OBJ/exports.map"
    EXPORT=(-Wl,--version-script="$OBJ/exports.map" -Wl,--exclude-libs,ALL -static-libstdc++ -static-libgcc
            -Wl,--no-undefined -Wl,--gc-sections -Wl,-O1 -s) ;;
  macos)
    sed 's/^/_/' <<<"$FUNCTIONS" >"$OBJ/exports.txt"
    EXPORT=(-Wl,-exported_symbols_list,"$OBJ/exports.txt" -Wl,-dead_strip -Wl,-x) ;;
  windows)
    { echo "EXPORTS"; echo "$FUNCTIONS"; } >"$OBJ/exports.def"
    EXPORT=("$OBJ/exports.def" -Wl,--exclude-all-symbols -static-libstdc++ -static-libgcc -static -s) ;;
esac
# OCCT's toolkits in one group (GNU ld reads an archive once; Apple's linker needs no group).
ARCHIVES=("${LIBS[@]/#/-l}")
[ "$PLATFORM" != macos ] && ARCHIVES=(-Wl,--start-group "${ARCHIVES[@]}" -Wl,--end-group)
"$CXX" -shared -fPIC "$OBJ"/*.o -L"$OCCT/lib" "${ARCHIVES[@]}" ${LINK_ZLIB[@]+"${LINK_ZLIB[@]}"} "${EXPORT[@]}" -o "$OUT"
cp "$HERE"/licenses/LICENSE_LGPL_21.txt "$HERE"/licenses/OCCT_LGPL_EXCEPTION.txt "$(dirname "$OUT")/"
ls -l "$OUT"
