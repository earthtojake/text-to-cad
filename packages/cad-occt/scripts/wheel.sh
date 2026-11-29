#!/usr/bin/env bash
# Build cad-occt's wheel from what dist/ holds: the native library (scripts/library.sh), the page's modules
# (scripts/core.sh) with a manifest naming each, and OCCT's licence texts beside both.
# Usage: wheel.sh OUT_DIR           the platform's wheel (py3-none-<platform>): the library and the modules
#        wheel.sh OUT_DIR --any     the wheel of the modules alone (py3-none-any): cad_occt.open refuses in one line
# Built by uv (uv build) from a copy of the package, so the source tree holds no binary. The platform tag is this
# machine's (sysconfig's); a wheel published for Linux is built where its tag holds (a manylinux image).
set -euo pipefail
OUT=$1 KIND=${2:-platform}
HERE=$(cd "$(dirname "$0")/.." && pwd)
DIST=$HERE/dist
# The modules a page loads: every WebAssembly module scripts/core.sh left in dist/, whatever their names and number.
MODULES=()
for module in "$DIST"/*.wasm; do [ -f "$module" ] && MODULES+=("$(basename "$module")"); done
[ "${#MODULES[@]}" -gt 0 ] || { echo "wheel.sh: $DIST holds no module (scripts/core.sh)" >&2; exit 1; }
case "$(uname -s)" in
  Linux) LIBRARY=libcad_occt.so ;;
  Darwin) LIBRARY=libcad_occt.dylib ;;
  MINGW*|MSYS*|CYGWIN*) LIBRARY=cad_occt.dll ;;
  *) echo "wheel.sh: no library name for $(uname -s)" >&2; exit 2 ;;
esac
STAGE=$(mktemp -d "${TMPDIR:-/tmp}/cad-occt-wheel-XXXXXX")
trap 'rm -rf "$STAGE"' EXIT
cp -R "$HERE"/{pyproject.toml,setup.py,VERSION,README.md,LICENSE,licenses,python} "$STAGE/"
PACKAGE=$STAGE/python/cad_occt
rm -rf "$PACKAGE/__pycache__"
mkdir -p "$PACKAGE/modules" "$PACKAGE/licenses"
cp "$HERE"/licenses/*.txt "$PACKAGE/licenses/"
cp "$HERE"/licenses/*.txt "$PACKAGE/modules/"
for module in "${MODULES[@]}"; do cp "$DIST/$module" "$PACKAGE/modules/"; done
python3 - "$PACKAGE/modules" "${MODULES[@]}" <<'PY'
import hashlib, json, sys
from pathlib import Path
folder = Path(sys.argv[1])
modules = []
for name in sys.argv[2:]:
    data = (folder / name).read_bytes()
    modules.append({"wasm": name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
(folder / "manifest.json").write_text(json.dumps({"modules": modules}, indent=2) + "\n")
PY
if [ "$KIND" != --any ]; then
  [ -f "$DIST/$LIBRARY" ] || { echo "wheel.sh: $DIST/$LIBRARY is not built (scripts/library.sh)" >&2; exit 1; }
  cp "$DIST/$LIBRARY" "$PACKAGE/"
fi
mkdir -p "$OUT"
uv build --wheel --quiet --out-dir "$OUT" "$STAGE"
ls -l "$OUT"/cad_occt-*.whl
