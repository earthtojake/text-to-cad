"""cad's stills as a document held and drawn (`engine/render/service.py`'s `Held`, by the software renderer):
the authored camera, the modes' rules, refusals, Preview's studio, and a new version that keeps what it shares
with the last. The golden pictures of the material fixture (`render_golden/*.png`, which `ROWS` names) are
`test_render_software.py`'s, as is Clip's cap; each material reaching a face's draw is
`test_render_material_transport.py`'s.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from cad._engine.snapshot import SnapshotRefused, Still, parse_display
from tests.python.support.render_stills import BENCH, SIZE, build, drawn, mismatch, pixels, served, shapes


# Ink on the plate (instance 1, in its own frame: its top face is z 2) and a dimension along its front.
ANNOTATION = {"units": "mm", "parts": {}, "marks": [
    {"id": "m1", "kind": "stroke", "part": "i1", "color": "#ff00ff", "width": 6,
     "points": [-15, -10, 2.05, -5, -1, 2.05, 5, 5, 2.05, 15, 8, 2.05]}]}
MEASUREMENTS = [{"start": [30, -15, -8], "end": [70, -15, -8], "label": "40.0 mm", "color": "#0000ff"}]

ROWS = {
    "solid": {"display": {"mode": "solid"}},
    "shaded": {"display": {"mode": "shaded"}},
    "parts": {"display": {"mode": "parts"}},
    "xray": {"display": {"mode": "xray"}},
    "hidden-line": {"display": {"mode": "hidden-line"}},
    "wireframe": {"display": {"mode": "wireframe"}},
    "exploded": {"display": parse_display("exploded=0.6", grid=False)},
    "clip": {"display": {"mode": "solid", "clip": {"enabled": True, "axis": "x"}}},
    "pose": {"display": {"mode": "solid"}, "pose": "open"},
    "annotation": {"display": {"mode": "solid"}, "annotation": ANNOTATION, "measurements": MEASUREMENTS},
}


class StillTest(unittest.TestCase):
    def test_a_still_travels_as_json(self) -> None:
        still = Still({"mode": "xray"}, {"position": [1, 2, 3], "target": [0, 0, 0], "up": [0, 0, 1],
                                         "orthographicHalfHeight": 4}, True, False, (320, 240), {"hinge": 10},
                      ANNOTATION, MEASUREMENTS)
        self.assertEqual(Still.from_json(json.loads(json.dumps(still.as_json()))), still)


class HeldTest(unittest.TestCase):
    """A document held by a renderer and drawn: the golden pictures, the authored camera, refusals,
    and a new version that keeps what it shares with the last."""

    @classmethod
    def setUpClass(cls) -> None:
        from cad._engine.render.service import Held

        cls.folder = Path(tempfile.mkdtemp(prefix="engine-render-")).resolve()
        cls.document = build(cls.folder, BENCH, "bench")
        cls.structure, cls.buffers = served(cls.document)
        cls.held = Held(cls.document)
        cls.held.hold(cls.structure, cls.buffers)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.held.close()
        shutil.rmtree(cls.folder, ignore_errors=True)

    def draw(self, size: tuple[int, int] = SIZE, **fields) -> tuple[bytes, dict]:
        return self.held.draw(Still(**{"size": size, **fields}))

    def test_hidden_and_isolated_parts_are_left_out_of_every_look(self) -> None:
        # From one camera: the block isolated and the block hidden together cover what the whole
        # bench does, and overlap only along the block's outline; a ref naming nothing is refused.
        view = {"position": [140, -110, 90], "target": [40, 0, 0], "up": [0, 0, 1], "orthographicHalfHeight": 45}

        def covered(display: dict) -> np.ndarray:
            found = pixels(self.draw(display=display, camera=view, exact=True)[0]).astype(int)
            return np.abs(found - found[2, 2]).max(-1) > 24  # off the backdrop, by its corner

        block = covered({"mode": "solid", "isolated": ["block"]})
        others = covered({"mode": "solid", "hidden": ["block"]})
        only_block = block & ~others  # where the block alone stands, in the solid look
        self.assertGreater(only_block.sum(), 1000)
        for mode in ("solid", "xray", "wireframe"):
            with self.subTest(mode=mode):
                whole = covered({"mode": mode})
                alone = covered({"mode": mode, "isolated": ["block"]})
                rest = covered({"mode": mode, "hidden": ["block"]})
                self.assertGreater(alone.sum(), 200, "the block alone is drawn")
                self.assertLess((alone & ~block).mean(), 0.005, "and nothing but the block")
                self.assertLess((rest & only_block).sum(), only_block.sum() * 0.02, "hidden, the block is gone")
                if mode != "xray":  # X-ray blends its parts by what else is drawn: shades, not silhouettes
                    self.assertLess((whole ^ (alone | rest)).mean(), 0.01, "together the whole bench")
        exploded = covered({"mode": "solid", "exploded": {"enabled": True, "amount": 0.5}, "hidden": ["block"]})
        self.assertLess(exploded.sum(), covered({"mode": "solid", "exploded": {"enabled": True, "amount": 0.5}}).sum())
        with self.assertRaisesRegex(SnapshotRefused, "display.hidden: .*nope"):
            covered({"hidden": ["nope"]})
        with self.assertRaisesRegex(SnapshotRefused, "leave nothing of"):
            covered({"isolated": []})
        # A Quick Edit packet carries what the viewer hid and isolated; --display reads the same.
        from cad._engine.snapshot import packet_visibility

        packet = {"annotation": {"marks": []}, "views": [], "hidden": ["block"], "isolated": ["bench"]}
        self.assertEqual(packet_visibility(packet), {"hidden": ["block"], "isolated": ["bench"]})
        self.assertEqual(packet_visibility({"marks": []}), {}, "an annotation file holds none")
        self.assertEqual(parse_display('{"hidden": ["block"]}', False), {"hidden": ["block"]})
        with self.assertRaisesRegex(SnapshotRefused, "display.isolated is a list of part refs"):
            parse_display('{"isolated": "block"}', False)

    def test_the_edge_classes_named_are_the_lines_drawn_and_the_others_are_left_out(self) -> None:
        """``display.edges`` names the edge classes drawn, by the mesh's and the viewer's names for them: with
        ``feature`` alone each part's tangent and seam lines are not drawn, so a cylinder's seam and a fillet's ends
        leave no line on a shaded part; the faces are as they were."""
        self.assertEqual(parse_display("solid,edges=feature", False), {"mode": "solid", "edges": {"classes": ["feature"]}})
        self.assertEqual(parse_display('{"edges": {"classes": ["feature", "seam"]}}', False),
                         {"edges": {"classes": ["feature", "seam"]}})
        for given in ("edges=dotted", '{"edges": "feature"}', '{"edges": {"classes": []}}',
                      '{"edges": {"classes": ["seam", "seam"]}}', '{"edges": {"enabled": true}}'):
            with self.subTest(given=given), self.assertRaisesRegex(
                    SnapshotRefused, "display.edges is .*the edge classes drawn, each once, of feature, tangent, seam"):
                parse_display(given, False)
        every = pixels(self.draw(display={"mode": "solid"})[0])
        scene = self.held.scenes[False]
        drawn = len(scene.shown)
        smooth = sum(1 for index, instance in enumerate(scene.structure["instances"]) if index not in scene.hidden
                     for line in ("tangent", "seam") if line in scene.parts[instance["prototype"]].edges)
        self.assertGreater(smooth, 0, "the fixture has a seam or a tangent line to leave out")
        sharp = pixels(self.draw(display={"mode": "solid", "edges": {"classes": ["feature"]}})[0])
        self.assertEqual(drawn - len(scene.shown), smooth)
        differing = np.abs(sharp.astype(int) - every.astype(int)).max(-1) > 8
        self.assertTrue(0 < differing.mean() < 0.05, "lines gone, and nothing else changed")
        self.assertLess(mismatch(pixels(self.draw(display={"mode": "solid"})[0]), every), 0.001, "and back again")

    def test_rows_differ_where_they_should(self) -> None:
        """Each row draws something of its own: the goldens cannot all be one picture."""
        solid = pixels(self.draw(**ROWS["solid"])[0])
        for name in ("exploded", "clip", "pose", "annotation", "wireframe"):
            with self.subTest(row=name):
                self.assertGreater(mismatch(pixels(self.draw(**ROWS[name])[0]), solid), 0.001)
        # The ink: magenta on the plate, the dimension's line blue.
        ink = pixels(self.draw(**ROWS["annotation"])[0])
        for color in ((255, 0, 255), (0, 0, 255)):
            self.assertGreater((np.abs(ink - np.array(color)).max(-1) < 60).sum(), 8, color)

    def test_the_authored_view_is_drawn_exactly(self) -> None:
        """``--camera authored``: the eye, the target and the half height of the view the ink was
        drawn in, no fit: the target at the middle of the picture, the half height to its top edge."""
        view = {"position": [140, -110, 90], "target": [40, 0, 0], "up": [0, 0, 1], "orthographicHalfHeight": 30}
        _data, report = self.draw((320, 240), display={"mode": "solid"}, camera=view, exact=True)
        self.assertEqual(report["camera"], "authored")
        scene = self.held.scenes[False]
        np.testing.assert_allclose(scene.camera["eye"], view["position"])
        middle, top = scene.project(np.array([view["target"], np.array(view["target"]) + scene.camera["up"] * 30]))
        np.testing.assert_allclose(middle, (160, 120), atol=0.5)
        np.testing.assert_allclose(top, (160, 0), atol=0.5)

    def test_a_picture_stands_on_the_flat_colour_it_asks_for_and_the_next_on_the_look_s_own(self) -> None:
        """A job's ``output.background``: the backdrop is that colour, flat, to its corners; hidden-line's
        faces, which are the backdrop's colour, take it too; and a picture that asks for none is as before."""
        asked, colour = "#202830", np.array([0x20, 0x28, 0x30])
        plain = pixels(self.draw(display={"mode": "solid"})[0])
        data, report = self.draw(display={"mode": "solid"}, background=asked)
        dark = pixels(data)
        self.assertEqual(report["background"], asked)
        for corner in (dark[0, 0], dark[0, -1], dark[-1, 0], dark[-1, -1]):
            self.assertLessEqual(np.abs(corner.astype(int) - colour).max(), 1)
        self.assertGreater(np.abs(plain[0, 0].astype(int) - colour).max(), 100, "the look's own backdrop is pale")
        # The model is drawn as it was: only what was backdrop changed.
        model = np.abs(plain.astype(int) - plain[0, 0].astype(int)).max(-1) > 40
        same = np.abs(dark[model].astype(int) - plain[model].astype(int)).max(-1) <= 2
        self.assertGreater(same.mean(), 0.75, "but for its edges, and what is seen through its glass")
        hidden = pixels(self.draw(display={"mode": "hidden-line"}, background=asked)[0])
        self.assertGreater((np.abs(hidden.astype(int) - colour).max(-1) <= 1).mean(), 0.9, "faces and backdrop alike")
        again, report = self.draw(display={"mode": "solid"})
        self.assertNotIn("background", report)
        self.assertLess(mismatch(pixels(again), plain), 0.001)

    def test_a_picture_reports_the_camera_it_settled_on_and_that_camera_draws_it_again_exactly(self) -> None:
        """The report's ``settledCamera`` is the fitted camera as a job's view holds one: drawn exactly (no fit)
        it is the same picture, and it frames a picture of fewer parts the same way, where a fit
        would have filled the frame with them."""
        for projection in ("orthographic", "perspective"):
            with self.subTest(projection=projection):
                display = {"mode": "solid", "camera": {"projection": projection}}
                data, report = self.draw((320, 240), display=display, camera="35:20")
                view = report["settledCamera"]
                self.assertEqual(sorted(view), sorted(["position", "target", "up"]
                                                      + (["orthographicHalfHeight"] if projection == "orthographic" else [])))
                again, pinned = self.draw((320, 240), display=display, camera=view, exact=True)
                self.assertLess(mismatch(pixels(again), pixels(data)), 0.001)
                for key, value in view.items():
                    np.testing.assert_allclose(pinned["settledCamera"][key], value, atol=1e-9)

    def test_x_ray_is_the_colour_only_model_and_gives_the_look_back(self) -> None:
        """X-ray draws the look's colour-only model (``look.py``) by the renderer's Phong shading: a part's
        material is its colour alone, so the fixture with its materials taken away draws the same;
        and the next mode is drawn under the look's own PBR rig again, as if X-ray never was."""
        from cad._engine.render.service import Held

        solid = pixels(self.draw(**ROWS["solid"])[0])
        xray = pixels(self.draw(**ROWS["xray"])[0])
        scene = self.held.scenes[False]
        self.assertIn("phong", scene.describe()[0])
        self.assertLess(mismatch(pixels(self.draw(**ROWS["solid"])[0]), solid), 0.001, "Solid as before X-ray")
        self.assertNotIn("phong", scene.describe()[0])
        bare = json.loads(json.dumps(self.structure))
        bare["version"] = "bare"
        for prototype in bare["prototypes"]:
            prototype.pop("material", None)
            prototype.pop("faceMaterials", None)
        held = Held(self.document)
        self.addCleanup(held.close)
        held.hold(bare, self.buffers)
        self.assertLess(mismatch(pixels(held.draw(Still(ROWS["xray"]["display"], size=SIZE))[0]), xray), 0.001,
                        "a material is its colour alone")

    def test_every_segment_of_a_zigzag_stroke_is_drawn(self) -> None:
        """A stroke's segments each at the stroke's width, however sharp its turns (a strip with one
        side per point folded every other segment of a zigzag away)."""
        points = np.stack([np.linspace(-15, 15, 7), np.where(np.arange(7) % 2, 8.0, -8.0), np.full(7, 2.05)], 1)
        zigzag = {"units": "mm", "parts": {}, "marks": [{"id": "z", "kind": "stroke", "part": "i1", "color": "#ff00ff",
                                                         "width": 6, "points": points.ravel().tolist()}]}
        found = pixels(self.draw((640, 480), display={"mode": "solid"}, annotation=zigzag)[0])
        scene = self.held.scenes[False]
        placement = scene.placement(1)
        line = scene.project(points @ placement[:3, :3].T + placement[:3, 3])
        ink = np.abs(found - np.array([255, 0, 255])).max(-1) < 60
        for index, (start, end) in enumerate(zip(line[:-1], line[1:])):
            for share in np.linspace(0.2, 0.8, 7):
                x, y = np.rint(start + (end - start) * share).astype(int)
                self.assertTrue(ink[y - 1:y + 2, x - 1:x + 2].any(), f"segment {index}, {share:.0%} along")

    def test_a_portrait_still_is_framed_as_the_page_frames_it(self) -> None:
        """Taller than wide, OCCT spans its scale and its field of view across the width: a preset,
        a fitted camera and a view's own camera each keep the page's framing, the wide bench's
        width at the tight frame's padded edge (4% in from each side), not inside it."""
        size = (90, 160)
        for projection in ("orthographic", "perspective"):
            for camera in ("iso", {"preset": "iso"}):
                with self.subTest(projection=projection, camera=camera):
                    self.draw(size, display={"mode": "solid", "camera": {"projection": projection}}, camera=camera)
                    scene = self.held.scenes[False]
                    found = scene.project(scene.placed_points()) / np.array(size) * 2 - 1
                    self.assertAlmostEqual(float(np.abs(found[:, 0]).max()), 0.92, delta=0.01)
                    self.assertLess(float(np.abs(found[:, 1]).max()), 0.92)
        view = {"position": [140, -110, 90], "target": [40, 0, 0], "up": [0, 0, 1], "orthographicHalfHeight": 30}
        self.draw(size, display={"mode": "solid"}, camera=view, exact=True)
        scene = self.held.scenes[False]
        middle, top = scene.project(np.array([view["target"], np.array(view["target"]) + scene.camera["up"] * 30]))
        np.testing.assert_allclose(middle, (45, 80), atol=0.5)
        np.testing.assert_allclose(top, (45, 0), atol=0.5)

    def test_what_the_document_does_not_offer_is_refused_by_name(self) -> None:
        with self.assertRaisesRegex(SnapshotRefused, "--pose: .*no mechanism state 'shut'"):
            self.draw(display={}, pose="shut")
        with self.assertRaisesRegex(SnapshotRefused, "--pose: .*hinge"):
            self.draw(display={}, pose={"hinge": 400})

    def test_preview_stands_its_floor_at_the_model_s_lowest_point(self) -> None:
        """Preview's floor is under the model wherever it was authored (the viewer's default
        placement, Lowest point): the bench's block reaches 15 below Z=0, and the floor is there,
        not at the document's origin; a pose that moves the lowest point moves the floor with it."""
        from cad._engine.render.explode import placed_box

        def lowest(scene) -> float:
            return min(placed_box(scene.boxes[i["prototype"]], scene.placement(n))[0][2]
                       for n, i in enumerate(scene.structure["instances"]) if i["prototype"] in scene.boxes)

        self.draw(display={}, preview=True)
        scene = self.held.scenes[True]
        rest = scene._studio_place()["z"]
        self.assertAlmostEqual(rest, lowest(scene), places=6)
        self.assertLessEqual(rest, -15.0 + 1e-6, "the block's underside, not the document's Z=0")
        floors = {rest}
        for hinge in (-90, 90):
            self.draw(display={}, preview=True, pose={"hinge": hinge})
            self.assertAlmostEqual(scene._studio_place()["z"], lowest(scene), places=6, msg=f"hinge {hinge}")
            floors.add(round(scene._studio_place()["z"], 6))
        self.assertGreater(len(floors), 1, "a pose that moves the lowest point moves the floor")

    def test_preview_keeps_its_studio_and_its_look_between_pictures(self) -> None:
        first = pixels(self.draw(display={}, preview=True)[0])
        scene = self.held.scenes[True]
        stage = list(scene.stage)
        self.assertEqual(len(stage), 2, "Preview's floor and the floor's shadow")
        second = pixels(self.draw(display={}, preview=True, annotation=ANNOTATION)[0])
        self.assertTrue(all(now is then for now, then in zip(scene.stage, stage)) and len(scene.stage) == 2)
        self.assertLess(mismatch(second, first), 0.05, "the same look, with ink")

    def test_preview_tone_maps_the_model_as_the_viewer_does_and_leaves_its_studio_as_drawn(self) -> None:
        """three's NeutralToneMapping, laid over the renderer's frame: the sheen a dielectric adds taken
        off a dark colour, a middle one kept, a bright one eased under 1. Laid over the model's pixels
        alone, so the studio's floor and backdrop (drawn in the viewer's finished colours) stay as drawn."""
        from cad._engine.render.occt import neutral

        mapped = neutral(np.array([[0.02, 0.02, 0.02], [0.5, 0.5, 0.5], [1.0, 1.0, 1.0], [4.0, 4.0, 4.0]]))
        np.testing.assert_allclose(mapped[:, 0], [6.25 * 0.02 ** 2, 0.46, 1 - 0.24 ** 2 / 0.44, 1 - 0.24 ** 2 / 3.44],
                                   atol=1e-9)
        found = pixels(self.draw(display={}, preview=True)[0])
        scene = self.held.scenes[True]
        bare = scene.canvas.frame()  # the frame as the renderer draws it, before the painter
        model = scene._tone().any(-1)
        self.assertTrue(0.05 < model.mean() < 0.95, "the model and its studio are both in the frame")
        np.testing.assert_array_equal(found[~model], bare[~model])
        self.assertTrue((found[model].astype(int) <= bare[model].astype(int) + 1).all(), "tone mapping adds no light")
        self.assertLess(found[model].mean(), bare[model].mean() - 2)
        np.testing.assert_array_equal(scene.canvas.frame(), bare, "the studio is put back behind the model")
        self.assertIsNone(scene._through(), "from above, the floor is behind the model")

    def test_a_new_version_s_scenes_are_new_and_draw_as_the_last_did(self) -> None:
        """A version replaced: its scenes let go of whole between pictures and made again, and
        Preview's environment lights the new scene as it lit the last (a scene collected while
        another drew took that one's environment map with it)."""
        from cad._engine.render.service import Held

        held = Held(self.document)
        self.addCleanup(held.close)
        held.hold(self.structure, self.buffers)
        still = Still({}, preview=True, size=SIZE)
        first = pixels(held.draw(still)[0])
        modes = pixels(held.draw(Still({"mode": "solid"}, size=SIZE))[0])
        old = dict(held.scenes)
        for version in ("second", "third"):
            held.hold({**self.structure, "version": version}, {})
            self.assertFalse(any(held.scenes.get(look) is scene for look, scene in old.items()), version)
            self.assertLess(mismatch(pixels(held.draw(still)[0]), first), 0.001, version)
            self.assertLess(mismatch(pixels(held.draw(Still({"mode": "solid"}, size=SIZE))[0]), modes), 0.001, version)
            old = dict(held.scenes)

    def test_a_new_version_keeps_the_shapes_it_shares_and_makes_its_scene_at_once(self) -> None:
        from cad._engine.render.service import Held

        held = Held(self.document)
        self.addCleanup(held.close)
        self.assertEqual(held.hold(self.structure, self.buffers)["made"], shapes(self.structure))
        held.draw(Still({"mode": "solid"}, size=SIZE))
        scene = held.scenes[False]
        again = held.hold({**self.structure, "version": "next"}, {})
        self.assertEqual((again["made"], again["kept"], again["scene"]), (0, shapes(self.structure), True))
        self.assertIsNot(held.scenes[False], scene, "a scene of the new version, made before any picture asks")
        repainted = json.loads(json.dumps(self.structure))
        repainted["version"] = "repainted"
        repainted["prototypes"][2]["faceColors"] = {}
        self.assertEqual(held.hold(repainted, {})["made"], 1, "a part's paints are its shapes too")
        with self.assertRaisesRegex(KeyError, "no mesh of part"):
            held.hold({**self.structure, "version": "lost", "prototypes": [{**self.structure["prototypes"][0],
                                                                             "key": "0" * 32}]}, {})


class GridPaperTest(unittest.TestCase):
    """The viewer's grid rule (core's stageGrid.js): the round step and the cells of a model at rest."""

    def test_the_step_is_the_round_number_nearest_on_a_log_scale(self) -> None:
        from cad._engine.render.grid import round_step

        for target, expected in ((1.0, (1.0, 1)), (1.4, (1.0, 1)), (1.5, (2.0, 2)), (3.0, (2.0, 2)), (3.3, (5.0, 5)),
                                 (7.0, (5.0, 5)), (7.2, (10.0, 1)), (0.031, (0.02, 2)), (450.0, (500.0, 5))):
            step, digit = round_step(target)
            self.assertAlmostEqual(step, expected[0], msg=target)
            self.assertEqual(digit, expected[1], target)

    def test_the_paper_of_a_model_at_rest(self) -> None:
        from cad._engine.render.grid import paper

        sheet = paper((0, 0, 0), (100, 60, 30))  # its diagonal 120.4: framing 125.2, a step near 6.26
        self.assertAlmostEqual(sheet.framing, float(np.linalg.norm((100, 60, 30))) * 1.04)
        self.assertEqual((sheet.cell, sheet.every, sheet.major), (5.0, 10, 50.0))
        self.assertAlmostEqual(sheet.fade_start, sheet.framing * 1.5)
        self.assertAlmostEqual(sheet.fade_end, sheet.framing * 6.0)
        small = paper((0, 0, 0), (0.1, 0.1, 0.1))  # each side at least 1, the radius at least 1: framing 2.08
        self.assertEqual((small.cell, small.every), (0.1, 10))
        two = paper((0, 0, 0), (30, 0, 0))  # framing 31.2: a step near 1.56 is 2, a major every 5th
        self.assertEqual((two.cell, two.every, two.major), (2.0, 5, 10.0))


class SeeThroughTest(unittest.TestCase):
    """A translucent part lying on an opaque one -- a pane resting on a dark box, as the orbit clock's diffuser rests
    on its baffle -- drawn whole: where its faces lie at the box's depth, it is in front of the box at every pixel
    (``occt.SEE_THROUGH_OFFSET``), never decided pixel by pixel in shards along each one's triangles."""

    def test_a_pane_resting_on_a_box_is_one_colour_through_its_top(self) -> None:
        import build123d as bd

        from cad._engine.mesh import mesh_shape
        from cad._engine.render.core import CoreScene as Scene

        base, pane = mesh_shape(bd.Box(30, 30, 10).wrapped), mesh_shape(bd.Box(20, 20, 4).wrapped)
        identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        resting = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 7, 1]  # column-major: its bottom on the box's top, z 5
        structure = {"prototypes": [{"key": "base", "color": [0.011, 0.012, 0.014, 1]},
                                    {"key": "pane", "color": [0.9, 0.9, 0.85, 0.5]}],
                     "instances": [{"prototype": 0, "matrix": identity}, {"prototype": 1, "matrix": resting}]}
        scene = Scene(Path("pane.xbf"), {"base": base.to_bytes(), "pane": pane.to_bytes()}, size=SIZE, structure=structure)
        self.addCleanup(scene.canvas.close)
        scene.show({"mode": "solid"})
        scene.frame("iso")
        # Points of the pane's top (z 9) whose ray from the iso camera, (-1, 1, -0.8), leaves through its bottom
        # face (at x - 5, y + 5), clear of its edges: through each, the pane's two faces over the box's top.
        xs, ys = np.meshgrid(np.linspace(-3, 8, 12), np.linspace(-8, 3, 12))
        at = np.rint(scene.project(np.stack([xs.ravel(), ys.ravel(), np.full(xs.size, 9.0)], -1))).astype(int)
        seen = pixels(scene.canvas.png())[at[:, 1], at[:, 0]]
        spread = int(np.abs(seen - np.median(seen, 0)).max())
        self.assertLessEqual(spread, 4, f"the pane over the box varies by {spread} levels: shards where it lies on it")


PILLAR = """
import build123d as bd
from cad._engine import model


@model("XBF/pillar.xbf")
def pillar():
    return bd.Box(10, 10, 40)
"""


class PreviewShadowTest(unittest.TestCase):
    """Preview's floor shadow where its key light puts it: a pillar seen from above casts it away from the key."""

    def test_a_pillar_s_shadow_falls_on_the_floor_away_from_the_key_light(self) -> None:
        from cad._engine.render.occt import KEY_DIRECTION
        from cad._engine.render.service import Held

        folder = Path(tempfile.mkdtemp(prefix="engine-shadow-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        document = build(folder, PILLAR, "pillar")
        held = Held(document)
        self.addCleanup(held.close)
        held.hold(*served(document))
        data, _report = held.draw(Still({"camera": {"projection": "orthographic"}}, camera="top", preview=True,
                                        size=(400, 400), padding=0.3))
        scene = held.scenes[True]
        grey = pixels(data).astype(float).mean(-1)
        # The pillar stands on the floor (z -20) with its top (z 20) over its footprint; the floor around it, outside
        # that square, darkened by its shadow below the floor's own grey (its brightest twentieth).
        top = np.rint(scene.project(np.array([[-5, -5, 20], [5, 5, 20]], float))).astype(int)
        (x0, y0), (x1, y1) = top.min(0), top.max(0)
        floor = np.ones_like(grey, bool)
        floor[y0:y1 + 1, x0:x1 + 1] = False
        dark = np.clip(np.percentile(grey[floor], 95) - grey, 0, None) * floor
        rows, columns = np.indices(grey.shape)
        centroid = np.array([(dark * columns).sum(), (dark * rows).sum()]) / dark.sum()
        # Away from the key: along the key's direction over the floor, turned back.
        away = -np.array([KEY_DIRECTION[0], KEY_DIRECTION[1], 0.0])
        centre, toward = scene.project(np.array([[0, 0, -20], [0, 0, -20] + away], float))
        want = (toward - centre) / np.linalg.norm(toward - centre)
        reach = np.linalg.norm(centroid - centre)
        angle = np.degrees(np.arccos(np.clip(want @ ((centroid - centre) / reach), -1, 1)))
        self.assertLess(angle, 12, f"the shadow's weight lies {angle:.0f} degrees off the way away from the key")
        self.assertGreater(reach, 0.3 * (x1 - x0), "and well off the pillar's centre, not round it")
        # Beside the pillar's face away from the key the floor is darker than beside the face toward it.
        near = np.rint(scene.project(np.array([[0, 6, -20], [0, -6, -20]], float))).astype(int)
        (shaded, lit) = (grey[y, x] for x, y in near)
        self.assertGreater(lit - shaded, 30, (shaded, lit))


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``viewer_service.isolate``); each test still names its own engine folder.
    from tests.python.support import viewer_service

    viewer_service.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
