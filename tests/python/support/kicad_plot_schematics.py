"""The schematics the JavaScript schematic plotter's parity fixtures add to the suite's two (``kicad_schematic``):
between them they reach every branch of the schematic reader, its nets and its plot.

- ``kitchen``: KiCad 9's format (its nightly's version), beside a ``.kicad_pro`` that names text variables and a
  drawing sheet of its own, and a second project file that has no root sheet. The root sheet (A3, portrait) holds
  a two-unit gate with two body styles, placed straight, turned a quarter, half and an eighth turn, and mirrored
  both ways; its pins of every shape and four directions, a hidden power input, a pin of no length and a
  no-connect pin; a symbol derived from another (``extends``), one named by ``lib_name``, one the file does not
  embed, power symbols (global, KiCad 9's local, a power flag); fields hidden, turned, bold, italic and justified;
  local labels at four angles, global ones of every shape, buses with vector and group names and their entries, a
  junction on a bus, no-connects, a wire's end on another's run, and free text, a text box and every graphic. Its
  sheet ``child.kicad_sch`` is placed twice (``Repeat A``, ``Repeat B``: one file, two instances, the parts'
  references and units their instances'), each holding ``deep.kicad_sch``; two sheets name files that are not
  there (one outside the folder); one has no uuid. ``orphan.kicad_sch`` is in the folder but in no hierarchy.
- ``vintage``: KiCad 6's format, no project: bare ``hide``, ``bold`` and ``italic`` atoms, ``(convert 2)``, the
  sheet's ``Sheet name`` and ``Sheet file``, its page from the root's ``sheet_instances``, a number for a revision,
  unquoted symbols where KiCad 9 quotes them.
- ``odd``: one small page of what a hand or another program may write: items with no position, no uuid, no
  effects, no stroke; a pin with no name or type; colours out of range; texts that draw nothing; a sheet with no
  name; a project file that is not JSON.
"""

from __future__ import annotations

import json
import zlib
from pathlib import Path

__all__ = ["write_kitchen", "write_odd", "write_vintage"]

_F = "(effects (font (size 1.27 1.27)))"
_H = "(effects (font (size 1.27 1.27)) (hide yes))"


def _u(group: int, number: int) -> str:
    return f"c0de{group:04x}-0000-4000-8000-{number:012x}"


def _pin(kind: str, shape: str, x: float, y: float, angle: int, length: float, name: str, number: str, extra: str = "",
         name_font: str = _F, number_font: str = _F) -> str:
    return (f'(pin {kind} {shape} (at {x:g} {y:g} {angle}) (length {length:g}){extra} (name "{name}" {name_font}) '
            f'(number "{number}" {number_font}))')


def _prop(name: str, value: str, x: float = 0, y: float = 0, angle: int = 0, effects: str = _F, extra: str = "") -> str:
    return f'(property "{name}" "{value}" (at {x:g} {y:g} {angle}){extra} {effects})'


_GATE = f"""(symbol "kit:GATE" (pin_names (offset 1.016)) (exclude_from_sim no) (in_bom yes) (on_board yes)
    {_prop("Reference", "U", 0, 8.89)} {_prop("Value", "GATE", 0, -8.89)} {_prop("Footprint", "", effects=_H)}
    (symbol "GATE_0_1"
      (polyline (pts (xy -5.08 -6.35) (xy 5.08 -6.35)) (stroke (width 0.254) (type default) (color 200 30 30 1)) (fill (type none))))
    (symbol "GATE_1_1"
      (rectangle (start -5.08 5.08) (end 5.08 -5.08) (stroke (width 0) (type default)) (fill (type background)))
      (circle (center 0 0) (radius 1.27) (stroke (width 0.1) (type default)) (fill (type outline)))
      (arc (start 2 0) (mid 0 2) (end -2 0) (stroke (width 0.2) (type default)) (fill (type none)))
      (bezier (pts (xy -3 -3) (xy -1 -4) (xy 1 -2) (xy 3 -3)) (stroke (width 0.15) (type default)) (fill (type none)))
      (polyline (pts (xy -1 1) (xy 1 1) (xy 0 2.5) (xy -1 1)) (stroke (width 0) (type default) (color 0 0 0 0))
        (fill (type color) (color 0 128 255 0.5)))
      (polyline (pts (xy -2 -1) (xy 2 -1) (xy 0 -2.5) (xy -2 -1)) (stroke (width 0.1) (type default) (color 10 200 10 0.75))
        (fill (type outline)))
      (text "G1" (at 0 -3.5 900) (effects (font (size 1 1))))
      (text "" (at 0 0 0) (effects (font (size 1 1))))
      (text_box "not drawn" (at -2 2 0) (size 4 2) (stroke (width 0) (type default)) (fill (type none)) {_F})
      {_pin("input", "line", -7.62, 2.54, 0, 2.54, "A", "1")}
      {_pin("input", "inverted", -7.62, 0, 0, 2.54, "~{EN}", "2")}
      {_pin("input", "clock", -7.62, -2.54, 0, 2.54, "CLK", "3")}
      {_pin("output", "inverted_clock", 7.62, 2.54, 180, 2.54, "Q", "4")}
      {_pin("output", "clock_low", 7.62, 0, 180, 2.54, "5", "5")}
      {_pin("tri_state", "edge_clock_high", 0, 7.62, 270, 2.54, "T", "6")}
      {_pin("power_in", "line", 0, -7.62, 90, 2.54, "VDD", "7", " hide")}
      {_pin("no_connect", "non_logic", 7.62, -2.54, 180, 0, "~", "8")}
      {_pin("passive", "line", 2.54, -7.62, 90, 2.54, "", "1.5")})
    (symbol "GATE_1_2"
      (circle (center 0 0) (radius 3) (stroke (width 0.254) (type default)) (fill (type background)))
      {_pin("input", "line", -7.62, 5.08, 0, 2.54, "B2", "9")})
    (symbol "GATE_2_1"
      (rectangle (start -3.81 3.81) (end 3.81 -3.81) (stroke (width 0.254) (type default)) (fill (type none)))
      {_pin("input", "input_low", -7.62, 0, 0, 3.81, "B", "10", name_font="(effects (font (size 1 1)))",
            number_font="(effects (font (size 0.8 0.8)))")}
      {_pin("output", "output_low", 7.62, 0, 180, 3.81, "Y", "11")}))"""

_R = f"""(symbol "kit:R" (pin_numbers (hide yes)) (pin_names (offset 0)) (exclude_from_sim no) (in_bom yes) (on_board yes)
    {_prop("Reference", "R", 2.032, 0, 90)} {_prop("Value", "R", 0, 0, 90)} {_prop("Footprint", "", effects=_H)}
    (symbol "R_0_1" (rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default)) (fill (type none))))
    (symbol "R_1_1" {_pin("passive", "line", 0, 3.81, 270, 1.27, "~", "1")} {_pin("passive", "line", 0, -3.81, 90, 1.27, "~", "2")}))"""

_SYMBOLS = f"""(lib_symbols
  {_GATE}
  {_R}
  {_R.replace('"kit:R"', '"kit:R_1"', 1)}
  (symbol "kit:R_DERIVED" (extends "kit:R") {_prop("Value", "R_DERIVED", 0, 0, 90)} {_prop("Datasheet", "~", effects=_H)})
  (symbol "kit:NAMED" (pin_names (offset 0)) (exclude_from_sim no) (in_bom yes) (on_board yes)
    {_prop("Reference", "J", 0, 5.08)} {_prop("Value", "NAMED", 0, -5.08)}
    (symbol "NAMED_1_1"
      (rectangle (start -2.54 3.81) (end 2.54 -3.81) (stroke (width 0.254) (type default)) (fill (type background)))
      {_pin("passive", "line", -5.08, 2.54, 0, 2.54, "IN+", "1")} {_pin("passive", "line", 5.08, 0, 180, 2.54, "OUT", "2")}
      {_pin("passive", "line", 0, 6.35, 270, 2.54, "TOP", "3")} {_pin("passive", "line", 0, -6.35, 90, 2.54, "~", "4")}))
  (symbol "kit:NUMS" (pin_names (offset 0.508) (hide yes)) (exclude_from_sim no) (in_bom yes) (on_board yes)
    {_prop("Reference", "P", 0, 5.08)} {_prop("Value", "NUMS", 0, -5.08)}
    (symbol "NUMS_1_1"
      {_pin("passive", "line", -5.08, 0, 0, 2.54, "X", "1")} {_pin("passive", "line", 5.08, 0, 180, 2.54, "Y", "2")}))
  (symbol "power:GND" (power) (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (exclude_from_sim no) (in_bom yes) (on_board yes)
    {_prop("Reference", "#PWR", 0, -6.35, effects=_H)} {_prop("Value", "GND", 0, -3.81)}
    (symbol "GND_0_1" (polyline (pts (xy 0 0) (xy 0 -1.27) (xy 1.27 -1.27) (xy 0 -2.54) (xy -1.27 -1.27) (xy 0 -1.27))
      (stroke (width 0) (type default)) (fill (type none))))
    (symbol "GND_1_1" {_pin("power_in", "line", 0, 0, 270, 0, "~", "1", " (hide yes)")}))
  (symbol "power:VDD" (power global) (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (in_bom yes) (on_board yes)
    {_prop("Reference", "#PWR", 0, -3.81, effects=_H)} {_prop("Value", "VDD", 0, 3.556)}
    (symbol "VDD_0_1" (polyline (pts (xy -0.762 1.27) (xy 0 2.54) (xy 0.762 1.27)) (stroke (width 0) (type default)) (fill (type none))))
    (symbol "VDD_1_1" {_pin("power_in", "line", 0, 0, 90, 0, "~", "1", " (hide yes)")}))
  (symbol "power:LVCC" (power local) (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (in_bom yes) (on_board yes)
    {_prop("Reference", "#PWR", 0, -3.81, effects=_H)} {_prop("Value", "LVCC", 0, 3.556)}
    (symbol "LVCC_1_1" {_pin("power_in", "line", 0, 0, 90, 0, "~", "1", " (hide yes)")}))
  (symbol "power:PWR_FLAG" (power) (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (in_bom yes) (on_board yes)
    {_prop("Reference", "#FLG", 0, 1.905, effects=_H)} {_prop("Value", "PWR_FLAG", 0, 3.81)}
    (symbol "PWR_FLAG_1_1" {_pin("power_out", "line", 0, 0, 90, 0, "~", "1", " (hide yes)")})))"""


def _place(lib_id: str, ref: str, value: str, x: float, y: float, paths: list[tuple[str, str, int]], *, angle: float = 0,
           mirror: str = "", unit: int = 1, pins: tuple[str, ...] = ("1", "2"), uid: str = "", extra: str = "",
           fields: str = "", flags: str = "(in_bom yes) (on_board yes) (dnp no)") -> str:
    mirrored = f" (mirror {mirror})" if mirror else ""
    instances = " ".join(f'(path "{path}" (reference "{reference}") (unit {u}))' for path, reference, u in paths)
    pin_list = " ".join(f'(pin "{number}" (uuid "{_u(99, zlib.crc32(f"{lib_id}/{ref}/{x}/{y}/{number}".encode()))}"))' for number in pins)
    uuid_text = f'(uuid "{uid}") ' if uid else ""
    shown = fields or (f'{_prop("Reference", ref, x + 2.54, y - 1.27)} {_prop("Value", value, x + 2.54, y + 1.27)} '
                       f'{_prop("Footprint", "", x, y, effects=_H)}')
    return (f'(symbol (lib_id "{lib_id}"){extra} (at {x:g} {y:g} {angle:g}){mirrored} (unit {unit}) (exclude_from_sim no) {flags} '
            f'{uuid_text}{shown} {pin_list} '
            f'(instances (project "kitchen" {instances})))')


def _wire(points, uid: str, kind: str = "wire") -> str:
    xy = " ".join(f"(xy {x:g} {y:g})" for x, y in points)
    return f'({kind} (pts {xy}) (stroke (width 0) (type default)) (uuid "{uid}"))'


def _label(kind: str, text: str, x: float, y: float, angle: int = 0, shape: str = "", uid: str = "", size: float = 1.27,
           justify: str = "left") -> str:
    shaped = f" (shape {shape})" if shape else ""
    return (f'({kind} "{text}"{shaped} (at {x:g} {y:g} {angle}) (effects (font (size {size:g} {size:g})) (justify {justify})) '
            f'(uuid "{uid}"))')


ROOT = _u(0, 1)
CHILD = _u(0, 2)
DEEP = _u(0, 3)
SHEET_A = _u(0, 0xA)
SHEET_B = _u(0, 0xB)
SHEET_DEEP = _u(0, 0xD)


def _kitchen_root() -> str:
    path = f"/{ROOT}"
    me = [(path, "", 1)]

    def at(ref: str, unit: int = 1) -> list[tuple[str, str, int]]:
        return [(path, ref, unit)]

    fields = (f'{_prop("Reference", "R?", 42, 30, 90)} '
              f'{_prop("Value", "10k", 46, 33, 0, "(effects (font (size 1.27 1.27) (thickness 0.3)) (justify left))")} '
              f'{_prop("Tolerance", "1%", 46, 36, 0, "(effects (font (size 1.5 1.5) (bold yes) (italic yes)) (justify right top))")} '
              f'{_prop("Note", "~{RST} x^{2}", 46, 39, 90, "(effects (font (size 1 1)) (justify bottom))")} '
              f'{_prop("Manufacturer_Part_Number", "RC0603-10K", 40, 30, 0, _H)} '
              f'{_prop("Footprint", "R_0603", 40, 30, 0, _F, " (hide yes)")} '
              f'{_prop("Empty", "", 40, 30)} (property "NoAt" "x" {_F}) (property "Short")')
    return f"""(kicad_sch (version 20250610) (generator "eeschema") (generator_version "9.99") (uuid "{ROOT}") (paper "A3" portrait)
  (title_block (title "Kitchen ${{PROJ}}") (date "2026-11-30") (rev 2) (company "Fixture Works") (comment 1 "first")
    (comment 4 "fourth") (comment 2.0 "float"))
  {_SYMBOLS}
  {_place("kit:GATE", "U?", "GATE", 60, 60, at("U1"), uid=_u(1, 1), pins=tuple(str(n) for n in range(1, 9)))}
  {_place("kit:GATE", "U?", "GATE", 100, 60, at("U1", 2), angle=90, mirror="x", unit=2, uid=_u(1, 2), pins=("10", "11"))}
  {_place("kit:GATE", "U?", "GATE", 140, 60, at("U2"), angle=180, uid=_u(1, 3), extra="", flags="(body_style 2) (in_bom no) (on_board no) (dnp yes)")}
  {_place("kit:GATE", "U?", "GATE", 180, 60, at("U3"), angle=45, mirror="y", uid=_u(1, 4))}
  {_place("kit:GATE", "U?", "GATE", 60, 110, at("U4", 2), angle=270, unit=2, uid=_u(1, 5))}
  {_place("kit:R", "R?", "10k", 40, 30, at("R1"), uid=_u(1, 6), fields=fields)}
  {_place("kit:R", "R?", "1k", 40, 50, at("R2"), angle=90, uid=_u(1, 7), extra=' (lib_name "kit:R_1")')}
  {_place("kit:R_DERIVED", "R?", "R_DERIVED", 40, 70, at("R3"), angle=180, uid=_u(1, 8))}
  {_place("kit:MISSING", "X?", "gone", 40, 90, at("X1"), uid=_u(1, 9))}
  {_place("kit:NAMED", "J?", "NAMED", 80, 140, at("J1"), uid=_u(1, 10), pins=("1", "2", "3", "4"))}
  {_place("kit:NAMED", "J?", "NAMED", 120, 140, at("J2"), angle=90, mirror="y", uid=_u(1, 11), pins=("1", "2", "3", "4"))}
  {_place("kit:NUMS", "P?", "NUMS", 160, 140, at("P1"), angle=270, uid=_u(1, 12))}
  {_place("kit:NUMS", "P?", "NUMS", 200, 140, at("1P"), uid=_u(1, 13))}
  {_place("power:GND", "#PWR?", "GND", 40, 40, at("#PWR01"), uid=_u(1, 14), pins=("1",))}
  {_place("power:VDD", "#PWR?", "VDD", 60, 45, at("#PWR02"), uid=_u(1, 15), pins=("1",))}
  {_place("power:LVCC", "#PWR?", "LVCC", 40, 20, at("#PWR03"), uid=_u(1, 16), pins=("1",))}
  {_place("power:PWR_FLAG", "#FLG?", "PWR_FLAG", 40, 40, at("#FLG01"), uid=_u(1, 17), pins=("1",))}
  {_wire([(40, 20), (40, 26.19)], _u(2, 1))}
  {_wire([(40, 33.81), (40, 40)], _u(2, 2))}
  {_wire([(36.19, 50), (30, 50), (30, 33.81)], _u(2, 3))}
  {_wire([(30, 40), (40, 40)], _u(2, 4))}
  {_wire([(52.38, 62.54), (48, 62.54), (48, 56)], _u(2, 5))}
  {_wire([(67.62, 62.54), (75, 62.54)], _u(2, 6))}
  {_wire([(75, 55), (75, 70)], _u(2, 7))}
  {_wire([(67.62, 57.46), (72, 57.46)], _u(2, 8))}
  {_wire([(20, 100), (30, 100)], _u(2, 9))}
  {_wire([(20, 110), (30, 110)], _u(2, 10))}
  {_wire([(20, 120), (30, 120)], _u(2, 11))}
  {_wire([(20, 130), (30, 130)], _u(2, 12))}
  {_wire([(50, 180), (60, 180)], _u(2, 13))}
  {_wire([(52, 186), (58, 186)], _u(2, 14))}
  {_wire([(52, 192), (58, 192)], _u(2, 15))}
  {_wire([(100, 180), (110, 180), (110, 200)], _u(3, 1), "bus")}
  {_wire([(110, 200), (130, 200)], _u(3, 2), "bus")}
  {_wire([(130, 200), (150, 200)], _u(3, 3), "bus")}
  (bus_entry (at 110 184) (size 2.54 2.54) (stroke (width 0) (type default)) (uuid "{_u(3, 4)}"))
  (bus_entry (at 110 188) (size 2.54 2.54) (stroke (width 0) (type default)) (uuid "{_u(3, 5)}"))
  {_wire([(112.54, 186.54), (120, 186.54)], _u(3, 6))}
  {_wire([(112.54, 190.54), (120, 190.54)], _u(3, 7))}
  {_wire([(60, 220), (90, 220)], _u(3, 8), "bus")}
  (junction (at 130 200) (diameter 0) (color 0 0 0 0) (uuid "{_u(3, 9)}"))
  (junction (at 75 62.54) (diameter 0) (color 255 0 0 1) (uuid "{_u(3, 10)}"))
  (junction (at 250 250) (diameter 0) (color 0 0 0 0) (uuid "{_u(3, 11)}"))
  (no_connect (at 140 62.54) (uuid "{_u(3, 12)}"))
  (no_connect (at 40 73.81) (uuid "{_u(3, 13)}"))
  {_label("label", "MID", 20, 100, 0, uid=_u(4, 1), justify="left bottom")}
  {_label("label", "SIDE", 30, 110, 90, uid=_u(4, 2), justify="left bottom")}
  {_label("label", "LEFT", 30, 120, 180, uid=_u(4, 3), justify="right bottom")}
  {_label("label", "~{DOWN}", 30, 130, 270, uid=_u(4, 4), size=2, justify="right bottom")}
  {_label("global_label", "VOUT", 75, 55, 90, "output", _u(4, 5))}
  {_label("global_label", "VIN", 50, 180, 180, "input", _u(4, 6))}
  {_label("global_label", "BIDI", 60, 180, 0, "bidirectional", _u(4, 7))}
  {_label("global_label", "TRI", 52, 186, 270, "tri_state", _u(4, 8))}
  {_label("global_label", "PASS", 58, 192, 0, "passive", _u(4, 9))}
  {_label("global_label", "{SDA SCL}", 100, 180, 0, "bidirectional", _u(4, 10))}
  {_label("label", "I2C{SDA SCL}", 120, 200, 0, uid=_u(4, 11))}
  {_label("label", "I2C.SDA", 115, 186.54, 0, uid=_u(4, 12))}
  {_label("label", "SCL", 115, 190.54, 0, uid=_u(4, 13))}
  {_label("label", "D[3..0]", 60, 220, 0, uid=_u(4, 14))}
  {_label("label", "D[0..3]", 80, 220, 0, uid=_u(4, 15))}
  {_label("label", "MID", 72, 57.46, 0, uid=_u(4, 16))}
  {_label("hierarchical_label", "UP", 20, 140, 0, "input", _u(4, 17))}
  (text "Note ~{{X}}\\nsecond line" (exclude_from_sim no) (at 200 20 90) (effects (font (size 2 2) (italic yes)) (justify left)) (uuid "{_u(5, 1)}"))
  (text "hidden" (at 200 30 0) (effects (font (size 1 1)) (hide yes)) (uuid "{_u(5, 2)}"))
  (text "no uuid" (at 200 35 0) {_F})
  (text_box "A text box" (exclude_from_sim no) (at 180 40) (size 30 10) (margins 1 1 1 1)
    (stroke (width 0.3) (type dash) (color 0 0 255 1)) (fill (type color) (color 255 255 0 0.4)) {_F} (uuid "{_u(5, 3)}"))
  (polyline (pts (xy 180 60) (xy 190 60) (xy 190 70)) (stroke (width 0) (type default)) (uuid "{_u(5, 4)}"))
  (rectangle (start 200 60) (end 210 70) (stroke (width 0.2) (type default)) (fill (type color) (color 0 255 0 1)) (uuid "{_u(5, 5)}"))
  (circle (center 220 65) (radius 4) (stroke (width 0.1) (type default)) (fill (type none)) (uuid "{_u(5, 6)}"))
  (arc (start 230 60) (mid 235 55) (end 240 60) (stroke (width 0.1) (type default)) (fill (type none)) (uuid "{_u(5, 7)}"))
  (arc (start 230 70) (end 240 70) (stroke (width 0.1) (type default)) (fill (type none)) (uuid "{_u(5, 8)}"))
  (bezier (pts (xy 180 80) (xy 185 75) (xy 195 85) (xy 200 80)) (stroke (width 0.1) (type default)) (fill (type none)))
  (polyline (pts (xy 250 80)) (stroke (width 0) (type default)) (uuid "{_u(5, 9)}"))
  (sheet (at 150 100) (size 30 20) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)
    (stroke (width 0.3) (type solid) (color 120 0 120 1)) (fill (color 255 230 255 0.5)) (uuid "{SHEET_A}")
    {_prop("Sheetname", "Repeat A", 150, 99.3, 0, "(effects (font (size 1.27 1.27)) (justify left bottom))")}
    {_prop("Sheetfile", "child.kicad_sch", 150, 120.6, 0, "(effects (font (size 1.27 1.27)) (justify left top))")}
    {_prop("Owner", "kitchen", 150, 123, 0)}
    (pin "IN" input (at 150 105 180) (uuid "{_u(6, 1)}") (effects (font (size 1.27 1.27)) (justify left)))
    (pin "OUT" output (at 180 105 0) (uuid "{_u(6, 2)}") (effects (font (size 1.27 1.27)) (justify right)))
    (pin "IO" bidirectional (at 160 100 90) (uuid "{_u(6, 3)}") (effects (font (size 1.27 1.27)) (justify right)))
    (pin "Z" tri_state (at 160 120 270) (uuid "{_u(6, 4)}") (effects (font (size 1.5 1.5)) (justify left)))
    (pin "P" passive (at 150 110 180) (uuid "{_u(6, 5)}") (effects (font (size 1.27 1.27)) (justify left)))
    (pin "I2C{{SDA SCL}}" bidirectional (at 150 115 180) (uuid "{_u(6, 6)}") (effects (font (size 1.27 1.27)) (justify left)))
    (instances (project "kitchen" (path "{path}" (page "2")))))
  (sheet (at 200 100) (size 30 20) (stroke (width 0) (type solid)) (fill (color 0 0 0 0.0000)) (uuid "{SHEET_B}")
    {_prop("Sheetname", "Repeat B", 200, 99.3, 0, "(effects (font (size 1.27 1.27)) (justify left bottom))")}
    {_prop("Sheetfile", "./child.kicad_sch", 200, 120.6, 0, "(effects (font (size 1.27 1.27)) (justify left top))")}
    (pin "IN" input (at 200 105 180) (uuid "{_u(6, 7)}") (effects (font (size 1.27 1.27)) (justify left)))
    (instances (project "kitchen" (path "{path}" (page "10")))))
  (sheet (at 150 150) (size 20 10) (stroke (width 0.1524) (type solid)) (fill (type none)) (uuid "{_u(0, 0xE)}")
    {_prop("Sheetname", "Gone", 150, 149.3)} {_prop("Sheetfile", "gone.kicad_sch", 150, 160.6)}
    (pin "G" input (at 150 155 180) (uuid "{_u(6, 8)}") {_F}))
  (sheet (at 200 150) (size 20 10) (stroke (width 0.1524) (type solid)) (fill (type none))
    {_prop("Sheetname", "Away", 200, 149.3)} {_prop("Sheetfile", "../away.kicad_sch", 200, 160.6)})
  {_wire([(140, 105), (150, 105)], _u(2, 20))}
  {_label("label", "MID", 140, 105, 0, uid=_u(4, 20))}
  {_wire([(130, 115), (150, 115)], _u(3, 20), "bus")}
  {_label("label", "I2C{SDA SCL}", 135, 115, 0, uid=_u(4, 21))}
  (sheet_instances (path "/" (page "1")))
  (embedded_fonts no)
)
"""


def _kitchen_child() -> str:
    a, b = f"/{ROOT}/{SHEET_A}", f"/{ROOT}/{SHEET_B}"
    return f"""(kicad_sch (version 20250610) (generator "eeschema") (generator_version "9.99") (uuid "{CHILD}") (paper "User" 200 150)
  (title_block (title "Child of ${{PROJ}}") (company "Fixture Works"))
  {_SYMBOLS}
  {_place("kit:R", "R?", "1k", 50, 50, [(a, "R10", 1), (b, "R20", 1)], uid=_u(7, 1))}
  {_place("kit:GATE", "U?", "GATE", 100, 50, [(a, "U10", 2), (b, "U20", 1)], unit=1, uid=_u(7, 2), pins=("1", "10", "11"))}
  {_place("power:GND", "#PWR?", "GND", 50, 60, [(a, "#PWR10", 1), (b, "#PWR20", 1)], uid=_u(7, 3), pins=("1",))}
  {_wire([(50, 53.81), (50, 60)], _u(8, 1))}
  {_wire([(40, 46.19), (50, 46.19)], _u(8, 2))}
  {_label("hierarchical_label", "IN", 40, 46.19, 180, "input", _u(8, 3))}
  {_label("hierarchical_label", "OUT", 120, 40, 0, "output", _u(8, 4))}
  {_label("hierarchical_label", "IO", 120, 45, 90, "bidirectional", _u(8, 5))}
  {_label("hierarchical_label", "Z", 120, 50, 270, "tri_state", _u(8, 6))}
  {_label("hierarchical_label", "P", 120, 55, 0, "passive", _u(8, 7))}
  {_label("hierarchical_label", "I2C{SDA SCL}", 20, 80, 180, "bidirectional", _u(8, 8))}
  {_wire([(20, 80), (30, 80), (30, 90)], _u(8, 9), "bus")}
  (bus_entry (at 30 84) (size 2.54 2.54) (stroke (width 0) (type default)) (uuid "{_u(8, 10)}"))
  {_wire([(32.54, 86.54), (40, 86.54)], _u(8, 11))}
  {_label("label", "I2C.SDA", 34, 86.54, 0, uid=_u(8, 12))}
  {_label("global_label", "VOUT", 120, 60, 180, "input", _u(8, 13))}
  (sheet (at 60 100) (size 20 10) (stroke (width 0.1524) (type solid)) (fill (type none)) (uuid "{SHEET_DEEP}")
    {_prop("Sheetname", "Deep", 60, 99.3)} {_prop("Sheetfile", "deep.kicad_sch", 60, 110.6)}
    (pin "LOW" input (at 60 105 180) (uuid "{_u(8, 14)}") {_F}))
  {_wire([(50, 105), (60, 105)], _u(8, 15))}
  {_label("label", "LOW", 50, 105, 0, uid=_u(8, 16))}
  (embedded_fonts no)
)
"""


def _kitchen_deep() -> str:
    paths = [(f"/{ROOT}/{SHEET_A}/{SHEET_DEEP}", "R11", 1), (f"/{ROOT}/{SHEET_B}/{SHEET_DEEP}", "R21", 1)]
    return f"""(kicad_sch (version 20250610) (generator "eeschema") (generator_version "9.99") (uuid "{DEEP}") (paper "USLetter")
  {_SYMBOLS}
  {_place("kit:R", "R?", "2k", 50, 50, paths, uid=_u(9, 1))}
  {_place("power:LVCC", "#PWR?", "LVCC", 50, 40, [(p, "#PWR" + r[1:], u) for p, r, u in paths], uid=_u(9, 2), pins=("1",))}
  {_wire([(50, 40), (50, 46.19)], _u(9, 3))}
  {_wire([(40, 53.81), (50, 53.81)], _u(9, 4))}
  {_label("hierarchical_label", "LOW", 40, 53.81, 180, "input", _u(9, 5))}
  (embedded_fonts no)
)
"""


_ORPHAN = f"""(kicad_sch (version 20250610) (generator "eeschema") (generator_version "9.99") (uuid "{_u(0, 0xF)}") (paper "A5")
  (lib_symbols)
  (text "on no sheet of the project" (at 20 20 0) {_F} (uuid "{_u(5, 20)}"))
  (sheet_instances (path "/" (page "1")))
)
"""


def write_kitchen(folder: Path | str) -> Path:
    """Write ``kitchen`` (the module doc) into ``folder`` and return its root sheet."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "kitchen.kicad_pro").write_text(json.dumps({
        "meta": {"filename": "kitchen.kicad_pro", "version": 3}, "text_variables": {"PROJ": "Kitchen", "TITLE": "kept out"},
        "schematic": {"page_layout_descr_file": " ${KIPRJMOD}/frame.kicad_wks "}}, indent=2), encoding="utf-8")
    (folder / "attic.kicad_pro").write_text(json.dumps({"meta": {"filename": "attic.kicad_pro", "version": 3}}), encoding="utf-8")
    (folder / "child.kicad_sch").write_text(_kitchen_child(), encoding="utf-8")
    (folder / "deep.kicad_sch").write_text(_kitchen_deep(), encoding="utf-8")
    (folder / "orphan.kicad_sch").write_text(_ORPHAN, encoding="utf-8")
    root = folder / "kitchen.kicad_sch"
    root.write_text(_kitchen_root(), encoding="utf-8")
    return root


# --- KiCad 6 -------------------------------------------------------------------------------------

V_ROOT = "01d00000-0000-4000-8000-000000000001"
V_SHEET = "01d00000-0000-4000-8000-000000000002"

_V_SYMBOLS = """(lib_symbols
    (symbol "Device:R" (pin_numbers hide) (pin_names (offset 0)) (in_bom yes) (on_board yes)
      (property "Reference" "R" (id 0) (at 2.032 0 90) (effects (font (size 1.27 1.27))))
      (property "Value" "R" (id 1) (at 0 0 90) (effects (font (size 1.27 1.27))))
      (property "Footprint" "" (id 2) (at -1.778 0 90) (effects (font (size 1.27 1.27)) hide))
      (symbol "R_0_1" (rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default) (color 0 0 0 0)) (fill (type none))))
      (symbol "R_1_1"
        (pin passive line (at 0 3.81 270) (length 1.27) (name "~" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
        (pin passive line (at 0 -3.81 90) (length 1.27) (name "~" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))))
    (symbol "Logic:INV" (pin_names (offset 0.254) hide) (in_bom yes) (on_board yes)
      (property "Reference" "U" (id 0) (at 0 3.81 0) (effects (font (size 1.27 1.27))))
      (property "Value" "INV" (id 1) (at 0 -3.81 0) (effects (font (size 1.27 1.27))))
      (symbol "INV_1_1" (polyline (pts (xy -2.54 2.54) (xy 2.54 0) (xy -2.54 -2.54) (xy -2.54 2.54)) (stroke (width 0.254)) (fill (type background)))
        (pin input line (at -5.08 0 0) (length 2.54) (name "A" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
        (pin output inverted (at 5.08 0 180) (length 2.54) (name "Y" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27))))))
      (symbol "INV_1_2" (polyline (pts (xy -2.54 2.54) (xy 2.54 2.54)) (stroke (width 0.254)) (fill (type none)))
        (pin input inverted (at -5.08 0 0) (length 2.54) (name "A" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
        (pin output line (at 5.08 0 180) (length 2.54) (name "Y" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))
        (pin power_in line (at 0 -5.08 90) (length 2.54) hide (name "VCC" (effects (font (size 1.27 1.27)))) (number "3" (effects (font (size 1.27 1.27)))))))
    (symbol "power:+3V3" (power) (pin_names (offset 0)) (in_bom yes) (on_board yes)
      (property "Reference" "#PWR" (id 0) (at 0 -3.81 0) (effects (font (size 1.27 1.27)) hide))
      (property "Value" "+3V3" (id 1) (at 0 3.556 0) (effects (font (size 1.27 1.27))))
      (symbol "+3V3_1_1" (pin power_in line (at 0 0 90) (length 0) hide (name "+3V3" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))))
  )"""


def _vintage_root() -> str:
    return f"""(kicad_sch (version 20211123) (generator eeschema)
  (uuid {V_ROOT})
  (paper "User" 250.5 180)
  (title_block (title "Vintage") (rev 1.0) (comment 1 "KiCad 6"))
  {_V_SYMBOLS}
  (junction (at 50.8 50.8) (diameter 0) (color 0 0 0 0))
  (wire (pts (xy 40.64 50.8) (xy 60.96 50.8)) (stroke (width 0) (type default) (color 0 0 0 0)) (uuid 0a000000-0000-4000-8000-000000000001))
  (wire (pts (xy 50.8 50.8) (xy 50.8 46.99)) (stroke (width 0) (type default) (color 0 0 0 0)) (uuid 0a000000-0000-4000-8000-000000000002))
  (label "NODE" (at 55 50.8 0) (fields_autoplaced) (effects (font (size 1.27 1.27) bold italic) (justify left bottom)) (uuid 0a000000-0000-4000-8000-000000000003))
  (global_label "OUT" (shape output) (at 60.96 50.8 0) (fields_autoplaced)
    (effects (font (size 1.27 1.27)) (justify left))
    (uuid 0a000000-0000-4000-8000-000000000004)
    (property "Intersheet References" "${{INTERSHEET_REFS}}" (id 0) (at 70 50.8 0) (effects (font (size 1.27 1.27)) (justify left) hide)))
  (text "KiCad 6 text" (at 30 30 0) (effects (font (size 2 2) (thickness 0.3) bold) (justify left bottom)) (uuid 0a000000-0000-4000-8000-000000000005))
  (symbol (lib_id "Device:R") (at 50.8 43.18 0) (unit 1) (in_bom yes) (on_board yes) (fields_autoplaced)
    (uuid 0b000000-0000-4000-8000-000000000001)
    (property "Reference" "R1" (id 0) (at 53.34 41.91 0) (effects (font (size 1.27 1.27)) (justify left)))
    (property "Value" "4k7" (id 1) (at 53.34 44.45 0) (effects (font (size 1.27 1.27)) (justify left)))
    (property "Footprint" "" (id 2) (at 49.022 43.18 90) (effects (font (size 1.27 1.27)) hide))
    (pin "1" (uuid 0c000000-0000-4000-8000-000000000001)) (pin "2" (uuid 0c000000-0000-4000-8000-000000000002)))
  (symbol (lib_id "Logic:INV") (at 30 50.8 0) (unit 1) (convert 2) (in_bom yes) (on_board yes)
    (uuid 0b000000-0000-4000-8000-000000000002)
    (property "Reference" "U1" (id 0) (at 30 46 0) (effects (font (size 1.27 1.27))))
    (property "Value" "INV" (id 1) (at 30 56 0) (effects (font (size 1.27 1.27))))
    (pin "1" (uuid 0c000000-0000-4000-8000-000000000003)) (pin "2" (uuid 0c000000-0000-4000-8000-000000000004)))
  (symbol (lib_id "power:+3V3") (at 50.8 35 0) (unit 1) (in_bom yes) (on_board yes)
    (uuid 0b000000-0000-4000-8000-000000000003)
    (property "Reference" "#PWR01" (id 0) (at 50.8 38.81 0) (effects (font (size 1.27 1.27)) hide))
    (property "Value" "+3V3" (id 1) (at 50.8 31.444 0) (effects (font (size 1.27 1.27))))
    (pin "1" (uuid 0c000000-0000-4000-8000-000000000005)))
  (sheet (at 100 40) (size 25 15) (fields_autoplaced)
    (stroke (width 0.1524) (type solid) (color 0 0 0 0))
    (fill (color 0 0 0 0.0000))
    (uuid {V_SHEET})
    (property "Sheet name" "Sub" (id 0) (at 100 39.29 0) (effects (font (size 1.27 1.27)) (justify left bottom)))
    (property "Sheet file" "sub.kicad_sch" (id 1) (at 100 55.58 0) (effects (font (size 1.27 1.27)) (justify left top)))
    (pin "OUT" input (at 100 45 180) (effects (font (size 1.27 1.27)) (justify left)) (uuid 0d000000-0000-4000-8000-000000000001)))
  (sheet_instances
    (path "/" (page "1"))
    (path "/{V_SHEET}" (page "4"))
    (path "/{V_ROOT}/{V_SHEET}" (page "5")))
  (symbol_instances
    (path "/0b000000-0000-4000-8000-000000000001" (reference "R1") (unit 1) (value "4k7") (footprint ""))
    (path "/0b000000-0000-4000-8000-000000000002" (reference "U1") (unit 1) (value "INV") (footprint ""))
    (path "/0b000000-0000-4000-8000-000000000003" (reference "#PWR01") (unit 1) (value "+3V3") (footprint "")))
)
"""


def _vintage_sub() -> str:
    return f"""(kicad_sch (version 20211123) (generator eeschema)
  (uuid 0a110000-0000-4000-8000-000000000001)
  (paper "A4" portrait)
  {_V_SYMBOLS}
  (hierarchical_label "OUT" (shape input) (at 40 40 180) (effects (font (size 1.27 1.27)) (justify right)) (uuid 0e000000-0000-4000-8000-000000000001))
  (wire (pts (xy 40 40) (xy 50.8 40)) (stroke (width 0) (type default) (color 0 0 0 0)) (uuid 0e000000-0000-4000-8000-000000000002))
  (symbol (lib_id "Device:R") (at 50.8 43.81 0) (unit 1) (in_bom yes) (on_board yes)
    (uuid 0e000000-0000-4000-8000-000000000003)
    (property "Reference" "R2" (id 0) (at 53.34 42.54 0) (effects (font (size 1.27 1.27)) (justify left)))
    (property "Value" "1k" (id 1) (at 53.34 45.08 0) (effects (font (size 1.27 1.27)) (justify left)))
    (pin "1" (uuid 0e000000-0000-4000-8000-000000000004)) (pin "2" (uuid 0e000000-0000-4000-8000-000000000005)))
)
"""


def write_vintage(folder: Path | str) -> Path:
    """Write ``vintage`` (the module doc) into ``folder`` and return its root sheet."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sub.kicad_sch").write_text(_vintage_sub(), encoding="utf-8")
    root = folder / "vintage.kicad_sch"
    root.write_text(_vintage_root(), encoding="utf-8")
    return root


# --- what a hand or another program writes -------------------------------------------------------

_ODD = """(kicad_sch (version 20250610) (generator "hand") (uuid "") (paper "User" 20 portrait)
  (title_block (title) (company "~{}") (comment 3) (rev "r"))
  (lib_symbols
    (symbol "odd:BARE"
      (symbol "BARE_extra"
        (polyline (pts (xy 0 0) (xy 1 1)) (width 0.3))
        (rectangle (start 0 0) (end 1 1) (stroke (width 0.1) (color 1 2 3)) (fill (type color)))
        (circle (center 0 0) (radius 1) (stroke (width 0.1) (color -5 300 17.9 0.5)) (fill (type outline)))
        (bezier (pts (xy 0 0) (xy 1 1) (xy 2 0)) (stroke (width 0.1)))
        (arc (start 0 0) (mid 1 1) (end 2 2) (stroke (width 0.1)))
        (text "T" (effects (font (size 1 1))))
        (text "S" (at 1 1 400) (effects (font (size 1 1))))
        (text "U" (at 1 1) (effects (font (size 1 1))))
        (polyline (stroke (width 0.1)))
        (bezier (stroke (width 0.1)))
        (polyline (pts (xy 0 0) (xy 1 0) (xy 1 1)) (stroke (width 0.1)) (fill (type background)))
        (pin)
        (pin passive (at 1.5 2))
        (pin (at 0 0 0) (length 1) (name "N") (number "3"))
        (pin input line (at 0 -2 90) (length 1) (name) (number) )))
    (symbol "odd:LOCAL" (power local) (symbol "LOCAL_1_1" (pin power_in line (at 0 0 90) (length 0) (name "~") (number "1"))))
    (symbol "odd:HALF" (pin_names (offset 1)) (pin_numbers)
      (symbol "HALF_1_1" (pin input line (at 0 0 0) (length 2) (name "" (effects (font (size 0 0)))) (number " " (effects (font (size 1 1))))))))
  (symbol (lib_id "odd:BARE") (at 5 5) (uuid "")
    (property "Value" " " (at 1 2) (effects (font (size 1 1))))
    (property "Free" "~{}" (at 1 2 0) (effects (font (size 1 1)))))
  (symbol (lib_id "odd:HALF") (at 8 8 0) (body_style 0) (unit 1.0)
    (property "Reference" "H1" (at 8 6 0) (effects (font (size 0 0))))
    (instances (project "other" (path "/elsewhere" (reference "H9") (unit 3)))))
  (symbol (property "Reference" "Q1" (at 0 0 0)))
  (symbol (lib_id "odd:LOCAL") (at 12 3 0) (property "Reference" "#PWR1" (at 0 0 0)))
  (wire (pts (xy 1 1) (xy 3 1) (xy 3 3)))
  (wire (stroke (width 0)))
  (bus (pts (xy 1 15) (xy 5 15)))
  (bus (pts (xy 1 18) (xy 5 18)) (uuid "b0000000-0000-4000-8000-000000000001"))
  (junction)
  (no_connect (at 3 3))
  (bus_entry)
  (label "plain")
  (label " " (at 2 2 0))
  (global_label "G" (at 3 1 0))
  (hierarchical_label "H" (at 4 4 0) (effects (font (size 1 1))))
  (global_label "A{D[1..0] CLK}" (shape input) (at 2 15 0))
  (label "{A B}" (at 3 15 0))
  (label "{A B}" (at 9 9 0))
  (text "free")
  (text "unturned" (at 2 2))
  (global_label " " (shape output) (at 6 6 0))
  (hierarchical_label "small" (shape output) (at 6 8 90) (effects (font (size 0.5 0.5))))
  (text " " (at 1 1 0))
  (text_box "boxed")
  (sheet (at 10 10) (size 5 5)
    (property "Note" "n" (at 10 16)) (property "Sheet file" "nowhere/../absent.kicad_sch")
    (property "Short")
    (pin "X") (pin "Y{A B}" input (at 10 12 180)))
)
"""


def write_odd(folder: Path | str) -> Path:
    """Write ``odd``, a sheet of items with what KiCad always writes left out, into ``folder``; return it."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "odd.kicad_pro").write_text("not json", encoding="utf-8")
    root = folder / "odd.kicad_sch"
    root.write_text(_ODD, encoding="utf-8")
    return root
