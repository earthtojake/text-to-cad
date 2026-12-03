#!/usr/bin/env bash
# Link the core natively, with OCCT inside, into one shared library: everything the module answers, which cad_occt
# loads (python/cad_occt).
# Usage: library.sh OCCT_INSTALL_DIR [OUT]
#   OCCT_INSTALL_DIR  what scripts/occt-native.sh installed (include/opencascade, lib/libTK*.a), of the release
#                     VERSION names
#   OUT               the library (default dist/ and the platform's name: libcad_occt.so, libcad_occt.dylib,
#                     cad_occt.dll)
# The flags are the modules' (scripts/core.sh) where they mean the same natively: the core's own (scripts/flags.sh:
# C++17, -O2, floating-point contraction off), OCCT's checks on (no No_Exception), no signal conversion, no plugins. The
# library exports the ABI's functions alone (include/viewcore.h's VC_API, and the linker's export list besides):
# everything else is local, OCCT's (built hidden) and the C++ runtime's (linked statically) included, so it shares
# nothing with another OCCT or C++ runtime in the same process. zlib (the 3MF's deflate and inflate) is the system's, or, with
# ZLIB_SRC=DIR (a checkout of github.com/madler/zlib), compiled in. Each system's recipe: Linux (GCC or Clang; the C++
# runtime static, so the library needs the C library, its maths library and, with ZLIB_SRC, nothing else); macOS
# (Apple's Clang, for MACOS_DEPLOYMENT_TARGET, occt-config.sh, and later; the system's libc++; ad-hoc signed last, since
# an unsigned arm64 library does not load); Windows under MSYS2's MinGW-w64 (UCRT64: GCC with every runtime static, so
# the DLL needs nothing but Windows' own DLLs, the UCRT among them).
set -euo pipefail
OCCT=$1
HERE=$(cd "$(dirname "$0")/.." && pwd)
"$HERE/scripts/version.sh" --check "$OCCT"
source "$HERE/scripts/occt-config.sh"
SYSTEM=()
case "$(uname -s)" in
  Linux) PLATFORM=linux NAME=libcad_occt.so SYSTEM=(-pthread) ;;
  Darwin) PLATFORM=macos NAME=libcad_occt.dylib SYSTEM=(-mmacosx-version-min="$MACOS_DEPLOYMENT_TARGET") ;;
  # Windows: MinGW's math.h defines M_PI, which OCCT's headers use, under -std=c++17 only where asked; no min and max
  # macros, as OCCT's own build has none.
  MINGW*|UCRT64*|CLANG64*|MSYS*|CYGWIN*)
    PLATFORM=windows NAME=cad_occt.dll SYSTEM=(-Wa,-mbig-obj -D_USE_MATH_DEFINES -DNOMINMAX) ;;
  *) echo "library.sh: no recipe for $(uname -s)" >&2; exit 2 ;;
esac
OUT=${2:-$HERE/dist/$NAME}
CXX=${CXX:-c++} CC=${CC:-cc}
OBJ=$(dirname "$OUT")/obj-cad-occt-native
mkdir -p "$OBJ"
rm -rf "${OBJ:?}"/*

ZLIB=() LINK_ZLIB=(-lz)
if [ -n "${ZLIB_SRC:-}" ]; then
  check_commit zlib "$ZLIB_SRC" "$ZLIB_COMMIT"
  ZLIB=(-I"$ZLIB_SRC") LINK_ZLIB=()
  mkdir -p "$OBJ/zlib"
  for source in adler32 crc32 deflate trees zutil inflate inftrees inffast; do
    "$CC" -O2 -fPIC -fvisibility=hidden ${SYSTEM[@]+"${SYSTEM[@]}"} -c "$ZLIB_SRC/$source.c" -o "$OBJ/zlib/$source.o"
    LINK_ZLIB+=("$OBJ/zlib/$source.o")
  done
fi
# OCCT_STATIC_BUILD: OCCT's headers declare nothing imported from a DLL (Windows); VC_BUILDING_LIBRARY: the
# header's VC_API exports the ABI (__declspec(dllexport) on Windows, default visibility elsewhere), and everything
# else is hidden.
source "$HERE/scripts/flags.sh"
CXXFLAGS=("${CORE_FLAGS[@]}" -fPIC -fvisibility=hidden -fvisibility-inlines-hidden -DOCCT_NO_PLUGINS
          -DOCCT_STATIC_BUILD -DVC_BUILDING_LIBRARY ${ZLIB[@]+"${ZLIB[@]}"} ${SYSTEM[@]+"${SYSTEM[@]}"}
          -I"$OCCT/include/opencascade" -Wall -Wno-deprecated-declarations)
# Every source but the WebAssembly build's own (src/wasi_only.cpp): the core's, and the kernel-free mesh files'
# (src/mesh/), each object named by its path under src/.
SOURCES=($(ls "$HERE"/src/*.cpp "$HERE"/src/mesh/*.cpp | grep -v '/wasi_only\.cpp$'))
pids=()
for source in "${SOURCES[@]}"; do
  object=${source#"$HERE"/src/}
  "$CXX" "${CXXFLAGS[@]}" -c "$source" -o "$OBJ/${object//\//_}.o" & pids+=($!)
done
for pid in "${pids[@]}"; do wait "$pid"; done

# The ABI's functions, by the header, as core.sh exports them; each platform's linker told to export those alone.
FUNCTIONS=$(grep -o 'vc_[a-z0-9_]*(' "$HERE/include/viewcore.h" | tr -d '(' | sort -u)
LIBS=("${OCCT_TOOLKITS[@]}")
case "$PLATFORM" in
  linux)
    # OCCT's TKernel opens shared libraries (dl) and makes threads; glibc before 2.34 holds both apart from libc.
    { echo "{ global:"; sed 's/$/;/' <<<"$FUNCTIONS"; echo "local: *; };"; } >"$OBJ/exports.map"
    EXPORT=(-Wl,--version-script="$OBJ/exports.map" -Wl,--exclude-libs,ALL -static-libstdc++ -static-libgcc
            -Wl,--no-undefined -Wl,--gc-sections -Wl,-O1 -s -ldl) ;;
  macos)
    sed 's/^/_/' <<<"$FUNCTIONS" >"$OBJ/exports.txt"
    EXPORT=(-Wl,-exported_symbols_list,"$OBJ/exports.txt" -Wl,-dead_strip -Wl,-x) ;;
  windows)
    # The Windows libraries OCCT's TKernel and TKService name (their EXTERNLIB), and COM and the Windows Imaging
    # Component, which TKService's image class reaches: every one a part of Windows.
    { echo "EXPORTS"; echo "$FUNCTIONS"; } >"$OBJ/exports.def"
    EXPORT=("$OBJ/exports.def" -Wl,--exclude-all-symbols -static-libstdc++ -static-libgcc -static -s
            -ladvapi32 -lgdi32 -luser32 -lwsock32 -lpsapi -lwinmm -lole32 -lwindowscodecs -luuid) ;;
esac
# OCCT's toolkits in one group (GNU ld reads an archive once; Apple's linker needs no group).
ARCHIVES=("${LIBS[@]/#/-l}")
[ "$PLATFORM" != macos ] && ARCHIVES=(-Wl,--start-group "${ARCHIVES[@]}" -Wl,--end-group)
"$CXX" -shared -fPIC ${SYSTEM[@]+"${SYSTEM[@]}"} "$OBJ"/*.o -L"$OCCT/lib" "${ARCHIVES[@]}" ${LINK_ZLIB[@]+"${LINK_ZLIB[@]}"} \
  "${EXPORT[@]}" -o "$OUT"
# The last change to the file: a signature made before any other would no longer hold.
[ "$PLATFORM" = macos ] && codesign --force --sign - "$OUT"
cp "$HERE"/licenses/LICENSE_LGPL_21.txt "$HERE"/licenses/OCCT_LGPL_EXCEPTION.txt "$(dirname "$OUT")/"
ls -l "$OUT"
