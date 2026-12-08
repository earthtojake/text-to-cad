---
name: implicits
description: Designs implicit (signed-distance) models in GSL - lattices, gyroids and infill, smooth blended organic shapes, quick concept forms - written as `.gsl` files and shown live in the text-to-cad viewer with adjustable parameters. Use when the person asks for an implicit, SDF or GSL model, a lattice or infill, or a blended organic shape, or works with a `.gsl` file, including questions about one (mass, wall thickness, clearances, interference), answered by querying the field. Not for exact parts for manufacturing from STEP, which the cad skill models in build123d.
license: MIT
metadata:
  repository: earthtojake/text-to-cad
---

# Implicit models in GSL

A model is one `.gsl` file: a field over space, in millimetres, negative inside the part and positive
outside. Booleans, blends, shells, offsets and lattices are arithmetic on that field, so GSL makes
easily what B-rep modelling makes badly: a smooth blend between any two shapes, a gyroid or a strut
lattice, an infill that follows a skin. The viewer draws the field itself, with the model's parameters
as sliders, and the field answers questions about the part (a wall, a clearance, a volume) with no
mesh. A mesh is made when a file is wanted, and a mesh is all a model exports: it has no exact faces
and holds no tolerance.

So an exact part is not this skill's. A part with fits, threads or faces to machine, or one that has
to leave as STEP, is modelled in build123d with the cad skill: say so and use it, never approximate
the part here. A lattice or an infill has no exact form and stays a mesh.

## Start with the task

| Task | Start with | Reference |
| --- | --- | --- |
| Write or edit a model | A `.gsl` that opens with `@scene(size)` | [Write a model](#write-a-model) |
| Find a function, or how one is called | `cad run gsl skill`, the installed library's own reference | [The library](#the-library) |
| A lattice or an infill | A `lattice` field, run into its skin and joined to it by a round blend | [Lattices and infill](references/modeling.md#lattices-and-infill) |
| A blended organic shape | `unionRound` and its family | [Blends](references/modeling.md#blends) |
| A quick concept of a part | The library's `extrude`, `revolve`, holes and patterns | [A quick concept](references/modeling.md#a-quick-concept) |
| Let the person tune a dimension | `@range(lo, hi) name = value;` | [Parameters](#parameters-the-person-tunes) |
| Check a change | `cad gsl validate part.gsl`, then the field | [Check each change](#check-each-change) |
| Answer a question about a model: mass, a wall, a clearance, interference | `cad run gsl eval` | [Ask the field](#ask-the-field), [field queries](references/field-queries.md) |
| Export a mesh | `cad gsl mesh part.gsl part.3mf` | [A mesh, when a file is wanted](#a-mesh-when-a-file-is-wanted) |
| Show the model; what the person can do on its page | `cad viewer --json part.gsl` | [Show the model](#show-the-model) |

## Setup

Written for `cad==0.11.22`. Before first use in a chat, run `cad --version`. If it fails, or `cad` is missing or older
than 0.11.12, run `uv tool install --force cad`. If it is older than the release this skill was written for, run
`cad update`.

If cad is a major or minor version newer than this skill, tell the person to update the text-to-cad plugin:
https://github.com/earthtojake/text-to-cad
A project written for an earlier version may need changes; the migration guides say what:
https://github.com/earthtojake/text-to-cad/tree/main/docs/migrations

`gsl`, GSL's compiler and evaluator, is omega-core's (0.2.0 or later). `cad` fetches it the first time
a command needs it (the `omega` integration, `cad[omega]`), nothing to install. It runs on macOS and
Linux only: on Windows cad refuses a GSL command, saying so. `cad gsl ...` are cad's checked
operations on a model, and `cad run gsl ...` is `gsl` as it is (`cad run gsl --help`). Paths are
relative to the working directory.

## Write a model

`pad.gsl`:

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

```bash
cad gsl validate pad.gsl
```

```text
OK pad.gsl: 540726 triangles, 17054.1 mm3, 60 x 60 x 10 mm, in @scene(100)
```

- **`@scene(size)` is the first line**: the cube the model lives in, an edge of `size` mm centred on
  the origin. Model about the origin and leave room: `validate` and `mesh` refuse a model with no
  `@scene`, and one that reaches its box.
- **A shape is a number at `p`**, the point being asked about: its distance to the shape's surface,
  negative inside. So `d - r` grows a shape by `r` and `d + r` shrinks it: `outline + rim / 2` is the
  outline drawn in by half the rim. Each name is assigned once.
- **Name each body, skin and cavity**: a question is asked in the model's own names (`ring`, `body`).
- **A lattice runs into its skin and is joined to it by a round blend.** The core stops half way into
  the rim, and `unionRound(ring, core, 1)` joins the two. Joined sharply, a lattice's mesh can come out
  non-manifold where it meets a curved skin.
- **Blend, then cut back to the outside.** A round blend adds material at its seam, and where it
  reaches a skin's outer face it pushes through. The last line cuts the blend back to `body`; without
  that cut the pad is 60.06 mm wide at `rim = 1.5`.
- **One `return` of one shape is one part.** `return housing, pin;` returns two bodies, each its own
  body in the mesh and its own name to ask about.

## The library

GSL changes between releases, and its library is large: primitives and profiles, blends, lattices,
patterns, holes, threads, gears, materials. Take every call from the installed `gsl`, never from
memory or from an older file:

```bash
cad run gsl skill                 # the language, and an index of the library's packages
cad run gsl skill tpms beam       # packages in full
cad run gsl skill unionRound      # one function's every form
cad run gsl skill --grep gyroid   # functions found by what their docs say
```

Read a package before calling it, and call the library (`shell`, `extrude`, `intersectSharp`,
`transform.translate`) where it has the function, in place of a field written by hand. A call that is
wrong fails to compile, with the function's real forms in the message.

## Parameters the person tunes

A top-level name that is assigned a plain number and carries `@range(lo, hi)` is a parameter: a
slider on the model's page, which redraws the model as it moves.

- **Make parameters of what the person will want to try**: the sizes they named, a wall, a cell size,
  a blend radius. A handful, each named for what it is, and every other dimension written in terms of
  them, so the whole model follows a slider.
- **The value is a plain number.** `@range(1, 5) t = 2 * 1.5;` compiles and is no parameter. A limit
  may read a name declared above it: `@range(1, outerR - 2) holeR = 4.0;`.
- **A range is a promise that nothing keeps for you.** The page draws any value, and `gsl` meshes one
  outside the range without complaint. Set each range to the values that give a good part, and check
  its two ends ([Check each change](#check-each-change)).
- **Save, on the page, writes the sliders' values into the file's numbers.** Read the file again
  before you edit it.

## Check each change

| The change | Check it with |
| --- | --- |
| Any edit | `cad gsl validate part.gsl`: the model compiles and meshes, and the mesh is closed, manifold, faces outward, stops short of the `@scene` box and holds the volume the field does. Exit 1 names each finding |
| A size or a position the person gave | The size `validate` prints; `eval` at points either side of a face; `bounds` of a body that is no lattice |
| A wall, a clearance, two bodies that must not meet | `eval`, `certify`, `extremum` ([Ask the field](#ask-the-field)) |
| A parameter, or its range | The mesh at each end, `cad gsl mesh part.gsl --define rim=1.5`, which checks it and writes no file. What must hold at every value: `certify` with `"overSliders": true` |
| Form: a blend, a silhouette, whether the lattice shows | `cad run gsl render --views iso,top --light -o tmp/part.png part.gsl`: the field drawn, in about a second. `--views` also takes a direction to look from (`1,-1,0.3`) |

- `validate` meshes the model: seconds on a plain shape, up to a minute or two on a lattice. A model
  that does not compile fails at once, in `gsl`'s words, which name the line.
- Read the size it prints against the size you meant. A box larger than the part is a blend bulging
  through a face ([blends](references/modeling.md#blends)).
- A picture shows form. A dimension, a wall, a clearance or a mass comes from the field, never from a
  picture or from the numbers in the source: a blend or an offset moves a surface away from them.
- `OK` establishes a closed mesh of the field. It does not establish that a dimension is the one
  asked for, or that the part can be printed.
- Where `gsl` cannot bracket the volume in its time, which is most lattices, `validate` reports the
  volume as not proven. That is a finding to report, not a fault in the model: nothing then rules out
  a wall the mesher lost. Mesh one depth finer (`cad gsl mesh part.gsl --depth 10`) and compare the
  volume it prints with `validate`'s: the pad's are 17065 and 17054.1 mm3.
- `non_manifold` or `open_edges` on a lattice: look to its join with the skin first, then mesh finer
  (`--depth 10`), then enlarge the cell and narrow its range
  ([lattices](references/modeling.md#lattices-and-infill)).

## Ask the field

A question about a model (how thick, how far apart, how heavy, do they touch) is a request to
`gsl eval`: one JSON object that names its `op` and the model. `ask.json`:

```json
{"op": "eval", "source": "pad.gsl", "exprs": ["ring"], "points": [[28.5, 0, 0], [30.1, 0, 0]]}
```

```bash
cad run gsl eval ask.json
```

```json
{"groups":[{"expr":"ring","gradients":[[[1,0,0],[1,0,0]]],"type":"num","values":[[-1.5,0.10000038]]}],"id":null,"ok":true}
```

The first point is 1.5 mm inside the rim, the middle of a 3 mm wall; the second is 0.1 mm outside it.
`--stdio` in place of the file answers a request a line, and `cad run gsl eval --help` lists every
op and its fields.

| Question | Op | The answer |
| --- | --- | --- |
| What can be asked | `describe` | The model's names, its returns, and its parameters with their ranges |
| Is a point inside; where is a face | `eval`, `surface` | The field at each point; each point moved onto the surface, with the normal there |
| How big is it | `bounds` | The part's box, when it answers `"proven": true` |
| Do two bodies meet; how far apart are they | `certify`, `extremum`, of `max(a, b)` | A proof that they keep a distance; the depth of an overlap, or half the least gap, and where |
| How thick is a wall | `surface`, then `eval` along the normal | Where the field turns positive again |
| How heavy is it | `volume` | A bracket in mm3, to multiply by the material's density |

- **`certify` proves; the others sample or bracket.** Report its verdict in its own word: `proven`,
  `disproven` (with the box, and the parameter values, where it fails) or `indeterminate`, which is
  no answer.
- **Less can be asked of a lattice.** On one, `bounds` answers `"proven": false` and `volume`
  `"converged": false`: read no size from the first, and take the volume from the checked mesh,
  saying so.

Each op's request (its `region`, and `defs` to try another value without editing the file), what its
answer means and where it misleads: [field queries](references/field-queries.md).

## A mesh, when a file is wanted

```bash
cad gsl mesh pad.gsl pad.glb                      # checked as validate checks, and only then written
cad gsl mesh pad.gsl pad-10.3mf --define cell=10  # the same model with another value
```

```text
OK pad.gsl -> pad.glb: 540726 triangles, 17054.1 mm3, 60 x 60 x 10 mm, in @scene(100)
```

- The suffix names the format: `.glb`, `.stl` or `.3mf`. A mesh that fails its check is not written.
  One that passes is kept, so the same model and values are meshed once.
- `--define name=value` sets a top-level name for this mesh, once for each name. A name the model
  does not declare is refused, with the names it does. A value outside a parameter's range is not:
  the mesh it makes is checked like any other.
- `--depth 10` halves the mesh's cell (9 without it) and takes about four times as long: for a fine
  lattice, or a wall near the cell's size.
- Whether the mesh can be printed (its thinnest wall, its overhangs, how many bodies it is) is the
  cad skill's printing check on the file, `cad glb dfm pad.glb --process printing --technology fdm`.
  Slicing it is the print3d skill's.

## Show the model

Show the person each model you create or change as soon as its first run succeeds, and any model
or file they ask to see. A model's page is the `view:` line its run prints, and a file's is the `url`
that `cad viewer --json FILE [FILE ...]` prints for it (never guess the port). Show it with
the first of these you have:

1. `cad_show` among your tools (your host may prefix it): call it with the model's id or the file's
   absolute path; its description says the rest.
2. A tool that opens a page in the app's own browser pane, not in the person's own browser (in the
   Claude desktop app, the Browser pane's `preview_start` with the page's `url`, or its `navigate`):
   open the page there yourself, and give the person the link as well.
3. Neither: give the person the link, to open in their browser.

The page follows every run of the model. A file you export is a download: give its path. Showing is
for the person: to check your own work, review with `cad <type> snapshot`, never a screenshot
of the page. If it fails to launch, say so.

A `.gsl` has no run: its page is the one `cad viewer --json part.gsl` prints. It draws the field
itself, with no mesh, and reloads when the file changes. The parameters' sliders are its Params tab.
The person can Draw on the view and Measure it, from point to point: a field has no faces or edges to
measure.

## Hand off

Say what was made or changed and where the `.gsl` is, its parameters and their ranges, each check
run and what it showed (the values a range was checked at, a `certify` verdict in its own word, a
volume that is the mesh's and not proven), what no check covered, and every assumption. Say what the
model is not: a mesh with no exact faces, so a part that needs fits, threads or a STEP is the cad
skill's to model.
