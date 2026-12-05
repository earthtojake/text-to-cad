"""How long a document takes to open from parts (README.md, "A document from parts"), measured by hand on a model
built here: many parts, then the same model with one part changed, as a host that rebuilds a model opens each version.

    python parts.py [--parts 300] [--holes 4,64]   (with cad's environment: `uv run python ...` in the repo)

The model is made in a temporary folder by this checkout's engine: PARTS parts, each a plate of its own thickness with
HOLES holes of its own sizes (so a part's bytes and its named faces, edges and vertices grow with HOLES, and no two
parts are one geometry), placed in a row. Per HOLES, one line (JSON), seconds on one thread:

  first       the first version, no part held: describe (document.describe and the description's JSON), lacking
              (cad_parts_lacking), written (each part's bytes written by the engine), given (cad_part_give),
              opened (cad_open_parts), and the bytes given
  second      the same of the second version, whose first part alone changed, the first still open
  xbf         the second version's .xbf opened instead (cad_open_xbf), its size
  meshes      every part's mesh asked of the first version, then of the second: the second meshes the changed part

Nothing here is held to a number: it says what a version costs and whether that grows with the parts that did not
change. Run it on an idle machine and say its load beside what it prints (`uptime`).
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import textwrap
import time
from pathlib import Path

MODEL = """
import build123d as bd
from cad import xbf

PARTS, HOLES, CHANGED = {parts}, {holes}, {changed}


@xbf("bench.xbf")
def bench():
    kids = []
    for n in range(PARTS):
        plate = bd.Box(8 * HOLES, 20, 2 + (n % 97) / 97 + (CHANGED if n == 0 else 0))
        part = plate - [bd.Pos(8 * k - 4 * HOLES + 4, 0, 0) * bd.Cylinder(2 + k / (4 * HOLES) + n / 1000, 10)
                        for k in range(HOLES)]
        part = bd.Pos(0, 24 * n, 0) * part
        part.label = f"part{{n}}"
        kids.append(part)
    return bd.Compound(children=kids, label="bench")
"""


def timed(call):
    start = time.perf_counter()
    found = call()
    return found, time.perf_counter() - start


def version(folder: Path, parts: int, holes: int, changed: float):
    """The model built: its tree and its .xbf."""
    from cad._engine import build, document

    script = folder / "bench.py"
    script.write_text(textwrap.dedent(MODEL.format(parts=parts, holes=holes, changed=changed)), encoding="utf-8")
    reports = build.build(script, ["bench"], cwd=folder)
    if not reports[-1]["ok"]:
        raise SystemExit(reports[-1].get("error"))
    return document.saved(folder / "bench.xbf")


def opened(tree) -> tuple[object, dict, list[str]]:
    """The tree opened from parts as a host opens a version: the document, the seconds of each step, its keys."""
    import cad._libcad
    from cad._engine import document

    (description, givers), described = timed(lambda: document.describe(tree, "bench"))
    text, dumped = timed(lambda: json.dumps(description, separators=(",", ":"), allow_nan=False))
    lacking, asked = timed(lambda: cad._libcad.parts_lacking(list(givers)))
    datas, written = timed(lambda: [givers[key]() for key in lacking])
    _keys, given = timed(lambda: [cad._libcad.part_give(data) for data in datas])
    doc, made = timed(lambda: cad._libcad.open_parts(text))
    return doc, {"describe": round(described + dumped, 4), "lacking": round(asked, 4), "written": round(written, 4),
                 "given": round(given, 4), "opened": round(made, 4), "parts_given": len(lacking),
                 "bytes_given": sum(len(data) for data in datas), "description_bytes": len(text)}, list(givers)


def measure(parts: int, holes: int) -> dict:
    import cad._libcad

    folder = Path(tempfile.mkdtemp(prefix="libcad-bench-parts-")).resolve()
    try:
        cad._libcad.parts_keep([])
        one, first, _keys = opened(version(folder, parts, holes, 0.0))
        count = len(json.loads(one.structure())["prototypes"])
        _meshes, meshed_first = timed(lambda: [one.mesh(part) for part in range(count)])
        tree = version(folder, parts, holes, 0.25)
        two, second, keys = opened(tree)
        _meshes, meshed_second = timed(lambda: [two.mesh(part) for part in range(count)])
        one.close()
        cad._libcad.parts_keep(keys)
        data = (folder / "bench.xbf").read_bytes()
        read, xbf = timed(lambda: cad._libcad.open(data, stem="bench"))
        same = read.structure() == two.structure()
        read.close()
        two.close()
        cad._libcad.parts_keep([])
        return {"parts": count, "holes": holes, "first": first, "second": second,
                "xbf": {"opened": round(xbf, 4), "bytes": len(data), "same_structure": same},
                "meshes": {"first": round(meshed_first, 4), "second": round(meshed_second, 4)}}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--parts", type=int, default=300)
    parser.add_argument("--holes", default="4,64", help="the holes a part, each a run: a part's bytes grow with it")
    args = parser.parse_args()
    for holes in (int(count) for count in args.holes.split(",")):
        print(json.dumps(measure(args.parts, holes)), flush=True)
