"""The models the viewer shows live, read from the record a real script's worker keeps (``engine.live``): a
document a live worker lists is that worker's -- its file, its state and its parameters asked of it, a look at
other values built by it, a page's watch a lease on it -- and once the worker is gone the same id is its file
alone, with nothing to ask and no parameters to show. A document's build is read from the same record
(``builds``): under way with its stages, failed with what failed until a build of it succeeds, and nothing once
the worker that said it is gone."""

from __future__ import annotations

import os
import signal
import tempfile
import textwrap
import threading
import unittest
from pathlib import Path

from tests.python.packages.cad.engine.test_worker_channel import GATED, WorkerCase, alive, awaited

PLATE = """\
    import build123d as bd
    from cad import model, xbf

    WIDTH = xbf.param("width", 10.0)


    @model("plate.xbf")
    def plate():
        return bd.Box(WIDTH, 20, 4)
"""


class Kept:
    """What ``Previews`` hands the page's server: each preview's bytes under its own id."""

    def __init__(self) -> None:
        self.held: dict[str, bytes] = {}

    def keep_preview(self, ident: str, _version: str, xbf: bytes) -> None:
        self.held[ident] = xbf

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
        from cad_server.engine.live import LiveModels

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
        self.assertEqual((worker["documents"], worker["state"], worker["watched"]), ([ident], "idle", False))
        self.assertEqual(Path(worker["script"]).name, "plate.py")

        rows = live.parameters(ident)
        self.assertEqual([(row["name"], row["value"]) for row in rows["rows"]], [("width", 10.0)])

        # A page's watch is a lease on the worker that holds the document, let go with the last watch.
        live.watch(ident)
        live.watch(ident)
        [seen] = record.alive()
        lease = seen.entry.folder / record.WATCH / "viewer-test.lease"
        self.assertTrue(lease.is_file() and seen.watched)
        live.unwatch(ident)
        self.assertTrue(lease.is_file(), "another page still watches it")
        live.unwatch(ident)
        self.assertFalse(lease.exists())

    def test_a_preview_is_built_by_the_live_worker_and_none_is_asked_once_it_is_gone(self) -> None:
        from cad._engine import api, record, workers
        from cad._engine.parameters import ParameterRefused
        from cad_server.engine.live import LiveModels, Previews

        ident, xbf = self.built()
        live = LiveModels(holder="viewer-test")
        kept = Kept()
        previews = Previews(kept, live)

        answer = previews.preview(ident, {"width": 30}, "page-1")
        shown = answer["preview"]
        self.assertEqual((answer["id"], shown["values"], shown["id"]), (ident, {"width": 30.0}, f"{ident}~preview-{shown['version']}"))
        self.assertEqual(list(kept.held), [shown["id"]])
        with tempfile.TemporaryDirectory() as folder:
            looked = Path(folder) / "look.xbf"
            looked.write_bytes(kept.held[shown["id"]])
            self.assertEqual(api.inspect(looked, query="summary", progress=False)["summary"]["bounds"]["size"],
                             [30.0, 20.0, 4.0])
        self.assertEqual(api.inspect(xbf, query="summary", progress=False)["summary"]["bounds"]["size"],
                         [10.0, 20.0, 4.0], "the document's own file is as its run wrote it")
        self.assertEqual(previews.preview(ident, {"width": 10}, "page-1"), {"id": ident, "preview": None})
        self.assertEqual(kept.held, {}, "the document's own values drop the page's previews")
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


class BuildsTest(WorkerCase):
    """A document's build as the viewer reads it from the record (``builds``), against a real worker."""

    def gated(self) -> tuple[Path, str, threading.Thread, list]:
        """A gated model's build started on a thread of its own, and awaited at its body."""
        from cad._engine import api
        from cad._engine.ids import file_id
        from cad_server.engine.live import builds

        script = self.script("gated", GATED)
        ident = file_id(script.parent / "gated.xbf")
        answers: list = []

        def run() -> None:
            try:
                answers.append(api.build_script(script, progress=False))
            except Exception as error:  # noqa: BLE001 - the test asserts what the build said
                answers.append(error)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 60)
        self.addCleanup((script.parent / "gate").touch)
        awaited(lambda: builds([ident])[ident]["state"] == "building", what="the build said under way")
        return script, ident, thread, answers

    def test_a_build_under_way_is_said_with_its_stage_and_is_idle_once_it_answered(self) -> None:
        from cad_server.engine.live import builds

        script, ident, thread, answers = self.gated()
        build = builds([ident, "elsewhere"])
        self.assertEqual(build["elsewhere"], {"id": "elsewhere", "state": "idle", "progress": None, "failure": None})
        frame = build[ident]["progress"]
        self.assertEqual((frame["kind"], frame["stage"]), ("build", "body"))
        self.assertTrue(frame["job"].endswith("gated.py::gated"), frame["job"])  # as the run's folder names it
        self.assertEqual(frame["outputs"], [str(script.parent / "gated.xbf")])
        (script.parent / "gate").touch()
        thread.join(60)
        self.assertTrue(answers[0].ok, answers)
        self.assertEqual(builds([ident])[ident]["state"], "idle")

        # A run that changes nothing says no build once it has answered.
        from cad._engine import api

        self.assertTrue(api.build_script(script, progress=False).ok)
        self.assertEqual(builds([ident])[ident], {"id": ident, "state": "idle", "progress": None, "failure": None})

    def test_a_worker_killed_under_a_build_leaves_no_build_said(self) -> None:
        from cad._engine import record
        from cad_server.engine.live import builds

        _script, ident, thread, answers = self.gated()
        [seen] = record.alive()
        pid = seen.entry.record()["pid"]
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        awaited(lambda: not alive(pid), what="the worker gone")
        self.assertEqual(builds([ident])[ident]["state"], "idle")
        thread.join(60)
        self.assertIsInstance(answers[0], Exception, "the run says its worker went")
        record.sweep()

    def test_a_failed_build_is_said_with_what_failed_until_one_succeeds(self) -> None:
        from cad._engine import api
        from cad._engine.ids import file_id
        from cad_server.engine.live import builds

        # A model whose first build fails: its document is said failed, with the model's error, its own to correct.
        script = self.script("plate", textwrap.dedent(RAISES))
        ident = file_id(script.parent / "plate.xbf")
        self.assertFalse(api.build_script(script, progress=False).ok)
        build = builds([ident])[ident]
        self.assertEqual(build["state"], "failed")
        failure = build["failure"]
        self.assertTrue(failure["model"].endswith("plate.py::plate"), failure["model"])
        self.assertIs(failure["reportable"], False)
        self.assertIn("ValueError: the plate is too thin", failure["error"])
        self.assertEqual((failure["progress"]["stage"], failure["progress"]["job"]), ("body", failure["model"]))

        script.write_text(textwrap.dedent(PLATE), encoding="utf-8")
        self.assertTrue(api.build_script(script, progress=False).ok)
        self.assertEqual(builds([ident])[ident]["state"], "idle", "a build that succeeds clears it")

        # A script that no longer loads fails every document it built, with no report of a model.
        script.write_text("import build123d as bd\n\ndef broken(:\n", encoding="utf-8")
        self.assertFalse(api.build_script(script, progress=False).ok)
        failure = builds([ident])[ident]["failure"]
        self.assertIn("SyntaxError", failure["error"])
        self.assertEqual(failure["progress"]["stage"], "load")

        # Nor does a script that defines no model, which its worker answers with no report at all.
        script.write_text("import build123d as bd\n", encoding="utf-8")
        with self.assertRaises(api.EngineError):
            api.build_script(script, progress=False)
        failure = builds([ident])[ident]["failure"]
        self.assertIn("defines no model", failure["error"])

        script.write_text(textwrap.dedent(PLATE), encoding="utf-8")
        self.assertTrue(api.build_script(script, progress=False).ok)
        self.assertEqual(builds([ident])[ident]["state"], "idle")


if __name__ == "__main__":
    unittest.main()
