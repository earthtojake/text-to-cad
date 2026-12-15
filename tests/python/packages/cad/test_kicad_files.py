"""What a KiCad project's files name, read without KiCad (``cad.kicad._files``): KiCad's quoting, the project's root
sheet, every sheet file of a schematic's hierarchy, and the libraries a library table lists.

The sheets are minimal ``.kicad_sch`` files of the test's own, each a sheet symbol naming its file by its
``Sheetfile`` property as KiCad writes one: nested folders, a sheet drawn twice, names with spaces and KiCad's
escapes, a sheet whose file is gone, one that draws itself, and a sheet of the folder no sheet draws.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

from cad.kicad._files import is_number, library_uris, root_sheet, scan, sheet_files, unescape  # noqa: E402


def sheet(*files: str, old: bool = False) -> str:
    """A schematic drawing a sheet for each of ``files`` (each as the file quotes it), as KiCad writes a sheet symbol;
    ``old``: by the property's name before KiCad 7, ``Sheet file``."""
    name = "Sheet file" if old else "Sheetfile"
    symbols = "".join(f'\n  (sheet (at 10 10) (size 20 10) (uuid "5c4e0000-0000-4000-8000-{index:012x}")\n'
                      f'    (property "Sheetname" "S{index}" (at 10 9 0))\n'
                      f'    (property "{name}" "{file}" (at 10 21 0) (effects (font (size 1.27 1.27))))\n  )'
                      for index, file in enumerate(files))
    return f'(kicad_sch (version 20250114) (generator "eeschema"){symbols}\n)\n'


class Files(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory(prefix="kicad-files-")
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name).resolve()

    def write(self, files: dict[str, str]) -> None:
        for name, text in files.items():
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_quoting_is_kicads(self) -> None:
        self.assertEqual('a "b" \\c\n', unescape(r'a \"b\" \\c\n'))
        self.assertEqual("péages A", unescape(r"p\303\251ages \x41"), "octal bytes, UTF-8, and a hex byte")
        self.assertEqual(r"C:\Users\me x", unescape(r"C:\Users\me \x"), "any other backslash is itself; \\x alone an x")
        self.assertEqual(["lib", ["name", "My Lib"], ["uri", 'a "b".pretty']],
                         scan('(lib (name "My Lib") (uri "a \\"b\\".pretty"))'))
        self.assertTrue(is_number("-1.5e3") and not is_number("F.Cu"))
        for text in ("(a (b)", "(a))", "(a) (b)", "x", ""):
            with self.subTest(text=text), self.assertRaises(ValueError):
                scan(text)

    def test_a_hierarchy_is_every_sheet_file_once_from_the_projects_root(self) -> None:
        # The root draws a folder's sheet (a name with spaces) twice and a sheet named by KiCad's escapes; that sheet
        # draws one a folder up, and a sheet whose file is gone; the old property name is read too.
        self.write({"design.kicad_pro": "{}",
                    "design.kicad_sch": sheet("Power Supply/rail one.kicad_sch", "Power Supply/rail one.kicad_sch",
                                              r"p\303\251age.kicad_sch"),
                    "Power Supply/rail one.kicad_sch": sheet("../leaf.kicad_sch", "gone.kicad_sch"),
                    "péage.kicad_sch": sheet("leaf.kicad_sch", old=True),
                    "leaf.kicad_sch": sheet(),
                    "stray.kicad_sch": sheet("leaf.kicad_sch")})
        hierarchy = [self.folder / name for name in ("design.kicad_sch", "Power Supply/rail one.kicad_sch",
                                                     "leaf.kicad_sch", "péage.kicad_sch")]
        self.assertEqual(self.folder / "design.kicad_sch", root_sheet(self.folder / "leaf.kicad_sch"))
        for given in ("design.kicad_sch", "leaf.kicad_sch", "péage.kicad_sch"):
            with self.subTest(given=given):
                self.assertEqual(hierarchy, sheet_files(self.folder / given), "any sheet: the hierarchy from its root")
        # A sheet of another folder has no project file beside it: KiCad opens it as a root of its own.
        self.assertEqual(hierarchy[1:3], sheet_files(self.folder / "Power Supply" / "rail one.kicad_sch"))
        self.assertEqual([self.folder / "stray.kicad_sch", self.folder / "leaf.kicad_sch"],
                         sheet_files(self.folder / "stray.kicad_sch"), "a file no sheet draws is a root of its own")

    def test_a_sheet_alone_is_its_own_root_and_a_sheet_that_draws_itself_is_refused(self) -> None:
        self.write({"alone.kicad_sch": sheet("sub/child.kicad_sch"), "sub/child.kicad_sch": sheet("../alone.kicad_sch"),
                    "board.kicad_sch": "(kicad_pcb (version 1))\n"})
        self.assertEqual(self.folder / "alone.kicad_sch", root_sheet(self.folder / "alone.kicad_sch"))
        with self.assertRaisesRegex(ValueError, "contains itself"):
            sheet_files(self.folder / "alone.kicad_sch")
        with self.assertRaisesRegex(ValueError, "board.kicad_sch is not a kicad_sch"):
            sheet_files(self.folder / "board.kicad_sch")

    def test_a_library_table_lists_each_librarys_uri_as_written(self) -> None:
        self.write({"fp-lib-table": '(fp_lib_table (version 7)\n'
                                    '  (lib (name "My Parts")(type "KiCad")(uri "${KIPRJMOD}/my \\"parts\\".pretty")'
                                    '(options "")(descr "mine"))\n'
                                    '  (lib (name "Resistor_SMD")(type "KiCad")'
                                    '(uri "${KICAD9_FOOTPRINT_DIR}/R.pretty"))\n'
                                    '  (lib (name "no uri")(type "KiCad"))\n)\n',
                    "broken-table": "(fp_lib_table (lib (name x)"})
        self.assertEqual(['${KIPRJMOD}/my "parts".pretty', "${KICAD9_FOOTPRINT_DIR}/R.pretty"],
                         library_uris(self.folder / "fp-lib-table"))
        with self.assertRaises(ValueError):
            library_uris(self.folder / "broken-table")


if __name__ == "__main__":
    unittest.main()
