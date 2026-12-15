"""Each material a document's parts carry reaches the face draw a still is drawn with (`engine/render`, the
renderer's scene): from the document itself and from its STEP, GLB and 3MF exports, and a face that names a
material alone takes its colour from each instance. The rest of the stills are `test_render.py`'s."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.python.support.render_stills import build, served


class MaterialTransportTest(unittest.TestCase):
    """Each imported material reaches the renderer's face draw."""

    def test_same_color_different_finishes_survive_each_snapshot_source(self) -> None:
        from cad._engine import export, formats
        from cad._engine.render.core import CoreScene

        folder = Path(tempfile.mkdtemp(prefix="render-material-"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        source = """
import build123d as bd
from bd_materials import FinishedMaterial, metals
from cad._engine import model, paint
from threejs_materials import PbrProperties

@model("XBF/sample.xbf")
def sample():
    physical = metals.aluminum().material
    metal = FinishedMaterial(physical, pbr=PbrProperties.create(
        "same", color="#aaaacc", metalness=1, roughness=.15, opacity=.55))
    dielectric = FinishedMaterial(physical, pbr=PbrProperties.create(
        "same", color="#aaaacc", metalness=0, roughness=.8, opacity=.55))
    part = bd.Box(10, 10, 10)
    part.material, part.color = metal, bd.Color("#aaaacc", alpha=.55)
    return paint(part, part.faces()[0], dielectric)
"""
        xbf = build(folder, source, "sample")
        for suffix in (".xbf", ".step", ".glb", ".3mf"):
            path = xbf if suffix == ".xbf" else folder / f"sample{suffix}"
            if suffix != ".xbf":
                export.translate(xbf, None, path)
            if suffix in (".xbf", ".step"):
                structure, buffers = served(path)
                retained = {}
            else:
                foreign = formats.read(path)
                structure, buffers, retained = foreign.structure, foreign.buffers, foreign.shapes
            prototype = structure["prototypes"][0]
            parts = [retained[prototype["key"]]] if prototype["key"] in retained else None
            scene = CoreScene(path, buffers, size=(64, 48), structure=structure, parts=parts)
            scene.show({"mode": "solid"})
            scene.frame("iso")
            drawn, _payloads = scene.describe(model=True)
            results = [(item["metallic"], item["roughness"], item["alpha"]) for item in drawn["draw"] if "faces" in item]
            self.assertEqual(len(results), 2, suffix)
            for actual, expected in zip(sorted(results), ((0., .8, .55), (1., .15, .55))):
                for got, want in zip(actual, expected):
                    self.assertAlmostEqual(got, want, delta=.002, msg=suffix)

    def test_material_only_face_uses_inherited_color_and_invalidates_cache(self) -> None:
        from cad._engine.formats.buffer import buffer
        from cad._engine.formats.gltf import material_of
        from cad._engine.render import finish
        from cad._engine.render.core import CoreScene, part_meshes
        from cad._engine.render.service import _paints
        from cad._engine.render.shapes import FaceGroup

        material = material_of({"pbrMetallicRoughness": {"metallicFactor": 1., "roughnessFactor": .2}})
        prototype = {"key": "pane", "color": [.2, .3, .4, .6], "faceMaterials": {"1": material}}
        mesh, _ = buffer(np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]),
                         np.array([[0, 1, 2]]))
        parts = part_meshes(prototype, mesh)
        face = next(group for group in parts.faces if isinstance(group, FaceGroup))
        self.assertIsNone(face.color, "no explicit face paint: inherit each instance")
        self.assertNotEqual(_paints(prototype), _paints({**prototype, "faceMaterials": {}}))
        colors = ([.2, .3, .4, .6], [.7, .1, .2, .9])
        structure = {"prototypes": [prototype], "instances": [
            {"prototype": 0, "color": color, "matrix": np.eye(4).flatten().tolist()} for color in colors]}
        scene = CoreScene(Path("pane.xbf"), {"pane": mesh.to_bytes()}, size=(64, 48), structure=structure,
                          parts=[parts])
        scene.show({"mode": "solid"})
        scene.frame("iso")
        drawn, _payloads = scene.describe(model=True)
        faces = [item for item in drawn["draw"] if "faces" in item]
        self.assertEqual(len(faces), 2, "one draw per instance's colour")
        for item, color in zip(faces, colors):
            made = finish.finish(color, material)
            for got, want in zip((*item["color"], item["alpha"], item["metallic"]),
                                 (*made["color"], made["alpha"], 1.0)):
                self.assertAlmostEqual(got, float(want), delta=1e-6)
            self.assertAlmostEqual(item["alpha"], color[3], delta=1e-6)


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``viewer_service.isolate``); each test still names its own engine folder.
    from tests.python.support import viewer_service

    viewer_service.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
