#!/usr/bin/env python3

"""The surface continuity check (``cad.build123d.continuity``; its type side ``cad._internal.continuity``,
its measuring ``cad.build123d._continuity``).

Every part is built here with build123d, so the right answer is the construction's: a box's edges are
creases (G0), a fillet is tangent to its faces but not curvature continuous (G1, its curvature 1 / r against
0), a Bezier whose first three control points lie on the line it leaves eases out of it with zero curvature
(G2), two arcs of one circle extruded meet on one cylinder (G2, curvature 1 / r on both sides), and a ruled loft
through three circles kinks where its two cones meet by the cones' slopes.
"""

from __future__ import annotations

import math
import unittest
from pathlib import Path

import build123d as bd

from cad._internal import continuity as type_side
from cad._internal.refused import ArgumentRefused
from cad.build123d import _dfm_brep, continuity


def _box() -> bd.Part:
    return bd.Box(10, 10, 10)


def _filleted(radius: float = 2.0) -> bd.Part:
    return bd.fillet(bd.Box(10, 10, 10).edges(), radius)


def _eased() -> bd.Part:
    """A plate whose bottom runs straight, then eases up into a Bezier with zero curvature where they meet."""
    with bd.BuildPart() as part:
        with bd.BuildSketch():
            with bd.BuildLine():
                bd.Line((0, 0), (10, 0))
                bd.Bezier((10, 0), (13, 0), (16, 0), (20, 4), (20, 10))
                bd.Line((20, 10), (0, 10))
                bd.Line((0, 10), (0, 0))
            bd.make_face()
        bd.extrude(amount=5)
    return part.part


def _two_halves() -> bd.Solid:
    """A round bar whose side is two half cylinders, one arc each of one circle: the two faces meet along two
    lines, curvature 1 / 5 on both sides."""
    arcs = [bd.Edge.make_three_point_arc((5, 0, 0), (0, 5, 0), (-5, 0, 0)),
            bd.Edge.make_three_point_arc((-5, 0, 0), (0, -5, 0), (5, 0, 0))]
    return bd.Solid.extrude(bd.Face(bd.Wire(arcs)), bd.Vector(0, 0, 10))


def _loft(ruled: bool) -> bd.Part:
    sections = [bd.Plane.XY.offset(z) * bd.Circle(r) for z, r in ((0, 10), (40, 12), (80, 10))]
    return bd.loft(sections, ruled=ruled)


def _classes(result) -> dict[str, int]:
    return {kind: count for kind, count in result.measurements["edges"]["by_class"].items() if count}


class ClassesTest(unittest.TestCase):
    def test_a_box_is_creases_drawn_on_purpose_g0_and_judged_by_no_finding(self) -> None:
        result = continuity(_box())
        self.assertEqual((result.status, result.findings), ("ok", ()))
        self.assertEqual(_classes(result), {"G0": 12})
        edges = result.measurements["edges"]
        self.assertEqual((edges["count"], edges["smooth_looking"], edges["seams"], edges["free"]), (12, 0, 0, 0))
        for item in edges["items"]:
            self.assertAlmostEqual(item["kink_deg"], 90.0, places=6)
            self.assertEqual(item["declared"], "C0")
            self.assertFalse(item["smooth_looking"])
            # a jump in curvature means nothing where the faces kink: not measured, by its nature
            self.assertIsNone(item["curvature_jump_ratio"])
            self.assertIn("curvature_jump_ratio", item["not_applicable"])
        self.assertTrue(result.summary.startswith("OK shape: continuity of 12 edge(s)"), result.summary)

    def test_a_fillet_is_tangent_g1_its_curvature_jumping_one_over_its_radius(self) -> None:
        result = continuity(_filleted(2.0))
        self.assertEqual((result.status, _classes(result)), ("ok", {"G1": 48}))
        for item in result.measurements["edges"]["items"]:
            self.assertLess(item["kink_deg"], 1e-6)
            self.assertAlmostEqual(item["curvature_jump_per_mm"], 0.5, places=6)
            self.assertAlmostEqual(item["curvature_jump_ratio"], 1.0, places=6)
            self.assertEqual(sorted(abs(k) for k in item["curvature_per_mm"]), [0.0, 0.5])
            self.assertTrue(item["smooth_looking"])
            self.assertEqual(item["declared"], "G1")

    def test_a_bezier_eased_out_of_a_line_is_g2(self) -> None:
        result = continuity(_eased())
        self.assertEqual(_classes(result), {"G0": 11, "G2": 1})
        (eased,) = [item for item in result.measurements["edges"]["items"] if item["class"] == "G2"]
        self.assertLess(eased["kink_deg"], 1e-6)
        self.assertLess(eased["curvature_jump_ratio"], 1e-6)
        # G2 by the measure, though the kernel keeps no more than G1 on the edge: said beside it, never instead
        self.assertEqual(eased["declared"], "G1")

    def test_two_faces_of_one_cylinder_are_g2_where_both_curve(self) -> None:
        result = continuity(_two_halves(), require="G2")
        self.assertEqual((result.status, _classes(result)), ("ok", {"G0": 4, "G2": 2}))
        for line in result.measurements["edges"]["items"][-2:]:
            self.assertEqual((line["class"], [round(abs(k), 9) for k in line["curvature_per_mm"]]), ("G2", [0.2, 0.2]))

    def test_a_smooth_loft_is_one_face_and_its_seam_is_none(self) -> None:
        edges = continuity(_loft(ruled=False)).measurements["edges"]
        # its side is one face: the caps' rims alone are shared, and the side's seam lies inside one surface
        self.assertEqual((edges["count"], edges["by_class"]["G0"], edges["seams"]), (2, 2, 1))

    def test_an_open_surface_has_free_edges_and_no_shared_one(self) -> None:
        result = continuity(bd.Face.make_rect(10, 10))
        self.assertEqual((result.status, result.measurements["edges"]["count"], result.measurements["edges"]["free"]),
                         ("ok", 0, 4))
        self.assertIn("no edge is shared by two faces", result.summary)


class FindingsTest(unittest.TestCase):
    def test_a_ruled_loft_kinks_where_it_looks_smooth_a_hidden_kink(self) -> None:
        result = continuity(_loft(ruled=True))
        self.assertEqual(result.status, "ok")  # a warning: said, not failed
        (finding,) = result.findings
        expected = 2 * math.degrees(math.atan(2 / 40))  # each cone leans 2 mm in 40
        self.assertEqual((finding.severity, finding.code, finding.rule, finding.unit, finding.op),
                         ("warning", "continuity.hidden_kink", "continuity.hidden_kink", "deg", "max"))
        self.assertAlmostEqual(finding.value, expected, places=6)
        self.assertEqual(finding.limit, 0.5)
        # its edge first, then its two faces, as a manufacturing check's corner names them
        self.assertEqual(len(finding.refs), 3)
        self.assertTrue(finding.refs[0].startswith("edge ") and finding.location == finding.refs[0])
        self.assertTrue(all(ref.startswith("face ") for ref in finding.refs[1:]))
        self.assertEqual(result.measurements["edges"]["items"][0]["location"], finding.location)  # the most suspect first
        self.assertAlmostEqual(result.measurements["edges"]["worst_hidden_kink_deg"], expected, places=6)
        self.assertIn("worst hidden kink 5.725 deg", result.summary)

    def test_strict_fails_on_the_warning(self) -> None:
        result = continuity(_loft(ruled=True), strict=True)
        self.assertEqual(result.status, "failed")
        self.assertIn("strict: a warning fails", result.summary)

    def test_a_kink_past_smooth_below_is_a_crease_on_purpose(self) -> None:
        result = continuity(_loft(ruled=True), smooth_below=5.0)
        self.assertEqual((result.status, result.findings), ("ok", ()))

    def test_require_g2_fails_every_fillet_and_g1_passes_them(self) -> None:
        failed = continuity(_filleted(), require="G2")
        self.assertEqual(failed.status, "failed")
        codes = [finding.code for finding in failed.findings]
        # eight findings of the rule, then one counting the other forty at the report
        self.assertEqual(codes, ["continuity.below_required"] * 9)
        self.assertEqual(failed.findings[-1].location, "measurements.edges")
        self.assertEqual(len(failed.findings[-1].items), 40)
        self.assertEqual((failed.findings[0].unit, failed.findings[0].limit), ("ratio", 0.05))
        self.assertIn("failed: continuity.below_required x48", failed.summary)
        self.assertEqual(continuity(_filleted(), require="g1").status, "ok")
        self.assertEqual(continuity(_eased(), require="G2").status, "ok")

    def test_require_g1_makes_a_hidden_kink_an_error(self) -> None:
        result = continuity(_loft(ruled=True), require="G1")
        self.assertEqual([(f.severity, f.code) for f in result.findings], [("error", "continuity.below_required")])
        self.assertEqual(result.status, "failed")


class RefsTest(unittest.TestCase):
    def test_refs_name_the_edge_and_the_two_faces_of_a_labelled_part(self) -> None:
        plate = _filleted()
        plate.label = "plate"
        result = continuity(bd.Compound(children=[plate], label="kit"))
        item = result.measurements["edges"]["items"][0]
        self.assertTrue(item["location"].startswith("plate/edge "), item["location"])
        part = _dfm_brep.parts_of(bd.Compound(children=[plate], label="kit")).parts[0]
        edge = part.edges()[int(item["location"].rsplit(" ", 1)[1]) - 1]
        faces = [part.faces()[int(ref.rsplit(" ", 1)[1]) - 1] for ref in item["faces"]]
        # the ref is the edge the two faces share, by the ordinals the engine names them by
        for face in faces:
            self.assertTrue(any(edge.wrapped.IsSame(other.wrapped) for other in face.edges()))


class AlongTest(unittest.TestCase):
    def test_along_lists_every_sample_of_every_edge_for_a_viewer(self) -> None:
        result = continuity(_filleted(), along=True, samples=5)
        items = result.measurements["edges"]["items"]
        self.assertEqual(len(items), 48)
        row = items[0]["along"][0]
        self.assertEqual(sorted(row), ["class", "curvature_per_mm", "gap_mm", "kink_deg", "normals", "xyz"])
        self.assertEqual((len(items[0]["along"]), len(row["normals"]), row["class"]), (5, 2, "G1"))
        self.assertNotIn("along", continuity(_filleted()).measurements["edges"]["items"][0])


class OptionsTest(unittest.TestCase):
    def test_defaults_resolve_and_are_kept_in_the_report(self) -> None:
        self.assertEqual(type_side.options(), type_side.DEFAULTS)
        result = continuity(_box(), angle_tolerance=1)
        self.assertEqual(result.measurements["tolerances"]["angle_tolerance"], 1.0)

    def test_values_out_of_range_or_of_another_kind_are_refused_by_name(self) -> None:
        for given, said in (({"angle_tolerance": 0}, "angle_tolerance"), ({"samples": 0}, "samples"),
                            ({"samples": 2.5}, "--samples"), ({"along": "yes"}, "--along"),
                            ({"require": "G3"}, "require"), ({"smooth_below": 180}, "smooth_below"),
                            ({"angle_tolerance": 20}, "angle_tolerance"), ({"kink": 1}, "kink")):
            with self.subTest(given=given), self.assertRaisesRegex(ArgumentRefused, said):
                type_side.options(**given)

    def test_what_is_no_shape_is_refused(self) -> None:
        with self.assertRaisesRegex(ArgumentRefused, "build123d shape"):
            continuity("box.step")


class FinishTest(unittest.TestCase):
    def _report(self, items, unmeasured=()):
        by_class = {kind: sum(1 for item in items if item["class"] == kind) for kind in type_side.CLASSES}
        return {"source": {"document": "p"}, "unmeasured": list(unmeasured),
                "edges": {"items": items, "count": len(items), "by_class": by_class, "smooth_looking": 0}}

    def test_an_edge_not_measured_is_not_checked_never_a_pass(self) -> None:
        result = type_side.finish(Path("p"), self._report([], ["p/edge 3"]), type_side.options())
        self.assertEqual((result.status, result.reason, result.ok), ("not_checked", "continuity_unmeasured", False))
        self.assertEqual(result.findings[0].refs, ["p/edge 3"])
        self.assertTrue(result.summary.startswith("NOT CHECKED p: continuity_unmeasured x1"), result.summary)

    def test_an_error_wins_over_what_was_not_measured(self) -> None:
        gap = {"location": "p/edge 1", "faces": ["p/face 1", "p/face 2"], "class": "open", "gap_mm": 0.2,
               "kink_deg": 0.0, "smooth_looking": True, "xyz": [0, 0, 0]}
        result = type_side.finish(Path("p"), self._report([gap], ["p/edge 3"]), type_side.options())
        self.assertEqual(result.status, "failed")
        self.assertEqual([f.code for f in result.findings], ["continuity_unmeasured", "continuity.open"])
        self.assertIn("; not checked: continuity_unmeasured x1", result.summary)


if __name__ == "__main__":
    unittest.main()
