import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cad_server import community
from cad_server.settings import write_section

SHOWN = {"donate": True, "discord": True, "discord_opened": False}


class CommunityTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.path = tmp / "state" / "settings.json"

    def test_both_buttons_shown_until_one_is_hidden_the_other_kept_and_other_settings_untouched(self) -> None:
        self.assertEqual(community.read(path=self.path), SHOWN)
        write_section("grid", {"show": False}, path=self.path)  # another feature's settings, untouched
        self.assertEqual(community.change({"discord": False}, path=self.path), {**SHOWN, "discord": False})
        self.assertEqual(community.change({"donate": False}, path=self.path), {**SHOWN, "donate": False, "discord": False})
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         {"community": {"donate": False, "discord": False}, "grid": {"show": False}})
        self.assertEqual(community.change({"donate": True, "discord": True}, path=self.path), SHOWN)

    def test_only_booleans_of_the_two_buttons_are_kept_and_anything_else_reads_as_shown(self) -> None:
        for choice in ({"donate": "no"}, {"discord": 0}, {"donate": None}, {}, {"donate": True, "x": False}, [False], None):
            with self.assertRaises(ValueError, msg=repr(choice)):
                community.change(choice, path=self.path)
        self.assertFalse(self.path.exists())
        write_section("community", {"donate": "off", "discord": 0}, path=self.path)
        self.assertEqual(community.read(path=self.path), SHOWN)
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(community.read(path=self.path), SHOWN)

    def test_discord_opened_is_false_until_kept_true_and_leaves_the_buttons_as_they_were(self) -> None:
        self.assertEqual(community.change({"discord": False}, path=self.path)["discord_opened"], False)
        self.assertEqual(community.change({"discord_opened": True}, path=self.path), {**SHOWN, "discord": False, "discord_opened": True})
        with self.assertRaises(ValueError):
            community.change({"discord_opened": "yes"}, path=self.path)
        write_section("community", {"discord_opened": 1}, path=self.path)
        self.assertEqual(community.read(path=self.path)["discord_opened"], False)


if __name__ == "__main__":
    unittest.main()
