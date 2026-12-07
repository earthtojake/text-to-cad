"""A document a script's worker built is its ``.xbf`` to every verb of the caller that holds its handle: exported,
inspected and checked from that file (``api._file_of``), read by its reader, never from what the build held. The
file rewritten by another process after the build is what each verb then reads."""

from __future__ import annotations

import shutil
import textwrap
import unittest

from tests.python.packages.cad.engine.test_worker_channel import WorkerCase

PLATE = """\
    import build123d as bd
    from cad import model


    @model("plate.xbf")
    def plate():
        return bd.Box({x}, 20, 4)
"""


class WorkerDocumentFileTest(WorkerCase):
    def test_a_document_a_worker_built_is_exported_inspected_and_checked_from_its_file(self) -> None:
        import cad
        from cad._engine import api

        script = self.script("plate", textwrap.dedent(PLATE.format(x=10)))
        report = api.build_script(script, progress=False)
        self.assertTrue(report.ok, report.models)
        self.assertIsNotNone(report.fresh, "built in the script's worker")
        [built] = report.models
        handle = api.Document("plate", script, built, script.parent)
        xbf = script.parent / "plate.xbf"
        self.assertEqual(api._file_of(handle.id, handle), xbf)

        # Another build's bytes written over it, as git or a copy writes them: the file is the document now.
        wide = self.script("wide", textwrap.dedent(PLATE.format(x=30)).replace('"plate.xbf"', '"wide.xbf"'))
        self.assertTrue(api.build_script(wide, progress=False).ok)
        shutil.copyfile(wide.parent / "wide.xbf", xbf)

        out = self.root / "plate.step"
        api.export(handle, out, progress=False)
        self.assertEqual(api.inspect(out, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [30.0, 20.0, 4.0])

        summary = api.inspect(handle, query="summary", progress=False)["summary"]
        self.assertEqual((summary["bounds"]["size"], summary["state"]["path"]), ([30.0, 20.0, 4.0], str(xbf)))

        checked = cad.dfm(handle, process="printing")
        self.assertEqual((checked.status, str(checked.path)), ("ok", handle.id))
        direct = cad.dfm(wide.parent / "wide.xbf", process="printing")

        def measured(result) -> dict:
            return {key: value for key, value in result.measurements.items()
                    if key not in ("document", "source", "elapsed_s", "reused")}

        self.assertEqual(measured(checked)["build_volume"], measured(direct)["build_volume"], "the wide file's")
        self.assertEqual(measured(checked)["bodies"], measured(direct)["bodies"])

    def test_a_shape_saved_is_its_xbf_to_every_verb(self) -> None:
        import build123d as bd

        import cad
        from cad._engine import api

        path = self.root / "crate.xbf"
        saved = cad.save(bd.Box(5, 6, 7), path)
        self.assertEqual(api._file_of(saved.id, saved), path, "its handle names the file it wrote")
        shutil.copyfile(cad.save(bd.Box(8, 6, 7), self.root / "other.xbf").report["source"]["xbf"], path)
        self.assertEqual(api.inspect(saved, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [8.0, 6.0, 7.0], "read from the file, not the shape it was given")

    def test_a_handle_whose_document_is_no_file_is_checked_from_its_shape(self) -> None:
        """A handle whose file is gone, and a child's handle inside a build (``Document.inside``), hold no file: the
        check measures the shape exported to a file of its own, and names the result by the handle's id."""
        import types

        import build123d as bd

        import cad
        from cad._engine import api

        path = self.root / "gone.xbf"
        saved = cad.save(bd.Box(10, 10, 10), path)
        path.unlink()
        child = types.SimpleNamespace(id="child-of-a-build", script=self.scripts / "arm.py", name="child")
        inside = api.Document.inside(child, bd.Box(10, 10, 10))
        for handle in (saved, inside):
            with self.subTest(handle=handle.name):
                self.assertIsNone(api._file_of(handle.id, handle))
                checked = cad.dfm(handle, process="printing")
                self.assertEqual((checked.status, str(checked.path)), ("ok", handle.id), checked.findings)
                self.assertEqual(checked.measurements["document"]["volume_mm3"], 1000.0)


if __name__ == "__main__":
    unittest.main()
