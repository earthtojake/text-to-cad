#!/usr/bin/env bash
# What a release uploads to PyPI, built and held, into OUT: cad's wheel for each platform CORES holds a library for,
# and the wheel and sdist of each alias (cad-server, cad-mcp, cadgen), at the release (VERSION).
#
#   scripts/release/distributions.sh CORES OUT TAG...
#
# CORES holds a folder a platform, as Publish Release's core job hands them over (cad-core-<target>: that platform's
# native library, and `platform`, a file holding its wheel's tag). OUT must not exist yet, or be empty. TAG... are the
# platforms the wheels must be for, exactly: a release names its five, and a library missing or one too many fails.
#
# In order: cad's wheels (wheel_contents.py build --cores: the bundle, which scripts/bundle/bundle.sh built before,
# and each platform's library laid into a staged copy of packages/cad); those very wheels held, and the aliases
# built and held beside them (check-wheel-contents.sh); the aliases' wheels and sdists, each from a staged copy, as
# check-wheel-contents.sh builds them; OUT holding exactly the release's files; and each of cad's wheels carrying
# the runtime the bundle built, asked of the file that ships. The source tree is never written.
#
# Publish Release runs it on the release commit with every platform's library, and Test's `packaging` job on every
# change to what ships, with the one library its run links: no line here first runs on the day of a release.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
USAGE="usage: scripts/release/distributions.sh CORES OUT TAG..."

if [ "$#" -lt 3 ]; then
  echo "$USAGE" >&2
  exit 2
fi
CORES="$1" OUT="$2"
shift 2
TAGS=("$@")

PYTHON_BIN="${PYTHON_BIN:-}"
if [ -z "$PYTHON_BIN" ]; then
  if [ -x "$REPO_ROOT/.venv/bin/python" ]; then
    PYTHON_BIN="$REPO_ROOT/.venv/bin/python"
  elif [ -x "$REPO_ROOT/.venv/Scripts/python.exe" ]; then
    PYTHON_BIN="$REPO_ROOT/.venv/Scripts/python.exe"
  else
    PYTHON_BIN="python3"
  fi
fi

[ -d "$CORES" ] || { echo "no such folder: $CORES" >&2; exit 2; }
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
if [ -n "$(ls -A "$OUT")" ]; then
  echo "$OUT is not empty: the distributions are built into a folder that holds nothing else" >&2
  exit 2
fi
VERSION="$(tr -d '[:space:]' < "$REPO_ROOT/VERSION")"
SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/distributions.XXXXXX")"
trap 'rm -rf "$SCRATCH"' EXIT

echo "== cad's wheel for each platform in $CORES"
"$PYTHON_BIN" "$SCRIPT_DIR/wheel_contents.py" build "$OUT" --cores "$CORES"

# Package data fails quietly: a glob that stops matching produces a wheel that imports fine and cannot serve the
# Viewer. The wheels that ship are the ones held, each platform's.
echo "== the wheels' contents"
"$SCRIPT_DIR/check-wheel-contents.sh" "$OUT"/cad-*.whl

# The aliases, a wheel and an sdist each, in the order they are uploaded after cad.
echo "== the aliases"
for project in cad-server cad-mcp cadgen; do
  "$PYTHON_BIN" "$SCRIPT_DIR/wheel_contents.py" stage "$REPO_ROOT/packages/aliases/$project" "$SCRATCH/$project"
  "$PYTHON_BIN" -m build --outdir "$OUT" "$SCRATCH/$project" >"$SCRATCH/$project-build.log" 2>&1 || {
    echo "The $project sdist, or the wheel built from it, failed:" >&2
    tail -40 "$SCRATCH/$project-build.log" >&2
    exit 1
  }
done

# What ships is exactly cad's wheels for the platforms named and the aliases' wheels and sdists, at the release.
expected=()
for tag in "${TAGS[@]}"; do
  expected+=("cad-$VERSION-py3-none-$tag.whl")
done
for project in cad-server cad-mcp cadgen; do
  name="${project//-/_}"  # a distribution's files spell its project's hyphens as underscores
  expected+=("$name-$VERSION-py3-none-any.whl" "$name-$VERSION.tar.gz")
done
found="$(cd "$OUT" && ls | LC_ALL=C sort)"
wanted="$(printf '%s\n' "${expected[@]}" | LC_ALL=C sort)"
if [ "$found" != "$wanted" ]; then
  echo "$OUT holds:" >&2
  echo "$found" >&2
  echo "the release is:" >&2
  echo "$wanted" >&2
  exit 1
fi

# The paranoid half of the question check-wheel-contents.sh answers, asked of each file that ships by its own
# listing: the runtime is built minutes earlier by a step that could fail soft, and a wheel without it installs
# cleanly and then cannot serve a Viewer or the CAD app.
echo "== the runtime in each of cad's wheels"
for tag in "${TAGS[@]}"; do
  wheel="$OUT/cad-$VERSION-py3-none-$tag.whl"
  "$PYTHON_BIN" - "$wheel" <<'PY'
import sys, zipfile

REQUIRED = (
    "cad/_static/viewer/index.html",
    "cad/_static/viewer/THIRD_PARTY_LICENSES.txt",
    "cad/_static/mcp/shell.html",
    "cad/_static/mcp/app.js",
    "cad/_static/mcp/THIRD_PARTY_LICENSES.txt",
    "cad/_static/viewer/libcad/manifest.json",
    "cad/_libcad/licenses/LICENSE_LGPL_21.txt",
)
with zipfile.ZipFile(sys.argv[1]) as archive:
    names = set(archive.namelist())
missing = [name for name in REQUIRED if name not in names]
if missing:
    sys.exit(f"{sys.argv[1]} does not contain {', '.join(missing)}: scripts/bundle/bundle.sh and wheel_contents.py "
             "build produce them; [tool.setuptools.package-data] ships them.")
PY
  echo "$(basename "$wheel") carries its built runtime."
done

echo "The release's distributions, in $OUT:"
ls -l "$OUT"
