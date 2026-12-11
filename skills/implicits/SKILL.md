---
name: implicits
description: Designs implicit models - shapes defined by a signed-distance field - and shows them live in the text-to-cad viewer, with sliders for their parameters. Use only when the person explicitly asks for an implicit, signed-distance or SDF model, or to change one they already have. Lattices, gyroids, organic shapes and every other part are the cad skill's unless the person asks for them as implicit models.
license: MIT
metadata:
  repository: earthtojake/text-to-cad
---

# Implicit models

An implicit model is a shape written as a signed-distance field: a function of a point, in millimetres,
negative inside the part. Here it is one `.gsl` file, which the `gsl` tool reads. The viewer draws the
field straight from the file, with a slider for each number the file ranges. The checks mesh it, and a
mesh is all it exports: no exact faces, no STEP.

Use an implicit model only when the person asked for one (an implicit, signed-distance or SDF model), or
is changing one they already have. Every other request, a lattice, a gyroid or an organic shape
included, is the cad skill's build123d work.

## Start with the task

| Task | Start with | Reference |
| --- | --- | --- |
| Write or change a model | A `.gsl` file | [Write a model](#write-a-model) |
| Find a function, or a piece of syntax | `cad run gsl skill` | [Write a model](#write-a-model) |
| Let the person tune a number | `@range(lo, hi) name = value;` | [Write a model](#write-a-model) |
| Check a change | `cad inspect part.gsl` | [Check each change](#check-each-change) |
| Answer a question about a model: a size, a clearance, a volume | `cad run gsl eval ask.json` | [Check each change](#check-each-change) |
| Write a mesh file | `cad export part.gsl part.3mf` | [Export a mesh](#export-a-mesh) |
| Show the model | `cad viewer --json part.gsl` | [Show the model](#show-the-model) |

## Setup

Written for `cad==0.11.25`. The `cad_*` tools, where your app offers them, need no install. Before your first
`cad` command in a chat, run `cad --version`. If it fails, or `cad` is missing or older than 0.11.12,
run `uv tool install --force cad`. If it is older than the release this skill was written for, run `cad update`.

If cad is a major or minor version newer than this skill, tell the person to update the text-to-cad plugin:
https://github.com/earthtojake/text-to-cad
A project written for an earlier version may need changes; the migration guides say what:
https://github.com/earthtojake/text-to-cad/tree/main/docs/migrations

`gsl` runs as `cad run gsl ...`: cad fetches it on first use, so install nothing. It has no Windows
build: there, tell the person an implicit model needs macOS or Linux.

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

- **The language and its library are the installed tool's**, and change between its releases: take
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
| Any edit | `cad inspect knob.gsl`: the model meshed, and the mesh checked against the field. Exit 1 names each finding |
| A size or a position the person gave | The size `inspect` prints (`OK knob.gsl: 25348 triangles, 8201.79 mm3, 30.36 x 32 x 12 mm, in @scene(60)`); `eval` at points either side of a face; `bounds` |
| A slider's range | `cad inspect knob.gsl --define radius=12` at each end: nothing else holds a model to its ranges |
| A clearance, or what must hold over a whole region or at every slider value | `certify` |
| A volume, for a mass | `volume`, else the volume `inspect` prints |
| Form: a blend, a silhouette | `cad snapshot knob.gsl knob.png`, opened and looked at (`--camera top`, `--define`) |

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
  the volume `inspect` prints, and say they are the mesh's.
- **`warning: volume_unproven`** is `inspect` meeting that wide bracket, usual for a blend, a pattern
  or a lattice. It is no fault in the model: report it.
- **A lattice can take minutes to mesh.** `non_manifold` or `open_edges` on one: overlap it with its
  skin and join the two with a round blend (`unionRound`), not a sharp union; then mesh finer
  (`--depth 10`).

## Export a mesh

Only when the person wants a file, a `.3mf`, `.stl` or `.glb`:

```bash
cad export knob.gsl knob.3mf
```

Whether the mesh will print is the cad skill's check on that file.

## Show the model

Show the person each model you create or change as soon as its first run succeeds, and any model
or file they ask to see. A page, a model's (by its `.xbf`) or a file's, is the `url` that
`cad viewer --json FILE [FILE ...]` prints for it (never guess the port). Once per project,
before the first page you show from it, run `cad viewer --json FOLDER` with the project's folder: it
opens that folder as a project, so the person reaches its other models and files from any one of
them. Show a page with the first of these you have:

1. `cad_show` among your tools (your host may prefix it): call it with the absolute path of the model's
   `.xbf` or of the file; its description says the rest. Where it answers that nothing was shown, use
   the next way.
2. A tool that opens a page in the app's own browser pane, not in the person's own browser (in the
   Claude desktop app, the Browser pane's `preview_start` with the page's `url`, or its `navigate`):
   open the page there yourself, and give the person the link as well.
3. Neither, and the person is at this computer: give them the link, to open in their browser.
4. They are not (you run in a cloud sandbox, or they are on a phone): share it, `cad push FILE --share`
   (a model's `.xbf`), and give them the view link it prints; share it
   again after each change. The first share on a computer is refused until the person agrees: pass on
   what it says, and run it again with `--yes` once they have. A board, a schematic, a robot
   description or a GSL model is not shared from `cad`: say so.

The page follows every run of the model. A file you export is a download: give its path. Showing is
for the person: to check your own work, review with `cad snapshot`, never a screenshot
of the page. If it fails to launch, say so.

A `.gsl` has no run: show it once it validates. Its page is the one `cad viewer --json part.gsl` prints,
and it follows the file as you save it.
