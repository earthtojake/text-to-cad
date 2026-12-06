"""What a snapshot says in one line: the faces a picture lacks, which the mesher left without triangles, however many
parts have them."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr

from cad._engine import snapshot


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
