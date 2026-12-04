"""What the engine keeps of a model whose store is its ``.xbf``: its place in the library, the person's files
untouched; every document out of memory and out of its worker read again from
its file, nothing written in the cache folder; and an ``.xbf`` of an older format, or of one no release reads, as it
is across restarts. Through a class engine
of the file's own (``store_fixtures.StoreCase``), with an engine, a state and a cache folder of its own
(``CAD_RUNTIME_DIR``, ``CAD_STATE_DIR``, ``CAD_CACHE_DIR``)."""

from __future__ import annotations

import sys
import unittest
import urllib.error
from pathlib import Path

from tests.python.support import store_fixtures
from tests.python.support.documents import kernel_bytes
from tests.python.support.store_fixtures import await_

# The saved-format fixtures, the library's tests' (an old release's document).
FIXTURES = Path(__file__).resolve().parents[2] / "cad" / "engine" / "fixtures"


class StoreKeepingTest(store_fixtures.StoreCase):
    def live_workers(self) -> list[dict]:
        """The live workers, as the workers' record lists them (``engine.live``)."""
        import os
        from unittest import mock

        from cad._viewer.live import LiveModels

        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.engine)}):
            return LiveModels().models()

    def legacy_xbf(self, data: bytes) -> str:
        """Historical bytes as a model's .xbf the library knows, with its source gone: its id."""
        ident = self.write("cube")
        self.run_script("cube")
        self.assertEqual(self.cli("stop").returncode, 0)
        self.xbf("cube").write_bytes(data)
        (self.project / "cube.py").unlink()
        (self.project / "cube.ran").unlink()
        self.start()  # the next engine
        return ident

    def refused_across_restarts(self, original: bytes, said: str) -> None:
        """An .xbf of another format, a model's with its source gone: refused in ``said``'s words, exit 2, by each
        engine afresh, and its file never rewritten."""
        ident = self.legacy_xbf(original)
        out = self.folder / "unsupported.step"
        for _ in range(2):
            self.start()  # the engine each time afresh
            exported = self.cli("export", ident, str(out))
            self.assertEqual(exported.returncode, 2, exported.stderr)
            self.assertIn(said, exported.stderr)
            self.assertFalse(out.exists())
            self.assertEqual(self.xbf("cube").read_bytes(), original)
            self.assertEqual(self.cli("stop").returncode, 0)
        self.assertFalse(self.ran("cube"))

    def test_an_xbf_of_an_earlier_format_is_refused_and_preserved_across_restarts(self) -> None:
        self.refused_across_restarts((FIXTURES / "xbf8_materials.xbf").read_bytes(),  # as cad 0.8.0 saved it
                                     "was written in xbf/8 by cadgen 0.8.0, and this cad reads xbf/10 alone: run its "
                                     "model's script again")

    def test_an_xbf_of_a_later_format_is_refused_and_preserved_across_restarts(self) -> None:
        from OCP.Standard import Standard_GUID
        from OCP.TDataStd import TDataStd_AsciiString
        from OCP.TCollection import TCollection_AsciiString
        from cad._engine import document

        doc = document.read_bytes((FIXTURES / "xbf8_materials.xbf").read_bytes())
        TDataStd_AsciiString.Set_s(doc.Main(), Standard_GUID(document.WRITER_GUID),
                                 TCollection_AsciiString("cadgen.engine xbf/99 (cadgen 99.0.0)"))
        self.refused_across_restarts(kernel_bytes(doc), "was written in xbf/99 by cadgen 99.0.0, and this cad "
                                                             "reads xbf/10 alone: update cad (`cad update`) to read it")

    def test_every_document_out_of_memory_is_read_again_from_its_xbf_and_the_cache_folder_is_not_touched(self) -> None:
        # Over a memory cap of 1 MB, each worker but the last one used goes once the next has built: those documents
        # leave their workers, and are read again from their .xbf; the last stays warm, the last worker never going.
        self.use(self.folder / "state", self.folder / "cache", CAD_WORKER_RSS_MB="1")
        foreign = self.cache / "objects" / "ab" / "0.7-object"
        foreign.parent.mkdir(parents=True)
        foreign.write_bytes(b"a 0.7 store object")
        beside = self.cache / "index.db"
        beside.write_bytes(b"0.7")
        stamps = {path: path.stat().st_mtime_ns for path in (foreign, beside)}
        idents = [self.write(name) for name in ("first", "second", "third")]
        for name in ("first", "second", "third"):
            self.run_script(name)
        await_(lambda: [Path(each["script"]).stem for each in self.live_workers()] == ["third"],
               "every worker but the last retired: each of their documents its .xbf")
        for ident in idents:
            status, structure = self.page(ident)
            self.assertEqual(status, 200, structure)
        exported = self.cli("export", idents[0], str(self.folder / "first.step"))
        self.assertEqual(exported.returncode, 0, exported.stderr)
        self.assertEqual(self.copies(), [])
        self.assertEqual({path: path.stat().st_mtime_ns for path in stamps}, stamps, "the rest of the folder is not ours")
        self.assertEqual(foreign.read_bytes(), b"a 0.7 store object")


if __name__ == "__main__":
    unittest.main()
