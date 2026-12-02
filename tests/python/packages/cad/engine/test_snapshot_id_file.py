"""A still of a plain document id that nothing holds a document of (no server to ask, or one that holds none of
it), whose file the process finds (``api.LOCATE``, the ``cad`` command's library lookup), is that file's still,
drawn in software in the process (``snapshot._in_software``), the report naming the id. An id it does not find
goes on as before."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class SnapshotIdFileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="cad-snapshot-id-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, True)
        patched = mock.patch.dict(os.environ, {"CAD_ENGINE_DIR": str(self.folder / "engine"),
                                               "CAD_STATE_DIR": str(self.folder / "state"),
                                               "CAD_CACHE_DIR": str(self.folder / "cache")})
        patched.start()
        self.addCleanup(patched.stop)

    def test_an_id_whose_file_is_found_is_drawn_from_that_file_here(self) -> None:
        import build123d as bd

        import cad
        from cad.engine import api
        from cad.engine.render.core import NotDrawnYet  # noqa: F401 - the software stills are importable here

        saved = cad.save(bd.Box(10, 20, 30), self.folder / "box.xbf")
        files = {saved.id: str(self.folder / "box.xbf")}
        out = self.folder / "box.png"
        with mock.patch.object(api, "LOCATE", files.get), \
                mock.patch("cad.engine.client.connect", side_effect=ConnectionError("no server here")):
            drawn = api.snapshot(saved.id, out, width=160, height=120)
        self.assertEqual((drawn.report["document"], drawn.width, drawn.height), (saved.id, 160, 120))
        self.assertGreater(out.stat().st_size, 0)

    def test_an_id_whose_file_is_not_found_is_not_drawn_from_a_file(self) -> None:
        from cad.engine import api, snapshot

        with mock.patch.object(api, "LOCATE", lambda _ident: None):
            self.assertIsNone(snapshot._in_software(Path("01234567-89ab-5def-8123-456789abcdef"), [], None))


if __name__ == "__main__":
    unittest.main()
