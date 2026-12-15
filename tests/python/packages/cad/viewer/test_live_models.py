"""The models the viewer shows live, read from the record a real script's worker keeps (``engine.live``): a
document a live worker lists is that worker's -- its file, its state and its parameters asked of it, a look at
other values built by it, a page's watch a lease on it and on its file's reader -- and once the worker is gone the
same id is its file alone, with nothing to ask and no parameters to show. The viewer reads no build from the record: a build that
fails leaves the document's file as the last good build wrote it, and that file is all its page follows."""

from __future__ import annotations

import os
import tempfile
import textwrap
import unittest
from pathlib import Path

from tests.python.packages.cad.engine.test_worker_channel import WorkerCase, awaited

PLATE = """\
    import build123d as bd
    from cad import model, xbf

    WIDTH = xbf.param("width", 10.0)


    @model("plate.xbf")
    def plate():
        return bd.Box(WIDTH, 20, 4)
"""


class Kept:
    """What ``Previews`` hands the page's server: each preview's file under its own id."""

    def __init__(self, files: dict[str, str] | None = None) -> None:
        self.held: dict[str, str] = {}
        self.files = files or {}

    def file_of(self, ident: str) -> str | None:
        return self.files.get(ident)

    def keep_preview(self, ident: str, path: str) -> None:
        self.held[ident] = path

    def drop_previews(self, idents) -> None:
        for ident in idents:
            self.held.pop(ident, None)

    def preview_read(self, _ident: str) -> float:
        return 0.0


class LiveModelsTest(WorkerCase):
    def built(self) -> tuple[str, Path]:
        from cad._engine import api

        script = self.script("plate", textwrap.dedent(PLATE))
        report = api.build_script(script, progress=False)
        self.assertTrue(report.ok, report.models)
        self.assertIsNotNone(report.fresh, "built in the script's worker")
        [built] = report.models
        return built["id"], script.parent / "plate.xbf"

    def test_a_live_worker_s_document_is_its_file_its_state_and_its_parameters(self) -> None:
        from cad._engine import record
        from cad._viewer.live import LiveModels

        ident, xbf = self.built()
        live = LiveModels(holder="viewer-test")
        self.addCleanup(live.stop)
        self.assertTrue(live.holds(ident))
        self.assertEqual(live.file_of(ident), str(xbf))
        model = live.model(ident)
        self.assertEqual((model["id"], model["state"], model["source"]["name"], model["source"]["xbf"]),
                         (ident, "live", "plate", str(xbf)))
        self.assertIsInstance(model["builtAt"], (int, float))
        [worker] = live.models()
        self.assertEqual((worker["documents"], worker["files"], worker["state"], worker["watched"]),
                         ([ident], [str(xbf)], "idle", False))
        self.assertEqual(Path(worker["script"]).name, "plate.py")

        rows = live.parameters(ident)
        self.assertEqual([(row["name"], row["value"]) for row in rows["rows"]], [("width", 10.0)])

        # A page's watch is a lease on the worker that holds the document, and on its file's reader (the one the
        # run started behind its answer), let go with the last watch.
        from cad._engine import readers

        self.addCleanup(readers.retire_all)
        reader = record.entry(readers.key(xbf), record.READERS)
        awaited(lambda: any(each.entry.key == reader.key for each in record.alive(kind=record.READERS)), 60.0,
                "the reader the run started")
        live.watch(ident)
        live.watch(ident)
        [seen] = record.alive()
        lease = seen.entry.folder / record.WATCH / "viewer-test.lease"
        read_lease = reader.folder / record.WATCH / "viewer-test.lease"
        self.assertTrue(lease.is_file() and seen.watched)
        self.assertTrue(read_lease.is_file() and reader.watched())
        live.unwatch(ident)
        self.assertTrue(lease.is_file() and read_lease.is_file(), "another page still watches it")
        live.unwatch(ident)
        self.assertFalse(lease.exists() or read_lease.exists())

    def test_an_inspection_of_a_live_worker_s_document_says_which_parameters_it_may_preview(self) -> None:
        # ``cad inspect`` of a model a live worker holds, by its file, as the command asks it (its hooks,
        # ``found_here``): each parameter the worker recorded a span for is writable, in its script.
        from cad._cli.engine_verbs import found_here
        from cad._engine import api, readers

        self.addCleanup(readers.retire_all)
        hooks = (api.LOCATE, api.LIVE, api.KERNEL, api.WROTE)
        self.addCleanup(lambda: setattr(api, "LOCATE", hooks[0]) or setattr(api, "LIVE", hooks[1])
                        or setattr(api, "KERNEL", hooks[2]) or setattr(api, "WROTE", hooks[3]))
        found_here()
        _ident, xbf = self.built()
        [row] = api.inspect(xbf, query="structure", progress=False)["summary"]["parameters"]
        self.assertEqual((row["name"], row["value"], row["writable"], row["reason"], row["source"]),
                         ("width", 10.0, True, None, str(xbf.parent / "plate.py")), "its script by its absolute path")

    def test_a_failed_build_leaves_the_file_its_page_shows_as_it_was(self) -> None:
        from cad._engine import api
        from cad._engine.ids import stamp

        _ident, xbf = self.built()
        before = (stamp(os.stat(xbf)), xbf.read_bytes())
        script = xbf.with_suffix(".py")
        script.write_text(textwrap.dedent(RAISES), encoding="utf-8")
        self.assertFalse(api.build_script(script, progress=False).ok)
        self.assertEqual((stamp(os.stat(xbf)), xbf.read_bytes()), before, "the old model is the one still there")

    def test_a_preview_is_built_by_the_live_worker_and_none_is_asked_once_it_is_gone(self) -> None:
        from cad._engine import api, record, workers
        from cad._engine.parameters import ParameterRefused
        from cad._viewer.live import LiveModels, Previews

        from cad._engine.ids import stamp

        ident, xbf = self.built()
        live = LiveModels(holder="viewer-test")
        kept = Kept({ident: str(xbf)})
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(folder, ignore_errors=True))
        previews = Previews(kept, live, folder=folder)

        answer = previews.preview(ident, {"width": 30}, "page-1")
        shown = answer["preview"]
        self.assertEqual((answer["id"], shown["values"]), (ident, {"width": 30.0}))
        self.assertRegex(shown["id"], rf"^{ident}~preview-[0-9a-f]{{16}}$")
        self.assertEqual(list(kept.held), [shown["id"]])
        # Written to a file of the viewer's own, named as the document's file, its version that file's.
        looked = Path(kept.held[shown["id"]])
        self.assertEqual((looked.name, looked.is_relative_to(folder), shown["version"]), ("plate.xbf", True, stamp(os.stat(looked))))
        self.assertEqual(api.inspect(looked, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [30.0, 20.0, 4.0])
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [10.0, 20.0, 4.0], "the document's own file is as its run wrote it")
        # What a page reads of it is kept before the page is told it: the structure, under the name of the file's
        # version, and the mesh of the part it made new, each the bytes the file's reader would make of the file.
        from cad._engine.giving import page_pieces, structure_name
        from cad._engine.render.kept import Parts

        parts = Parts()
        [(_kind, _name, structure), *meshes] = list(page_pieces(looked, shown["version"]))
        kept_as = structure_name(looked, shown["version"])
        self.assertEqual(parts.get(kept_as)[0], structure)
        self.assertEqual(len(meshes), 1)
        for _kind, name, mesh in meshes:
            self.assertEqual(parts.get(name.rpartition("@")[0])[0], mesh, name)
        # The page's next two: the third is written over the first, which it lets go, in the slot it was in.
        second = previews.preview(ident, {"width": 31}, "page-1")["preview"]
        third = previews.preview(ident, {"width": 32}, "page-1")["preview"]
        self.assertEqual(list(kept.held), [second["id"], third["id"]])
        self.assertEqual(kept.held[third["id"]], str(looked))
        self.assertNotEqual(kept.held[second["id"]], str(looked))
        self.assertEqual(third["version"], stamp(os.stat(looked)))
        self.assertEqual(previews.preview(ident, {"width": 10}, "page-1"), {"id": ident, "preview": None})
        self.assertEqual(kept.held, {}, "the document's own values drop the page's previews")
        self.assertEqual(list(folder.iterdir()), [], "and their files with them")
        self.assertIsNone(parts.get(kept_as), "and the structure kept of them")
        with self.assertRaises(ParameterRefused) as refused:
            previews.preview(ident, {"depth": 3}, "page-1")
        self.assertEqual(refused.exception.code, "unknown_parameter")

        workers.retire_all()
        awaited(lambda: not record.sweep() and not record.entries(), 30.0, "the worker gone")
        self.assertEqual((live.holds(ident), live.model(ident), live.parameters(ident)), (False, None, None))
        self.assertEqual(live.file_of(ident), str(xbf), "its file, where its build said it is")
        with self.assertRaises(ParameterRefused) as refused:
            previews.preview(ident, {"width": 30}, "page-1")
        self.assertEqual(refused.exception.code, "no_worker")


RAISES = """\
    import build123d as bd
    from cad import model


    @model("plate.xbf")
    def plate():
        raise ValueError("the plate is too thin")
"""


if __name__ == "__main__":
    unittest.main()
