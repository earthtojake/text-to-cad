---
title: implicits
description: The implicits skill writes implicit models in GSL (lattices, gyroid infill, blended organic shapes, quick concept forms), shows them live in the viewer with a slider for each parameter, answers questions about them from the field and exports a checked mesh.
---

The `implicits` skill models a part as a field: a function that says, at every point in space, how far the part's surface is, negative inside. The model is a `.gsl` file, written in GSL, the language of [omega-core](https://github.com/Gradient-Control-Laboratories/omega-core), Gradient Control Laboratories' toolchain for implicit (signed-distance) models. Blends, shells, offsets and lattices are arithmetic on a field, so this is the skill for what a solid modeller makes badly: a gyroid infill, a strut lattice, a smooth blend between any two shapes. An exact part, with fits, threads or a STEP for a supplier, is the [cad](/docs/cad) skill's.

## What it makes

- **A `.gsl` file you own**: a few dozen lines of plain text that you and your agent keep editing.
- **A live page** in the [viewer](/docs/viewer), drawn from the field itself, with a slider for each parameter.
- **Answers about the model**: a wall's thickness, the clearance between two bodies, whether they interfere, a volume and a mass, each measured on the field or proven, never read off a picture.
- **A mesh, on request**: a GLB, an STL or a 3MF, checked against the field before it is written.

## How it works

A model opens with `@scene(size)`, the cube it lives in, in millimetres about the origin. A number you are likely to tune carries `@range(lo, hi)`. This one is a pad with a solid rim around a gyroid core:

```gsl
@scene(100)

// A pad: a solid rim around a gyroid core, open at the top and the bottom.
@range(40, 70) width = 60.0;
@range(6, 16) height = 10.0;
@range(1.5, 5) rim = 3.0;
@range(5, 12) cell = 8.0;

outline = rectangleXYCentered([0, 0], [width, width], intersectRound(8));
body = extrude(outline, -height / 2, height / 2);
ring = shell(outline, rim, -1);
gyroid = lattice.solidify(normalizeField(tpms.gyroid([cell, cell, cell])), 0, 1.0);
core = intersectSharp(gyroid, outline + rim / 2);

pad = intersectSharp(unionRound(ring, core, 1), body);
return pad;
```

Every shape is a number at the point being asked about, so shapes combine by arithmetic: `outline + rim / 2` is the outline drawn in by half the rim, and `unionRound(ring, core, 1)` joins the rim and the lattice with a 1 mm round blend. The functions are GSL's library: primitives and profiles, blends, lattices, patterns, holes. The language changes between releases, so your agent reads each function from the installed toolchain's own reference, `cad run gsl skill`, and not from memory.

### Tuning it in the viewer

The viewer draws the field directly, so there is no build and no mesh to wait for. The page's Params tab lists `width`, `height`, `rim` and `cell` as sliders, and the model follows as you drag one. Save writes the values into the file. The page reloads when the file changes, so an edit your agent makes shows at once. You can draw on the view to point something out, and measure from point to point.

Your agent sets each slider's range to the values that give a good part, and checks the two ends of it: nothing else holds a model to its ranges.

### Checking a change

After each edit the model is compiled, meshed, and the mesh checked against the field:

```bash
cad gsl validate pad.gsl
```

```text
OK pad.gsl: 540726 triangles, 17054.1 mm3, 60 x 60 x 10 mm, in @scene(100)
```

A pass means the mesh is closed and manifold, faces outward, stops short of the `@scene` box and holds the volume the field does. Dimensions are then checked on the field, with no mesh. A question is one JSON request, here the field of the rim at two points:

```json
{"op": "eval", "source": "pad.gsl", "exprs": ["ring"], "points": [[28.5, 0, 0], [30.1, 0, 0]]}
```

```bash
cad run gsl eval ask.json
```

The answer is -1.5 and 0.1: the first point is 1.5 mm inside the rim, the middle of a 3 mm wall, and the second is 0.1 mm outside it.

| Question | How it is answered |
| --- | --- |
| How big is it, where is a face | The field's value at points, and the part's box where it can be proven |
| Do two bodies touch, how much clearance is there | A proof that the bodies keep a distance over a whole region, or the place and depth where they do not |
| Does that hold at every slider value | The same proof over every parameter's whole range at once, with the values where it fails |
| How thick is a wall | A point put on the wall's face, then the field read along the normal to the far side |
| How heavy is it | The volume, bracketed, times the material's density |

To see the form for itself, your agent draws the field to a picture (`cad run gsl render`), which takes about a second.

### Exporting a mesh

```bash
cad gsl mesh pad.gsl pad.3mf
cad gsl mesh pad.gsl pad-10.stl --define cell=10
```

The mesh is checked as `validate` checks it, and one that fails is not written. `--define` meshes the same model with another value for one of its names, and `--depth 10` meshes finer. Whether the mesh will print is the printing check of the `cad` skill's [manufacturing checks](/docs/cad#manufacturing-checks), and slicing it is the [print3d](/docs/print3d) skill.

## Ask for it

- "Make a 60 mm square pad, 10 mm thick, with a gyroid core inside a 3 mm solid rim. Give me sliders for the cell size and the rim."
- "Blend two spheres into one smooth grip, with a 2 mm skin over a gyroid infill."
- "Rough out an L bracket with a boss as a quick implicit concept, so I can look at its proportions."
- "In `fit.gsl`, how much clearance is there between the pin and the housing, and does it hold over the whole range of the pin's radius?"
- "How heavy is `pad.gsl` in PETG?"
- "Export `pad.gsl` as a 3MF with a 10 mm cell."

## Limits

- **A mesh is the only export.** There is no STEP, no exact face and no tolerance. Bores, threads and fits are modelled with the [cad](/docs/cad) skill, and a concept that has to become an exact part is modelled again there, in build123d.
- **Blend radii are nominal.** A round blend is a true fillet of its radius only where two faces meet at 90 degrees, and it adds material where two faces lie in one plane.
- **A lattice's wall is not always the thickness written.** A gyroid sheet written as 1 mm measures 0.95 mm, so a wall that matters is measured.
- **Less can be proven about a lattice.** Its volume usually cannot be bracketed in the time allowed, which the check reports. Its mass is then taken from the checked mesh, and your agent says so.
- **A passing check is a closed mesh of the field.** It does not say the part can be printed or that a dimension is the one you asked for.
- **Slider ranges are not enforced.** A value outside its range still draws and still meshes; the mesh it makes is checked like any other.
- **In the viewer**, a measurement runs from point to point. A field has no faces or edges to measure.
- **Platforms.** omega-core runs on macOS and Linux. On Windows a GSL command refuses and says so.

## The skill

This is the `implicits` skill ([SKILL.md](repo:skills/implicits/SKILL.md)). Its references:

- [Shapes, blends and lattices](repo:skills/implicits/references/modeling.md)
- [Asking the field](repo:skills/implicits/references/field-queries.md)

Related pages: [cad](/docs/cad), [print3d](/docs/print3d) and the [viewer](/docs/viewer).
