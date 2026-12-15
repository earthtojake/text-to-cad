"""What the service makes of each document type, held to the one table of what cad does of each
(``tests/python/packages/cad/test_document_type_table.py``): what is made of a document at its commit -- what its page
draws, its part's element tables, its picture -- and whether its structure is read for its count of part occurrences
are the pieces a computer's viewer makes of the type and the picture it draws, whatever kinds an account keeps."""

from __future__ import annotations

import unittest

from tests.python.hosted import aws_service  # noqa: F401 - the service's own modules, on the path
from tests.python.packages.cad.test_document_type_table import TABLE

from cad.registry import DOCUMENT_TYPES
from cad_fun import pieces


def read_made(type_id: str) -> tuple[tuple[str, ...], bool]:
    """What is made of a document of ``type_id`` at its commit, and whether its parts are counted."""
    name = f"part{DOCUMENT_TYPES[type_id].suffix}"
    return pieces._made_of({"files": [{"name": name, "size": 1}]}), "structure" in pieces._pieces(name)


class TheServiceMakesWhatTheTableSays(unittest.TestCase):
    def test_what_is_made_of_each_type(self) -> None:
        for type_id, row in TABLE.items():
            with self.subTest(type=type_id):
                drawn = {"structure", "mesh", "drawing"} & set(row.artifacts)  # a GSL model's field has no making here
                made = (*(("draw",) if drawn else ()), *(("elements",) if "elements" in row.artifacts else ()),
                        *(("picture",) if row.picture == "backend" else ()))
                self.assertEqual(read_made(type_id), (made, "structure" in row.artifacts))

    def test_a_document_too_large_to_read_has_nothing_made(self) -> None:
        for type_id in TABLE:
            with self.subTest(type=type_id):
                name = f"part{DOCUMENT_TYPES[type_id].suffix}"
                self.assertEqual(pieces._made_of({"files": [{"name": name, "size": pieces.MAX_SOURCE + 1}]}), ())


if __name__ == "__main__":
    unittest.main()
