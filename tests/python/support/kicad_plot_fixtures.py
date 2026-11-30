"""The KiCad files the JavaScript plotter's parity fixtures are made of: small boards and schematics that
between them reach what the plotters draw.

``packages/core/src/lib/kicad/harness/fixtures/`` holds each fixture's files as written here and the
payload the engine's plotter makes of them, and ``tests/python/packages/cad/test_kicad_plot_parity.py``
holds both current. The fixtures:

- ``blinky``: the suite's test board (``kicad_board.BOARD``, KiCad 11's format: footprints placed by
  ``(transform ...)``, a saved pour, through-hole and roundrect pads, a via, the ratsnest);
- ``look``: the comb-shaped custom pad and the stack-up (``kicad_look_board.LOOK_BOARD``, KiCad 8, placed by
  ``(at ...)``);
- ``parts``: KiCad 9's format, beside a ``.kicad_pro`` that gives net classes (by assignment and by
  pattern) and a text variable: a pad of every shape (rect, roundrect, chamfered, oval, circle, trapezoid,
  custom with a hull clearance), a slotted and an unplated hole, a part turned 45 degrees and a part on the
  back, tracks and an arc, through, blind and micro vias (one with no drill, its class's), a hatched pour,
  a rule area and a teardrop, every graphic (line, rectangle, circle, arc, polygon, curve, a copper
  rectangle on a net), texts knocked out, mirrored, italic, on two lines and with markup and variables,
  and a dimension of each kind (aligned, orthogonal, leader, center, radial), on four coppers;
- ``legacy``: KiCad 5's format (``module``, ``fp_text reference``, ``%R``, a ``net_class``, a via with no
  drill, a dimension as KiCad 5 stored it, renamed copper layers);
- ``divider`` and ``busses``: the suite's two schematics (``kicad_schematic``): a root sheet and its child,
  and a bus into a child sheet;
- ``kitchen`` and ``vintage`` (``kicad_plot_schematics``): what the schematic reader and plotter handle besides,
  KiCad 9's format and KiCad 6's, and a page of what KiCad always writes left out.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

from tests.python.support.kicad_board import BOARD
from tests.python.support.kicad_look_board import LOOK_BOARD
from tests.python.support.kicad_plot_schematics import write_kitchen, write_odd, write_vintage
from tests.python.support.kicad_schematic import write_bus_schematic, write_schematic

__all__ = ["BOARDS", "SCHEMATICS", "canonical_tree", "fixture_files", "tree_digest"]

_FONT = "(effects (font (size 1 1) (thickness 0.15)))"


def _uuid(group: int, number: int) -> str:
    return f"{group:04x}0000-0000-4000-8000-{number:012x}"


def _pad(number: str, kind: str, shape: str, at: str, size: str, layers: str, net: str = "", extra: str = "") -> str:
    net_text = f' (net "{net}")' if net else ""
    return f'(pad "{number}" {kind} {shape} (at {at}) (size {size}) {extra}(layers {layers}){net_text})'


_FRONT = '"F.Cu" "F.Mask" "F.Paste"'

_U1 = "\n    ".join((
    f'(property "Reference" "U1" (at 0 -4 0) (layer "F.SilkS") (uuid "{_uuid(1, 1)}") {_FONT})',
    f'(property "Value" "PADS" (at 0 4 0) (layer "F.Fab") (uuid "{_uuid(1, 2)}") {_FONT})',
    f'(property "MPN" "PX-1" (at 0 5.5 0) (layer "F.Fab") (uuid "{_uuid(1, 3)}") {_FONT})',
    f'(fp_text user "${{REFERENCE}}/${{MPN}}" (at 0 -2.5 0) (layer "F.Fab") (uuid "{_uuid(1, 4)}") (effects (font (size 0.6 0.6) (thickness 0.09))))',
    _pad("1", "smd", "rect", "-4 -1.5", "1 1.2", _FRONT, "VCC"),
    _pad("2", "smd", "roundrect", "-2 -1.5", "1 1.2", _FRONT, "VCC", "(roundrect_rratio 0.25) (solder_mask_margin 0.1) "),
    _pad("3", "smd", "roundrect", "0 -1.5", "1 1.2", _FRONT, "SIG",
         "(roundrect_rratio 0) (chamfer_ratio 0.25) (chamfer top_left bottom_right) (solder_paste_margin_ratio -0.2) "),
    _pad("4", "smd", "oval", "2 -1.5 90", "1 1.8", _FRONT, "SIG", "(pintype \"no_connect\") "),
    _pad("5", "smd", "circle", "4 -1.5", "1 1", _FRONT, "GND", "(clearance 0.3) "),
    _pad("6", "smd", "trapezoid", "-4 1.5", "1.2 1", _FRONT, "GND", "(rect_delta 0 0.3) "),
    _pad("7", "smd", "custom", "-1 1.5", "0.5 0.5", '"F.Cu" "F.Mask"', "SIG",
         "(options (clearance convexhull) (anchor circle)) (primitives (gr_circle (center 0.6 0) (end 0.9 0) (width 0) (fill yes))"
         " (gr_rect (start -0.2 -0.2) (end 0.2 0.8) (width 0.1) (fill no))) "),
    _pad("8", "thru_hole", "oval", "2 1.5", "1.2 2", '"*.Cu" "*.Mask"', "GND", "(drill oval 0.6 1.2) (remove_unused_layers yes) (keep_end_layers yes) "),
    _pad("", "np_thru_hole", "circle", "4.2 1.5", "1.2 1.2", '"*.Cu" "*.Mask"', "", "(drill 1.2) "),
    _pad("9", "smd", "rect", "0 3", "0.6 0.6", _FRONT, "", "(pintype \"free\") "),
    f'(fp_line (start -5 -3) (end 5 -3) (stroke (width 0.12) (type solid)) (layer "F.SilkS") (uuid "{_uuid(1, 5)}"))',
    f'(fp_rect (start -5.5 -3.5) (end 5.5 3.5) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd") (uuid "{_uuid(1, 6)}"))',
))

_Q1 = "\n    ".join((
    f'(property "Reference" "Q1" (at 0 -2.5 45) (layer "F.SilkS") (uuid "{_uuid(2, 1)}") {_FONT})',
    f'(property "Value" "TURNED" (at 0 2.5 45) (layer "F.Fab") (uuid "{_uuid(2, 2)}") {_FONT})',
    f'(fp_text user "UNLOCKED" (at 0 0 225) (unlocked yes) (layer "F.Fab") (uuid "{_uuid(2, 3)}") {_FONT})',
    _pad("1", "smd", "roundrect", "-1 0 45", "0.8 1", _FRONT, "SIG", "(roundrect_rratio 0.25) "),
    _pad("2", "smd", "roundrect", "1 0 45", "0.8 1", _FRONT, "GND", "(roundrect_rratio 0.25) "),
    f'(fp_circle (center 0 0) (end 1.6 0) (stroke (width 0.1) (type solid)) (fill no) (layer "F.SilkS") (uuid "{_uuid(2, 4)}"))',
    f'(fp_arc (start -1.5 1.5) (mid 0 2.1) (end 1.5 1.5) (stroke (width 0.12) (type solid)) (layer "F.SilkS") (uuid "{_uuid(2, 5)}"))',
    f'(fp_poly (pts (xy -0.3 -1.9) (xy 0.3 -1.9) (xy 0 -1.4)) (stroke (width 0.05) (type solid)) (fill yes) (layer "F.SilkS") (uuid "{_uuid(2, 6)}"))',
    f'(fp_curve (pts (xy -1.5 -1.5) (xy -0.5 -2.5) (xy 0.5 -0.5) (xy 1.5 -1.5)) (stroke (width 0.1) (type solid)) (layer "F.Fab") (uuid "{_uuid(2, 7)}"))',
))

_B1 = "\n    ".join((
    f'(property "Reference" "B1" (at 0 -2 180) (layer "B.SilkS") (uuid "{_uuid(3, 1)}") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))',
    f'(property "Value" "UNDER" (at 0 2 180) (layer "B.Fab") (uuid "{_uuid(3, 2)}") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))',
    _pad("1", "smd", "rect", "-1.5 0 180", "1.2 1.4", '"B.Cu" "B.Mask" "B.Paste"', "VCC"),
    _pad("2", "smd", "rect", "1.5 0 180", "1.2 1.4", '"B.Cu" "B.Mask" "B.Paste"', "GND", "(solder_paste_margin -0.05) "),
    _pad("3", "thru_hole", "circle", "0 1.5 180", "1.4 1.4", '"*.Cu" "*.Mask"', "SIG", "(drill 0.7 (offset 0.1 0)) (zone_layer_connections \"In1.Cu\") (remove_unused_layers yes) "),
    f'(fp_line (start -2.5 -1.2) (end 2.5 -1.2) (stroke (width 0.12) (type solid)) (layer "B.SilkS") (uuid "{_uuid(3, 3)}"))',
))


def _footprint(name: str, layer: str, at: str, uid: str, body: str, extra: str = "") -> str:
    return f'  (footprint "{name}" (layer "{layer}") (uuid "{uid}") (at {at}){extra}\n    {body})'


def _dimension(body: str, text: str, at: str, uid: int) -> str:
    return (f'  (dimension {body} (layer "Dwgs.User") (uuid "{_uuid(9, uid)}")\n'
            f'    (gr_text "{text}" (at {at}) (layer "Dwgs.User") (uuid "{_uuid(9, uid + 100)}") {_FONT}))')


_STYLE = "(style (thickness 0.15) (arrow_length 1.27) (text_position_mode 0) (extension_height 0.58642) (extension_offset 0.5) keep_text_aligned)"

PARTS = "\n".join((
    '(kicad_pcb (version 20241229) (generator "pcbnew") (generator_version "9.0")',
    '  (general (thickness 1.6) (legacy_teardrops no))',
    '  (paper "A4")',
    '  (title_block (title "Parts") (date "2026-11-30") (rev "B") (company "Fixture Works") (comment 1 "every shape"))',
    '  (layers (0 "F.Cu" signal) (4 "In1.Cu" signal) (6 "In2.Cu" signal) (2 "B.Cu" signal)',
    '    (9 "F.Adhes" user "F.Adhesive") (11 "B.Adhes" user "B.Adhesive") (13 "F.Paste" user) (15 "B.Paste" user)',
    '    (5 "F.SilkS" user "F.Silkscreen") (7 "B.SilkS" user "B.Silkscreen") (1 "F.Mask" user) (3 "B.Mask" user)',
    '    (17 "Dwgs.User" user "User.Drawings") (19 "Cmts.User" user "User.Comments") (25 "Edge.Cuts" user) (27 "Margin" user)',
    '    (31 "F.CrtYd" user "F.Courtyard") (29 "B.CrtYd" user "B.Courtyard") (35 "F.Fab" user) (33 "B.Fab" user) (39 "User.1" user))',
    '  (setup (pad_to_mask_clearance 0.05) (pad_to_paste_clearance -0.02) (allow_soldermask_bridges_in_footprints no))',
    '  (net 0 "") (net 1 "VCC") (net 2 "GND") (net 3 "SIG") (net 4 "DATA{slash}CLK")',
    _footprint("fixture:Pads", "F.Cu", "12 10", _uuid(1, 0), _U1, ' (property "Sheetfile" "parts.kicad_sch")'),
    _footprint("fixture:Turned", "F.Cu", "32 10 45", _uuid(2, 0), _Q1),
    _footprint("fixture:Under", "B.Cu", "32 26 180", _uuid(3, 0), _B1, " (locked yes)"),
    # The outline: four lines, a cutout circle inside.
    *(f'  (gr_line (start {a}) (end {b}) (stroke (width 0.1) (type default)) (layer "Edge.Cuts") (uuid "{_uuid(4, n)}"))'
      for n, (a, b) in enumerate((("0 0", "50 0"), ("50 0", "50 36"), ("50 36", "0 36"), ("0 36", "0 0")), 1)),
    f'  (gr_circle (center 45 31) (end 46.5 31) (stroke (width 0.1) (type default)) (fill no) (layer "Edge.Cuts") (uuid "{_uuid(4, 5)}"))',
    # Graphics.
    f'  (gr_rect (start 2 28) (end 8 33) (stroke (width 0.15) (type solid)) (fill yes) (layer "F.SilkS") (uuid "{_uuid(5, 1)}"))',
    f'  (gr_arc (start 10 30) (mid 12 28) (end 14 30) (stroke (width 0.2) (type solid)) (layer "Cmts.User") (uuid "{_uuid(5, 2)}"))',
    f'  (gr_poly (pts (xy 16 28) (xy 20 28) (xy 18 32)) (stroke (width 0.1) (type solid)) (fill no) (layer "User.1") (uuid "{_uuid(5, 3)}"))',
    f'  (gr_curve (pts (xy 2 22) (xy 4 18) (xy 6 26) (xy 8 22)) (stroke (width 0.1) (type solid)) (layer "Dwgs.User") (uuid "{_uuid(5, 4)}"))',
    f'  (gr_rect (start 20 2) (end 23 4) (stroke (width 0) (type solid)) (fill yes) (layer "F.Cu") (net 3) (uuid "{_uuid(5, 5)}"))',
    f'  (gr_circle (center 26 3) (end 27 3) (stroke (width 0.1) (type solid)) (fill no) (layer "Margin") (locked yes) (uuid "{_uuid(5, 6)}"))',
    # Texts.
    f'  (gr_text "${{TITLE}} rev ${{REVISION}} ${{SHOP}} ${{NOPE}}" (at 25 1.5 0) (layer "F.SilkS") (uuid "{_uuid(6, 1)}") (effects (font (size 0.8 0.8) (thickness 0.12))))',
    f'  (gr_text "KNOCK" (at 12 20 0) (layer "F.SilkS" knockout) (uuid "{_uuid(6, 2)}") {_FONT})',
    f'  (gr_text "MIRROR" (at 12 33 0) (layer "B.SilkS") (uuid "{_uuid(6, 3)}") (effects (font (size 1 1) (thickness 0.15)) (justify mirror)))',
    f'  (gr_text "lean\\nTWO" (at 24 20 30) (layer "F.Fab") (uuid "{_uuid(6, 4)}") (effects (font (size 1 1) (thickness 0.1) italic) (justify left top)))',
    f'  (gr_text "~{{RST}} V_{{out}} x^{{2}}" (at 24 24 0) (layer "Dwgs.User") (uuid "{_uuid(6, 5)}") (effects (font (size 1 0.8) (bold yes)) (justify right bottom)))',
    f'  (gr_text "hidden" (at 24 26 0) (layer "Dwgs.User") (hide yes) (uuid "{_uuid(6, 6)}") {_FONT})',
    # Dimensions.
    _dimension(f'(type aligned) (pts (xy 2 12) (xy 10 16)) (height -2) {_STYLE}', "8.944 mm", "5.1 12.2 26.57", 1),
    _dimension(f'(type orthogonal) (pts (xy 2 6) (xy 9 8)) (height -2) (orientation 0) {_STYLE}', "7 mm", "5.5 3 0", 2),
    _dimension('(type leader) (pts (xy 40 2) (xy 44 5)) (style (thickness 0.1) (arrow_length 1) (text_frame 1) (extension_offset 0.3))',
               "NOTE", "46 5 0", 3),
    _dimension('(type center) (pts (xy 45 31) (xy 46 31)) (style (thickness 0.1) (arrow_length 1))', "", "45 31 0", 4),
    _dimension('(type radial) (pts (xy 45 31) (xy 46.5 31)) (leader_length 2) (style (thickness 0.1) (arrow_length 1))',
               "R1.5", "49 29 0", 5),
    # Copper: tracks, an arc, vias.
    f'  (segment (start 8 8.5) (end 22 8.5) (width 0.25) (layer "F.Cu") (net 1) (uuid "{_uuid(7, 1)}"))',
    f'  (segment (start 22 8.5) (end 30 20) (width 0.4) (layer "In1.Cu") (net 3) (locked yes) (uuid "{_uuid(7, 2)}"))',
    f'  (arc (start 30 20) (mid 33 21) (end 34 24) (width 0.3) (layer "B.Cu") (net 3) (uuid "{_uuid(7, 3)}"))',
    f'  (segment (start 14 11.5) (end 18 14) (width 0.2) (layer "F.Cu") (net 4) (uuid "{_uuid(7, 4)}"))',
    f'  (via (at 22 8.5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 3) (uuid "{_uuid(7, 5)}"))',
    f'  (via blind (at 18 14) (size 0.5) (drill 0.2) (layers "F.Cu" "In1.Cu") (net 4) (uuid "{_uuid(7, 6)}"))',
    f'  (via micro (at 40 14) (size 0.3) (layers "F.Cu" "In1.Cu") (net 2) (uuid "{_uuid(7, 7)}"))',
    f'  (via (at 40 18) (size 0.8) (layers "F.Cu" "B.Cu") (net 2) (remove_unused_layers yes) (uuid "{_uuid(7, 8)}"))',
    # Zones: a hatched pour with its fill, a rule area, a teardrop.
    f'  (zone (net 2) (net_name "GND") (layers "In2.Cu") (uuid "{_uuid(8, 1)}") (name "ground") (priority 2) (hatch full 0.8)',
    '    (connect_pads (clearance 0.3)) (min_thickness 0.25) (fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5))',
    '    (polygon (pts (xy 1 1) (xy 49 1) (xy 49 35) (xy 1 35)))',
    '    (filled_polygon (layer "In2.Cu") (pts (xy 1.2 1.2) (xy 48.8 1.2) (xy 48.8 34.8) (xy 1.2 34.8) (xy 1.2 20) (xy 30 20) (xy 30 16) (xy 1.2 16))))',
    f'  (zone (net 0) (net_name "") (layers "F.Cu" "B.Cu" "F.SilkS") (uuid "{_uuid(8, 2)}") (name "keep out") (hatch edge 0.5)',
    '    (keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour not_allowed) (footprints allowed))',
    '    (polygon (pts (xy 40 24) (xy 46 24) (xy 46 28) (xy 40 28))))',
    f'  (zone (net 1) (net_name "VCC") (layer "F.Cu") (uuid "{_uuid(8, 3)}") (hatch full 0.1) (attr (teardrop (type padvia)))',
    '    (polygon (pts (xy 8 8.2) (xy 9 8.4) (xy 9 8.6) (xy 8 8.8)))',
    '    (filled_polygon (layer "F.Cu") (pts (xy 8 8.2) (xy 9 8.4) (xy 9 8.6) (xy 8 8.8))))',
    ')',
)) + "\n"

PARTS_PROJECT = json.dumps({
    "meta": {"filename": "parts.kicad_pro", "version": 3},
    "net_settings": {
        "classes": [
            {"name": "Default", "clearance": 0.2, "via_drill": 0.4, "microvia_drill": 0.1},
            {"name": "Power", "clearance": 0.35, "via_drill": 0.5, "microvia_drill": 0.15},
            {"name": "Fast", "clearance": 0.15, "via_drill": 0.3},
        ],
        "netclass_assignments": {"VCC": "Power", "DATA{slash}CLK": ["Fast"]},
        "netclass_patterns": [{"pattern": "GN?", "netclass": "Power"}, {"pattern": "^S.G$", "netclass": "Fast"}],
    },
    "text_variables": {"SHOP": "fab-7", "TITLE": "not this one"},
}, indent=2) + "\n"

LEGACY = """(kicad_pcb (version 20171130) (host pcbnew 5.1.9)
  (general (thickness 1.6))
  (page A4)
  (layers (0 top_layer signal) (31 bottom_layer signal) (37 F.SilkS user) (39 F.Mask user) (44 Edge.Cuts user) (40 Dwgs.User user))
  (setup (pad_to_mask_clearance 0.051))
  (net 0 "") (net 1 GND) (net 2 /OUT)
  (net_class Default "This is the default net class." (clearance 0.2) (trace_width 0.25) (via_dia 0.8) (via_drill 0.4)
    (uvia_dia 0.3) (uvia_drill 0.1) (add_net /OUT))
  (net_class Ground "" (clearance 0.3) (trace_width 0.5) (via_dia 1) (via_drill 0.6) (uvia_dia 0.3) (uvia_drill 0.1) (add_net GND))
  (module Resistor_SMD:R_0805 (layer top_layer) (tedit 5B36C52B) (tstamp 5C1F2A3B) (at 10 10 90)
    (fp_text reference R7 (at 0 -1.65 90) (layer F.SilkS) (effects (font (size 1 1) (thickness 0.15))))
    (fp_text value 4k7 (at 0 1.65 90) (layer F.SilkS) (effects (font (size 1 1) (thickness 0.15))))
    (fp_text user %R:%V (at 0 0 90) (layer F.SilkS) (effects (font (size 0.5 0.5) (thickness 0.08))))
    (fp_line (start -1 -0.6) (end 1 -0.6) (layer F.SilkS) (width 0.12))
    (pad 1 smd roundrect (at -0.95 0 90) (size 1 1.25) (layers top_layer F.Mask) (roundrect_rratio 0.25) (net 1 GND))
    (pad 2 smd roundrect (at 0.95 0 90) (size 1 1.25) (layers top_layer F.Mask) (roundrect_rratio 0.25) (net 2 /OUT)))
  (segment (start 10 10.95) (end 16 10.95) (width 0.25) (layer top_layer) (net 2))
  (segment (start 16 10.95) (end 16 15) (width 0.25) (layer bottom_layer) (net 2))
  (via (at 16 10.95) (size 0.8) (layers top_layer bottom_layer) (net 2))
  (via (at 5 15) (size 1.2) (layers top_layer bottom_layer) (net 1))
  (gr_text "LEGACY %R" (at 10 3) (layer F.SilkS) (effects (font (size 1 1) (thickness 0.15))))
  (dimension 12 (width 0.15) (layer Dwgs.User)
    (gr_text "12.000 mm" (at 10 17.8) (layer Dwgs.User) (effects (font (size 1 1) (thickness 0.15))))
    (feature1 (pts (xy 16 20) (xy 16 18.413579)))
    (feature2 (pts (xy 4 20) (xy 4 18.413579)))
    (crossbar (pts (xy 4 19) (xy 16 19)))
    (arrow1a (pts (xy 16 19) (xy 14.873496 19.586421)))
    (arrow1b (pts (xy 16 19) (xy 14.873496 18.413579)))
    (arrow2a (pts (xy 4 19) (xy 5.126504 19.586421)))
    (arrow2b (pts (xy 4 19) (xy 5.126504 18.413579))))
  (gr_line (start 0 0) (end 20 0) (layer Edge.Cuts) (width 0.1))
  (gr_line (start 20 0) (end 20 22) (layer Edge.Cuts) (width 0.1))
  (gr_line (start 20 22) (end 0 22) (layer Edge.Cuts) (width 0.1))
  (gr_line (start 0 22) (end 0 0) (layer Edge.Cuts) (width 0.1))
)
"""

#: The boards: name -> {file name: text}; the board is ``<name>.kicad_pcb``, its project ``<name>.kicad_pro``.
BOARDS: dict[str, dict[str, str]] = {
    "blinky": {"blinky.kicad_pcb": BOARD},
    "look": {"look.kicad_pcb": LOOK_BOARD},
    "parts": {"parts.kicad_pcb": PARTS, "parts.kicad_pro": PARTS_PROJECT},
    "legacy": {"legacy.kicad_pcb": LEGACY},
}


def _written(write) -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix="kicad-fixture-") as folder:
        write(Path(folder))
        return {path.name: path.read_text(encoding="utf-8") for path in sorted(Path(folder).iterdir())}


#: The schematics: name -> what writes its project into a folder; the root sheet is ``<name>.kicad_sch``.
SCHEMATICS = {"divider": write_schematic, "busses": write_bus_schematic, "kitchen": write_kitchen, "vintage": write_vintage,
              "odd": write_odd}


def fixture_files() -> dict[str, dict[str, str]]:
    """Every fixture's files, boards then schematics: name -> {file name: text}."""
    return {**BOARDS, **{name: _written(write) for name, write in SCHEMATICS.items()}}


def canonical_tree(node):
    """A parsed tree as JSON that keeps what Python tells apart: a Sym, a str, an int (its digits) and a float (its
    repr); the JavaScript reader's tests write theirs the same way (``harness/fixtures.js``)."""
    from cad.engine.formats.kicad.sexpr import Sym

    if isinstance(node, list):
        return [canonical_tree(child) for child in node]
    if isinstance(node, Sym):
        return {"sym": str(node)}
    if isinstance(node, str):
        return node
    if isinstance(node, int):
        return {"int": str(node)}
    return {"float": repr(node)}


def tree_digest(text: str) -> str:
    """The sha256 of the canonical tree the engine reads ``text`` into."""
    from cad.engine.formats.kicad import sexpr

    tree = canonical_tree(sexpr.parse(text))
    return hashlib.sha256(json.dumps(tree, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
