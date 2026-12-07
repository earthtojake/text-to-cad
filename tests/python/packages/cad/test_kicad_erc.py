"""``cad kicad erc``'s check as it reads KiCad's report, with no KiCad: the hierarchy it is run on and what it lists.

KiCad's ERC runs on the project's root sheet whichever sheet it is given, so the hierarchy's labels name their nets;
the check lists KiCad's findings alone, and the library checks KiCad could not make from its private homes as one
note. The schematic is the test project (``tests/python/support/kicad_schematic.py``), written fresh; KiCad's own
``kicad-cli`` stands as a stub that writes the report it is given. The real check is the KiCad suite's
(``tests/python/packages/kicad/test_schematic_files.py``).
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.kicad_schematic import write_schematic
from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")


class Erc(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory(prefix="kicad-erc-")
        self.addCleanup(holder.cleanup)
        self.root = write_schematic(Path(holder.name) / "divider").resolve()

    def checked(self, schematic: Path, report: dict):
        """The check of ``schematic`` with a kicad-cli that writes ``report``: the result, and the sheet it ran on."""
        from cad._internal.verbs import operation
        from cad.kicad import _schematic

        ran: list[list[str]] = []

        def kicad_cli(command, **_options):
            ran.append(command)
            Path(command[command.index("-o") + 1]).write_text(json.dumps(report), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "", "")

        with mock.patch.object(_schematic, "ready", lambda: Path("kicad-cli")), \
                mock.patch.object(_schematic.subprocess, "run", kicad_cli):
            result = operation("kicad", "erc")(schematic)
        [command] = ran
        return result, Path(command[-1])

    def test_any_sheet_is_checked_from_its_projects_root_and_the_findings_are_kicads(self) -> None:
        dangling = {"severity": "warning", "type": "label_dangling", "description": "Label not connected",
                    "items": [{"description": "Label 'MID'", "pos": {"x": 90.0, "y": 51.0}}]}
        result, ran_on = self.checked(self.root.with_name("load.kicad_sch"),
                                      {"sheets": [{"path": "/", "violations": [dangling]}]})
        self.assertEqual(self.root, ran_on)
        self.assertEqual([("warning", "label_dangling", "/ (90, 51) mm", "Label not connected: Label 'MID'")],
                         [(found.severity, found.code, found.location, found.message) for found in result.findings])
        self.assertTrue(result.ok and result.summary.endswith("ERC clean (1 warning(s))"), result.summary)

    def test_the_library_checks_kicad_could_not_make_are_one_note_and_no_warning(self) -> None:
        # KiCad, in homes of its own, cannot see the person's global libraries: those checks are one note, and the
        # summary counts the one warning it lists, not the 220 library checks of the demos.
        unseen = [{"severity": "warning", "type": "lib_symbol_issues",
                   "description": f"The current configuration does not include the symbol library 'Device{index}'"}
                  for index in range(220)]
        real = {"severity": "warning", "type": "label_dangling", "description": "Label not connected",
                "items": [{"description": "MID", "pos": {"x": 90.0, "y": 51.0}}]}
        result, _ = self.checked(self.root, {"sheets": [{"path": "/", "violations": [*unseen, real]}]})
        self.assertEqual([("warning", "label_dangling"), ("info", "libraries_not_checked")],
                         [(found.severity, found.code) for found in result.findings])
        self.assertTrue(result.summary.endswith("ERC clean (1 warning(s))"), result.summary)

    def test_the_type_runs_kicad_where_kicode_is(self) -> None:
        import os

        import cad
        from cad._internal.document_type import DocumentType
        from cad._internal.verbs import operation

        self.assertIsInstance(cad.kicad_sch, DocumentType)
        # KiCad's own operations run kicad-cli, the kicad integration's: without one they say how to get it.
        with mock.patch.dict(os.environ, {"CAD_KICAD_CLI": str(self.root.parent / "no-kicad-cli")}):
            checked = operation("kicad", "erc")(self.root)
            self.assertEqual([finding.code for finding in checked.findings], ["kicad_missing"])
            self.assertIn("cad[kicad]", checked.findings[0].message)
            with self.assertRaisesRegex(RuntimeError, r"cad\[kicad\]"):
                operation("kicad_sch", "export")(self.root, "netlist", self.root.parent / "out")


if __name__ == "__main__":
    unittest.main()
