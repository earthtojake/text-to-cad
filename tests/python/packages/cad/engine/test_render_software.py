"""cad's stills drawn in software (`engine/render/core.py`, `engine/render/stills.py`): the file read and meshed by
libcad in this process, each part's mesh kept in the cache by its key and read back, and each picture drawn by libcad's renderer, with no
display and no OpenGL. The material fixture draws as its golden pictures (`render_golden/`, one set for every
platform: the renderer draws the same bytes on each; at most 1.5% of the pixels more than 32 levels from every golden
pixel within one). What it does not draw is refused in one line before anything is drawn. Also the files no document
(`formats_golden/`)."""

from __future__ import annotations

import concurrent.futures
import os
import re
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from cad._engine.snapshot import Still
from tests.python.support.render_stills import BENCH, SIZE, build, drawn, mismatch, pixels

GOLDEN = Path(__file__).resolve().parent / "render_golden"


def golden(name: str) -> np.ndarray:
    return pixels((GOLDEN / f"{name}.png").read_bytes())


class SoftwareStillTest(unittest.TestCase):
    """The material fixture, read by libcad here and drawn in software."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="software-stills-")).resolve()
        cls.document = build(cls.folder, BENCH, "bench")

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def setUp(self) -> None:
        cache = Path(tempfile.mkdtemp(prefix="cache-", dir=self.folder))
        patch = mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(cache)})
        patch.start()
        self.addCleanup(patch.stop)

    def parts(self, root: Path | None = None) -> list[Path]:
        """The parts' meshes kept on disk (``kept.Parts``), in the cache folder or ``root``'s."""
        from cad._state.places import cache_dir

        return sorted(((root or cache_dir()) / "parts").rglob("*.part"))

    def holder(self):
        from cad._engine.render.kept import Kept, Parts
        from cad._engine.serve import MeshCache

        return Kept(self.document, parts=Parts(), meshes=MeshCache())  # as a fresh process holds it

    def test_the_material_fixture_draws_as_its_golden_pictures(self) -> None:
        from cad._engine.render.stills import draw_each

        from tests.python.packages.cad.engine.test_render import ROWS

        answers = draw_each(self.document, [Still(**{"size": SIZE, **row}) for row in ROWS.values()])
        for (name, _row), (data, report) in zip(ROWS.items(), answers):
            with self.subTest(row=name):
                self.assertEqual((report["renderer"], report["width"], report["height"]), ("software", *SIZE))
                share = mismatch(drawn(data, SIZE), golden(name))
                self.assertLessEqual(share, 0.015, f"{name}: {share:.1%} of its pixels are not the golden's")
        self.assertIn("meshed", answers[0][1]["timings"])

    def test_each_part_s_mesh_is_kept_by_its_key_and_a_fresh_read_meshes_none_it_kept(self) -> None:
        first = self.holder().update()
        self.assertEqual((first["meshed"], first["reused"]["disk"]), (first["parts"], 0))
        self.assertEqual(len(self.parts()), first["parts"])
        again = self.holder().update()
        self.assertEqual((again["meshed"], again["reused"]["disk"]), (0, first["parts"]), "nothing meshed")
        original = self.document.read_bytes()
        self.addCleanup(self.document.write_bytes, original)
        self.document.write_bytes(original + b"\0")  # other bytes, the same parts: their meshes are kept
        changed = self.holder().update()
        self.assertEqual((changed["meshed"], changed["reused"]["disk"]), (0, first["parts"]))
        self.assertEqual(len(self.parts()), first["parts"])

    def test_a_cache_folder_that_refuses_writes_keeps_them_in_the_user_s_temporary_folder(self) -> None:
        from cad._state.places import spare_cache_dir
        from cad._engine.render import core
        from cad._engine.render.stills import draw_each

        # A cache folder a sandbox lets the command read but not write: read-only, and (since the superuser writes
        # through a mode) its folders' places taken by files, so every write under it fails.
        cache = Path(tempfile.mkdtemp(prefix="read-only-", dir=self.folder))
        for name in ("parts", "stills"):
            (cache / name).write_bytes(b"")
        cache.chmod(0o555)
        self.addCleanup(cache.chmod, 0o755)
        temporary = Path(tempfile.mkdtemp(prefix="runtime-", dir=self.folder))
        temporary.chmod(0o700)
        # The user's temporary folder by each platform's rule (``places.spare_cache_dir``): the runtime folder's, and
        # on Windows the temporary folder itself.
        with mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(cache), "XDG_RUNTIME_DIR": str(temporary),
                                          "TMP": str(temporary), "TEMP": str(temporary)}), \
                mock.patch.object(tempfile, "tempdir", str(temporary)), mock.patch.dict(core._KEPT, clear=True):
            from cad._engine.serve import MeshCache

            with mock.patch("cad._engine.serve.MESHES", MeshCache()):  # a fresh process's
                spare = spare_cache_dir()
                self.assertEqual(spare, temporary / "cad-cache")
                [(_data, first)] = draw_each(self.document, [Still({}, size=SIZE)])
                self.assertGreater(first["timings"]["meshed"], 0)
                self.assertEqual(len(self.parts(spare)), first["timings"]["meshed"])
                self.assertEqual(len(list((spare / "stills").glob("light-*.env"))), 1, "the light kept there too")
                if os.name != "nt":  # Windows gives a folder no such mode: there it is the user's own temporary folder's
                    self.assertEqual(spare.stat().st_mode & 0o777, 0o700, "this user's alone")
                again = self.holder().update()
                self.assertEqual(again["meshed"], 0, "the second read of the file takes the parts kept there")
        self.assertEqual(sorted(path.name for path in cache.iterdir()), ["parts", "stills"], "nothing written")

    def test_two_writers_of_one_part_at_once_each_keep_a_whole_file(self) -> None:
        from cad._engine.render.kept import Parts

        parts = Parts()
        start = threading.Barrier(2)
        data = bytes(range(256)) * 64

        def write(_turn: int) -> None:
            start.wait()
            for _ in range(10):
                parts.put("a-key", data, {})

        with concurrent.futures.ThreadPoolExecutor(2) as threads:
            list(threads.map(write, range(2)))
        self.assertEqual(parts.get("a-key"), (data, {}))
        self.assertEqual(os.listdir(parts.path("a-key").parent), [parts.path("a-key").name], "no staging left behind")

    def test_a_kept_part_cut_short_is_meshed_again(self) -> None:
        first = self.holder().update()
        cut = self.parts()[0]
        cut.write_bytes(cut.read_bytes()[:-1])
        again = self.holder().update()
        self.assertEqual((again["meshed"], again["reused"]["disk"]), (1, first["parts"] - 1))

    def test_the_look_s_light_is_kept_for_the_next_process_and_draws_the_same(self) -> None:
        from cad._state.places import cache_dir
        from cad._engine.render import core
        from cad._engine.render.stills import draw_each

        stills = [Still(size=SIZE, display={"mode": "solid"})]

        def a_new_process() -> bytes:
            with mock.patch.dict(core._KEPT, clear=True):
                [(data, _report)] = draw_each(self.document, stills)
                return data

        first = a_new_process()
        [light] = (cache_dir() / "stills").glob("light-*.env")
        written = light.stat().st_mtime_ns
        self.assertEqual(a_new_process(), first)
        self.assertEqual(light.stat().st_mtime_ns, written, "read back, and nothing baked since: not written again")
        with mock.patch.dict(core._KEPT, clear=True):
            self.assertIsNotNone(core._kept_light())
        light.write_bytes(light.read_bytes()[:-1])  # one it does not read back is made again, and kept anew
        self.assertEqual(a_new_process(), first)
        self.assertEqual([found.name for found in (cache_dir() / "stills").iterdir()], [light.name])
        with mock.patch.dict(core._KEPT, clear=True):
            self.assertIsNotNone(core._kept_light())

    def test_a_part_s_mesh_is_the_same_bytes_meshed_on_threads(self) -> None:
        # Each part meshed at once on threads by libcad, against the kernel's mesher, one part after another.
        from cad._engine.ids import stamp
        from cad._engine.mesh import mesh_shape
        from cad._engine.render.stills import mesh_parts, read_shapes

        stat = self.document.stat()
        structure, shapes = read_shapes(self.document, self.document.read_bytes(), "", (stamp(stat), stat.st_size))
        buffers = {key: buffer for key, (buffer, _unmeshed) in mesh_parts(self.document, shapes).items()}
        self.assertEqual(sorted(buffers), sorted({p["key"] for p in structure["prototypes"]}))
        for key, data in buffers.items():
            self.assertEqual(data, mesh_shape(shapes[key], parallel=False).to_bytes(), key)

    def test_what_it_does_not_draw_is_said_before_anything_is_drawn(self) -> None:
        from cad._engine.render.stills import draw_each
        from cad._engine.snapshot import SnapshotRefused

        drawing = self.folder / "plan.dxf"
        drawing.write_text("0\nEOF\n", encoding="utf-8")
        with self.assertRaisesRegex(SnapshotRefused, r"^cannot read plan\.dxf: .*does not read as a DXF$"):
            draw_each(drawing, [Still({}, size=SIZE)])
        with self.assertRaisesRegex(SnapshotRefused, "^Preview is not drawn from under its floor: .*regular view"):
            draw_each(self.document, [Still({}, preview=True, camera="bottom", size=SIZE)])
        with self.assertRaisesRegex(SnapshotRefused, r"^a still is drawn at most 67108864 pixels \(8192x8192\); "
                                                     r"16384x16384 at renderScale 1 is drawn at 16384x16384: lower"):
            draw_each(self.document, [Still({"mode": "solid"}, size=(16384, 16384))])
        from cad._engine.snapshot import job_pictures

        job = {"input": str(self.document), "output": {"renderScale": 1.5},
               "outputs": [{"path": str(self.folder / "large.png"), "width": 8000, "height": 6000}]}
        with self.assertRaisesRegex(SnapshotRefused, r"^a still is drawn at most 67108864 pixels \(8192x8192\); "
                                                     r"8000x6000 at renderScale 1\.5 is drawn at 12000x9000: lower"):
            job_pictures(job)
        unread = self.folder / "broken.xbf"
        unread.write_bytes(b"not a document")
        said = rf"^{re.escape(str(unread))} is no \.xbf cad wrote: it is another file$"  # as every other verb says it
        with self.assertRaisesRegex(SnapshotRefused, said):
            draw_each(unread, [Still({}, size=SIZE)])


class SoftwareFormatsTest(unittest.TestCase):
    """The files no document, each read by its reader and drawn in software as its golden (`test_formats.py`'s
    `PictureTest`, its goldens); a GLB's base colour texture drawn in the lit looks, Preview's among them."""

    def test_each_kind_draws_as_its_golden(self) -> None:
        from cad._engine.render.stills import draw_each

        from tests.python.packages.cad.engine.test_formats import (DXF, GOLDEN as FORMATS, KINEMATICS, box_soup,
                                                                   cylinder_soup, write_3mf, write_glb, write_stl)

        folder = Path(tempfile.mkdtemp(prefix="software-formats-")).resolve()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        patch = mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(folder / "cache")})
        patch.start()
        self.addCleanup(patch.stop)
        write_stl(folder / "part.stl", np.concatenate([box_soup((20, 10, 4)), cylinder_soup(3, 12, at=(0, 0, 2))]))
        write_3mf(folder / "kit.3mf")
        write_glb(folder / "rig.glb")
        (folder / "kinematics.urdf").write_text(KINEMATICS, encoding="utf-8")
        (folder / "plate.dxf").write_text(DXF, encoding="ascii")
        rows = {
            "stl": (folder / "part.stl", {}),
            "stl-wireframe": (folder / "part.stl", {"display": {"mode": "wireframe"}}),
            "3mf": (folder / "kit.3mf", {}),
            "3mf-parts": (folder / "kit.3mf", {"display": {"mode": "parts", "grid": True}}),
            "glb": (folder / "rig.glb", {}),
            "urdf": (folder / "kinematics.urdf", {"pose": {"spin": 75, "lift": 40, "reach": 0.03, "output_joint": 20}}),
            "dxf": (folder / "plate.dxf", {}),
        }
        for name, (path, fields) in rows.items():
            with self.subTest(row=name):
                [(data, report)] = draw_each(path, [Still(**{"size": SIZE, **fields})])
                self.assertEqual(report["renderer"], "software")
                share = mismatch(drawn(data, SIZE), pixels((FORMATS / f"{name}.png").read_bytes()))
                self.assertLessEqual(share, 0.015, f"{name}: {share:.1%} of its pixels are not the golden's")
        # The checker's texture in Solid and in Preview, its yellow band seen; in Parts the cube one flat palette
        # colour, no checker under it (the texture is not modulated by the fill).
        solid, preview, parts = (drawn(data, SIZE) for data, _report in draw_each(folder / "rig.glb", [
            Still({}, size=SIZE), Still({}, preview=True, size=SIZE), Still({"mode": "parts"}, size=SIZE)]))
        for name, picture in (("solid", solid), ("preview", preview)):
            yellow = (np.abs(picture - np.array([250, 220, 60])).max(-1) < 70).sum()
            self.assertGreater(yellow, 50, f"the texture's yellow band in {name}")
        self.assertLess(((parts[..., 2] - parts[..., 0]) > 90).sum(), 5, "Parts paints over the texture")


class SoftwareCapTest(unittest.TestCase):
    """Clip's cap as the viewer draws it: unlit, flat, in the one section colour unless part colours are asked for,
    then in the part's colour as a lit face's albedo (linear, squared), hiding what is inside the cut part -- a small
    box held in a big one (`render_golden/cap.png`)."""

    def test_the_cap_is_flat_in_the_section_colour_or_the_part_s_and_hides_what_is_inside(self) -> None:
        import build123d as bd

        from cad._engine.mesh import mesh_shape
        from cad._engine.render.clip import CAP
        from cad._engine.render.core import CoreScene
        from cad._engine.render.grid import hex_colour, to_linear, to_srgb
        from cad._engine.render.look import LOOK

        outer, inner = mesh_shape(bd.Box(20, 20, 20).wrapped), mesh_shape(bd.Box(6, 6, 6).wrapped)
        identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        inside = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -4, 0, 0, 1]  # column-major: x -7..-1, in the kept half
        red, blue = (0.8, 0.1, 0.1), (0.05, 0.2, 0.9)
        structure = {"prototypes": [{"key": "outer", "color": [*red, 1]}, {"key": "inner", "color": [*blue, 1]}],
                     "instances": [{"prototype": 0, "matrix": identity}, {"prototype": 1, "matrix": inside}]}
        scene = CoreScene(Path("caps.xbf"), {"outer": outer.to_bytes(), "inner": inner.to_bytes()}, size=SIZE,
                          structure=structure)
        self.addCleanup(scene.canvas.close)

        def draw(display: dict) -> tuple[np.ndarray, np.ndarray]:
            scene.show(display)
            scene.frame("iso")
            x, y = np.rint(scene.project(np.array([[0.0, 0.0, 0.0]]))[0]).astype(int)  # the cut's middle
            found = pixels(scene.canvas.png())
            return found, found[y - 12:y + 13, x - 12:x + 13].reshape(-1, 3)

        clip = {"enabled": True, "axis": "x", "partColors": True}
        found, patch = draw({"mode": "solid", "clip": clip})
        share = mismatch(found, golden("cap"))
        self.assertLessEqual(share, 0.015, f"cap: {share:.1%} of its pixels are not the golden's")
        expected = np.rint(to_srgb(np.array(red) ** LOOK.colour_power) * 255)
        self.assertLessEqual(int(np.abs(patch - expected).max()), 3, "unlit, in the red box's colour, the blue unseen")
        _found, plain = draw({"mode": "solid", "clip": {**clip, "partColors": False}})
        expected = np.rint(to_srgb(to_linear(hex_colour(CAP))) * 255)
        self.assertLessEqual(int(np.abs(plain - expected).max()), 3, "#e9a451 without part colours")
        _found, default = draw({"mode": "solid", "clip": {"enabled": True, "axis": "x"}})
        self.assertLessEqual(int(np.abs(default - expected).max()), 3, "#e9a451 by default, as the viewer's")
        _found, uncut = draw({"mode": "solid"})
        self.assertGreater(int(np.abs(uncut - patch).max()), 16, "no clip: the box's lit side")
        self.assertEqual(scene.caps, [], "no cap without a clip")


if __name__ == "__main__":
    unittest.main()


class EncodeTest(unittest.TestCase):
    """A still's PNG (`png.encode`): a large frame deflated in pieces on threads, the same bytes on any number."""

    def test_a_frame_is_the_same_png_at_any_number_of_threads_and_reads_back_as_itself(self) -> None:
        import io

        from PIL import Image

        from cad._engine.render import png

        rng = np.random.default_rng(7)
        for shape in ((1200, 1600, 3), (300, 401, 4), (9, 7, 3)):
            frame = np.full(shape, 235, np.uint8)
            frame[shape[0] // 4:shape[0] // 2] = rng.integers(0, 256, (shape[0] // 2 - shape[0] // 4, *shape[1:]),
                                                              np.uint8)
            with mock.patch("os.cpu_count", return_value=1):
                alone = png.encode(frame)
            for threads in (2, 3, 8):
                with self.subTest(shape=shape, threads=threads), mock.patch("os.cpu_count", return_value=threads):
                    self.assertEqual(png.encode(frame), alone)
            self.assertTrue((np.asarray(Image.open(io.BytesIO(alone))) == frame).all(), shape)
