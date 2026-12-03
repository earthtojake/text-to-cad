#!/usr/bin/env bash
# Build the core natively (everything the module answers), as a shared library on a native OCCT 8.0.1 (e.g. the one in cad's OCP wheel), to tell
# a difference of the port from one of WebAssembly: tools/smoke.py --native OUT.so answers through it.
# Usage: native.sh OCCT_INCLUDE_DIR OCCT_LIB_DIR OUT.so [DEFINE...]   (the libraries may carry a wheel's hashed
# names; DEFINEs as scripts/core.sh takes them: -DCAD_PROFILE and the variants' switches)
# A check's tool, for Linux alone (GCC, OCP's libTK*.so*), where CI holds the engine to the core with it
# (scripts/test/test-libcad.sh). It builds nothing that ships: the library every platform's wheel of cad carries,
# macOS's and Windows' included, is linked by scripts/library.sh on OCCT built statically (scripts/occt-native.sh),
# through .github/actions/libcad-native.
set -euo pipefail
[ "$(uname -s)" = Linux ] || { echo "native.sh: Linux alone (scripts/library.sh links the library on $(uname -s))" >&2; exit 2; }
INC=$1 LIBDIR=$2 OUT=$3
DEFINES=("${@:4}")
HERE=$(cd "$(dirname "$0")/.." && pwd)
LIBS=$(ls "$LIBDIR"/libTK*.so* | grep -E "/libTK(DESTEP|XSBase|BinXCAF|XCAF|Service|Bin|BinL|CAF|LCAF|CDF|Mesh|BO|ShHealing|TopAlgo|GeomAlgo|BRep|GeomBase|G3d|G2d|Math|ernel)[-.]")
source "$HERE/scripts/flags.sh"
# Every source but the WebAssembly build's own (src/base/wasi_only.cpp), as scripts/library.sh compiles them
SOURCES=($(ls "$HERE"/src/*/*.cpp | grep -v '/wasi_only\.cpp$'))
g++ "${CORE_FLAGS[@]}" -fPIC -shared -pthread -DOCC_CONVERT_SIGNALS -DNo_Exception -I"$INC" -Wno-deprecated-declarations \
  ${DEFINES[@]+"${DEFINES[@]}"} "${SOURCES[@]}" $LIBS -lz -Wl,-rpath,"$LIBDIR" -o "$OUT"
