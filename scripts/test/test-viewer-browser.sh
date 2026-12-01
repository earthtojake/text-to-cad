#!/usr/bin/env bash
# One self-contained browser gate for the viewer's format and camera
# contracts, for a model, a KiCad board, a schematic and a drawing shared by `cad share`
# and opened, with no engine running, from the share service, and for a drawing held in the page
# with no engine at all. It runs exactly what CI runs. The project, the
# engine daemon, the Viewer, the share service and the browser are all owned by
# this process.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
source "$SCRIPT_DIR/common.sh"
python_candidate="${VIEWER_PYTHON:-$PYTHON_BIN}"
PYTHON="$(command -v "$python_candidate" 2>/dev/null || true)"
RUNTIME="${VIEWER_RUNTIME_DIR:-$REPO_ROOT/packages/cad/src/cad_server/_runtime/viewer}"
HOST=127.0.0.1

# The checkout's own packages (common.sh's PACKAGE_SOURCES), ahead of whatever is installed.
for source in "${PACKAGE_SOURCES[@]}"; do
  sources="${sources:+$sources:}$REPO_ROOT/$source"
done
export PYTHONPATH="$sources${PYTHONPATH:+:$PYTHONPATH}"

if [ -z "$PYTHON" ] || ! "$PYTHON" -c 'import cad, cad_server' >/dev/null 2>&1; then
  echo "FAIL: ${python_candidate:-python} cannot import the server; set VIEWER_PYTHON to the test interpreter" >&2
  exit 1
fi
if [ ! -f "$RUNTIME/index.html" ]; then
  echo "FAIL: bundled Viewer missing at $RUNTIME; run scripts/bundle/bundle.sh first" >&2
  exit 1
fi

out_dir=""
only_gate=""
while [ "$#" -ne 0 ]; do
  case "$1" in
    --out|--only)
      if [ "$#" -lt 2 ] || [[ "$2" == --* ]] || [ -z "$2" ]; then
        echo "usage: $0 [--out SCREENSHOT_DIR] [--only GATE]" >&2
        exit 2
      fi
      if [ "$1" = "--out" ]; then out_dir="$2"; else only_gate="$2"; fi
      shift 2 ;;
    # --only: one gate while working on it: format, frame, camera, prompt, names, kicad, share, step-share, dxf-share, local.
    *) echo "usage: $0 [--out SCREENSHOT_DIR] [--only GATE]" >&2; exit 2 ;;
  esac
done
started_at="$(date +%s)"
# macOS Unix sockets have a 104-byte path limit. Keep the test's engine daemon's
# folder and child-process scratch paths short as well as private.
if [ "$(uname -s)" = "Darwin" ]; then
  project="$(mktemp -d /tmp/cvb.XXXXXX)"
  export TMPDIR="$project/tmp"
  mkdir -p "$TMPDIR"
else
  project="$(mktemp -d)"
fi
log="$(mktemp)"
viewer_pidfile="$project/viewer.pid"
# The model library every Viewer writes: the test's own, never the user's.
export CAD_STATE_DIR="$project/state"
# The engine that builds the fixtures and serves the STEP and .xbf ones to the page: this
# test's own daemon, one part meshed at a time, stopped on the way out.
export CAD_ENGINE_DIR="$project/engine" CAD_ENGINE_MESH=inline CAD_CACHE_DIR="$project/no-0.7-store"
export CAD_VIEWER_DIST="$RUNTIME"
share_pidfile="$project/share.pid"
cleanup() {
  "$PYTHON" -m cad_server.engine stop >/dev/null 2>&1 || true
  if [ -f "$share_pidfile" ]; then kill "$(cat "$share_pidfile")" 2>/dev/null || true; fi
  rm -rf "$project" "$log"
}
trap cleanup EXIT
# No command starts it: this checkout's server is started here, as a person or an agent starts one.
if ! (cd "$project" && "$PYTHON" -m cad_server.cli server start) >"$log" 2>&1; then
  echo "FAIL: this checkout's server did not start" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi

# The STEP the gates open: one cylinder, written by build123d's own STEP export, which the engine
# imports as it does any STEP it did not write. It is made here so that no CAD file is committed.
"$PYTHON" - "$project/smoke.step" <<'PY'
import sys

import build123d as bd

part = bd.Pos(42, 0, 2) * bd.Cylinder(3, 14)
part.label = "smoke"
bd.export_step(part, sys.argv[1])
PY
if ! head -1 "$project/smoke.step" | grep -q 'ISO-10303-21'; then
  echo "FAIL: the STEP fixture did not export" >&2
  exit 1
fi

# The mesh fixture is an export of the STEP fixture, by the engine.
if ! (cd "$project" && "$PYTHON" -m cad_server.engine export smoke.step smoke.stl) >"$log" 2>&1 \
   || [ ! -f "$project/smoke.stl" ]; then
  echo "FAIL: the mesh fixture did not export" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi

# The canonical STEP fixture is intentionally one part. A model places it twice to exercise
# the positive STEP assembly-tree capability, with no other CAD construction or any
# repository model dependency; its script goes once it is built.
cat > "$project/assembly_fixture.py" <<'ASSEMBLY'
from pathlib import Path

from cad.engine import read_step, step
import build123d as bd

HERE = Path(__file__).resolve().parent


@step(out="assembly.step")
def smoke_assembly():
    left = read_step(HERE / "smoke.step")
    left.label = "left_cylinder"
    right = left.moved(bd.Pos(10, 0, 0))
    right.label = "right_cylinder"
    return bd.Compound(children=[left, right], label="smoke_assembly")

if __name__ == "__main__":
    smoke_assembly()
ASSEMBLY

# A STEP model the camera gate saves a rebuilt revision over. Built from
# primitives, so it imports nothing.
cat > "$project/hinge.py" <<'HINGE'
from cad.engine import step
import build123d as bd


@step("hinge.step")
def hinge():
    base = bd.Box(20, 20, 4)
    base.label = "base"
    arm = bd.Pos(30, 0, 6) * bd.Box(56, 4, 4)
    arm.label = "arm"
    return bd.Compound(children=[base, arm], label="hinge")

if __name__ == "__main__":
    hinge()
HINGE
# A SECOND revision of the same model, with an arm long enough that the model
# no longer fits the frame the first one was fitted to. It is built into a
# dot-directory, which the explorer skips, so the model's folder still holds
# one hinge; the gate copies it over the first to stand in for a rebuild that a
# source edit saved while the model was open, and then the first one (kept there
# too) back over it, for a rebuild that shrinks the model.
# Each revision declares its output name, so the two revisions build side by
# side instead of one overwriting the other. Literal substitutions only: GNU and
# BSD sed do not spell a word boundary the same way.
sed -e 's/bd.Pos(30, 0, 6) \* bd.Box(56, 4, 4)/bd.Pos(80, 0, 6) * bd.Box(156, 4, 4)/' \
    -e 's/hinge()/hinge_grown()/g' \
    -e 's/"hinge.step"/"hinge_grown.step"/' \
  "$project/hinge.py" > "$project/hinge_grown.py"
if ! grep -q 'bd.Box(156, 4, 4)' "$project/hinge_grown.py" \
   || ! grep -q 'def hinge_grown()' "$project/hinge_grown.py"; then
  echo "FAIL: the grown hinge revision did not diverge from the first" >&2
  exit 1
fi

# The served project holds artifacts only: a model script beside them would
# enter the catalog as an entry of its own and change what the gates see. A build
# returns once every file it declares is on disk.
if ! (cd "$project" && "$PYTHON" assembly_fixture.py && "$PYTHON" hinge.py && "$PYTHON" hinge_grown.py \
        && mkdir -p .revision && mv hinge_grown.step .revision/hinge.step && cp hinge.step .revision/hinge-first.step \
        && rm assembly_fixture.py hinge.py hinge_grown.py) >"$log" 2>&1 \
   || [ ! -f "$project/assembly.step" ] || [ ! -f "$project/hinge.step" ]; then
  echo "FAIL: the STEP model fixtures did not build" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi

# An engine document: a plate with a hole and a peg placed on it, built as a model script runs
# (through this test's own engine daemon). Its script goes once it is built, as the hinge's does.
cat > "$project/smoke_xbf.py" <<'XBF'
import build123d as bd
from cad.engine import xbf


@xbf("smoke.xbf")
def smoke():
    plate = bd.Box(30, 20, 4) - bd.Cylinder(3, 10)
    plate.label = "plate"
    peg = bd.Pos(8, 0, 6) * bd.Cylinder(2, 8)
    peg.label = "peg"
    return bd.Compound(children=[plate, peg], label="smoke")

if __name__ == "__main__":
    smoke()
XBF
if ! (cd "$project" && "$PYTHON" smoke_xbf.py && rm smoke_xbf.py) >"$log" 2>&1 \
   || [ ! -f "$project/smoke.xbf" ]; then
  echo "FAIL: the engine document fixture did not build" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi

# The names gate's STEPs, whose products name nothing, so the engine names them by their file (`Path(file).stem`): one
# with two free shapes (its tree named by the stem, its roots stem1 and stem2) and one whose name has dots (its root
# the whole stem). Written by OCCT's own writer, their product names blanked, in a dot-directory a project's page
# skips. What the engine says of each (`cad inspect`'s root and `cad export`'s GLB) is the gate's to hold the page to.
mkdir -p "$project/.names"
if ! "$PYTHON" - "$project/.names" >"$log" 2>&1 <<'NAMES'
import re
import sys
from pathlib import Path

import build123d as bd
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDocStd import TDocStd_Document
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_DocumentTool

folder = Path(sys.argv[1])


def unnamed(path, shapes):
    document = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
    XCAFApp_Application.GetApplication_s().InitDocument(document)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(document.Main())
    for shape in shapes:
        tool.AddShape(shape.wrapped, False)
    writer = STEPCAFControl_Writer()
    writer.Transfer(document, STEPControl_AsIs)
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise SystemExit(f"{path} did not write")
    path.write_text(re.sub(r"PRODUCT\('[^']*','[^']*'", "PRODUCT('',''", path.read_text()))


unnamed(folder / "two roots.step", [bd.Box(10, 10, 10), bd.Pos(20, 0, 0) * bd.Cylinder(3, 8)])
unnamed(folder / "gear v1.5.step", [bd.Cylinder(8, 4)])
NAMES
then
  echo "FAIL: the names gate's STEPs did not write" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi

# And a model whose file's name has dots, `gear v1.5.xbf`, built as a model script runs, in the dot-directory:
# the page names it, its share and its exports as the engine does. Its page reads its .xbf alone, never its script.
cat > "$project/.names/gear v1.5.py" <<'GEAR'
import build123d as bd
from cad import xbf


@xbf("gear v1.5.xbf")
def gear():
    hub = bd.Cylinder(8, 4)
    pin = bd.Pos(12, 0, 0) * bd.Box(3, 3, 3)
    return bd.Compound(children=[hub, pin])


if __name__ == "__main__":
    gear()
GEAR
if ! (cd "$project/.names" && "$PYTHON" "gear v1.5.py") >"$log" 2>&1 || [ ! -f "$project/.names/gear v1.5.xbf" ]; then
  echo "FAIL: the names gate's dotted model did not build" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi

# A closed 20 x 12 outline on layer OUTLINE, written by ezdxf (the DXF library cad's export writes with), which the
# page draws by the view core: from the engine, from its share, and held in the page with no engine.
"$PYTHON" - "$project/smoke.dxf" <<'PY'
import sys

import ezdxf

document = ezdxf.new()
document.modelspace().add_lwpolyline([(-10, -6), (10, -6), (10, 6), (-10, 6)], close=True, dxfattribs={"layer": "OUTLINE"})
document.saveas(sys.argv[1])
PY

# A robot of two primitives and a link mesh file beside it, which the page reads by the name the engine lists it by.
cat > "$project/smoke.urdf" <<'URDF'
<?xml version="1.0"?>
<robot name="viewer_smoke">
  <link name="base">
    <visual><geometry><box size="0.10 0.08 0.02"/></geometry></visual>
  </link>
  <link name="arm">
    <visual><geometry><cylinder radius="0.012" length="0.10"/></geometry></visual>
  </link>
  <link name="tool">
    <visual><geometry><mesh filename="meshes/smoke_tool.stl" scale="0.001 0.001 0.001"/></geometry></visual>
  </link>
  <joint name="shoulder" type="revolute">
    <parent link="base"/><child link="arm"/>
    <origin xyz="0 0 0.06"/><axis xyz="0 1 0"/>
    <limit lower="-1.0" upper="1.0" effort="1" velocity="1"/>
  </joint>
  <joint name="wrist" type="fixed">
    <parent link="arm"/><child link="tool"/>
    <origin xyz="0 0 0.06"/>
  </joint>
</robot>
URDF
mkdir -p "$project/meshes"
"$PYTHON" - "$project/meshes/smoke_tool.stl" <<'PY'
import sys
from pathlib import Path

# A tetrahedron, millimetres, as ASCII STL.
corners = [(0, 0, 0), (20, 0, 0), (0, 20, 0), (0, 0, 20)]
faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
facets = "".join("facet normal 0 0 0\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in (corners[i] for i in face))
                 + "endloop\nendfacet\n" for face in faces)
Path(sys.argv[1]).write_bytes(f"solid tool\n{facets}endsolid tool\n".encode("ascii"))
PY

# A robot of its own project (a checkout's root) whose meshes the engine's page reads though a share of it would leave
# them out: one by an absolute path to a folder outside the project, and a GLB whose buffer is a file beside it.
mkdir -p "$project/reach/.git" "$project/reach/meshes" "$project/outside"
"$PYTHON" - "$project" <<'PY'
import json
import struct
import sys
from pathlib import Path

project = Path(sys.argv[1])
corners = [(0, 0, 0), (30, 0, 0), (0, 30, 0), (0, 0, 30)]
faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
facets = "".join("facet normal 0 0 0\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in (corners[i] for i in face))
                 + "endloop\nendfacet\n" for face in faces)
(project / "outside" / "reach_tool.stl").write_bytes(f"solid tool\n{facets}endsolid tool\n".encode("ascii"))
# A tetrahedron in metres, its positions and indices in hand.bin beside the GLB.
points = [(0.0, 0.0, 0.0), (0.04, 0.0, 0.0), (0.0, 0.04, 0.0), (0.0, 0.0, 0.04)]
indices = [i for face in faces for i in face]
data = b"".join(struct.pack("<3f", *point) for point in points) + struct.pack(f"<{len(indices)}H", *indices)
(project / "reach" / "meshes" / "hand.bin").write_bytes(data)
document = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "hand"}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
            "buffers": [{"uri": "hand.bin", "byteLength": len(data)}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 48}, {"buffer": 0, "byteOffset": 48, "byteLength": 24}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3", "min": [0, 0, 0], "max": [0.04, 0.04, 0.04]},
                          {"bufferView": 1, "componentType": 5123, "count": 12, "type": "SCALAR"}]}
text = json.dumps(document).encode("utf-8")
text += b" " * (-len(text) % 4)
(project / "reach" / "meshes" / "hand.glb").write_bytes(b"glTF" + struct.pack("<II", 2, 20 + len(text)) + struct.pack("<I", len(text))
                                                     + b"JSON" + text)
tool = (project / "outside" / "reach_tool.stl").as_posix()
(project / "reach" / "reach.urdf").write_bytes(f"""<?xml version="1.0"?>
<robot name="reach">
  <link name="base"><visual><geometry><box size="0.10 0.08 0.02"/></geometry></visual></link>
  <link name="tool"><visual><geometry><mesh filename="{tool}" scale="0.001 0.001 0.001"/></geometry></visual></link>
  <link name="hand"><visual><geometry><mesh filename="meshes/hand.glb"/></geometry></visual></link>
  <joint name="mount" type="fixed"><parent link="base"/><child link="tool"/><origin xyz="0 0 0.02"/></joint>
  <joint name="wrist" type="revolute"><parent link="base"/><child link="hand"/><origin xyz="0.04 0 0.02"/><axis xyz="0 0 1"/>
    <limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
</robot>
""".encode("utf-8"))
PY

# The parameters gate's model, a bar whose length is a parameter, in a dot-directory of its own: the gate changes its
# length on the engine's page and saves it, which writes its script and builds it again.
mkdir -p "$project/.params"
cat > "$project/.params/bar.py" <<'BAR'
import build123d as bd
from cad import xbf

length = xbf.param("length", 40.0, min=20, max=80, unit="mm")


@xbf
def bar():
    body = bd.Box(length, 10, 6)
    body.label = "bar"
    return body


if __name__ == "__main__":
    bar()
BAR
if ! (cd "$project/.params" && "$PYTHON" bar.py) >"$log" 2>&1 || [ ! -f "$project/.params/bar.xbf" ]; then
  echo "FAIL: the parameters gate's model did not build" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi
bar_id="$("$PYTHON" -c 'import sys; from cad.engine.ids import file_id; print(file_id(sys.argv[1]))' "$project/.params/bar.xbf")"

# The board gate's board: one STEP (an L, so a turn or a flip shows) under five footprints, three on top (turned 0, 90
# and 45 degrees) and two on the back (0 and 270), in a dot-directory a project's page skips.
if ! PYTHONPATH="$REPO_ROOT:$PYTHONPATH" "$PYTHON" - "$project/.boards" >"$log" 2>&1 <<'CHIPS'
import re
import sys
from pathlib import Path

import build123d as bd
from tests.python.support import kicad_board as kb

folder = Path(sys.argv[1])
(folder / "models").mkdir(parents=True, exist_ok=True)
chip = bd.Box(3, 1, 0.8, align=(bd.Align.MIN,) * 3) + bd.Box(1, 2, 0.8, align=(bd.Align.MIN,) * 3)
chip.label = "chip"
bd.export_step(chip, str(folder / "models" / "chip.step"))
model = '(model "${KIPRJMOD}/models/chip.step" (offset (xyz 0.2 0.1 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
body = kb._R0603.replace("ROT", "0").replace("NET1", "GND").replace("NET2", "LED")
footprints = []
for ref, at, turn, side in (("U1", "10 8", 0, "F"), ("U2", "18 8", 90, "F"), ("U3", "26 8", 45, "F"), ("U4", "10 20", 0, "B"), ("U5", "22 20", 270, "B")):
    footprint = kb._footprint("Package:Chip", at, turn, ref, "chip", body, model)
    if side == "B":
        footprint = re.sub(r'"F\.(Cu|Mask|Paste|SilkS|Fab|CrtYd)"', r'"B.\1"', footprint)
    footprints.append(footprint)
(folder / "chips.kicad_pcb").write_text(kb.BOARD.replace("  (gr_rect", "  " + "\n  ".join(footprints) + "\n  (gr_rect", 1))
CHIPS
then
  echo "FAIL: the board gate's board did not write" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi

# The failures gate's own copy of the engine document, which it writes again (a later version) while it is open.
mkdir -p "$project/.fail" && cp "$project/smoke.xbf" "$project/.fail/late.xbf"
# And a damaged copy the view core traps on as it opens it (the engine only remembers an .xbf it is given: the page
# reads its bytes), mutated as the core's own damaged-file tool mutates them, by the module the page is served.
if ! node "$SCRIPT_DIR/viewer-damaged-xbf.mjs" "$("$PYTHON" -c 'import cad_occt; print(cad_occt.modules() / "cad-occt.wasm")')" "$project/smoke.xbf" \
     "$project/.fail/damaged.xbf" >"$log" 2>&1; then
  echo "FAIL: no damaged engine document for the failures gate" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi

# The share gate's model: one part whose width is a parameter, built by the engine into its .xbf beside its script, in
# a dot-directory a project's page skips. A share carries the .xbf, and its script as its source.
mkdir -p "$project/.share"
cat > "$project/.share/plate.py" <<'PLATE'
import build123d as bd
from cad import xbf

width = xbf.param("width", 40.0, min=20, max=80, unit="mm")


@xbf
def plate():
    body = bd.Box(width, 30, 6) - bd.Pos(width / 4, 0, 0) * bd.Cylinder(4, 10)
    body.label = "plate"
    return body


if __name__ == "__main__":
    plate()
PLATE
if ! (cd "$project/.share" && "$PYTHON" plate.py) >"$log" 2>&1 || [ ! -f "$project/.share/plate.xbf" ]; then
  echo "FAIL: the share fixture's model did not build" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi

# The share fixture's model by its document id, its .xbf's: the prompt gate copies a Quick Edit of it from the
# engine's page, and the share gate compares the shared page's with it.
plate_id="$("$PYTHON" -c 'import sys; from cad.engine.ids import file_id; print(file_id(sys.argv[1]))' \
  "$project/.share/plate.xbf")"

# A KiCad board and schematic, the KiCad suite's test files, in a dot-directory a project's page skips: the board's
# LED stands on a STEP of its project's, its resistor on one it names and has not; the schematic draws a second
# sheet. The kicad gate opens each on the engine's page, which plots its project's files itself, and changes a sibling
# of each; each is shared as the model is, by `cad share` while the engine runs.
if ! PYTHONPATH="$REPO_ROOT:$PYTHONPATH" "$PYTHON" - "$project/.kicad" >"$log" 2>&1 <<'KICAD'
import sys
from pathlib import Path

from build123d import Box, export_step
from tests.python.support.kicad_board import BOARD, MODELS
from tests.python.support.kicad_schematic import write_schematic

folder = Path(sys.argv[1])
(folder / "blinky" / "models").mkdir(parents=True)
missing = '(model "${KIPRJMOD}/models/missing.step" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
(folder / "blinky" / "blinky.kicad_pcb").write_text(BOARD.replace(MODELS["R1"], missing), encoding="utf-8")
export_step(Box(1.6, 0.8, 0.6), str(folder / "blinky" / "models" / "led.step"))
write_schematic(folder / "divider")
KICAD
then
  echo "FAIL: the KiCad share fixtures did not write" >&2
  sed 's/^/    /' "$log" >&2
  exit 1
fi
# The share gate's share: the model, shared by its .xbf with `cad share --yes` as a person's agent shares one,
# against this checkout's share service run locally (apps/share/serve.mjs: the Worker itself, over Node's http, with
# stand-ins for its bucket and limiter), which serves the viewer's build as its deploy does: the one the bundle made
# (apps/web/dist), with the view core beside the page, which the server's runtime leaves to cad-occt. The command runs
# while the engine runs, which keeps the person's agreement and the share's record; the gate opens what it printed,
# the engine stopped.
share_args=()
if [ -z "$only_gate" ] || [ "$only_gate" = share ] || [ "$only_gate" = step-share ] || [ "$only_gate" = dxf-share ]; then
  share_assets="$REPO_ROOT/apps/web/dist"
  if [ ! -f "$share_assets/cad-occt/manifest.json" ]; then
    echo "FAIL: the viewer's build at $share_assets has no view core beside its page; run scripts/bundle/bundle.sh" >&2
    exit 1
  fi
  node "$REPO_ROOT/apps/share/serve.mjs" --port 0 --assets "$share_assets" >"$project/share.origin" 2>"$project/share.log" &
  echo "$!" >"$share_pidfile"
  for _ in $(seq 1 300); do
    [ -s "$project/share.origin" ] && break
    kill -0 "$(cat "$share_pidfile")" 2>/dev/null || break
    sleep 0.1
  done
  share_origin="$(head -1 "$project/share.origin" 2>/dev/null || true)"
  if [[ "$share_origin" != http://* ]]; then
    echo "FAIL: the share service did not start" >&2
    sed 's/^/    /' "$project/share.log" >&2
    exit 1
  fi
  if ! (cd "$project" && CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli share .share/plate.xbf --yes --json) \
       >"$project/share.json" 2>"$log"; then
    echo "FAIL: cad share did not share the fixture's model" >&2
    sed 's/^/    /' "$project/share.json" "$log" >&2
    exit 1
  fi
  # And again, unchanged and by its document's id, as an agent shares after each edit: the same file, the same
  # link, and nothing but the commit travels. The person's yes is this computer's now, so the command no longer
  # asks for it.
  if ! (cd "$project" && CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli share "$plate_id" --json) \
       >"$project/share-again.json" 2>"$log"; then
    echo "FAIL: cad share did not share the fixture's model again" >&2
    sed 's/^/    /' "$project/share-again.json" "$log" >&2
    exit 1
  fi
  # The model, as an agent on another computer takes it from the link (a state and a cache of their own: no record
  # of this share): `cad import` downloads the zip the service makes of the share's files and writes them into a
  # folder: the .xbf and its script, its source, the same bytes, and the run that builds it again, which it does not
  # run. On this computer, which shared it, the same command downloads nothing and says where its file already is.
  view_link="$("$PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["view"])' "$project/share.json")"
  if ! (cd "$project" && CAD_STATE_DIR="$project/elsewhere/state" CAD_CACHE_DIR="$project/elsewhere/cache" \
          CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli import "$view_link" "$project/imported" --json) \
       >"$project/import.json" 2>"$log" || ! cmp -s "$project/.share/plate.xbf" "$project/imported/plate.xbf" \
     || ! cmp -s "$project/.share/plate.py" "$project/imported/plate.py" \
     || [ "$(ls -A "$project/imported" | tr '\n' ' ')" != "plate.py plate.xbf " ] \
     || ! "$PYTHON" -c 'import json,sys; s=json.load(open(sys.argv[1]))["source"]; sys.exit(not (s and s["script"] == "plate.py" and s["run"]))' "$project/import.json"; then
    echo "FAIL: cad import did not write the shared model's .xbf and its source" >&2
    sed 's/^/    /' "$project/import.json" "$log" >&2
    exit 1
  fi
  if ! (cd "$project" && CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli import "$view_link" --json) \
       >"$project/import-here.json" 2>"$log" \
     || ! "$PYTHON" -c 'import json,sys; sys.exit(json.load(open(sys.argv[1])).get("local") is not True)' "$project/import-here.json"; then
    echo "FAIL: cad import of this computer's own share did not say where its file is" >&2
    sed 's/^/    /' "$project/import-here.json" "$log" >&2
    exit 1
  fi
  share_args=(--share "$project/share.json" --share-again "$project/share-again.json")
  for kicad in board:.kicad/blinky/blinky.kicad_pcb schematic:.kicad/divider/divider.kicad_sch; do
    if ! (cd "$project" && CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli share "${kicad#*:}" --json) \
         >"$project/share-${kicad%%:*}.json" 2>"$log"; then
      echo "FAIL: cad share did not share the fixture's KiCad ${kicad%%:*}" >&2
      sed 's/^/    /' "$project/share-${kicad%%:*}.json" "$log" >&2
      exit 1
    fi
  done
  share_args+=(--share-board "$project/share-board.json" --share-schematic "$project/share-schematic.json")
  # A STEP's share: its own file, read in the page by the view core, which writes its exports; the names gate's
  # two-root STEP, whose exports must name it as the engine's do.
  if ! (cd "$project" && CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli share ".names/two roots.step" --json) \
       >"$project/share-step.json" 2>"$log"; then
    echo "FAIL: cad share did not share the names gate's STEP" >&2
    sed 's/^/    /' "$project/share-step.json" "$log" >&2
    exit 1
  fi
  if ! (cd "$project" && CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli share ".names/gear v1.5.xbf" --json) \
       >"$project/share-dotted.json" 2>"$log"; then
    echo "FAIL: cad share did not share the names gate's dotted model" >&2
    sed 's/^/    /' "$project/share-dotted.json" "$log" >&2
    exit 1
  fi
  share_args+=(--share-step "$project/share-step.json,$project/share-dotted.json" --names "$project/names.json")
  # A DXF's share: its own file, drawn in the page by the view core; its files a file document's, which `cad import`
  # downloads as their zip and writes, the file byte for byte.
  if ! (cd "$project" && CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli share smoke.dxf --json) \
       >"$project/share-dxf.json" 2>"$log"; then
    echo "FAIL: cad share did not share the drawing" >&2
    sed 's/^/    /' "$project/share-dxf.json" "$log" >&2
    exit 1
  fi
  dxf_link="$("$PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["view"])' "$project/share-dxf.json")"
  if ! (cd "$project" && CAD_STATE_DIR="$project/elsewhere/state" CAD_CACHE_DIR="$project/elsewhere/cache" \
          CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli import "$dxf_link" "$project/imported-dxf" --json) \
       >"$project/import-dxf.json" 2>"$log" || ! cmp -s "$project/smoke.dxf" "$project/imported-dxf/smoke.dxf"; then
    echo "FAIL: cad import did not write the shared drawing's file" >&2
    sed 's/^/    /' "$project/import-dxf.json" "$log" >&2
    ls -R "$project/imported-dxf" >&2 || true
    exit 1
  fi
  share_args+=(--share-dxf "$project/share-dxf.json")
  # A robot's share: its files alone (its description and its link mesh), which the share's page resolves; `cad import`
  # writes them, each byte for byte.
  if ! (cd "$project" && CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli share smoke.urdf --json) \
       >"$project/share-robot.json" 2>"$log"; then
    echo "FAIL: cad share did not share the robot" >&2
    sed 's/^/    /' "$project/share-robot.json" "$log" >&2
    exit 1
  fi
  robot_link="$("$PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["view"])' "$project/share-robot.json")"
  if ! (cd "$project" && CAD_STATE_DIR="$project/elsewhere/state" CAD_CACHE_DIR="$project/elsewhere/cache" \
          CAD_SHARE_URL="$share_origin" "$PYTHON" -m cad_server.cli import "$robot_link" "$project/imported-robot" --json) \
       >"$project/import-robot.json" 2>"$log" || ! cmp -s "$project/smoke.urdf" "$project/imported-robot/smoke.urdf" \
       || ! cmp -s "$project/meshes/smoke_tool.stl" "$project/imported-robot/meshes/smoke_tool.stl"; then
    echo "FAIL: cad import did not write the shared robot's files" >&2
    sed 's/^/    /' "$project/import-robot.json" "$log" >&2
    ls -R "$project/imported-robot" >&2 || true
    exit 1
  fi
  share_args+=(--share-robot "$project/share-robot.json")
fi

# What the engine names each of the names gate's STEPs: its root (`cad inspect`) and its GLB's scene, roots and their
# children (`cad export`), which the page's tree and the share's exports must name alike.
for named in "two roots.step" "gear v1.5.step" "gear v1.5.xbf"; do
  if ! (cd "$project/.names" && "$PYTHON" -m cad_server.cli inspect "$named" --json >"$named.inspect.json" \
          && "$PYTHON" -m cad_server.cli export "$named" "$named.engine.glb" --json >/dev/null) 2>"$log"; then
    echo "FAIL: the engine did not inspect and export $named" >&2
    sed 's/^/    /' "$log" >&2
    exit 1
  fi
done
"$PYTHON" - "$project/.names" >"$project/names.json" <<'NAMED'
import json
import struct
import sys
from pathlib import Path

folder = Path(sys.argv[1])
found = []
for stem in ("two roots.step", "gear v1.5.step", "gear v1.5.xbf"):
    glb = (folder / f"{stem}.engine.glb").read_bytes()
    length = struct.unpack_from("<I", glb, 12)[0]
    gltf = json.loads(glb[20:20 + length])
    scene = gltf["scenes"][gltf.get("scene", 0)]
    nodes = gltf["nodes"]
    found.append({"file": f".names/{stem}", "root": json.loads((folder / f"{stem}.inspect.json").read_text())["summary"]["parts"]["root"],
                  "glb": {"scene": scene.get("name"), "roots": [nodes[at].get("name") for at in scene["nodes"]],
                          "children": [[nodes[child].get("name") for child in nodes[at].get("children", [])] for at in scene["nodes"]]}})
print(json.dumps(found))
NAMED

(cd "$project" && "$PYTHON" -m cad_server.viewer --json) >"$log"
url="$("$PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["apiUrl"])' "$log")"
export VIEWER_TEST_TOKEN="$("$PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["token"])' "$log")"
e2e_args=(--dir "$project" --url "$url" --plate "$plate_id" --prompt "$project/prompt-local.txt" --names "$project/names.json" --python "$PYTHON" --bar "$bar_id")
# (An empty array expanded under `set -u` is an error in the bash macOS ships, hence the `+`.)
shared_args=(--prompt "$project/prompt-local.txt" ${share_args[@]+"${share_args[@]}"})
[ -n "$out_dir" ] && e2e_args+=(--out "$out_dir") && shared_args+=(--out "$out_dir")
[ -n "$only_gate" ] && e2e_args+=(--only "$only_gate") && shared_args+=(--only "$only_gate")
echo "  [setup] $(( $(date +%s) - started_at ))s to fixtures, viewer and port"
if [ "$only_gate" != share ] && [ "$only_gate" != step-share ] && [ "$only_gate" != dxf-share ]; then
  node "$REPO_ROOT/tests/browser/viewer-e2e.mjs" "${e2e_args[@]}"
fi
# The share gates run with no engine: the server is stopped first, and the page has only the share service.
if [ -z "$only_gate" ] || [ "$only_gate" = share ] || [ "$only_gate" = step-share ] || [ "$only_gate" = dxf-share ]; then
  "$PYTHON" -m cad_server.engine stop >/dev/null 2>&1 || true
  node "$REPO_ROOT/tests/browser/viewer-e2e.mjs" "${shared_args[@]}"
fi
