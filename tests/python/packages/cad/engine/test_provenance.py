"""What made an element is its document's to say (``provenance``): the build writes it in the ``.xbf`` beside
the names, and any reader of the file answers ``made_by`` from it -- the process that built it, and a fresh
one that only reads the file, alike. A warm build writes again only the records of the parts it changed, and
writes the bytes a fresh one does; a file with no record answers none; the line is read from the source as
it is now, and a file moved away from its source still names the function."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from cad._engine import provenance
from tests.python.support import engine_restart
from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

KIT = """
import build123d as bd
from cad import xbf

WIDTH = {width}


def plate():
    body = bd.Box(WIDTH, 20, 5)
    hole = bd.Cylinder(2, 10)
    body = body - hole
    return body


def post():
    return bd.Box(4, 4, 30)


@xbf
def kit():
    plate_ = plate()
    plate_.label = "plate"
    post_ = bd.Pos(30, 0, 0) * post()
    post_.label = "post"
    return bd.Compound(children=[plate_, post_], label="kit")
"""


class ProvenanceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(os.path.realpath(tempfile.mkdtemp(prefix="engine-provenance-")))
        self.addCleanup(shutil.rmtree, self.folder, True)
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        self.script = self.folder / "src" / "kit.py"
        self.script.parent.mkdir()
        self.xbf = self.script.with_suffix(".xbf")

    def build(self, width: float = 40.0, head: str = "") -> dict:
        self.script.write_text(head + textwrap.dedent(KIT.format(width=width)), encoding="utf-8")
        (report,) = engine_restart.build(self.script, ["kit"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        return report

    def inspect(self, ref: str, path: Path | None = None) -> dict:
        """``cad inspect FILE REF`` in a process of its own: no build, no worker, the file alone."""
        env = {**os.environ, "PYTHONPATH": str(SRC), "CAD_STATE_DIR": str(self.folder / "state"),
               "CAD_CACHE_DIR": str(self.folder / "cache"), "CAD_UPDATE_CHECK": "0"}
        done = subprocess.run([sys.executable, "-m", "cad._cli", "inspect", str(path or self.xbf), ref],
                              cwd=self.folder, env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def face(self, part: str, ordinal: int = 1, path: Path | None = None) -> dict:
        from cad._engine import api

        return api.inspect(str(path or self.xbf), f"kit/{part}/face {ordinal}")

    def test_the_file_answers_as_the_build_that_wrote_it_and_a_fresh_reader_alike(self) -> None:
        from cad._engine import build as engine_build

        self.build()
        here = self.face("plate")
        made = here["made_by"]
        self.assertIsNotNone(made, here)
        # What the build's own trace says of that feature: its operation, function and file.
        traced = next(named.features[made["feature"]] for named in engine_build._PARTS.values()
                      if named.key == here["key"])
        self.assertEqual((made["operation"], made["function"], made["file"]),
                         (traced["operation"], traced["function"], traced["file"]))
        self.assertEqual(made["file"], str(self.script))
        self.assertFalse(made["changed"])
        self.assertIn(made["line"], range(9, 13), "the line of plate's statement that made it, now")
        self.assertEqual(self.inspect("kit/plate/face 1")["made_by"], made, "a fresh process reads the same")
        # Nothing of where the file lies is written: its records name the script relative to it.
        data = self.xbf.read_bytes()
        self.assertNotIn(str(self.folder).encode(), data)
        for texts in provenance.records(data).values():
            self.assertNotIn(str(self.folder), json.dumps(provenance._unpacked(texts[0])))

    def test_a_warm_build_rewrites_only_what_changed_and_writes_what_a_fresh_one_does(self) -> None:
        self.build(40.0)
        before = provenance.records(self.xbf.read_bytes())
        # A comment shifts every line, and the plate's width changes: the post is the same part.
        report = self.build(44.0, head="# a comment\n# and another\n")
        self.assertTrue(report["converted"]["patched"], report["converted"])
        after = provenance.records(self.xbf.read_bytes())
        post = self.face("post")["key"]
        self.assertEqual(after[post], before[post], "the part the edit left alone keeps its record")
        self.assertEqual(len(set(after) - set(before)), 1, "the plate's record is new")
        warm = self.xbf.read_bytes()
        engine_restart.restart()
        self.xbf.unlink()
        self.build(44.0, head="# a comment\n# and another\n")
        self.assertEqual(self.xbf.read_bytes(), warm, "a fresh build writes the warm one's bytes")

    def test_a_comment_edit_answers_the_line_now_and_says_the_source_changed(self) -> None:
        self.build()
        made = self.face("plate")["made_by"]
        written = self.xbf.read_bytes()
        self.build(head="# a comment\n# and another\n")
        self.assertEqual(self.xbf.read_bytes(), written, "taken by its key: nothing written")
        now = self.inspect("kit/plate/face 1")["made_by"]
        self.assertEqual(now["line"], made["line"] + 2)
        self.assertTrue(now["changed"])
        self.assertEqual({k: v for k, v in now.items() if k not in ("line", "changed")},
                         {k: v for k, v in made.items() if k not in ("line", "changed")})

    def test_a_script_edited_while_it_builds_is_recorded_as_the_bytes_that_built(self) -> None:
        import hashlib

        from cad._engine import previous

        # The body saves an edit of its own script, as a person's editor might while the build runs.
        edit = ("from pathlib import Path\n"
                "_HERE = Path(__file__)\n"
                "_BUILT = _HERE.read_bytes()\n"
                "def _edited():\n"
                "    _HERE.write_bytes(_BUILT + b'# saved while it built\\n')\n")
        self.script.write_text(edit + textwrap.dedent(KIT.format(width=40.0)).replace(
            "    body = bd.Box(WIDTH, 20, 5)", "    _edited()\n    body = bd.Box(WIDTH, 20, 5)"), encoding="utf-8")
        built = self.script.read_bytes()
        (report,) = engine_restart.build(self.script, ["kit"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        self.assertNotEqual(self.script.read_bytes(), built, "the file was edited during the build")
        closure = previous.of(self.xbf)
        self.assertEqual(closure["source"]["sha256"], hashlib.sha256(built).hexdigest(), "the bytes that built")
        self.assertTrue(self.face("plate")["made_by"]["changed"], "the source now is not what built it")

    def test_a_moved_file_names_its_source_beside_it_or_none_where_none_is(self) -> None:
        self.build()
        made = self.face("plate")["made_by"]
        moved = self.folder / "elsewhere"
        shutil.copytree(self.script.parent, moved / "src")
        found = self.inspect("kit/plate/face 1", moved / "src" / "kit.xbf")["made_by"]
        self.assertEqual(found, {**made, "file": str(moved / "src" / "kit.py")}, "shared with its source")
        alone = moved / "kit.xbf"
        shutil.copy(self.xbf, alone)
        found = self.inspect("kit/plate/face 1", alone)["made_by"]
        self.assertEqual((found["function"], found["operation"], found["file"], found["line"], found["changed"]),
                         (made["function"], made["operation"], str(moved / "kit.py"), None, None))

    def test_a_file_with_no_record_answers_no_made_by(self) -> None:
        with mock.patch.object(provenance, "record", return_value=None):
            self.build()
        self.assertEqual(provenance.records(self.xbf.read_bytes()), {})
        found = self.inspect("kit/plate/face 1")
        self.assertIsNone(found["made_by"])
        self.assertTrue(found["name"])


if __name__ == "__main__":
    unittest.main()
