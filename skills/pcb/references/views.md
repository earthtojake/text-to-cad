# Board and schematic views

Read this for what the person can see and pick on a board's or a schematic's page, when
a part's 3D model is missing, or to plot a board's layer, side or window yourself.

## Contents

- [The board view](#the-board-view)
- [3D and part models](#3d-and-part-models)
- [Board plots](#board-plots)
- [The schematic view](#the-schematic-view)
- [What the views approximate](#what-the-views-approximate)

## The board view

In the board's view, in 2D and in 3D, the person can pick, measure, draw on the board and send a
Quick Edit. Picking works as in KiCad: a part, pad, track, via, zone, rule area, text, dimension or
graphic, as KiCad's Selection Filter allows (locked items only when the person allows them), or
everything a box touches. A box that takes nothing names an area on the active layer
(`#F.Cu@x10y5..x20y15`). The person can also pick a schematic block the footprints record (by kind
on a board that records none), which picks every part in it, or a whole net. What the person picks
arrives as a reference ([checks](checks.md#references) says what each names and how to find it).

The person chooses how the board is drawn: which layers show and which is active (drawn on top), the
other layers shown, dimmed or hidden as in KiCad's high-contrast modes (the outline, drills and vias
through an active copper layer stay at full strength), the copper pours, the zones' and tracks'
opacity, the parts' 3D models, the side seen, 2D or 3D, and the display mode. That is the display,
which a Quick Edit does not carry. The board follows the app's theme: KiCad's
colours on the dark canvas, the same colours darkened to read on the light one.

## 3D and part models

In 3D the board is a slab whose two faces are drawn as the 2D view draws them, each part standing
on its 3D model. A pick there takes what the 2D view would take at that point of the face, or the
part whose body is in front of it. A shared board's page has no 3D: it draws the board in 2D alone.

A part's model is the STEP its footprint names, looked for only in these folders, in this order:

1. the board's folder (`${KIPRJMOD}`, and a relative name),
2. the folders `CAD_KICAD_3DMODELS` names (separated as `PATH` is),
3. KiCad's installed 3D library.

A name under any `${KICADn_3DMODEL_DIR}` is read in 2 and 3, a relative name the board's folder lacks
too, and a `.wrl` name as the `.step` or `.stp` beside it. `CAD_KICAD_3DMODELS` is read from the
server's environment, so set it before the server starts (`cad server stop`, then `cad server start`
with it set); a STEP or GLB export reads it from the command's environment. Where it names a KiCad
installation's `3dmodels` folder, that installation's stock symbol and footprint libraries are the
ones a project's library tables resolve to; otherwise the newest installed KiCad's are.

A part without a model stands as a block, and the viewer tells the person why:
VRML only, not found, outside the folders above, too large, not a STEP, embedded in the board, or
too many models. A STEP or GLB export (`cad export board.kicad_pcb board.step`, or `board.glb`) holds
exactly the models found, and its warning names the parts without one (a model file not found, or only in
VRML). `cad run kicad-cli` reads KiCad's library as KiCad does, where a `.wrl`
name needs its `.wrl` file (KiCad 10's library ships STEP alone), so prefer the typed export.

## Board plots

`cad run kicad-cli pcb export png` ([SKILL.md](../SKILL.md#look-at-it) has the front and the parts)
plots the board as KiCad's plotter draws it, on a transparent page the size of the board's own (A4 unless
it says otherwise): one PNG for each layer `-l` names, called `<board>-<layer>.png` after KiCad's layer
names (`F.SilkS` writes `board-F_Silkscreen.png`), each holding the `--cl` layers too. `--scale 0` fits the
board to the page; at the default scale 1 the page's corner is the board's (0, 0), and a board at negative
coordinates falls off it. The drawing sheet and its title block are drawn over the board unless a blank
sheet replaces them (one that does not load leaves KiCad's default in place). The back, as seen from below:

```bash
cad run kicad-cli pcb export png -l B.Cu --cl Edge.Cuts,B.SilkS --mirror --scale 0 --drawing-sheet tmp/blank.kicad_wks -o tmp/back/ board.kicad_pcb
```

Each takes about a second; the back's parts are `B.Fab`, `B.CrtYd`, `B.SilkS` with `--mirror`, and `pcb
export png --help` has the rest. A plot draws pours solid and their fill as saved (`--check-zones` refills
them first, in memory), and no net names, ratsnest, DRC markers or highlight: DRC and KiPy
([checks](checks.md#read-it)) say those. A `--mirror`ed plot draws the outline's arcs bent the wrong way:
judge the outline on the front.

There is no window option. For a closer look, plot the layers at 600 dpi, each its own file and
`Edge.Cuts` among them, and crop with this script, `crop.py`: it finds the outline's pixels in the
`Edge.Cuts` plot and maps the board's millimetres onto them (y down, the box an area reference `#@x0y0..x1y1`
names), the layers stacked in the order given:

```python
import sys
from PIL import Image
from cad import kicad_pcb
from kicode.proto.board.board_types_pb2 import BoardLayer

board, window, out, edge, *layers = sys.argv[1:]
x0, y0, x1, y1 = map(float, window.split(","))
with kicad_pcb.edit(board) as b:                           # changes nothing
    edges = b.get_item_bounding_box([s for s in b.get_shapes() if s.layer == BoardLayer.BL_Edge_Cuts])
left_mm, top_mm = min(e.pos.x for e in edges) / 1e6, min(e.pos.y for e in edges) / 1e6
right_mm = max(e.pos.x + e.size.x for e in edges) / 1e6    # KiCad's boxes, the line's width in them
left, top, right, _ = Image.open(edge).getbbox()           # the outline's pixels
scale = (right - left) / (right_mm - left_mm)              # pixels per millimetre
box = [round(v) for v in (left + (x0 - left_mm) * scale, top + (y0 - top_mm) * scale,
                          left + (x1 - left_mm) * scale, top + (y1 - top_mm) * scale)]
picture = Image.new("RGBA", (box[2] - box[0], box[3] - box[1]), "white")
for name in [*layers, edge]:
    picture.alpha_composite(Image.open(name).crop(box))
picture.save(out)
print(f"{out}: {scale:.0f} px/mm")
```

```bash
cad run kicad-cli pcb export png -l F.Cu,F.SilkS,Edge.Cuts --scale 0 --dpi 600 --drawing-sheet tmp/blank.kicad_wks -o tmp/win/ board.kicad_pcb
cad run crop.py board.kicad_pcb 6,10,18,22 tmp/u1.png tmp/win/board-Edge_Cuts.png tmp/win/board-F_Cu.png tmp/win/board-F_Silkscreen.png
```

The plot takes about 5 s and the crop 1 s; a 65 mm board comes out at 70 px/mm. 1200 dpi (15 s,
and a warning from Pillow) is about the most Pillow opens. A `--mirror`ed plot runs x from the right:
give the window's x as L + R − x, L and R the outline's left and right.

`cad run kicad-cli pcb render --side top -o tmp/top.png board.kicad_pcb` draws the board lit, in 3D
(about 1.5 s; `--side bottom`, `--rotate`): mask, silkscreen and pads in their colours, each part on its
3D model. A part whose model KiCad does not find is left out, unannounced (a STEP export names them:
[parts](parts.md#3d-models)).

## The schematic view

`cad viewer --json board.kicad_sch` opens a schematic a sheet at a time, and the person can pick,
measure, draw on it and send a Quick Edit as on a board. They move between sheets as in KiCad's
Hierarchy Navigator, into a sheet symbol and back up. Picking works as in KiCad: a symbol, pin,
wire, label, sheet, junction or no-connect, or everything a box touches. The person can also pick a
part or a whole net from any sheet; a part on another sheet shows that sheet.

Each pick arrives as a schematic reference (`#R1`, `#R1.2`, `#net:/MID`, `#sheet:/Power/`,
`#wire:<uuid>`; [schematic](schematic.md#references) says what each names). Each sheet is on KiCad's
default drawing sheet, as its schematic editor shows it, the title block filled from that sheet's own
(a project's own `.kicad_wks` is not drawn). ERC findings are not drawn: run `cad kicad erc`. The
person can export KiCad's PDF, SVGs, netlist and BOM from the viewer.

A Quick Edit names what was picked, not the sheet shown: to see it, plot the page of the sheet its
references are on ([schematic](schematic.md#look-at-it)).

## What the views approximate

The viewer draws the board as KiCad's PCB editor shows it: front copper active, pours at
60% and filled as the file saved them (refill in an edit to change that), pad numbers and net names on pads, vias and tracks, dimensions, no drawing sheet. Mask and paste
openings are approximate, lettering is stroke lettering, and KiCad's text markup (`~{RESET}`,
`IO_{3}`, `x^{2}`) is drawn as KiCad draws it; text boxes, tables and embedded images are not drawn.
KiCad's DRC and manufacturing exports stay authoritative for fabrication, and an enclosure is
designed against KiCad's STEP export, never a solid inferred from the 2D plot.
