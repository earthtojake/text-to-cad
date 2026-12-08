"""The field renderer's browser fixtures (``packages/ui/src/renderers/field/__fixtures__``) are what gsl writes now.

The browser suite draws the payloads gsl wrote for its fixture models, committed so that suite needs no Python.
They are held to a fresh read here: a change to a model, to the payload's shape or to the pinned omega-core
regenerates them (``make_fixtures.py``).
"""

from __future__ import annotations

import importlib.util
import json
import unittest

from tests.python.support.paths import REPO_ROOT, add_repo_path

add_repo_path("packages/cad/src")

FIXTURES = REPO_ROOT / "packages" / "ui" / "src" / "renderers" / "field" / "__fixtures__"
HAS_OMEGA = importlib.util.find_spec("omega_core") is not None


@unittest.skipUnless(HAS_OMEGA, "needs omega-core's gsl (cad[omega]: macOS and Linux)")
class TheBrowserFixturesAreCurrent(unittest.TestCase):
    def test_the_committed_fields_are_what_gsl_writes_now(self) -> None:
        spec = importlib.util.spec_from_file_location("field_fixtures", FIXTURES / "make_fixtures.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        payloads = module.fixture_payloads()
        self.assertEqual(set(payloads), set(module.MODELS))
        regenerate = "regenerate with packages/ui/src/renderers/field/__fixtures__/make_fixtures.py"
        for name, payload in payloads.items():
            committed = FIXTURES / f"{name}.field.json"
            self.assertEqual(json.loads(committed.read_text(encoding="utf-8")), payload, f"{committed.name} is stale: {regenerate}")
        self.assertEqual(sorted(path.name for path in FIXTURES.glob("*.field.json")),
                         sorted(f"{name}.field.json" for name in module.MODELS), f"a fixture no model writes: {regenerate}")

    def test_the_ball_is_a_ball_whose_radius_is_a_slider(self) -> None:
        ball = json.loads((FIXTURES / "ball.gsl.field.json").read_text(encoding="utf-8"))
        self.assertEqual([(s["value"], s["min"], s["max"]) for s in ball["sliders"]], [(8, 2, 15)])
        self.assertEqual(ball["region"], [-20, -20, -20, 20, 20, 20])
        self.assertFalse(ball["timed"])

    def test_the_pulse_reads_its_clock(self) -> None:
        pulse = json.loads((FIXTURES / "pulse.gsl.field.json").read_text(encoding="utf-8"))
        self.assertTrue(pulse["timed"])
        self.assertEqual([uniform["name"] for uniform in pulse["uniforms"]], ["time"])
        self.assertEqual(pulse["sliders"], [])


    def test_the_pair_returns_two_named_bodies_one_sized_by_a_count(self) -> None:
        pair = json.loads((FIXTURES / "pair.gsl.field.json").read_text(encoding="utf-8"))
        self.assertEqual(pair["bodies"], [{"index": 1, "name": "left"}, {"index": 2, "name": "right"}])
        self.assertEqual([(s["name"], s["integer"]) for s in pair["sliders"]], [("r", False), ("n", True)])
        # Framed by the ball and the cube (x from -15 to 15), not the @scene box; their union asks which bodies are shown.
        self.assertEqual([round(value) for value in pair["bounds"]], [-15, -6, -6, 15, 6, 6])
        self.assertIn("bool gsl_isShapeVisible(uint shapeIndex)", pair["code"])
        self.assertEqual(pair["entry"], {"field": "gsl_field", "march": "gsl_march"})

    def test_the_tinted_pair_wears_its_own_colours_and_one_its_own_material(self) -> None:
        tinted = json.loads((FIXTURES / "tinted.gsl.field.json").read_text(encoding="utf-8"))
        self.assertEqual(tinted["bodies"], [{"index": 1, "name": "warm"}, {"index": 2, "name": "cool"}])
        self.assertEqual(tinted["entry"], {"field": "gsl_field", "march": "gsl_march", "color": "cad_bodyColor",
                                           "material": "cad_bodyMaterial"})
        self.assertIn("vec4 cad_bodyColor(vec3 ", tinted["code"])
        self.assertIn("gsl_material cad_bodyMaterial(vec3 ", tinted["code"])
        self.assertEqual([s["name"] for s in tinted["sliders"]], ["r"])


if __name__ == "__main__":
    unittest.main()
