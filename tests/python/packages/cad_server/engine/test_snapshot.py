"""`cad snapshot`: a document drawn into a PNG -- a file's in software in the command's process, a model's by OCCT
(`engine/render`) --, its timings
reported, and what an engine document's view does not offer refused by name before anything
renders, with OUT untouched; the document's own mesh exports drawn by OCCT too, read by their
readers (`engine/formats`, and `test_formats.py` for every kind), in this process and through the
daemon. A page on this machine may read a served document; a page from anywhere else may not.

A test that draws by OCCT makes an OpenGL context and is skipped, saying why, where none can be
made (`test_render.py` says where that is); a file's still in software and the refusals need none."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from cad.engine import build as engine_build
from cad.engine.render import context
from cad.engine.serve import Server
from cad.engine.snapshot import (SnapshotRefused, authored, parse_annotation, parse_camera, parse_display, parse_measurements, snapshot)
from tests.python.support import opengl
from tests.python.support.http_listener import listener
from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

MODEL = """
import build123d as bd
from cad.engine import paint, model


@model("XBF/stand.xbf")
def stand():
    plate = bd.Box(40, 20, 4) - bd.Cylinder(4, 10)
    plate = paint(plate, plate.faces().sort_by(bd.Axis.Z)[-1], "#ffa500")
    plate.label = "plate"
    peg = bd.Cylinder(3, 12)
    peg.label = "peg"
    return bd.Compound(children=[plate, bd.Pos(12, 0, 8) * peg, bd.Pos(-12, 0, 8) * peg], label="stand")


@model("XBF/peg.xbf")
def peg():
    return bd.Cylinder(3, 12)
"""


def gl() -> None:
    """Skip, saying why, where no OpenGL context can be made (on CI with a display, fail)."""
    opengl.require(context.available())


class SnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="engine-snapshot-")).resolve()
        script = cls.folder / "stand.py"
        script.write_text(textwrap.dedent(MODEL), encoding="utf-8")
        reports = engine_build.build(script, None, cwd=cls.folder)
        assert all(report["ok"] for report in reports), reports
        cls.document = cls.folder / "XBF/stand.xbf"
        cls.single = cls.folder / "XBF/peg.xbf"
        # One part at a time on this process's thread: the test asks for no pool.
        cls.mesh = os.environ.get("CAD_ENGINE_MESH")
        os.environ["CAD_ENGINE_MESH"] = "inline"

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.mesh is None:
            os.environ.pop("CAD_ENGINE_MESH", None)
        else:
            os.environ["CAD_ENGINE_MESH"] = cls.mesh
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_a_document_is_drawn_into_a_png_with_its_timings(self) -> None:
        from PIL import Image

        out = self.folder / "solid.png"
        report = snapshot(self.document, out, display=parse_display("solid", grid=False), camera=parse_camera("iso"),
                          size=(320, 240), daemon=False)
        self.assertEqual((report["width"], report["height"], report["camera"]), (320, 240, "iso"))
        self.assertEqual((report["parts"], report["instances"], report["unmeshed"], report["renderer"]),
                         (2, 3, {}, "software"))
        # Drawn in this process in software: the file read and meshed (or read back from the cache), then drawn.
        timings = report["timings"]
        read = ("readMs", "meshMs") if timings["cache"] == "made" else ()
        for stage in ("hashMs", *read, "holdMs", "sceneMs", "presentMs", "frameMs", "drawMs", "softwareMs", "renderMs",
                      "totalMs"):
            self.assertIsInstance(timings[stage], int, stage)
        with Image.open(out) as image:
            self.assertEqual(image.size, (320, 240))
            data = image.convert("RGB").tobytes()
        pixels = [tuple(data[at:at + 3]) for at in range(0, len(data), 3)]
        # Not a blank frame: the backdrop is one colour; the parts, their paint and edges are many.
        backdrop = max(set(pixels), key=pixels.count)
        drawn = [pixel for pixel in pixels if pixel != backdrop]
        self.assertGreater(len(drawn), len(pixels) // 10)
        self.assertGreater(len(set(drawn)), 50)
        # The painted top face is warm (the viewer's surface grades its orange): red well above blue.
        self.assertTrue(any(r - b > 60 for r, g, b in drawn))

    def test_preview_is_drawn_lit_in_its_studio_in_perspective(self) -> None:
        out = self.folder / "preview.png"
        report = snapshot(self.document, out, preview=True, size=(320, 240), daemon=False)
        self.assertEqual((report["preview"], report["projection"], report["renderer"]), (True, "perspective", "software"))
        self.drawn(out, (320, 240))

    def test_the_cli_prints_what_it_drew_and_its_timings(self) -> None:
        gl()
        out = self.folder / "wire.png"
        env = {**os.environ, "PYTHONPATH": str(SRC), "CAD_ENGINE_MESH": "inline"}
        done = subprocess.run([sys.executable, "-m", "cad_server.engine", "snapshot", str(self.document), str(out),
                               "--display", "wireframe", "--grid", "--width", "200", "--height", "160",
                               "--json"], env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual((report["displayMode"], report["width"], report["height"]), ("wireframe", 200, 160))
        self.assertGreater(report["timings"]["totalMs"], 0)
        self.assertEqual(out.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_what_a_document_does_not_offer_is_refused_by_name_and_keeps_the_earlier_picture(self) -> None:
        # A refused or failed run leaves the picture an earlier run wrote at OUT byte for byte,
        # and nothing beside it; an OUT that is no .png is refused, and kept.
        out = self.folder / "stale.png"

        def stale() -> Path:
            out.write_bytes(b"before")
            return out
        with self.assertRaisesRegex(SnapshotRefused, "exploded=2 is no amount"):
            parse_display("exploded=2", grid=False)
        with self.assertRaisesRegex(SnapshotRefused, "display.exploded has no spin"):
            parse_display('{"exploded": {"amount": 0.5, "spin": 1}}', grid=False)
        with self.assertRaisesRegex(SnapshotRefused, "'solid' is no display mode"):
            parse_display("wireframe,solid", grid=False)
        with self.assertRaisesRegex(SnapshotRefused, "lighting"):
            parse_display('{"lighting": {}}', grid=False)
        with self.assertRaisesRegex(SnapshotRefused, "sideways"):
            parse_display("sideways", grid=False)
        with self.assertRaisesRegex(SnapshotRefused, "underneath"):
            parse_camera("underneath")
        with self.assertRaisesRegex(SnapshotRefused, "projection belongs to display.camera: "
                                                     "--display '{\"camera\": {\"projection\": \"perspective\"}}'"):
            parse_camera('{"projection": "perspective"}')
        (self.folder / "out.jpg").write_bytes(b"a photo")
        with self.assertRaisesRegex(SnapshotRefused, r"\.png"):
            snapshot(self.document, self.folder / "out.jpg", daemon=False)
        self.assertEqual((self.folder / "out.jpg").read_bytes(), b"a photo")
        # Parts colours placed parts apart, and Explode moves them apart: a document of one is
        # refused before anything renders.
        for said, call in (
                ("parts .* places 1 part", lambda: snapshot(self.single, stale(), display={"mode": "parts"}, daemon=False)),
                ("exploded .* peg.xbf places 1 part", lambda: snapshot(
                    self.single, stale(), display=parse_display("exploded=0.5", grid=False), daemon=False)),
                ("--camera authored .* give --annotation", lambda: snapshot(self.document, stale(), camera="authored",
                                                                           daemon=False))):
            with self.assertRaisesRegex(SnapshotRefused, said):
                call()
            self.assertEqual(out.read_bytes(), b"before", said)
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        stale()
        done = subprocess.run([sys.executable, "-m", "cad_server.engine", "snapshot", str(self.single), str(out),
                               "--display", '{"exploded": {"enabled": true}}'],
                              env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 2)
        self.assertIn("display.exploded", done.stderr)
        self.assertEqual(out.read_bytes(), b"before")

    def test_a_clip_and_a_camera_object_take_what_the_viewer_takes_and_refuse_the_rest_by_name(self) -> None:
        """``display.clip`` and a camera object are the viewer's own vocabularies (``@cad/core``'s
        ``displaySettings.js`` and ``camera.js``): what the viewer writes is taken whole, and anything else
        is refused before anything renders, saying what is taken -- never a cut drawn where nobody asked
        (an unknown ``position``), a view other than the one named (an unknown preset), or Python's own
        words (``substring not found``, ``'list' object has no attribute 'strip'``)."""
        from cad.engine.snapshot import options

        viewer = {"enabled": True, "axis": "y", "at": 12.5, "invert": True, "partColors": False}
        self.assertEqual(parse_display(json.dumps({"clip": viewer}), grid=False)["clip"], viewer)
        camera = {"position": [80, -80, 60], "target": [0, 0, 0], "up": [0, 0, 1], "orthographicHalfHeight": 30, "zoom": 1}
        self.assertEqual(parse_camera(json.dumps(camera)), camera)  # a Quick Edit packet's view, as the viewer writes it
        self.assertEqual(parse_camera('{"preset": "45:30", "zoom": 1.5}'), {"preset": "45:30", "zoom": 1.5})
        for display, said in (('{"clip": {"axis": "Z"}}', "display.clip.axis is x, y or z, not 'Z'"),
                              ('{"clip": {"axis": "z", "position": 3}}',
                               "display.clip has no position; it takes at, axis, enabled, invert, partColors"),
                              ('{"clip": {"at": "3"}}', "display.clip.at is a number"),
                              ('{"clip": {"enabled": "yes"}}', "display.clip.enabled is true or false"),
                              ('{"clip": true}', "display.clip is {")):
            with self.subTest(display=display), self.assertRaises(SnapshotRefused) as refused:
                parse_display(display, grid=False)
            self.assertTrue(str(refused.exception).startswith(said), str(refused.exception))
        for given, said in (('{"preset": "isometric"}', "camera.preset 'isometric' is no preset (back, bottom, front, "
                                                         "iso, left, right, top) or azimuth:elevation pair"),
                            ('{"position": [1, 2], "target": [0, 0, 0]}', "camera.position is [x, y, z]"),
                            ('{"up": [0, 0, 0]}', "camera.up is [x, y, z], not all 0"),
                            ('{"zoom": 0}', "camera.zoom is a number above 0"),
                            ('{"azimuth": 45, "elevation": 30}', "camera has no azimuth, elevation; its keys are direction, "
                                                                 "name, orthographicHalfHeight, position, preset, target, "
                                                                 "up, zoom; an azimuth and an elevation, in degrees, are "
                                                                 "--camera 45:30")):
            with self.subTest(camera=given), self.assertRaises(SnapshotRefused) as refused:
                parse_camera(given)
            self.assertEqual(str(refused.exception), said)
        # A function's (or a tool's) display and camera are text or an object; anything else is refused as such.
        with self.assertRaisesRegex(SnapshotRefused, r'^--display is a mode \(solid, .*\) or the display object, not \["solid"\]$'):
            options(display=["solid"])
        with self.assertRaisesRegex(SnapshotRefused, r'^--camera is a preset .* or a camera object, not \["iso"\]$'):
            options(camera=["iso"])

    def test_a_camera_object_s_preset_is_the_view_it_names(self) -> None:
        # An azimuth:elevation preset in a camera object turns the camera as the string does (camera.js); it
        # once fell back to iso without a word.
        gl()
        pictures = {}
        for name, camera in (("pair", {"preset": "200:15"}), ("iso", {"preset": "iso"})):
            out = self.folder / f"preset-{name}.png"
            snapshot(self.document, out, camera=camera, size=(160, 120), daemon=False)
            pictures[name] = out.read_bytes()
        self.assertNotEqual(pictures["pair"], pictures["iso"])

    def test_what_a_model_does_not_offer_is_refused_by_the_model_s_own_name(self) -> None:
        # A refusal names the document by its own name: a function declared by its STEP alone, which writes no .xbf,
        # by its name; never by the stand-in made from OUT (they once said "review.xbf places 1 part").
        from cad.engine import api

        folder = Path(tempfile.mkdtemp(prefix="engine-named-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        script = folder / "plate.py"
        # Declared by its STEP alone: no .xbf.
        script.write_text("import build123d as bd\nfrom cad import step\n\n\n@step\ndef plate():\n"
                          "    return bd.Box(10, 10, 2)\n", encoding="utf-8")
        with self.assertRaises(SnapshotRefused) as refused:
            api.snapshot(_model(script, "plate"), folder / "review.png", display="parts", daemon=False)
        self.assertEqual(str(refused.exception), "display.mode parts colours each placed part apart; plate places 1 "
                                                 "part. Use solid.")
        self.assertFalse((folder / "review.png").exists())

    def test_a_snapshot_draws_a_whole_document_and_says_how_to_draw_a_part_alone(self) -> None:
        # A source naming something inside a document (a ref, as inspect takes one) is refused before anything
        # runs, saying what to give and how to draw one part; it once said "is neither a document nor a file".
        from cad.engine import api

        for source, said in (("0dc50a92-a21f-5895-a245-ebdeb5352f3b#bracket/face 7",
                              "a snapshot draws a whole document, so its source names no #bracket/face 7: give "
                              "0dc50a92-a21f-5895-a245-ebdeb5352f3b; --display '{\"isolated\": [\"bracket\"]}' draws "
                              "bracket alone"),
                             (f"{self.document}#plate", f"a snapshot draws a whole document, so its source names no "
                                                        f"#plate: give {self.document}; --display '{{\"isolated\": "
                                                        f"[\"plate\"]}}' draws plate alone")):
            with self.subTest(source=source), self.assertRaises(SnapshotRefused) as refused:
                api.snapshot(source, self.folder / "whole.png", daemon=False)
            self.assertEqual(str(refused.exception), said)
        self.assertFalse((self.folder / "whole.png").exists())

    def test_a_snapshot_says_its_stages_as_it_reaches_them_and_a_job_s_pictures_are_counted(self) -> None:
        from cad.engine import snapshot as drawing

        gl()
        folder = Path(tempfile.mkdtemp(prefix="engine-stages-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        out = folder / "stand.png"
        frames: list[dict] = []
        # One picture: the engine's progress event (``progress.py``) of kind ``snapshot``, a stage at a time.
        snapshot(self.document, out, size=(64, 48), daemon=False, progress=frames.append)
        self.assertEqual([(frame["kind"], frame["stage"], frame["job"], frame["detail"], frame["total"], frame["outputs"])
                          for frame in frames],
                         [("snapshot", "scene", "stand.xbf", "stand.xbf", None, [str(out)]),
                          ("snapshot", "draw", "stand.xbf", "", None, [str(out)]),
                          ("snapshot", "write", "stand.xbf", "stand.png", None, [str(out)])])
        # A job's pictures of one document: served and its scene made once, each picture drawn and
        # written counted of them all.
        frames.clear()
        still = drawing.Still({}, None, False, False, (64, 48), None, None, None)
        first, second = folder / "first.png", folder / "second.png"
        drawing.draw_pictures([(self.document, first, still), (self.document, second, still)], daemon=False,
                              progress=frames.append)
        self.assertEqual([(frame["stage"], frame["detail"], frame["done"], frame["total"]) for frame in frames],
                         [("scene", "stand.xbf", 0, None), ("draw", "", 0, 2), ("draw", "", 1, 2),
                          ("write", "first.png", 0, 2), ("write", "second.png", 1, 2)])
        self.assertEqual({frame["kind"] for frame in frames}, {"snapshot"})
        self.assertEqual(frames[0]["outputs"], [str(first), str(second)])

    def test_a_failed_render_keeps_every_earlier_picture_and_a_job_moves_its_pictures_in_together(self) -> None:
        from unittest import mock

        from cad.engine import snapshot as drawing
        from cad.engine.render import stills

        folder = Path(tempfile.mkdtemp(prefix="engine-kept-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        first, second = folder / "first.png", folder / "second.png"
        first.write_bytes(b"first, earlier")
        second.write_bytes(b"second, earlier")
        with mock.patch.object(stills, "draw_each", side_effect=RuntimeError("the render broke")), \
                self.assertRaisesRegex(RuntimeError, "the render broke"):
            snapshot(self.document, first, daemon=False)
        self.assertEqual(first.read_bytes(), b"first, earlier")
        still = drawing.Still({}, None, False, False, (8, 8), None, None, None)
        pictures = [(self.document, first, still), (self.document, second, still)]
        drawn = {"timings": {}}
        written = drawing._written

        def second_fails(document, out, data, report, started):
            if len(list(folder.glob(".*.tmp/*.png"))) == 1:  # the first picture is in its staging folder
                raise OSError("the disk is full")
            return written(document, out, data, report, started)

        with mock.patch.object(stills, "draw_each", return_value=[(b"new 1", dict(drawn)), (b"new 2", dict(drawn))]):
            with mock.patch.object(drawing, "_written", side_effect=second_fails), \
                    self.assertRaisesRegex(OSError, "disk is full"):
                drawing.draw_pictures(pictures, daemon=False)
            self.assertEqual((first.read_bytes(), second.read_bytes()), (b"first, earlier", b"second, earlier"))
            self.assertEqual(sorted(path.name for path in folder.iterdir()), ["first.png", "second.png"])
            done = drawing.draw_pictures(pictures, daemon=False)
        self.assertEqual((first.read_bytes(), second.read_bytes()), (b"new 1", b"new 2"))
        self.assertEqual([found["output"] for found in done], [str(first), str(second)])
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["first.png", "second.png"])

    def test_an_out_that_is_a_folder_is_given_the_source_s_stem_and_the_time(self) -> None:
        import re

        from cad.engine import api
        from cad.engine.snapshot import picture_path

        folder = Path(tempfile.mkdtemp(prefix="engine-out-folder-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        timed = r"_\d{8}T\d{6}Z\.png"
        self.assertRegex(picture_path(folder, self.document).name, rf"^stand{timed}$")  # a folder that is there
        fresh = picture_path(f"{folder / 'stills'}{os.sep}", self.document)  # a separator: a folder to be
        self.assertEqual(fresh.parent, folder / "stills")
        ident = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"
        self.assertRegex(picture_path(folder, ident).name, rf"^{ident}{timed}$")  # a document's id
        self.assertEqual(picture_path(folder / "named.png", self.document), folder / "named.png")
        # A packet's pictures share one time, told apart by their job and output where they have several.
        self.assertEqual(picture_path(folder, self.document, at="T", job=(1, 3), output=(0, 2)).name, "stand_j2_1_T.png")
        self.assertEqual(picture_path(folder, self.document, at="T", job=(0, 1), output=(0, 1)).name, "stand_T.png")
        (folder / "file.png").write_bytes(b"x")
        with self.assertRaisesRegex(SnapshotRefused, "names a folder"):
            picture_path(f"{folder / 'file.png'}{os.sep}", self.document)
        # The verb writes there, and says where.
        gl()
        drawn = api.snapshot(self.document, f"{folder / 'stills'}{os.sep}", width=160, height=120, daemon=False)
        self.assertEqual(drawn.path.parent, folder / "stills")
        self.assertRegex(drawn.path.name, rf"^stand{timed}$")
        self.assertEqual((Path(drawn.report["output"]), drawn.path.read_bytes()[:4]), (drawn.path, b"\x89PNG"))

    def test_a_failure_under_json_is_its_envelope_on_stdout(self) -> None:
        """Under --json a verb says its failure as ``{"ok": false, "error": ..., "reason": ...}`` on stdout, the
        result's channel; without it, its words on stderr: either way its class's status, 2 for a request
        refused before anything ran."""
        import contextlib
        import io

        from cad_server.engine import cli

        def run(call) -> tuple[int, str, str]:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = call()
            return status, out.getvalue(), err.getvalue()

        out = str(self.folder / "enveloped.png")
        for argv, said, status in ((["snapshot", str(self.folder / "missing.xbf"), out], "no document", 2),
                                   (["snapshot", str(self.document), out, "--display", "sideways"], "sideways", 2)):
            with self.subTest(argv=argv):
                code, printed, err = run(lambda: cli.main([*argv, "--json"]))
                found = json.loads(printed)
                self.assertEqual((code, set(found), found["ok"], found["reason"], err),
                                 (status, {"ok", "error", "reason"}, False, "invalid_argument", ""))
                self.assertIn(said, found["error"])
                code, printed, err = run(lambda: cli.main(argv))
                self.assertEqual((code, printed), (status, ""))
                self.assertIn(said, err)

    def test_explode_an_annotation_and_measurements_are_asked_for_by_flags_and_checked(self) -> None:
        self.assertEqual(parse_display("exploded=0.6", grid=False), {"exploded": {"enabled": True, "amount": 0.6}})
        self.assertEqual(parse_display("hidden-line,exploded", grid=True),
                         {"mode": "hidden-line", "exploded": {"enabled": True, "amount": 0.5}, "grid": True})
        self.assertEqual(parse_display('{"exploded": {"enabled": true}}', grid=False)["exploded"]["amount"], 0.5)
        mark = {"id": "m1", "kind": "stroke", "part": "i0", "points": [-10, 0, 2, 10, 0, 2], "color": "#ff00ff", "width": 4,
                "view": "view 1"}
        annotation = {"units": "mm", "parts": {}, "marks": [mark]}
        for broken, said in (({"marks": {}}, "units, parts and marks"), ({"marks": [], "colour": 1}, "has no colour"),
                             ({"marks": [{**mark, "kind": "blob"}]}, r"marks\[0\].kind"),
                             ({"marks": [{**mark, "points": [0, 0]}]}, "triples"),
                             ({"marks": [{**mark, "view": 1}]}, "label of the view")):
            with self.assertRaisesRegex(SnapshotRefused, said):
                parse_annotation(json.dumps(broken))
        with self.assertRaisesRegex(SnapshotRefused, "no such file"):
            parse_annotation(str(self.folder / "missing.json"))
        line = {"start": [-20, -10, 2], "end": [20, -10, 2], "label": "40.0 mm", "color": "#0000ff"}
        self.assertEqual(parse_measurements(json.dumps(line)), [line], "one, as a chip copies it")
        with self.assertRaisesRegex(SnapshotRefused, r"\.start is \[x, y, z\]"):
            parse_measurements(json.dumps([{**line, "start": [0, 0]}]))

    def test_the_authored_view_is_read_from_the_quick_edit_packet(self) -> None:
        """A mark names its view by label; the view -- camera, size, projection -- is a job of the
        Quick Edit packet, given as --annotation or saved beside the annotation file. None, or no view:
        refused by name."""
        folder = Path(tempfile.mkdtemp(prefix="engine-authored-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        camera = {"position": [80, -60, 50], "target": [0, 0, 4], "up": [0, 0, 1], "orthographicHalfHeight": 25}
        mark = {"id": "m1", "kind": "stroke", "part": "i0", "points": [-10, 0, 2, 10, 0, 2], "color": "#ff00ff",
                "width": 4, "view": "view 1"}
        annotation = {"units": "mm", "parts": {}, "marks": [mark]}
        packet = {"input": str(self.document), "annotation": annotation, "jobs": [
            {"camera": camera, "display": {"mode": "solid", "camera": {"projection": "orthographic"}},
             "output": {"padding": 0, "tightFrame": False},
             "outputs": [{"path": str(folder / "stand-1-view-1.png"), "label": "view 1", "width": 240, "height": 180}]}]}
        (folder / "stand-1.snapshot.json").write_text(json.dumps(packet), encoding="utf-8")
        file = folder / "stand-2.annotation.json"
        file.write_text(json.dumps(annotation), encoding="utf-8")
        self.assertEqual(parse_camera("authored"), "authored")
        self.assertEqual(parse_annotation(str(folder / "stand-1.snapshot.json")), annotation, "a packet's annotation")
        for source in (str(file), str(folder / "stand-1.snapshot.json"), packet):
            found, exact, view = authored("authored", annotation, source, self.document)
            self.assertEqual((found, exact, view.size, view.lens), (camera, True, (240, 180), {"projection": "orthographic"}))
        self.assertEqual(authored("iso", annotation, str(file), self.document)[:2], ("iso", False))
        with self.assertRaisesRegex(SnapshotRefused, "name no view"):
            authored("authored", {"marks": [{**mark, "view": None}]}, str(file), self.document)
        with self.assertRaisesRegex(SnapshotRefused, "give --annotation"):
            authored("authored", None, None, self.document)
        # A packet beside the file that draws another document, or no packet: refused, naming what it lacks.
        with self.assertRaisesRegex(SnapshotRefused, "no Quick Edit packet beside stand-2.annotation.json holds "
                                                     "that view of peg.xbf"):
            authored("authored", annotation, str(file), self.single)
        with self.assertRaisesRegex(SnapshotRefused, "'view 2'"):
            authored("authored", {"marks": [{**mark, "view": "view 2"}]}, str(file), self.document)
        # The verb draws from it: the view's size unless one is asked, over the exploded parts, ink and dimension on.
        gl()
        out = folder / "annotated.png"
        report = snapshot(self.document, out, display=parse_display("exploded=0.6", grid=False), camera="authored",
                          daemon=False, annotation=annotation, annotation_source=str(file),
                          measurements=[{"start": [-20, -10, 2], "end": [20, -10, 2], "label": "40.0 mm",
                                         "color": "#0000ff"}])
        self.assertEqual((report["exploded"], report["width"], report["height"]), (0.6, 240, 180))
        self.drawn(out, (240, 180))

    def packet(self, folder: Path) -> tuple[dict, dict]:
        """A Quick Edit packet of two views, as the viewer writes one, and the first view's camera: the
        view the ink was drawn in (a peg hidden), and a top view written twice -- into a folder, and
        from the front -- on nothing, padded wide and supersampled."""
        camera = {"position": [80, -60, 50], "target": [0, 0, 4], "up": [0, 0, 1], "orthographicHalfHeight": 25}
        mark = {"id": "m1", "kind": "stroke", "part": "i0", "points": [-10, 0, 2, 10, 0, 2], "color": "#ff00ff",
                "width": 4, "view": "view 1"}
        packet = {"input": str(self.document), "annotation": {"units": "mm", "parts": {}, "marks": [mark]},
                  "measurements": [{"start": [-20, -10, 2], "end": [20, -10, 2], "label": "40.0 mm", "color": "#0000ff"}],
                  "hidden": ["peg.1"], "jobs": [
                      {"camera": camera, "display": {"mode": "solid", "camera": {"projection": "orthographic"},
                                                     "hidden": ["peg.1"]},
                       "output": {"padding": 0, "tightFrame": False},
                       "outputs": [{"path": str(folder / "view-1.png"), "label": "view 1", "width": 240, "height": 180}]},
                      {"camera": "top", "display": {"mode": "xray"},
                       "output": {"padding": 0.15, "transparent": True, "renderScale": 2},
                       "outputs": [{"path": f"{folder / 'tops'}{os.sep}", "width": 200, "height": 150},
                                   {"path": str(folder / "front.png"), "camera": "front", "width": 160, "height": 120}]}]}
        return packet, camera

    def test_a_job_replays_each_view_of_a_packet_into_every_output_it_names(self) -> None:
        """``--job``: each view drawn as the snapshot draws it (the first, exactly as ``--annotation PACKET
        --camera authored`` with its display draws it), the packet's ink and dimensions over each, every output
        written at its job's settings: on nothing (its backdrop's colour matted out), supersampled to its size."""
        import numpy as np
        from PIL import Image

        from cad_server.engine import cli

        gl()
        folder = Path(tempfile.mkdtemp(prefix="engine-job-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        packet, _camera = self.packet(folder)
        # As a message carries it, on standard input, with an output that names no path: written into --out.
        first = packet["jobs"][0]
        sent = {**packet, "jobs": [{**first, "outputs": [*first["outputs"], {"label": "view 1", "width": 120,
                                                                            "height": 90}]}, *packet["jobs"][1:]]}
        done = subprocess.run([sys.executable, "-m", "cad_server.engine", "snapshot", "--job", "-", "--out",
                               str(folder / "named")], input=json.dumps(sent),
                              env={**os.environ, "PYTHONPATH": str(SRC), "CAD_ENGINE_MESH": "inline"},
                              capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr)
        [top] = (folder / "tops").iterdir()
        self.assertRegex(top.name, r"^stand_j2_1_\d{8}T\d{6}Z\.png$")
        self.assertEqual([line.split(" (")[0] for line in done.stdout.splitlines()],
                         [f"wrote {found}" for found in (folder / "view-1.png", folder / "named" / "stand-view-1.png",
                                                         top, folder / "front.png")])

        def rgba(found: Path) -> np.ndarray:
            with Image.open(found) as image:
                return np.asarray(image.convert("RGBA")).astype(int)

        # The view the ink was drawn in: the snapshot's own picture of it, its peg left out.
        alone = folder / "alone.png"
        snapshot(self.document, alone, display=parse_display(json.dumps(packet["jobs"][0]["display"]), grid=False),
                 camera="authored", daemon=False, annotation=packet["annotation"], annotation_source=packet,
                 measurements=packet["measurements"])
        self.assertLess(np.abs(rgba(folder / "view-1.png") - rgba(alone)).max(), 3)
        everything = folder / "everything.png"
        snapshot(self.document, everything, display={"mode": "solid", "camera": {"projection": "orthographic"}},
                 camera="authored", daemon=False, annotation=packet["annotation"], annotation_source=packet)
        self.assertGreater(np.abs(rgba(folder / "view-1.png") - rgba(everything)).max(), 60, "the hidden peg is drawn")
        # On nothing, at its size: what is not the model is clear, and over the look's backdrop it is the
        # picture drawn on that backdrop.
        for found, size in ((top, (200, 150)), (folder / "front.png", (160, 120))):
            picture = rgba(found)
            self.assertEqual((picture.shape[1], picture.shape[0]), size)
            self.assertEqual((picture[0, 0, 3], picture[..., 3].max() > 200), (0, True), found.name)
        opaque = folder / "opaque.json"
        job = {**packet["jobs"][1], "output": {"padding": 0.15, "renderScale": 2},
               "outputs": [{"path": str(folder / "opaque.png"), "width": 200, "height": 150}]}
        opaque.write_text(json.dumps({"input": str(self.document), "jobs": [job]}), encoding="utf-8")
        self.assertEqual(cli.main(["snapshot", "--job", str(opaque), "--json"]), 0)
        drawn, clear = rgba(folder / "opaque.png")[..., :3], rgba(top)

        def linear(srgb: np.ndarray) -> np.ndarray:
            srgb = srgb / 255
            return np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)

        alpha = clear[..., 3:] / 255  # laid over the backdrop in linear light, as OCCT lays its X-ray faces
        over = linear(clear[..., :3]) * alpha + linear(drawn[0, 0]) * (1 - alpha)
        over = np.where(over <= 0.0031308, over * 12.92, 1.055 * over ** (1 / 2.4) - 0.055) * 255
        self.assertLess(np.abs(over - drawn).mean(), 1.0)
        # Padded wide, the model is drawn smaller than with no padding.
        tight = folder / "tight.json"
        tight.write_text(json.dumps({"input": str(self.document), "jobs": [{**job, "output": {"padding": 0}, "outputs": [
            {"path": str(folder / "tight.png"), "width": 200, "height": 150}]}]}), encoding="utf-8")
        self.assertEqual(cli.main(["snapshot", "--job", str(tight)]), 0)

        def reach(found: Path) -> int:
            picture = rgba(found)[..., :3]
            drawn_x = np.nonzero((np.abs(picture - picture[0, 0]).sum(-1) > 30).any(0))[0]
            return int(drawn_x.max() - drawn_x.min())
        self.assertLess(reach(folder / "opaque.png"), reach(folder / "tight.png") * 0.85)

    def test_a_job_is_checked_before_anything_renders(self) -> None:
        from cad_server.engine import cli
        from cad.engine.snapshot import job_pictures

        folder = Path(tempfile.mkdtemp(prefix="engine-job-refused-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        packet, _camera = self.packet(folder)
        pictures = job_pictures(packet)
        self.assertEqual([(out.name, still.exact, still.padding, still.tight, still.transparent, still.scale, still.size)
                          for _document, out, still in pictures][::2],
                         [("view-1.png", True, 0.0, False, False, 1.0, (240, 180)),
                          ("front.png", False, 0.15, True, True, 2.0, (160, 120))])
        self.assertEqual(pictures[0][2].display["hidden"], ["peg.1"])
        walking = job_pictures({**packet, "jobs": [{**packet["jobs"][0], "jointValues": "walk@0.6"}]})
        self.assertEqual(walking[0][2].pose, "walk@0.6", "a sequence at a time, the document's to answer when drawn")
        studio = job_pictures({**packet, "jobs": [{**packet["jobs"][0], "preview": True}]})
        self.assertEqual([still.preview for _document, _out, still in [*studio, *job_pictures(packet, preview=True),
                                                                       *pictures]],
                         [True] * 4 + [False] * 3, "a job's own Preview, the flag's over every job, else none")
        self.assertTrue(cli.parser_for("snapshot").parse_args([str(self.document), "out.png", "--preview"]).preview)
        coloured = job_pictures({**packet, "jobs": [{**packet["jobs"][0], "output": {"background": "#202830"}}]})
        self.assertEqual([still.background for _document, _out, still in [*coloured, *pictures]],
                         ["#202830", None, None, None])
        self.assertEqual([still.annotation for _document, _out, still in pictures], [packet["annotation"]] * 3,
                         "the packet's ink, over every view")
        # The flags override every job: SRC drawn in place of the input, and the size of every output.
        sized = job_pictures(packet, self.single, width=64, height=48)
        self.assertEqual({(document, still.size) for document, _out, still in sized}, {(self.single, (64, 48))})
        stale = folder / "view-1.png"
        stale.write_bytes(b"an earlier run's")
        job = packet["jobs"][1]
        for broken, said in (
                ({**packet, "colour": 1}, "--job has no colour"),
                ({**packet, "jobs": [{**job, "mode": "list"}]}, r"jobs\[0\] has no mode"),
                ({**packet, "jobs": [{**job, "output": {"padding": 0.5}}]}, r"padding is a number from 0 to 0.15"),
                ({**packet, "jobs": [{**job, "output": {"renderScale": 4}}]}, r"renderScale is a number from 1 to 3"),
                ({**packet, "jobs": [{**job, "output": {"viewLabels": True}}]}, "output has no viewLabels"),
                ({**packet, "jobs": [{**job, "output": {"background": "grey"}}]}, "background is a colour as #rrggbb"),
                ({**packet, "jobs": [{**job, "motion": {"name": "walk", "at": 0.6}}]}, r"jobs\[0\] has no motion"),
                ({**packet, "jobs": [{**job, "preview": "studio"}]}, r"jobs\[0\].preview is true or false"),
                ({**packet, "jobs": [{**job, "output": {"background": "#202830", "transparent": True}}]},
                 "background and transparent: a picture stands on a colour or on nothing"),
                ({**packet, "jobs": [{**job, "outputs": []}]}, "lists the pictures it writes"),
                ({**packet, "jobs": [{**job, "outputs": [{"path": str(folder / "a.jpg")}]}]}, r"a\.jpg is not one"),
                ({**packet, "jobs": [job, job]}, "writes .*front.png twice"),
                ({**packet, "input": str(folder / "gone.xbf")}, "no document"),
                ({"jobs": [job]}, "names no input"),
                ({**packet, "jobs": [{**job, "selection": {"pick": []}}]}, r"selection is \{hide, focus\}")):
            with self.subTest(said=said), self.assertRaisesRegex(SnapshotRefused, said):
                job_pictures(broken)
        self.assertEqual(stale.read_bytes(), b"an earlier run's", "a refused job writes nothing, and takes nothing away")
        # A document's id is drawn in place of the job's input, as the engine holds it; a script never is.
        ident = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"
        self.assertEqual(str(job_pictures(packet, ident)[0][0]), ident)
        for script in (self.folder / "stand.py", f"{self.folder / 'stand.py'}::stand"):
            with self.subTest(script=str(script)), self.assertRaisesRegex(SnapshotRefused, "is neither a document"):
                job_pictures(packet, script)
        import contextlib
        import io

        from unittest import mock

        path = folder / "packet.json"
        path.write_text(json.dumps(packet), encoding="utf-8")
        ink = {"marks": [{"kind": "stroke", "points": [0, 0, 0, 1, 1, 1], "color": "#ff2d55", "touches": [7]}]}
        # Each refused by name, the JSON a flag reads on standard input (-) read first: one flag's, and once.
        for argv, given, said, reason in (
                (["--job", str(path), str(self.document), str(folder / "out.png")], "", "takes no OUT", "usage"),
                ([str(self.document)], "", "required: SRC, OUT.png", "usage"),
                ([str(self.document), str(folder / "out.png"), "--out", str(folder)], "", "--out names the folder",
                 "usage"),
                (["--job", "-"], json.dumps({**packet, "colour": 1}), "--job has no colour", "invalid_argument"),
                (["--job", "-"], "", "standard input holds no JSON: it is empty", "invalid_argument"),
                ([str(self.document), str(folder / "out.png"), "--annotation", "-"], json.dumps(ink),
                 r"marks[0].touches lists what it was drawn over", "invalid_argument"),
                (["--job", "-", "--annotation", "-"], "{}", "standard input is read once", "usage")):
            with self.subTest(argv=argv):
                printed = io.StringIO()
                with contextlib.redirect_stdout(printed), mock.patch("sys.stdin", io.StringIO(given)):
                    self.assertEqual(cli.main(["snapshot", *argv, "--json"]), 2)  # the command line's, as without --json
                found = json.loads(printed.getvalue())
                self.assertEqual(found["reason"], reason)
                self.assertIn(said, found["error"])
        self.assertEqual(stale.read_bytes(), b"an earlier run's")
        # Windows PowerShell 5.1 takes the double quotes out of every argument it passes a program, and cuts the rest at
        # its spaces: such a packet is refused in one line, before anything is read, saying to pipe it in instead. Piped,
        # the page's packet is ASCII alone (every other character its \u escape, as Windows PowerShell 5.1 pipes ASCII by
        # default), and reads whole.
        for argv in (["--job", "{input:a.xbf,jobs:[{camera:iso,outputs:[{label:view", "1}]}]}"],
                     [str(self.document), str(folder / "out.png"), "--annotation={units:mm,marks:[]}"]):
            with self.subTest(argv=argv):
                printed = io.StringIO()
                with contextlib.redirect_stdout(printed), self.assertRaises(SystemExit) as exited:
                    cli.main(["snapshot", *argv, "--json"])
                found = json.loads(printed.getvalue())
                flag = "--job" if argv[0] == "--job" else "--annotation"
                self.assertEqual((exited.exception.code, found["reason"]), (2, "invalid_argument"))
                self.assertEqual(found["error"], f"{flag} got JSON with its double quotes taken out: Windows PowerShell "
                                                 "5.1 removes them from a program's arguments. Pipe the packet in instead: "
                                                 "'<packet>' | python -m cad_server.engine snapshot"
                                                 f"{'' if flag == '--job' else ' SRC OUT.png'} {flag} -")
        done = subprocess.run([sys.executable, "-m", "cad_server.cli", "snapshot", "--job", "{input:x}"],
                              env={**os.environ, "PYTHONPATH": str(SRC)}, capture_output=True, text=True, timeout=120)
        self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1), done.stderr)
        self.assertIn("Pipe the packet in instead: '<packet>' | cad snapshot --job -", done.stderr)
        named = {**packet, "jobs": [{**packet["jobs"][0], "outputs": [{"label": "vue \u00e9 \u4e2d", "colour": 1}]}]}
        text = json.dumps(named, separators=(",", ":"))  # ensure_ascii: as the page writes it
        self.assertEqual(text.encode("ascii").decode("ascii"), text)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), mock.patch("sys.stdin", io.StringIO(text)):
            self.assertEqual(cli.main(["snapshot", "--job", "-", "--json"]), 2)
        self.assertIn("has no colour", json.loads(printed.getvalue())["error"])

    def test_a_packet_as_a_message_carries_it_is_read_and_its_unnamed_outputs_named(self) -> None:
        """A packet as a Quick Edit's message carries it: its outputs name no path, each written into the folder given
        (--out; the current folder by default) as <its input's stem>-<its label>.png, -2 after a name another output
        has, view-<n> for the n-th job's with no label; its marks shortened -- no id, opacity, closed or triangles, an
        area's points its outline alone, what each was drawn over its refs -- and an earlier packet's whole ones, with
        their output paths, read alike."""
        from cad.engine.snapshot import job_pictures

        folder = Path(tempfile.mkdtemp(prefix="engine-named-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        camera = {"position": [80, -60, 50], "target": [0, 0, 4], "up": [0, 0, 1], "orthographicHalfHeight": 25}
        outline = [-15, -8, 2, 15, -8, 2, 15, 8, 2, -15, 8, 2]
        short = {"units": "mm", "marks": [
            {"kind": "stroke", "points": [-10, 0, 2, 10, 0, 2], "color": "#ff2d55", "width": 3, "widths": [1, 0.5],
             "view": "view 1", "touches": ["plate/face 1", "peg.1"]},
            {"kind": "area", "points": outline, "color": "#ff2d55", "opacity": 0.5, "view": "view 1"}]}
        packet = {"input": str(self.document), "annotation": short, "jobs": [
            {"camera": camera, "output": {"padding": 0, "tightFrame": False},
             "outputs": [{"label": "view 1", "width": 240, "height": 180}]},
            {"camera": "iso", "outputs": [{"label": "View 1"}, {}]}]}
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder)
        for given, into in ((None, folder), (folder / "pictures", folder / "pictures")):
            pictures = job_pictures(packet, folder=given)
            self.assertEqual([out for _document, out, _still in pictures],
                             [into / "stand-view-1.png", into / "stand-view-1-2.png", into / "stand-view-2.png"])
            self.assertEqual({str(document) for document, _out, _still in pictures}, {str(self.document)})
            self.assertEqual([still.annotation for _document, _out, still in pictures], [short] * 3)
        self.assertEqual(pictures[0][2].size, (240, 180))
        # A packet of before: each mark whole, the parts it touched as objects, each output at its own path.
        whole = {"units": "mm", "parts": {}, "marks": [
            {**short["marks"][0], "id": "m1", "opacity": 1, "closed": False,
             "touches": [{"part": "i0", "ref": f"{self.document}#plate/face 1"}, {"part": "i1"}]},
            {**short["marks"][1], "id": "m2", "points": [*outline, 0, 0, 2], "outline": 4,
             "triangles": [0, 1, 4, 1, 2, 4, 2, 3, 4, 3, 0, 4]}]}
        earlier = {**packet, "annotation": whole, "jobs": [{**packet["jobs"][0], "outputs": [
            {"path": str(folder / "old" / "stand-1-view-1.png"), "label": "view 1"}]}]}
        [(_document, out, still)] = job_pictures(earlier, folder=folder / "pictures")
        self.assertEqual((out, still.annotation), (folder / "old" / "stand-1-view-1.png", whole))
        (folder / "a file").write_text("", encoding="utf-8")
        for broken, said in (({**packet, "jobs": [{**packet["jobs"][1], "outputs": [{"label": 1}]}]}, "label is the view's"),
                             ({**packet, "annotation": {"marks": [{**short["marks"][1], "outline": 9}]}},
                              "outline counts the points of an area's outline: 1 to its 4"),
                             ({**packet, "annotation": {"marks": [{**short["marks"][0], "opacity": 2}]}},
                              "opacity is a number from 0 to 1")):
            with self.subTest(said=said), self.assertRaisesRegex(SnapshotRefused, said):
                job_pictures(broken)
        with self.assertRaisesRegex(SnapshotRefused, "is a file: it names the folder"):
            job_pictures(packet, folder=folder / "a file")

    def test_a_shortened_mark_draws_as_the_whole_one(self) -> None:
        """The marks a packet carries shortened -- no id, no opacity of 1 or closed of false, no triangles, an area's
        points its outline alone, its touches refs -- draw the picture their whole marks draw, pixel for pixel."""
        import numpy as np
        from PIL import Image

        gl()
        folder = Path(tempfile.mkdtemp(prefix="engine-short-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        camera = {"position": [80, -60, 50], "target": [0, 0, 4], "up": [0, 0, 1], "orthographicHalfHeight": 25}
        stroke = {"kind": "stroke", "points": [-10, 0, 2, 0, 6, 2, 10, 0, 2], "color": "#ff00ff", "width": 4,
                  "widths": [1, 0.5, 1], "view": "view 1"}
        area = {"kind": "area", "color": "#00aaff", "view": "view 1"}
        outline = [-15, -8, 2, 15, -8, 2, 15, 8, 2, -15, 8, 2]
        whole = {"units": "mm", "parts": {}, "marks": [
            {**stroke, "id": "m1", "opacity": 1, "closed": False, "touches": [{"part": "i0", "ref": "plate/face 1"}]},
            {**area, "id": "m2", "points": [*outline, 0, 0, 2], "outline": 4, "opacity": 1,
             "triangles": [0, 1, 4, 1, 2, 4, 2, 3, 4, 3, 0, 4]}]}
        short = {"units": "mm", "marks": [{**stroke, "touches": ["plate/face 1"]}, {**area, "points": outline}]}
        drawn = []
        for name, ink in (("whole", whole), ("short", short)):
            out = folder / f"{name}.png"
            snapshot(self.document, out, camera=camera, size=(240, 180), daemon=False, annotation=parse_annotation(ink))
            with Image.open(out) as image:
                drawn.append(np.asarray(image.convert("RGBA")).astype(int))
        self.assertEqual(int(np.abs(drawn[0] - drawn[1]).max()), 0)
        self.drawn(folder / "short.png", (240, 180))

    def drawn(self, path: Path, size: tuple[int, int]) -> None:
        """A picture of something: the size asked, and more than a backdrop."""
        from PIL import Image

        with Image.open(path) as image:
            self.assertEqual(image.size, size)
            data = image.convert("RGB").tobytes()
        pixels = [tuple(data[at:at + 3]) for at in range(0, len(data), 3)]
        backdrop = max(set(pixels), key=pixels.count)
        self.assertGreater(len([pixel for pixel in pixels if pixel != backdrop]), len(pixels) // 20)

    def test_a_mesh_file_is_drawn_by_occt_as_its_document_is(self) -> None:
        """The document's GLB, STL and 3MF, read by their readers and drawn by OCCT, frame as the
        document does through a worker's export source: the same parts where the document has
        them (the STL one part of all)."""
        from cad.engine import worker
        from cad.engine.export import translate

        gl()
        for suffix, parts in ((".glb", 2), (".stl", 1), (".3mf", 2)):
            mesh = self.folder / f"stand{suffix}"
            translate(self.document, None, mesh)
            out = self.folder / f"mesh-{suffix[1:]}.png"
            report = worker._export({"source": {"path": str(mesh)}, "destinations": [],
                                     "draw": {"out": str(out), "camera": "iso", "width": 240, "height": 180}},
                                    lambda _text: None)["drawn"]
            self.assertEqual((report["width"], report["height"], report["renderer"], report["kind"]),
                             (240, 180, "occt", suffix[1:]), suffix)
            self.assertEqual((report["parts"], report["instances"]), (parts, 3 if parts > 1 else 1), suffix)
            self.drawn(out, (240, 180))
        with self.assertRaisesRegex(SnapshotRefused, "is a mesh and has none"):
            snapshot(self.folder / "stand.glb", self.folder / "posed.png", pose="raised", daemon=False)

    def test_a_model_is_drawn_from_its_worker_and_the_picture_is_the_snapshot_s_one_file(self) -> None:
        from cad.engine import api

        gl()
        folder = Path(tempfile.mkdtemp(prefix="engine-drawn-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        script = folder / "stand.py"
        # No .xbf declared: the picture is drawn from the document the worker holds. The build writes what the
        # model declares (law 10), its GLB; the snapshot, no file but the picture.
        script.write_text(textwrap.dedent(MODEL).replace("@model(\"XBF/stand.xbf\")\ndef stand", "@glb(\"stand.glb\")\ndef stand")
                          .replace("import paint, model", "import glb, paint, model"), encoding="utf-8")
        drawn = api.snapshot(_model(script, "stand"), folder / "stand.png", display="xray", camera="iso", width=200,
                             height=150, daemon=False)
        self.assertEqual((drawn.width, drawn.height), (200, 150))
        self.drawn(folder / "stand.png", (200, 150))
        # The importing program's own bytecode of stand.py (``_model``: Python's import) is not cadgen's.
        self.assertEqual(sorted(path.name for path in folder.rglob("*") if path.is_file() and "__pycache__" not in path.parts),
                         ["stand.glb", "stand.png", "stand.py"])

    def test_a_model_taken_from_its_file_is_drawn_from_that_file(self) -> None:
        from cad.engine import api
        from cad.engine.kernel import memo

        gl()
        folder = Path(tempfile.mkdtemp(prefix="engine-taken-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        script = folder / "stand.py"
        script.write_text(textwrap.dedent(MODEL), encoding="utf-8")
        self.assertTrue(engine_build.build(script, ["stand"], cwd=folder)[-1]["ok"])
        xbf = folder / "XBF" / "stand.xbf"
        written = xbf.stat().st_mtime_ns
        # A fresh process: nothing held, so the build takes the model's xbf whole from its file.
        for held in (engine_build._WRITTEN, engine_build._PARTS, engine_build._BUILT):
            held.clear()
        memo.clear()
        self.addCleanup(memo.clear)
        drawn = api.snapshot(_model(script, "stand"), folder / "stand.png", camera="iso", width=200, height=150,
                             daemon=False)
        self.assertEqual((drawn.width, drawn.height), (200, 150))
        self.drawn(folder / "stand.png", (200, 150))
        self.assertEqual(xbf.stat().st_mtime_ns, written, "taken, not written again")


def _model(script: Path, name: str):
    """The ``Model`` a script defines, as the program importing it has it (Python's own import)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(f"{script.stem}_{name}_model", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, name)


class AccessTest(unittest.TestCase):
    """The engine's own routes name no reader of another origin: no page reads them (the engine's own clients read
    them through the door), and no origin, a page on this machine's included, is named as a reader."""

    def test_no_page_of_another_origin_is_named_a_reader(self) -> None:
        server = Server(mesh_mode="inline", http_factory=listener)
        server.start()
        self.addCleanup(server.stop)
        path = "/api/doc/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"  # a document read: of none held, its 404 as any answer
        for origin in ("http://127.0.0.1:3245", "http://localhost:5173", "https://example.com", "null"):
            with self.subTest(origin=origin):
                request = urllib.request.Request(f"{server.url}{path}", headers={"Origin": origin})
                with self.assertRaises(urllib.error.HTTPError) as answered:
                    urllib.request.urlopen(request, timeout=60)
                with answered.exception as answer:
                    self.assertEqual(answer.status, 404)
                    self.assertEqual([name for name in answer.headers if name.lower().startswith("access-control-")], [])


if __name__ == "__main__":
    unittest.main()
