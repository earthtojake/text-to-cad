---
title: cad
description: The cad skill writes parts, assemblies, mechanisms and DXF profiles as build123d scripts, builds them live in the viewer, exports files on request and checks whether a part can be machined, cut and bent, molded or 3D printed.
---

The `cad` skill turns a request for a part or an assembly into a Python script written with build123d, a Python library for B-rep CAD (solid models described by their faces and edges). `cad run` builds it into a model you see live in the viewer, saves it as an `.xbf` beside the script, and writes other files when you ask.

## What it makes

- **Model scripts you own**, usually under `src/`, that you keep editing as plain text.
- **A live model page** in the [viewer](/docs/viewer), updated on every run.
- **Mechanisms** you can pose and play in the viewer.
- **DXF profiles, gaskets and flat patterns** for laser, plasma, waterjet and routing shops.
- **STEP, STL, 3MF, GLB and DXF files**, only on request, in folders a project normally keeps out of git.

## How it works

A model is a function with no arguments, decorated with `@xbf`, that returns a build123d shape. Its dimensions are the arguments of a plain helper, and each configuration is a `@xbf` of its own, with its own id and page. Units are millimetres and +Z is up.

```python
import build123d as bd
from cad import xbf


def bracket_body(width, thickness, bore):
    body = bd.Box(width, 20, thickness)
    body = body - bd.Cylinder(bore / 2, thickness)
    body.label = "bracket"
    return body


@xbf
def bracket():
    return bracket_body(40, 6, 8)


@xbf
def bracket_wide():
    return bracket_body(60, 6, 8)


if __name__ == "__main__":
    bracket()
    bracket_wide()
```

`cad run` works like `uv run`, so the script needs no setup:

```bash
cad run src/bracket.py
```

Each call in `__main__` prints how its model built, the `.xbf` the run saves it as and its `id:`; `cad viewer src/bracket.xbf` opens its page. That `.xbf` is the model's document, the same file on every run, so the open page follows it. A warm worker keeps every kernel operation the script ran: a comment re-runs nothing, and a changed dimension re-runs only what reads it. Your agent checks each change with `cad snapshot src/bracket.xbf tmp/review.png` and an `assert` on the dimensions you gave, and resolves a face you picked in the viewer with `cad inspect`.

A number you are likely to tune, such as a wall, a fit or a hole count, can be declared as a parameter at the top of the script, with its range and unit: `WALL = xbf.param("wall", 2.0, min=1, max=5, unit="mm")`. The viewer's Params tab lists the model's parameters: change one there to see the model at that value, and Quick Edit sends the values you chose to your agent, which edits the numbers in the script and runs it.

An assembly's body calls each part model, places it, labels it and returns a `Compound`. Each part keeps its own document and id, and the labels name each placement in the viewer's tree, in references and in exports.

```python
@xbf
def assembly():   # plate and standoff_m3 are models imported from their scripts
    base = plate().shape
    post = standoff_m3().shape
    left = bd.Pos(-15, 0, 8) * post
    right = bd.Pos(15, 0, 8) * post
    left.label, right.label = "standoff_left", "standoff_right"
    return bd.Compound(children=[base, left, right], label="assembly")
```

Running a child's script alone leaves its assemblies as they were, so the assembly's own script is run to update them.

Exports are written from the model's `.xbf`, so no code changes and nothing rebuilds. Each `cad export` writes one file:

```bash
cad export src/bracket.xbf STEP/bracket.step
cad export src/bracket.xbf STL/bracket.stl
cad export src/bracket.xbf GLB/bracket.glb
cad export src/bracket.xbf 3MF/bracket.3mf
```

| Format | What it carries |
| --- | --- |
| STEP (AP242) | Names, colours and materials; not the mechanism |
| STL | Binary, in millimetres |
| 3MF | An object per part, a build item per placement |
| GLB | glTF 2.0, Y up, in metres, the assembly as a node tree |

An STL or 3MF for a print with tight fits takes `--tolerance MM`, about a tenth of the smallest clearance.

## Mechanisms and animation

A mechanism is an assembly whose parts move relative to each other: a hinge, a slide, a gripper, a robot arm. Its joints are build123d's (`RevoluteJoint`, `LinearJoint`, `CylindricalJoint`, `BallJoint`, `RigidJoint`), joined with `attach`. The value a joint is connected at is the as-built pose, the one every exported file shows, and `angular_range` or `linear_range` set its limits, in degrees and millimetres. From `cad.build123d`, a mechanism state is a named pose and a configuration sequence is joint values over time:

```python
mechanism_state(assembly, "closed", elbow=0)
mechanism_state(assembly, "open", elbow=90)
return configuration_sequence(assembly, "cycle", [(0, "closed"), (2, "open"), (5, "closed")])
```

Couplings (`gear_pair`, `rack_and_pinion_pair`, `screw_pair`) make joints move together by a ratio.

`cad inspect src/arm.xbf --ranges` finds joint stops: it turns or slides each joint alone, a degree or a millimetre at a time, until its parts meet, and names the two parts. It writes nothing; your agent writes the stops into the joint's range. `cad inspect src/arm.xbf --interference` answers exactly, on the parts' own solids, which pairs share volume, at the poses it is given:

```bash
cad inspect src/arm.xbf --interference --pose open --pose cycle@2.5
cad inspect src/arm.xbf --interference --fit pin base
```

`--fit` names a pair meant to overlap, such as a pin in a bore. Exit 0 is clear, 1 means a pair shares volume, and 3 means a pair could not be measured, which is not a pass.

An explode, a reveal or a showcase is `animation()`, a set of glTF channels on parts and no part of the mechanism. The viewer's Joints tab poses the joints, with your states as presets, and its Motion tab plays the sequences. In a GLB every configuration sequence becomes a named animation clip and every `animation()` is baked in, for Blender, three.js and the viewer to play. STEP, STL and 3MF carry placements only.

## DXF profiles and flat patterns

A DXF is the 2D file that laser, plasma, waterjet and routing shops cut from. A drawing is a `@xbf` that returns build123d 2D geometry on z=0, and one returned shape is one layer, `CUT`:

```python
HOLE_D = 4.5


@xbf
def gasket():
    with bd.BuildSketch() as cut:
        bd.Rectangle(60, 40)
        bd.Circle(HOLE_D / 2, mode=bd.Mode.SUBTRACT)
    return cut.sketch
```

A drawing with more than one CAM operation returns a `Compound` whose children's labels are their layers (`CUT`, `ENGRAVE`). From a 3D part, the drawing script calls the model and lays one of its faces on z=0 with build123d's own calls (`Plane(face).to_local_coords(face)`); a bent part is unrolled with build123d's `unfold` of the sheet it was folded from (`sheet_shells` finds a solid's), whose face map gives each bend's line for a bend layer; a vendor STEP is read with `step.read` first. Kerf is added with build123d's `offset`, never by hand-offsetting coordinates.

`cad export src/gasket.xbf DXF/gasket.dxf` runs the drawing checks and refuses the file if one fails: units are set, nothing is drawn twice, no entity has zero length, every cut profile closes, and something is drawn. The file is in millimetres, arcs stay arcs and holes stay circles, and an unchanged drawing exports an identical file on any machine. `cad snapshot` draws the file itself, and the viewer opens it as a read-only 2D drawing with its layers.

For sheet work, a cut-file check reads every entity on a cut layer as a cutter would:

```bash
cad dfm part.dxf --process sheet --material aluminum --thickness 3 --kerf 0.2
```

It reports open contours, curves cut twice, crossing contours, pieces that fall out of a hole, and holes, webs and gaps small against the thickness. A file with no units is `NOT CHECKED` until `--units mm` states them. A folded STEP or model is unfolded with a K-factor; without the shop's `--k-factor` one is read from a chart, and the flat is not a production blank. The verdicts are those of the [manufacturing checks](/docs/cad#manufacturing-checks).

## Manufacturing checks

The `dfm` check (design for manufacture) measures a part against the rules of one fabrication process and says whether it can be made that way as drawn. You get a verdict and, for each problem, the feature, the number, the limit and what to change.

The rules are general practice from published design guides, plus text-to-cad's own floors where no guide states a limit. They are not any shop's.

### What it checks

| Process | What is measured |
| --- | --- |
| CNC milling and turning | Holes, pockets, internal corners against tool radius, walls, tool access, setups, undercuts |
| Sheet cutting and bending | Bends, flanges, reliefs, holes and their distances to edges and bends, on the unfolded part |
| Injection molding | Draft, undercuts, wall thickness, ribs, bosses, projected area, clamp force |
| 3D printing | Walls, overhangs, bridges, clearances, trapped volume, build-volume fit |

It checks a model by its `.xbf` (`cad dfm part.xbf`), or another file: a STEP, an STL, a 3MF or a GLB (`cad dfm part.step`). A mesh is checked for printing only. A cut file is checked as one, `cad dfm plate.dxf` ([DXF profiles](/docs/cad#dxf-profiles-and-flat-patterns)).

### How the check runs

The check runs when your request names a process, or asks whether a part can be made by one. A named process is a requirement, so your agent builds its limits in from the first line, such as draft along the pull or radii in pocket corners. A material alone names no process, but "2 mm steel" means sheet.

The material in the model carries the process (`metals.aluminum(process=machined())`), and the shop's flags go in the docstring, so every edit runs the same check:

```python
"""A motor mount, CNC milled from 6061 on 3 axes.

Check: cad dfm src/mount.xbf --tools 3,6,10
"""
```

The check runs after every change, on the part's own `.xbf`:

| Process | Example |
| --- | --- |
| CNC | `cad dfm src/mount.xbf --process cnc --material aluminum --tools 3,6,10` |
| Sheet | `cad dfm src/mount.xbf --process sheet --material aluminum --bend-radius 2 --k-factor 0.42` |
| Molding | `cad dfm src/mount.xbf --process molding --pull y --material pc --cavities 4` |
| Printing | `cad dfm src/mount.xbf --process printing --technology sla --build-volume 145x145x185` |

The last line of the output leads with one of three states, and the exit status matches:

| State | Exit | Meaning |
| --- | --- | --- |
| `OK` | 0 | Everything was measured and no finding is an error. Warnings may remain |
| `FAILED` | 1 | A finding is an error: the process cannot make the part as drawn |
| `NOT CHECKED` | 3 | Something was not judged, such as an open shell. It is never a pass |

Exit 2 means the command itself was refused, and `--strict` fails on a warning too. `--json` holds every measurement and every rule with its outcome.

Each finding carries a rule id, the measured `value`, the `limit`, the `source` of the rule and the face or edge refs involved. Your agent resolves a ref with `cad inspect`, edits the code that made it, and repeats the check until no error remains. A feature you specified is never dropped or shrunk to clear a finding: your agent says so instead. `--candidates` ranks molding pulls or print orientations but judges nothing, so the chosen one is checked again.

### What the check leaves out

- It is not a shop's limits and not an approval. A shop's own numbers go in as options (`--tools`, `--thickness`, `--bend-radius`, `--build-volume` and others), and a specification you supply overrides the rules.
- A rule with no figure for your material or technology is `not_evaluated`, which is not a pass. A mesh cannot be checked for holes, pins or fine detail.
- Left to you: holder collisions, fixturing and tolerances for CNC; bend order, tooling access and grain for sheet; gates, weld lines, cooling and shrinkage for molding; lattices and tolerance stack-ups for printing.
- It does not say whether a part holds under load. That is a stress check, the [fea](/docs/fea) skill.
- Slicing and printing are the [print3d](/docs/print3d) skill, and checking cut parts for SendCutSend is the [sendcutsend](/docs/sendcutsend) skill.

## Ask for it

- "Make a 60 by 40 mm mounting plate, 4 mm thick, with four 4.5 mm holes 6 mm in from the corners."
- "Add a hinge to the lid of the enclosure, 0 to 110 degrees, and name two poses, shut and open."
- "Make the bracket's wall thickness and hole count something I can tune, then make the wall 2.5 mm."
- "Make a 4 second explode animation of the hinged box and export it as a GLB."
- "Make the flat pattern of this plate as a DXF for a laser. It is 3 mm 5052 aluminium and I want 0.15 mm kerf compensation."
- "Can this bracket be CNC milled from 6061 on a 3-axis mill? My shop has 3, 6 and 10 mm end mills."
- "Check the cover for injection molding in ABS, pulling along Z, with 4 cavities."
- "Will this housing print in resin on a 145 by 145 by 185 mm printer?"
- "I want this tab in 2 mm steel, laser cut and bent. Does it work, and what should I change?"

## Limits

- A model takes no parameters. A variant is another `@xbf` calling the same helper.
- A file is a detached copy, changed only when it is written again.
- A mesh (STL, 3MF, GLB) never becomes a STEP or a model, because it has no B-rep.
- A snapshot shows arrangement and appearance, not measurements.
- A linkage that closes a loop (a four-bar, a slider-crank) is kept but not posed: there is no solver.
- `ranges` does not sweep a cylindrical or spherical joint, and interference checks only the poses it is given.
- This is kinematics, not dynamics. Simulating a robot is the [robot-simulation](/docs/robot-simulation) skill.
- A face laid flat is a flat plate's profile. A folded part is unrolled with build123d's `unfold`, by a K-factor: without the shop's, the flat is not a production blank.
- The drawing checks show a well-formed cut layout, not that a shop can cut it (the [sendcutsend](/docs/sendcutsend) skill).

## The skill

This is the `cad` skill ([SKILL.md](repo:skills/cad/SKILL.md)); the manufacturing checks are its ["Can it be made?"](repo:skills/cad/SKILL.md#can-it-be-made) section. Its most useful references:

- [Models](repo:skills/cad/references/model-contract.md) and [build123d patterns](repo:skills/cad/references/build123d-modeling.md)
- [Exports](repo:skills/cad/references/exports.md) and [inspection](repo:skills/cad/references/inspection-and-validation.md)
- [Kinematics](repo:skills/cad/references/kinematics.md) and [animation](repo:skills/cad/references/animation.md)
- [2D profiles and DXF](repo:skills/cad/references/2d-profiles-and-dxf.md) and [sheet metal cut files](repo:skills/cad/references/manufacturing-sheet-metal.md#cut-files-dxf)
- The manufacturing checks, one per process: [CNC machining](repo:skills/cad/references/manufacturing-cnc.md), [sheet metal](repo:skills/cad/references/manufacturing-sheet-metal.md), [injection molding](repo:skills/cad/references/manufacturing-injection-molding.md) and [3D printing](repo:skills/cad/references/manufacturing-printing.md)
- [Reading a review](repo:skills/cad/references/manufacturing-review.md), and [every rule](repo:docs/design/dfm.md)

Related pages: the [viewer](/docs/viewer).
