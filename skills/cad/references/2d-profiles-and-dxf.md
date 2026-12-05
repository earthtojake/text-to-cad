# 2D profiles and DXF

Read this file when the person asks for a 2D profile, outline, template, gasket, panel, flat
pattern or a laser, plasma, waterjet or routing cut layout, for a DXF file, or to open or review an
existing `.dxf`. Whether a cut file is ready for a shop is the sheet-metal review's
[Cut files (DXF)](manufacturing-sheet-metal.md#cut-files-dxf).

## Contents

- [A drawing is a model](#a-drawing-is-a-model)
- [Flat patterns, kerf and curves](#flat-patterns-kerf-and-curves)
- [Check a drawing](#check-a-drawing)
- [See a drawing](#see-a-drawing)

## A drawing is a model

A drawing is a `@xbf` that returns build123d 2D geometry on z=0 (a sketch, a face, wires or
edges). Exporting its document to a `.dxf` runs the drawing checks and writes the file, which is
the one the viewer and `cad snapshot` draw and a cutting service gets.

```python
import build123d as bd
from cad import xbf

HOLE_D = 4.5


@xbf
def gasket():
    with bd.BuildSketch() as cut:
        bd.Rectangle(60, 40)
        bd.Circle(HOLE_D / 2, mode=bd.Mode.SUBTRACT)
    return cut.sketch          # one shape: the CUT layer


if __name__ == "__main__":
    gasket()
```

```bash
cad run src/gasket.py                              # saves src/gasket.xbf
cad export src/gasket.xbf DXF/gasket.dxf     # runs the drawing checks, then writes
```

- **One shape is one layer, `CUT`.** For more than one CAM operation, return a `Compound` of
  labelled children, each label its layer. Children sharing a label share a layer, and several
  shapes make one part of a layer as `bd.Compound([a, b], label="ENGRAVE")`:

  ```python
  profile, text = cut.sketch, mark.sketch        # mark: a sketch of bd.Text("REV B", font_size=6)
  profile.label, text.label = "CUT", "ENGRAVE"
  return bd.Compound(children=[profile, text], label="drawing")
  ```

- **A layer's name says what it is for**, by its whole words: `bend` or `fold` is a bend layer,
  `engrave` or `etch` a marking layer, `ref`, `note`, `construction`, `dim`, `center`, `hidden`
  and the like a reference layer, and any other name a cut layer, whose profiles must close. A
  name may not hold any of `<>/\":;?*|=` or a backtick, and an unlabelled child is a cut layer
  of its own (`part2`).
- **Planar means 2D, on z=0, at 1:1, in millimetres** (`$INSUNITS` is set for you). The export
  refuses a document holding a solid (`bracket.xbf is 3D: a DXF is drawn from 2D geometry a model
  returns`) and an edge with any point off z=0, by its element name. A face taken from a solid
  sits at that solid's height: move it down (`bd.Pos(0, 0, -z) * face`).
- **Text** is `bd.Text(...)`, written as outlines on a marking layer, never a DXF `TEXT` entity:
  cut and marking toolchains consume geometry.
- **A refused drawing writes nothing** (exit 2, naming what it refused), and neither does any
  other file of the same export. An unchanged drawing exports the same bytes, and the file is
  left as it was.

A drawing gets a script of its own beside the geometry it derives from, with its own stem
(`bracket_drawing.py` beside `bracket.py`), and composes models, never the reverse. `exports.py`
writes a drawing's file as it writes any other ([exports](exports.md#standing-deliverables-exportspy)).
An existing `.dxf` needs no model: hand it straight to a snapshot or the viewer.

## Flat patterns, kerf and curves

Derive contours from the part's real topology rather than redrawing them; draw an outline by hand
only when there is no reliable 3D topology. The calls are build123d's own:

```python
"""Flat patterns of plate.py and bracket.py: their geometry reused, not redrawn."""

import build123d as bd
from cad import xbf

from bracket import sheet          # the bracket's BuildSheet: its sheet and its parameters
from plate import plate            # the models: importing builds nothing

KERF = 0.1                         # how far each edge moves: half the cut's width


@xbf
def plate_drawing():               # a flat plate: its top face, laid on z=0
    top = plate().shape.faces().filter_by(bd.Axis.Z).sort_by(bd.Axis.Z)[-1]
    return bd.offset(bd.Pos(0, 0, -top.center().Z) * top, amount=KERF)


@xbf
def bracket_drawing():             # a bent part, unfolded, its bend lines on a layer for each way they fold
    shell, parameters = sheet()
    flat, face_map = bd.unfold(shell, parameters, align=bd.Align.MIN)
    bends = [face_map[face] for face in flat.faces() if face_map[face].is_bend]  # before clean merges them
    cut = flat.clean()
    cut.label = "CUT"
    up = bd.Compound([b.bend_line for b in bends if b.up], label="BEND_UP")
    down = bd.Compound([b.bend_line for b in bends if not b.up], label="BEND_DOWN")
    return bd.Compound(children=[cut, up, down])


if __name__ == "__main__":
    plate_drawing()
    bracket_drawing()
```

- **A flat plate's profile is one of its faces**, selected by what it is and laid on z=0:
  `bd.Pos(0, 0, -z) * face` for a face parallel to XY, `bd.Plane(face).to_local_coords(face)` for
  any planar face, by its own plane. A vendor STEP with no source is read with `step.read(path)`
  and flattened the same way ([inputs](model-contract.md#inputs)).
- **A bent part is `bd.unfold(shell, parameters)`** of the sheet it was folded from
  ([sheet metal](manufacturing-sheet-metal.md#design-it)), each bend unrolled by its bend allowance
  with the shop's K-factor ([sheet metal](manufacturing-sheet-metal.md#review-the-part)): faces laid
  flat one by one land on top of each other and are no blank. Its face map gives each bend's angle,
  radius, direction (`up`: toward +Z as the blank lies) and centre line. A part that is only a solid
  (a STEP) unfolds the same way from `shell, _, t = bd.sheet_shells(solid)` with
  `bd.SheetMetalParameters(thickness=t, k_factor=K)`. A bend layer (above) is written dashed.
- **Kerf is `bd.offset(profile, amount=...)`**, never hand-offset coordinates. Positive grows the
  profile (cut outside the line) and shrinks its holes, and the amount is how far each edge moves.
  It rounds the outer corners unless `kind=bd.Kind.INTERSECTION`, and a negative amount at or
  beyond half the narrowest feature consumes the profile and raises.
- **Curves stay curves.** Each edge is written as one entity, so a filleted corner exports as an
  `ARC` and a hole as a `CIRCLE`, offset included.

## Check a drawing

| The change | Check it with |
| --- | --- |
| Any drawing | `cad export`: the drawing checks run on the document it is about to write |
| A dimension the person gave | A targeted `ezdxf` read of the exported `.dxf` (below): extents, a circle's radius, counts by layer |
| Layout, layers, marking | `cad snapshot` of the exported file ([below](#see-a-drawing)) |
| A file from elsewhere | `validate_dxf_file` (below), then the same reads |

Every DXF export runs the drawing checks, and an error refuses the file, naming the check
(`[error] open_cut_profile: cut layer 'CUT' has segment endpoints that do not close a loop ...`):
units are set, nothing is drawn twice (an exact duplicate is a double cut), no entity has zero
length, every cut profile closes (polylines, circles, and chains of lines, arcs and splines), and
something is drawn.

`cad inspect` takes no `.dxf`: read one with `ezdxf`, which comes with the build123d
integration, in a script run by `cad run`. Such a script gets that integration by importing
build123d or, as here, by naming it in its header; one that imports `ezdxf` alone runs without
it (`No module named 'ezdxf'`):

```python
# /// script
# dependencies = ["cad[build123d]"]
# ///
import ezdxf
from ezdxf import bbox
from cad.engine.export.dxf import validate_dxf_file

for finding in validate_dxf_file("DXF/gasket.dxf"):     # the drawing checks, on any .dxf
    print(finding.render())

doc = ezdxf.readfile("DXF/gasket.dxf")
msp = doc.modelspace()
print(doc.header.get("$INSUNITS"), bbox.extents(msp).size)   # 4 is millimetres
cut = msp.query('*[layer=="CUT"]')
holes = msp.query('CIRCLE[layer=="CUT"]')
print(len(cut), sorted(round(c.dxf.radius * 2, 3) for c in holes))
```

The checks establish that the file is well formed as a cut layout, not that a shop can cut it:
overlapping or partly coincident curves, small features, kerf and the shop's rules are the
[cut-file review](manufacturing-sheet-metal.md#cut-files-dxf).

## See a drawing

```bash
cad snapshot DXF/gasket.dxf tmp/gasket.png
```

`cad snapshot` draws a drawing the way the viewer does: whole, from above,
fitted with a margin, in the pens the file declares (an entity with no pen of its own takes the
paper's ink), on white paper. `--size-profile`, `--width` and `--height` size it; `--camera`
takes a plan view (`{"position": [x, y, d], "target": [x, y, 0], "up": [0, 1, 0],
"orthographicHalfHeight": h}`, looking straight down), `--annotation` ink on the sheet and
`--measurements` dimensions; every other flag is refused by name, and what it does not draw
(an image's picture, 3D solids, what sits on a print layout) is named in a warning.

A drawing's model has a page, but it shows a flat face in the 3D viewer, with no pens or layers.
The drawing a person wants is the exported `.dxf`, which the viewer opens as a read-only 2D
drawing with its layers: show the `.dxf` when they ask to see the drawing, and give its path
otherwise.

A Quick Edit prompt from a drawing names what the person picked by entity handle
(`panel.dxf#h2F` is `doc.entitydb["2F"]` in ezdxf; anything a block reference draws is named by
its INSERT). Its packet's views are plan-view cameras and its ink is in drawing coordinates, on
the sheet. Draw what the person saw, each view with their ink on it, before editing:

```bash
cad snapshot --job '<packet>'                          # every view, each with the ink
cad snapshot DXF/panel.dxf tmp/view.png --annotation '<packet>' --camera authored
```
