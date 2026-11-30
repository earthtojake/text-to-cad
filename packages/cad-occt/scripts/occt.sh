#!/usr/bin/env bash
# Build OCCT's static libraries for WebAssembly, the subset the view core links (prototype recipe).
# Usage: occt.sh EMSDK_DIR OCCT_SRC BUILD_DIR INSTALL_DIR
#   EMSDK_DIR  an activated emsdk (the prototype used Emscripten 7.0.1)
#   OCCT_SRC   a git checkout of OCCT at the commit scripts/occt-config.sh pins, the tag VERSION names
#              (scripts/fetch.sh occt OCCT_SRC clones it)
# OCCT's configuration is scripts/occt-config.sh's, the native library's too. Here besides: WebAssembly exceptions,
# compiled in the legacy encoding (Emscripten 7.0.1's LLVM crashes, WebAssemblyCFGStackify addNestedTryTable, on
# BRepCheck_Analyzer.cxx when asked for the standard exnref one); no threads.
set -euo pipefail
EMSDK_DIR=$1 OCCT_SRC=$2 BUILD_DIR=$3 INSTALL_DIR=$4
HERE=$(cd "$(dirname "$0")/.." && pwd)
source "$HERE/scripts/occt-config.sh"
"$HERE/scripts/version.sh" --check "$OCCT_SRC"
check_commit OCCT "$OCCT_SRC" "$OCCT_COMMIT"
source "$EMSDK_DIR/emsdk_env.sh" >/dev/null
# `-include mutex`: OCCT 8.0.1 uses std::lock_guard in NCollection_IncAllocator.cxx without including <mutex>,
# which Emscripten 7's libc++ no longer pulls in through <shared_mutex>; forced here so OCCT's source stays as released.
# `-UOCC_CONVERT_SIGNALS`: OCCT's CMake defines it, which turns each OCC_CATCH_SIGNALS into a setjmp inside a try;
# Emscripten 7.0.1's LLVM writes invalid wasm for some such functions (the STEP writer's path:
# ShapeUpgrade_ShapeDivide::Perform and others: "popping from empty stack"). A wasm module has no signals to convert,
# so nothing is lost; OCCT's own exceptions are C++ exceptions either way.
FLAGS="-fwasm-exceptions -UOCC_CONVERT_SIGNALS"
CXX_FLAGS="$FLAGS -include mutex"
emcmake cmake -S "$OCCT_SRC" -B "$BUILD_DIR" -G "Unix Makefiles" "${OCCT_OPTIONS[@]}" \
  -DCMAKE_CXX_FLAGS="$CXX_FLAGS" -DCMAKE_C_FLAGS="$FLAGS" -DINSTALL_DIR="$INSTALL_DIR"
make -C "$BUILD_DIR" -j"$(nproc)"
make -C "$BUILD_DIR" install
