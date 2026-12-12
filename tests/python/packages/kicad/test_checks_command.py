"""KiCad's own checks and exports through the ``cad`` command, as a person types them: ``cad kicad drc BOARD``,
``cad kicad erc SCHEMATIC`` and ``cad export FILE DST [--as KIND]``, run by the Python of the environment of
``cad[kicad]`` (``tests/python/support/kicode.py``), where the command runs KiCad itself. Each answer is the one the
check's function gives (``cad.kicad._check``, ``cad.kicad._schematic``), the same findings; an export writes what DST
says, each board kind of several files into a folder and a ``.zip``; and ``cad dfm`` of either file is refused,
naming its KiCad check."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from tests.python.support import kicode
from tests.python.support.kicad_board import write_board, write_schematic


class KicadChecksCommand(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._folder = tempfile.TemporaryDirectory(prefix="kicad-checks-")
        cls.root = Path(cls._folder.name).resolve()  # the folder the command runs in, as its working folder names it
        cls.board = write_board(cls.root)
        cls.schematic = write_schematic(cls.root)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._folder.cleanup()

    def cad(self, *argv: str) -> subprocess.CompletedProcess:
        """``cad ARGV`` run by the kicad environment's Python, in the board's folder."""
        return subprocess.run([kicode.python(self), "-m", "cad._cli", *argv], cwd=self.root,
                              env={**os.environ, "PYTHONUTF8": "1"}, capture_output=True, text=True,
                              encoding="utf-8", timeout=600, check=False)

    def test_drc_of_a_board_is_kicad_s_and_the_library_s(self) -> None:
        done = self.cad("kicad", "drc", str(self.board), "--json")
        self.assertEqual(1, done.returncode, done.stderr)  # the LED's net is not routed: an unconnected item fails it
        answer = json.loads(done.stdout)
        codes = [finding["code"] for finding in answer["findings"]]
        self.assertIn("unconnected_items", codes, answer)
        self.assertNotIn("kicad_failed", codes, answer)
        called = kicode.call(self, "drc", self.board)
        self.assertEqual(sorted(codes), sorted(finding["code"] for finding in called["findings"]))
        self.assertEqual(len(answer["measurements"]["drc"]), len(called["measurements"]["drc"]))

    def test_erc_of_a_schematic_is_kicad_s_and_the_library_s(self) -> None:
        done = self.cad("kicad", "erc", str(self.schematic), "--json")
        self.assertIn(done.returncode, (0, 1), done.stderr)
        answer = json.loads(done.stdout)
        self.assertEqual(answer["ok"], done.returncode == 0)
        called = kicode.call(self, "erc", self.schematic, document_type="kicad_sch")
        self.assertEqual(sorted(finding["code"] for finding in answer["findings"]),
                         sorted(finding["code"] for finding in called["findings"]))
        self.assertNotIn("kicad_failed", {finding["code"] for finding in answer["findings"]})

    def test_dfm_of_a_kicad_file_names_its_kicad_check(self) -> None:
        for file, check in ((self.board, "drc"), (self.schematic, "erc")):
            with self.subTest(file=file.name):
                done = self.cad("dfm", str(file))
                self.assertEqual(2, done.returncode, done.stderr)
                self.assertIn(f"KiCad's own check of it is cad kicad {check}", done.stderr)

    def exported(self, *argv: str) -> dict:
        """``cad export ARGV --json``'s answer, which must be a success."""
        done = self.cad("export", *argv, "--json")
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def test_export_writes_what_dst_says(self) -> None:
        fab = self.root / "fab"
        # One file at the file named, its kind by its suffix, or by --as where a .csv holds either.
        answer = self.exported(str(self.board), "fab/placement.csv", "--as", "pos")
        self.assertEqual((answer["as"], answer["written"]), ("pos", [str(fab / "placement.csv")]))
        self.assertTrue((fab / "placement.csv").read_text(encoding="utf-8").startswith("Ref,Val,Package"))
        answer = self.exported(str(self.board), "fab/board.step")
        self.assertEqual((answer["as"], answer["written"]), ("step", [str(fab / "board.step")]))
        self.assertTrue((fab / "board.step").read_text(encoding="utf-8").startswith("ISO-10303-21"))
        # Several files into the folder named, by KiCad's names, or zipped into the .zip.
        answer = self.exported(str(self.board), "fab/gerbers/", "--as", "gerbers")
        names = sorted(Path(path).relative_to(fab / "gerbers").as_posix() for path in answer["written"])
        self.assertIn("blinky-Edge_Cuts.gbr", names)
        self.assertIn("blinky-job.gbrjob", names)
        answer = self.exported(str(self.board), "fab/gerbers.zip", "--as", "gerbers")
        self.assertEqual(answer["written"], [str(fab / "gerbers.zip")])
        with zipfile.ZipFile(fab / "gerbers.zip") as archive:
            self.assertEqual(sorted(archive.namelist()), names)
        # An ODB++ into a .zip is KiCad's compressed ODB++; into a folder, its tree.
        self.exported(str(self.board), "fab/odb.zip", "--as", "odb")
        with zipfile.ZipFile(fab / "odb.zip") as archive:
            self.assertIn("blinky/matrix/matrix", archive.namelist())
        self.exported(str(self.board), "fab/odb/", "--as", "odb")
        self.assertTrue((fab / "odb" / "matrix" / "matrix").is_file())
        # A schematic's: its netlist at the file named, its SVGs (one a sheet) into a folder or a .zip.
        answer = self.exported(str(self.schematic), "fab/blinky.net")
        self.assertEqual((answer["as"], answer["written"]), ("netlist", [str(fab / "blinky.net")]))
        answer = self.exported(str(self.schematic), "fab/sheets/")
        self.assertEqual(answer["as"], "svg")
        self.assertEqual([Path(path).suffix for path in answer["written"]], [".svg"])
        self.exported(str(self.schematic), "fab/sheets.zip")
        with zipfile.ZipFile(fab / "sheets.zip") as archive:
            self.assertEqual(archive.namelist(), [Path(answer["written"][0]).name])
        # Said in words, each file written; a destination that cannot say the kind is refused, nothing written.
        done = self.cad("export", str(self.board), "fab/outline.dxf")
        self.assertEqual((done.returncode, done.stdout), (0, f"wrote {fab / 'outline.dxf'}\n"), done.stderr)
        done = self.cad("export", str(self.board), "refused/")
        self.assertEqual(2, done.returncode)
        self.assertIn("refused/ is a folder, which takes a board's Gerbers", done.stderr)
        self.assertFalse((self.root / "refused").exists())

    def test_export_writes_each_other_kind_where_dst_says(self) -> None:
        """The drill files and the PDF, each into a folder and a ``.zip``; the GLB, the IPC-2581, the BOM and a
        schematic's PDF at the file named; and a one-file kind into a folder refused by name."""
        lib = self.root / "lib"

        def written(answer: dict) -> list[str]:
            return [Path(path).relative_to(self.root).as_posix() for path in answer["written"]]

        answer = self.exported(str(self.board), "lib/drill/", "--as", "drill")
        self.assertEqual((answer["as"], written(answer)), ("drill", ["lib/drill/blinky.drl"]))
        answer = self.exported(str(self.board), "lib/drill.zip", "--as", "drill")
        self.assertEqual((answer["as"], written(answer)), ("drill", ["lib/drill.zip"]))
        with zipfile.ZipFile(lib / "drill.zip") as archive:
            self.assertEqual(sorted(archive.namelist()), ["blinky.drl"])
        answer = self.exported(str(self.board), "lib/pdf/", "--as", "pdf")
        self.assertEqual((answer["as"], written(answer)), ("pdf", ["lib/pdf/blinky-back.pdf", "lib/pdf/blinky-front.pdf"]))
        answer = self.exported(str(self.board), "lib/pdf.zip", "--as", "pdf")
        self.assertEqual((answer["as"], written(answer)), ("pdf", ["lib/pdf.zip"]))
        with zipfile.ZipFile(lib / "pdf.zip") as archive:
            self.assertEqual(sorted(archive.namelist()), ["blinky-back.pdf", "blinky-front.pdf"])
        for file, dst, given, kind in ((self.board, "lib/board.glb", (), "glb"),
                                       (self.board, "lib/board.xml", ("--as", "ipc2581"), "ipc2581"),
                                       (self.board, "lib/bom.csv", ("--as", "bom"), "bom"),
                                       (self.schematic, "lib/sheets.pdf", (), "pdf")):
            with self.subTest(dst=dst):
                answer = self.exported(str(file), dst, *given)
                self.assertEqual((answer["as"], written(answer)), (kind, [dst]))
        self.assertTrue((lib / "bom.csv").read_text(encoding="utf-8").startswith("Reference,Value"))
        done = self.cad("export", str(self.board), "lib/", "--as", "glb")
        self.assertEqual(2, done.returncode)
        self.assertIn("lib/ is a folder, and a board's GLB is one file: name the file (lib/blinky.glb)", done.stderr)


if __name__ == "__main__":
    unittest.main()
