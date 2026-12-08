# Field renderer fixtures

The GSL models the field renderer's browser test opens: `ball.gsl`, a ball about the
origin whose radius is a `@range` slider; `pulse.gsl`, a ball whose radius follows the
model's clock (`time`); and `pair.gsl`, a ball and a cube it returns as two bodies (`left`,
`right`), the cube's half-size a count (`@range(2, 8)` over `n = 6;`) and its edges folds of the field; and `tinted.gsl`,
two bodies that wear their own look: `warm`, whose colour follows its radius slider, in a material of its own, and
`cool`, teal with none.

Beside each is what the engine answers for it: `<name>.field.json` is the payload a GSL
document's `field` (`GET /api/v1/documents/gsl/<id>/field`) answers, as gsl writes it,
keyed by the model's name. So the browser test (`FieldRenderer.browser.test.mjs`) draws
real gsl output and needs no Python, and the Python suite holds these files current
(`tests/python/packages/cad_server/viewer/test_field_fixtures.py`).

Regenerate after changing a model, the payload's shape or the pinned omega-core, from the
repository root:

    .venv/bin/python packages/ui/src/renderers/field/__fixtures__/make_fixtures.py
