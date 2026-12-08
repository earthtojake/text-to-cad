"""Write the field renderer's browser-test fixtures: what a GSL document's ``field``
(``GET /api/v1/documents/gsl/<id>/field``) answers for each model here.

For each model (``ball.gsl``, a ball whose radius is a ``@range`` slider; ``pulse.gsl``, one whose
radius follows the model's clock; ``pair.gsl``, a ball and a cube, the cube's size a count; ``tinted.gsl``, two bodies that wear their own colour, one
its own material too) this script asks gsl for
the model's shader (``cad.omega._shader``) and writes ``<name>.field.json``: the payload as the
route answers it (``cad_server._internal.fields.keep``), keyed ``<name>`` rather than by the digest
the server keeps it under, which names the gsl that wrote it. So the browser test draws what gsl
writes and needs no Python, and the Python suite holds these files current
(``tests/python/packages/cad_server/viewer/test_field_fixtures.py``). Regenerate after changing a
model, the payload's shape or the pinned omega-core, from the repository root:

    .venv/bin/python packages/ui/src/renderers/field/__fixtures__/make_fixtures.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = ("ball.gsl", "pulse.gsl", "pair.gsl", "tinted.gsl")


def fixture_payloads() -> dict[str, dict]:
    """The payload of each model here, by its file's name, as the field route answers it."""
    from cad.omega._shader import payload
    from cad_server._internal.fields import SCHEMA

    found: dict[str, dict] = {}
    for name in MODELS:
        with tempfile.TemporaryDirectory() as out:
            answer = payload(HERE / name, Path(out))
        if answer["textures"]:
            raise SystemExit(f"{name}: a fixture with textures needs them served too")
        found[name] = {"schema": SCHEMA, "key": Path(name).stem, **answer}
    return found


def main() -> int:
    for name, body in fixture_payloads().items():
        (HERE / f"{name}.field.json").write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[4] / "cad" / "src"))
    raise SystemExit(main())
