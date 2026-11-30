"""The JavaScript KiCad plotter against the engine's on the sample boards and schematics, by hand.

    PYTHONPATH=packages/cad/src:. .venv/bin/python scripts/bench/kicad_plot_parity.py [--root models/electronics]

For each `.kicad_pcb` under `--root`, and each project's root sheet (`<project>.kicad_sch` beside a
`.kicad_pro`), the engine writes its payload (a board's from its saved fills) under `--out` (`tmp/bench/
kicad-parity`), and `@cad/core`'s `lib/kicad/harness/compare.mjs` makes the port's from the same text and
reads both: one line per file, whether the reader's trees are the engine's and the payload's first difference
(its JSON path, why, and the two values), by the parity tests' rule. Nothing it writes is committed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPARE = ROOT / "packages" / "core" / "src" / "lib" / "kicad" / "harness" / "compare.mjs"


def samples(root: Path) -> list[tuple[str, Path]]:
    """The boards, then the projects' root sheets, under ``root``: ``(kind, path)``, sorted."""
    boards = [("board", path) for path in sorted(root.rglob("*.kicad_pcb"))]
    sheets = [("schematic", project.with_suffix(".kicad_sch")) for project in sorted(root.rglob("*.kicad_pro"))
              if project.with_suffix(".kicad_sch").is_file()]
    return boards + sheets


def engine_payload(kind: str, path: Path) -> bytes:
    from cad.engine.formats.kicad.plot import build_plot, payload_bytes
    from cad.engine.formats.kicad.schematic_plot import schematic_payload_bytes

    if kind == "board":
        return payload_bytes(build_plot(path))
    return schematic_payload_bytes(path, drawing_sheet=True)


def engine_trees(kind: str, path: Path) -> dict[str, str]:
    from tests.python.support.kicad_plot_fixtures import tree_digest

    files = [path] if kind == "board" else sorted(path.parent.rglob("*.kicad_sch"))
    return {file.relative_to(path.parent).as_posix(): tree_digest(file.read_text(encoding="utf-8")) for file in files}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=ROOT / "models" / "electronics")
    parser.add_argument("--out", type=Path, default=ROOT / "tmp" / "bench" / "kicad-parity")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    found = samples(args.root)
    if not found:
        print(f"no KiCad board or project under {args.root}", file=sys.stderr)
        return 1
    same = 0
    for kind, path in found:
        name = path.relative_to(args.root).as_posix() if path.is_relative_to(args.root) else str(path)
        expected = args.out / (name.replace("/", "__") + ".plot.json")
        try:
            expected.write_bytes(engine_payload(kind, path))
            trees = engine_trees(kind, path)
        except Exception as error:  # noqa: BLE001 - a sample the engine cannot read is reported, not fatal
            print(f"{name}: the engine could not plot it ({type(error).__name__}: {error})")
            continue
        run = subprocess.run(["node", str(COMPARE), kind, str(path), str(expected)], capture_output=True, text=True, cwd=ROOT)
        if run.returncode != 0 or not run.stdout.strip():
            print(f"{name}: compare.mjs failed: {run.stderr.strip()[-300:]}")
            continue
        result = json.loads(run.stdout)
        tree_note = "trees same" if result["trees"] == trees else (
            "trees DIFFER: " + ", ".join(file for file in sorted(set(trees) | set(result["trees"]))
                                         if trees.get(file) != result["trees"].get(file)))
        if result.get("same"):
            same += 1
            print(f"{name}: {tree_note}; payload same")
        elif "error" in result:
            print(f"{name}: {tree_note}; the port raised: {result['error']}")
        else:
            port, engine = (json.dumps(result.get(key))[:120] for key in ("port", "engine"))
            print(f"{name}: {tree_note}; first difference at {result['path']}: {result['why']}\n    port:   {port}\n    engine: {engine}")
    print(f"{same} of {len(found)} the same")
    return 0 if same == len(found) else 1


if __name__ == "__main__":
    raise SystemExit(main())
