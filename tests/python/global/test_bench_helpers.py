"""The manual benchmarks' pure helpers (``scripts/bench``): AGENTS.md runs only those in a test
runner, never a batch. ``dfm_bench.py``'s choice of files and its table.
Nothing here builds, serves or draws: the fixtures are files in a temporary folder and rows
written by hand. ``stills_bench.py``'s stage table and its targets met or not."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

BENCH = REPO_ROOT / "scripts" / "bench"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"bench_{name}", BENCH / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dfm_bench = _load("dfm_bench")
stills_bench = _load("stills_bench")


class DfmTableTest(unittest.TestCase):
    """``dfm_bench.py``'s table: per process, the parts, their seconds, what raised and the rules that fail most."""

    def test_the_table_counts_each_process(self):
        rows = [{"process": "cnc", "seconds": 1.0, "failed_rules": ["cnc.corner"], "unmeasured": []},
                {"process": "cnc", "seconds": 3.0, "failed_rules": ["cnc.corner", "cnc.wall"], "unmeasured": ["holes"]},
                {"process": "cnc", "seconds": 0.5, "error": "boom"},
                {"process": "printing", "seconds": 2.0, "failed_rules": [], "unmeasured": []}]
        table = dfm_bench.summarize(rows).splitlines()
        self.assertEqual(len(table), 4)
        self.assertIn("| cnc | 3 | 2.0 | 3.0 | 3.0 | 1 | 1 | cnc.corner (2), cnc.wall (1) |", table)
        self.assertIn("| printing | 1 | 2.0 | 2.0 | 2.0 | 0 | 0 | - |", table)

    def test_files_are_taken_smallest_first(self):
        with temporary_directory(prefix="dfm-bench-") as folder:
            root = Path(folder)
            for name, size in (("b.step", 30), ("a.stp", 10), ("c.STEP", 20), ("d.txt", 1)):
                (root / name).write_bytes(b"x" * size)
            self.assertEqual([path.name for path in dfm_bench.files([root], 2, 1.0)], ["a.stp", "c.STEP"])
            self.assertEqual([path.name for path in dfm_bench.files([root], 2, 1.0, spread=True)], ["a.stp", "b.step"])


class StillsTableTest(unittest.TestCase):
    """``stills_bench.py``'s table: per model and case, the runs, the wall time and each stage's median; and each
    target against the models it holds for."""

    ROWS = [{"model": "arm.xbf", "case": "unchanged", "wall": 0.5, "timings": {"startMs": 120, "totalMs": 380}},
            {"model": "arm.xbf", "case": "unchanged", "wall": 0.7, "timings": {"startMs": 140, "totalMs": 560}},
            {"model": "arm.xbf", "case": "unchanged", "wall": 0.4, "timings": {"startMs": 100, "totalMs": 300}},
            {"model": "arm.xbf", "case": "changed", "wall": 1.5, "timings": {"meshMs": 400, "totalMs": 1300}},
            {"model": "arm.step", "case": "changed", "wall": 3.0, "timings": {}}]

    def test_the_table_takes_each_stage_s_median(self):
        table = stills_bench.table(self.ROWS).splitlines()
        self.assertEqual(len(table), 5)
        stages = len(stills_bench.STAGES)
        self.assertEqual(table[0].count("|"), 6 + stages)
        unchanged = ["120", *["-"] * (stages - 2), "380"]
        self.assertIn("| arm.xbf | unchanged | 3 | 0.500 | 0.400 | " + " | ".join(unchanged) + " |", table)
        self.assertIn("| arm.step | changed | 1 | 3.000 | 3.000 | " + " | ".join(["-"] * stages) + " |", table)

    def test_each_target_is_held_to_the_models_it_names(self):
        self.assertEqual(stills_bench.verdicts(self.ROWS), [
            "arm.xbf unchanged: 0.500 s, target 0.55 s: met",
            "arm.xbf changed: 1.500 s, target 1.2 s: NOT met"])


if __name__ == "__main__":
    unittest.main()
