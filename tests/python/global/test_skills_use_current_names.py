"""Skills and the docs spell the library's names as they are now: no alias of the library's earlier
spellings, no operation the library had on a document type (``xbf.export(...)``, ``kicad_pcb.drc(...)``: the
``cad`` command's, ``cad export``, ``cad kicad drc``), no file type's call given a shape (``xbf(shape, ...)``:
``cad.save``) and no function the library had for a file (``cad.inspect``, ``cad.kicad.drc``,
``cad.build123d.leaves``, ...: each module's ``REMOVED``), which an agent that read it would call and be refused.

An alias (``cad._compat.aliases``) is kept out of every document but the migration guide, and an agent
reads the skills each session, so they cut over hard (law 14). The table is read from its source with
``ast``, nothing imported: an alias added to it is held out of every skill the moment it is added.
"""

from __future__ import annotations

import ast
import re
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
ALIASES = REPO_ROOT / "packages/cad/src/cad/_compat/aliases.py"
SKILLS = REPO_ROOT / "skills"
# The operations the library had on each type, which the cad command does and the library answers by naming it, and
# the file types whose call given a shape writes it: an earlier spelling of a verb's, which warns.
TYPES = r"(?:xbf|model|step|stl|glb|threemf|dxf|urdf|srdf|kicad_pcb|kicad_sch)"
OPERATIONS = re.compile(rf"(?<![\w])(?:cad\.)?{TYPES}\.(?:export|snapshot|inspect|dfm|interference|solve|ranges|"
                        r"validate|drc|erc)\(")
# ``xbf(shape, ...)``, ``step(part, "x.step")``: a call whose first argument is no path (the decorator's,
# ``@step("x.step")`` or ``xbf("XBF/arm.xbf")``, takes a string, or nothing).
CALLED = re.compile(r"(?<![@\w.])(?:cad\.)?(?:xbf|model|step|stl|glb|threemf|dxf)\(\s*(?!(?:out|name)=)"
                    r"[A-Za-z_][\w.]+(?:\([^()]*\))?\s*[,)]")
# The model type under its earlier name (``cad.model`` is ``cad.xbf``, and warns): its decorator, its reader and its
# parameter, and the name in an import. "A model" is prose, so only these spellings are held, and only in the skills.
MODEL = re.compile(r"(?<![\w.])(?:cad\.)?model\.(?:read|param)\b|(?<!\w)@model\b|(?<![\w.])cad\.model\b|"
                   r"\bfrom cad import [^\n`]*\bmodel\b")
# What the library had for a file and has no more (each module's ``REMOVED``): the root's verbs on a file, the
# integrations' checks, the in-memory process checks and ``leaves``, by their dotted names and the names a ``from
# cad.build123d import`` lists (``GONE_NAMES``, held out of every document), and in a skill's code a bare
# ``leaves(...)`` and a handle's snapshot too (``GONE``). ``cad inspect``, the command, is no match.
_GONE_NAMES = (r"(?<![\w.])cad\.(?:inspect|snapshot|dfm|fea)\b|(?<![\w.])(?:cad\.)?kicad\.(?:drc|erc)\b|"
               r"(?<![\w.])(?:cad\.)?mujoco\.check\b|(?<![\w.])(?:cad\.)?dxf\.check\b|"
               r"(?<![\w.])cad\.build123d\.(?:dfm|cnc|sheet_metal|molding|printing|leaves)\b|"
               r"\bfrom cad\.build123d import [^\n`]*\b(?:dfm|cnc|sheet_metal|molding|printing|leaves)\b")
GONE_NAMES = re.compile(_GONE_NAMES)
GONE = re.compile(_GONE_NAMES + r"|(?<![\w.])leaves\(|\.snapshot\(")
# What else is read beside the skills: every tracked document (the migration guides, which name the earlier spellings
# on purpose, aside). The sample models are no test's to read (tests/python/global/test_tests_are_self_contained.py).
_LISTED = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "*.md"], capture_output=True, text=True, check=True)
DOCS = [REPO_ROOT / name for name in _LISTED.stdout.splitlines()
        if not name.startswith(("docs/migrations/", "models/", "skills/"))]


def _tables() -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    found: dict[str, object] = {}
    for node in ast.parse(ALIASES.read_text(encoding="utf-8")).body:
        target = node.target if isinstance(node, ast.AnnAssign) else None
        if isinstance(target, ast.Name) and target.id in ("NAME_ALIASES", "MODULE_ALIASES") \
                and node.value is not None:
            found[target.id] = ast.literal_eval(node.value)
    return found["NAME_ALIASES"], found["MODULE_ALIASES"]  # type: ignore[return-value]


def _patterns() -> list[tuple[str, re.Pattern[str]]]:
    """Each alias's spellings: its dotted path (``cad.read_step``, ``cad.ap242``); a name a ``from cad import``
    line lists; and, for a name no word of prose could be (``read_step``, ``ValidationResult``), the name alone."""
    names, modules = _tables()
    found: list[tuple[str, re.Pattern[str]]] = []
    for owner, table in names.items():
        for name in table:
            old = f"{owner}.{name}"
            found.append((old, re.compile(rf"(?<![\w.]){re.escape(old)}\b")))
            found.append((old, re.compile(rf"\bfrom {re.escape(owner)} import [^\n`]*\b{re.escape(name)}\b")))
            if "_" in name or name[:1].isupper():
                found.append((old, re.compile(rf"(?<![\w.]){re.escape(name)}\b")))
    for old in modules:
        owner, _, name = old.rpartition(".")
        found.append((old, re.compile(rf"(?<![\w.]){re.escape(old)}\b")))
        found.append((old, re.compile(rf"\bfrom {re.escape(owner)} import [^\n`]*\b{re.escape(name)}\b")))
    return found


class SkillsUseCurrentNamesTest(unittest.TestCase):
    def test_the_alias_table_is_read(self) -> None:
        names, modules = _tables()
        self.assertIn("read_step", names["cad"])
        self.assertIn("cad.ap242", modules)
        self.assertTrue(any(pattern.search("from cad import read_step") for _old, pattern in _patterns()))

    def test_no_skill_document_spells_an_alias(self) -> None:
        patterns = _patterns()
        found = []
        for path in sorted(SKILLS.rglob("*.md")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for old, pattern in patterns:
                    if pattern.search(line):
                        found.append(f"{path.relative_to(REPO_ROOT)}:{number}: {old}")
        self.assertEqual([], found, "a skill names an alias of an earlier spelling: use the name it has now "
                                    "(cad._compat.aliases says which); only the migration guide names aliases")

    def test_no_skill_or_document_spells_a_type_s_operation_or_a_shape_s_call(self) -> None:
        found = []
        paths = [*sorted(SKILLS.rglob("*.md")), *DOCS]
        self.assertGreater(len(paths), 40)
        for path in paths:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                earlier = OPERATIONS.search(line) or CALLED.search(line)
                if earlier or (path.is_relative_to(SKILLS) and MODEL.search(line)):
                    found.append(f"{path.relative_to(REPO_ROOT)}:{number}: {line.strip()[:100]}")
        self.assertEqual([], found, "an earlier spelling: what is done to a file is the cad command's (cad export, cad "
                                    "inspect, cad snapshot, cad dfm, cad fea, cad kicad drc, cad kicad erc); a shape's "
                                    ".xbf is cad.save; the model type is xbf (@xbf, xbf.read, xbf.param)")

    def test_no_skill_or_document_names_a_function_the_library_had_for_a_file(self) -> None:
        found = [f"{path.relative_to(REPO_ROOT)}:{number}: {line.strip()[:100]}"
                 for pattern, paths in ((GONE, sorted(SKILLS.rglob("*.md"))), (GONE_NAMES, DOCS)) for path in paths
                 for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                 if pattern.search(line)]
        self.assertEqual([], found, "the library has no function for a file: name the command (cad inspect FILE "
                                    "--json, cad dfm FILE, cad kicad drc BOARD), or build123d's own for a tree's "
                                    "leaves ([leaf.located(leaf.global_location) for leaf in tree.leaves])")
        for line in ("`cad.inspect(handle)`", "cad.dfm(shape, process='cnc')", "drc = cad.kicad.drc(BOARD)",
                     "from cad.build123d import leaves, posed", "parts = leaves(tree)", "handle.snapshot('a.png')",
                     "`cad.mujoco.check(path)`", "dxf.check('a.dxf')", "cad.build123d.sheet_metal(part)"):
            with self.subTest(line=line):
                self.assertTrue(GONE.search(line))
        for line in ("cad inspect arm.xbf --json", "cad dfm part.step", "cad kicad drc board.kicad_pcb",
                     "for leaf in tree.leaves", "cad mujoco check robot.xml", "cad.export(handle, 'a.step')",
                     "from cad.build123d import overlap_volume, posed", "cad.trimesh.printing(mesh)",
                     "cad snapshot arm.xbf tmp/arm.png", "a model at cad.fun"):
            with self.subTest(line=line):
                self.assertFalse(GONE.search(line))

    def test_the_patterns_tell_an_earlier_spelling_from_a_declaration(self) -> None:
        for line in ("xbf.export(handle, 'a.step')", "cad.kicad_pcb.drc(BOARD)", "step.dfm(path, process='cnc')",
                     "xbf(shape, name='plate')", "step(part, 'x.step')", "cad.xbf(box, 'box.xbf')"):
            with self.subTest(line=line):
                self.assertTrue(OPERATIONS.search(line) or CALLED.search(line))
        for line in ('@xbf("XBF/arm.xbf")', "@step", "@xbf", 'xbf("XBF/arm.xbf")(arm)', "cad.export(handle, 'a.step')",
                     "xbf.read(path)", "xbf.param('wall', 2)", "kicad_pcb.edit(BOARD)", "step.read('v.step')",
                     "a step(s)", "@stl(out='a.stl')", "step(out='arm.step', name='arm')"):
            with self.subTest(line=line):
                self.assertFalse(OPERATIONS.search(line) or CALLED.search(line))
        for line in ("`step.read`, `model.read` or `stl.read`", "the number `model.param` returns", "@model",
                     "from cad import model", "from cad import step, model, joints", "cad.model.read(path)"):
            with self.subTest(line=line):
                self.assertTrue(MODEL.search(line))
        for line in ("xbf.read(path)", "@xbf", "a model.", "the model's `.xbf`", "from cad import xbf",
                     "from plate import THICKNESS, plate      # src/plate.py: a part model", "model-contract.md",
                     "plate.model.read"):
            with self.subTest(line=line):
                self.assertFalse(MODEL.search(line))


if __name__ == "__main__":
    unittest.main()
