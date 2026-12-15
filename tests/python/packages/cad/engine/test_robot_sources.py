"""A URDF is read once, in the engine (``cad._engine.urdf_source``, the one articulation of
``cad._engine.robot_model``), and the stills (``cad._engine.formats.robot``: ``cad snapshot``'s) are a view of that
read: every link frame at rest, and every joint -- its type, its links, its anchor, its axis, its range -- is the
engine's. (The viewer's page resolves a robot itself, held to the engine's record by its own fixtures.)

The fixtures are made here, small, in a folder of the test's own.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from cad._engine import urdf_source
from cad._engine.formats.robot import read_robot

# A turret, an arm on a tilted shoulder, a slide on it with a mimic twin, a tool fixed to the slide, and
# a link mesh: rpy origins all the way down, an axis that is no unit vector.
URDF = """<?xml version="1.0"?>
<robot name="rig">
  <link name="base"><visual><origin xyz="0 0 0.01"/><geometry><box size="0.3 0.2 0.02"/></geometry></visual></link>
  <link name="turret"><visual><geometry><mesh filename="meshes/tet.stl" scale="0.001 0.001 0.001"/></geometry></visual></link>
  <link name="arm"><visual><origin xyz="0.06 0 0" rpy="0 1.5707963 0"/><geometry><cylinder radius="0.01" length="0.12"/></geometry></visual></link>
  <link name="slider"><visual><geometry><sphere radius="0.015"/></geometry></visual></link>
  <link name="twin"/>
  <link name="tool"/>
  <joint name="spin" type="continuous"><parent link="base"/><child link="turret"/><origin xyz="0.05 -0.02 0.02" rpy="0 0 0.3"/><axis xyz="0 0 1"/></joint>
  <joint name="lift" type="revolute"><parent link="turret"/><child link="arm"/><origin xyz="0 0 0.06" rpy="0.2 -0.1 0"/><axis xyz="0 1 0.2"/><limit lower="-1.2" upper="1.4" effort="1" velocity="1"/></joint>
  <joint name="reach" type="prismatic"><parent link="arm"/><child link="slider"/><origin xyz="0.12 0 0" rpy="0 0 0.5"/><axis xyz="1 0 0"/><limit lower="-0.02" upper="0.05" effort="1" velocity="1"/></joint>
  <joint name="mirror" type="prismatic"><parent link="arm"/><child link="twin"/><origin xyz="0.08 0 0.015"/><axis xyz="1 0 0"/><limit lower="-0.05" upper="0.02" effort="1" velocity="1"/><mimic joint="reach" multiplier="-1"/></joint>
  <joint name="mount" type="fixed"><parent link="slider"/><child link="tool"/><origin xyz="0.02 0.01 0" rpy="0.4 0 0.2"/></joint>
</robot>
"""


def _stl(path: Path) -> None:
    """A tetrahedron, millimetres, as ASCII STL."""
    corners = [(0, 0, 0), (40, 0, 0), (0, 40, 0), (0, 0, 40)]
    faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    facets = "".join("facet normal 0 0 0\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in
                                                                  (corners[i] for i in face)) + "endloop\nendfacet\n"
                     for face in faces)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"solid tet\n{facets}endsolid tet\n", encoding="ascii")


class OneSourceTwoViews(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="robot-sources-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        _stl(self.folder / "meshes" / "tet.stl")

    def write(self, name: str, text: str) -> Path:
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return path

    def assert_one_source(self, path: Path, articulation) -> None:
        robot = read_robot(path)
        engine = {name: np.asarray(frame, float) for name, frame in articulation.links.items()}
        self.assertEqual(list(robot.links), list(engine))
        for name, frame in engine.items():
            with self.subTest(link=name):
                np.testing.assert_allclose(robot.links[name], frame, atol=1e-12)
        # The stills place every link where the engine does at the opening pose (their millimetres).
        opened = robot.placements(robot.opening())
        for name, frame in engine.items():
            moved = opened[name].copy()
            moved[:3, 3] /= 1000
            np.testing.assert_allclose(moved, frame, atol=1e-9, err_msg=name)

        stills = {joint.name: joint for joint in robot.joints}
        for joint in articulation.joints:
            with self.subTest(joint=joint.name):
                if joint.parent:  # a joint to the world holds its child where it is, in the stills
                    held = stills[joint.name]
                    self.assertEqual((held.type, held.parent, held.child, held.mimic), (joint.type, joint.parent, joint.child,
                                                                                        joint.mimic))
                    np.testing.assert_allclose(held.frame, np.asarray(joint.frame, float), atol=1e-12)
                    self.assertEqual((held.lower, held.upper), (joint.lower, joint.upper))
                if joint.type == "fixed":
                    continue
                np.testing.assert_allclose(stills[joint.name].axis, joint.axis, atol=1e-12)
                self.assertAlmostEqual(np.linalg.norm(joint.axis), 1.0)

    def test_a_urdf_is_one_read_the_stills_view(self) -> None:
        path = self.write("rig.urdf", URDF)
        articulation = urdf_source.read_urdf(path)
        self.assertEqual(articulation.root, "base")
        self.assertEqual(articulation.joints[3].mimic, ("reach", -1.0, 0.0))
        (turret,) = articulation.visuals["turret"]
        self.assertEqual(turret.shape, ("file", (self.folder / "meshes" / "tet.stl").resolve(), [0.001, 0.001, 0.001]))
        self.assert_one_source(path, articulation)


if __name__ == "__main__":
    unittest.main()
