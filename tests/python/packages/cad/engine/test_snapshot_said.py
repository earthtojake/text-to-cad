"""What a snapshot says in one line: a document id no worker holds and whose file is not found, and the faces a picture
lacks, which the mesher left without triangles, however many parts have them."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from cad._engine import snapshot

ID = "0f8fad5b-d9cb-469f-a165-70867728950e"


class DocumentId(unittest.TestCase):
    def test_an_id_whose_file_is_not_found_is_refused_in_one_line_naming_the_xbf(self) -> None:
        from cad._engine import api

        with tempfile.TemporaryDirectory(prefix="snapshot-id-") as folder, \
                mock.patch.object(api, "LOCATE", lambda _ident: None):
            out = Path(folder) / "out.png"
            pictures = snapshot.job_pictures({"input": ID, "outputs": [{"path": str(out)}]})
            with self.assertRaises(snapshot.SnapshotRefused) as refused:
                snapshot.draw_pictures(pictures, daemon=False)
            self.assertFalse(out.exists())
        said = str(refused.exception)
        self.assertEqual(said.splitlines(), [said])
        self.assertRegex(said, rf"^{ID} is a document id no worker holds and whose file is not found here: "
                               r"name its \.xbf instead$")
        self.assertEqual(refused.exception.part, "source")


class UnmeshedFaces(unittest.TestCase):
    def test_the_faces_the_mesher_left_are_one_warning_naming_the_first_parts(self) -> None:
        said = io.StringIO()
        with redirect_stderr(said):
            snapshot._warn({"SOLID": [6, 74], "screw:1": [1], "screw:2": [1], "Wrist": [91], "nut": [3]})
            snapshot._warn({})
        self.assertEqual(said.getvalue().splitlines(), [
            "warning: the mesher left 6 faces of 5 parts without triangles, so the picture does not draw them: "
            "SOLID (6, 74); screw:1 (1); screw:2 (1); Wrist (91); and 1 more part"])


if __name__ == "__main__":
    unittest.main()
