# Sourced by every build of the core (scripts/core.sh, the modules; scripts/library.sh, the native library the wheels
# carry; tools/native.sh, the core on another OCCT): the compiler flags of cad-occt's own sources, in one place, so no
# build of them can drift from another.
#
# Floating-point contraction is off. The core writes GLBs, STLs and a structure that cad's engine writes too, byte for
# byte (cad/engine/arithmetic.py; src/mesh/glb.hpp), and both spell their arithmetic as plain multiplies and adds in index
# order. A compiler left to its default fuses a*b + c into one fused multiply-add wherever the target has one (GCC:
# -ffp-contract=fast; Clang, Apple's included: on), and fused multiply-add is baseline on arm64, so a macOS arm64 or
# Linux aarch64 library would round once where the engine rounds twice. No -ffast-math, -Ofast or other option that
# reorders or fuses floating point is set anywhere in these builds.
CORE_FLAGS=(-std=c++17 -O2 -ffp-contract=off)
