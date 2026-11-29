"""Write ``expected.json``: what the engine's robot payload (``cad_server.robot_payload``) resolves each robot
description of this folder to, for the page's own resolver (``packages/core/src/lib/urdf/robotDescription.js``),
whose test (``robotDescription.test.js``) holds it to this file with no Python.

``cases.json`` names the cases and the placeholder mesh files beside them, which no description reads the bytes
of. Each case is read from a temporary copy of this folder with those files made in it, from that copy as the
working directory, so a refusal names a description as the page names one, by its path in the folder. A payload
is the engine's before a host locates it, with every path the engine gives (a link mesh's, a visual's facts')
relative to the folder; a refusal's sentence with the folder's own path spelt as the page spells it, ``.`` for
the folder itself. The Python suite holds this file current
(``tests/python/packages/cad_server/test_robot_page_parity.py``). Regenerate after changing a description or
the payload, from the repository root:

    .venv/bin/python packages/core/src/lib/urdf/__fixtures__/descriptions/make_expected.py
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))


def _relative(path: str, root: Path) -> str:
    return Path(path).resolve().relative_to(root).as_posix()


def expected_payloads(workspace: Path) -> dict[str, dict]:
    """Every case resolved by the engine in ``workspace`` (an empty folder): ``{"payload": ...}`` or
    ``{"refused": sentence}`` by the description's path."""
    from cad_server.robot_payload import RobotReadError, read_robot_description

    root = workspace.resolve()
    for source in HERE.rglob("*"):
        if source.is_file() and source.suffix in (".urdf", ".srdf", ".xml"):
            target = root / source.relative_to(HERE)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    for mesh in CASES["meshes"]:
        (root / mesh).parent.mkdir(parents=True, exist_ok=True)
        (root / mesh).write_bytes(b"")
    found: dict[str, dict] = {}
    previous = Path.cwd()
    os.chdir(root)
    try:
        for name in CASES["cases"]:
            try:
                payload = read_robot_description(root / name)
            except RobotReadError as exc:
                found[name] = {"refused": str(exc).replace(f"{root}/", "").replace(str(root), ".")}
                continue
            for visual in payload["visuals"]:
                if "path" in visual["mesh"]:
                    visual["mesh"]["path"] = _relative(visual["mesh"]["path"], root)
            for link in payload["links"]:
                for fact in link["visuals"]:
                    if fact.get("path"):
                        fact["path"] = _relative(fact["path"], root)
            found[name] = {"payload": payload}
    finally:
        os.chdir(previous)
    return found


def main() -> None:
    sys.path.insert(0, str(HERE.parents[5] / "packages" / "cad" / "src"))
    with tempfile.TemporaryDirectory(prefix="robot-page-") as folder:
        found = expected_payloads(Path(folder))
    (HERE / "expected.json").write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    for name, case in found.items():
        print(f"{name}: {'refused' if 'refused' in case else str(len(case['payload']['visuals'])) + ' visuals'}")


if __name__ == "__main__":
    main()
