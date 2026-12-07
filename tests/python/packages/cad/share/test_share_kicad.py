"""A KiCad board and a KiCad schematic, which stay on this computer: ``cad push`` refuses each, and what a share of
each held -- gathered as ``sharing.file_sources`` gathers it -- clones back from a share's link that serves those
files, as another computer clones one.

What a share of each held: the file itself and what a clone needs to open it and work on it -- of a board, its project
file, its custom rules, its project's footprint and symbol libraries and the 3D model files its footprints name in the
project (a VRML name with the STEP beside it); of a schematic, every sheet of its hierarchy, its project file and its
project's symbol libraries -- each at its path under the files' root, which a checkout's root caps; never a file of the
folder that neither names (a note, the person's local settings, a sheet no sheet draws), nor a library of KiCad's, nor
code (a script among a library's footprints). A file outside the root, one named and gone, and one of no design file's
kind, is left out and said. A clone writes every file byte for byte, and keeps the file the share is of, as its zip
names it: the board, or the sheet that was shared.

No engine and no KiCad run. The fixtures are made in a temporary folder: the KiCad suite's board and schematic, and
STEPs build123d writes.
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.packages.cad import remote_stub
from tests.python.support import viewer_service
from tests.python.support.kicad_board import BOARD, MODELS, write_board
from tests.python.support.kicad_schematic import write_schematic, write_symbol_libraries
from tests.python.support.paths import SOURCE_PATH, add_sources

add_sources()

NO_PROXY = {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
_PLACED = "(offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))"
# The board's resistor stands on a model of a folder beside its project's, which a checkout's root leaves out; its LED
# on the project's own, on a lens named by its VRML (the STEP beside it is what the view draws), and on one gone.
SHARED_BOARD = BOARD.replace(MODELS["R1"], f'(model "${{KIPRJMOD}}/../vendor/res.step" {_PLACED}').replace(
    MODELS["D1"], f'{MODELS["D1"]}\n  (model "${{KIPRJMOD}}/models/lens.wrl" {_PLACED}\n'
                  f'  (model "${{KIPRJMOD}}/models/gone.step" {_PLACED}')
FOOTPRINTS = ('(fp_lib_table (version 7)\n'
              '  (lib (name "blinky")(type "KiCad")(uri "${KIPRJMOD}/lib/blinky.pretty")(options "")(descr ""))\n'
              '  (lib (name "Resistor_SMD")(type "KiCad")(uri "${KICAD9_FOOTPRINT_DIR}/Resistor_SMD.pretty")(options "")'
              '(descr ""))\n)\n')


def _symbols(*names: str) -> str:
    """A project's ``sym-lib-table`` listing its own libraries ``names`` (``${KIPRJMOD}/lib/<name>.kicad_sym``) and
    one of KiCad's."""
    rows = "".join(f'  (lib (name "{name}")(type "KiCad")(uri "${{KIPRJMOD}}/lib/{name}.kicad_sym")(options "")'
                   '(descr ""))\n' for name in names)
    return (f'(sym_lib_table (version 7)\n{rows}  (lib (name "Device_KiCad")(type "KiCad")'
            '(uri "${KICAD9_SYMBOL_DIR}/Device.kicad_sym")(options "")(descr ""))\n)\n')


class KiCadShare(unittest.TestCase):
    """The commands, run as a person runs them, each with a state, a cache and an engine folder of its own, and the
    stand-in remote beside them."""

    @classmethod
    def setUpClass(cls) -> None:
        from build123d import Box, export_step

        cls.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="share-kicad-")))
        cls.addClassCleanup(shutil.rmtree, cls.base, True)
        cls.remote = remote_stub.start(cls.addClassCleanup, personal={"cad_pat_test"})
        patch = mock.patch.dict(os.environ, NO_PROXY)
        patch.start()
        cls.addClassCleanup(patch.stop)

        # The board's project, a checkout of its own: its root caps the share's files' root.
        cls.board = cls.base / "workspace" / "blinky"
        (cls.board / ".git").mkdir(parents=True)
        (cls.board / "models").mkdir()
        write_board(cls.board).write_text(SHARED_BOARD, encoding="utf-8")
        export_step(Box(1.6, 0.8, 0.6), str(cls.board / "models" / "led.step"))
        export_step(Box(1, 1, 1), str(cls.board / "models" / "lens.step"))
        (cls.board / "models" / "lens.wrl").write_text("#VRML V2.0 utf8\n", encoding="utf-8")
        (cls.base / "workspace" / "vendor").mkdir()
        shutil.copyfile(cls.board / "models" / "lens.step", cls.base / "workspace" / "vendor" / "res.step")
        (cls.board / "blinky.kicad_pro").write_text(json.dumps({"meta": {"filename": "blinky.kicad_pro", "version": 3}}),
                                                     encoding="utf-8")
        (cls.board / "blinky.kicad_dru").write_text('(version 1)\n(rule "wide" (constraint track_width (min 0.2mm)))\n',
                                                     encoding="utf-8")
        (cls.board / "fp-lib-table").write_text(FOOTPRINTS, encoding="utf-8")
        (cls.board / "sym-lib-table").write_text(_symbols("blinky"), encoding="utf-8")
        (cls.board / "lib" / "blinky.pretty").mkdir(parents=True)
        for name in ("R_0603", "LED_0603"):
            (cls.board / "lib" / "blinky.pretty" / f"{name}.kicad_mod").write_text(f'(footprint "{name}")\n',
                                                                                  encoding="utf-8")
        # A script that made the footprints, in their library's folder: no design file, and no share holds it.
        (cls.board / "lib" / "blinky.pretty" / "make_footprints.py").write_text("print('R_0603, LED_0603')\n",
                                                                               encoding="utf-8")
        (cls.board / "lib" / "blinky.kicad_sym").write_text(
            '(kicad_symbol_lib (version 20241209) (generator "kicad_symbol_editor"))\n', encoding="utf-8")
        # What a share leaves: a note, the person's own settings of the project.
        (cls.board / "notes.txt").write_text("mine\n", encoding="utf-8")
        (cls.board / "blinky.kicad_prl").write_text("{}\n", encoding="utf-8")

        # The schematic's project: two sheets, its symbol libraries, a sheet no sheet draws and a note.
        cls.schematic = cls.base / "divider"
        write_schematic(cls.schematic)
        libraries = write_symbol_libraries(cls.schematic / "lib")
        (cls.schematic / "sym-lib-table").write_text(_symbols(*libraries), encoding="utf-8")
        shutil.copyfile(cls.schematic / "load.kicad_sch", cls.schematic / "stray.kicad_sch")
        (cls.schematic / "notes.txt").write_text("mine\n", encoding="utf-8")
        cls.libraries = sorted(f"lib/{name}.kicad_sym" for name in libraries)

    def cad(self, *args: str, cwd: Path, **more: str) -> Any:
        other = Path(tempfile.mkdtemp(prefix="elsewhere-", dir=self.base))
        return subprocess.run([sys.executable, "-m", "cad._cli", *args], cwd=cwd, env={
            **os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_REMOTE_URL": self.remote.url, "CAD_TOKEN": "cad_pat_test",
            "CAD_TELEMETRY": "0", "CAD_UPDATE_CHECK": "0", "CAD_STATE_DIR": str(other / "state"),
            "CAD_CACHE_DIR": str(other / "cache"), "CAD_RUNTIME_DIR": str(other / "engine"), "PYTHONIOENCODING": "utf-8",
            **NO_PROXY, **more}, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
            timeout=viewer_service.TIMEOUT_SECONDS)

    def gathered(self, target: Path, kind: str) -> Any:
        """What a share of ``target`` held, as ``sharing.file_sources`` gathers it."""
        from cad._share import sharing

        return sharing.file_sources(str(target), kind, projects=[])

    def cloned(self, found: Any, ident: str) -> tuple[dict[str, Any], Path]:
        """``found``'s files as a share's link serves them (a zip of one folder, naming its document), cloned by the
        share's link on another computer: what it said, and the folder it wrote."""
        self.remote.zips[ident] = remote_stub.zipped(remote_stub.safe(Path(found.file).name), [
            (file.path, gzip.compress(file.read(), mtime=0)) for file in found.files])
        self.remote.documents[ident] = found.shared
        other = Path(tempfile.mkdtemp(prefix="elsewhere-", dir=self.base))
        folder = other / "cloned"
        done = self.cad("clone", f"{self.remote.url}/p/{ident}", str(folder), "--json", cwd=other)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return json.loads(done.stdout), folder

    def same_files(self, folder: Path, root: Path, expected: list[str]) -> None:
        """``folder`` holds ``expected`` and nothing else, each byte for byte the file at its path under ``root``."""
        self.assertEqual(sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()),
                         expected)
        for path in expected:
            self.assertEqual((folder / path).read_bytes(), (root / path).read_bytes(), path)

    def test_a_board_and_a_schematic_stay_on_this_computer(self) -> None:
        for target, cwd, said in (("blinky.kicad_pcb", self.board, "a KiCad board"),
                                  ("divider.kicad_sch", self.schematic, "a KiCad schematic")):
            with self.subTest(target=target):
                refused = self.cad("push", target, "--share", "--yes", "--json", cwd=cwd)
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                found = json.loads(refused.stdout)
                self.assertEqual(found["reason"], "wrong_type")
                self.assertIn(f"{target} is {said}, which stays on this computer", found["error"])
        self.assertEqual(self.remote.seen, [])

    def test_a_board_s_share_held_its_project_and_clones_back_byte_for_byte(self) -> None:
        from cad._share import sharing

        found = self.gathered(self.board / "blinky.kicad_pcb", "kicad_pcb")
        expected = ["blinky.kicad_dru", "blinky.kicad_pcb", "blinky.kicad_pro", "fp-lib-table",
                    "lib/blinky.kicad_sym", "lib/blinky.pretty/LED_0603.kicad_mod", "lib/blinky.pretty/R_0603.kicad_mod",
                    "models/led.step", "models/lens.step", "models/lens.wrl", "sym-lib-table"]
        self.assertEqual(([file.path for file in found.files], found.shared, found.root),
                         (expected, "blinky.kicad_pcb", str(self.board)))
        # The model beside the checkout's root is outside it, the one named and gone is gone, and the script among the
        # footprints is no design file: each said.
        self.assertEqual(set(found.left_out), {(str(self.base / "workspace" / "vendor" / "res.step"), "outside"),
                                               (str(self.board / "models" / "gone.step"), "gone"),
                                               (str(self.board / "lib" / "blinky.pretty" / "make_footprints.py"),
                                                "kind")})
        self.assertEqual(sharing.document(found), {"kind": "kicad_pcb", "name": "blinky.kicad_pcb",
                                                   "file": "blinky.kicad_pcb"})
        cloned, folder = self.cloned(found, "K" * 22)
        self.assertEqual((cloned["file"], cloned["files"]["count"], cloned["owned"]),
                         (str(folder / "blinky.kicad_pcb"), len(expected), False))
        self.assertEqual(cloned["next"], [f"cad viewer {folder / 'blinky.kicad_pcb'}"])
        self.same_files(folder, self.board, expected)

    def test_a_schematic_s_share_held_every_sheet_and_a_clone_keeps_the_sheet_shared(self) -> None:
        expected = sorted(["divider.kicad_pro", "divider.kicad_sch", "load.kicad_sch", "sym-lib-table",
                           *self.libraries])
        # Its root sheet, and the sheet it draws, shared on its own: each a share of the same files.
        for shared, ident in (("divider.kicad_sch", "S" * 22), ("load.kicad_sch", "T" * 22)):
            with self.subTest(shared=shared):
                found = self.gathered(self.schematic / shared, "kicad_sch")
                self.assertEqual(([file.path for file in found.files], found.shared, found.left_out),
                                 (expected, shared, ()))
                # A clone keeps the sheet that was shared, which the share's zip names.
                cloned, folder = self.cloned(found, ident)
                self.assertEqual(cloned["file"], str(folder / shared))
                self.same_files(folder, self.schematic, expected)


if __name__ == "__main__":
    unittest.main()
