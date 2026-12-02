import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cad_server import navigation
from cad_server.settings import write_section


class NavigationTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.path = tmp / "state" / "settings.json"

    def test_the_axis_balls_until_the_person_chooses_and_the_choice_kept_beside_other_settings(self) -> None:
        self.assertEqual(navigation.read(path=self.path), {"gizmo": "axes"})
        write_section("language", {"locale": "ja"}, path=self.path)  # another feature's settings, untouched
        self.assertEqual(navigation.change({"gizmo": "cube"}, path=self.path), {"gizmo": "cube"})
        self.assertEqual(navigation.read(path=self.path), {"gizmo": "cube"})
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         {"language": {"locale": "ja"}, "navigation": {"gizmo": "cube"}})
        self.assertEqual(navigation.change({"gizmo": "axes"}, path=self.path), {"gizmo": "axes"})
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["navigation"], {"gizmo": "axes"})

    def test_only_a_known_gizmo_is_kept_and_anything_else_reads_as_the_axis_balls(self) -> None:
        for choice in ({"gizmo": "ball"}, {"gizmo": None}, {"gizmo": 1}, {}, {"gizmo": "cube", "x": 1}, ["cube"], None):
            with self.assertRaises(ValueError, msg=repr(choice)):
                navigation.change(choice, path=self.path)
        self.assertFalse(self.path.exists())
        # A gizmo a later version left, or a broken file, reads as the default.
        write_section("navigation", {"gizmo": "sphere"}, path=self.path)
        self.assertEqual(navigation.read(path=self.path), {"gizmo": "axes"})
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(navigation.read(path=self.path), {"gizmo": "axes"})


if __name__ == "__main__":
    unittest.main()
