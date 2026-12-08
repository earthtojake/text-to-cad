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

## Setup

Written for `cad==0.11.23`. Before first use in a chat, run `cad --version`. If it fails, or `cad` is missing or older
than 0.11.12, run `uv tool install --force cad`. If it is older than the release this skill was written for, run
`cad update`.

If cad is a major or minor version newer than this skill, tell the person to update the text-to-cad plugin:
https://github.com/earthtojake/text-to-cad
A project written for an earlier version may need changes; the migration guides say what:
https://github.com/earthtojake/text-to-cad/tree/main/docs/migrations

## Check each change

`cad gsl validate part.gsl`.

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
