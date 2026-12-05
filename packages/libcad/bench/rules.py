"""What the canonical rule for a part's key costs beside the read-once rule (README.md, "Two rules for a part's key"),
measured by hand on a model built here, under each rule in turn.

    python rules.py [--parts 300] [--holes 4,64]   (with cad's environment: `uv run python ...` in the repo)

The model is made in a temporary folder by this checkout's engine: PARTS parts, each a plate of its own thickness with
HOLES holes of its own sizes, turned about an axis of its own and placed in a row by a turned placement (so every
part and every placement holds numbers a read makes again). Per HOLES, one line (JSON), seconds on one thread:

  once        the read-once rule: given (cad_part_give of every part as the build wrote it), opened (cad_open_parts)
  canonical   the canonical rule: given (cad_part_give_canonical of the same bytes), again (the same of the bytes the
              library answers for each part, as a file's part or another holder's is given), opened, saved (cad_xbf of
              that document) and the bytes of the file it saved; described (the same file saved of the description
              with no document opened, cad_xbf_parts, the model's first) and patched (that again of the description
              with one part renamed: the model's kept document patched)
  file        the build's .xbf under each rule (`once`: the engine's file; `canonical`: the one saved above), each
              opened in a process of its own, the best of --runs: opened (cad_open_xbf), step (the first cad_step,
              which settles a canonical file's document), stl (cad_stl after it: every part meshed), and the process's
              peak memory in MB before the open, after it and after each export (Unix)

Nothing here is held to a number. Run it on an idle machine and say its load beside what it prints (`uptime`).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

MODEL = """
import build123d as bd
from cad import xbf

PARTS, HOLES = {parts}, {holes}


@xbf("bench.xbf")
def bench():
    kids = []
    for n in range(PARTS):
        turn = bd.Rot(11 + n % 5, 23, 0)
        plate = turn * bd.Box(8 * HOLES, 20, 2 + (n % 97) / 97)
        part = plate - [turn * bd.Pos(8 * k - 4 * HOLES + 4, 0, 0) * bd.Cylinder(2 + k / (4 * HOLES) + n / 1000, 10)
                        for k in range(HOLES)]
        part = bd.Pos(0, 24 * n, 0) * bd.Rot(0, 0, 0.37 * (n + 1)) * part
        part.label = f"part{{n}}"
        kids.append(part)
    return bd.Compound(children=kids, label="bench")
"""


def timed(call):
    start = time.perf_counter()
    found = call()
    return found, time.perf_counter() - start


def megabytes() -> float:
    """This process's peak resident memory: Linux's own count of it (VmHWM; ru_maxrss there starts at the peak of the
    process that started this one), else ru_maxrss."""
    import resource

    try:
        status = Path("/proc/self/status").read_text(encoding="utf-8")
        return round(int(re.search(r"VmHWM:\s+([0-9]+) kB", status).group(1)) / 1024, 1)
    except (OSError, AttributeError):
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(peak / (1 << 20 if sys.platform == "darwin" else 1 << 10), 1)


def read(path: Path) -> dict:
    """One file opened by this process, which imports the library and no kernel beside it."""
    import cad._libcad

    data = path.read_bytes()
    before = megabytes()
    doc, opened = timed(lambda: cad._libcad.open(data, stem="bench"))
    after = megabytes()
    _step, step = timed(lambda: doc.export("step"))
    stepped = megabytes()
    _stl, stl = timed(lambda: doc.export("stl"))
    return {"opened": round(opened, 4), "step": round(step, 4), "stl": round(stl, 4),
            "mb": [before, after, stepped, megabytes()]}


def file(path: Path, runs: int) -> dict:
    found = [json.loads(subprocess.run([sys.executable, __file__, "--file", str(path)], check=True, capture_output=True,
                                       text=True).stdout) for _ in range(runs)]
    return {**{name: min(run[name] for run in found) for name in ("opened", "step", "stl")},
            "mb": [min(run["mb"][at] for run in found) for at in range(4)], "bytes": path.stat().st_size}


def measure(parts: int, holes: int, runs: int) -> dict:
    import cad._libcad
    from cad._engine import build, document

    folder = Path(tempfile.mkdtemp(prefix="libcad-bench-rules-")).resolve()
    try:
        script = folder / "bench.py"
        script.write_text(textwrap.dedent(MODEL.format(parts=parts, holes=holes)), encoding="utf-8")
        reports = build.build(script, ["bench"], cwd=folder)
        if not reports[-1]["ok"]:
            raise SystemExit(reports[-1].get("error"))
        tree = document.saved(folder / "bench.xbf")
        description, givers = document.describe(tree, "bench")
        written = {key: give() for key, give in givers.items()}
        cad._libcad.parts_keep([])
        cad._libcad.parts_keep([], canonical=True)

        _keys, given = timed(lambda: [cad._libcad.part_give(data) for data in written.values()])
        doc, opened = timed(lambda: cad._libcad.open_parts(description))
        doc.close()
        once = {"given": round(given, 4), "opened": round(opened, 4)}

        keys, given = timed(lambda: {key: cad._libcad.part_give(data, canonical=True) for key, data in written.items()})
        description["writer"] = re.sub(r"xbf/[0-9]+", "xbf/10", description["writer"])
        for entry, prototype in zip(description["order"], tree.order):
            if "part" in entry:
                entry["part"], entry["key"] = keys[entry["part"]], keys.get(entry["key"], entry["key"])
                entry["provenance"] = prototype.provenance
        doc, opened = timed(lambda: cad._libcad.open_parts(description))
        held = [doc.shape_bytes(at) for at, entry in enumerate(description["order"]) if "part" in entry]
        saved, wrote = timed(doc.xbf)
        doc.close()
        whole, described = timed(lambda: cad._libcad.xbf_parts(description))
        last = max(at for at, entry in enumerate(description["order"]) if "part" in entry)
        description["order"][last]["name"] += " again"
        _patched, patched = timed(lambda: cad._libcad.xbf_parts(description))
        if whole != saved:
            raise SystemExit("the file saved of the description is not the file saved of its document")
        cad._libcad.parts_keep([], canonical=True)
        again, regiven = timed(lambda: [cad._libcad.part_give(data, canonical=True) for data in held])
        if sorted(set(again)) != sorted(set(keys.values())):
            raise SystemExit("a part given again by the bytes the library answered for it has another key")
        cad._libcad.parts_keep([], canonical=True)
        (folder / "canonical.xbf").write_bytes(saved)
        canonical = {"given": round(given, 4), "again": round(regiven, 4), "opened": round(opened, 4),
                     "saved": round(wrote, 4), "bytes": len(saved), "described": round(described, 4),
                     "patched": round(patched, 4)}
        return {"parts": len(written), "holes": holes, "bytes_given": sum(len(data) for data in written.values()),
                "once": once, "canonical": canonical,
                "file": {"once": file(folder / "bench.xbf", runs), "canonical": file(folder / "canonical.xbf", runs)}}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--parts", type=int, default=300)
    parser.add_argument("--holes", default="4,64", help="the holes a part, each a run: a part's bytes grow with it")
    parser.add_argument("--runs", type=int, default=3, help="the processes each file is opened in: the best is said")
    parser.add_argument("--file", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.file:
        print(json.dumps(read(args.file)))
    else:
        for holes in (int(count) for count in args.holes.split(",")):
            print(json.dumps(measure(args.parts, holes, args.runs)), flush=True)
