"""A still of a document's handle, whose file the process finds (``api.LOCATE``, the ``cad`` command's library
lookup) with no server to ask, is that file's still, drawn in software in the process. The handle's id, given alone,
is no document: refused as any other word that is no file."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class SnapshotHandleFileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="cad-snapshot-handle-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, True)
        patched = mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.folder / "engine"),
                                               "CAD_STATE_DIR": str(self.folder / "state"),
                                               "CAD_CACHE_DIR": str(self.folder / "cache")})
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_handle_whose_file_is_found_is_drawn_from_that_file_here(self) -> None:
        import build123d as bd

        import cad
        from cad._engine import api

        saved = cad.save(bd.Box(10, 20, 30), self.folder / "box.xbf")
        files = {saved.id: str(self.folder / "box.xbf")}
        out = self.folder / "box.png"
        with mock.patch.object(api, "LOCATE", files.get), \
                mock.patch("cad._engine.client.connect", side_effect=ConnectionError("no server here")):
            drawn = api.snapshot(saved, out, width=160, height=120)
        self.assertEqual((drawn.width, drawn.height), (160, 120))
        self.assertGreater(out.stat().st_size, 0)

    def test_an_id_alone_is_no_document(self) -> None:
        from cad._engine import api, snapshot

        ident = "01234567-89ab-5def-8123-456789abcdef"
        with mock.patch.object(api, "LOCATE", lambda _ident: str(self.folder / "box.xbf")), \
                self.assertRaises(snapshot.SnapshotRefused) as refused:
            api.snapshot(ident, self.folder / "box.png")
        self.assertEqual(str(refused.exception), f"{ident} is neither a document (.xbf, .step) nor a file the stills "
                                                 "draw (.stl, .3mf, .glb, .urdf, .srdf, .dxf): name one by its path (the "
                                                 "cad command takes a link to one too)")

if __name__ == "__main__":
    unittest.main()
