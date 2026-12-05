#!/usr/bin/env bash
# The key of OCCT's build for WebAssembly, defined here alone: 16 hex digits of the SHA-256 of what decides that
# build's bytes -- Emscripten's release (below), OCCT's tag (scripts/version.sh --tag) and scripts/occt.sh and
# scripts/occt-config.sh (each read with CRLF as LF). Every place that keeps or finds the build names it by this key:
# CI's cache (.github/actions/libcad-wasm), the archive Publish Release attaches to a release (scripts/wasm.sh pack)
# and a checkout's own cache (scripts/wasm.sh).
# Usage: wasm-key.sh            the key
#        wasm-key.sh --emsdk    Emscripten's release the module is built with
set -euo pipefail
EMSDK_VERSION=7.0.1
HERE=$(cd "$(dirname "$0")/.." && pwd)
sha256() { if command -v sha256sum >/dev/null; then sha256sum; else shasum -a 256; fi | cut -d' ' -f1; }
case "${1:-}" in
  "") ;;
  --emsdk) echo "$EMSDK_VERSION"; exit 0 ;;
  -h|--help) sed -n '2,/^set /p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
  *) echo "wasm-key.sh: no option $1 (--emsdk, --help)" >&2; exit 2 ;;
esac
{
  printf 'emsdk %s\nocct %s\n' "$EMSDK_VERSION" "$("$HERE/scripts/version.sh" --tag)"
  for script in occt.sh occt-config.sh; do
    printf '%s %s\n' "$script" "$(tr -d '\r' <"$HERE/scripts/$script" | sha256)"
  done
} | sha256 | cut -c1-16
