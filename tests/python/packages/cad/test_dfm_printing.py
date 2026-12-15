#!/usr/bin/env python3

"""3D printing's check of exact geometry (``cad.build123d._dfm_printing``), its numpy measures
(``cad._internal.meshops_printing``) and its rules (``cad._internal.dfm.printing``).

Every part is built here with build123d, so each figure is the construction's: a tunnel 8 mm wide is a
bridge of 8 mm because it was cut that way, a 30 deg underside is 30 deg because it was drawn so, a void
of 24 mm a side holds 13824 mm3. A regression shows as a disagreement with the model.
"""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import build123d as bd
import numpy as np

import cad
from cad._internal import manufacturing
from cad._internal import meshops_printing as mo
from cad._internal.dfm import printing as rules
from cad.build123d import _dfm_brep as brep
from cad.build123d import _dfm_printing as measured
from tests.python.support import operations
from tests.python.support import shape_checks


def _dfm(path, process: str = "printing", candidates: bool = False, **given):
    """A mesh's check measured in this process and finished as the command's check finishes it. These tests are of
    the measurement: ``cad dfm`` measures an STL in a process of its own, held to a check's limits -- a second a
    check, and out of a test's reach to patch."""
    resolved = manufacturing.options("stl", process, given, candidates=candidates)
    found = manufacturing._measured_here({"type": "stl", "source": str(path), "process": process,
                                          "resolved": resolved, "candidates": candidates})
    if "unmeasured" in found:
        return manufacturing.not_checked(Path(path), found["unmeasured"]["message"], found["unmeasured"]["code"])
    return manufacturing.finish(Path(path), {"process": process, **found["measured"]["report"]}, process,
                                found["measured"]["resolved"], candidates)

A = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)


def check(shape, name: str, **options):
    shape.label = name
    result = shape_checks.printing(shape, **options)
    json.dumps(result.measurements, allow_nan=False)
    return result


def _labelled(shape, name: str):
    shape.label = name
    return shape


def items(result, family: str, **match) -> list[dict]:
    return [item for item in result.measurements[family]["items"]
            if all(item.get(key) == value for key, value in match.items())]


def near(result, family: str, xyz, within: float = 1.0, **match) -> dict:
    found = [item for item in items(result, family, **match)
             if np.linalg.norm(np.array(item["xyz"]) - np.array(xyz)) <= within]
    assert found, f"no {family} item near {xyz} in {result.measurements[family]['items'][:6]}"
    return found[0]


def codes(result) -> list[str]:
    return [finding.code for finding in result.findings]


def outcome(result, rule: str) -> list[dict]:
    return [o for o in result.measurements["rules"]["outcomes"] if o["rule"] == rule]


def wedge(angle: float, length: float = 30.0, width: float = 12.0):
    """A cantilever whose underside rises at ``angle`` from the plate."""
    h = length * math.tan(math.radians(angle))
    return bd.Rotation(90, 0, 0) * bd.extrude(bd.make_face(bd.Polyline((0, 0), (length, h), (0, h), (0, 0))), width)


def tunnel(width: float = 8.0):
    """A block on two legs: its ceiling a bridge ``width`` wide."""
    return bd.Box(30, 20, 12, align=A) - bd.Box(width, 40, 6, align=A)


def tee():
    """A 10 x 10 post 20 tall under a 30 x 10 slab: two 10 mm cantilevers, 6000 mm3 under them."""
    return bd.Box(10, 10, 20, align=A) + bd.Pos(0, 0, 20) * bd.Box(30, 10, 2, align=A)


class OverhangTest(unittest.TestCase):
    def test_a_plane_reads_its_exact_angle_and_needs_support_under_the_limit(self) -> None:
        result = check(wedge(30.0), "wedge")
        slope = items(result, "overhangs", kind="slope")[0]
        self.assertAlmostEqual(slope["angle_deg"], 30.0, places=6)
        self.assertAlmostEqual(slope["area_below_limit_mm2"], 12 * 30 / math.cos(math.radians(30)), places=3)
        self.assertIn("printing.overhang_angle", codes(result))
        overhang = next(f for f in result.findings if f.code == "printing.overhang_angle")
        self.assertEqual(overhang.severity, "warning", "support is a warning, not a failure")
        # one cause, one finding: the rule judges the face, the area's fact is its sum, naming the rule
        total = next(f for f in result.findings if f.code == "overhangs")
        self.assertEqual(total.severity, "info")
        self.assertIn("printing.overhang_angle judges each", total.message)
        self.assertEqual({f.code for f in result.findings if f.severity == "error"}, set())
        knife = next(f for f in result.findings if f.code == "printing.knife_edge")
        self.assertEqual(knife.severity, "warning", "the 30 deg tip is a knife, reported once: it prints rounded")
        self.assertIn("the tip prints rounded", knife.message)
        self.assertTrue(knife.source.startswith("cad, its own figure"), knife.source)  # no publisher's

    def test_the_overhang_rule_follows_the_angle_limit_given(self) -> None:
        # a 50 deg underside: over FDM's cited 45, under a printer's 55 given; a 30 deg one passes a 25 given
        for angle, given, failed, limit in ((50.0, None, False, 45.0), (50.0, 55.0, True, 55.0),
                                            (30.0, 25.0, False, 25.0)):
            result = check(wedge(angle), "wedge") if given is None else check(wedge(angle), "wedge", angle_limit=given)
            [judged] = [o for o in outcome(result, "printing.overhang_angle") if o["status"] in ("passed", "failed")]
            self.assertEqual((judged["status"] == "failed", judged["limit"]), (failed, limit), (angle, given))
            self.assertEqual("printing.overhang_angle" in codes(result), failed)

    def test_powder_holds_every_overhang(self) -> None:
        result = check(wedge(30.0), "wedge", technology="sls")
        self.assertNotIn("printing.overhang_angle", codes(result))
        self.assertNotIn("overhangs", codes(result))
        self.assertEqual({o["status"] for o in outcome(result, "printing.overhang_angle")}
                         - {"not_evaluated", "not_applicable"}, set())

    def test_a_ceiling_carried_on_both_sides_is_a_bridge_of_its_span(self) -> None:
        result = check(tunnel(8.0), "tunnel")
        bridge = items(result, "bridges", kind="bridge")[0]
        self.assertAlmostEqual(bridge["length_mm"], 8.0, places=4)
        self.assertEqual(bridge["supporting_edges"], 2)
        self.assertEqual(items(result, "overhangs", location=bridge["location"])[0]["kind"], "bridge")
        self.assertIn("printing.bridge_length", codes(result), "Hubs's 5 mm FDM bridge")
        self.assertNotIn("printing.overhang_angle", codes(result), "a bridge is no overhang FDM supports")
        metal = check(tunnel(8.0), "tunnel", technology="pbf")
        self.assertIn("printing.overhang_angle", codes(metal), "metal supports every ceiling")

    def test_a_slab_past_its_post_is_a_cantilever_of_its_reach(self) -> None:
        result = check(tee(), "tee", technology="sla")
        cantilever = items(result, "bridges", kind="cantilever")[0]
        self.assertAlmostEqual(cantilever["length_mm"], 10.0, places=4)
        self.assertIn("printing.cantilever_length", codes(result), "Hubs SLA: under 1 mm unsupported")

    def test_a_flat_too_small_to_need_support_is_no_overhang(self) -> None:
        # a 45 deg chamfer cut 0.01 mm short of the corner (chamfer(10) fails): a 0.01 mm ledge, 0.2 mm2
        mushroom = bd.Box(10, 10, 20, align=A) + bd.Pos(0, 0, 20) * bd.Box(30, 30, 12, align=A)
        inner = mushroom.edges().filter_by(lambda e: abs(e.center().Z - 20) < 1e-6 and e.length < 11)
        result = check(bd.chamfer(inner, 9.99, 9.99), "mushroom")
        ledge = items(result, "overhangs", kind="cantilever")[0]
        self.assertFalse(ledge["counted"])
        self.assertLess(ledge["reach_mm"], measured.OVERHANG_REACH_MM)
        self.assertNotIn("printing.overhang_angle", codes(result))
        self.assertEqual(result.measurements["overhangs"]["down_facing_area_below_limit_mm2"], 0.0)
        self.assertTrue(result.ok)

    def test_a_45_deg_chamfer_is_at_the_limit_whatever_its_rounding(self) -> None:
        # bd.chamfer's 45 deg faces read 44.999999999999936 along one axis and 45.000000000000014 along the other
        block = bd.chamfer(bd.Box(60, 30, 5, align=A).edges().group_by(bd.Axis.Z)[0], 0.6)
        chamfers = [item for item in items(check(block, "block"), "overhangs") if item["angle_deg"] == 45.0]
        self.assertEqual(len(chamfers), 4)
        self.assertEqual([item["area_below_limit_mm2"] for item in chamfers], [0.0] * 4)
        result = check(block, "block")
        self.assertNotIn("plate_edge_round", codes(result), "the 45 deg chamfer is the cure, not a sagging edge")
        # a 45 deg underside turned about Z: no support either way (the raster's triangles at the limit)
        slope = bd.extrude(bd.Plane.XZ * bd.Polygon((0, 0), (10, 0), (10, 10), (30, 30), (30, 35), (0, 35), align=None), -20)
        for turn in (0, 10, 33):
            turned = check(bd.Rotation(0, 0, turn) * slope, "slope")
            self.assertEqual(turned.measurements["support_volume"]["estimated_support_volume_mm3"], 0.0, turn)

    def test_support_fills_the_columns_under_what_needs_it(self) -> None:
        support = check(tee(), "tee").measurements["support_volume"]
        self.assertAlmostEqual(support["estimated_support_volume_mm3"], 2 * 10 * 10 * 20, delta=1.0)
        self.assertAlmostEqual(support["support_contact_mm2"], 200.0, delta=1.0)


class UnsampledFaceTest(unittest.TestCase):
    """A face the kernel lays no sample on (its triangulation failed) is no crash: its span is said not
    measured, and the overhangs and bridges families measure every other face."""

    def test_a_ceiling_with_no_sample_is_said_not_measured(self) -> None:
        from unittest import mock

        real = brep.samples

        def none_under_the_slab(face, count=64, deflection=None):
            box = face.bounding_box()
            if abs(box.min.Z - 20.0) < 1e-6 and abs(box.max.Z - 20.0) < 1e-6:
                return []  # the slab's undersides
            return real(face, count, deflection)

        with mock.patch.object(measured.brep, "samples", none_under_the_slab):
            result = check(tee(), "tee")
        self.assertFalse(result.measurements.get("partial_sections"))
        ceilings = [item for item in result.measurements["bridges"]["items"] if item.get("unmeasured")]
        self.assertTrue(ceilings)
        self.assertTrue(all(item["length_mm"] is None and item["reach_mm"] is None for item in ceilings))
        self.assertNotIn("measurement_failed", codes(result))


class ClassifiedAlikeTest(unittest.TestCase):
    """A pin, a slot, a clearance and a skin are the same thing on exact geometry as on a mesh."""

    def test_a_pin_is_a_wall_joined_on_one_side(self) -> None:
        # 0.5 mm across: under FDM's wall minimum, which is its floor (a mesh reads it so); the pins' rule adds
        # its guide's own figure
        pin = bd.Box(20, 20, 3, align=A) + bd.Pos(0, 0, 3) * bd.Cylinder(0.25, 10, align=A)
        result = check(pin, "pin")
        failed = {f.code: f.severity for f in result.findings if f.rule}
        self.assertEqual(failed, {"printing.wall_unsupported": "error", "printing.pin_diameter": "warning"})
        wall = min(items(result, "wall_thickness"), key=lambda item: item["thickness_mm"])
        self.assertAlmostEqual(wall["thickness_mm"], 0.5, delta=1e-6)
        self.assertEqual((wall["supported"], wall["joined_sides"]), (False, 1))

    def test_what_lies_between_two_solids_of_one_part_is_a_clearance(self) -> None:
        pair = bd.Compound([bd.Box(10, 10, 10, align=A), bd.Pos(10.2, 0, 0) * bd.Box(10, 10, 10, align=A)])
        result = check(pair, "pair", technology="sls")
        self.assertEqual(result.measurements["gaps"]["items"], [], "no slot of one body")
        (between,) = items(result, "clearances")
        self.assertAlmostEqual(between["distance_mm"], 0.2, delta=1e-6)
        self.assertEqual(between["parts"], ["pair (solid 1)", "pair (solid 2)"])
        self.assertEqual({f.code: f.severity for f in result.findings if f.rule}, {"printing.clearance": "warning"})
        self.assertIn("several_solids", codes(result))

    def test_a_v_groove_is_a_slot_only_where_its_flanks_face_each_other(self) -> None:
        # a thread's 60 deg V, 0.5 mm across its root: its flanks look past each other -- a notch, no slot; the
        # same root between flanks 20 deg apart is a slot
        def grooved(angle: float):
            half = 0.25 + 3 * math.tan(math.radians(angle / 2))
            groove = bd.extrude(bd.make_face(bd.Polyline((-0.25, 0), (0.25, 0), (half, 3), (-half, 3), (-0.25, 0))), 20)
            return bd.Box(30, 20, 10, align=A) - bd.Pos(0, 10, 7) * bd.Rotation(90, 0, 0) * groove

        self.assertEqual(check(grooved(60), "thread", technology="sls").measurements["gaps"]["items"], [])
        (slot,) = items(check(grooved(20), "slot", technology="sls"), "gaps")
        self.assertAlmostEqual(slot["gap_mm"], 0.5, delta=0.02)

    def test_fdm_s_two_beads_are_a_standing_wall_s_and_a_skin_is_judged_by_its_layers(self) -> None:
        def tray(floor: float):
            return bd.Box(40, 30, 10, align=A) - bd.Pos(0, 0, floor) * bd.Box(36, 26, 10, align=A)

        # a 0.6 mm floor is three 0.2 mm layers: no wall of two beads, and no failure; so is its STL's
        result = check(tray(0.6), "tray")
        floor = min(items(result, "wall_thickness"), key=lambda item: item["thickness_mm"])
        self.assertEqual((floor["thickness_mm"], floor["lying"]), (0.6, True))
        self.assertEqual([f.code for f in result.findings if f.rule], [])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tray.stl"
            bd.export_stl(tray(0.6), str(path), tolerance=0.01)
            self.assertEqual([f.code for f in _dfm(path).findings if f.rule], [])
        # one layer alone is a recommendation, under a layer the floor; a standing wall of 0.6 mm fails as before
        for thickness, rule, severity in ((0.3, "printing.skin_layers", "warning"), (0.15, "printing.skin_layer", "error")):
            found = [(f.code, f.severity) for f in check(tray(thickness), "tray").findings if f.rule]
            self.assertEqual(found, [(rule, severity)], thickness)
        fin = bd.Box(30, 20, 3, align=A) + bd.Pos(0, 0, 3) * bd.Box(20, 0.6, 8, align=A)
        self.assertEqual([(f.code, f.severity) for f in check(fin, "fin").findings if f.rule],
                         [("printing.wall_unsupported", "error")])
        self.assertEqual([f.code for f in check(tray(0.6), "tray", technology="sls").findings if f.rule],
                         ["printing.wall_supported"], "the other technologies' minima are of every wall")


class BoundedSoundnessTest(unittest.TestCase):
    def test_a_part_past_the_self_intersection_check_s_budget_is_not_checked_and_named_once(self) -> None:
        from unittest import mock

        plates = bd.Compound(children=[_labelled(bd.Pos(30 * k, 0, 0) * bd.Box(20, 20, 3, align=A), "plate")
                                       for k in range(4)], label="rack")
        self.assertGreaterEqual(measured.SOUND_FACES, 1000, "a part of a few hundred faces is checked in full")
        with mock.patch.object(measured, "SOUND_FACES", 12):  # two plates' faces: the other two are past it
            result = check(plates, "rack")
        self.assertEqual([item["check"] for item in result.measurements["solid"]["items"]],
                         ["boolean", "boolean", "topology", "topology"])
        (said,) = [f for f in result.findings if f.code == "measurement_failed"]
        self.assertIn("plate (x2) had no self-intersection looked for", said.message)
        self.assertEqual((result.status, result.ok), ("not_checked", False))
        self.assertEqual(check(plates, "rack").status, "ok")

    """The boolean check's face/face search is bounded: a part with a large free-form face is checked edges
    against faces (``check`` boolean_edges, said in the item), a self-intersection through an edge still found."""

    def test_a_large_free_form_part_is_checked_edges_against_faces(self) -> None:
        from unittest import mock

        a = bd.Sketch() + bd.Ellipse(20, 12)
        b = bd.Pos(3, 2, 25) * (bd.Sketch() + bd.Ellipse(12, 16))
        lofted = bd.loft([a.faces()[0], b.faces()[0]])
        with mock.patch.object(measured, "SOUND_POLES", 0):
            result = check(lofted, "loft")
            (item,) = result.measurements["solid"]["items"]
            self.assertEqual((item["check"], item["sound"]), ("boolean_edges", True))
            crossed = bd.Box(20, 20, 20) + bd.Pos(10, 0, 0) * bd.Box(20, 4, 4)  # fused: sound
            self.assertTrue(check(crossed, "box").measurements["solid"]["items"][0]["sound"])
        (item,) = check(lofted, "loft").measurements["solid"]["items"]
        self.assertEqual(item["check"], "boolean")

    def test_a_bounded_check_still_finds_a_crossing_through_an_edge_and_says_what_it_did_not_run(self) -> None:
        from unittest import mock

        a = bd.Sketch() + bd.Ellipse(20, 12)
        b = bd.Pos(3, 2, 25) * (bd.Sketch() + bd.Ellipse(12, 16))
        lofted = bd.loft([a.faces()[0], b.faces()[0]])
        with mock.patch.object(measured, "SOUND_POLES", -1):  # every part bounded, its faces' poles notwithstanding
            # two boxes in one part, their edges through each other's faces: found edges against faces
            crossing = check(bd.Compound([bd.Box(20, 20, 20), bd.Pos(12, 12, 12) * bd.Box(20, 20, 20)]),
                             "pair")
            (item,) = crossing.measurements["solid"]["items"]
            self.assertEqual((item["check"], item["sound"]), ("boolean_edges", False))
            self.assertIn("BOPAlgo_SelfIntersect", item["issues"])
            self.assertIn("not_sound", codes(crossing))
            # a box inside the loft, no edge of either meeting the other's faces: not found, and said so
            nested = check(bd.Compound([lofted, bd.Pos(0, 0, 12) * bd.Box(4, 4, 4)]), "nested")
            (item,) = nested.measurements["solid"]["items"]
            self.assertEqual((item["check"], item["sound"]), ("boolean_edges", True))
            (said,) = [f for f in nested.findings if f.code == "soundness_bounded"]
            self.assertEqual(said.severity, "warning")
            self.assertIn("edges against faces", said.message)

    def test_a_swept_free_form_face_counts_its_basis_poles(self) -> None:
        curve = bd.Spline(*[(10 + 3 * math.sin(k / 3), 0, k) for k in range(40)])
        revolved = bd.Solid.revolve(bd.Face(bd.Wire([curve, bd.Edge.make_line(curve @ 1, (0, 0, 39)),
                                                     bd.Edge.make_line((0, 0, 39), (0, 0, 0)),
                                                     bd.Edge.make_line((0, 0, 0), curve @ 0)])),
                                    360, bd.Axis.Z)
        poles = max(measured._poles(face) for face in revolved.faces())
        self.assertGreaterEqual(poles, 9 * 40)


class KnifeEdgeTest(unittest.TestCase):
    def test_an_acute_convex_edge_is_a_knife_and_a_corner_or_chamfer_is_not(self) -> None:
        result = check(wedge(30.0), "wedge")
        knife = items(result, "knife_edges")[0]
        self.assertAlmostEqual(knife["angle_deg"], 30.0, places=6)
        self.assertEqual((knife["length_mm"], knife["thickness_mm"]), (12.0, 0.0))
        self.assertAlmostEqual(knife["thin_depth_mm"], 0.8 / (2 * math.tan(math.radians(15))), places=4,
                               msg="Hubs FDM's 0.8 mm free wall reached 1.49 mm in from the edge")
        self.assertRegex(knife["location"], r"^wedge/edge \d+$")
        self.assertIn("printing.knife_edge", codes(result))
        # the sliver is the knife's, reported once: no wall item stands inside its thin depth
        self.assertNotIn("printing.wall_unsupported", codes(result))
        self.assertGreaterEqual(result.measurements["wall_thickness"]["min_mm"], 0.8)
        square = bd.chamfer(bd.Box(20, 20, 10, align=A).edges().group_by(bd.Axis.Z)[-1], 2.0)
        clean = check(square, "chamfered")
        self.assertEqual(items(clean, "knife_edges"), [], "90 deg corners and 45 deg chamfers")
        self.assertTrue(clean.ok)


class KnifeZoneTest(unittest.TestCase):
    """A knife's sliver is measured from its two flanks alone, on both paths: another face within its thin depth
    measures a wall of its own, and a face turned more than 45 deg from a ray is a corner wherever it is."""

    @staticmethod
    def both(shape, name: str) -> tuple:
        shape.label = name
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / f"{name}.stl"
            bd.export_stl(shape, str(path), tolerance=0.01)
            return check(shape, name), _dfm(path, process="printing")

    @staticmethod
    def wall_failures(result) -> list[tuple[str, float, list]]:
        return [(o["rule"], f["value"], f["xyz"]) for o in result.measurements["rules"]["outcomes"]
                if o["rule"].startswith("printing.wall") for f in o.get("failures") or ()]

    def test_a_fin_beside_a_knife_is_a_wall_of_its_own(self) -> None:
        # a 15 deg wedge (its sliver under 0.8 mm for 3.04 mm) and a 0.5 mm fin standing 1 mm from its tip
        h = 20 * math.tan(math.radians(15))
        wedge = bd.Rotation(90, 0, 0) * bd.extrude(bd.make_face(bd.Polyline((0, 0), (20, 0), (0, h), (0, 0))), 10)
        fin = bd.Pos(19, -5, 0) * bd.Box(0.5, 10, 2.5, align=(bd.Align.CENTER, bd.Align.MIN, bd.Align.MIN))
        for result in self.both(wedge + fin, "fin"):
            with self.subTest(measured_as=result.measurements["source"]["measured_as"]):
                self.assertIn("printing.knife_edge", codes(result))
                at_fin = [value for _, value, xyz in self.wall_failures(result) if abs(xyz[0] - 19) <= 0.5]
                self.assertTrue(at_fin, self.wall_failures(result))
                self.assertAlmostEqual(min(at_fin), 0.5, delta=0.02)

    def test_a_rim_whose_sides_meet_at_50_deg_reads_the_same_on_both_paths(self) -> None:
        # a ridge 4 mm tall, its sides 50 deg apart, its top 0.3 mm wide: no knife, and a ray from one side to the
        # other (no edge between them) meets a face turned 65 deg from it -- a corner, on both paths
        half = 4.0 * math.tan(math.radians(25)) + 0.15
        profile = bd.Polyline((-15, 0), (15, 0), (15, 2), (half, 2), (0.15, 6), (-0.15, 6), (-half, 2), (-15, 2),
                              (-15, 0))
        brep_result, mesh_result = self.both(bd.Rotation(90, 0, 0) * bd.extrude(bd.make_face(profile), 20), "rim")
        self.assertEqual((items(brep_result, "knife_edges"), items(mesh_result, "knife_edges")), ([], []))
        self.assertEqual((self.wall_failures(brep_result), self.wall_failures(mesh_result)), ([], []))


    def test_a_tip_at_45_deg_is_neither_a_knife_nor_a_thin_wall_on_both_paths(self) -> None:
        # a block's top meeting a slope at 44, 45 and 46 degrees: 44 is a knife, 45 the limit and 46 over it --
        # neither a knife nor a wall its tip's sliver thins, whatever the technology's minimum
        for angle, knife in ((44.0, True), (45.0, False), (46.0, False)):
            run = 20 / math.tan(math.radians(angle))
            tip = bd.extrude(bd.Plane.XZ * bd.Polygon((0, 0), (10, 0), (10 + run, 20), (0, 20), align=None), -10)
            brep_result, mesh_result = self.both(tip, "tip")
            for result in (brep_result, mesh_result, check(tip, "tip", technology="sla")):
                with self.subTest(angle=angle, measured_as=result.measurements["source"]["measured_as"],
                                  technology=result.measurements.get("technology")):
                    self.assertEqual("printing.knife_edge" in codes(result), knife)
                    self.assertEqual(self.wall_failures(result), [])

    def test_a_curved_edge_is_a_knife_over_its_stretch_under_45_deg(self) -> None:
        # a 10 mm rod cut by a plane 60 deg from its axis: the edge's angle runs from 30 deg at the low side to 150
        # at the high side, a knife where it is under 45 deg alone, its sliver no wall
        rod = bd.Cylinder(5, 30, align=A)
        cut = rod - bd.Pos(0, 0, 20) * bd.Rotation(0, 60, 0) * bd.Box(80, 80, 40, align=A)
        result = check(cut, "rod")
        [knife] = items(result, "knife_edges")
        self.assertAlmostEqual(knife["angle_deg"], 30.0, delta=0.5)
        self.assertLess(knife["length_mm"], 0.5 * knife["edge_length_mm"])
        self.assertEqual(self.wall_failures(result), [])
        self.assertIn("printing.knife_edge", codes(result))

    def test_a_knife_s_least_angle_and_its_sliver_read_alike_on_every_technology_and_its_mesh(self) -> None:
        # a 10 mm rod cut 25 deg off its axis: its edge runs from 25 deg at the tip; the least is found between
        # the samples, whatever each technology's sampling, and its STL's walls leave the tip's sliver to the knife
        # though the edge's creases run on to 60 deg (each crease its own thin depth)
        rod = bd.Cylinder(5, 60) - bd.Rotation(0, 65, 0) * bd.Box(200, 200, 40,
                                                                   align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        for technology in ("fdm", "sla", "sls"):
            [knife] = items(check(rod, "rod", technology=technology), "knife_edges")
            self.assertAlmostEqual(knife["angle_deg"], 25.0, delta=1e-3, msg=technology)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rod.stl"
            bd.export_stl(rod, str(path), tolerance=0.01, angular_tolerance=0.1)
            result = _dfm(str(path), process="printing", technology="fdm")
        self.assertEqual(self.wall_failures(result), [])
        self.assertIn("printing.knife_edge", codes(result))


class WallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cup = bd.Box(30, 30, 20, align=A) - bd.Pos(0, 0, 2) * bd.Box(28.8, 28.8, 20, align=A)
        fin = bd.Pos(40, 0, 0) * (bd.Box(20, 20, 2, align=A) + bd.Pos(0, 0, 2) * bd.Box(0.6, 15, 10, align=A))
        cls.result = check(cup + fin, "walls")

    def test_a_wall_joined_on_its_sides_is_supported_and_measured_exactly(self) -> None:
        wall = items(self.result, "wall_thickness", supported=True)[0]
        self.assertAlmostEqual(wall["thickness_mm"], 0.6, places=6)
        self.assertGreaterEqual(wall["joined_sides"], 2)
        self.assertIn("printing.wall_supported", codes(self.result))

    def test_a_wall_just_under_the_limit_fails_unrounded(self) -> None:
        part = bd.Box(20, 20, 2, align=A) + bd.Pos(0, 0, 2) * bd.Box(0.79996, 15, 10, align=A)
        result = check(part, "fin")
        fin = near(result, "wall_thickness", (0, 0, 7), 9.0, supported=False)
        self.assertAlmostEqual(fin["thickness_mm"], 0.79996, places=7)
        self.assertIn("printing.wall_unsupported", codes(result), "0.79996 mm is under 0.8, not rounded to it")

    def test_a_free_fin_is_unsupported(self) -> None:
        fin = near(self.result, "wall_thickness", (40, 0, 7), 9.0, supported=False)
        self.assertAlmostEqual(fin["thickness_mm"], 0.6, places=6)
        self.assertEqual(fin["joined_sides"], 1)
        self.assertIn("printing.wall_unsupported", codes(self.result))
        self.assertFalse(self.result.ok)

    def test_a_skin_over_a_cavity_is_supported(self) -> None:
        # 0.7 mm of material between a round cavity and the face above it: joined to the part all round, though
        # that face has no concave edge to count -- a supported wall (SLA's 0.5 mm), not a free one under 1.0 mm
        part = bd.Box(30, 30, 30) - bd.Pos(2.3, -3.1, 3.3) * bd.Sphere(11)
        result = check(part, "skin", technology="sla")
        skin = min(items(result, "wall_thickness"), key=lambda item: item["thickness_mm"])
        self.assertAlmostEqual(skin["thickness_mm"], 0.7, places=3)
        self.assertEqual((skin["supported"], skin["joined_sides"]), (True, 2))
        self.assertFalse([code for code in codes(result) if code.startswith("printing.wall")])


class ExactWallTest(unittest.TestCase):
    def test_a_face_at_45_deg_across_a_wall_is_its_far_side_in_every_placement(self) -> None:
        # a fin whose far side leans at exactly 45 degrees: a ray from its upright side lands on a face turned
        # KNIFE_DEG from it, a wall's far side however the part is turned about the plate's normal
        section = bd.make_face(bd.Polyline((0, 0), (1, 0), (11, 10), (0, 10), close=True))
        fin = bd.Box(30, 30, 2, align=A) + bd.Pos(-5, 0, 2) * bd.extrude(bd.Plane.XZ * section, 6, both=True)
        found = set()
        for turn in (0.0, 77.0, 88.0, 220.0):
            result = check(bd.Pos(11.1, -7.3, 0) * bd.Rotation(0, 0, turn) * fin, "lean")
            thinnest = min(item["thickness_mm"] for item in items(result, "wall_thickness"))
            found.add(round(thinnest, 6))
        self.assertEqual(len(found), 1, found)

    def test_a_web_between_two_holes_is_its_exact_least(self) -> None:
        # two 4 mm holes 5 mm apart: a 1 mm web the samples read wider; the gap between two 4 mm pins likewise
        plate = bd.Box(30, 20, 6, align=A) - bd.Pos(-2.5, 0, 0) * bd.Cylinder(2, 20) - bd.Pos(2.5, 0, 0) * bd.Cylinder(2, 20)
        web = min(items(check(plate, "web"), "wall_thickness"), key=lambda item: item["thickness_mm"])
        self.assertAlmostEqual(web["thickness_mm"], 1.0, places=6)
        self.assertTrue(web["refined"])
        pins = bd.Box(30, 20, 2, align=A) + bd.Pos(-1.3, 0, 2) * bd.Cylinder(2, 8, align=A) \
            + bd.Pos(3.3, 0, 2) * bd.Cylinder(2.2, 8, align=A)
        gap = min(items(check(pins, "pins"), "gaps"), key=lambda item: item["gap_mm"])
        self.assertAlmostEqual(gap["gap_mm"], 0.4, places=6)


class FeatureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        block = bd.Box(60, 20, 20, align=A)
        across = bd.Pos(-20, 0, 10) * bd.Rotation(90, 0, 0) * bd.Cylinder(5, 40)
        drop = bd.Pos(0, 0, 10) * bd.Rotation(90, 0, 0) * (
            bd.Cylinder(3, 40) + bd.Rotation(0, 0, 45) * bd.Box(4.2426, 4.2426, 40, align=(bd.Align.MIN, bd.Align.MIN,
                                                                                         bd.Align.CENTER)))
        small = bd.Pos(20, 5, 0) * bd.Cylinder(0.4, 50)
        blind = bd.Pos(20, -5, 20) * bd.Cylinder(1, 8, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
        pin = bd.Pos(25, 0, 20) * bd.Cylinder(0.75, 13.5, align=A)
        cls.part = block - across - drop - small - blind + pin
        cls.fdm = check(cls.part, "features")
        cls.pbf = check(cls.part, "features", technology="pbf")

    def test_holes_are_cylinders_round_an_axis(self) -> None:
        small = near(self.fdm, "holes", (20, 5, 10), 1.0)
        self.assertEqual((small["diameter_mm"], small["orientation"], small["through"]), (0.8, "vertical", True))
        blind = near(self.fdm, "holes", (20, -5, 16), 1.0)
        self.assertEqual((blind["depth_mm"], blind["through"]), (8.0, False))
        self.assertIn("printing.hole_diameter", codes(self.fdm))

    def test_a_horizontal_hole_needs_a_teardrop_top_above_metals_limit(self) -> None:
        across = near(self.pbf, "holes", (-20, 0, 10), 1.0)
        drop = near(self.pbf, "holes", (0, 0, 10), 1.0)
        self.assertEqual((across["orientation"], across["teardrop"], drop["teardrop"]), ("horizontal", False, True))
        self.assertAlmostEqual(drop["coverage_deg"], 270.0, places=3)
        failing = [f for f in self.pbf.findings if f.code == "printing.horizontal_hole_diameter"]
        self.assertEqual([f.location for f in failing], [across["location"]], "Protolabs: 8 mm, teardrop above")

    def test_a_horizontal_hole_is_judged_by_its_diameter_not_as_a_bridge(self) -> None:
        hole = near(self.fdm, "holes", (-20, 0, 10), 1.0)
        self.assertEqual(items(self.fdm, "overhangs", location=hole["location"])[0]["kind"], "hole")
        self.assertEqual(items(self.fdm, "bridges"), [], "an arch stands layer on layer: no span")
        self.assertNotIn("printing.horizontal_hole", codes(self.fdm), "10 mm prints unsupported")
        wide = check(bd.Box(30, 10, 25, align=A) - bd.Pos(0, 0, 12) * bd.Rotation(90, 0, 0) * bd.Cylinder(7, 20), "wide")
        finding = next(f for f in wide.findings if f.code == "printing.horizontal_hole")
        self.assertEqual(finding.severity, "warning")
        self.assertRegex(finding.hint, "teardrop")
        self.assertNotIn("pillar", finding.hint)
        self.assertNotIn("printing.bridge_length", codes(wide))

    def test_a_pin_is_a_convex_cylinder_with_its_aspect(self) -> None:
        pin = near(self.pbf, "pins", (25, 0, 26.75), 1.0)
        self.assertEqual((pin["diameter_mm"], pin["height_mm"], pin["aspect_ratio"]), (1.5, 13.5, 9.0))
        self.assertIn("printing.pin_aspect", codes(self.pbf), "Hubs metal: 8:1")
        # Hubs FDM gives pins no minimum; Xometry's FDM tips do: "Pins should be at least 1 mm in diameter" --
        # a recommendation, a warning: this 1.5 mm pin passes, a 0.8 mm one is warned
        self.assertEqual([o["status"] for o in outcome(self.fdm, "printing.pin_diameter")], ["passed"])
        thin = check(bd.Box(20, 20, 3, align=A) + bd.Pos(0, 0, 3) * bd.Cylinder(0.4, 6, align=A), "thin_pin")
        finding = next(f for f in thin.findings if f.code == "printing.pin_diameter")
        self.assertEqual(finding.severity, "warning")
        self.assertIn("Xometry", finding.source)  # where the limit comes from is the finding's own field


class DetailAndGapTest(unittest.TestCase):
    def test_embossed_and_engraved_steps_and_a_slot(self) -> None:
        base = bd.Box(60, 20, 4, align=A)
        raised = bd.Pos(-20, 0, 4) * bd.Box(2, 10, 0.5, align=A)
        groove = bd.Pos(0, 0, 4) * bd.Box(0.3, 10, 0.5, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
        slot = bd.Pos(20, 0, 4) * bd.Box(0.4, 30, 3, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
        part = base + raised - groove - slot
        sla, sls = check(part, "details", technology="sla"), check(part, "details", technology="sls")
        emboss = items(sla, "details", kind="emboss")[0]
        self.assertEqual((emboss["height_mm"], emboss["width_mm"]), (0.5, 2.0))
        engrave = near(sla, "details", (0, 0, 3.5), 6.0, kind="engrave")
        self.assertEqual((engrave["height_mm"], engrave["width_mm"]), (0.5, 0.3))
        self.assertIn("printing.engrave_width", codes(sla), "Hubs SLA: 0.4 mm wide")
        self.assertIn("printing.emboss_height", codes(sls), "Hubs SLS: 1 mm high")
        widths = sorted(item["gap_mm"] for item in items(sla, "gaps"))
        self.assertEqual(widths[:2], [0.3, 0.4])
        self.assertEqual(codes(sla).count("printing.gap"), 2, "Protolabs SLA: 0.635 mm")

    def test_a_wide_step_is_geometry_not_a_detail(self) -> None:
        # a 30 mm locating land 0.8 high and a 6 mm groove 0.5 deep: the part's shape, not text
        land = bd.Box(40, 40, 3, align=A) + bd.Pos(0, 0, 3) * bd.Box(30, 30, 0.8, align=A)
        land -= bd.Pos(0, 0, 3.8) * bd.Box(6, 20, 0.5, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
        result = check(land, "land", technology="sls")
        self.assertEqual(items(result, "details"), [])
        self.assertNotIn("printing.emboss_height", codes(result))

    def test_a_narrow_step_running_across_the_face_is_geometry_not_a_detail(self) -> None:
        # a 2 mm strip 0.2 high from one side of the block to the other (a hinge knuckle's shoulder), beside a
        # 2 mm island of the same height: only the island is raised text
        part = bd.Box(30, 10, 4, align=A) + bd.Pos(-8, 0, 4) * bd.Box(2, 10, 0.2, align=A)
        part += bd.Pos(8, 0, 4) * bd.Box(2, 4, 0.2, align=A)
        found = items(check(part, "strip", technology="sls"), "details")
        self.assertEqual([(item["kind"], item["xyz"][0] > 0) for item in found], [("emboss", True)])


    def test_a_detail_with_round_sides_is_a_detail(self) -> None:
        # a 2 mm square island with 0.4 mm corner rounds and a 2.4 mm dot, both 0.5 high, and a 0.3 mm round-ended
        # groove 0.5 deep: their sides are cylinders, and each is raised or sunk text all the same
        part = bd.Box(40, 12, 4, align=A)
        part += bd.Pos(-12, 0, 4) * bd.fillet(bd.Box(2, 2, 0.5, align=A).edges().filter_by(bd.Axis.Z), 0.4)
        part += bd.Pos(0, 0, 4) * bd.Cylinder(1.2, 0.5, align=A)
        part -= bd.Pos(12, 0, 4) * bd.extrude(bd.SlotCenterToCenter(6, 0.3), amount=-0.5)
        found = sorted((item["kind"], round(item["xyz"][0] / 12)) for item in items(check(part, "dots", technology="sls"),
                                                                                     "details"))
        self.assertEqual(found, [("emboss", -1), ("emboss", 0), ("engrave", 1)])


class AssemblyTest(unittest.TestCase):
    def test_the_least_distance_between_parts(self) -> None:
        a, b, c = bd.Box(10, 10, 10, align=A), bd.Pos(10.2, 0, 0) * bd.Box(10, 10, 10, align=A), \
            bd.Pos(0, 10, 0) * bd.Box(10, 10, 10, align=A)
        a.label, b.label, c.label = "a", "b", "c"
        result = check(bd.Compound(children=[a, b, c]), "pair", technology="mjf")
        found = {tuple(item["parts"]): item for item in result.measurements["clearances"]["items"]}
        self.assertAlmostEqual(found[("a", "b")]["distance_mm"], 0.2, places=6)
        self.assertEqual(found[("a", "c")]["kind"], "contact")
        self.assertGreaterEqual(codes(result).count("printing.clearance"), 2, "Hubs MJF: 0.9 mm printed assembled")
        clearance = next(f for f in result.findings if f.code == "printing.clearance")
        self.assertIn("print-in-place", clearance.hint)
        self.assertIn("checked by its own .xbf", clearance.hint)

    def test_an_assemblys_overhangs_are_said_to_be_measured_in_place(self) -> None:
        post, arm = bd.Box(10, 10, 20, align=A), bd.Pos(12, 0, 20) * bd.Box(14, 10, 3, align=A)
        post.label, arm.label = "post", "arm"
        result = check(bd.Compound(children=[post, arm]), "pair")
        overhangs = next(f for f in result.findings if f.code == "overhangs")
        self.assertIn("print-in-place", overhangs.message)
        self.assertRegex(overhangs.hint, "turn the part")


class TrappedTest(unittest.TestCase):
    sealed = bd.Box(30, 30, 30, align=A) - bd.Pos(0, 0, 3) * bd.Box(24, 24, 24, align=A)

    def test_one_cut_through_two_walls_is_two_exact_holes(self) -> None:
        # a 40 mm hollow, 2.5 mm walls, drained by one 3.4 mm cylinder through both: two holes of 3.4, exactly,
        # and no voxel crumb at an inner corner read as a sealed cavity
        hollow = bd.Box(40, 40, 40, align=A) - bd.Pos(0, 0, 2.5) * bd.Box(35, 35, 35, align=A)
        for diameter in (3.0, 3.4):
            drained = hollow - bd.Pos(0, 0, 20) * bd.Rotation(0, 90, 0) * bd.Cylinder(diameter / 2, 50)
            result = check(drained, "drained", technology="sls")
            cavities = items(result, "trapped_volumes")
            self.assertEqual(len(cavities), 1, cavities)
            self.assertEqual(cavities[0]["escape_hole_diameters_mm"], [diameter, diameter])
            self.assertNotIn("printing.escape_holes", codes(result))
            self.assertIn("printing.escape_hole_diameter", codes(result), "Hubs SLS: 3.5 mm")

    def test_an_inner_shell_is_a_sealed_void_measured_exactly(self) -> None:
        result = check(self.sealed, "sealed", technology="sls")
        void = items(result, "trapped_volumes")[0]
        self.assertEqual((void["exact"], void["sealed"], void["escape_holes"]), (True, True, 0))
        self.assertAlmostEqual(void["volume_mm3"], 24 ** 3, places=3)
        self.assertAlmostEqual(void["min_wall_mm"], 3.0, places=6)
        self.assertIn("printing.escape_holes", codes(result))
        self.assertFalse(result.ok, "powder sealed in is no part")
        fdm = check(self.sealed, "sealed")
        self.assertIn("internal_void", codes(fdm))
        self.assertNotIn("printing.escape_holes", codes(fdm))

    def test_a_hollow_drains_through_its_exact_holes(self) -> None:
        drained = self.sealed - bd.Pos(0, 0, -1) * bd.Cylinder(2, 5, align=A) - bd.Pos(0, 0, 26) * bd.Cylinder(1, 6, align=A)
        result = check(drained, "drained", technology="sla")
        hollow = items(result, "trapped_volumes")[0]
        self.assertEqual((hollow["sealed"], hollow["escape_holes"], hollow["escape_hole_diameters_mm"]),
                         (False, 2, [2.0, 4.0]))
        self.assertAlmostEqual(hollow["volume_mm3"], 24 ** 3, delta=0.15 * 24 ** 3)
        self.assertIn("printing.escape_hole_diameter", codes(result), "Hubs SLA: 3.5 mm")
        self.assertNotIn("printing.escape_holes", codes(result))

    def test_a_flat_hollow_behind_a_small_vent_is_a_cavity_whatever_its_shape(self) -> None:
        # 40 x 40 x 6 mm of air behind one 2 mm vent: a ball a fifth of the part across does not fit in it, and
        # it holds 9600 mm3 of powder all the same -- a cavity is air wider than its way out
        block = bd.Box(50, 50, 16) - bd.Box(40, 40, 6)
        for vent, read in ((bd.Pos(0, 0, 5) * bd.Cylinder(1, 8), "its exact hole"),
                           (bd.Pos(0, 0, 5) * bd.Box(2, 2, 8), "a square vent, its throat measured")):
            with self.subTest(opening=read):
                result = check(block - vent, "hollow", technology="sls")
                [cavity] = items(result, "trapped_volumes")
                self.assertEqual((cavity["sealed"], cavity["escape_holes"]), (False, 1))
                self.assertAlmostEqual(cavity["min_escape_hole_mm"], 2.0, delta=0.03)
                self.assertAlmostEqual(cavity["volume_mm3"], 40 * 40 * 6, delta=0.05 * 9600)
                self.assertEqual([f.severity for f in result.findings if f.code == "printing.escape_hole_diameter"],
                                 ["warning"])
                self.assertNotIn("printing.escape_holes", codes(result))

    def test_powder_beds_other_than_sls_say_the_figure_is_applied(self) -> None:
        for technology, applied in (("sls", False), ("mjf", True), ("pbf", True)):
            failed = next(f for f in check(self.sealed, "sealed", technology=technology).findings
                          if f.code == "printing.escape_holes")
            self.assertEqual("Hubs's SLS figure, applied" in failed.message, applied, technology)


class PlateTest(unittest.TestCase):
    def test_the_build_volume_lying_the_best_way(self) -> None:
        # a 250 mm bar lies across the corners of a 200 x 200 bed, turned 45 deg -- smallest on its 10 mm side
        fit = check(bd.Box(250, 20, 10, align=A), "bar").measurements["build_volume"]
        self.assertEqual((fit["fits"], fit["upright"], fit["turn_deg"], fit["volume_mm"]),
                         (True, "y", 45.0, [200.0, 200.0, 200.0]))
        self.assertAlmostEqual(fit["fill_ratio"], (250 + 10) / math.sqrt(2) / 200, places=6)
        self.assertEqual((fit["as_placed_fill_ratio"], fit["max_dimension_mm"]), (1.25, 250.0))
        # a 400 mm one fits no way, not from corner to corner of the volume (346 mm)
        bar = bd.Box(400, 20, 10, align=A)
        result = check(bar, "bar")
        fit = result.measurements["build_volume"]
        self.assertFalse(fit["fits"])
        self.assertGreater(fit["fill_ratio"], 1.1)
        # against a typical machine assumed, a warning that names it; against the machine given, an error
        assumed = next(f for f in result.findings if f.code == "printing.build_volume")
        self.assertEqual(assumed.severity, "warning")
        self.assertIn("an assumed typical fdm machine, 200 x 200 x 200 mm: give --build-volume", assumed.message)
        given = check(bar, "bar", build_volume="200x200x200")
        self.assertEqual([f.severity for f in given.findings if f.code == "printing.build_volume"], ["error"])
        self.assertFalse(given.ok)
        self.assertTrue(check(bar, "bar", build_volume="100x100x450").measurements["build_volume"]["fits"])
        self.assertTrue(check(bar, "bar", build_volume="900x600x900").ok, "an industrial FDM machine")

    def test_a_part_past_the_largest_machine_listed_is_an_error(self) -> None:
        # no machine given: over the typical machine is a warning (give yours), over the largest the guide lists
        # lying every way is no part any machine of the technology makes -- one finding either way. A bed has
        # no preferred diagonal: a 950 mm rod lies across the 900 x 600 bed's corners (1081 mm), a 1300 mm one
        # from a corner of the volume to the one opposite (1407 mm), a 1500 mm one no way
        for length, severity, said in ((850, "warning", "an assumed typical fdm machine"),
                                       (950, "warning", "an assumed typical fdm machine"),
                                       (1300, "warning", "an assumed typical fdm machine"),
                                       (1500, "error", "the largest fdm machine the guide lists is 900 x 600 x 900")):
            result = check(bd.Box(length, 20, 10, align=A), "bar")
            [found] = [f for f in result.findings if f.code == "printing.build_volume"]
            self.assertEqual(found.severity, severity, length)
            self.assertIn(said, found.message)
            self.assertEqual(result.ok, severity == "warning")
            self.assertEqual(result.measurements["build_volume"]["fits_largest"], severity == "warning")
        self.assertTrue(check(bd.Box(950, 20, 10, align=A), "bar", build_volume="1000x500x500").ok)

    def test_the_fit_does_not_turn_with_how_the_part_stands(self) -> None:
        # a 370 x 280 x 5 plate in MJF's 380 x 285 x 380: it fits flat however it is turned about the plate's
        # axis or tilted in space, its length (the longest side of its tightest box) is 370 either way, and a
        # cube exactly the volume's size fits it at any tilt
        plate = bd.Box(370, 280, 5, align=A)
        odd = bd.Axis((0, 0, 0), (1, 2, 3))
        for name, shape in (("flat", plate), ("turned", plate.rotate(bd.Axis.Z, 45)),
                            ("turned oddly", plate.rotate(bd.Axis.Z, 12.3456)), ("tilted", plate.rotate(odd, 37))):
            result = check(shape, "plate", technology="mjf")
            fit = result.measurements["build_volume"]
            with self.subTest(way=name):
                self.assertNotIn("printing.build_volume", codes(result))
                self.assertTrue(fit["fits"])
                self.assertAlmostEqual(fit["max_dimension_mm"], 370.0, delta=1e-3)
                self.assertEqual([f.value for f in result.findings if f.code == "printing.warp_length"],
                                 [fit["max_dimension_mm"]])
        cube = bd.Box(200, 200, 200, align=A)
        for shape in (cube, cube.rotate(bd.Axis.Z, 30), cube.rotate(odd, 37)):
            fit = measured.measure(brep.parts_of(shape, "cube"), {**rules.OPTIONS, "technology": "fdm"}, False)["build_volume"]
            self.assertEqual((fit["fill_ratio"], fit["fits"]), (1.0, True))

    def test_bed_contact_and_warping(self) -> None:
        result = check(bd.Box(150, 40, 3, align=A), "flat", material="abs")
        bed = result.measurements["bed"]
        self.assertAlmostEqual(bed["contact_area_mm2"], 6000.0, places=3)
        self.assertEqual(bed["contact_length_mm"], 150.0)
        self.assertIn("warping_risk", codes(result))
        self.assertNotIn("warping_risk", codes(check(bd.Box(150, 40, 3, align=A), "flat", material="pla")))

    def test_a_shallow_slope_stair_steps(self) -> None:
        ramp = bd.Rotation(90, 0, 0) * bd.extrude(bd.make_face(bd.Polyline(
            (0, 0), (40, 0), (40, 40 * math.tan(math.radians(10))), (0, 0))), 10)
        result = check(ramp, "ramp", layer_height=0.3)
        step = items(result, "stair_stepping")[0]
        self.assertAlmostEqual(step["angle_deg"], 10.0, places=6)
        self.assertAlmostEqual(step["cusp_mm"], 0.3 * math.cos(math.radians(10)), places=4)
        self.assertAlmostEqual(result.measurements["stair_stepping"]["area_mm2"], 400 / math.cos(math.radians(10)),
                               delta=0.5)

    def test_an_unsound_part_names_the_kernel_s_status_and_every_face_it_faults(self) -> None:
        # two boxes overlapping in one part: the boolean check's BOPAlgo_SelfIntersect, on the faces that cross
        box = bd.Solid.make_box(10, 10, 10)
        for place in (bd.Pos(0, 0, 0), bd.Rot(0, 0, 30) * bd.Pos(3, -2, 0)):
            pair = bd.Compound([place * box, place * bd.Pos(5, 0, 0) * box])
            result = check(pair, "pair")
            (item,) = result.measurements["solid"]["items"]
            self.assertEqual((item["sound"], item["issues"]), (False, ["BOPAlgo_SelfIntersect"]), place)
            self.assertGreaterEqual(len(item["faulty_faces"]), 2)
            finding = next(f for f in result.findings if f.code == "not_sound")
            self.assertEqual(finding.location, item["faulty_faces"][0])
            named = ", ".join(face.rsplit("/", 1)[-1] for face in item["faulty_faces"])
            self.assertIn(f"(BOPAlgo_SelfIntersect on {named})", finding.message)

    def test_an_open_or_unsound_part_is_an_error(self) -> None:
        report = {"solid": {"items": [{"part": "lid", "location": "lid/face 1", "closed": False, "sound": False,
                                       "issues": ["BRepCheck_NotClosed"]}], "body_count": 1, "part_count": 1}}
        found = {f.code: f for f in rules.findings(report, {"technology": "fdm"}, False)}
        self.assertEqual((found["not_watertight"].severity, found["not_sound"].severity), ("error", "error"))
        mesh = {"mesh": {"watertight": False, "open_body_count": 1, "body_count": 1,
                         "open_bodies": [{"xyz": [1.0, 2.0, 3.0], "boundary_edges": 4, "area_mm2": 500.0}]}}
        said = next(f for f in rules.findings(mesh, {"technology": "fdm"}, False) if f.code == "not_watertight")
        self.assertEqual((said.severity, said.location), ("error", "1, 2, 3"))
        self.assertIn("4 open edge(s)", said.message)

    def test_a_sound_closed_solid(self) -> None:
        solid = check(bd.Box(10, 10, 10), "box").measurements["solid"]
        self.assertEqual((solid["watertight"], solid["sound"], solid["body_count"]), (True, True, 1))
        self.assertAlmostEqual(solid["volume_mm3"], 1000.0, places=6)


class TurnedOnThePlateTest(unittest.TestCase):
    def test_a_part_turned_about_z_reads_the_same_on_both_paths(self) -> None:
        # turned on the plate, nothing it stands on changes: the verdicts, the overhangs, the walls, the support
        part = tee() + bd.Pos(-12, 3, 20) * bd.Box(0.6, 4, 4, align=A)

        def read(result):
            m = result.measurements
            return (result.ok, sorted({f.code for f in result.findings if f.severity != "info"}),
                    m["overhangs"]["down_facing_area_below_limit_mm2"], m["wall_thickness"]["min_mm"],
                    m["support_volume"]["estimated_support_volume_mm3"])

        with tempfile.TemporaryDirectory() as folder:
            seen = {}
            for turn in (0, 30, 90, -17):
                shape = bd.Rot(0, 0, turn) * part
                path = Path(folder) / f"tee{turn}.stl"
                bd.export_stl(shape, str(path))
                seen[turn] = (read(check(shape, "tee")), read(_dfm(path, process="printing")))
        for turn, paths in seen.items():
            for at, (base, turned) in enumerate(zip(seen[0], paths)):
                with self.subTest(turn=turn, path=("brep", "mesh")[at]):
                    self.assertEqual(turned[:2], base[:2])
                    for value, reference in zip(turned[2:], base[2:]):
                        self.assertAlmostEqual(value, reference, delta=0.01 * reference + 0.05)


class OrientationTest(unittest.TestCase):
    def test_candidates_rank_by_the_stated_weighting(self) -> None:
        result = shape_checks.printing(wedge(30.0), candidates=True)
        ranked = result.measurements["orientations"]
        rows = ranked["candidates"]
        self.assertGreaterEqual(len(rows), 6)
        self.assertEqual(ranked["weights"], mo.WEIGHTS["support"])
        self.assertEqual(rows[0]["support_volume_mm3"], 0.0)
        current = next(row for row in rows if row["orientation"] == "current_plus_z")
        self.assertGreater(current["support_volume_mm3"], 0.0)
        self.assertEqual([row["rank"] for row in rows], list(range(1, len(rows) + 1)))
        self.assertIn("orientations ranked", result.summary)
        for row in rows:  # each row's rotation, pasteable: bd.Rot(...) makes its matrix
            placed = eval(row["rotate"], {"bd": bd}).wrapped.Transformation()
            matrix = [[placed.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)]
            np.testing.assert_allclose(matrix, row["rotation"], atol=1e-4, err_msg=row["rotate"])
            self.assertIn(row["rotate"], result.summary)


class StepTest(unittest.TestCase):
    def test_a_step_is_measured_on_its_b_rep_at_refs_the_engine_resolves(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tunnel.step"
            part = tunnel(8.0)
            part.label = "tunnel"
            bd.export_step(part, str(path))
            result = operations.dfm(path, process="printing", technology="sla")
        self.assertEqual(result.measurements["source"]["measured_as"], "brep")
        bridge = items(result, "bridges", kind="bridge")[0]
        self.assertAlmostEqual(bridge["length_mm"], 8.0, places=4)
        self.assertRegex(bridge["location"], r"^tunnel/face \d+$")


class RulesTest(unittest.TestCase):
    def test_the_rules_cite_every_rule_and_key_their_limits_by_technology(self) -> None:
        cited = {source.id for source in rules.RULES.sources}
        for rule in rules.RULES.rules:
            self.assertIn(rule.source, cited)
            self.assertTrue(rule.id.startswith("printing."))
            self.assertEqual(rule.by, "technology")
            self.assertTrue(set(rule.limit) <= set(rules.TECHNOLOGIES), rule.id)

    def test_one_guide_gives_a_technology_each_figure(self) -> None:
        # no row a rule can never apply: per rule id and technology, one source (the table's dead rows are gone)
        sources: dict[tuple[str, str], set[str]] = {}
        for rule in rules.RULES.rules:
            if rule.scale_by is None:  # --angle-limit's and --nozzle's own variants restate the same rows
                for technology in rule.limit:
                    sources.setdefault((rule.id, technology), set()).add(rule.source)
        self.assertEqual({key: found for key, found in sources.items() if len(found) > 1}, {})
        self.assertEqual({source.id for source in rules.RULES.sources},
                         {rule.source for rule in rules.RULES.rules} | {"hubs-geometry"}, "every source cited is used")

    def test_fdm_s_wall_is_two_beads_of_the_nozzle(self) -> None:
        # Hubs's 0.8 mm is two beads of the common 0.4 mm nozzle, and says so; with the nozzle given, two of its
        fin = bd.Box(20, 20, 2, align=A) + bd.Pos(0, 0, 2) * bd.Box(0.6, 15, 10, align=A)
        for nozzle, limit in ((None, 0.8), (0.25, 0.5), (0.6, 1.2)):
            result = check(fin, "fin") if nozzle is None else check(fin, "fin", nozzle=nozzle)
            walls = [f for f in result.findings if f.code == "printing.wall_unsupported"]
            with self.subTest(nozzle=nozzle):
                self.assertEqual(bool(walls), 0.6 < limit)
                self.assertEqual(result.measurements["knife_edges"]["min_wall_mm"], limit)
                # where the limit comes from is the finding's ``source``, never its message
                if nozzle is None:
                    self.assertIn("assuming the common 0.4 mm nozzle: give --nozzle", walls[0].message)
                    self.assertTrue(walls[0].source.startswith("Protolabs Network (Hubs), "), walls[0].source)
                    self.assertEqual((walls[0].value, walls[0].limit, walls[0].unit, walls[0].op), (0.6, 0.8, "mm", "min"))
                elif walls:
                    self.assertIn("2 beads of the 0.6 mm nozzle given", walls[0].message)
                    self.assertTrue(walls[0].source.startswith("cad, its own figure"), walls[0].source)
                    self.assertEqual((walls[0].value, walls[0].limit), (0.6, 1.2))

    def test_rules_with_no_figure_for_the_technology_judge_nothing_and_say_so(self) -> None:
        import dataclasses
        from unittest import mock

        # rules for every technology but FDM: an FDM part is judged by none of them
        others = dataclasses.replace(rules.RULES, rules=tuple(rule for rule in rules.RULES.rules
                                                              if "fdm" not in rule.limit))
        plate = bd.Pos(0, 0, 2.5) * (bd.Box(20, 20, 5) - bd.Cylinder(0.4, 5))
        with mock.patch.object(rules, "RULES", others):
            result = check(plate, "plate", technology="fdm")
        self.assertEqual([o["status"] for o in outcome(result, "printing.hole_diameter")], ["not_evaluated"])
        self.assertEqual(result.measurements["rules"]["evaluated"], 0)
        self.assertNotIn("passed", {o["status"] for o in result.measurements["rules"]["outcomes"]})
        warned = next(f for f in result.findings if f.code == "rules_none_evaluated")
        self.assertEqual(warned.severity, "warning")
        self.assertEqual(result.findings[0].code, "rules_none_evaluated", "said first")
        self.assertIn("nothing judged", result.summary)

    def test_a_technology_a_source_does_not_cover_is_not_evaluated_never_passed(self) -> None:
        result = check(bd.Box(20, 20, 5) - bd.Cylinder(0.3, 10), "plate", technology="mjf")
        hole = outcome(result, "printing.hole_diameter")
        self.assertTrue(all(o["status"] in ("not_evaluated", "not_applicable") for o in hole) or not hole)
        self.assertNotIn("printing.hole_diameter", codes(result))

    def test_options_are_refused_by_name(self) -> None:
        for given, said in (({"technology": "sla", "nozzle": 0.4}, "--nozzle is FDM's"),
                            ({"build_volume": "200x200"}, "--build-volume is three lengths"),
                            ({"angle_limit": 91}, "--angle-limit is an angle"),
                            ({"layer_height": 0}, "--layer-height is a length"),
                            ({"material": "aluminum"}, "aluminum is a metal, and --technology fdm prints a plastic"),
                            ({"material": "pla", "technology": "pbf"}, "--technology pbf prints a metal")):
            with self.subTest(given=given), self.assertRaisesRegex(ValueError, said):
                manufacturing.options("step", "printing", given)
        self.assertIsNotNone(manufacturing.options("step", "printing", {"material": "titanium", "technology": "pbf"}))
        assumed = rules.machine_volume({"technology": "pbf"})
        self.assertEqual(assumed["volume_mm"], [250.0, 150.0, 150.0])
        self.assertTrue(assumed["origin"].startswith("assumed"))


class PrinterFileTest(unittest.TestCase):
    """``--printer FILE``: the printer's volume and nozzle read from a slicer's 3MF or a machine preset JSON."""

    SETTINGS = {"printable_area": ["0x0", "256x0", "256x256", "0x256"], "printable_height": "250",
                "nozzle_diameter": ["0.4"], "printer_settings_id": "Test X1 0.4 nozzle"}

    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def threemf(self, settings: dict, name: str = "job.gcode.3mf") -> Path:
        path = self.root / name
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("3D/3dmodel.model", "<model/>")
            archive.writestr("Metadata/project_settings.config", json.dumps(settings))
        return path

    def preset(self, settings: dict, name: str = "machine.json") -> Path:
        path = self.root / name
        path.write_text(json.dumps(settings), encoding="utf-8")
        return path

    def test_a_3mf_and_a_json_give_the_volume_and_the_nozzle(self) -> None:
        preset = {"name": "Test preset", **{k: v for k, v in self.SETTINGS.items() if k != "printer_settings_id"}}
        for path, name in ((self.threemf(self.SETTINGS), "Test X1 0.4 nozzle"),
                           (self.preset(self.SETTINGS), "Test X1 0.4 nozzle"),
                           (self.preset(preset, "named.json"), "Test preset")):
            resolved = manufacturing.options("stl", "printing", {"printer": path})
            with self.subTest(path=path.name):
                self.assertEqual((resolved["build_volume"], resolved["nozzle"]), ("256x256x250", 0.4))
                self.assertEqual(resolved["printer"], {"name": name, "file": str(path),
                                                       "supplied": ["build_volume", "nozzle"]})
                machine = rules.machine_volume(resolved)
                self.assertEqual(machine["volume_mm"], [256.0, 256.0, 250.0])
                self.assertEqual(machine["origin"], f"printer {name} ({path}, bed bounding box)")
        self.assertEqual(rules.printer_settings(self.preset({**self.SETTINGS, "name": "", "printer_settings_id": ""},
                                                            "bare.json"))["name"], "bare.json")

    def test_the_bed_polygon_and_the_comma_joined_forms(self) -> None:
        settings = {"printable_area": "10x5,266x5,266x261,10x261", "printable_height": 300,
                    "nozzle_diameter": "0.6,0.4"}
        printer = rules.printer_settings(self.preset(settings))
        self.assertEqual((printer["volume_mm"], printer["nozzle"]), ([256.0, 256.0, 300.0], 0.6))
        no_nozzle = rules.printer_settings(self.preset({k: v for k, v in settings.items() if k != "nozzle_diameter"}))
        self.assertIsNone(no_nozzle["nozzle"])
        resolved = manufacturing.options("stl", "printing", {"printer": self.preset(settings, "b.json")})
        self.assertEqual(resolved["nozzle"], 0.6)

    def test_orientation_fit_uses_the_same_unrounded_height_for_both_beds(self) -> None:
        import trimesh

        machine = {"volume_mm": [300.0, 300.0, 100.0], "origin": "test"}
        for height, fits in ((100, True), (100.00005, True), (100.001, False)):
            mesh = trimesh.creation.box(extents=(20, 20, height))
            for bed in (machine, {**machine, "bed_radius_mm": 150.0}):
                with self.subTest(height=height, bed=bed):
                    [row] = mo.orientation_rows(mesh.vertices, mesh.faces, {"drawn": np.eye(3)},
                                                45.0, 1.0, machine=bed)
                    self.assertEqual(row["fill_ratio"], 1.0)
                    self.assertEqual(row["fits"], fits)

    def test_round_bed_volume_does_not_report_inferred_diameter_noise(self) -> None:
        machine = {"volume_mm": [299.9996, 299.9996, 400.0], "origin": "test", "bed_radius_mm": 149.9998}
        fit = mo.build_fit(np.zeros(3), np.array([10.0, 10.0, 10.0]), machine)
        self.assertEqual(fit["volume_mm"], [300.0, 300.0, 400.0])

    def test_round_bed_rejects_a_cube_that_fits_its_bounding_box(self) -> None:
        settings = {**self.SETTINGS, "printable_height": 200, "printable_area": [
            f"{20 + 100 * math.cos(math.radians(angle)):.4f}x{-30 + 100 * math.sin(math.radians(angle)):.4f}"
            for angle in range(0, 360, 5)
        ]}
        preset = self.preset(settings)
        cube = bd.Box(190, 190, 190, align=A)
        mesh = self.root / "cube.stl"
        self.assertTrue(bd.export_stl(cube, str(mesh)))
        for source, printer, measure in (("B-rep", preset, lambda **options: check(cube, "cube", **options)),
                                        ("STL", self.threemf(settings), lambda **options: _dfm(mesh, **options))):
            with self.subTest(source=source):
                result = measure(printer=printer)
                fit = result.measurements["build_volume"]
                self.assertFalse(fit["fits"], fit)
                self.assertGreater(fit["as_placed_fill_ratio"], 1.0)
                self.assertIn("round bed", fit["volume_origin"])
                self.assertIn("printing.build_volume", codes(result))
                candidates = measure(printer=printer, candidates=True).measurements["orientations"]
                self.assertTrue(candidates["candidates"])
                self.assertTrue(all(not row["fits"] for row in candidates["candidates"]))
        self.assertTrue(check(cube, "cube", printer=preset, build_volume="200x200x200").measurements["build_volume"]["fits"])
        disk = bd.Cylinder(96, 10, align=A)
        self.assertTrue(check(disk, "disk", printer=preset).measurements["build_volume"]["fits"])

    # OrcaSlicer's FLSun machine presets: a circle of 72 points, 5 degrees apart, each to 6 significant figures.
    FLSUN = {"FLSun Q5": (100, 200), "FLSun QQ-S Pro": (130, 360), "FLSun S1": (160, 430),
             "FLSun SR": (135, 330), "FLSun T1": (130, 330), "FLSun V400": (150, 410)}

    def flsun(self, name: str) -> Path:
        radius, height = self.FLSUN[name]
        outline = [f"{radius * math.cos(math.radians(angle)):.6g}x{radius * math.sin(math.radians(angle)):.6g}"
                   for angle in range(5, 365, 5)]
        return self.preset({"printable_area": outline, "printable_height": str(height), "nozzle_diameter": ["0.4"],
                            "printer_settings_id": f"{name} 0.4 nozzle"}, f"{name}.json")

    def test_a_round_bed_of_rounded_points_reads_the_diameter_it_was_drawn(self) -> None:
        for name, (radius, height) in self.FLSUN.items():
            with self.subTest(printer=name):
                path = self.flsun(name)
                resolved = manufacturing.options("stl", "printing", {"printer": path})
                self.assertEqual(resolved["printer"]["bed_radius_mm"], radius)
                self.assertEqual(resolved["build_volume"], f"{2 * radius}x{2 * radius}x{height}")
                machine = rules.machine_volume(resolved)
                self.assertEqual(machine["origin"], f"printer {name} 0.4 nozzle ({path}, round bed, diameter "
                                                    f"{2 * radius} mm)")
                fit = mo.build_fit(np.zeros(3), np.array([10.0, 10.0, 10.0]), machine)
                self.assertEqual(fit["volume_mm"], [2 * radius, 2 * radius, height])

    def test_a_disk_as_wide_as_the_round_bed_fits_it_and_one_wider_does_not(self) -> None:
        preset = self.flsun("FLSun QQ-S Pro")
        for diameter, fits in ((260, True), (260.1, False)):
            with self.subTest(diameter=diameter):
                fit = check(bd.Cylinder(diameter / 2, 10, align=A), "disk", printer=preset).measurements[
                    "build_volume"]
                self.assertEqual(fit["fits"], fits, fit)
                self.assertEqual(fit["fill_ratio"] <= 1.0, fits, fit)

    def test_a_round_bed_of_unrounded_points_reads_exactly_and_off_the_grid_to_0_01_mm(self) -> None:
        for radius, read in ((112.5, 112.5), (100.123, 100.12)):
            outline = [f"{20 + radius * math.cos(math.radians(angle))!r}x"
                       f"{-30 + radius * math.sin(math.radians(angle))!r}" for angle in range(0, 360, 5)]
            with self.subTest(radius=radius):
                printer = rules.printer_settings(self.preset({**self.SETTINGS, "printable_area": outline}))
                self.assertEqual(printer["bed_radius_mm"], read)
                self.assertEqual(printer["volume_mm"], [2 * read, 2 * read, 250.0])

    def test_over_the_printer_s_volume_is_an_error_naming_the_printer(self) -> None:
        path = self.threemf(self.SETTINGS)
        long_bar = bd.Box(500, 20, 10, align=A)
        result = check(long_bar, "bar", printer=path)
        fit = result.measurements["build_volume"]
        self.assertEqual((fit["fits"], fit["volume_mm"]), (False, [256.0, 256.0, 250.0]))
        self.assertEqual(fit["volume_origin"], f"printer Test X1 0.4 nozzle ({path}, bed bounding box)")
        [found] = [f for f in result.findings if f.code == "printing.build_volume"]
        self.assertEqual(found.severity, "error")
        self.assertIn("256 x 256 x 250 mm volume of printer Test X1 0.4 nozzle", found.message)
        self.assertNotIn("machine given", found.message)
        self.assertFalse(result.ok)
        self.assertTrue(check(bd.Box(240, 20, 10, align=A), "bar", printer=str(path)).ok)

    def test_build_volume_and_nozzle_given_win(self) -> None:
        path = self.threemf({**self.SETTINGS, "nozzle_diameter": ["0.6"]})
        resolved = manufacturing.options("stl", "printing", {"printer": path, "build_volume": "100x100x100",
                                                              "nozzle": 0.25})
        self.assertEqual((resolved["build_volume"], resolved["nozzle"], resolved["printer"]["supplied"]),
                         ("100x100x100", 0.25, []))
        bar = bd.Box(150, 20, 10, align=A)
        result = check(bar, "bar", printer=path, build_volume="100x100x100")
        self.assertEqual(result.measurements["build_volume"]["volume_origin"], "given")
        self.assertIn("machine given", next(f for f in result.findings if f.code == "printing.build_volume").message)
        self.assertTrue(check(bar, "bar", printer=path).ok, "150 mm fits the printer's 256")

    def test_the_printer_s_nozzle_is_a_nozzle_given(self) -> None:
        fin = bd.Box(20, 20, 2, align=A) + bd.Pos(0, 0, 2) * bd.Box(0.6, 15, 10, align=A)
        result = check(fin, "fin", printer=self.threemf({**self.SETTINGS, "nozzle_diameter": ["0.6"]}))
        self.assertEqual(result.measurements["knife_edges"]["min_wall_mm"], 1.2)
        [wall] = [f for f in result.findings if f.code == "printing.wall_unsupported"]
        self.assertIn("2 beads of the 0.6 mm nozzle given", wall.message)

    def test_a_file_that_is_no_printer_is_refused_naming_it(self) -> None:
        plain = self.root / "plain.3mf"
        with zipfile.ZipFile(plain, "w") as archive:
            archive.writestr("3D/3dmodel.model", "<model/>")
        text = self.root / "notes.txt"
        text.write_text("not json", encoding="utf-8")
        listed = self.root / "list.json"
        listed.write_text("[1]", encoding="utf-8")
        child = self.preset({"name": "child", "inherits": "Parent 0.4", "nozzle_diameter": ["0.4"]}, "child.json")
        for path, said in ((self.root / "gone.3mf", "gone.3mf is not a file"),
                           (plain, "plain.3mf holds no Metadata/project_settings.config"),
                           (text, "notes.txt is neither a 3MF"), (listed, "list.json is JSON but not an object"),
                           (self.preset({"nozzle_diameter": ["0.4"]}, "bare.json"),
                            "bare.json holds no printable_area, printable_height"),
                           (self.preset({"printable_area": ["0x0", "9"], "printable_height": "5"}, "points.json"),
                            "points.json: printable_area is points"),
                           (self.preset({**self.SETTINGS, "nozzle_diameter": ["wide"]}, "nozzle.json"),
                            "nozzle.json: nozzle_diameter is a length"),
                           (self.preset({**self.SETTINGS, "printable_height": "0"}, "flat.json"),
                            "not three lengths above 0")):
            with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, said):
                manufacturing.options("stl", "printing", {"printer": path})
            with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, re.escape(str(path))):
                manufacturing.options("stl", "printing", {"printer": path})
        with self.assertRaisesRegex(ValueError, r"a preset holding only its differences from 'Parent 0\.4'.*give a 3MF "
                                                r"the slicer saved.*--build-volume and --nozzle"):
            manufacturing.options("stl", "printing", {"printer": child})

    def test_only_fdm_takes_a_printer(self) -> None:
        with self.assertRaisesRegex(ValueError, "--printer is FDM's"):
            manufacturing.options("step", "printing", {"printer": self.threemf(self.SETTINGS), "technology": "sla"})
        with self.assertRaisesRegex(ValueError, "printer is FDM's"):
            check(bd.Box(10, 10, 10), "box", printer=self.threemf(self.SETTINGS), technology="mjf")
        with self.assertRaisesRegex(ValueError, "--printer is not cnc's"):
            manufacturing.options("step", "cnc", {"printer": self.threemf(self.SETTINGS)})

    def test_a_relative_path_is_made_absolute_where_it_is_given(self) -> None:
        path = self.threemf(self.SETTINGS)
        before = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, before)
        resolved = manufacturing.options("stl", "printing", {"printer": path.name})
        self.assertEqual(resolved["printer"]["file"], os.path.abspath(path.name))
        spelled = manufacturing._spelled({"printer": Path(path.name)})
        self.assertEqual(spelled["printer"], os.path.abspath(path.name), "an unresolved option sent on")
        with self.assertRaisesRegex(ValueError, "--printer is text, not 3"):
            manufacturing.options("stl", "printing", {"printer": 3})


class DefaultPrinterTest(unittest.TestCase):
    """``CAD_PRINTER``: the printer a check takes where none is given, read by the command that asks for it."""

    SETTINGS = PrinterFileTest.SETTINGS
    setUp = PrinterFileTest.setUp
    threemf = PrinterFileTest.threemf
    preset = PrinterFileTest.preset

    @staticmethod
    def named(path):
        return mock.patch.dict(os.environ, {"CAD_PRINTER": str(path)})

    @staticmethod
    def options(process: str = "printing", **given):
        return manufacturing.options("stl", process, given,
                                     printer_snapshot=manufacturing.default_printer("stl", process, given))

    def test_the_default_gives_the_volume_and_the_nozzle_and_names_itself_the_source(self) -> None:
        path = self.threemf(self.SETTINGS)
        with self.named(path):
            resolved = self.options()
            self.assertEqual((resolved["build_volume"], resolved["nozzle"]), ("256x256x250", 0.4))
            origin = f"printer Test X1 0.4 nozzle (CAD_PRINTER: {path}, bed bounding box)"
            self.assertEqual(rules.machine_volume(resolved)["origin"], origin)
            result = check(bd.Box(500, 20, 10, align=A), "bar")
            self.assertEqual(result.measurements["build_volume"]["volume_origin"], origin)
            self.assertIn("printing.build_volume", codes(result))
            self.assertFalse(result.ok)
            self.assertTrue(check(bd.Box(240, 20, 10, align=A), "bar").ok)

    def test_a_printer_a_build_volume_and_a_nozzle_given_win(self) -> None:
        default, other = self.threemf(self.SETTINGS), self.threemf({**self.SETTINGS, "printable_height": "100",
                                                                    "nozzle_diameter": ["0.6"],
                                                                    "printer_settings_id": "Other"}, "other.3mf")
        with self.named(default):
            resolved = self.options(printer=other)
            self.assertEqual((resolved["build_volume"], resolved["nozzle"]), ("256x256x100", 0.6))
            self.assertEqual(rules.machine_volume(resolved)["origin"], f"printer Other ({other}, bed bounding box)")
            resolved = self.options(build_volume="100x100x100", nozzle=0.25)
            self.assertEqual((resolved["build_volume"], resolved["nozzle"], resolved["printer"]["supplied"]),
                             ("100x100x100", 0.25, []))
            self.assertTrue(check(bd.Box(150, 20, 10, align=A), "bar", build_volume="300x300x300").ok)

    def test_unset_or_empty_is_the_assumed_volume(self) -> None:
        for environment in ({}, {"CAD_PRINTER": ""}):
            with self.subTest(environment=environment), mock.patch.dict(os.environ, environment):
                if not environment:
                    os.environ.pop("CAD_PRINTER", None)
                resolved = self.options()
                self.assertTrue(rules.machine_volume(resolved)["origin"].startswith("assumed"))
                self.assertIsNone(resolved["printer"])

    def test_an_unreadable_default_is_refused_naming_it_never_a_quiet_200_mm(self) -> None:
        plain = self.root / "plain.3mf"
        with zipfile.ZipFile(plain, "w") as archive:
            archive.writestr("3D/3dmodel.model", "<model/>")
        for path in (self.root / "gone.3mf", plain):
            with self.subTest(path=path.name), self.named(path):
                for refused in (lambda: self.options(), lambda: check(bd.Box(10, 10, 10), "box")):
                    with self.assertRaisesRegex(ValueError, rf"^CAD_PRINTER {re.escape(str(path))} ") as raised:
                        refused()
                    self.assertNotIn("--printer", str(raised.exception))

    def test_a_default_in_the_home_folder_is_read_from_it(self) -> None:
        path = self.threemf(self.SETTINGS)
        home = {"HOME": str(path.parent), "USERPROFILE": str(path.parent)}
        with mock.patch.dict(os.environ, {"CAD_PRINTER": f"~/{path.name}", **home}):
            self.assertEqual(self.options()["build_volume"], "256x256x250")

    def test_a_technology_that_is_not_fdm_ignores_it(self) -> None:
        with self.named(self.root / "gone.3mf"):
            for technology in ("sla", "sls"):
                with self.subTest(technology=technology):
                    resolved = self.options(technology=technology)
                    self.assertTrue(rules.machine_volume(resolved)["origin"].startswith("assumed"))
                    self.assertTrue(check(bd.Box(10, 10, 10), "box", technology=technology).ok)
        with self.named(self.threemf(self.SETTINGS)):
            snapshot = manufacturing.default_printer("stl", "printing", {})
            resolved = manufacturing.options("stl", "printing", {"technology": "sla"}, printer_snapshot=snapshot)
            self.assertIsNone(resolved["printer"])
            self.assertTrue(rules.machine_volume(resolved)["origin"].startswith("assumed"))

    def test_a_check_of_another_process_reads_nothing(self) -> None:
        with self.named(self.root / "gone.3mf"):
            self.assertIsNone(manufacturing.default_printer("step", "cnc", {}))
            self.assertIsNone(manufacturing.default_printer("step", None, {}))  # refused for no process instead
            self.assertIsNone(manufacturing.default_printer("dxf", None, {}))
            self.assertIsNone(manufacturing.default_printer("stl", "printing", {"printer": "x.3mf"}))
            resolved = manufacturing.options("step", "cnc", {"axes": 3, "material": "aluminum"})
            self.assertNotIn("printer", resolved)
            self.assertTrue(check(bd.Box(10, 10, 10), "box", technology="sla").ok)

    def test_the_declared_process_decides_whether_the_default_applies(self) -> None:
        from bd_materials import metals, plastics
        from bd_materials.processes import fdm, machined, vat

        with self.named(self.threemf(self.SETTINGS)):
            snapshot = manufacturing.default_printer("xbf", None, {})
            _, resolved, _ = manufacturing.declared("step", [("a", plastics.pla(process=fdm()))], {},
                                                    printer_snapshot=snapshot)
            self.assertEqual((resolved["build_volume"], resolved["printer"]["named_by"]), ("256x256x250", "CAD_PRINTER"))
            _, resolved, _ = manufacturing.declared("step", [("a", plastics.pla(process=fdm()))], {"technology": "sla"},
                                                    printer_snapshot=snapshot)
            self.assertIsNone(resolved["printer"])
            _, resolved, _ = manufacturing.declared("step", [("a", metals.aluminum(process=machined()))], {},
                                                    printer_snapshot=snapshot)
            self.assertNotIn("printer", resolved)
            _, resolved, _ = manufacturing.declared("step", [("a", plastics.pla(process=vat()))], {},
                                                    printer_snapshot=snapshot)
            self.assertIsNone(resolved["printer"])
            part = bd.Box(500, 20, 10, align=A)
            part.label, part.material = "bar", plastics.pla(process=fdm())
            result = shape_checks.dfm(part)
            self.assertIn("CAD_PRINTER", result.measurements["build_volume"]["volume_origin"])
            self.assertIn("printing.build_volume", codes(result))

    def test_a_broken_default_fails_only_a_check_the_parts_declare_as_fdm(self) -> None:
        from bd_materials import metals, plastics
        from bd_materials.processes import fdm, machined, vat

        gone = self.root / "gone.3mf"
        with self.named(gone):
            snapshot = manufacturing.default_printer("xbf", None, {})
            _, resolved, _ = manufacturing.declared("step", [("a", metals.aluminum(process=machined()))], {},
                                                    printer_snapshot=snapshot)
            self.assertNotIn("printer", resolved)
            _, resolved, _ = manufacturing.declared("step", [("a", plastics.pla(process=vat()))], {},
                                                    printer_snapshot=snapshot)
            self.assertIsNone(resolved["printer"])
            with self.assertRaisesRegex(ValueError, rf"^CAD_PRINTER {re.escape(str(gone))} "):
                manufacturing.declared("step", [("a", plastics.pla(process=fdm()))], {}, printer_snapshot=snapshot)
            part = bd.Box(10, 10, 10, align=A)
            part.label, part.material = "block", metals.aluminum(process=machined())
            shape_checks.dfm(part)  # a CNC check: the printer it would not use is never its error
            part.material = plastics.pla(process=fdm())
            with self.assertRaisesRegex(ValueError, rf"^CAD_PRINTER {re.escape(str(gone))} "):
                shape_checks.dfm(part)

    def test_a_check_of_a_file_reads_it_through_the_command(self) -> None:
        mesh = self.root / "bar.stl"
        self.assertTrue(bd.export_stl(bd.Box(500, 20, 10, align=A), str(mesh)))
        with self.named(self.threemf(self.SETTINGS)):
            result = operations.dfm(mesh)
        self.assertIn("CAD_PRINTER", result.measurements["build_volume"]["volume_origin"])
        self.assertIn("printing.build_volume", codes(result))


class SeamTest(unittest.TestCase):
    def test_a_wall_ray_that_re_hits_its_neighbour_at_the_seam_is_no_wall(self) -> None:
        # B-spline robot parts give 0.0003-0.008 mm "walls" between faces sharing an edge: a sample on the
        # seam re-hitting the neighbour. A hit that near on a neighbour is dropped; on a far face it is a wall.
        ctx = measured.Context(brep.parts_of(bd.Box(10, 10, 10, align=A), "box"),
                               {**rules.OPTIONS, "technology": "fdm"})
        face = ctx.faces[0][0]
        neighbour = next(iter(ctx.adjacent(0, face.ordinal)))
        far = next(info.ordinal for info in ctx.faces[0]
                   if info.ordinal != face.ordinal and info.ordinal not in ctx.adjacent(0, face.ordinal))
        original = measured._first_hits

        from nanocct.BRepTools import BRepTools

        def middle(ordinal):  # a crossing's (u, v): the face's middle, where its normal faces the ray
            umin, umax, vmin, vmax = BRepTools.UVBounds_s(ctx.info(0, ordinal).face.wrapped)
            return (umin + umax) / 2, (vmin + vmax) / 2

        def fake(rays, points, directions, start, end, chunk=64):
            if end < 1e6:  # the gap rays: none
                return [None] * len(points)
            owners = [(info.ordinal, k) for info in ctx.faces[0] for k in range(len(info.samples))]
            return [(0.001, neighbour - 1, *middle(neighbour)) if (o, k) == (face.ordinal, 0) else
                    (0.001, far - 1, *middle(far)) if (o, k) == (face.ordinal, 1) else None for o, k in owners]

        measured._first_hits = fake
        try:
            ctx.measure_rays()
        finally:
            measured._first_hits = original
        self.assertEqual([(t, k, other) for t, k, other in face.thickness], [(0.001, 1, far)])
        self.assertGreater(measured.SEAM_HIT_MM, 0.001)
        self.assertLess(measured.SEAM_HIT_MM, 0.3, "under every published minimum wall")


class MeshopsTest(unittest.TestCase):
    def test_support_and_cavities_of_a_triangulation(self) -> None:
        V, F, _ = brep.triangles(tee(), 0.05)
        self.assertAlmostEqual(mo.support(V, F, 45.0, 0.5)["volume_mm3"], 4000.0, delta=1.0)
        hollow = TrappedTest.sealed - bd.Pos(0, 0, -1) * bd.Cylinder(2, 5, align=A) - \
            bd.Pos(8, 8, -1) * bd.Cylinder(2, 5, align=A)
        V, F, _ = brep.triangles(hollow, 0.02)
        pitch, ball = mo.field_pitch(V.max(axis=0) - V.min(axis=0))
        found, labels = mo.cavities(mo.voxels(V, F, pitch, pad=mo.ball_pad(ball, pitch)), ball)
        self.assertEqual(len(found), 1)
        self.assertEqual(len(found[0].openings), 2)
        self.assertFalse(found[0].sealed)
        for opening in found[0].openings:
            self.assertAlmostEqual(opening["diameter_mm"], 4.0, delta=2 * pitch)
            self.assertFalse(opening["exact"], "the voxels' reading, to two voxels")
        # with the triangles' rays each throat is measured: the hole's own 4 mm, its chords' sag its uncertainty
        grid = mo.voxels(V, F, pitch, pad=mo.ball_pad(ball, pitch))
        [measured], labels = mo.cavities(grid, ball, caster=mo.Caster(V, F))
        for opening in measured.openings:
            self.assertTrue(opening["exact"])
            self.assertLessEqual(abs(opening["diameter_mm"] - 4.0), opening["uncertainty_mm"] + 0.02)
            self.assertLess(opening["uncertainty_mm"], 0.1)
        self.assertAlmostEqual(measured.volume_mm3, 24 ** 3, delta=0.03 * 24 ** 3)
        self.assertEqual(set(np.unique(labels)), {-2, -1, 0}, "material, air that is no cavity, the cavity")

    def test_a_wall_s_support_is_read_off_the_wall(self) -> None:
        # the outline of the wall's thin region: where it runs into the part, and on how many sides
        def read(shape, point, normal, thickness: float) -> tuple:
            V, F, _ = brep.triangles(shape, 0.05)
            caster = mo.Caster(V, F)

            def cast(origins, directions):
                distance, hit = caster.first(origins, directions)
                normals = np.zeros((len(distance), 3))
                normals[hit >= 0] = caster.normals_of(hit[hit >= 0])
                return distance, normals

            found = mo.wall_support(cast, np.array(point, dtype=float), np.array(normal, dtype=float), thickness)
            self.assertEqual(found["unread_links"], 0, found)
            return found["supported"], found["joined_sides"]

        base = bd.Box(30, 20, 2, align=A)
        fin = base + bd.Pos(0, 0, 2) * bd.Box(20, 0.7, 10, align=A)
        self.assertEqual(read(fin, (0, 0.35, 7), (0, 1, 0), 0.7), (False, 1), "a fin on its base: one side")
        self.assertEqual(read(fin, (9.5, 0.35, 2.3), (0, 1, 0), 0.7), (False, 1), "read from beside its foot too")
        corner = fin + bd.Pos(10, 0, 2) * bd.Box(2, 8, 10, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
        self.assertEqual(read(corner, (0, 0.35, 7), (0, 1, 0), 0.7), (True, 2), "its base and a rib: round a corner")
        posts = bd.Pos(-12, 0, 0) * bd.Box(4, 8, 10, align=A) + bd.Pos(12, 0, 0) * bd.Box(4, 8, 10, align=A)
        web = posts + bd.Pos(0, 0, 3) * bd.Box(20, 0.7, 4, align=A)
        self.assertEqual(read(web, (0, 0.35, 5), (0, 1, 0), 0.7), (True, 2), "a web between two posts: two sides")
        tube = bd.Cylinder(10, 20, align=A) - bd.Cylinder(9.3, 20, align=A)
        self.assertEqual(read(tube, (10, 0, 6), (1, 0, 0), 0.7), (True, 2), "a tube's wall: a ring")
        skin = bd.Box(30, 30, 30) - bd.Pos(0, 0, 3.3) * bd.Sphere(11)
        self.assertEqual(read(skin, (0, 0, 15), (0, 0, 1), 0.7), (True, 2), "a skin over a cavity: all round")
        self.assertEqual(read(bd.Box(20, 20, 0.5), (1, 2, 0.25), (0, 0, 1), 0.5), (False, 0), "a plate alone: none")
        pin = base + bd.Pos(0, 0, 2) * bd.Cylinder(0.25, 10, align=A)
        self.assertEqual(read(pin, (0.25, 0, 7), (1, 0, 0), 0.5), (False, 1), "a pin on its foot: one side")
        cup = bd.Cylinder(10, 20, align=A) - bd.Pos(0, 0, 2) * bd.Cylinder(9.3, 20, align=A)
        self.assertEqual(read(cup, (10, 0, 12), (1, 0, 0), 0.7), (True, 2), "a cup's wall: its floor all round")
        # the land a 90 deg countersink leaves round a hole, 0.6 mm: joined to the plate round its whole rim,
        # whichever of its faces it is read from and whichever side of the hole
        land = bd.Box(30, 20, 3, align=A) - bd.Cylinder(1.7, 3, align=A) - bd.Pos(0, 0, 0.6) * bd.Cone(1.7, 4.1, 2.4, align=A)
        for x in (1.75, -1.75):
            self.assertEqual(read(land, (x, 0, 0), (0, 0, -1), 0.65), (True, 2), "a countersink's land, from below")
        slope = np.array([-1.0, 0.0, 1.0]) / math.sqrt(2.0)
        self.assertEqual(read(land, (1.9, 0, 0.8), slope, 0.8 * math.sqrt(2.0) / 2.0), (True, 2), "from its cone")

    def test_the_mesh_check_answers_the_same_families(self) -> None:
        drained = TrappedTest.sealed - bd.Pos(0, 0, -1) * bd.Cylinder(2.5, 5, align=A)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "drained.stl"
            bd.export_stl(tunnel(8.0) + bd.Pos(50, 0, 0) * drained, str(path), tolerance=0.01)
            result = _dfm(path, process="printing", technology="sla")
        report = result.measurements
        bridge = near(result, "bridges", (0, 0, 6), 12.0, kind="bridge")
        self.assertAlmostEqual(bridge["length_mm"], 8.0, delta=0.05)
        hollow = items(result, "trapped_volumes")[0]
        self.assertEqual((hollow["sealed"], hollow["escape_holes"]), (False, 1))
        self.assertAlmostEqual(hollow["min_wall_mm"], 3.0, delta=0.05)
        # a mesh holds no cylinder: its holes up to the gaps' reach are the gaps whose rays cross a round hole
        # (the 5 mm drain is past it, and no hole here); its pins and details are exact geometry's
        self.assertEqual((report["holes"]["items"], report["holes"]["read_below_mm"]), ([], 3.0))
        self.assertEqual(outcome(result, "printing.hole_diameter")[0]["status"], "passed")
        self.assertEqual(sorted(report["not_measured"]), ["details", "pins"])
        self.assertEqual(outcome(result, "printing.pin_diameter")[0]["status"], "not_evaluated")
        self.assertIn("not judged on a mesh: holes over 3 mm as holes", result.summary)
        json.dumps(report, allow_nan=False)

    def test_a_sliver_is_sampled_along_its_length_and_spans_read_far_from_the_origin(self) -> None:
        # a 100 x 0.01 mm facet (a lattice strut's): points along its length at the cap's spacing, not a square
        # grid by its longest side (1891 points a facet, 183000 on a 97-triangle region)
        sliver = np.array([[[0, 0, 0], [100, 0, 0], [100, 0.01, 0]]], dtype=float)
        points = mo.spread_points(np.vstack([sliver, sliver + [0, 1, 0]]), cap=200)
        self.assertLess(len(points), 400)
        self.assertAlmostEqual(float(np.ptp(points[:, 0])), 100.0, places=9)
        # the distances to the supports, by products, keep their digits 1000 mm off the origin
        far = np.array([1000.0, -700.0, 300.0])
        ring = np.array([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]], dtype=float) + far
        found = mo.span(np.array([[5.0, 5.0, 0.0]]) + far, ring, np.roll(ring, -1, axis=0))
        self.assertEqual((found["kind"], found["length_mm"]), ("bridge", 10.0))


if __name__ == "__main__":
    unittest.main()
