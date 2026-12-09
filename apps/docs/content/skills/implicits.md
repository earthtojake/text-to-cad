---
title: implicits
description: The implicits skill designs implicit models, shapes defined by a signed-distance field, when you ask for one, and shows them live in the viewer with sliders for their parameters.
---

The `implicits` skill designs an implicit model: a shape defined by a signed-distance field, a function that says how far any point is from the part's surface, negative inside. Your agent uses it only when you ask for an implicit, signed-distance or SDF model, or to change one you already have. Every other part, a lattice, a gyroid or an organic shape included, is modelled by the [cad](/docs/cad) skill unless you ask for it as an implicit model.

## What it makes

- **A model file you own**: one short text file (`.gsl`) that your agent writes and keeps editing.
- **A live page** in the [viewer](/docs/viewer), drawn from the field itself, with a slider for each parameter.
- **A mesh, when you ask for a file**: an STL, a 3MF or a GLB, written only once it has passed its check.

## How it works

Your agent writes the model and gives each number you are likely to tune a range, which makes it a slider on the model's page. Moving a slider redraws the model at once. A slider previews a value and does not change the file: tell your agent which values to keep (a Quick Edit message sent from the page lists them), and it writes them into the model.

After each change your agent meshes the model and checks the mesh against the field: that it is closed, and that it holds the volume the field does. A size, a clearance or a volume is asked of the field itself, and a clearance can be proven for every slider value at once.

```bash
cad inspect knob.gsl              # mesh the model and check the mesh against the field
cad snapshot knob.gsl knob.png    # a picture of the checked mesh
cad export knob.gsl knob.3mf      # the checked mesh, as a file
```

## Limits

- **Only when you ask** for an implicit, signed-distance or SDF model, or for a change to one you already have. Your agent models any other part with the [cad](/docs/cad) skill.
- **A mesh is the only export.** There is no STEP and no exact face. A part with fits, threads or faces to machine is the [cad](/docs/cad) skill's.
- **A passing check is a closed mesh of the field.** It does not say the part can be printed, which is the printing check of the `cad` skill's [manufacturing checks](/docs/cad#manufacturing-checks), or that a dimension is the one you asked for, which your agent measures on the field.
- **Slider ranges are not enforced.** Your agent checks the model at each end of each range.
- **macOS and Linux only.** The tool that reads the model has no Windows build.
- **It stays on your computer.** `cad push` does not share a `.gsl`: export a mesh and share that.

## Ask for it

- "Make an implicit model of a knob, 32 mm across and 12 mm thick, with scallops around its rim. Give me sliders for the radius and the number of scallops."
- "As an SDF model, blend two spheres into one smooth body, with a slider for the blend radius."
- "In `knob.gsl`, make the radius 18 mm and export a 3MF."

## The skill

The skill is [`implicits`](repo:skills/implicits/SKILL.md).

Related pages: [cad](/docs/cad), [print3d](/docs/print3d) for slicing a mesh, and [the viewer](/docs/viewer).
