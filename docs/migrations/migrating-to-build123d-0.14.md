# Migrating model code to build123d 0.14

`cad[build123d]` moves from build123d 0.13 to build123d 0.14, on the same OpenCascade 8
(`cadquery-ocp-novtk` 8.0.x). Most models build unchanged. This guide lists what a model written for
0.13 may need: a few calls now raise or return something else, a few give different geometry
without an error, and some names are deprecated. build123d's own
[release notes](https://github.com/gumyr/build123d/releases/tag/v0.14.0) have the full list.

A document built on 0.13 still opens, views and exports as it is. Its next build runs every body
again, since the build closure keys the build123d version.
A part whose 2-D profile has rounded corners (`RectangleRounded`, a 2-D fillet) gets another key when
it is rebuilt on 0.14: build123d makes the corner arcs the other way round. What its old key kept, its
mesh and facts, is made again once. Its DXF holds the same arcs written by other angles (270 to 360
where 0.13 wrote -90 to 0), so the file's bytes differ and what it draws does not.
An engineering drawing (`cad.eng_drawing`) shows the hidden lines build123d's `drawing_view` gives, tangent
ones included: its PDF can hold more dashed lines than before, and its visible lines are the same.

## Geometry that changes without an error

Check these first: the build succeeds, so only the model's own checks or a snapshot show them.

| Was | Now | To keep the 0.13 result |
| --- | --- | --- |
| `Plane.rotated((rx, ry, rz))` turned about the world axes | It turns about the plane's own x, y and z directions | Nothing, for a plane aligned with the world axes. For any other plane, negate the angles that change it |
| `extrude(..., taper=)` swept a B-spline side | A straight extrusion, then a draft: sharp concave corners stay sharp, sides are planes and cones | Nothing to change in the call; a taper that collapses the profile now raises `RuntimeError` |
| `extrude(until=..., taper=)` dropped the taper | It applies it | Remove the `taper` if the model relied on it being ignored |
| `faces().filter_by(Axis.Z)` kept planar faces normal to Z | It also keeps faces turned about an axis parallel to Z: cylinders, cones, spheres, tori | Add `.filter_by(GeomType.PLANE)` where the model wanted planes only |
| `Edge.param_at`, `param_at_point` on a reversed edge or wire measured from the other end | They measure from the same end as `position_at` | Use `1 - u` where the model corrected for it |
| `Color(0x000000)` was white | It is black | Nothing, unless the model relied on the old value |
| A constrained arc ran in either direction | It runs from the first tangency to the second | Swap the tangencies if the arc comes out the other way |
| `import_step` wrapped a part exported with a location in a `Compound` | It returns the shape itself | Read the shape directly instead of its one child |
| `Line - Rectangle` was a `Sketch` holding edges | It is a `Curve`; a `-` returns the kind it was cut from | Use the result as a curve |
| A `set` of `Vertex` objects iterated in the order of their positions (cad hashed a vertex by its point) | It iterates in memory order, as a set of edges or faces always did, so the order can change from run to run | Iterate a list, or de-duplicate with `dict.fromkeys(...)`, which keeps first-seen order |

## Calls that raise or return something else

| Was | Now |
| --- | --- |
| An operation that leaves nothing returned `None` or a bare `Compound` | It returns an empty shape of its class (`Part()`, `Sketch()`, `Curve()`). Test `if not result:` or `result.is_empty`, never `is None` |
| `BuildPart().part`, `BuildSketch().sketch`, `BuildLine().line` could be `None` | Never `None`; empty until something is added |
| `intersect()` that met nothing returned `None` | An empty `ShapeList` |
| `Face.wire()` on a face with holes returned its outer wire | It raises: use `face.outer_wire()` |
| `Solid(shell)` of an open shell returned an invalid solid | It raises `ValueError` |
| `Face.wrap(..., extension_factor=)`, `Face.wrap_faces(..., extension_factor=)` | `extension_factor` is gone; `tolerance` is the largest 3D error of an interpolated curve |
| Exporting an empty shape | Raises `ValueError` |
| `make_text(..., single_line_width=)` | Always a `Compound`; the `"singleline"` font is now Relief SingleLine Clean, and the old one is no longer shipped |

## Deprecated names

They still work. A build that calls one warns, naming the model's line; the new spelling silences it.

| Deprecated | Use |
| --- | --- |
| `joint.connect_to(other, ...)` | `joint.attach(other, ...)`: the same call, the same arguments, and the same rule (this joint's part stays, the other's moves) |
| `shape.project_to_viewport(origin, up, look_at)` | `shape.drawing_view(origin, up, look_at)`, which returns `visible, hidden` the same way |
| `SortBy.LENGTH`, `SortBy.AREA`, `SortBy.VOLUME`, `SortBy.DISTANCE` | `sort_by(Edge.length)`, `sort_by(Face.area)`, `sort_by(Solid.volume)`, `sort_by_distance(point)`; the same for `group_by` |
| `project(...)`, `Mixin1D.project(...)` | `project_to_plane(...)` or `project_to_shape(...)` |
| `project_workplane(...)` | The `Plane` constructor |
| `Solid.make_loft`, `Shell.make_loft` | `Solid.loft`, `Shell.loft` |
| `Draft`, `SlotArc`, `IntersectingLine` | `Drafting`, `SlotCurve`, `PolarLine(start, other, direction=...)` |
| `make_brake_formed` | `BuildSheet` |
| `shape.is_null` | `shape.is_empty` |
| `ExportDXF` colours as `ColorIndex` | Any `ColorLike` |

## Joints

A part's `joints` is a `JointDict` now: assigning a joint into it binds the joint to that part, and a
joint is carried along when its part is moved, copied, scaled, mirrored or cut. cad's mechanism reads
joints as before: by `attach` (or `connect_to`) where the model joined them, by label everywhere else.
Three cases build differently from what the release notes suggest:

| Model does | What cad does |
| --- | --- |
| Mirrors a jointed part | The joint is carried to its mirrored place but keeps its turning sense and its range, so its motion is not the mirror of the original's: the build refuses a moving joint whose part was mirrored, at whatever value it was connected (two mirrors make a turn, and are none; a fixed joint is kept). Mirror the parts before they hold joints, and build the mirrored side's joints where that side stands |
| Copies jointed parts one at a time after `attach` | A copy's joint still points at the original's partner: the build refuses it. Copy the group that holds both parts (`Pos(...) * Compound(children=[base, arm])`), which pairs each copy with its own |
| Makes a joint inside a `Locations` context | One joint per location: of two or more, each labelled with its index (`hinge0`, `hinge1`), or by a list of labels, one each; of one, the label as given (`hinge`). A location given in world coordinates is moved by the context's location again. Pair the other side by the joint's label, or make the joint outside the context |

## Sheet metal

build123d 0.14 models sheet metal itself. `BuildSheet(thickness=, bend_radius=, k_factor=)` holds a part's
sheet: a sketch is its base, and `flange`, `hem`, `jog`, `bend`, `corner_relief` and `bend_relief` fold and
relieve it. `thicken(sheet, sheet_parameters=)` is its solid, and `unfold` its flat pattern, with a face map
that gives each bend's angle, radius, direction and bend line:

```python
@dxf
def bracket_flat():
    with bd.BuildSheet(thickness=2, bend_radius=2, k_factor=0.42) as sheet:
        ...
    flat, face_map = bd.unfold(sheet.sheet, sheet.sheet_parameters, align=bd.Align.MIN)
    bends = [face_map[face] for face in flat.faces() if face_map[face].is_bend]
    cut = flat.clean()  # read the face map before cleaning: clean merges the bend faces
    cut.label = "CUT"
    up = bd.Compound([b.bend_line for b in bends if b.up], label="BEND_UP")
    down = bd.Compound([b.bend_line for b in bends if not b.up], label="BEND_DOWN")
    return bd.Compound(children=[cut, up, down])
```

A part modelled as a solid unfolds the same way once `sheet, _, t = bd.sheet_shells(part)` takes it back to
its sheet, one part at a time. `cad.build123d.unfold` is retired in favour of these calls: it still answers,
with a warning, for at least one minor release. Its flat pattern is theirs given the K-factor it used (the one
passed, else Hubs's chart's: for steel 0.38 to an inside radius of 1 t, 0.43 to 3 t, 0.5 beyond; build123d's
own default is 0.5), with its `bend_lines=True` lines read from the face map as above, and turned over where it
lies the other side up (`flat.mirror(bd.Plane.YZ)`, and each bend line with it): `unfold` lays the pattern as
the sheet lies, which the retired call did not always. `cad dfm --process sheet` checks the part as before,
given the thickness, bend radius and K-factor the model used (`--thickness`, `--bend-radius`, `--k-factor`).
