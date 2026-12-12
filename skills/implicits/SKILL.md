---
name: implicits
description: Designs implicit models - shapes defined by a signed-distance field - and shows them live in the text-to-cad viewer, with sliders for their parameters. Use when the person asks for an implicit, signed-distance or SDF model, or to change one they already have, and for a lattice, gyroid infill or organic, blended shape. Precise mechanical features, mating faces, dimensions, drawings, assemblies, a texture on a face, holes or cut-outs through a plate and any part the person needs as a STEP file or an exact solid are the cad skill's, and on Windows, which has no implicits, every part is.
license: MIT
metadata:
  repository: earthtojake/text-to-cad
---

# Implicit models

An implicit model is a shape written as a signed-distance field: a function of a point, in millimetres,
negative inside the part. Here it is one `.gsl` file, which the `gsl` tool reads. The viewer draws the
field straight from the file, with a slider for each number the file ranges. The checks mesh it, and a
mesh is all it exports: no exact faces, no STEP.

## When to use implicits vs B-rep

- Use **implicits** (`.gsl`) for lattices, gyroids, organic shapes and thickness-driven infill.
- Use **B-rep** (the cad skill’s build123d solids, exported as STEP) for exact dimensions,
  tolerances, holes, and flat, mating or machined faces.
- For a mixed part, keep the body in B-rep and use implicits only for the infill.

## Start with the task

| Task | Start with | Reference |
| --- | --- | --- |
| Write or change a model | A `.gsl` file | [Write a model](#write-a-model) |
| Find a function, or a piece of syntax | `cad run gsl skill` | [Write a model](#write-a-model) |
| Let the person tune a number | `@range(lo, hi) name = value;` | [Write a model](#write-a-model) |
| Check a change | `cad gsl validate part.gsl` | [Check each change](#check-each-change) |
| Answer a question about a model: a size, a clearance, a volume | `cad run gsl eval ask.json` | [Check each change](#check-each-change) |
| Write a mesh file | `cad gsl export part.gsl part.3mf` | [Export a mesh](#export-a-mesh) |
| Show the model | `cad viewer --json part.gsl` | [Show the model](#show-the-model) |

## Setup

Written for `cad==0.11.25`. Before first use in a chat, run `cad --version`. If it fails, or `cad` is missing or older
than 0.11.12, run `uv tool install --force cad`. If it is older than the release this skill was written for, run
`cad update`.

If cad is a major or minor version newer than this skill, tell the person to update the text-to-cad plugin:
https://github.com/earthtojake/text-to-cad
A project written for an earlier version may need changes; the migration guides say what:
https://github.com/earthtojake/text-to-cad/tree/main/docs/migrations

`gsl` runs as `cad run gsl ...`. It has no Windows build: there, tell the person an implicit model
needs macOS or Linux.

## Write a model

`knob.gsl`:

```gsl
@scene(60)

@range(12, 22) radius = 16.0;
@range(3, 9) scallops = 6;

disc = cylinderCapped([0, 0, -6], [0, 0, 6], radius);
notch = remap(cylinderZ([1.1 * radius, 0, 0], 0.3 * radius), domain.repeatPolarXY(scallops));
knob = differenceRound(disc, notch, 1);
return knob;
```

- **The language and its library are gsl's**, and change between its releases: take
  every call from it, never from memory. `cad run gsl skill` prints the language and an index of the
  library, `cad run gsl skill NAME` a function or a package in full, and
  `cad run gsl skill --grep TEXT` every function whose name or description holds the text.
- **`@scene(size)`** is the cube the checks mesh the model in, `size` mm on an edge and centred on the
  origin: it has to hold the whole part.
- **`@range(lo, hi)`** before a top-level number makes it a slider on the model's page. With its ends
  and its value all whole numbers (`scallops`) it is a count that steps by one, so write a dimension
  with a decimal point (`16.0`).
- **A slider only previews**, whatever `gsl skill` says of its own editor. The file changes when you
  edit it: a Quick Edit prompt lists the values the person set on the page.

## Check each change

| The change | Check it with |
| --- | --- |
| Any edit | `cad gsl validate knob.gsl`: the model meshed, and the mesh checked against the field. Exit 1 names each finding |
| A size or a position the person gave | The size `validate` prints (`OK knob.gsl: 25348 triangles, 8201.79 mm3, 30.36 x 32 x 12 mm, in @scene(60)`); `eval` at points either side of a face; `bounds` |
| A slider's range | `cad gsl validate knob.gsl --define radius=12` at each end: nothing else holds a model to its ranges |
| A clearance, or what must hold over a whole region or at every slider value | `certify` |
| A volume, for a mass | `volume`, else the volume `validate` prints |
| Form: a blend, a silhouette | `cad gsl snapshot knob.gsl knob.png`, opened and looked at (`--camera top`, `--define`) |

`eval`, `bounds`, `certify` and `volume` are ops of `cad run gsl eval ask.json`, which asks the field
itself, with no mesh; `cad run gsl eval --help` lists every op and its fields. `ask.json`:

```json
{"op": "bounds", "source": "knob.gsl", "expr": "disc"}
```

- **`OK` establishes a closed mesh of the field**, not that a dimension is the one asked for or that
  the part can be printed. A dimension comes from the field, never from a picture or the numbers in
  the source: a blend moves a surface, and a round one adds material past a face it lies flush with
  (cut it back: `intersectSharp(blended, outside)`).
- **An expression is anything in the model's scope**: a name it declares (`disc`) or arithmetic on
  them. Between two true distances the gap is twice the least value of `max(a, b)`, so certify half
  the clearance asked; after a blend or in a lattice a value is no distance, and only its sign holds.
- **`certify` proves; the others sample or bracket.** Its `region` is the `@scene` cube unless less is
  asked. Report its verdict in its own word: `proven`, `disproven` (it says where, and under
  `"overSliders": true`, which asks for every slider value at once, at which values) or
  `indeterminate`, which is no answer: ask a threshold further below the value the field reaches, or
  one slider value at a time (`"defs": "radius = 22.0;"`).
- **Read `bounds` only where it answers `"proven": true`, and `volume` where `"converged": true`.**
  Otherwise the box is a coarse fit, out by millimetres, and the bracket is wide: take the size and
  the volume `validate` prints, and say they are the mesh's.
- **`warning: volume_unproven`** is `validate` meeting that wide bracket, usual for a blend, a pattern
  or a lattice. It is no fault in the model: report it.
- **A lattice can take minutes to mesh.** `non_manifold` or `open_edges` on one: overlap it with its
  skin and join the two with a round blend (`unionRound`), not a sharp union; then mesh finer
  (`--depth 10`). Wait for `validate` to finish before you end your turn, and when it fails, tell the
  person what it found. Stop only a check you started, by its own task or process id, never by name
  (`pkill`), which stops checks that are not yours.

## Export a mesh

Only when the person wants a file, a `.3mf`, `.stl` or `.glb`:

```bash
cad gsl export knob.gsl knob.3mf
```

Whether the mesh will print is the cad skill's check on that file.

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

A `.gsl` has no run: show it once it validates. Its page is the one `cad viewer --json part.gsl` prints,
and it follows the file as you save it.
