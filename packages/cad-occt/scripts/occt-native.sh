#!/usr/bin/env bash
# Build OCCT's static libraries natively, the subset the core links, for the native library (scripts/library.sh).
# Usage: occt-native.sh OCCT_SRC BUILD_DIR INSTALL_DIR
#   OCCT_SRC   a git checkout of OCCT at the commit scripts/occt-config.sh pins, the tag VERSION names
#              (scripts/fetch.sh occt OCCT_SRC clones it)
# OCCT's configuration is scripts/occt-config.sh's, the modules' too: the same toolkits and OCCT's checks on, and
# natively no window system. Here besides: no signal conversion (-UOCC_CONVERT_SIGNALS: the core installs no signal
# handler, so OCCT's exceptions are plain C++ ones, as in the modules); position-independent code with every symbol
# hidden (-fvisibility=hidden), so the one shared library they are linked into exports the ABI's functions alone and
# lives beside another OCCT in the same process; floating-point contraction off (-ffp-contract=off), so a compiler
# that fuses a multiply and an add by default (clang on arm64) rounds as the others do. Where the compiler is MSVC,
# its own flags (OCCT's /fp:precise) stand for these. On macOS, for MACOS_DEPLOYMENT_TARGET (occt-config.sh) and
# later. The compiler is CC's and CXX's, the generator CMAKE_GENERATOR's (Ninja where it is installed, else CMake's
# default), the jobs CMAKE_BUILD_PARALLEL_LEVEL's (every processor). Linux, macOS, and Windows under MSYS2's MinGW-w64
# (its UCRT64 environment: GCC, CMake and Ninja of its own) are built this way.
set -euo pipefail
OCCT_SRC=$1 BUILD_DIR=$2 INSTALL_DIR=$3
HERE=$(cd "$(dirname "$0")/.." && pwd)
source "$HERE/scripts/occt-config.sh"
"$HERE/scripts/version.sh" --check "$OCCT_SRC"
check_commit OCCT "$OCCT_SRC" "$OCCT_COMMIT"
FLAGS="-fvisibility=hidden -ffp-contract=off -UOCC_CONVERT_SIGNALS"
CXX_FLAGS="$FLAGS -fvisibility-inlines-hidden"
case "${CXX:-}" in *cl|*cl.exe) FLAGS="" CXX_FLAGS="" ;; esac
if [ -z "${CMAKE_GENERATOR:-}" ] && command -v ninja >/dev/null; then export CMAKE_GENERATOR=Ninja; fi
SYSTEM=()
[ "$(uname -s)" = Darwin ] && SYSTEM=(-DCMAKE_OSX_DEPLOYMENT_TARGET="$MACOS_DEPLOYMENT_TARGET")
cmake -S "$OCCT_SRC" -B "$BUILD_DIR" "${OCCT_OPTIONS[@]}" "${OCCT_NATIVE_OPTIONS[@]}" ${SYSTEM[@]+"${SYSTEM[@]}"} \
  -DCMAKE_CXX_FLAGS="$CXX_FLAGS" -DCMAKE_C_FLAGS="$FLAGS" -DINSTALL_DIR="$INSTALL_DIR"
cmake --build "$BUILD_DIR" --config Release --parallel "${CMAKE_BUILD_PARALLEL_LEVEL:-$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)}"
cmake --install "$BUILD_DIR" --config Release
