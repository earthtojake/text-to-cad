"""The skills' A/B bench's tasks (``scripts/bench/skill_ab``): each parses as ``skill_ab.py`` reads it and names a
skill, fixtures and a seed that exist, and each seed still applies to the sample it edits.

A seed edits a sample board's text at anchors it finds exactly once, and a sample changed under it would stop it
only when someone next lays the bench out by hand. So this test reads the tracked sample boards a seed copies from
``models/``, as the bench does: they are source, in every clone, so the reason tests keep away from ``models/`` (what
it builds is generated and absent in CI) does not hold for them. It runs the text edits alone; the refill KiCad
does after them is the bench's.
"""

from __future__ import annotations

import importlib.util
import re
import unittest
from pathlib import Path

from tests.python.support.paths import REPO_ROOT
from tests.python.support.tmp_root import temporary_directory

BENCH = REPO_ROOT / "scripts" / "bench"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


skill_ab = _load("bench_skill_ab", BENCH / "skill_ab.py")
seeds = _load("bench_skill_ab_seeds", BENCH / "skill_ab" / "seeds.py")
TASKS = {path.stem: skill_ab.parse(path) for path in sorted((BENCH / "skill_ab" / "tasks").glob("*.md"))}


def balanced(text: str) -> bool:
    bare = re.sub(r'"(?:[^"\\]|\\.)*"', '""', text)
    return bare.count("(") == bare.count(")")


class TasksTest(unittest.TestCase):
    def test_every_task_names_what_exists(self):
        missing = []
        for name, task in TASKS.items():
            if not (REPO_ROOT / "skills" / task["skill"] / "SKILL.md").is_file():
                missing.append(f"{name}: no skill {task['skill']}")
            for fixture in task["fixtures"]:
                source = re.split(r"=>|->", fixture)[0].strip()
                path = REPO_ROOT / source if source.startswith("models/") else BENCH / "skill_ab" / "fixtures" / source
                if not path.is_file():
                    missing.append(f"{name}: no fixture {source}")
            if task["seed"] and not callable(getattr(seeds, task["seed"], None)):
                missing.append(f"{name}: no seed {task['seed']} in seeds.py")
        self.assertEqual(missing, [])
        self.assertTrue(any(task["seed"] for task in TASKS.values()))

    def test_every_seed_applies_to_the_samples_as_they_are(self):
        for name, task in TASKS.items():
            if not task["seed"]:
                continue
            with self.subTest(task=name), temporary_directory(prefix="skill-ab-seed-") as folder:
                work = Path(folder)
                # A seeded task copies its fixtures (none is built from a model, which takes the kernel).
                self.assertFalse(any("=>" in fixture for fixture in task["fixtures"]))
                skill_ab.lay_fixtures(task, work, work, seed=False)
                copied = {path.name: path.read_text(encoding="utf-8") for path in work.iterdir()}
                boards = getattr(seeds, task["seed"])(work)
                seeded = {path.name: path.read_text(encoding="utf-8") for path in work.iterdir()}
                self.assertNotEqual(seeded, copied)
                for board in boards:
                    self.assertNotEqual(seeded[board.name], copied[board.name])
                    self.assertTrue(balanced(seeded[board.name]), f"{board.name}: unbalanced after the seed")


if __name__ == "__main__":
    unittest.main()
