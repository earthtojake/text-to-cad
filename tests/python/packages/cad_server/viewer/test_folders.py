"""The folder reads: one folder at a time, and a bounded search under a folder."""

from __future__ import annotations

import os
import shutil
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

from cad_server.viewer import folders
from cad_server.viewer.folders import list_folder, search_folder


def slashed(path: Path) -> str:
    return str(path).replace(os.sep, "/")


class FoldersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        for name in ("arm/link2.step", "arm/link10.step", "arm/notes.txt", "arm/.cache/x.step", "arm/node_modules/y.step",
                     "base.stl", "Parts/deep/er/bolt.step", ".hidden.step"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(b"x")

    def test_a_folder_lists_its_subfolders_then_its_cad_files_in_natural_order(self) -> None:
        listed = list_folder(str(self.root))
        self.assertEqual(listed["path"], slashed(self.root))
        self.assertEqual(listed["entries"], [{"name": "arm", "kind": "directory"}, {"name": "Parts", "kind": "directory"},
                                             {"name": "base.stl", "kind": "file"}])
        # Hidden and build folders, and files CAD does not open, are not listed.
        self.assertEqual([entry["name"] for entry in list_folder(str(self.root / "arm"))["entries"]], ["link2.step", "link10.step"])
        self.assertFalse(listed["truncated"])
        with mock.patch.object(folders, "LIST_LIMIT", 1):
            self.assertEqual(list_folder(str(self.root)), {"path": slashed(self.root), "entries": [{"name": "arm", "kind": "directory"}],
                                                          "truncated": True})

    def test_only_an_existing_absolute_folder_is_read(self) -> None:
        with self.assertRaises(ValueError):
            list_folder("arm")
        with self.assertRaises(FileNotFoundError):
            list_folder(str(self.root / "missing"))
        with self.assertRaises(FileNotFoundError):
            search_folder(str(self.root / "base.stl"), "x")

    def test_a_path_the_one_rule_refuses_is_refused_here_too(self) -> None:
        # ``backend.absolute_path`` decides for every route: a relative path, a ``~``, a NUL and a UNC
        # path are a ValueError (a 400), never a read -- and a GET must never send this machine out to
        # the network. Spelled with backslashes a UNC path is relative anywhere; spelled with slashes
        # (or rooted with no drive) it is refused on Windows, where it is one.
        refused = [None, "", "arm", "../arm", "~", "~/arm", str(self.root / "arm") + "\0", "\\\\host\\share\\models"]
        if os.name == "nt":
            refused += ["//host/share/models", "/models"]
        for path in refused:
            for read in (list_folder, lambda path: search_folder(path, "x")):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    read(path)

    def test_a_search_finds_nested_files_by_their_path_below_the_folder_shallowest_first(self) -> None:
        found = search_folder(str(self.root), "")
        self.assertEqual(found["results"], [slashed(self.root / name) for name in
                                            ("base.stl", "arm/link2.step", "arm/link10.step", "Parts/deep/er/bolt.step")])
        self.assertFalse(found["truncated"])
        # A folder's name finds what is under it; case does not matter.
        self.assertEqual(search_folder(str(self.root), "DEEP")["results"], [slashed(self.root / "Parts/deep/er/bolt.step")])
        self.assertEqual(search_folder(str(self.root / "arm"), "link1")["results"], [slashed(self.root / "arm/link10.step")])

    def test_a_search_finds_a_name_however_its_accents_are_stored(self) -> None:
        # A name from macOS can be decomposed ("й" as "и" and its mark), where a keyboard types it composed.
        # Each in a folder of its own: to macOS the two spellings are one file.
        stored = [self.root / form / unicodedata.normalize(form, "Крайний Gehäuse 로봇.step") for form in ("NFC", "NFD")]
        for file in stored:
            file.parent.mkdir()
            file.write_bytes(b"x")
        for typed in ("крайний", "GEHÄUSE", "로봇"):
            for form in ("NFC", "NFD"):
                with self.subTest(typed=typed, form=form):
                    # The paths are the file system's own, for a page to open.
                    self.assertEqual(search_folder(str(self.root), unicodedata.normalize(form, typed))["results"],
                                     [slashed(file) for file in stored])
        self.assertEqual(search_folder(str(self.root), "gehause")["results"], [])

    def test_a_search_stops_early_at_its_limits_and_says_so(self) -> None:
        self.assertEqual(search_folder(str(self.root), "", limit=2), {"path": slashed(self.root), "results": [
            slashed(self.root / "base.stl"), slashed(self.root / "arm/link2.step")], "truncated": True})
        self.assertEqual(search_folder(str(self.root), "bolt", depth=1), {"path": slashed(self.root), "results": [], "truncated": True})
        ticks = iter(range(100))
        stopped = search_folder(str(self.root), "", seconds=1.5, clock=lambda: next(ticks))
        self.assertTrue(stopped["truncated"])
        self.assertLess(len(stopped["results"]), 4)

    def test_an_xbf_is_listed_wherever_it_is_the_engines_cache_included(self) -> None:
        (self.root / "arm" / "arm.xbf").write_bytes(b"x")
        self.assertIn({"name": "arm.xbf", "kind": "file"}, list_folder(str(self.root / "arm"))["entries"])
        # The engine's cache, a hidden folder, is reached from the folders above it, and only it:
        # each model's document.xbf is under it.
        home = self.root / "home"
        document = home / ".cache/cadgen/documents/6f1c2a4e/document.xbf"
        document.parent.mkdir(parents=True)
        document.write_bytes(b"x")
        (home / ".git/objects").mkdir(parents=True)
        (home / ".git/objects/x.step").write_bytes(b"x")
        with mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(home / ".cache/cadgen")}):
            names = lambda path: [entry["name"] for entry in list_folder(str(path))["entries"]]
            self.assertEqual(names(home), [".cache"])
            self.assertEqual(names(home / ".cache"), ["cadgen"])
            self.assertEqual(names(home / ".cache/cadgen/documents/6f1c2a4e"), ["document.xbf"])
            self.assertEqual(search_folder(str(home), "document")["results"], [slashed(document)])

    @unittest.skipIf(os.name == "nt", "a symlink to a folder needs privileges on Windows")
    def test_a_link_back_into_a_walked_folder_is_not_walked_again(self) -> None:
        (self.root / "arm" / "loop").symlink_to(self.root, target_is_directory=True)
        found = search_folder(str(self.root), "link2")
        self.assertEqual(found["results"], [slashed(self.root / "arm/link2.step")])
        self.assertFalse(found["truncated"])


if __name__ == "__main__":
    unittest.main()
