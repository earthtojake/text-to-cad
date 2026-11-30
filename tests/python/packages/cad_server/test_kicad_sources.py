"""The files a share of a KiCad board or schematic carries (``sharing.kicad_sources``), found by reading the project's
own small files: its library tables' rows and its sheets' ``Sheetfile`` properties.

The projects are the test's own, in a temporary folder, each a checkout (a ``.git``) so it is the files' root: a board
whose tables list a footprint folder, a legacy symbol library with its documentation, a symbol library, a library of
KiCad's and one gone; a schematic whose root draws a folder's sheet twice and a sheet named by KiCad's escapes, with a
sheet no sheet draws beside them. What goes is the same whichever sheet is shared. No KiCad, no server.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests.python.support.kicad_board import write_board
from tests.python.support.paths import add_sources

add_sources()

from cad_server import sharing  # noqa: E402

TABLE = '({head} (version 7)\n{rows})\n'
ROW = '  (lib (name "{name}")(type "KiCad")(uri "{uri}")(options "")(descr ""))\n'


def sheet(*files: str) -> str:
    """A schematic drawing a sheet for each of ``files``, as KiCad writes a sheet symbol and its ``Sheetfile``."""
    return "(kicad_sch (version 20250114) (generator \"eeschema\")" + "".join(
        f'\n  (sheet (at 10 10) (size 20 10)\n    (property "Sheetname" "S{index}" (at 10 9 0))\n'
        f'    (property "Sheetfile" "{file}" (at 10 21 0))\n  )' for index, file in enumerate(files)) + "\n)\n"


class KicadSources(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory(prefix="kicad-sources-")
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name).resolve()

    def project(self, name: str, files: dict[str, str]) -> Path:
        root = self.folder / name
        (root / ".git").mkdir(parents=True)
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")
        return root

    def sources(self, path: Path, kind: str) -> tuple[list[str], list[tuple[str, str]]]:
        found = sharing.kicad_sources(str(path), kind, home=str(self.folder / "home"))
        return [file.path for file in found.files], [(Path(each).name, why) for each, why in found.left_out]

    def test_a_board_carries_its_project_its_libraries_and_its_models(self) -> None:
        footprints = "".join(ROW.format(name=name, uri=uri) for name, uri in (
            ("My Parts", "${KIPRJMOD}/lib/my parts.pretty"), ("legacy", "lib/legacy.lib"),
            ("gone", "${KIPRJMOD}/lib/gone.pretty"), ("Resistor_SMD", "${KICAD9_FOOTPRINT_DIR}/Resistor_SMD.pretty")))
        root = self.project("blinky", {
            "blinky.kicad_pro": "{}", "blinky.kicad_dru": "(version 1)\n", "notes.txt": "mine\n",
            "fp-lib-table": TABLE.format(head="fp_lib_table", rows=footprints),
            "sym-lib-table": TABLE.format(head="sym_lib_table",
                                          rows=ROW.format(name="mine", uri="${KIPRJMOD}/lib/my syms.kicad_sym")),
            "lib/my parts.pretty/R.kicad_mod": "(footprint R)\n",
            "lib/my parts.pretty/LED.kicad_mod": "(footprint LED)\n", "lib/my parts.pretty/.hidden": "",
            "lib/legacy.lib": "EESchema-LIBRARY\n", "lib/legacy.dcm": "EESchema-DOCLIB\n",
            "lib/my syms.kicad_sym": "(kicad_symbol_lib)\n", "models/led.step": "ISO-10303-21;\n"})
        board = write_board(root)
        files, left = self.sources(board, "kicad_pcb")
        self.assertEqual(["blinky.kicad_dru", "blinky.kicad_pcb", "blinky.kicad_pro", "fp-lib-table", "lib/legacy.dcm",
                          "lib/legacy.lib", "lib/my parts.pretty/LED.kicad_mod", "lib/my parts.pretty/R.kicad_mod",
                          "lib/my syms.kicad_sym", "models/led.step", "sym-lib-table"], files)
        self.assertEqual([("gone.pretty", "gone")], left, "a library the table names that is gone is said")

    def test_a_schematic_carries_every_sheet_of_its_hierarchy_whichever_is_shared(self) -> None:
        root = self.project("design", {
            "design.kicad_pro": "{}",
            "design.kicad_sch": sheet("Power Supply/rail one.kicad_sch", "Power Supply/rail one.kicad_sch",
                                      r"p\303\251age.kicad_sch"),
            "Power Supply/rail one.kicad_sch": sheet("../leaf.kicad_sch"), "péage.kicad_sch": sheet("leaf.kicad_sch"),
            "leaf.kicad_sch": sheet(), "stray.kicad_sch": sheet(),
            "sym-lib-table": TABLE.format(head="sym_lib_table",
                                          rows=ROW.format(name="mine", uri="${KIPRJMOD}/mine.kicad_sym")),
            "mine.kicad_sym": "(kicad_symbol_lib)\n", "fp-lib-table": TABLE.format(head="fp_lib_table", rows="")})
        expected = ["Power Supply/rail one.kicad_sch", "design.kicad_pro", "design.kicad_sch", "leaf.kicad_sch",
                    "mine.kicad_sym", "péage.kicad_sch", "sym-lib-table"]
        for shared in ("design.kicad_sch", "leaf.kicad_sch"):
            with self.subTest(shared=shared):
                self.assertEqual((expected, []), self.sources(root / shared, "kicad_sch"))


if __name__ == "__main__":
    unittest.main()
