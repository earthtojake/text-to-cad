---
name: implicits
description: Designs implicit (signed-distance) models in GSL - lattices, gyroids and infill, smooth blended organic shapes, quick concept forms - written as `.gsl` files and shown live in the text-to-cad viewer with adjustable parameters. Use when the person asks for an implicit, SDF or GSL model, a lattice or infill, or a blended organic shape, or works with a `.gsl` file, including questions about one (mass, wall thickness, clearances, interference), answered by querying the field. Not for exact parts for manufacturing from STEP, which the cad skill models in build123d.
license: MIT
metadata:
  repository: earthtojake/text-to-cad
---

# Implicit models

## Start with the task

This skill's text is being written; a model is a `.gsl` file such as:

```gsl
@scene(40)
@range(2.0, 15.0)
r = 8.0;
return length(p) - r;
```

## Check each change

`cad gsl validate part.gsl`.
