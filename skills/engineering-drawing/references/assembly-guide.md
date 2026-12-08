# `cad.assembly_guide` reference

Read this when the person wants assembly instructions: a step-by-step build guide in the style of a
flat-pack or brick-set booklet, drawn from an assembly's parts.

## `@assembly_guide(out="<folder>")`

Decorates a function that returns a `Guide`. Calling it writes into `out` (resolved against the script's
folder) and prints each path:

- `step-NN.svg`: a step each. The context (the guide's `base` and every part fitted by an earlier step) is
  drawn in grey; the step's own parts in black, moved by their `move`, with a dashed line from each to where
  it lands and one lettered balloon per item. The picture is framed on the step's own parts; the context runs
  off its edges.
- `item-<id>.svg`: a picture of each item; `item-<id>-1to1.svg` for an item marked `true_size`, a side view
  along its longest axis sized in millimetres, so it prints at 1:1.
- `guide.json`: `{"title", "steps": [{"n", "title", "note", "image", "items": [{"id", "qty"}]}],
  "items": [{"id", "name", "bom", "qty", "icon", "true_size"?, "length_mm"?}]}`, for a viewer or a BOM tool
  (cad-to-bom's Assemble tab reads it).

## `Guide(title, base=())`

`guide.step(title, *, note="", view="iso", base=None, zoom=0.35)` → `Step`.

- `view`: `iso`, `iso-left`, `iso-right`, `iso-back`, or `top`, `bottom`, `front`, `back`, `left`, `right`.
  Turn the camera so the parts being fitted face the reader.
- `base`: start the context again from these shapes (a sub-assembly built on its own); later steps carry on
  from it.
- `zoom`: the margin around the step's parts as a fraction of their size; `None` draws the whole assembly.

## `Step.add(shapes, *, item, name=None, move=(0, 0, 0), bom=None, true_size=False)`

- `shapes`: a shape, or a list of the same part, placed where they end up: take them from the model.
- `item`: 1-3 letters or digits, printed in the balloon. Reuse an item's letter in later steps; `name`,
  `bom` and `true_size` are given once and must agree if given again.
- `move`: model millimetres from where the part ends up to where the step draws it, the way it goes on
  reversed. A screw moves along its own axis.
- `bom`: the part's id in the person's BOM, carried into `guide.json`.

## Check each step

Look at every `step-NN.svg`. A part moved through another, a balloon on the wrong part, or a step framed on
empty space is fixed in the script: a `move` along the part's real path, another `view`, or a step split in
two. Six to ten items is a crowded step.
