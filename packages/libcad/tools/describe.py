"""What cad's engine says of a build for the core to open with no file (README.md, "A document from parts"), written to
a folder: the description and each part it names, as the engine's document.describe gives them.

    python tools/describe.py OUT_DIR MODEL.py [...]   (with cad's environment: `uv run python ...` in the repo)

Each MODEL.py's models are built by this process, in the script's own folder and with no arguments, as `python MODEL.py`
builds them there, so the .xbf each saves there is the one of the build described. Where the folder held that .xbf already (tools/fixtures.sh's, scripts/test/test-libcad.sh's),
the build must save the same bytes, or the description is of another document than the file's: it exits 1.

Per model, in OUT_DIR/<the .xbf's stem>/:
  description.json     document.describe's description, the document named by the .xbf's stem
  parts/<key>.bin      each part it names, as the document writes it: what cad_part_give_canonical takes, by the key it answers
tools/smoke.py --parts OUT_DIR opens each from these, and tools/compare.py --exact holds its answers to the .xbf's.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def describe(script: Path, out: Path) -> list[dict]:
    from cad._engine import build, document

    script = script.resolve()
    before = {path: path.read_bytes() for path in script.parent.glob("*.xbf")}
    # A key holds the run's arguments where a module is taken by its bytes: this process's own are not the script's.
    # The program counts by the file it names, which `python MODEL.py` names from the script's folder and this
    # process, in whatever folder it runs, by the script's path.
    reports = build.build(script, None, cwd=script.parent, argv=[str(script)])
    found = []
    for report in reports:
        if not report.get("ok"):
            raise SystemExit(f"{script.name}: {report.get('error') or 'the build failed'}")
        path = Path(report["source"]["xbf"]).resolve()
        if path in before and path.read_bytes() != before[path]:
            raise SystemExit(f"{path.name}: this build saved other bytes than the file held: the description is not its")
        tree = document.saved(path)
        if tree is None:
            raise SystemExit(f"{path.name}: the build saved no document there")
        description, givers = document.describe(tree, path.stem)
        folder = out / path.stem
        (folder / "parts").mkdir(parents=True, exist_ok=True)
        (folder / "description.json").write_text(json.dumps(description, separators=(",", ":"), allow_nan=False),
                                                 encoding="utf-8")
        size = 0
        for key, give in givers.items():
            data = give()
            size += len(data)
            (folder / "parts" / f"{key}.bin").write_bytes(data)
        found.append({"file": path.name, "prototypes": len(description["order"]), "parts": len(givers), "bytes": size,
                      "mechanism": description["mechanism"] is not None})
    return found


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__.split("\n\n")[1].strip())
    for name in sys.argv[2:]:
        for row in describe(Path(name), Path(sys.argv[1])):
            print(json.dumps(row), flush=True)
