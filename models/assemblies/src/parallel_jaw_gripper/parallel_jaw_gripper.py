"""Parametric two-finger parallel-jaw gripper for small robot arms.

Sized for hobby/research manipulation at LeRobot / LeKiwi / SO-100 scale:
a 50x50mm base plate bolts to the arm's end-effector flange, a single
central rail carries two sliding jaws, and each jaw tip carries a V-groove
for self-centering on 5-20mm diameter cylindrical stock (dowels, tubing,
bottle necks, and similar round objects common in tabletop manipulation
tasks).

Coordinate convention:
- Units mm. Origin at the center of the base plate's mounting face.
- +Z is the reach direction: the plate's top face is at Z=0, the jaws
  extend toward +Z, and the gripped object's own axis runs along Z.
- +X is the jaw travel axis (open/closed); +Y is across the rail.

Every dimension a person is likely to tune -- the outer envelope, the
stroke, the jaw length, the grasp range, the mounting pattern -- is a
plain constant at the top of the file. The V-groove's width and depth are
*derived* from the stroke and the grasp range, not hand-picked: closing
from fully open (gap = JAW_STROKE) to fully closed (gap = 0) sweeps
exactly MAX_GRASP_DIA down to MIN_GRASP_DIA, so widening the grasp range
or the stroke reshapes the groove automatically (see `groove_half_gap`).

Each jaw rides the rail on its own LinearJoint ("jaw_right"/"jaw_left"),
0 (touching at center) to HALF_STROKE (fully open), on opposite +X/-X
axes. The two joints are independent; the named states below (open,
closed, grip) hold them symmetric. As built, both sit at
DISPLAY_HALF_GAP, the pose that grips SAMPLE_WORKPIECE_DIA, shown with a
reference cylinder standing in for the gripped object (toggle
SHOW_SAMPLE_WORKPIECE off to see the gripper alone). Named states:
"open" (fully open), "closed" (the mechanical limit -- jaws touching at
center, which overlaps the sample workpiece if one is shown, since
nothing is there to stop them) and "grip" (as built). The "cycle"
configuration sequence animates open -> grip -> grip (a hold) -> open,
baked into every exported GLB; a player loops the clip.

Simplifications: the rail's support rib cantilevers ~5mm past the base
plate's edges on each side (needed so the rail backs up the jaw bores
across the full stroke, see RAIL_LENGTH below); a real build would likely
widen the plate or add separate end brackets. No drive mechanism (screw,
belt, or actuator horn) is modelled, only the sliding kinematics.
"""

from __future__ import annotations

import math

import build123d as bd
from bd_materials import metals

from cad import model
from cad.build123d import configuration_sequence, mechanism_state

# ---------------------------------------------------------------------------
# Base mounting plate (bolts to the robot arm's end-effector flange)
# ---------------------------------------------------------------------------
PLATE_SIZE = 50.0  # mm, square
PLATE_THICKNESS = 4.0
MOUNT_HOLE_SPACING = 25.0  # 4x M3 clearance holes, square pattern
MOUNT_HOLE_DIA = 3.2  # M3 clearance

# ---------------------------------------------------------------------------
# Central rail -- both jaws slide on this one rail
# ---------------------------------------------------------------------------
RAIL_DIA = 6.0
RAIL_CLEARANCE = 0.4  # diametral, sliding fit
RAIL_HEIGHT = 7.0  # rail centerline above the plate's top face
RIB_WIDTH = 10.0  # support rib the rail rests on, cast with the plate
RIB_HEIGHT = RAIL_HEIGHT - RAIL_DIA / 2
BORE_DIA = RAIL_DIA + RAIL_CLEARANCE  # clearance hole through each jaw
RIB_CLEARANCE = 0.5  # relief so a jaw's base can straddle the rib and slide

# ---------------------------------------------------------------------------
# Jaw travel and outer envelope
# ---------------------------------------------------------------------------
OUTER_WIDTH_OPEN = 60.0  # overall jaw-to-jaw outer width, fully open
JAW_STROKE = 20.0  # total gap change, fully closed (0) to fully open
JAW_LENGTH = 40.0  # jaw reach, plate top face to tip
JAW_WIDTH = 16.0  # jaw footprint across the rail (Y)

HALF_STROKE = JAW_STROKE / 2.0  # each jaw's own travel from center
JAW_THICKNESS = (OUTER_WIDTH_OPEN - JAW_STROKE) / 2.0  # solves the envelope

# the bore's own width (= JAW_THICKNESS) sweeps this much past each jaw's
# center travel, so the rail must span the full open width to always back
# up the bore
RAIL_LENGTH = OUTER_WIDTH_OPEN

# ---------------------------------------------------------------------------
# V-groove tip: derived from the stroke and the grasp range, not hand-picked
# ---------------------------------------------------------------------------
MIN_GRASP_DIA = 5.0
MAX_GRASP_DIA = 20.0
GROOVE_SETBACK = 16.0  # jaw base length kept solid, clears the rail bore

_r_min = MIN_GRASP_DIA / 2.0
_r_max = MAX_GRASP_DIA / 2.0
# groove_half_gap(r) = K * r - GROOVE_DEPTH is the face-to-face half-gap a
# V of half-angle atan(GROOVE_HALF_WIDTH / GROOVE_DEPTH) needs to be tangent
# to a circle of radius r; solving groove_half_gap(r_min) = 0 and
# groove_half_gap(r_max) = HALF_STROKE gives K and the groove dimensions.
GROOVE_K = HALF_STROKE / (_r_max - _r_min)
assert GROOVE_K > 1, "HALF_STROKE must exceed (MAX_GRASP_DIA - MIN_GRASP_DIA) / 2"
GROOVE_DEPTH = GROOVE_K * _r_min
GROOVE_HALF_WIDTH = GROOVE_DEPTH / math.sqrt(GROOVE_K**2 - 1)
GROOVE_LENGTH = JAW_LENGTH - GROOVE_SETBACK


def groove_half_gap(radius: float) -> float:
    """Face-to-face half-gap for the V-groove to be tangent to a circle of this radius."""
    return GROOVE_K * radius - GROOVE_DEPTH


# ---------------------------------------------------------------------------
# Sample workpiece: a reference cylinder shown gripped, for illustration only
# ---------------------------------------------------------------------------
SHOW_SAMPLE_WORKPIECE = True
SAMPLE_WORKPIECE_DIA = 10.0  # within [MIN_GRASP_DIA, MAX_GRASP_DIA]
SAMPLE_WORKPIECE_LENGTH = 40.0
assert MIN_GRASP_DIA <= SAMPLE_WORKPIECE_DIA <= MAX_GRASP_DIA
DISPLAY_HALF_GAP = groove_half_gap(SAMPLE_WORKPIECE_DIA / 2.0)

# ---------------------------------------------------------------------------
# "cycle" animation timing (seconds): open -> close onto the workpiece ->
# hold -> open again; a player repeats the clip, so it starts and ends on
# the same "open" state to loop seamlessly
# ---------------------------------------------------------------------------
CLOSE_DURATION = 1.5
HOLD_DURATION = 1.0
OPEN_DURATION = 1.5


def make_base_plate():
    plate = bd.Box(
        PLATE_SIZE, PLATE_SIZE, PLATE_THICKNESS,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    rib = bd.Box(
        RAIL_LENGTH, RIB_WIDTH, RIB_HEIGHT,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    plate += bd.Pos(0, 0, PLATE_THICKNESS) * rib

    half = MOUNT_HOLE_SPACING / 2.0
    for sx in (-1, 1):
        for sy in (-1, 1):
            hole = bd.Cylinder(
                MOUNT_HOLE_DIA / 2.0, PLATE_THICKNESS,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
            plate -= bd.Pos(sx * half, sy * half, 0) * hole

    plate.label = "base_plate"
    plate.material = metals.aluminum()
    return plate


def make_rail():
    rail = bd.Cylinder(RAIL_DIA / 2.0, RAIL_LENGTH, rotation=(0, 90, 0))
    rail.label = "rail"
    rail.material = metals.alloy_steel()
    return rail


def make_jaw():
    """A jaw in its own local frame: inner (gripping) face at local X=0,
    material extending to +X, base at local Z=0, tip at local Z=JAW_LENGTH."""
    jaw = bd.Box(
        JAW_THICKNESS, JAW_WIDTH, JAW_LENGTH,
        align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN),
    )

    bore = bd.Cylinder(BORE_DIA / 2.0, JAW_THICKNESS + 2.0, rotation=(0, 90, 0))
    jaw -= bd.Pos(JAW_THICKNESS / 2.0, 0, RAIL_HEIGHT) * bore

    # relief slot so the jaw's base can straddle the support rib and slide
    # along it instead of colliding with it
    notch_half_width = RIB_WIDTH / 2.0 + RIB_CLEARANCE
    notch_height = RIB_HEIGHT + RIB_CLEARANCE
    notch = bd.Box(
        JAW_THICKNESS + 2.0, 2.0 * notch_half_width, notch_height,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    jaw -= bd.Pos(JAW_THICKNESS / 2.0, 0, 0) * notch

    half_w = GROOVE_HALF_WIDTH
    groove_profile = bd.Polygon(
        (0, -half_w), (GROOVE_DEPTH, 0), (0, half_w),
        align=None,
    )
    groove = bd.extrude(groove_profile, GROOVE_LENGTH, dir=(0, 0, 1))
    jaw -= bd.Pos(0, 0, GROOVE_SETBACK) * groove

    jaw.label = "jaw"
    jaw.material = metals.aluminum()
    return jaw


def make_sample_workpiece():
    workpiece = bd.Cylinder(
        SAMPLE_WORKPIECE_DIA / 2.0, SAMPLE_WORKPIECE_LENGTH,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    workpiece.label = "sample_workpiece"
    workpiece.color = "#b5452f"
    return workpiece


@model
def parallel_jaw_gripper():
    plate = make_base_plate()

    rail_z = PLATE_THICKNESS + RAIL_HEIGHT
    rail = bd.Pos(0, 0, rail_z) * make_rail()
    rail.label = "rail"
    rail.material = metals.alloy_steel()

    parts = [plate, rail]
    jaws = {}
    # built at X=0 (fully closed, joint value 0) on each side; connect_to
    # below then slides each jaw out to its as-built position
    for sx, name in ((1, "jaw_right"), (-1, "jaw_left")):
        jaw_local = make_jaw()
        jaw = jaw_local if sx > 0 else bd.mirror(jaw_local, about=bd.Plane.YZ)
        jaw = bd.Pos(0, 0, PLATE_THICKNESS) * jaw
        jaw.label = name
        jaw.material = metals.aluminum()

        axis = bd.Axis((0, 0, rail_z), (sx, 0, 0))  # +value opens this jaw
        slide = bd.LinearJoint(name, rail, axis=axis, linear_range=(0, HALF_STROKE))
        bd.RigidJoint(name, jaw, bd.Location(axis.position))
        slide.connect_to(jaw.joints[name], position=DISPLAY_HALF_GAP)

        jaws[name] = jaw
        parts.append(jaw)

    if SHOW_SAMPLE_WORKPIECE:
        workpiece_z = PLATE_THICKNESS + GROOVE_SETBACK
        workpiece = bd.Pos(0, 0, workpiece_z) * make_sample_workpiece()
        parts.append(workpiece)

    assembly = bd.Compound(children=parts, label="parallel_jaw_gripper")

    mechanism_state(assembly, "open", jaw_right=HALF_STROKE, jaw_left=HALF_STROKE)
    mechanism_state(assembly, "closed", jaw_right=0, jaw_left=0)
    mechanism_state(assembly, "grip", jaw_right=DISPLAY_HALF_GAP, jaw_left=DISPLAY_HALF_GAP)

    t_close = CLOSE_DURATION
    t_hold = t_close + HOLD_DURATION
    t_open = t_hold + OPEN_DURATION
    configuration_sequence(assembly, "cycle", [
        (0.0, "open"),
        (t_close, "grip"),
        (t_hold, "grip"),
        (t_open, "open"),
    ])

    return assembly


if __name__ == "__main__":
    parallel_jaw_gripper()
