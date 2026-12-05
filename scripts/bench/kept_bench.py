#!/usr/bin/env python3
"""A document held in memory for reading (``cad._engine.render.kept``) timed, in one long-lived process: two versions
of one model's ``.xbf`` (built before and after a small edit) put over one path by turns, each taken by the holder
and drawn twice; then a fresh process taking the version on disk with the parts kept on disk warm.

    .venv/bin/python scripts/bench/kept_bench.py before.xbf after.xbf --rounds 4

Per version it prints what the update did (parts read, meshed, reused from memory and from disk) and its stages
(``readMs``, ``keyMs``, ``meshMs``, ``sceneMs``), the still drawn after it and a repeat (wall milliseconds, with the
renderer's own ``softwareMs``), each still checked to be the same bytes as ``stills.draw_each`` draws of the file,
whose own time (a cold read, as a file changed costs today) is printed beside. The fresh process prints the same,
with its start (``startMs``: its imports). Everything is under ``--out`` (else ``tmp/bench/kept-<time>``): the
copies, the cache folder and the parts kept on disk. The machine's load is printed before and after. Manual, never in
CI (``scripts/bench/README.md``).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]


def _load() -> str:
    try:
        one, five, fifteen = os.getloadavg()
    except OSError:
        return "load n/a"
    return f"load {one:.2f} {five:.2f} {fifteen:.2f} on {os.cpu_count()} processors"


def _timed(kept: Any, still: Any) -> tuple[bytes, dict[str, Any]]:
    clock = time.perf_counter()
    [(data, report)] = kept.draw([still])
    return data, {"ms": round((time.perf_counter() - clock) * 1000), "softwareMs": report["timings"].get("softwareMs")}


def _round(kept: Any, check: bool) -> dict[str, Any]:
    from cad._engine.snapshot import Still

    found: dict[str, Any] = {"update": kept.update()}
    data, found["still"] = _timed(kept, Still())
    again, found["repeat"] = _timed(kept, Still())
    if check:
        from cad._engine.render.stills import draw_each

        clock = time.perf_counter()
        [(theirs, report)] = draw_each(kept.path, [Still()])
        found["drawEach"] = {"ms": round((time.perf_counter() - clock) * 1000),
                             **{key: report["timings"].get(key) for key in ("cache", "readMs", "meshMs", "holdMs",
                                                                            "softwareMs")}}
        found["same"] = data == theirs == again
    return found


def _said(name: str, found: dict[str, Any]) -> str:
    update = found["update"]
    stages = " ".join(f"{key} {update[key]}" for key in ("readMs", "keyMs", "meshMs", "sceneMs") if key in update)
    line = (f"{name}: update parts {update['parts']} meshed {update['meshed']} reused {update['reused']} {stages}"
            f" | still {found['still']['ms']} ms (software {found['still']['softwareMs']})"
            f" | repeat {found['repeat']['ms']} ms (software {found['repeat']['softwareMs']})")
    if "startMs" in found:
        line += f" | start {found['startMs']} ms"
    if "drawEach" in found:
        line += f" | draw_each {found['drawEach']} | same bytes {found['same']}"
    return line


def _fresh(document: Path, parts: Path) -> int:
    started = time.perf_counter()
    from cad._engine.render.kept import Kept, Parts

    kept = Kept(document, parts=Parts(parts))
    start = round((time.perf_counter() - started) * 1000)
    found = _round(kept, check=False)
    print(json.dumps({**found, "startMs": start}))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("before", type=Path, help="the model's .xbf before the edit")
    parser.add_argument("after", nargs="?", type=Path, help="the model's .xbf after it")
    parser.add_argument("--rounds", type=int, default=4, help="versions put by turns after the first (4)")
    parser.add_argument("--out", type=Path, help="the batch's folder (tmp/bench/kept-<time>)")
    parser.add_argument("--fresh", type=Path, help=argparse.SUPPRESS)  # the fresh process's own run: its parts folder
    args = parser.parse_args(argv)
    if args.fresh is not None:
        return _fresh(args.before, args.fresh)
    if args.after is None:
        parser.error("the model's .xbf after the edit is required")
    out = (args.out or REPO / "tmp" / "bench" / f"kept-{time.strftime('%Y%m%dT%H%M%S')}").resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["CAD_CACHE_DIR"] = str(out / "cache")
    document, parts = out / f"model{args.before.suffix.lower()}", out / "parts"
    shutil.rmtree(parts, ignore_errors=True)
    shutil.rmtree(out / "cache", ignore_errors=True)

    def put(source: Path) -> None:  # another file moved over the path, as a build writes it
        staged = out / f"staged{source.suffix}"
        shutil.copyfile(source, staged)
        os.replace(staged, document)

    print(f"before: {_load()}", flush=True)
    from cad._engine.render.kept import Kept, Parts
    from cad._engine.serve import MeshCache

    put(args.before)
    kept = Kept(document, parts=Parts(parts), meshes=MeshCache())
    print(_said("first", _round(kept, check=True)), flush=True)
    for index in range(args.rounds):
        put(args.after if index % 2 == 0 else args.before)
        print(_said(f"version {index + 1}", _round(kept, check=True)), flush=True)
    for index in range(2):
        done = subprocess.run([sys.executable, __file__, str(document), "--fresh", str(parts)], capture_output=True,
                              text=True, env={**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [
                                  str(REPO / "packages" / "cad" / "src"), os.environ.get("PYTHONPATH")]))})
        if done.returncode:
            raise SystemExit(f"the fresh process failed:\n{done.stdout}{done.stderr}")
        print(_said(f"fresh process {index + 1}", json.loads(done.stdout.strip().splitlines()[-1])), flush=True)
    print(f"after: {_load()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
