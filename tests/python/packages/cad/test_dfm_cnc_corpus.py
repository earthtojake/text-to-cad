#!/usr/bin/env python3

"""The CNC check's planted-defect corpus: parts built here with known defects and clean controls, each
written to a STEP in a temporary folder and checked as ``cad dfm PART.step --process cnc`` checks it.

The ground truth is the construction's: each case names the rules that must fail and the box (world
millimetres) of the feature they must fail at -- a failure's face, read back by the engine's own loader
from its ref, must touch that box. Any failure the case does not name is a false positive; any planted
defect no failure finds is a miss. Precision and recall per rule id are printed to stderr, and both must
be 1.0: the corpus is small and every case is exact, so a miss is a bug (or, where documented beside the
case, a limit of the measurement that the case shows).

Edge cases: fillets everywhere, a freeform (spline) surface, an assembly, an inch STEP, a 2 mm part and a
2.2 m one, a turned part, a part that needs six setups, a T-slot and a dovetail (through and blind), a closed
void, an inclined hole and an inclined pocket on three axes and on five, a sharp-cornered window, a hole a
slot splits, an offset cross hole on a turned part, creases either side of the ball end mill's angle,
engraved text, a rounded chamber no tool gets into behind a bore beside one a keyseat cutter does, and holes
that straddle a pocket's wall beside the same holes clear of it.

Every case is checked again tilted a third of a degree off the world's axes: a verdict never turns with the
part's placement.
"""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import build123d as bd

import cad.step
from cad.build123d import _dfm_brep as brep
from tests.python.support.shape_checks import cnc
from tests.python.support import operations

A = bd.Align
Box3 = tuple[tuple[float, float, float], tuple[float, float, float]]


def box(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> Box3:
    return ((x0, y0, z0), (x1, y1, z1))


@dataclass
class Case:
    name: str
    build: Callable[[], Any]
    options: dict[str, Any] = field(default_factory=dict)
    #: (rule id, part owner or None, box): must fail there
    expect: list[tuple[str, str | None, Box3 | None]] = field(default_factory=list)
    #: may fail there (a consequence of a planted defect, not itself planted); never counted as a miss
    allow: list[tuple[str, str | None, Box3 | None]] = field(default_factory=list)
    unit: Any = None


def _at(shape: Any, x: float, y: float, z: float) -> Any:
    return bd.Pos(x, y, z) * shape


def _pocket(length: float, width: float, depth: float, radius: float, top: float) -> Any:
    """A pocket's void, its floor ``depth`` under ``top``, its vertical corners rounded to ``radius``."""
    cut = bd.Box(length, width, depth + 1, align=(A.CENTER, A.CENTER, A.MIN))
    if radius > 0:
        cut = bd.fillet(cut.edges().filter_by(bd.Axis.Z), radius)
    return bd.Pos(0, 0, top - depth) * cut


def _drill(diameter: float, depth: float, point: float | None = 118.0) -> Any:
    """A drilled hole's void from z = 0 down: the full diameter ``depth`` deep, then its point."""
    radius = diameter / 2
    body = bd.Cylinder(radius, depth + 1, align=(A.CENTER, A.CENTER, A.MAX))
    body = bd.Pos(0, 0, 1) * body
    if point is None:
        return body
    tip = radius / math.tan(math.radians(point / 2))
    return body + bd.Pos(0, 0, -depth) * bd.Cone(0.0, radius, tip, align=(A.CENTER, A.CENTER, A.MAX))


def _labelled(shape: Any, label: str) -> Any:
    shape.label = label
    return shape


# --- the parts -------------------------------------------------------------------------------------------


def pockets() -> Any:
    part = bd.Box(120, 80, 40)  # top at z = 20
    part -= _at(_pocket(40, 24, 30, 2.0, 20), -30, 15, 0)       # A: deep, small corners
    part -= _at(_pocket(12, 12, 6, 0.0, 20), 30, 20, 0)         # B: sharp corners
    part -= _at(_pocket(30, 24, 9, 4.0, 20), 30, -20, 0)        # C: control
    slot = bd.extrude(bd.SlotOverall(24, 3), 16)                 # D: a 3 mm slot 15 deep
    part -= bd.Pos(-30, -20, 5) * slot
    return _labelled(part, "pockets")


def walls() -> Any:
    part = bd.Box(60, 40, 5, align=(A.CENTER, A.CENTER, A.MAX))  # top at z = 0
    for y, thickness in ((-12, 0.8), (0, 1.2), (12, 3.0)):
        part += bd.Pos(0, y, 0) * bd.Box(50, thickness, 15, align=(A.CENTER, A.CENTER, A.MIN))
    return _labelled(part, "ribs")


def holes() -> Any:
    part = bd.Box(100, 30, 50)  # top at z = 25
    part -= _at(_drill(6.8, 20), -40, 0, 25)                                 # control: an M8 tap drill
    part -= _at(_drill(6.6, 20), -25, 0, 25)                                 # control: counterbored 6.6
    part -= _at(bd.Cylinder(5.5, 6.5, align=(A.CENTER, A.CENTER, A.MAX)), -25, 0, 25.5)
    part -= _at(_drill(4.5, 15), -10, 0, 25)                                 # control: countersunk 4.5
    part -= _at(bd.Cone(2.25, 4.75, 2.5, align=(A.CENTER, A.CENTER, A.MAX)), -10, 0, 25.25)
    part -= _at(_drill(4.33, 12), 5, 0, 25)                                  # not a standard drill
    part -= _at(_drill(2.0, 35), 20, 0, 25)                                  # 17.5 diameters deep
    part -= _at(_drill(0.8, 3), 30, 0, 25)                                   # under 1 mm
    part -= _at(_drill(1.0, 45), 40, 0, 25)                                  # 45 diameters deep
    return _labelled(part, "drilled")


def tslots() -> Any:
    part = bd.Box(80, 60, 30)  # top at z = 15
    # open at both ends along x: a straight tool reaches every face from x
    part -= bd.Pos(0, -15, 12) * bd.Box(90, 8, 6)
    part -= bd.Pos(0, -15, 6) * bd.Box(90, 20, 6)
    # closed: the T's wide part is reached by no straight line
    part -= bd.Pos(0, 15, 12) * bd.Box(50, 8, 6)
    part -= bd.Pos(0, 15, 6) * bd.Box(50, 20, 6)
    return _labelled(part, "tslots")


def _groove(points: list[tuple[float, float]], length: float) -> Any:
    """A prism along x of the (y, z) polygon."""
    profile = bd.Polygon(*points, align=None)
    return bd.extrude(bd.Plane.YZ * profile, length / 2, both=True)


def grooves() -> Any:
    """Grooves through along x, their sections in y and z (the part's top at z = 15, each section drawn to
    z = 15.5 so the cut leaves no skin)."""
    part = bd.Box(80, 60, 30)
    over = 15.5

    def v(centre: float, bottom: float, left_deg: float, right_deg: float) -> Any:
        rise = over - bottom
        return _groove([(centre - rise * math.tan(math.radians(left_deg)), over),
                        (centre + rise * math.tan(math.radians(right_deg)), over), (centre, bottom)], 90)

    # a 60-degree dovetail slot (control: a dovetail cutter's): floor at z = 7, 5 mm half-neck at the top
    floor, half = 7.0, 5.0 + 8.0 / math.tan(math.radians(60))
    inset = (over - floor) / math.tan(math.radians(60))
    part -= _groove([(-20 - half, floor), (-20 + half, floor), (-20 + half - inset, over),
                     (-20 - half + inset, over)], 90)
    part -= v(-4, 9, 45, 45)    # a symmetric 90-degree V (control: a chamfer mill's)
    part -= v(6, 9, 15, 15)     # a 30-degree V: no rotating tool (planted)
    part -= v(14, 9, 40, 60)    # a lopsided 100-degree V (control: each flank faced from its own setup)
    return _labelled(part, "grooves")


def voided() -> Any:
    part = bd.Box(40, 40, 20) - bd.Sphere(5)
    return _labelled(part, "voided")


def six_sides() -> Any:
    part = bd.Box(60, 60, 60)
    for rotation in ((0, 0, 0), (180, 0, 0), (0, 90, 0), (0, -90, 0), (-90, 0, 0), (90, 0, 0)):
        part -= bd.Rot(*rotation) * _at(_pocket(20, 20, 5, 5, 30), 0, 0, 0)
    return _labelled(part, "six_sides")


def two_sides() -> Any:
    part = bd.Box(60, 40, 30)
    part -= _pocket(30, 20, 8, 5, 15)
    part -= bd.Rot(180, 0, 0) * _pocket(30, 20, 8, 5, 15)
    return _labelled(part, "two_sides")


def inclined() -> Any:
    part = bd.Box(60, 40, 30)
    part -= bd.Rot(0, 30, 0) * bd.Cylinder(4, 100)
    return _labelled(part, "inclined")


def inclined_pocket() -> Any:
    """A 10 x 8 x 4 mm pocket (R2 corners) cut square into a 45-degree face: no 3-axis direction makes its
    floor's edges, a setup tilted to it does (its own); five axes tilt to it (the face's centre is at x 22.5,
    z 7.5)."""
    part = bd.Box(60, 40, 30)
    part = bd.chamfer(part.edges().group_by(bd.Axis.Z)[-1].group_by(bd.Axis.X)[-1], 15)
    face = next(f for f in part.faces() if abs(f.normal_at().Z) > 0.1 and abs(f.normal_at().X) > 0.1)
    cut = bd.fillet(bd.Box(10, 8, 5, align=(A.CENTER, A.CENTER, A.MIN)).edges().filter_by(bd.Axis.Z), 2)
    return _labelled(part - bd.Plane(face.center(), z_dir=face.normal_at()) * bd.Pos(0, 0, -4) * cut, "inclined_pocket")


def sharp_window() -> Any:
    """A 30 x 15 mm window through a 10 mm plate, its corners sharp (planted: a window's corners are its own)."""
    return _labelled(bd.Box(60, 40, 10) - bd.Box(30, 15, 20), "sharp_window")


def split_hole() -> Any:
    """A d8 hole through 20 mm that a 1 mm slot (from x -10 out of the +x side) cuts in two half-cylinders: one
    hole, its halves no pocket's corners."""
    return _labelled(bd.Box(60, 40, 20) - bd.Cylinder(4, 30) - bd.Pos(10, 0, 0) * bd.Box(40, 1, 30), "split_hole")


def cross_shaft() -> Any:
    """A turned d20 shaft with a d3 hole square to its axis, 4 mm beside it: perpendicular, not radial."""
    body = bd.Cylinder(10, 60, align=(A.CENTER, A.CENTER, A.MIN))
    return _labelled(body - bd.Pos(4, 0, 30) * bd.Rot(90, 0, 0) * bd.Cylinder(1.5, 30), "cross_shaft")


def engraved() -> Any:
    """A V and an L engraved 0.5 mm deep in strokes 0.8 mm wide, every corner drawn sharp (top at z = 3)."""
    v = bd.Polygon((0, -3), (2.5, 3), (1.6, 3), (0, -0.6), (-1.6, 3), (-2.5, 3), align=None)
    ell = bd.Polygon((6, -3), (11, -3), (11, -2.2), (6.8, -2.2), (6.8, 3), (6, 3), align=None)
    part = bd.Box(40, 20, 6) - bd.Pos(0, 0, 2.5) * bd.extrude(v, 1) - bd.Pos(0, 0, 2.5) * bd.extrude(ell, 1)
    return _labelled(part, "engraved")


def shaft() -> Any:
    """A turned shaft with features a lathe's own limits are read against (a flange wider than the stock, a
    3 mm pin, a 1 mm collar and groove, an ID groove, a 1.5 mm radial hole, an off-axis hole): measured, and
    no general rule fails them -- a lathe's limits are a shop's. Its three holes are each deeper than four
    diameters: the general hole-depth warning."""
    body = bd.Cylinder(15, 120, align=(A.CENTER, A.CENTER, A.MIN))                    # z 0 .. 120, OD 30
    body += bd.Pos(0, 0, 120) * bd.Cylinder(1.5, 5, align=(A.CENTER, A.CENTER, A.MIN))  # a 3 mm pin
    body += bd.Pos(0, 0, -10) * bd.Cylinder(55, 10, align=(A.CENTER, A.CENTER, A.MIN))  # a 110 mm flange
    body += bd.Pos(0, 0, 60) * bd.Cylinder(17, 1.0, align=(A.CENTER, A.CENTER, A.MIN))  # a 1 mm collar
    body -= bd.Pos(0, 0, 30) * (bd.Cylinder(16, 1.0, align=(A.CENTER, A.CENTER, A.MIN))
                                - bd.Cylinder(13, 1.0, align=(A.CENTER, A.CENTER, A.MIN)))  # a 1 mm OD groove
    body -= bd.Pos(0, 0, -20) * bd.Cylinder(5, 100, align=(A.CENTER, A.CENTER, A.MIN))  # a 10 mm bore
    body -= bd.Pos(0, 0, 40) * bd.Cylinder(7, 3, align=(A.CENTER, A.CENTER, A.MIN))    # an ID groove
    body -= bd.Pos(0, 0, 100) * bd.Rot(0, 90, 0) * bd.Cylinder(0.75, 40)               # a 1.5 mm radial hole
    body -= bd.Pos(8, 0, 90) * bd.Rot(45, 0, 0) * bd.Cylinder(2, 60)                    # an off-axis hole
    return _labelled(body, "shaft")


def clean_shaft() -> Any:
    body = bd.Cylinder(12, 80, align=(A.CENTER, A.CENTER, A.MIN))
    body += bd.Pos(0, 0, 80) * bd.Cylinder(8, 30, align=(A.CENTER, A.CENTER, A.MIN))
    body -= bd.Pos(0, 0, 50) * (bd.Cylinder(13, 3, align=(A.CENTER, A.CENTER, A.MIN))
                                - bd.Cylinder(10, 3, align=(A.CENTER, A.CENTER, A.MIN)))
    body -= bd.Pos(0, 0, -1) * bd.Cylinder(3, 31, align=(A.CENTER, A.CENTER, A.MIN))
    body -= bd.Pos(0, 0, 20) * bd.Rot(0, 90, 0) * bd.Cylinder(2.5, 40)
    return _labelled(body, "clean_shaft")


def filleted() -> Any:
    part = bd.Box(60, 40, 25)  # top at z = 12.5
    part -= _pocket(30, 20, 12, 5.0, 12.5)
    sharp = [edge for edge in part.edges() if edge.geom_type == bd.GeomType.LINE]
    part = bd.fillet(sharp, 1.0)
    return _labelled(part, "filleted")


def freeform() -> Any:
    """A loft from a rectangle through two ellipses: every side a B-spline (a control)."""
    sections = [bd.Plane.XY * bd.Rectangle(60, 40), bd.Plane.XY.offset(10) * bd.Ellipse(28, 18),
                bd.Plane.XY.offset(16) * bd.Ellipse(20, 12)]
    part = bd.loft(sections) - bd.Cylinder(3, 40)
    return _labelled(part, "freeform")


def kit() -> Any:
    plate = _labelled(bd.Box(50, 40, 6) - _at(bd.Cylinder(3.3, 10), 0, 0, 0), "plate")
    bracket = bd.Box(30, 30, 20) - _pocket(10, 10, 8, 0.0, 10)
    bracket = _labelled(bd.Pos(60, 0, 0) * bracket, "bracket")
    assembly = bd.Compound(children=[plate, bracket])
    assembly.label = "kit"
    return assembly


def inch_plate() -> Any:
    """Drawn in inches and written as an inch STEP (build123d labels the file's unit; it does not scale)."""
    inch = 1.0
    part = bd.Box(4 * inch, 2 * inch, 0.5 * inch)  # top at z = 6.35
    part -= _at(_drill(0.25 * inch, 0.3 * inch), -1.2 * inch, 0, 0.25 * inch)       # 1/4 in: standard
    part -= _at(_drill(0.2 * inch, 0.3 * inch), -0.6 * inch, 0, 0.25 * inch)        # 0.200 in: no drill
    part -= _at(_pocket(1.0 * inch, 1.0 * inch, 0.375 * inch, 0.0625 * inch, 0.25 * inch), 0.9 * inch, 0, 0)
    return _labelled(part, "inch_plate")


def tiny() -> Any:
    """A 4 x 2 x 2 mm part (top at z = 1) with slots through along y."""
    part = bd.Box(4.0, 2.0, 2.0)

    def slot(x0: float, x1: float, depth: float) -> Any:
        return bd.Pos((x0 + x1) / 2, 0, 1 - depth) * bd.Box(x1 - x0, 3, depth + 0.01, align=(A.CENTER, A.CENTER, A.MIN))

    part -= slot(-1.0, -0.7, 0.25)     # 0.3 wide
    part -= slot(-0.55, -0.25, 0.25)   # 0.3 wide, leaving a 0.15 mm wall between the two
    part -= slot(0.98, 1.02, 0.2)      # 0.04 wide, 0.2 deep
    return _labelled(part, "tiny")


def huge() -> Any:
    part = bd.Box(2200, 900, 50)
    part -= _pocket(400, 300, 30, 40, 25)
    return _labelled(part, "huge")


def tooled() -> Any:
    part = bd.Box(40, 30, 12)
    part -= _pocket(20, 14, 3, 1.0, 6)
    return _labelled(part, "tooled")


def deep_cavity() -> Any:
    part = bd.Box(60, 40, 40)
    part -= _pocket(30, 6, 21, 2.5, 20)  # 21 deep, 6 wide: 3.5x, under Hubs' 4
    return _labelled(part, "cavity")


def windows() -> Any:
    """A 10 mm plate (z -5 .. 5) with through windows: R0.5 corners at x = -25 (tighter than a 3 mm tool,
    planted), R4 at x = 25 (control)."""
    part = bd.Box(100, 50, 10)
    part -= bd.Pos(-25, 0, -6) * bd.extrude(bd.RectangleRounded(30, 20, 0.5), 12)
    part -= bd.Pos(25, 0, -6) * bd.extrude(bd.RectangleRounded(30, 20, 4), 12)
    return _labelled(part, "windows")


def through_slot() -> Any:
    """A 3 mm slot through 20 mm (planted: 6.7 widths deep) beside a 10 mm one (control)."""
    part = bd.Box(80, 40, 20)
    part -= bd.Pos(-20, 0, -11) * bd.extrude(bd.SlotOverall(30, 3), 22)
    part -= bd.Pos(20, 0, -11) * bd.extrude(bd.SlotOverall(30, 10), 22)
    return _labelled(part, "through_slot")


def webs() -> Any:
    """6 mm holes through 10 mm: a pair at 6.4 mm pitch (a 0.4 mm web, planted), a pair at 9 mm (control)."""
    part = bd.Box(60, 20, 10)
    for x in (-23.2, -16.8, 14.5, 23.5):
        part -= bd.Pos(x, 0, 0) * bd.Cylinder(3, 12)
    return _labelled(part, "webs")


def chambers() -> Any:
    """Two rounded chambers, each behind a 10 mm bore from the top: one 24 mm across, which no cutter that
    passes the bore reaches the wall of (planted), and one 16 mm across, a keyseat cutter's."""
    part = bd.Box(80, 40, 40)
    for x, radius in ((-20, 12.0), (20, 8.0)):
        chamber = bd.fillet(bd.Cylinder(radius, 6).edges(), 1.0)
        part -= bd.Pos(x, 0, 10) * bd.Cylinder(5, 30) + bd.Pos(x, 0, -5) * chamber
    return _labelled(part, "chambers")


def mount_plate(pitch: float = 31.0) -> Callable[[], Any]:
    """A 10 mm plate (z -5 .. 5) with a 40 x 30 mm pocket 5 deep, R2 corners, a 22 mm bore in the pocket's floor
    and four 4.5 mm holes on a square of ``pitch``. At 31 mm each hole's axis lies 0.5 mm behind a long wall of
    the pocket (y = +-15), 1.75 mm of the hole over the pocket (planted); at 38 mm each stands 1.75 mm clear
    of it (control), with a fifth hole counterbored beside them."""
    def build() -> Any:
        part = bd.Box(80, 60, 10) - _pocket(40, 30, 5, 2.0, 5) - bd.Cylinder(11, 12)
        for x in (-pitch / 2, pitch / 2):
            for y in (-pitch / 2, pitch / 2):
                part -= bd.Pos(x, y, 0) * bd.Cylinder(2.25, 12)
        if pitch > 31.0:
            part -= bd.Pos(30, 0, 0) * bd.Cylinder(2.25, 12)
            part -= bd.Pos(30, 0, 5.5) * bd.Cylinder(4, 5, align=(A.CENTER, A.CENTER, A.MAX))
        return _labelled(part, "mount_plate")
    return build


def knife() -> Any:
    """A block whose +x end is bevelled to an 18.4-degree knife edge (planted)."""
    profile = bd.Polygon((0, 0), (40, 0), (40, 10), (30, 10), align=None)
    return _labelled(bd.extrude(bd.Plane.XZ * profile, 15, both=True), "knife")


def valley(void: float = 176.0) -> Callable[[], Any]:
    """A block whose top is a valley along y of ``void`` degrees, its crease at z = 10."""
    def build() -> Any:
        rise = 30 * math.tan(math.radians((180 - void) / 2))
        profile = bd.Polygon((-30, 0), (30, 0), (30, 10 + rise), (0, 10), (-30, 10 + rise), align=None)
        return _labelled(bd.extrude(bd.Plane.XZ * profile, 20, both=True), "valley")
    return build


# --- the ground truth ------------------------------------------------------------------------------------

CASES = [
    Case("pockets", pockets, {"material": "aluminum"},
         expect=[("cnc.corner_radius_to_depth", None, box(-50, 3, -10, -10, 27, 20)),
                 ("cnc.corner_reach", None, box(-50, 3, -10, -10, 27, 20)),
                 ("cnc.internal_corner_sharp", None, box(24, 14, 14, 36, 26, 20)),
                 ("cnc.pocket_depth_to_width", None, box(-42, -21.5, 5, -18, -18.5, 20)),
                 ("cnc.corner_radius_to_depth", None, box(-42, -21.5, 5, -18, -18.5, 20)),
                 ("cnc.corner_reach", None, box(-42, -21.5, 5, -18, -18.5, 20))]),
    # each rib stands 15 mm: 19, 12 and 5 times its thickness, tall thin features all (a warning)
    Case("ribs", walls, {"material": "abs"},
         expect=[("cnc.wall_thickness", None, box(-25, -12.4, 0, 25, -11.6, 15)),
                 ("cnc.wall_thickness_recommended", None, box(-25, -12.4, 0, 25, -11.6, 15)),
                 ("cnc.wall_thickness_recommended", None, box(-25, -0.6, 0, 25, 0.6, 15)),
                 ("cnc.tall_feature", None, box(-25, -12.4, 0, 25, -11.6, 15)),
                 ("cnc.tall_feature", None, box(-25, -0.6, 0, 25, 0.6, 15)),
                 ("cnc.tall_feature", None, box(-25, 10.5, 0, 25, 13.5, 15))]),
    Case("drilled", holes, {"material": "steel"},
         expect=[("cnc.drill_size", None, box(2.8, -2.2, 10, 7.2, 2.2, 25)),
                 ("cnc.hole_depth", None, box(19, -1, -12, 21, 1, 25)),
                 ("cnc.hole_diameter_small", None, box(29.6, -0.4, 21, 30.4, 0.4, 25)),
                 ("cnc.hole_depth", None, box(39.5, -0.5, -21, 40.5, 0.5, 25)),
                 ("cnc.hole_depth_limit", None, box(39.5, -0.5, -21, 40.5, 0.5, 25))]),
    # the T open at both ends is in line of sight along x, but only a T-slot cutter makes it: an undercut too
    Case("tslots", tslots, {"material": "aluminum"},
         # the closed T has no way in: closed at both ends and its 8 mm neck narrower than the 12 mm disc that
         # reaches its undercut -- no cutter gets there (no_way_in), so its edges and corners are errors and
         # its faces no straight line reaches are said as such
         expect=[("cnc.internal_corner_sharp", None, box(-25, 5, 3, 25, 25, 15)),
                 ("cnc.special_cutter", None, box(-45, -25, 3, 45, -5, 15)),
                 ("cnc.sharp_internal_edge", None, box(-25, 5, 3, 25, 25, 15))],
         allow=[("cnc.undercut", None, box(-25, 5, 3, 25, 25, 15)),
                ("cnc.no_line_of_sight", None, box(-25, 5, 3, 25, 25, 15))]),
    # the dovetail through along x is a dovetail cutter's: an undercut
    # the 30-degree V is a V cutter's of its angle (no standard chamfer mill's: a special cutter, said); the
    # lopsided 100-degree V's root is obtuse, side-milling leaves a radius in it (obtuse_root, a warning)
    Case("grooves", grooves, {"material": "aluminum"},
         expect=[("cnc.special_cutter", None, box(-40, 4.2, 9, 40, 7.8, 15)),
                 ("cnc.sharp_internal_edge", None, box(-40, 8.5, 9, 40, 25.4, 15)),
                 ("cnc.special_cutter", None, box(-40, -29.7, 7, 40, -10.3, 15))],
         # the 30-degree groove narrows to nothing at its root: a gap no tool enters; the dovetail's foot
         # (y = -29.62) stands 0.38 mm from the part's side (y = -30): a real wall the exact distance finds
         allow=[("cnc.gap_width", None, box(-40, 4.2, 9, 40, 7.8, 15)),
                ("cnc.gap_width_small", None, box(-40, 4.2, 9, 40, 7.8, 15)),
                ("cnc.wall_thickness", None, box(-40, -30, 7, 40, -29.6, 7.1)),
                ("cnc.wall_thickness_recommended", None, box(-40, -30, 7, 40, -29.6, 7.1))]),
    Case("grooves-5axis", grooves, {"material": "aluminum", "axes": 5},
         expect=[("cnc.special_cutter", None, box(-40, 4.2, 9, 40, 7.8, 15)),
                 ("cnc.sharp_internal_edge", None, box(-40, 8.5, 9, 40, 25.4, 15)),
                 ("cnc.special_cutter", None, box(-40, -29.7, 7, 40, -10.3, 15))],
         allow=[("cnc.gap_width", None, box(-40, 4.2, 9, 40, 7.8, 15)),
                ("cnc.gap_width_small", None, box(-40, 4.2, 9, 40, 7.8, 15)),
                ("cnc.wall_thickness", None, box(-40, -30, 7, 40, -29.6, 7.1)),
                ("cnc.wall_thickness_recommended", None, box(-40, -30, 7, 40, -29.6, 7.1))]),
    Case("voided", voided, {"material": "aluminum"},
         expect=[("cnc.enclosed_void", None, box(-5, -5, -5, 5, 5, 5))]),
    Case("six_sides", six_sides, {"material": "aluminum"}, expect=[("cnc.setups", None, None)]),
    Case("two_sides", two_sides, {"material": "aluminum"}),
    # the hole runs 30 / cos 30 = 34.6 mm at 8 mm: 4.3 diameters, over Hubs' recommended 4
    # one cause, one finding: the inclined hole's faces no direction reaches are the inclined hole's
    Case("inclined", inclined, {"material": "aluminum"},
         expect=[("cnc.inclined_feature", None, box(-30, -4, -15, 30, 4, 15)),
                 ("cnc.hole_depth", None, box(-30, -4, -15, 30, 4, 15))]),
    Case("inclined-4axis", inclined, {"material": "aluminum", "axes": 4},
         expect=[("cnc.hole_depth", None, box(-30, -4, -15, 30, 4, 15))]),
    Case("inclined-5axis", inclined, {"material": "aluminum", "axes": 5},
         expect=[("cnc.hole_depth", None, box(-30, -4, -15, 30, 4, 15))]),
    Case("shaft", shaft, {"material": "steel", "turning": True},
         expect=[("cnc.hole_depth", None, box(-5, -5, -10, 5, 5, 80)),                 # d10, 90 deep: 9 D
                 ("cnc.hole_depth", None, box(-15, -0.75, 99.25, 15, 0.75, 100.75)),   # d1.5 across d30: 20 D
                 ("cnc.hole_depth", None, box(6, -15, 70, 10, 15, 110)),               # d4 at 45 deg
                 # the 45-degree hole's lips on the d30 surface run down to 35 deg: real knives, a stretch
                 # each, which an edge read at its middle (88 deg) missed
                 ("cnc.knife_edge", None, box(0, -16, 70, 16, 16, 110))]),
    # the d3 cross hole runs 18.3 mm through the d20 shaft: 6 D
    Case("cross_shaft", cross_shaft, {"material": "steel", "turning": True},
         expect=[("cnc.hole_depth", None, box(2.5, -10, 28.5, 5.5, 10, 31.5))]),
    # clean of turning faults; its d6 bore is 30 mm deep, 5 D
    Case("clean_shaft", clean_shaft, {"material": "aluminum", "turning": True},
         expect=[("cnc.hole_depth", None, box(-3, -3, 0, 3, 3, 30))]),
    Case("filleted", filleted, {"material": "aluminum"}),
    # the loft leaves its rectangle's corners at 43 deg to the base: a knife over each corner's stretch, its
    # base edges 103 deg at their middles
    Case("freeform", freeform, {"material": "aluminum"},
         expect=[("cnc.knife_edge", None, box(-31, -21, -1, 31, 21, 17))]),
    Case("kit", kit, {"material": "aluminum"},
         expect=[("cnc.internal_corner_sharp", "bracket", box(55, -5, 2, 65, 5, 10))]),
    Case("inch_plate", inch_plate, {"material": "aluminum"}, unit=bd.Unit.IN,
         expect=[("cnc.drill_size", None, box(-17.8, -2.6, -1.3, -12.7, 2.6, 6.4)),
                 ("cnc.corner_radius_to_depth", None, box(10.16, -12.7, -3.2, 35.56, 12.7, 6.4))]),
    Case("tiny", tiny, {"material": "aluminum"},
         expect=[("cnc.gap_width_small", None, box(-1.0, -1, 0.75, -0.7, 1, 1)),
                 ("cnc.gap_width_small", None, box(-0.55, -1, 0.75, -0.25, 1, 1)),
                 ("cnc.gap_width", None, box(0.98, -1, 0.8, 1.02, 1, 1)),
                 ("cnc.gap_width_small", None, box(0.98, -1, 0.8, 1.02, 1, 1)),
                 ("cnc.pocket_depth_to_width", None, box(0.98, -1, 0.8, 1.02, 1, 1)),
                 ("cnc.wall_thickness", None, box(-0.7, -1, 0.75, -0.55, 1, 1)),
                 ("cnc.wall_thickness_recommended", None, box(-0.7, -1, 0.75, -0.55, 1, 1))]),
    # 2.2 m: longer than the cited network's mills take (a warning), within what a gantry mill does
    Case("huge", huge, {"material": "aluminum"}, expect=[("cnc.part_size", None, None)]),
    # the 24 mm chamber's faces: no straight line reaches them and no disc that passes its bore does (an error,
    # one finding); the 16 mm one's a keyseat cutter reaches (an undercut, a warning)
    Case("chambers", chambers, {"material": "aluminum"},
         expect=[("cnc.no_line_of_sight", None, box(-32, -12, -8, -8, 12, -2)),
                 ("cnc.undercut", None, box(12, -8, -8, 28, 8, -2))]),
    Case("tooled", tooled, {"material": "aluminum", "tools": "3,6"},
         expect=[("cnc.internal_corner_radius", None, box(-10, -7, 3, 10, 7, 6))]),
    Case("windows", windows, {"material": "aluminum", "tools": "3,6,10"},
         expect=[("cnc.internal_corner_radius", None, box(-40, -10, -5, -10, 10, 5)),
                 ("cnc.corner_radius_to_depth", None, box(-40, -10, -5, -10, 10, 5))]),
    Case("through_slot", through_slot, {"material": "aluminum"},
         expect=[("cnc.pocket_depth_to_width", None, box(-35, -1.5, -10, -5, 1.5, 10)),
                 ("cnc.corner_reach", None, box(-35, -1.5, -10, -5, 1.5, 10)),
                 ("cnc.corner_radius_to_depth", None, box(-35, -1.5, -10, -5, 1.5, 10))],
         # the 10 mm slot's R5 ends are a quarter of its 20 mm depth: Hubs' third, a warning on the control too
         allow=[("cnc.corner_radius_to_depth", None, box(5, -5, -10, 35, 5, 10))]),
    Case("webs", webs, {"material": "aluminum"},
         expect=[("cnc.wall_thickness", None, box(-20.3, -0.1, -5, -19.7, 0.1, 5)),
                 ("cnc.wall_thickness_recommended", None, box(-20.3, -0.1, -5, -19.7, 0.1, 5))]),
    # each hole's mouth is cut by a long wall of the pocket, the hole whole below its floor: a partial hole, one
    # finding a hole; the bore lies whole in the floor. Clear of the pocket the same holes are none
    Case("mount_plate", mount_plate(), {"material": "aluminum", "tools": "3,6,10"},
         expect=[("cnc.partial_hole", None, box(x - 2.25, y - 2.25, -5, x + 2.25, y + 2.25, 5))
                 for x in (-15.5, 15.5) for y in (-15.5, 15.5)]),
    Case("mount_plate-clear", mount_plate(38.0), {"material": "aluminum", "tools": "3,6,10"}),
    Case("knife", knife, {"material": "aluminum"}, expect=[("cnc.knife_edge", None, box(-0.1, -7.5, -0.1, 0.1, 7.5, 0.1))]),
    Case("valley", valley(), {"material": "aluminum"}),
    Case("valley-160", valley(160.0), {"material": "aluminum"}),
    # under BALL_VOID_DEG: an obtuse crease whose flanks each face out is sharp only facing each from its own
    # direction (a ball or a side-milling tool leaves its radius): obtuse_root, a warning
    Case("valley-140", valley(140.0), {"material": "aluminum"},
         expect=[("cnc.sharp_internal_edge", None, box(-30, -20, 9.9, 30, 20, 10.1))]),
    # its floor's edges are a square end mill's along the pocket's own direction: the inclined setup makes them,
    # judged once, as that setup (one cause, one finding)
    Case("inclined_pocket", inclined_pocket, {"material": "aluminum"},
         expect=[("cnc.inclined_feature", None, box(16, -5, 1, 29, 5, 14))]),
    Case("inclined_pocket-5axis", inclined_pocket, {"material": "aluminum", "axes": 5}),
    Case("sharp_window", sharp_window, {"material": "aluminum"},
         expect=[("cnc.internal_corner_sharp", None, box(-15, -7.5, -5, 15, 7.5, 5))]),
    # the slot itself is 1 mm wide and 6 deep from the side it opens to
    Case("split_hole", split_hole, {"material": "aluminum"},
         allow=[("cnc.gap_width_small", None, box(-10, -0.5, -10, 30, 0.5, 10)),
                ("cnc.pocket_depth_to_width", None, box(-10, -0.5, -10, 30, 0.5, 10))]),
    # 0.8 mm strokes half a millimetre deep: lettering, an engraving tool's -- its sharp corners no error --
    # and gaps under 2.5 mm, micro-machining (warnings)
    Case("engraved", engraved, {"material": "aluminum"},
         expect=[("cnc.gap_width_small", None, box(-2.5, -3, 2.5, 11, 3, 3))]),
    Case("cavity", deep_cavity, {"material": "aluminum"},
         allow=[("cnc.corner_radius_to_depth", None, box(-15, -3, -1, 15, 3, 20)),
                ("cnc.corner_reach", None, box(-15, -3, -1, 15, 3, 20))]),
]


def _touches(face_box: Any, region: Box3, slack: float = 0.02) -> bool:
    (x0, y0, z0), (x1, y1, z1) = region
    return (face_box.min.X <= x1 + slack and face_box.max.X >= x0 - slack and face_box.min.Y <= y1 + slack
            and face_box.max.Y >= y0 - slack and face_box.min.Z <= z1 + slack and face_box.max.Z >= z0 - slack)


def _matches(entry: tuple[str, str | None, Box3 | None], rule: str, location: str, faces: dict[str, Any]) -> bool:
    wanted, owner, region = entry
    if wanted != rule:
        return False
    if owner is not None and not location.startswith(owner + "/"):
        return False
    if region is None:
        return True
    face = faces.get(location)
    return face is not None and _touches(face.bounding_box(), region)


class CorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = tempfile.TemporaryDirectory(prefix="cnc-corpus-")
        cls.results: dict[str, tuple[Case, Any, dict[str, Any]]] = {}
        for case in CASES:
            path = Path(cls.folder.name) / f"{case.name}.step"
            if case.unit is not None:
                bd.export_step(case.build(), str(path), unit=case.unit)
            else:
                bd.export_step(case.build(), str(path))
            result = operations.dfm(path, process="cnc", **case.options)
            document = brep.read("step", path)
            faces = {part.ref("face", n): face for part in document.parts
                     for n, face in enumerate(part.faces(), start=1)}
            cls.results[case.name] = (case, result, faces)
        cls.table = cls._score()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.folder.cleanup()

    @classmethod
    def _score(cls) -> dict[str, dict[str, int]]:
        table: dict[str, dict[str, int]] = {}
        cls.misses: list[str] = []
        cls.false: list[str] = []
        for name, (case, result, faces) in cls.results.items():
            record = result.measurements.get("rules") or {}
            failures = [(outcome["rule"], failure["location"]) for outcome in record.get("outcomes", [])
                        for failure in outcome.get("failures", [])]
            for rule, location in failures:
                row = table.setdefault(rule, {"tp": 0, "fp": 0, "planted": 0, "found": 0})
                if any(_matches(entry, rule, location, faces) for entry in case.expect + case.allow):
                    row["tp"] += 1
                else:
                    row["fp"] += 1
                    cls.false.append(f"{name}: {rule} at {location}")
            for entry in case.expect:
                row = table.setdefault(entry[0], {"tp": 0, "fp": 0, "planted": 0, "found": 0})
                row["planted"] += 1
                if any(_matches(entry, rule, location, faces) for rule, location in failures):
                    row["found"] += 1
                else:
                    cls.misses.append(f"{name}: {entry[0]} at {entry[2]}")
        lines = [f"{'rule':34} {'precision':>9} {'recall':>7} {'failures':>8} {'planted':>7}"]
        for rule in sorted(table):
            row = table[rule]
            failures = row["tp"] + row["fp"]
            precision = row["tp"] / failures if failures else 1.0
            recall = row["found"] / row["planted"] if row["planted"] else 1.0
            lines.append(f"{rule:34} {precision:9.2f} {recall:7.2f} {failures:8d} {row['planted']:7d}")
        print("\nCNC planted-defect corpus\n" + "\n".join(lines), file=sys.stderr)
        for line in cls.false:
            print(f"  false positive: {line}", file=sys.stderr)
        for line in cls.misses:
            print(f"  missed: {line}", file=sys.stderr)
        return table

    def test_every_planted_defect_is_found(self) -> None:
        self.assertEqual(self.misses, [])

    def test_no_rule_fails_where_nothing_was_planted(self) -> None:
        self.assertEqual(self.false, [])

    def test_a_tilt_off_the_world_s_axes_changes_no_verdict(self) -> None:
        # each part again, a third of a degree off the axes it was drawn along: the rules that fail and the
        # setups it takes are the part's, not its placement's
        tilt = bd.Rot(0.3, 0.2, 0)
        for name, (case, result, _) in self.results.items():
            if case.unit is not None:
                continue
            with self.subTest(case=name):
                tilted = cnc(tilt * case.build(), **case.options)
                self.assertEqual(sorted(tilted.measurements["rules"]["failed"]),
                                 sorted(result.measurements["rules"]["failed"]))
                self.assertEqual(sorted(item["setup_count"] for item in tilted.measurements["setups"]["items"]),
                                 sorted(item["setup_count"] for item in result.measurements["setups"]["items"]))

    def test_every_family_is_measured(self) -> None:
        for name, (_, result, _) in self.results.items():
            with self.subTest(case=name):
                self.assertFalse(result.measurements["partial"], result.measurements["partial_sections"])

    def test_the_inch_step_is_read_in_millimetres(self) -> None:
        _, result, _ = self.results["inch_plate"]
        self.assertEqual(result.measurements["stock"]["items"][0]["size_mm"], [101.6, 50.8, 12.7])
        diameters = sorted(hole["diameter_mm"] for hole in result.measurements["holes"]["items"])
        self.assertEqual(diameters, [5.08, 6.35])

    def test_the_assembly_reports_each_part(self) -> None:
        _, result, _ = self.results["kit"]
        self.assertEqual(sorted(item["part"] for item in result.measurements["stock"]["items"]), ["bracket", "plate"])
        self.assertIn("up to 1 setup(s) a part", result.summary)  # a part's setups, never their sum

    def test_four_axes_turn_about_the_axis_that_reaches_the_inclined_hole(self) -> None:
        setup = self.results["inclined-4axis"][1].measurements["setups"]["items"][0]
        self.assertEqual(setup["rotary_axis"], [0.0, 1.0, 0.0])
        self.assertEqual(setup["unreached_area_fraction"], 0.0)

    def test_setups_count_the_sides(self) -> None:
        counts = {name: self.results[name][1].measurements["setups"]["items"][0]["setup_count"]
                  for name in ("six_sides", "two_sides")}
        self.assertEqual(counts, {"six_sides": 6, "two_sides": 2})

    def test_an_inclined_feature_is_its_own_setup_on_three_axes(self) -> None:
        three = self.results["inclined_pocket"][1].measurements
        self.assertEqual([p["reachable"] for p in three["pockets"]["items"]], [False])
        setup = three["setups"]["items"][0]
        self.assertEqual((setup["inclined_directions"], setup["setup_count"]), ([[0.7071, 0.0, 0.7071]], 3))
        self.assertTrue(self.results["inclined_pocket-5axis"][1].measurements["pockets"]["items"][0]["reachable"])

    def test_a_window_and_a_split_hole_read_as_drawn(self) -> None:
        window = self.results["sharp_window"][1].measurements
        self.assertEqual([(p["kind"], p["depth_mm"], p["width_mm"]) for p in window["pockets"]["items"]],
                         [("through", 10.0, 15.0)])
        self.assertEqual([c["radius_mm"] for c in window["internal_corners"]["items"]], [0.0] * 4)
        self.assertEqual(window["sharp_edges"]["items"], [])
        split = self.results["split_hole"][1].measurements
        self.assertEqual([(h["diameter_mm"], h["through"]) for h in split["holes"]["items"]], [(8.0, True)])
        self.assertEqual(split["internal_corners"]["items"], [])

    def test_engraving_is_an_engraving_tool_s_and_a_beside_axis_hole_is_perpendicular(self) -> None:
        _, result, _ = self.results["engraved"]
        self.assertTrue(result.ok)
        (said,) = [f for f in result.findings if f.code == "cnc.engraving"]
        self.assertEqual(said.severity, "info")
        self.assertIn("2 shallow, narrow cavities", said.message)
        self.assertEqual(result.measurements["internal_corners"]["count"], 0)
        hole = self.results["cross_shaft"][1].measurements["holes"]["items"][0]
        self.assertEqual(hole["relation"], "perpendicular")


if __name__ == "__main__":
    unittest.main()
