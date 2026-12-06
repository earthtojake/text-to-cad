# parallel_jaw_gripper models

Parametric two-finger parallel-jaw gripper for small arms at LeRobot /
LeKiwi / SO-100 scale. A 50x50 mm aluminium base plate bolts to the arm's
end-effector flange on a 25 mm square of four M3 clearance holes; a single
central steel rail carries both aluminium jaws, which slide symmetrically
so the outer envelope opens from 40 mm closed to `OUTER_WIDTH_OPEN` (60 mm)
fully open across `JAW_STROKE` (20 mm total gap change). Each jaw tip
carries a V-groove sized for 5–20 mm diameter round stock, the usual
target for tabletop manipulation (dowels, tubing, bottle necks).

| Script                  | Model                              | Description                                          |
|-------------------------|------------------------------------|------------------------------------------------------|
| parallel_jaw_gripper.py | `parallel_jaw_gripper` (`@model`)  | Two aluminium jaws on one steel rail, 2 sliding DoF  |

Build from this folder: `python parallel_jaw_gripper.py`.

The makers (`make_base_plate`, `make_rail`, `make_jaw`,
`make_sample_workpiece`) are plain functions in one body; `make_jaw` runs
once and `bd.mirror(..., about=bd.Plane.YZ)` gives the opposite side.
`groove_half_gap(radius)` is the V-groove's tangent-circle half-gap
helper: `GROOVE_DEPTH` and `GROOVE_HALF_WIDTH` are derived from
`MIN_GRASP_DIA`, `MAX_GRASP_DIA`, and `JAW_STROKE` so that closing from
fully open to fully closed sweeps the entire grasp range, and widening
either reshapes the groove automatically (`GROOVE_K > 1` is asserted).
Every dimension a person is likely to tune is a plain constant at the top
of the file; `JAW_THICKNESS` is solved from `OUTER_WIDTH_OPEN` and
`JAW_STROKE` so the envelope stays fixed when the stroke changes.

Materials: aluminium (`metals.aluminum()`) on the plate and both jaws;
alloy steel (`metals.alloy_steel()`) on the rail. The sample workpiece
shown gripped carries only a colour (`#b5452f`) and no material, since
it is illustration, not part of the gripper; `SHOW_SAMPLE_WORKPIECE =
False` removes it.

Joints (build123d, each built at value 0 and slid out at `connect_to` to
the as-built pose):

- `jaw_right` and `jaw_left` are `LinearJoint`s on the rail with
  `linear_range=(0, HALF_STROKE)` and opening axes `+X` and `-X` so a
  positive value opens each jaw outward; a matching `RigidJoint` of the
  same label on each jaw mates to the rail. Both are set to
  `DISPLAY_HALF_GAP = groove_half_gap(SAMPLE_WORKPIECE_DIA / 2)` as built,
  the pose that grips a 10 mm cylinder.

Three named states (`mechanism_state`): `open` (both joints at
`HALF_STROKE`), `closed` (both at 0, the mechanical limit, which overlaps
the sample workpiece if one is shown), and `grip` (the as-built pose).
`cad model snapshot "$ID" open.png --pose open` renders any of them.

The `cycle` configuration sequence (4 s total: 1.5 s close, 1 s hold,
1.5 s open) animates `open -> grip -> grip -> open`, bakes into the
exported GLB (`cad model export "$ID" GLB/parallel_jaw_gripper.glb`), and
loops seamlessly in a player since start and end are the same state.

Simplifications: `RAIL_LENGTH = OUTER_WIDTH_OPEN` so the rail spans the
full open width and always backs up each jaw's bore; the support rib
under the rail therefore cantilevers ~5 mm past the plate's edges on each
side, which a real build would address by widening the plate or adding
separate end brackets. No drive mechanism (screw, belt, or actuator horn)
is modelled — only the sliding kinematics.
