"""Static body loads: a cantilever under its own weight against beam theory, and an accelerated part.

The beam is a build123d box written to a temporary STEP: 100 mm long, 6 x 6 mm
steel, clamped at x = 0. Its own weight is a uniform load q = ρ g A, so the
tip deflects w = q L^4 / (8 E I) (shear adds under half a percent at this
slenderness). Accelerating the part up at 1 g loads it exactly as gravity
down does, and the reactions carry the weight.
"""

from __future__ import annotations

import unittest

from tests.python.support.fea_fixtures import notes, kinds, box_step, class_directory, ends, glb_extras, needs_fea, read_vtu, solve
from tests.python.support.fea_fixtures import STEEL_NUMBERS  # noqa: E402

from cad._internal.fea.materials import material_from_spec  # noqa: E402

LENGTH, SIDE = 100.0, 6.0
STEEL = material_from_spec(STEEL_NUMBERS)
G0 = 9806.65


def _tip_deflection() -> float:
    q = STEEL.density * G0 * SIDE * SIDE
    inertia = SIDE ** 4 / 12.0
    return q * LENGTH ** 4 / (8.0 * STEEL.E * inertia)


@needs_fea
class SelfWeight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = class_directory(cls)
        step = box_step(directory, "beam", (LENGTH, SIDE, SIDE), "x")
        base = {"material": STEEL_NUMBERS, "fixtures": [{"faces": [ends(step)[0]]}], "mesh": {"size_mm": 2.0}}
        cls.gravity = solve(step, directory / "gravity", {**base, "loads": [{"type": "gravity", "vector_g": [0, 0, -1]}]})
        cls.lifted = solve(step, directory / "lifted", {**base, "loads": [{"type": "acceleration", "vector_g": [0, 0, 1]}]})

    def test_the_tip_sags_as_beam_theory_says(self):
        summary = self.gravity.measurements
        self.assertAlmostEqual(summary["max_displacement_mm"] / _tip_deflection(), 1.0, delta=0.03)
        self.assertAlmostEqual(summary["max_displacement_at_mm"][0], LENGTH, delta=1e-6)

    def test_the_weight_is_applied_and_the_clamp_carries_it(self):
        import numpy as np

        weight = STEEL.density * LENGTH * SIDE * SIDE * G0
        applied, reaction = self.gravity.measurements["applied_force_N"], self.gravity.measurements["reaction_force_N"]
        self.assertAlmostEqual(applied[2] / -weight, 1.0, delta=1e-3)
        self.assertAlmostEqual(reaction[2] / weight, 1.0, delta=1e-3)
        self.assertEqual(notes(self.gravity), ())
        for res in (self.gravity, self.lifted):
            vtu = read_vtu(res.vtu)
            load_n = vtu["point_data"]["load_N"]
            react_n = vtu["point_data"]["reaction_N"]
            self.assertGreater(int(np.any(load_n != 0.0, axis=1).sum()), 10)
            for c in range(3):
                self.assertAlmostEqual(float(load_n[:, c].sum()), res.measurements["applied_force_N"][c], delta=1e-3)
                self.assertAlmostEqual(float(react_n[:, c].sum()), res.measurements["reaction_force_N"][c], delta=1e-3)

    def test_accelerating_up_loads_it_as_gravity_down(self):
        self.assertEqual(self.lifted.measurements["max_displacement_mm"], self.gravity.measurements["max_displacement_mm"])
        self.assertEqual(self.lifted.measurements["applied_force_N"], self.gravity.measurements["applied_force_N"])

    def test_the_result_echoes_the_body_load_without_faces(self):
        extras = glb_extras(self.gravity.glb)
        self.assertEqual(extras["study"]["loads"], [{"type": "gravity", "vector_g": [0.0, 0.0, -1.0]}])



BASE = {"material": STEEL_NUMBERS, "fixtures": [{"faces": ["face 1"]}], "loads": [{"faces": ["face 2"], "type": "force", "vector_N": [1, 0, 0]}]}


class StudyFile(unittest.TestCase):
    def test_body_loads_have_no_faces_and_need_a_density(self):
        from tests.python.support.fea_fixtures import value_error

        from cad._internal.fea.study import parse_study

        study = parse_study({**BASE, "loads": [{"type": "gravity", "vector_g": [0, 0, -1]}, {"type": "acceleration", "vector_g": [5, 0, 0]}]})
        self.assertEqual([load.type for load in study.body_loads], ["gravity", "acceleration"])
        self.assertEqual(study.surface_loads, ())
        self.assertEqual(study.face_refs, ("face 1",))
        self.assertEqual(study.body_accelerations, [(0.0, 0.0, -G0), (-5 * G0, -0.0, -0.0)])
        cases = [
            ({"loads": [{"type": "gravity"}]}, "loads[0].vector_g: gravity as [x, y, z] in g"),
            ({"loads": [{"type": "gravity", "vector_g": [0, 0, 0]}]}, "loads[0].vector_g: the gravity is zero"),
            ({"loads": [{"type": "gravity", "vector_g": [0, 0, -1], "faces": ["face 2"]}]}, "acts on the whole part"),
            ({"material": {"E_MPa": 1000, "nu": 0.3, "yield_MPa": 10}, "loads": [{"type": "acceleration", "vector_g": [1, 0, 0]}]},
             "a gravity or acceleration load needs the density, and Custom has none"),
        ]
        for change, fragment in cases:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, value_error(self, parse_study, {**BASE, **change}))


if __name__ == "__main__":
    unittest.main()
