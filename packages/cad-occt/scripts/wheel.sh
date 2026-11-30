#!/usr/bin/env bash
# Build cad-occt's wheel from what dist/ holds: the native library (scripts/library.sh), the page's modules
# (scripts/core.sh) with a manifest naming each, and OCCT's licence texts beside both.
# Usage: wheel.sh OUT_DIR                   the platform's wheel (py3-none-<platform>): the library and the modules
#        wheel.sh OUT_DIR --platform TAG    the same, tagged TAG (a manylinux tag the library's build holds to)
#        wheel.sh OUT_DIR --any             the wheel of the modules alone (py3-none-any): cad_occt.open refuses in
#                                           one line
# Built by uv (uv build) from a copy of the package, so the source tree holds no binary. The platform tag is the
# system's and architecture's: linux_<arch>; macosx_<MACOS_DEPLOYMENT_TARGET>_<arch> (occt-config.sh, the release
# library.sh builds for); win_amd64 or win_arm64. A wheel published for Linux names the manylinux tag its library was
# built for (CI builds it in that manylinux image, and auditwheel agrees: tools/wheelcheck.py). The manifest is
# written by PYTHON (python3 by default).
set -euo pipefail
OUT=$1 KIND=platform TAG=
case "${2:-}" in
  "") ;;
  --any) KIND=any ;;
  --platform) TAG=${3:?wheel.sh: --platform takes a tag} ;;
  *) echo "wheel.sh: no option $2 (--any, --platform TAG)" >&2; exit 2 ;;
esac
HERE=$(cd "$(dirname "$0")/.." && pwd)
DIST=$HERE/dist
source "$HERE/scripts/occt-config.sh"
# The modules a page loads: every WebAssembly module scripts/core.sh left in dist/, whatever their names and number.
MODULES=()
for module in "$DIST"/*.wasm; do [ -f "$module" ] && MODULES+=("$(basename "$module")"); done
[ "${#MODULES[@]}" -gt 0 ] || { echo "wheel.sh: $DIST holds no module (scripts/core.sh)" >&2; exit 1; }
ARCH=$(uname -m)
case "$(uname -s)" in
  Linux) LIBRARY=libcad_occt.so SYSTEM_TAG=linux_$ARCH ;;
  Darwin) LIBRARY=libcad_occt.dylib SYSTEM_TAG=macosx_${MACOS_DEPLOYMENT_TARGET//./_}_$ARCH ;;
  MINGW*|UCRT64*|CLANG64*|MSYS*|CYGWIN*)
    LIBRARY=cad_occt.dll SYSTEM_TAG=win_amd64
    case "$ARCH" in aarch64|arm64) SYSTEM_TAG=win_arm64 ;; esac ;;
  *) echo "wheel.sh: no library name for $(uname -s)" >&2; exit 2 ;;
esac
# setup.py tags the wheel by it.
export CAD_OCCT_PLATFORM=${TAG:-$SYSTEM_TAG}
STAGE=$(mktemp -d "${TMPDIR:-/tmp}/cad-occt-wheel-XXXXXX")
trap 'rm -rf "$STAGE"' EXIT
cp -R "$HERE"/{pyproject.toml,setup.py,VERSION,README.md,LICENSE,licenses,python} "$STAGE/"
PACKAGE=$STAGE/python/cad_occt
rm -rf "$PACKAGE/__pycache__"
mkdir -p "$PACKAGE/modules" "$PACKAGE/licenses"
cp "$HERE"/licenses/*.txt "$PACKAGE/licenses/"
cp "$HERE"/licenses/*.txt "$PACKAGE/modules/"
for module in "${MODULES[@]}"; do cp "$DIST/$module" "$PACKAGE/modules/"; done
# The digest of the sources this wheel is built from (scripts/sources.py: the tree's), as cad_occt.SOURCES.
"${PYTHON:-python3}" "$HERE/scripts/sources.py" >"$PACKAGE/SOURCES"
"${PYTHON:-python3}" - "$PACKAGE/modules" "${MODULES[@]}" <<'PY'
import hashlib, json, sys
from pathlib import Path
folder = Path(sys.argv[1])
modules = []
for name in sys.argv[2:]:
    data = (folder / name).read_bytes()
    modules.append({"wasm": name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
(folder / "manifest.json").write_text(json.dumps({"modules": modules}, indent=2) + "\n")
PY
if [ "$KIND" = platform ]; then
  [ -f "$DIST/$LIBRARY" ] || { echo "wheel.sh: $DIST/$LIBRARY is not built (scripts/library.sh)" >&2; exit 1; }
  cp "$DIST/$LIBRARY" "$PACKAGE/"
fi
mkdir -p "$OUT"
uv build --wheel --quiet --out-dir "$OUT" "$STAGE"
ls -l "$OUT"/cad_occt-*.whl
