#!/usr/bin/env python3
"""``cad snapshot`` timed, the whole command, on the models given: each drawn at the default size, by turns as a
file the cache has read (``unchanged``) and as one it has not (``changed``: its cache folder emptied first, which is
what a file whose bytes changed costs), ``--runs`` times each, each run a fresh ``cad`` process.

    .venv/bin/python scripts/bench/stills_bench.py path/to/model.xbf path/to/model.step --runs 5

Per model and case it prints the wall time of the command (median and least) and the median of each stage the
picture's report times (``timings``: the file's digest, its read and mesh or the cache read back, the scene, the
frame, the renderer, the draw, the command's own start before the picture is begun), and the machine's load before
and after the batch; then each target (``TARGETS``) met or not. Everything runs under a folder of its own
(``--out``, else ``tmp/bench/stills-<time>``): the cache, the state, the pictures and ``rows.jsonl``. Manual, never
in CI (``scripts/bench/README.md``); only ``table`` and ``verdicts`` are pure helpers.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterable

REPO = Path(__file__).resolve().parents[2]
CASES = ("unchanged", "changed")
# The stages printed, in order: what the picture's report times (``timings``) and the command's own start.
STAGES = ("startMs", "hashMs", "readMs", "meshMs", "holdMs", "presentMs", "frameMs", "softwareMs", "drawMs", "renderMs",
          "totalMs")
# The targets: the most seconds of wall time, by case and the model's suffix (None: any).
TARGETS = (("unchanged", None, 0.55), ("changed", ".xbf", 1.2))


def table(rows: Iterable[dict[str, Any]]) -> str:
    """The stage table: per model and case, the runs, the wall time's median and least, each stage's median (``-``
    where no run timed it)."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault((row["model"], row["case"]), []).append(row)
    lines = ["| model | case | runs | wall s (median) | wall s (least) | " + " | ".join(STAGES) + " |",
             "|---|---|---|---|---|" + "---|" * len(STAGES)]
    for (model, case), found in groups.items():
        walls = [row["wall"] for row in found]
        cells = []
        for stage in STAGES:
            values = [row["timings"][stage] for row in found if stage in row["timings"]]
            cells.append(f"{statistics.median(values):.0f}" if values else "-")
        lines.append(f"| {model} | {case} | {len(found)} | {statistics.median(walls):.3f} | {min(walls):.3f} | "
                     + " | ".join(cells) + " |")
    return "\n".join(lines)


def verdicts(rows: Iterable[dict[str, Any]]) -> list[str]:
    """Each target (``TARGETS``) against each model it holds for: its median wall time, met or not."""
    walls: dict[tuple[str, str], list[float]] = {}
    for row in rows:
        walls.setdefault((row["model"], row["case"]), []).append(row["wall"])
    found = []
    for case, suffix, most in TARGETS:
        for (model, held), times in walls.items():
            if held != case or (suffix is not None and Path(model).suffix.lower() != suffix):
                continue
            median = statistics.median(times)
            found.append(f"{model} {case}: {median:.3f} s, target {most} s: {'met' if median <= most else 'NOT met'}")
    return found


def _load() -> str:
    try:
        one, five, fifteen = os.getloadavg()
    except OSError:
        return "load n/a"
    return f"load {one:.2f} {five:.2f} {fifteen:.2f} on {os.cpu_count()} processors"


def _run(model: Path, out: Path, env: dict[str, str]) -> dict[str, Any]:
    started = time.perf_counter()
    done = subprocess.run([sys.executable, "-m", "cad_server.cli", "snapshot", str(model), str(out), "--json"],
                          capture_output=True, text=True, env=env, cwd=REPO)
    wall = time.perf_counter() - started
    if done.returncode:
        raise SystemExit(f"cad snapshot {model} failed:\n{done.stdout}{done.stderr}")
    report = json.loads(done.stdout.strip().splitlines()[-1])
    timings = dict(report.get("timings") or {})
    if "totalMs" in timings:
        timings["startMs"] = round(wall * 1000 - timings["totalMs"])
    return {"wall": wall, "timings": timings, "renderer": report.get("renderer")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("models", nargs="+", type=Path, help="the documents to draw (.xbf, .step, or any file cad draws)")
    parser.add_argument("--runs", type=int, default=5, help="runs of each case (5)")
    parser.add_argument("--out", type=Path, help="the batch's folder (tmp/bench/stills-<time>)")
    args = parser.parse_args(argv)
    out = (args.out or REPO / "tmp" / "bench" / f"stills-{time.strftime('%Y%m%dT%H%M%S')}").resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "CAD_CACHE_DIR": str(out / "cache"), "CAD_STATE_DIR": str(out / "state"),
           "CAD_ENGINE_DIR": str(out / "engine"), "CAD_UPDATE_CHECK": "0",
           "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO / "packages" / "cad" / "src"),
                                                        os.environ.get("PYTHONPATH")]))}
    print(f"before: {_load()}", flush=True)
    rows = []
    with open(out / "rows.jsonl", "w", encoding="utf-8") as log:
        for model in args.models:
            model = model.resolve()
            picture = out / f"{model.stem}{model.suffix.replace('.', '-')}.png"
            _run(model, picture, env)  # the file's bytes read once, by the system and the cache
            for _turn in range(args.runs):
                for case in CASES:
                    if case == "changed":
                        shutil.rmtree(out / "cache" / "documents", ignore_errors=True)
                    row = {"model": model.name, "case": case, **_run(model, picture, env)}
                    rows.append(row)
                    log.write(json.dumps(row) + "\n")
                    log.flush()
    print(f"after: {_load()}")
    print(table(rows))
    for line in verdicts(rows):
        print(line)
    print(f"rows: {out / 'rows.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
