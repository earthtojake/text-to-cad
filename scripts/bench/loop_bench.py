#!/usr/bin/env python3
"""The edit loop timed, the whole commands: a model built (``cad run``), a small edit to its script, the model built
again, then each read verb asked of its ``.xbf`` -- the first time after the rebuild, then again -- round after round.

    .venv/bin/python scripts/bench/loop_bench.py path/to/model.py --edit "BORE_R = 4.0" "BORE_R = 4.2" --rounds 3

The model's folder is copied under ``--out`` (else ``tmp/bench/loop-<time>``) and its script there edited by turns
(``--edit OLD NEW``: the text ``OLD`` replaced with ``NEW``, then back), so every round's build changes the model a
little. Each verb (``VERBS``, or those ``--verb`` names) is a fresh ``cad`` process, by the ``.xbf``'s path: its first
run after the rebuild (``first``), then ``--repeats`` more (``repeat``). It prints the machine's load before and
after, then per verb the median and least wall time of each case, and writes ``rows.jsonl``; the cache, the state and
the engine's folders are the run's own, and every worker and reader it started is stopped at the end.

``--src DIR`` runs the read verbs with ``DIR/packages/cad/src`` first on ``PYTHONPATH``: another tree's cad (an export
of an earlier commit) timed by the same loop, beside this one's; the builds stay this tree's. Manual, never in CI (``scripts/bench/README.md``); only
``table`` is a pure helper.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable

REPO = Path(__file__).resolve().parents[2]
# Each verb timed, by name: its arguments after ``cad``, ``{xbf}`` the model's document and ``{out}`` the run's
# folder.
VERBS: dict[str, list[str]] = {
    "snapshot": ["snapshot", "{xbf}", "{out}/still.png", "--json"],
    "inspect": ["inspect", "{xbf}", "--json"],
    "inspect-ref": ["inspect", "{xbf}", "{ref}", "--json"],
    "export": ["export", "{xbf}", "{out}/model.glb", "--json"],
}
CASES = ("first", "repeat")


def table(rows: Iterable[dict[str, Any]]) -> str:
    """The verbs' table: per verb and case, the runs and the wall time's median and least, in seconds."""
    groups: dict[tuple[str, str], list[float]] = {}
    for row in rows:
        if row.get("verb") != "build":
            groups.setdefault((row["verb"], row["case"]), []).append(row["wall"])
    lines = ["| verb | case | runs | wall s (median) | wall s (least) |", "|---|---|---|---|---|"]
    for (verb, case), walls in groups.items():
        lines.append(f"| {verb} | {case} | {len(walls)} | {statistics.median(walls):.3f} | {min(walls):.3f} |")
    return "\n".join(lines)


def _load() -> str:
    try:
        one, five, fifteen = os.getloadavg()
    except (OSError, AttributeError):
        return "load n/a"
    return f"load {one:.2f} {five:.2f} {fifteen:.2f} on {os.cpu_count()} processors"


def _timed(command: list[str], env: dict[str, str], cwd: Path) -> tuple[float, subprocess.CompletedProcess]:
    began = time.perf_counter()
    done = subprocess.run(command, env=env, cwd=cwd, capture_output=True, text=True)
    return time.perf_counter() - began, done


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("script", type=Path, help="the model's script, built with `cad run`")
    parser.add_argument("--edit", nargs=2, metavar=("OLD", "NEW"), required=True,
                        help="text of the script replaced by turns: OLD with NEW, then back")
    parser.add_argument("--rounds", type=int, default=3, help="rebuilds timed (default 3)")
    parser.add_argument("--repeats", type=int, default=2, help="runs of each verb after its first (default 2)")
    parser.add_argument("--verb", action="append", choices=sorted(VERBS), help="a verb timed (default: every one)")
    parser.add_argument("--ref", default=None, help="the ref `inspect-ref` asks (default: face 1 of the first part with a material)")
    parser.add_argument("--src", type=Path, default=None, help="another tree whose cad the commands run")
    parser.add_argument("--cad", default=str(REPO / ".venv" / ("Scripts" if os.name == "nt" else "bin") / "cad"),
                        help="the cad command (default: the checkout's environment's)")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    out = (args.out or REPO / "tmp" / "bench" / time.strftime("loop-%Y%m%d-%H%M%S")).resolve()
    model = out / "model"
    shutil.copytree(args.script.resolve().parent, model, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.xbf", "*.glb", "*.step", "*.png", "__pycache__"))
    script = model / args.script.name
    text = script.read_text(encoding="utf-8")
    old, new = args.edit
    if text.count(old) != 1:
        parser.error(f"--edit: {old!r} is not in {args.script.name} exactly once")
    xbf = script.with_suffix(".xbf")
    engine = Path(tempfile.mkdtemp(prefix="lb-", dir="/tmp" if os.name != "nt" else None))
    env = {**os.environ, "CAD_CACHE_DIR": str(out / "cache"), "CAD_STATE_DIR": str(out / "state"),
           "CAD_RUNTIME_DIR": str(engine), "CAD_UPDATE_CHECK": "0"}
    building = dict(env)  # the builds are this tree's: what is timed is the reads
    if args.src is not None:
        env["PYTHONPATH"] = os.pathsep.join([str((args.src / "packages" / "cad" / "src").resolve()),
                                             *filter(None, [env.get("PYTHONPATH")])])
    verbs = args.verb or list(VERBS)
    rows: list[dict[str, Any]] = []
    print(_load(), flush=True)

    def build(label: str) -> None:
        wall, done = _timed([args.cad, "run", str(script)], building, model)
        if done.returncode != 0 or not xbf.is_file():
            raise SystemExit(f"the build failed ({label}):\n{done.stdout}\n{done.stderr}")
        rows.append({"verb": "build", "case": label, "wall": wall})
        print(f"build {label}: {wall:.2f} s", flush=True)

    ref = args.ref
    try:
        build("first")
        if ref is None and "inspect-ref" in verbs:
            found = subprocess.run([args.cad, "inspect", str(xbf), "--json"], env=env, cwd=model, capture_output=True,
                                   text=True)
            materials = json.loads(found.stdout)["summary"].get("materials") or []
            parts = [part for material in materials for part in material.get("parts") or []]
            ref = f"{parts[0]}/face 1" if parts else None
            if ref is None:
                verbs.remove("inspect-ref")  # no part to name: give --ref
        for verb in verbs:  # each verb's first run, which starts what it keeps
            _timed([args.cad] + [part.format(xbf=xbf, out=out, ref=ref) for part in VERBS[verb]], env, model)
        for round_ in range(args.rounds):
            text = text.replace(old, new) if round_ % 2 == 0 else text.replace(new, old)
            script.write_text(text, encoding="utf-8")
            build(f"round {round_ + 1}")
            for verb in verbs:
                command = [args.cad] + [part.format(xbf=xbf, out=out, ref=ref) for part in VERBS[verb]]
                for index in range(1 + args.repeats):
                    wall, done = _timed(command, env, model)
                    row = {"verb": verb, "case": CASES[min(index, 1)], "round": round_ + 1, "wall": wall,
                           "status": done.returncode}
                    if done.returncode != 0:
                        row["error"] = (done.stderr or done.stdout)[-400:]
                    rows.append(row)
                    print(f"  {verb} {row['case']}: {wall:.3f} s" + (f"  FAILED {row['error']}" if "error" in row
                                                                     else ""), flush=True)
    finally:
        subprocess.run([args.cad, "stop"], env=env, capture_output=True)
        subprocess.run([args.cad, "stop"], env=building, capture_output=True)
        shutil.rmtree(engine, ignore_errors=True)
        with (out / "rows.jsonl").open("w", encoding="utf-8") as written:
            for row in rows:
                written.write(json.dumps(row) + "\n")
    print(_load())
    print(table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
