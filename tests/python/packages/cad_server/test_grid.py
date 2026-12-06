import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cad_server import grid
from cad_server.settings import write_section


class GridTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.path = tmp / "state" / "settings.json"

    def test_the_grid_shown_until_the_person_hides_it_and_the_choice_kept_beside_other_settings(self) -> None:
        self.assertEqual(grid.read(path=self.path), {"show": True})
        write_section("navigation", {"gizmo": "cube"}, path=self.path)  # another feature's settings, untouched
        self.assertEqual(grid.change({"show": True}, path=self.path), {"show": True})
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         {"grid": {"show": True}, "navigation": {"gizmo": "cube"}})
        self.assertEqual(grid.change({"show": False}, path=self.path), {"show": False})
        self.assertEqual(grid.read(path=self.path), {"show": False})

    def test_only_a_boolean_is_kept_and_anything_else_reads_as_the_grid_shown(self) -> None:
        for choice in ({"show": "yes"}, {"show": 1}, {"show": None}, {}, {"show": True, "x": 1}, [True], None):
            with self.assertRaises(ValueError, msg=repr(choice)):
                grid.change(choice, path=self.path)
        self.assertFalse(self.path.exists())
        write_section("grid", {"show": "off"}, path=self.path)
        self.assertEqual(grid.read(path=self.path), {"show": True})
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(grid.read(path=self.path), {"show": True})


if __name__ == "__main__":
    unittest.main()
