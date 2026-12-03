#!/usr/bin/env bash
set -euo pipefail

# Assert the four projects' wheels carry what they must, and only their own packages: cad's (the library,
# the server and the shim, and libcad, the core every kernel file is read with), and its aliases' (cad-server,
# cad-mcp, cadgen), which carry nothing but cad at the release and the commands each shipped until 0.11.11
# (cad-server's `cad`, cad-mcp's `cad-mcp`).
#
# cad's wheel is a platform's: in cad/_libcad, the native library of its platform, OCCT's licence texts and the
# digest of the core's sources, built in packages/libcad and laid in by wheel_contents.py build
# (packages/libcad/README.md says how to build them); the page's module is the page's build's, in
# cad/_static/viewer/libcad, the one copy. With no argument, it is built here for this machine, from what
# packages/libcad/dist holds, so a missing library fails here, in one line. Given
# wheels (CAD_WHEEL...: a release's, one a platform), each is held instead, its runtime to this checkout's bundle.
# No sdist of cad ships: one holds no core, and a wheel built from it is refused, which is checked too.
#
#   scripts/release/check-wheel-contents.sh [CAD_WHEEL...]
#
# The server ships JavaScript it serves (the viewer's built client, the CAD app page) and
# non-Python data it reads (collation.json); the library ships the page `serve` shows a document
# in and the environment image its look lights with.
# Those arrive through `[tool.setuptools.package-data]`, which is exactly the kind of
# declaration that fails QUIETLY: a glob that does not match nested files produces a
# wheel that imports fine, passes every Python test, and then cannot serve a Viewer or
# the CAD app on a user's machine. The repo has already been bitten by the
# same shape of bug in JS bundling (an entry tree-shaken to a 20-byte shebang, exit
# code 0).
#
# So: build each in clean scratch, require the paths, keep each wheel to its own top-level
# packages, and compare every runtime file's bytes with the bundled source. The release builds each alias's wheel
# from its sdist (`python -m build`), so each is built that way too and must hold exactly the files of the
# wheel built from source: a file the sdist leaves out ships missing otherwise. Reusing setuptools'
# build/lib can retain obsolete hashed viewer chunks even after the source bundle removed them.
# The viewer client is NOT committed (scripts/bundle/pages.sh --viewer writes it
# right before the build), so this is the only gate proving it made the wheel.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
OUT_DIR="${CAD_WHEEL_OUT_DIR:-$REPO_ROOT/tmp/wheel-check}"
KEEP_WHEEL="${CAD_KEEP_WHEEL:-0}"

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

# Paths cad's wheel must carry. The Python a wheel must actually contain is listed beside the asset
# globs: a packages.find regression that dropped any of it would produce a wheel whose console script
# dies at import. This is the ONLY packaging gate the publish job runs -- test-installed.sh covers the
# same ground far better but runs in test.yml, not at publish.
REQUIRED=(
  "cad/__init__.py"
  # The library's earlier import name, an alias of it.
  "cadgen/__init__.py"
  # What every interpreter of the environment runs as it starts, from the .pth at the root of site-packages:
  # `import build123d` made lazy (the finder).
  "cad.pth"
  # The same step for Python 3.15 and later, which ignore the .pth file's import lines where this is beside it.
  "cad.start"
  "cad/_internal/lazy_kernel.py"
  # The document types and their registry, and the robot checks' library: a packaging regression
  # here would ship a server whose `cad inspect robot.urdf` cannot import.
  "cad/registry.py"
  "cad/_internal/document_type.py"
  "cad/_compat/aliases.py"
  "cad/_internal/programs.py"
  "cad/urdf/_source.py"
  "cad/urdf/_check.py"
  "cad/srdf/_validation.py"
  "cad/_internal/verbs.py"
  "cad/_internal/findings.py"
  "cad/kicad_pcb/__init__.py"
  "cad/kicad/_program.py"
  # The blender integration: what a render script imports (cad.blender.load), in place of a helper a skill shipped.
  "cad/blender/__init__.py"
  "cad/blender/_scene.py"
  # The engine's library half: the worker every build runs in, and the client every command reaches
  # the server by.
  "cad/_engine/__init__.py"
  "cad/_engine/worker.py"
  "cad/_engine/client.py"
  "cad/_state/places.py"
  # The engine's data: the environment image its look lights the display modes with.
  "cad/_engine/render/studio.hdr"
  # The server, and the `cad` command's code.
  "cad_server/__init__.py"
  "cad/_viewer/assets.py"
  "cad/_cli/__init__.py"
  "cad/_cli/verbs.py"
  "cad/_cli/viewer.py"
  "cad/_cli/document_types.py"
  "cad/_viewer/__init__.py"
  "cad/_viewer/__main__.py"
  "cad/_viewer/main.py"
  "cad/_viewer/http_app.py"
  "cad/_viewer/collation.json"
  # The viewer service and the commands. Without the service no page is served.
  "cad/_viewer/service.py"
  "cad/_cli/engine_verbs.py"
  "cad/_cli/server.py"
  "cad/_cli/cache.py"
  "cad_server/_internal/engine_daemon.py"
  # cad's own update: the switches and their command, and the worker an older release runs as a module of this one
  # (auto_update.HELPER): without the file no cad ever updates itself.
  "cad/_update/auto.py"
  "cad_server/_internal/auto_update_helper.py"
  "cad/_update/updater.py"
  "cad/_cli/auto_update.py"
  # The install command as the bridge's install mode runs it, once (`install_script`); and `cad plugin`, its command:
  # `cad plugin install`, which the server of a newer cad runs where `cad plugin update auto` is on (`plugin_catch_up`,
  # the rule it runs by), and which the install command hands the agent apps to.
  "cad/_compat/bridge/install_script.py"
  "cad/_update/plugin_catch_up.py"
  "cad/_cli/plugin.py"
  # What those two run: the plugin in the agent apps, every module of it, each imported before a run begins. A
  # wheel without one is a cad whose `cad plugin install` dies at import, and with it every run of the install
  # command, which gets PyPI's newest cad and hands over to it.
  "cad/_plugin/__init__.py"
  "cad/_plugin/computer.py"
  "cad/_plugin/source.py"
  "cad/_plugin/apps.py"
  "cad/_plugin/terminal.py"
  "cad/_plugin/run.py"
  # What the updaters and launchers of 0.10.0 to 0.11.11 run in a release they bring: `cad setup
  # --engine-update`, the records their switch starts a server by, and the module their `cad` command runs.
  "cad/_compat/bridge/setup.py"
  "cad/_compat/bridge/installations.py"
  "cad_server/_internal/proxy.py"
  "cad/_compat/bridge/proxy.py"
  # The script Open in starts a person's Blender with on a GLB or an STL (apps.BLENDER_SCRIPT).
  "cad/_viewer/open_in_blender.py"
  "cad/_static/viewer/index.html"
  # Each page's third-party notice, written by its build: the wheel redistributes what they inline.
  "cad/_static/viewer/THIRD_PARTY_LICENSES.txt"
  # The view core beside the page, its module served as any other file of the page.
  "cad/_static/viewer/libcad/manifest.json"
  # CAD in an agent host: the server's MCP endpoint and the one page it serves.
  "cad/_mcp/server.py"
  "cad/_mcp/tunnel.py"
  "cad/_static/mcp/shell.html"
  "cad/_static/mcp/app.js"
  "cad/_static/mcp/THIRD_PARTY_LICENSES.txt"
  # What an agent app starts: the CAD app served over stdio, which the cad-mcp command runs too.
  "cad/_mcp/stdio/__init__.py"
  "cad/_mcp/stdio/transport.py"
  "cad/_mcp/stdio/protocol.py"
  # libcad, which every kernel file is read with: its loader, OCCT's licence texts and the digest of the core's
  # sources. The native library is the wheel's platform's (below); the page's module is the page's build's, one copy,
  # with its manifest and the texts beside it.
  "cad/_libcad/__init__.py"
  "cad/_libcad/SOURCES"
  "cad/_static/viewer/libcad/manifest.json"
  "cad/_static/viewer/libcad/NOTICE.txt"
  "cad/_static/viewer/libcad/LICENSE_LGPL_21.txt"
  "cad/_static/viewer/libcad/OCCT_LGPL_EXCEPTION.txt"
  "cad/_libcad/licenses/NOTICE.txt"
  "cad/_libcad/licenses/LICENSE_LGPL_21.txt"
  "cad/_libcad/licenses/OCCT_LGPL_EXCEPTION.txt"
)
CAD_WHEELS=("$@")

rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"
BUILD_SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/wheel-build.XXXXXX")"
trap 'rm -rf "$BUILD_SCRATCH"' EXIT

# check PROJECT DISTRIBUTION TOP REQUIRED...: build packages/PROJECT's wheel, and hold it to the paths it
# must carry and to TOP (hold); then build it as the release does, its sdist and a wheel from that, which must hold
# the same files.
check() {
  local project="$1" distribution="$2" top="$3"
  local label="${project//\//-}"
  shift 3
  echo "Building the $project wheel for its content check..."
  "$PYTHON_BIN" "$SCRIPT_DIR/wheel_contents.py" stage "$REPO_ROOT/packages/$project" "$BUILD_SCRATCH/$project"
  "$PYTHON_BIN" -m build --wheel --outdir "$OUT_DIR" "$BUILD_SCRATCH/$project" >"$OUT_DIR/$label-build.log" 2>&1 || {
    echo "The $project wheel's build failed:" >&2
    tail -40 "$OUT_DIR/$label-build.log" >&2
    echo "" >&2
    echo "If this is a missing build backend, install it: $PYTHON_BIN -m pip install build" >&2
    exit 1
  }
  local wheels=("$OUT_DIR/$distribution"-[0-9]*.whl)
  if [ "${#wheels[@]}" -ne 1 ] || [ ! -f "${wheels[0]}" ]; then
    echo "No single $distribution wheel in $OUT_DIR" >&2
    exit 1
  fi
  wheel="${wheels[0]}"
  echo "Built $(basename "$wheel")"
  hold "$project" "$distribution" "$top" "$wheel" "$@"

  # The release's way: the sdist, and the wheel built from it (`python -m build`, no flag).
  local released="$BUILD_SCRATCH/released-$label"
  "$PYTHON_BIN" -m build --outdir "$released" "$BUILD_SCRATCH/$project" >"$OUT_DIR/$label-sdist-build.log" 2>&1 || {
    echo "The $project sdist, or the wheel built from it, failed:" >&2
    tail -40 "$OUT_DIR/$label-sdist-build.log" >&2
    exit 1
  }
  local from_sdist=("$released/$distribution"-[0-9]*.whl)
  "$PYTHON_BIN" -c "
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as zf:
    sys.stdout.write('\n'.join(sorted(zf.namelist())) + '\n')
" "${from_sdist[0]}" > "$OUT_DIR/$label-sdist-contents.txt"
  if ! diff -u "$listing" "$OUT_DIR/$label-sdist-contents.txt" >&2; then
    echo "The $project wheel built from its sdist differs from the one built from source (above):" >&2
    echo "the sdist leaves out what the wheel needs; check MANIFEST.in and the package data." >&2
    exit 1
  fi
}

# hold PROJECT DISTRIBUTION TOP WHEEL REQUIRED...: WHEEL carries the paths REQUIRED names, and beside its dist-info
# only TOP, the top-level entries it may hold (its packages, its .pth and module; none for an alias), and no
# engine test golden. Leaves its listing in $listing.
hold() {
  local project="$1" distribution="$2" top="$3" wheel="$4"
  local label="${project//\//-}"
  shift 4
  listing="$OUT_DIR/$label-$(basename "$wheel" .whl)-contents.txt"
  "$PYTHON_BIN" -c "
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as zf:
    sys.stdout.write('\n'.join(sorted(zf.namelist())) + '\n')
" "$wheel" > "$listing"

  local path missing=""
  for path in "$@"; do
    if ! grep -Fxq "$path" "$listing"; then
      missing="$missing  - $path"$'\n'
    fi
  done
  if [ -n "$missing" ]; then
    echo "" >&2
    echo "The $project wheel is missing required files:" >&2
    printf '%s' "$missing" >&2
    echo "Wheel listing: $listing" >&2
    echo "Check [tool.setuptools.packages.find] and [tool.setuptools.package-data] in packages/$project/pyproject.toml." >&2
    exit 1
  fi

  # Its own packages alone: a package another distribution ships, in this one too, is two copies of one
  # module on a user's path.
  local strays own="${distribution}-[^/]*\.dist-info"
  [ -z "$top" ] || own="$top|$own"
  strays="$(sed 's|/.*||' "$listing" | sort -u | grep -Ev "^(${own})$" || true)"
  if [ -n "$strays" ]; then
    echo "The $project wheel carries what is not its own: $(echo $strays)" >&2
    exit 1
  fi

  # The engine's test goldens (pictures and payloads its tests compare against) are the tests'
  # own and never ship: a wheel that carries one carries a fixture a user never reads.
  local shipped_goldens
  shipped_goldens="$(grep -E '^cad(_server)?/engine/.*(golden|\.png$)' "$listing" || true)"
  if [ -n "$shipped_goldens" ]; then
    echo "The $project wheel ships engine test goldens:" >&2
    printf '%s\n' "$shipped_goldens" >&2
    exit 1
  fi
}

# An alias, packages/aliases/PROJECT: its dist-info alone, and cad at the release (a project that declares
# the alias gets cad), its extras cad's `build123d` extra under each name it keeps (`build123d`, and for
# cadgen `kernel` too, its 0.8 spelling), and the commands it shipped until 0.11.11, each the entry point cad
# runs (cad-server's `cad`, which cad declares too, the same script; cad-mcp's `cad-mcp`): uv makes a tool only of
# the commands of the package it names, so a uv tool installed as cad-server keeps its `cad` at an upgrade.
check_alias() {
  local project="$1" distribution="$2" extras="$3" scripts="$4"
  check "aliases/$project" "$distribution" ""
  "$PYTHON_BIN" - "$wheel" "$(tr -d '[:space:]' < "$REPO_ROOT/VERSION")" "$extras" "$scripts" <<'PY'
import configparser, sys, zipfile

wheel, version, extras, scripts = sys.argv[1], sys.argv[2], sys.argv[3].split(), sys.argv[4].split()
with zipfile.ZipFile(wheel) as archive:
    names = archive.namelist()
    metadata = [archive.read(name).decode() for name in names if name.endswith(".dist-info/METADATA")]
    points = [archive.read(name).decode() for name in names if name.endswith(".dist-info/entry_points.txt")]
requires = [line for text in metadata for line in text.splitlines() if line.startswith("Requires-Dist:")]
wanted = [f"Requires-Dist: cad=={version}",
          *(f'Requires-Dist: cad[build123d]=={version}; extra == "{extra}"' for extra in extras)]
if requires != wanted:
    sys.exit(f"{wheel} requires {requires or 'nothing'}, not cad at the release and its build123d extra "
             f"({wanted}) alone")
parser = configparser.ConfigParser(delimiters=("=",))
parser.optionxform = str
for text in points:
    parser.read_string(text)
declared = dict(parser["console_scripts"]) if parser.has_section("console_scripts") else {}
wanted = dict(script.split("=", 1) for script in scripts)
if {name: target.strip() for name, target in declared.items()} != wanted:
    sys.exit(f"{wheel} declares the commands {declared}, not {wanted}")
PY
}

check_alias cad-server cad_server "" "cad=cad._cli:main"
check_alias cad-mcp cad_mcp "" "cad-mcp=cad._mcp.stdio.transport:main"
check_alias cadgen cadgen "build123d kernel" ""
# cad's: the wheels given, else one built here for this machine (wheel_contents.py build, the core laid in).
if [ "${#CAD_WHEELS[@]}" -eq 0 ]; then
  echo "Building the cad wheel for its content check..."
  built="$("$PYTHON_BIN" "$SCRIPT_DIR/wheel_contents.py" build "$OUT_DIR" 2>"$OUT_DIR/cad-build.log")" || {
    echo "The cad wheel's build failed:" >&2
    tail -40 "$OUT_DIR/cad-build.log" >&2
    exit 1
  }
  CAD_WHEELS=("$built")
  echo "Built $(basename "$built")"
fi

# No sdist of cad ships (it holds no core): one built anyway makes no wheel, and says why in one line, rather than a
# cad that reads no file.
"$PYTHON_BIN" "$SCRIPT_DIR/wheel_contents.py" stage "$REPO_ROOT/packages/cad" "$BUILD_SCRATCH/cad-sdist"
if "$PYTHON_BIN" -m build --outdir "$BUILD_SCRATCH/cad-sdist-out" "$BUILD_SCRATCH/cad-sdist" >"$OUT_DIR/cad-sdist-build.log" 2>&1; then
  echo "A wheel of cad built from its sdist, which holds no native library, was not refused:" >&2
  ls "$BUILD_SCRATCH/cad-sdist-out" >&2
  exit 1
fi
grep -q "cad's wheel carries libcad's native library" "$OUT_DIR/cad-sdist-build.log" || {
  echo "A wheel of cad built from its sdist failed, but not with setup.py's line on the native library:" >&2
  tail -20 "$OUT_DIR/cad-sdist-build.log" >&2
  exit 1
}

version="$(tr -d '[:space:]' < "$REPO_ROOT/VERSION")"
for wheel in "${CAD_WHEELS[@]}"; do
  [ -f "$wheel" ] || { echo "No cad wheel at $wheel" >&2; exit 1; }
  case "$(basename "$wheel")" in
    cad-"$version"-py3-none-*linux*.whl) library=libcad.so ;;
    cad-"$version"-py3-none-macosx_*.whl) library=libcad.dylib ;;
    cad-"$version"-py3-none-win_*.whl) library=libcad.dll ;;
    *) echo "$(basename "$wheel") is no platform's wheel of cad $version (VERSION)" >&2; exit 1 ;;
  esac
  hold cad cad "cad|cadgen|cad_server|cad\.pth|cad\.start" "$wheel" "${REQUIRED[@]}" "cad/_libcad/$library"
  others="$(grep -E '^cad/_libcad/libcad\.(so|dylib|dll)$' "$listing" | grep -Fxv "cad/_libcad/$library" || true)"
  if [ -n "$others" ]; then
    echo "$(basename "$wheel") carries another platform's library beside its own: $others" >&2
    exit 1
  fi

  # The server's runtime. A nested-glob failure usually loses MANY files at once rather than one, so
  # report the count too: it distinguishes "one file moved" from "package-data is not matching".
  runtime_count="$(grep -c '^cad/_static/' "$listing" || true)"

  # The runtime is exactly the stages the bundler builds: an entry beside them (a folder a retired
  # stage left in a checkout, which package-data ships whole) is a file the wheel carries that
  # nothing builds, and the byte comparison below would pass it, since it is in the source too.
  expected_runtime="$("$REPO_ROOT/scripts/bundle/pages.sh" --print-outputs | sed 's|.*/||' | sort -u)"
  shipped_runtime="$(sed -n 's|^cad/_static/\([^/]*\).*|\1|p' "$listing" | sort -u)"
  if [ "$shipped_runtime" != "$expected_runtime" ]; then
    echo "The cad wheel's cad/_static holds $(echo $shipped_runtime); the bundler builds $(echo $expected_runtime)." >&2
    echo "Rebuild it with scripts/bundle/bundle.sh, which removes what no stage builds." >&2
    exit 1
  fi

  "$PYTHON_BIN" "$SCRIPT_DIR/wheel_contents.py" verify "$wheel" "$REPO_ROOT/packages/cad"

  # The core it carries: requires no libcad (no index holds one), says the licence of what it carries, carries no
  # second copy of the page's module (cad/_libcad/modules), and the module the page's manifest names is the bytes
  # its SHA-256 says, this tree's build of it (packages/libcad/dist/libcad.wasm), loaded as the page loads it (the ABI the page's host speaks,
  # every function it declares: packages/libcad/tools/modules.mjs), built from this tree's core
  # (packages/libcad/scripts/sources.py).
  modules="$BUILD_SCRATCH/modules-$(basename "$wheel" .whl)"
  mkdir -p "$modules"
  "$PYTHON_BIN" - "$wheel" "$modules" "$("$PYTHON_BIN" "$REPO_ROOT/packages/libcad/scripts/sources.py")" \
  "$REPO_ROOT/packages/libcad/dist/libcad.wasm" <<'PY' || exit 1
import hashlib, json, sys, zipfile
wheel, out, sources, built = sys.argv[1:5]
folder = "cad/_static/viewer/libcad/"
with zipfile.ZipFile(wheel) as archive:
    names = set(archive.namelist())
    metadata = next(archive.read(name).decode() for name in names if name.endswith(".dist-info/METADATA"))
    headers = metadata.split("\n\n", 1)[0].splitlines()
    pins = [line for line in headers if line.replace("_", "-").lower().startswith("requires-dist: libcad")]
    if pins:
        sys.exit(f"{wheel} requires {pins}: cad carries the core itself, and no index holds a libcad")
    if "License-Expression: MIT AND LGPL-2.1-only WITH OCCT-exception-1.0" not in headers:
        sys.exit(f"{wheel}'s licence is not what it carries: {[line for line in headers if line.startswith('License')]}")
    texts = [line for line in headers if line.startswith("License-File:")]
    if not any(line.endswith("LICENSE_LGPL_21.txt") for line in texts):
        sys.exit(f"{wheel}'s metadata names no LGPL text among its licence files: {texts}")
    second = sorted(name for name in names if name.startswith("cad/_libcad/modules/"))
    if second:
        sys.exit(f"{wheel} carries a second copy of the page's module: {second}")
    entry = json.loads(archive.read(folder + "manifest.json"))["module"]
    if folder + entry["wasm"] not in names:
        sys.exit(f"{wheel}'s {folder}manifest.json names {entry['wasm']}, which it does not carry")
    data = archive.read(folder + entry["wasm"])
    if hashlib.sha256(data).hexdigest() != entry["sha256"] or len(data) != entry["bytes"]:
        sys.exit(f"{wheel}'s {entry['wasm']} is not the module its manifest names")
    if data != open(built, "rb").read():
        sys.exit(f"{wheel}'s {entry['wasm']} is not this tree's build of the module, {built}")
    carried = archive.read("cad/_libcad/SOURCES").decode().strip()
    if carried != sources:
        sys.exit(f"{wheel} carries the core sources' digest {carried}, not this tree's {sources}")
    open(f"{out}/libcad.wasm", "wb").write(data)
PY
  node "$REPO_ROOT/packages/libcad/tools/modules.mjs" "$modules/libcad.wasm" || {
    echo "$(basename "$wheel")'s module is not the one the page loads (above): rebuild it with packages/libcad/scripts/core.sh." >&2
    exit 1
  }
  echo "$(basename "$wheel") carries its own packages, its runtime ($runtime_count entries under cad/_static) and the core: $library, the page's module, the licence texts and the sources' digest."
done
echo "The aliases' wheels carry their dist-info alone, only cad at the release, each the same built from its sdist; a wheel of cad from its sdist is refused."
if [ "$KEEP_WHEEL" != "1" ]; then
  rm -rf "$OUT_DIR"
fi
