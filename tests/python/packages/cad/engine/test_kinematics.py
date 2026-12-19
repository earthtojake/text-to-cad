"""Kinematics: build123d's joints harvested into the xbf's mechanism (AP242's links, pairs,
ground and configurations) and read back; a chain's links and a prismatic pair; a pair the
built tree contradicts refused by name, a child that ``attach`` turned at its joint's zero though
it was built where it stands, and a moving joint whose part was mirrored; a connection an edit removes gone
from the next build in the same process; ``posed`` by a configuration's name and by joint values
placing a part where the closed form and the sampler say, a model of its own whose STEP carries no
mechanism and whose xbf keeps it at the asked values; what a pose names wrong refused by name; a
mechanism state outside its joint's range failing the build in one line, one on a bound built; the structure's ``kinematics`` the same from the file and from the
build; a document served at a pose; the mechanism subtree AP242's names and nothing else."""

from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import tempfile
import textwrap
import time
import unittest
from typing import Any
from pathlib import Path

import numpy as np

from cad._engine import build as engine_build
from cad._engine import document, mechanism
from tests.python.support.canonical import differences

HINGE = """
import build123d as bd
from cad.build123d import mechanism_state
from cad._engine import step, model


@model("XBF/hinge.xbf")
@step(out="hinge.step")
def hinge():
    base = bd.Box(100, 60, 20)
    base.label = "base"
    arm = bd.Box(120, 20, 10, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    arm.label = "arm"
    bd.RevoluteJoint("elbow", base, axis=bd.Axis((40, 0, 20), (0, 1, 0)), angular_range=(-10, 120))
    bd.RigidJoint("mount", arm, bd.Location())
    {connect}
    root = bd.Compound(children=[base, arm], label="hinge")
    {after}
    mechanism_state(root, "raised", elbow=90)
    mechanism_state(root, "flat", {flat})
    return root
"""
CONNECT = 'base.joints["elbow"].attach(arm.joints["mount"], angle=30)'

CHAIN = """
import build123d as bd
from cad.build123d import mechanism_state
from cad._engine import model


@model("XBF/lift.xbf")
def lift():
    base = bd.Box(80, 80, 10)
    base.label = "base"
    carriage = bd.Box(30, 30, 10)
    carriage.label = "carriage"
    clamp = bd.Box(10, 30, 10, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.CENTER))
    clamp.label = "clamp"
    arm = bd.Box(5, 40, 5, align=(bd.Align.MIN, bd.Align.MIN, bd.Align.CENTER))
    arm.label = "arm"
    bd.LinearJoint("lift", base, axis=bd.Axis((0, 0, 5), (0, 0, 1)), linear_range=(10, 90))
    bd.RigidJoint("bore", carriage, bd.Location())
    base.joints["lift"].attach(carriage.joints["bore"], position=40)
    bd.RigidJoint("side", carriage, bd.Location((15, 0, 0)))
    bd.RigidJoint("back", clamp, bd.Location())
    carriage.joints["side"].attach(clamp.joints["back"])
    bd.RevoluteJoint("wrist", clamp, axis=bd.Axis((10, 0, 0), (1, 0, 0)), angular_range=(-90, 90))
    bd.RigidJoint("hub", arm, bd.Location())
    clamp.joints["wrist"].attach(arm.joints["hub"], angle=0)
    root = bd.Compound(children=[base, carriage, clamp, arm], label="lift")
    mechanism_state(root, "top", lift=90, wrist=45)
    return root
"""

# A wheel steered about its kingpin, the joint's range the steering lock, and a state of the
# model's own turning it to {turned} degrees.
CAR = """
import build123d as bd
from cad.build123d import mechanism_state
from cad._engine import model


@model("XBF/car.xbf")
def car():
    body = bd.Box(400, 200, 50)
    body.label = "body"
    wheel = bd.Pos(150, 120, 0) * bd.Cylinder(30, 20, rotation=(90, 0, 0))
    wheel.label = "wheel"
    kingpin = bd.Axis((150, 120, 0), (0, 0, 1))
    bd.RevoluteJoint("steer", body, axis=kingpin, angular_range=(-30, 30))
    bd.RigidJoint("steer", wheel, bd.Plane(origin=kingpin.position, z_dir=kingpin.direction).location)
    body.joints["steer"].attach(wheel.joints["steer"], angle=0)
    return mechanism_state(bd.Compound(children=[body, wheel], label="car"), "turned_left", steer={turned})
"""


# A base built 300 mm out and a rotor on its joint's axis, given in world coordinates ({axis}).
ROTOR = """
import build123d as bd
from cad._engine import model


@model("XBF/rotor.xbf")
def rotor():
    base = bd.Pos(300, 0, 0) * bd.Box(40, 40, 10)
    base.label = "base"
    disc = bd.Pos(300, 0, 10) * bd.Cylinder(15, 4)
    disc.label = "disc"
    bd.RevoluteJoint("spin", base, axis={axis})
    bd.RigidJoint("hub", disc, bd.Location(disc.location.position))
    base.joints["spin"].attach(disc.joints["hub"], angle=0)
    return bd.Compound(children=[base, disc], label="rotor")
"""

# tom's wrist pitch: a forearm built 500 mm out, a small servo near its elbow end ({mount}: fastened
# to the tube by rigid joints) holding the wrist's joint, on {axis}. In world coordinates the axis
# crosses the tube's far end, 162 mm from the servo; in the forearm's own, it lands by the origin.
WRIST = """
import build123d as bd
from cad._engine import model


@model("XBF/forearm.xbf")
def forearm():
    at = bd.Pos(500, 0, 300)
    tube = at * bd.Box(200, 30, 30, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.CENTER))
    tube.label = "tube"
    servo = at * bd.Pos(20, 0, 25) * bd.Box(20, 10, 15)
    servo.label = "servo"
    hand = at * bd.Pos(200, 0, 0) * bd.Box(40, 20, 20, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.CENTER))
    hand.label = "hand"
    {mount}
    wrist = {axis}
    bd.RevoluteJoint("wrist", servo, axis=wrist, angular_range=(-90, 90))
    bd.RigidJoint("wrist", hand, bd.Plane(origin=wrist.position, z_dir=wrist.direction).location)
    servo.joints["wrist"].attach(hand.joints["wrist"], angle=0)
    return bd.Compound(children=[tube, servo, hand], label="forearm")
"""
MOUNT = """bd.RigidJoint("mount", tube, at * bd.Location((20, 0, 15)))
    bd.RigidJoint("mount", servo, at * bd.Location((20, 0, 15)))
    tube.joints["mount"].attach(servo.joints["mount"])"""


def _arm_tip(q: float) -> np.ndarray:
    """The arm's corner (120, 10, 10) of its own frame, at elbow ``q``, in closed form: the joint
    frame sits at (40, 0, 20) with X along +Z, Y along +X and Z (the axis) along +Y, and the arm's
    frame is it turned by ``q`` about Z: X' = (sin q, 0, cos q), Y' = (cos q, 0, -sin q)."""
    s, c = math.sin(math.radians(q)), math.cos(math.radians(q))
    return np.array([40 + 120 * s + 10 * c, 10, 20 + 120 * c - 10 * s])


def _vertices(loaded: document.Loaded, name: str | tuple[str, ...], matrices: list | None = None) -> np.ndarray:
    """Every vertex of the instance named ``name`` (or whose path ends in the names ``name`` holds),
    where the document places it (or where ``matrices``, the structure's instance matrices at a pose, do)."""
    from nanocct.TopAbs import TopAbs_VERTEX
    from nanocct.TopExp import TopExp
    from nanocct.NCollection import NCollection_IndexedMap
    from nanocct.TopTools import TopTools_ShapeMapHasher
    from nanocct.TopoDS import TopoDS_Shape
    from nanocct.BRep import BRep_Tool
    import nanocct.TopoDS as TopoDS

    tail = (name,) if isinstance(name, str) else name
    index, instance = next((at, i) for at, i in enumerate(loaded.instances) if tuple(i.path[-len(tail):]) == tail)
    shape = loaded.prototypes[instance.prototype].shape
    mapped = NCollection_IndexedMap[TopoDS_Shape, TopTools_ShapeMapHasher]()
    TopExp.MapShapes_s(shape, TopAbs_VERTEX, mapped)
    matrix = np.array(instance.matrix if matrices is None else matrices[index]).reshape(4, 4).T
    points = []
    for at in range(1, mapped.Extent() + 1):
        point = BRep_Tool.Pnt_s(TopoDS.Vertex(mapped.FindKey(at)))
        points.append((matrix @ np.array([point.X(), point.Y(), point.Z(), 1.0]))[:3])
    return np.array(points)


def _has_point(points: np.ndarray, point: np.ndarray) -> bool:
    return bool(np.min(np.linalg.norm(points - point, axis=1)) < 1e-6)


def _sampled(path: Path, pose: Any) -> list:
    """Every instance's matrix at ``pose``, as the viewer and the snapshot pose a document
    (``mechanism.posed_structure``)."""
    posed = mechanism.posed_structure(document.Loaded(path).structure(), pose)
    return [instance["matrix"] for instance in posed["instances"]]


# A posed file is a model of its own: the hinge at a state, never an export's option.
POSED = """
from cad.build123d import posed
from cad._engine import step, model
from hinge import hinge


@model("XBF/{name}.xbf")
@step(out="{name}.step")
def {name}():
    return posed(hinge().shape, {state})
"""


class _Folder(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="engine-kinematics-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def build(self, name: str, source: str, *, ok: bool = True) -> dict:
        script = self.folder / f"{name}.py"
        script.write_text(textwrap.dedent(source), encoding="utf-8")
        os.utime(script, ns=(time.time_ns(), time.time_ns()))
        report = engine_build.build(script, [name], cwd=self.folder)[0]
        self.assertEqual(report["ok"], ok, report)
        return report

    def hinge(self, connect: str = CONNECT, after: str = "pass", flat: str = "elbow=0", ok: bool = True) -> dict:
        return self.build("hinge", HINGE.format(connect=connect, after=after, flat=flat), ok=ok)


class HingeTest(_Folder):
    def test_a_hinge_given_an_angle_reference_measures_its_angle_from_it(self) -> None:
        # build123d puts the arm on the frame at the axis whose X is the reference, on any axis (0.15; before it,
        # only where the axis was the part's Z): the angle kept is the one connected at, and a pose is build123d's.
        path = self.folder / "XBF/hinge.xbf"
        for axis, reference in (((0, 1, 0), (1, 0, 0)), ((0, 0, 1), (0, 1, 0)), ((1, 0, 0), (0, 1, 0))):
            with self.subTest(axis=axis):
                source = HINGE.replace("(0, 1, 0)), angular_range", f"{axis}), angle_reference={reference}, angular_range")
                self.assertNotEqual(source, HINGE)
                built = {}
                for angle in (30, 90):
                    self.build("hinge", source.format(connect=CONNECT.replace("30", str(angle)), after="pass", flat="elbow=0"))
                    loaded = document.Loaded(path)
                    self.assertEqual(loaded.mechanism.as_built, {"elbow": (float(angle),)})
                    built[angle] = _vertices(loaded, "arm")
                np.testing.assert_allclose(_vertices(loaded, "arm", _sampled(path, {"elbow": 30})), built[30], atol=1e-9)

    def test_a_hinge_round_trips_through_the_xbf(self) -> None:
        self.hinge()
        path = self.folder / "XBF/hinge.xbf"
        loaded = document.Loaded(path)
        found = loaded.mechanism
        self.assertIsNotNone(found, "the document holds the mechanism")
        self.assertEqual([link.name for link in found.links], ["base", "arm"])
        self.assertEqual(found.ground, 0)
        (pair,) = found.pairs
        self.assertEqual((pair.label, pair.kind, pair.links, pair.limits), ("elbow", "revolute", (0, 1), ((-10.0, 120.0),)))
        # transform_item_1, in the base's frame: the joint's axis through (40, 0, 20) along +Y.
        np.testing.assert_allclose(pair.frames[0][:6], [40, 0, 20, 0, 1, 0], atol=1e-12)
        self.assertEqual(found.as_built, {"elbow": (30.0,)})
        self.assertEqual(found.configurations, {"flat": {"elbow": (0.0,)}, "raised": {"elbow": (90.0,)}})
        # The subtree is AP242's: the pair's entity, found by the GUID the root label carries.
        from nanocct.Standard import Standard_GUID

        root = next(label for label in mechanism._children_of(loaded.doc.Main())
                    if label.IsAttribute(Standard_GUID(mechanism.GUID)))
        top = root.FindChild(1, False)
        self.assertEqual(mechanism._string(mechanism._named(top), "entity"), "MECHANISM_REPRESENTATION")
        self.assertEqual(mechanism._string(mechanism._named(top.FindChild(2, False).FindChild(1, False)), "entity"),
                         "REVOLUTE_PAIR_WITH_RANGE")
        self.assertEqual(mechanism._real(mechanism._named(top.FindChild(2, False).FindChild(1, False)),
                                         "upper_limit_actual_rotation"), 120.0)
        # The structure carries it, the same from the file as from the build's tree but for the placements the file
        # holds in their canonical form.
        structure = loaded.structure()
        made = document.tree_structure(document.saved(path), path)
        self.assertEqual(differences(structure["kinematics"], made["kinematics"]), [])
        block = structure["kinematics"]
        self.assertEqual([link["instances"] for link in block["links"]], [[0], [1]])
        self.assertEqual(block["pairs"][0]["type"], "revolute")
        self.assertEqual(block["asBuilt"], {"elbow": 30.0})
        self.assertEqual(block["configurations"], {"flat": {"elbow": 0.0}, "raised": {"elbow": 90.0}})
        self.assertIsNone(block["loop"])
        # As built, the arm stands where attach put it.
        self.assertTrue(_has_point(_vertices(loaded, "arm"), _arm_tip(30)))

    def test_an_edit_of_a_joint_rewrites_the_xbf(self) -> None:
        self.hinge()
        report = self.hinge(flat="elbow=-5")
        self.assertTrue(report["files"][str(self.folder / "XBF/hinge.xbf")]["written"])
        self.assertEqual(document.Loaded(self.folder / "XBF/hinge.xbf").mechanism.configurations["flat"], {"elbow": (-5.0,)})

    def test_posed_places_the_arm_where_the_sampler_and_the_closed_form_say(self) -> None:
        self.hinge()
        hinge = self.folder / "XBF/hinge.xbf"
        for name, state, q in (("raised", '"raised"', 90.0), ("by_value", '{"elbow": 45}', 45.0)):
            self.build(name, POSED.format(name=name, state=state))
            made = document.Loaded(self.folder / f"XBF/{name}.xbf")
            arm = next(at for at, instance in enumerate(made.instances) if instance.path[-1] == "arm")
            # The posed model's arm is where the sampler poses the hinge's.
            np.testing.assert_allclose(made.instances[arm].matrix, _sampled(hinge, json.loads(state))[arm], atol=1e-9)
            self.assertTrue(_has_point(_vertices(made, "arm"), _arm_tip(q)), name)
            self.assertTrue(_has_point(_vertices(made, "base"), np.array([50.0, 30.0, 10.0])), "the ground stays")
            # Its xbf keeps the mechanism, the asked values its as-built state, its states as they were.
            self.assertAlmostEqual(made.mechanism.as_built["elbow"][0], q, places=9)
            self.assertEqual(made.mechanism.configurations, {"flat": {"elbow": (0.0,)}, "raised": {"elbow": (90.0,)}})
            # The STEP is placed alike and carries none of the mechanism: OCCT writes no AP242 kinematics.
            step = self.folder / f"{name}.step"
            self.assertTrue(_has_point(_vertices(document.Loaded(step), "arm"), _arm_tip(q)), name)
            text = step.read_text(encoding="utf-8", errors="replace")
            self.assertEqual([word for word in ("_PAIR", "MECHANISM", "KINEMATIC") if word in text], [])
        # The hinge's own STEP is as built.
        self.assertTrue(_has_point(_vertices(document.Loaded(self.folder / "hinge.step"), "arm"), _arm_tip(30)))

    def test_what_a_pose_names_wrong_is_refused_by_name(self) -> None:
        self.hinge()
        for state, words in (('{"elbw": 10}', ["'elbw'", "elbow"]), ('{"elbow": 150}', ["'elbow'", "150", "[-10, 120]"]),
                             ('"folded"', ["'folded'", "flat, raised"]), ('{"elbow": [1, 2]}', ["'elbow'", "a number"])):
            report = self.build("refused", POSED.format(name="refused", state=state), ok=False)
            for word in words:
                self.assertIn(word, report["error"], state)
            self.assertFalse((self.folder / "refused.step").exists(), state)

    def test_a_configuration_naming_no_joint_fails_the_build(self) -> None:
        report = self.hinge(flat="elbw=0", ok=False)
        self.assertIn("names no joint 'elbw'", report["error"])
        self.assertIn("elbow", report["error"])

    def test_a_part_moved_after_it_was_connected_is_refused_by_name(self) -> None:
        # Connected after the compound holding the arm was made: the arm is not where the joint
        # put it, a pair AP242 has no value for. The document is refused, not written.
        report = self.hinge(connect="pass", after=CONNECT, ok=False)
        self.assertIn("joint 'elbow' cannot be kept: hinge/arm is not where it can put it", report["error"])
        self.assertFalse((self.folder / "XBF/hinge.xbf").exists())

    def test_a_snapshot_draws_a_pose_and_refuses_a_bad_one_before_it_renders(self) -> None:
        from cad._engine.snapshot import SnapshotRefused, snapshot

        self.hinge()
        path = self.folder / "XBF/hinge.xbf"
        out = self.folder / "stale.png"
        for pose, words in (({"elbw": 1}, "names no joint 'elbw'"), ({"elbow": 150}, "'elbow' at 150 deg is outside"),
                            ("folded", "no mechanism state 'folded'")):
            out.write_bytes(b"before")
            with self.assertRaisesRegex(SnapshotRefused, words):
                snapshot(path, out, pose=pose, size=(160, 120), daemon=False)
            self.assertEqual(out.read_bytes(), b"before", "a refused snapshot keeps the picture at OUT")
        rest = snapshot(path, self.folder / "rest.png", camera="front", size=(160, 120), daemon=False)
        raised = snapshot(path, self.folder / "raised.png", camera="front", size=(160, 120), daemon=False, pose="raised")
        self.assertIsNone(rest["pose"])
        self.assertEqual(raised["pose"], {"values": {"elbow": 90.0}, "configuration": "raised"})
        self.assertNotEqual((self.folder / "rest.png").read_bytes(), (self.folder / "raised.png").read_bytes())

    def test_a_document_is_posed_by_its_mechanism_and_a_bad_pose_is_refused(self) -> None:
        # What a snapshot at a pose draws (``mechanism.posed_structure``, of the structure the document's reader
        # reads): the instances where the mechanism places them, and a pose that names a joint wrong refused.
        from cad._engine.mechanism import KinematicsError, posed_structure
        from cad._engine.render.kept import Kept
        from cad._engine.serve import MeshCache

        self.hinge()
        plain = json.loads(json.dumps(Kept(self.folder / "XBF/hinge.xbf", meshes=MeshCache()).inspected()))
        self.assertEqual(plain["kinematics"]["asBuilt"], {"elbow": 30.0})
        posed = posed_structure(plain, {"elbow": 90})
        self.assertEqual(posed["instances"][0]["matrix"], plain["instances"][0]["matrix"])
        arm = np.array(posed["instances"][1]["matrix"]).reshape(4, 4).T
        np.testing.assert_allclose((arm @ np.array([120.0, 10.0, 10.0, 1.0]))[:3], _arm_tip(90), atol=1e-9)
        self.assertEqual(posed["kinematics"]["pose"], {"values": {"elbow": 90.0}, "configuration": None})
        with self.assertRaises(KinematicsError) as refused:
            posed_structure(plain, {"elbw": 1})
        self.assertIn("'elbw'", str(refused.exception))


class RangeTest(_Folder):
    def test_a_state_outside_its_joint_s_range_fails_the_build_in_one_line_and_one_on_a_bound_builds(self) -> None:
        self.build("car", CAR.format(turned=30))  # the lock itself: within the range
        xbf = self.folder / "XBF/car.xbf"
        self.assertEqual(document.Loaded(xbf).mechanism.configurations, {"turned_left": {"steer": (30.0,)}})
        before = xbf.read_bytes()
        report = self.build("car", CAR.format(turned=32), ok=False)
        self.assertEqual(report["error"].splitlines()[-1],
                         "cad._engine.mechanism.KinematicsError: mechanism state 'turned_left' of car puts joint "
                         "'steer' at 32 deg, outside its range -30 to 30")
        self.assertEqual(xbf.read_bytes(), before, "the refused build leaves the file the build before wrote")
        # Past a bound by less than the six digits a value shows: every digit.
        report = self.build("car", CAR.format(turned=-30.0000002), ok=False)
        self.assertIn("puts joint 'steer' at -30.0000002 deg, outside its range -30 to 30", report["error"])
        self.build("car", CAR.format(turned=-30))
        self.assertEqual(document.Loaded(xbf).mechanism.configurations, {"turned_left": {"steer": (-30.0,)}})

    def test_a_pose_outside_its_joint_s_range_keeps_its_refusal(self) -> None:
        from cad._engine.snapshot import SnapshotRefused, snapshot

        self.build("car", CAR.format(turned=30))
        path = self.folder / "XBF/car.xbf"
        refusal = "the pose: joint 'steer' at 32 deg is outside its range [-30, 30] deg"
        with self.assertRaises(mechanism.KinematicsError) as refused:
            mechanism.resolve(document.Loaded(path).structure()["kinematics"], {"steer": 32})
        self.assertEqual(str(refused.exception), refusal)
        out = self.folder / "stale.png"
        out.write_bytes(b"before")
        with self.assertRaises(SnapshotRefused) as refused:
            snapshot(path, out, pose={"steer": 32}, size=(160, 120), daemon=False)
        self.assertEqual(str(refused.exception), f"--pose: {refusal}")
        self.assertEqual(out.read_bytes(), b"before", "a refused snapshot keeps the picture at OUT")


# Two parts each with a joint, placed, the hub's joint connected to the arm's or not ({attach}); at hub
# (12, 2, 4) its joint stands where the arm's does, so the connection moves nothing.
KIT = """
import build123d as bd
from cad._engine import model


@model("XBF/kit.xbf")
def kit():
    a = bd.Solid.make_box(4, 4, 4)
    b = bd.Solid.make_cylinder(1, 6)
    bd.RigidJoint("ja", a, bd.Location((2, 2, 4)))
    bd.RevoluteJoint("jb", b, bd.Axis.Z)
    arm = a.moved(bd.Location((10, 0, 0)))
    hub = b.moved(bd.Location({hub}))
    arm.label, hub.label = "arm", "hub"
    {attach}
    return bd.Compound(children=[hub, arm], label="kit")
"""
KIT_ATTACH = 'hub.joints["jb"].attach(arm.joints["ja"], angle=0)'


class JointMemoTest(_Folder):
    def test_a_body_with_joints_is_retained_and_an_edited_joint_runs_it_again(self) -> None:
        from unittest import mock

        # A joint on a part keys the compound that holds it: an unchanged build replays the body
        # (the whole-model skip of a warm worker, held by test_previous, set aside to see it).
        skip = mock.patch.object(engine_build, "_previous", return_value=({"used": False, "reason": "set aside"}, None))
        skip.start()
        self.addCleanup(skip.stop)
        self.hinge()
        warm = self.hinge()
        self.assertEqual((warm["memo"]["uncached"], warm["memo"]["bodies_run"], warm["memo"]["bodies_skipped"]),
                         (0, 0, 1), warm["memo"])
        self.assertEqual(document.Loaded(self.folder / "XBF/hinge.xbf").mechanism.as_built, {"elbow": (30.0,)})
        # A joint unconnected keys too.
        lone = """
            import build123d as bd
            from cad._engine import model

            @model("XBF/lone.xbf")
            def lone():
                a = bd.Box(10, 10, 10)
                bd.RigidJoint("top", a, bd.Location((0, 0, 5)))
                return bd.Compound(children=[a])
            """
        self.build("lone", lone)
        self.assertEqual(self.build("lone", lone)["memo"]["bodies_skipped"], 1)
        # The angle connected at is the joint's: an edit of it misses, and the arm moves.
        moved = self.hinge(connect=CONNECT.replace("angle=30", "angle=60"))
        self.assertEqual(moved["memo"]["bodies_run"], 1)
        loaded = document.Loaded(self.folder / "XBF/hinge.xbf")
        self.assertEqual(loaded.mechanism.as_built, {"elbow": (60.0,)})
        self.assertTrue(_has_point(_vertices(loaded, "arm"), _arm_tip(60)))
        # A range keys the joint: an edit of it alone, which moves nothing, is no hit of the old
        # joint (a copy of the base hands its joints on: a hit would hand back the first run's).
        source = HINGE.format(connect="base = base.moved(bd.Location()); " + CONNECT, after="pass", flat="elbow=0")
        self.build("hinge", source)
        self.build("hinge", source.replace("(-10, 120)", "(-20, 100)"))
        self.assertEqual(document.Loaded(self.folder / "XBF/hinge.xbf").mechanism.pairs[0].limits, ((-20.0, 100.0),))

    def test_a_connection_an_edit_removes_is_gone_from_the_next_build(self) -> None:
        # The placed parts are hits of the first build's operations: what its attach left on their joints
        # is no part of them, so the next build is the one a fresh process makes, without the pair.
        for hub in ("(12, 2, 4)", "(0, 10, 0)"):  # where the connection moves nothing, and where it moves the arm
            with self.subTest(hub=hub):
                self.build("kit", KIT.format(hub=hub, attach=KIT_ATTACH))
                self.assertEqual([pair.label for pair in document.Loaded(self.folder / "XBF/kit.xbf").mechanism.pairs],
                                 ["jb"])
                report = self.build("kit", KIT.format(hub=hub, attach="pass"))
                self.assertGreater(report["memo"]["hits"], 0, report["memo"])
                self.assertIsNone(document.Loaded(self.folder / "XBF/kit.xbf").mechanism)

    def test_each_placement_of_a_child_holds_its_own_joints(self) -> None:
        self.build("pegs", """
            import build123d as bd
            from cad._engine import model

            SEEN = {}


            @model("XBF/peg.xbf")
            def peg():
                peg = bd.Box(2, 2, 6)
                bd.RigidJoint("base", peg, bd.Location((0, 0, -3)))
                return peg


            @model("XBF/pegs.xbf")
            def pegs():
                first, second, third = peg().shape, bd.Pos(10, 0, 0) * peg().shape, peg().shape
                bd.RigidJoint("front", first, bd.Location())
                bd.RigidJoint("rear", third, bd.Location())
                SEEN.update(shared=first.joints is third.joints, first=sorted(first.joints), third=sorted(third.joints),
                            parents=[joint.parent is shape for shape in (first, third) for joint in shape.joints.values()])
                return bd.Compound(children=[first, second, third], label="pegs")
            """)
        import sys

        seen = sys.modules["pegs"].SEEN
        self.assertFalse(seen["shared"])
        self.assertEqual((seen["first"], seen["third"]), (["base", "front"], ["base", "rear"]))
        self.assertTrue(all(seen["parents"]), "each placement's joints are on it")


NESTED = """
import build123d as bd
from cad._engine import model


@model("XBF/nested.xbf")
def nested():
    base = bd.Box(100, 60, 20)
    base.label = "base"
    # The arm sits inside a group the assembly places by a location of its own, at elbow 30: no
    # attach (which composes locations in each part's own compound) places it.
    group_at = bd.Location((10, 5, 0), (0, 0, 20))
    joint = bd.Axis((40, 0, 20), (0, 1, 0)).location
    arm = (group_at.inverse() * joint * bd.Rotation(0, 0, 30)) * bd.Box(
        120, 20, 10, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    arm.label = "arm"
    bd.RevoluteJoint("elbow", base, axis=bd.Axis((40, 0, 20), (0, 1, 0)), angular_range=(-10, 120))
    bd.RigidJoint("elbow", arm, arm.location)  # the joint's frame: the arm's own origin
    more = []
    {extra}
    group = bd.Compound(children=[arm], label="arm_group")
    group.location = group_at
    return bd.Compound(children=[base, group, *more], label="nested")
"""
SPARE = """spare = bd.Pos(0, 0, -40) * bd.Box(5, 5, 5)
    spare.label = "spare"
    bd.RigidJoint("elbow", spare, spare.location)
    more.append(spare)"""


MOUNTED = """
import build123d as bd
from cad._engine import model


@model("XBF/mounted.xbf")
def mounted():
    base = bd.Box(60, 60, 4)
    base.label = "base"
    # A sub-assembly whose plate holds the inner pair's moving joint, its wheel the rigid one,
    # mounted on the base by a hinge about X at z 10.
    plate = bd.Pos(0, 0, 10) * bd.Box(30, 30, 2)
    plate.label = "plate"
    wheel = bd.Pos(5, 0, 12) * bd.Cylinder(6, 1)
    wheel.label = "wheel"
    sub = bd.Compound(children=[plate, wheel], label="sub")
    spin = bd.RevoluteJoint("spin", plate, axis=bd.Axis((5, 0, 0), (0, 0, 1)), angular_range=(-360, 360))
    bd.RigidJoint("spin", wheel, spin.location)
    mount = bd.RevoluteJoint("mount", base, axis=bd.Axis((0, 0, 10), (1, 0, 0)), angular_range=(-180, 180))
    bd.RigidJoint("mount", sub, mount.location)
    return bd.Compound(children=[base, sub], label="mounted")
"""


class NestedTest(_Folder):
    def test_joints_in_a_nested_assembly_pair_by_label_and_pose_exactly(self) -> None:
        self.build("nested", NESTED.format(extra="pass"))
        path = self.folder / "XBF/nested.xbf"
        loaded = document.Loaded(path)
        found = loaded.mechanism
        # The pair is the two joints labelled `elbow`; its value is the placement's, the arm unmoved.
        self.assertEqual([(link.name, link.members) for link in found.links], [("base", [(0,)]), ("arm", [(1, 0)])])
        (pair,) = found.pairs
        self.assertEqual((pair.label, pair.kind, pair.links), ("elbow", "revolute", (0, 1)))
        self.assertAlmostEqual(found.as_built["elbow"][0], 30.0, places=9)
        self.assertTrue(_has_point(_vertices(loaded, "arm"), _arm_tip(30)))
        self.assertEqual(differences(loaded.structure()["kinematics"],
                                     document.tree_structure(document.saved(path), path)["kinematics"]), [])
        for pose, q in (({"elbow": 90}, 90.0), ({"elbow": -10}, -10.0)):
            self.assertTrue(_has_point(_vertices(loaded, "arm", _sampled(path, pose)), _arm_tip(q)), pose)

    def test_a_mounted_sub_assembly_carries_its_inner_pairs_base(self) -> None:
        # The plate holds the inner pair's moving joint and no pair moves it: it is the
        # sub-assembly's, so posing the mount carries it (not left on the ground).
        self.build("mounted", MOUNTED)
        path = self.folder / "XBF/mounted.xbf"
        found = document.Loaded(path).mechanism
        links = {link.name: link.members for link in found.links}
        self.assertEqual(links, {"base": [(0,)], "sub": [(1,), (1, 0)], "wheel": [(1, 1)]})
        self.assertEqual({pair.label: pair.links for pair in found.pairs}, {"mount": (0, 1), "spin": (1, 2)})
        # ``posed`` moves the sub-assembly and the plate inside it once, as the sampler does.
        self.build("mounted_up", """
from cad.build123d import posed
from cad._engine import model
from mounted import mounted


@model("XBF/mounted_up.xbf")
def mounted_up():
    return posed(mounted().shape, {"mount": 90})
""")
        plate = _vertices(document.Loaded(self.folder / "XBF/mounted_up.xbf"), "plate")
        np.testing.assert_allclose(plate, _vertices(document.Loaded(path), "plate", _sampled(path, {"mount": 90})),
                                   atol=1e-9)
        # A quarter turn about +X through z 10: the plate's corner (15, 15, 11) stands at (15, -1, 25).
        self.assertTrue(_has_point(plate, np.array([15.0, -1.0, 25.0])), plate)
        self.assertFalse(_has_point(plate, np.array([15.0, 15.0, 11.0])), "the plate left where it was built")

    def test_a_moving_joint_matching_two_rigid_joints_alike_warns_and_pairs_with_neither(self) -> None:
        # A second rigid `elbow` as near the base's as the arm's: the pair is ambiguous.
        report = self.build("nested", NESTED.format(extra=SPARE))
        self.assertIn("joint 'elbow' on nested/base matches the rigid joints 'elbow'",
                      " ".join(report["kinematics"]["warnings"]))
        # The warning is the build's report: the document holds what AP242 can say, no pair.
        kinematics = document.Loaded(self.folder / "XBF/nested.xbf").structure()["kinematics"]
        self.assertEqual((kinematics["pairs"], kinematics["warnings"]), ([], []))

    def test_attach_wins_over_a_label(self) -> None:
        # The hinge connects `elbow` to the arm's `mount`; a spare's rigid `elbow` pairs with nothing.
        self.hinge(connect=CONNECT + "; " + SPARE.replace("\n    ", "; ").replace("more.append(spare)", "pass"),
                   after='root = bd.Compound(children=[base, arm, spare], label="hinge")')
        loaded = document.Loaded(self.folder / "XBF/hinge.xbf")
        self.assertEqual([(pair.label, pair.links) for pair in loaded.mechanism.pairs], [("elbow", (0, 1))])
        self.assertEqual([link["instances"] for link in loaded.structure()["kinematics"]["links"]], [[0, 2], [1]])


PIVOT = """
import build123d as bd
from cad._engine import model


@model("XBF/bike.xbf")
def bike():
    # Two parts placed where they stand, a revolute pair between them by label: no attach.
    frame = bd.Box(200, 40, 20)
    frame.label = "frame"
    engine = bd.Pos(60, 0, -40) * bd.Box(60, 30, 30)
    engine.label = "engine"
    point = (40, 0, -30)
    bd.RevoluteJoint("pivot", frame, axis=bd.Axis(point, (0, 1, 0)), angular_range=(-5, 12))
    bd.RigidJoint("pivot", engine, {at})
    parts = [frame, engine]
    {extra}
    return bd.Compound(children=parts, label="bike")
"""
ON_AXIS = "bd.Plane(origin=point, z_dir=(0, 1, 0)).location"
# A shock fastened to the frame at one end and to the engine at the other: rigid joints make the
# three one body, and the pivot between frame and engine cannot move.
SHOCK = """shock = bd.Pos(100, 0, -10) * bd.Box(10, 10, 30)
    shock.label = "shock"
    for name, part, at in (("upper", frame, (100, 0, 0)), ("lower", engine, (100, 0, -20))):
        bd.RigidJoint(name, part, bd.Location(at))
        bd.RigidJoint(name, shock, bd.Location(at))
    parts.append(shock)"""


TURNED = """
import build123d as bd
from cad._engine import model


@model("XBF/bike.xbf")
def bike():
    # The pivot's part is turned: build123d makes the revolute's frame of the axis in that part's
    # frame, so its X is not the X a plane of the world datum has.
    frame = bd.Rot(0, 0, 30) * bd.Box(200, 40, 20)
    frame.label = "frame"
    engine = bd.Pos(60, 0, -40) * bd.Box(60, 30, 30)
    engine.label = "engine"
    point = (40, 0, -30)
    bd.RevoluteJoint("pivot", frame, axis=bd.Axis(point, (0, 1, 0)), angular_range=(-5, 12))
    bd.RigidJoint("pivot", engine, {at})
    return bd.Compound(children=[frame, engine], label="bike")
"""


# Two links read turned, as a STEP's leaves are, the lower built where it stands and connected at 0: a
# RigidJoint on a Plane of the axis takes its X from the world's Z, the hinge's frame from the link's own.
ZERO = """
import build123d as bd
from cad._engine import model


@model("XBF/elbow.xbf")
def elbow():
    turn = bd.Rot(30, 40, 50)
    upper = turn * bd.Box(100, 20, 20)
    upper.label = "upper"
    lower = turn * bd.Pos(100, 0, 0) * bd.Box(100, 20, 20)
    lower.label = "lower"
    axis = bd.Axis((50, 0, 0), (0, 1, 0)).located(turn)
    hinge = bd.RevoluteJoint("elbow", upper, axis=axis, angular_range=(-90, 90))
    bd.RigidJoint("elbow", lower, {at})
    hinge.attach(lower.joints["elbow"], angle=0)
    return bd.Compound(children=[upper, lower], label="elbow")
"""


# A wheel built at the origin, put on its axle by joint (its RigidJoint's Z turned onto the axle's X), and
# an arm connected twice: each a placement build123d's joints make, which the zero check leaves alone.
PLACED = """
import build123d as bd
from cad._engine import model


@model("XBF/placed.xbf")
def placed():
    base = bd.Box(10, 40, 40)
    base.label = "base"
    wheel = bd.Cylinder(15, 4)
    wheel.label = "wheel"
    bd.RevoluteJoint("axle", base, axis=bd.Axis.X)
    bd.RigidJoint("axle", wheel, bd.Location())
    base.joints["axle"].attach(wheel.joints["axle"])
    arm = bd.Box(120, 20, 10, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    arm.label = "arm"
    bd.RevoluteJoint("elbow", base, axis=bd.Axis((0, 0, 20), (0, 0, 1)), angular_range=(-10, 120))
    bd.RigidJoint("elbow", arm, bd.Location((0, 0, 20)))
    base.joints["elbow"].attach(arm.joints["elbow"], angle=30)
    base.joints["elbow"].attach(arm.joints["elbow"], angle=60)
    return bd.Compound(children=[base, wheel, arm], label="placed")
"""


# A side of a pair (a base and an arm joined by {joint}) and the other side made of it ({left}), across the
# plane x = -20.
MIRRORED = """
import build123d as bd
from cad._engine import model

MIRROR = bd.Plane.YZ.offset(-20)


@model("XBF/pair.xbf")
def pair():
    base = bd.Box(10, 10, 10)
    base.label = "base"
    arm = bd.Pos(5, 0, 15) * bd.Box(2, 2, 20)
    arm.label = "arm"
    axis = bd.Axis((5, 0, 5), (0, 1, 0))
    {joint}
    right = bd.Compound(children=[base, arm], label="right")
    left = {left}
    left.label = "left"
    return bd.Compound(children=[right, left], label="pair")
"""
HINGED = ('hinge = bd.RevoluteJoint("elbow", base, axis=axis, angular_range=(0, 90)); '
          'bd.RigidJoint("elbow", arm, hinge.location); hinge.attach(arm.joints["elbow"], angle={angle})')
ON_ITS_AXIS = "bd.Plane(origin=axis.position, z_dir=axis.direction).location"
MOVING = {
    "revolute": HINGED.format(angle=0),
    "linear": ('slide = bd.LinearJoint("elbow", base, axis=axis, linear_range=(0, 20)); '
               f'bd.RigidJoint("elbow", arm, {ON_ITS_AXIS}); slide.attach(arm.joints["elbow"], position=0)'),
    "cylindrical": ('both = bd.CylindricalJoint("elbow", base, axis=axis, linear_range=(0, 20), angular_range=(0, 90)); '
                    'bd.RigidJoint("elbow", arm, bd.Plane(origin=axis.position, x_dir=both.angle_reference, '
                    'z_dir=axis.direction).location); both.attach(arm.joints["elbow"], position=0, angle=0)'),
    "ball": ('ball = bd.BallJoint("elbow", base, bd.Location((5, 0, 5)), angular_range=((0, 90),) * 3); '
             'bd.RigidJoint("elbow", arm, ball.location); ball.attach(arm.joints["elbow"], angles=(0, 0, 0))'),
}
# The other side mirrored before its parts hold joints, and its joints built where it stands: its axis is
# the mirror of the first side's, turned end for end, so the same angle is the mirror of the same motion.
SIDES = """
import build123d as bd
from cad._engine import model

MIRROR = bd.Plane.YZ.offset(-20)


def side(name, mirrored):
    base = bd.Box(10, 10, 10)
    arm = bd.Pos(5, 0, 15) * bd.Box(2, 2, 20)
    if mirrored:
        base, arm = base.mirror(MIRROR), arm.mirror(MIRROR)
    base.label, arm.label = "base", "arm"
    axis = bd.Axis((-45, 0, 5), (0, -1, 0)) if mirrored else bd.Axis((5, 0, 5), (0, 1, 0))
    hinge = bd.RevoluteJoint("elbow", base, axis=axis, angular_range=(0, 90))
    bd.RigidJoint("elbow", arm, hinge.location)
    hinge.attach(arm.joints["elbow"], angle=0)
    return bd.Compound(children=[base, arm], label=name)


@model("XBF/pair.xbf")
def pair():
    return bd.Compound(children=[side("right", False), side("left", True)], label="pair")
"""


class RefusalTest(_Folder):
    def test_a_moving_joint_whose_part_was_mirrored_is_refused_at_any_value_and_of_every_kind(self) -> None:
        refusal = ("joint 'pair/left/base:elbow' cannot be kept: pair/left/base, which holds it, was mirrored after "
                   "the joint was made, and a mirror carries a joint to its mirrored place but not its motion")
        cases = [(f"{kind}, the assembly mirrored", joint, "right.mirror(MIRROR)") for kind, joint in MOVING.items()]
        cases += [("connected at 30", HINGED.format(angle=30), "right.mirror(MIRROR)"),
                  ("each part mirrored", MOVING["revolute"],
                   'bd.Compound(children=[base.mirror(MIRROR), arm.mirror(MIRROR)])'),
                  ("mirrored three times", MOVING["revolute"],
                   "right.mirror(MIRROR).mirror(bd.Plane.YZ).mirror(bd.Plane.YZ.offset(-20))")]
        for case, joint, left in cases:
            with self.subTest(case):
                report = self.build("pair", MIRRORED.format(joint=joint, left=left), ok=False)
                self.assertIn(refusal, report["error"])
                self.assertIn("Mirror the parts before they hold joints, and build the mirrored side's joints where "
                              "that side stands", report["error"])
                self.assertFalse((self.folder / "XBF/pair.xbf").exists(), "a refused document is not written")

    def test_two_mirrors_make_a_turn_and_a_mirrored_fixed_joint_is_kept(self) -> None:
        # Two reflections, across parallel planes or a plane and a point, are a move: the joint stays as built.
        for left in ("right.mirror(MIRROR).mirror(bd.Plane.YZ.offset(-40))", "right.mirror(MIRROR).scale(-1)"):
            with self.subTest(left):
                self.build("pair", MIRRORED.format(joint=MOVING["revolute"], left=left))
                found = document.Loaded(self.folder / "XBF/pair.xbf").mechanism
                self.assertEqual(found.as_built, {"pair/right/base:elbow": (0.0,), "pair/left/base:elbow": (0.0,)})
        fixed = ('bd.RigidJoint("fix", base, bd.Location((5, 0, 5))); '
                 'bd.RigidJoint("fix", arm, bd.Location((5, 0, 5))); base.joints["fix"].attach(arm.joints["fix"])')
        report = self.build("pair", MIRRORED.format(joint=fixed, left="right.mirror(MIRROR)"))
        self.assertNotIn("kinematics", report)

    def test_a_side_mirrored_before_its_joints_are_made_moves_as_the_mirror_of_the_other(self) -> None:
        self.build("pair", SIDES)
        path = self.folder / "XBF/pair.xbf"
        loaded = document.Loaded(path)
        posed = _sampled(path, {"pair/right/base:elbow": 45, "pair/left/base:elbow": 45})
        centres = {side: _vertices(loaded, ("pair", side, "arm"), posed).mean(axis=0) for side in ("right", "left")}
        # The arm turned 45 deg about the elbow (5, 0, 5): its centre from (5, 0, 15) to (12.07, 0, 12.07), and
        # on the other side to that point's mirror across x = -20.
        np.testing.assert_allclose(centres["right"], [5 + 10 * math.sin(math.pi / 4), 0, 5 + 10 * math.cos(math.pi / 4)],
                                   atol=1e-9)
        np.testing.assert_allclose(centres["left"], centres["right"] * [-1, 1, 1] + [-40, 0, 0], atol=1e-9)

    def test_a_child_turned_at_its_joint_s_zero_is_refused_and_one_at_the_joint_s_own_frame_stays(self) -> None:
        import build123d as bd

        report = self.build("elbow", ZERO.format(at="bd.Plane(origin=axis.position, z_dir=axis.direction).location"),
                            ok=False)
        self.assertRegex(report["error"], r"joint 'elbow' turns elbow/lower by 2\d\.\d+ deg at its zero, moving its "
                                          r"parts up to \d+(\.\d+)? mm: its RigidJoint stood at the joint's origin")
        self.assertIn("Build the RigidJoint at the frame the joint places it at, upper.joints['elbow'].location",
                      report["error"])
        self.assertFalse((self.folder / "XBF/elbow.xbf").exists(), "a refused document is not written")
        # At the hinge's own frame the lower link stays where it was built, as built 0.
        self.build("elbow", ZERO.format(at="hinge.location"))
        loaded = document.Loaded(self.folder / "XBF/elbow.xbf")
        self.assertEqual(loaded.mechanism.as_built, {"elbow": (0.0,)})
        lower = next(instance for instance in loaded.structure()["instances"] if instance["path"].endswith("lower"))
        built = mechanism._numpy(bd.Rot(30, 40, 50) * bd.Pos(100, 0, 0))
        np.testing.assert_allclose(np.array(lower["matrix"]).reshape(4, 4).T, built, atol=1e-9)

    def test_a_child_put_on_its_joint_and_one_connected_twice_are_placements(self) -> None:
        self.build("placed", PLACED)
        found = document.Loaded(self.folder / "XBF/placed.xbf").mechanism
        self.assertEqual(found.as_built["axle"], (0.0,))
        self.assertAlmostEqual(found.as_built["elbow"][0], 60.0, places=6)

    def test_a_child_frame_at_the_revolute_s_own_frame_is_joint_zero(self) -> None:
        # A rigid frame made of the world datum turns about the axis from the revolute's own by the
        # angle between their X's: outside a narrow range, no value of the pair, and refused.
        report = self.build("bike", TURNED.format(at="bd.Plane(origin=point, z_dir=(0, 1, 0)).location"), ok=False)
        self.assertIn("joint 'pivot' cannot be kept", report["error"])
        # At the revolute's own frame (its part's placement times its relative axis): joint zero.
        report = self.build("bike", TURNED.format(at='frame.location * frame.joints["pivot"].relative_axis.location'))
        self.assertNotIn("kinematics", report)
        self.assertEqual(document.Loaded(self.folder / "XBF/bike.xbf").mechanism.as_built, {"pivot": (0.0,)})

    def test_a_rigid_joint_off_the_revolute_axis_is_refused_by_name(self) -> None:
        report = self.build("bike", PIVOT.format(at="bd.Location((55, 0, -30))", extra="pass"), ok=False)  # 15 mm off
        self.assertIn("joint 'pivot' cannot be kept: bike/engine is not where it can put it", report["error"])
        self.assertIn("not one revolute motion apart within its range", report["error"])
        self.assertFalse((self.folder / "XBF/bike.xbf").exists(), "a refused document is not written")

    def test_a_joint_axis_far_from_the_part_holding_it_is_warned_as_a_local_axis(self) -> None:
        # The base's own frame's Z, as if Axis were local: attach moves the disc to the origin.
        report = self.build("rotor", ROTOR.format(axis="bd.Axis((0, 0, 5), (0, 0, 1))"))
        self.assertEqual(report["kinematics"]["warnings"], [
            "joint 'spin''s axis passes 300 mm from rotor/base, which holds it, farther than the part's own size: an "
            "Axis is in world coordinates, so a local one lands near the origin and attach moves the other part "
            "there; give the world axis, axis.located(part.location)"])
        report = self.build("rotor", ROTOR.format(axis="bd.Axis((0, 0, 5), (0, 0, 1)).located(base.location)"))
        self.assertNotIn("kinematics", report)

    def test_a_joint_axis_on_the_body_its_part_is_fixed_to_is_no_local_axis(self) -> None:
        world, local = "bd.Axis((680, 0, 300), (0, 1, 0))", "bd.Axis((180, 0, 0), (0, 1, 0))"
        warning = ("Axis is in world coordinates, so a local one lands near the origin and attach moves the other "
                   "part there; give the world axis, axis.located(part.location)")
        # The servo alone: the axis passes far from it.
        report = self.build("forearm", WRIST.format(mount="pass", axis=world))
        self.assertEqual(report["kinematics"]["warnings"], [
            "joint 'wrist''s axis passes 162 mm from forearm/servo, which holds it, farther than the part's own size: an "
            + warning])
        # Fastened to the tube, the servo holds the axis through the tube's end, as tom's does.
        report = self.build("forearm", WRIST.format(mount=MOUNT, axis=world))
        self.assertNotIn("kinematics", report)
        # Given in the forearm's own frame, the axis passes near neither the servo nor the tube.
        report = self.build("forearm", WRIST.format(mount=MOUNT, axis=local))
        self.assertEqual(report["kinematics"]["warnings"], [
            "joint 'wrist''s axis passes 470 mm from forearm/servo, which holds it, farther than the part's own size, "
            "and near no part fixed to it: an " + warning])

    def test_two_unmoved_parts_with_a_revolute_between_them_are_two_links(self) -> None:
        report = self.build("bike", PIVOT.format(at=ON_AXIS, extra="pass"))
        self.assertNotIn("kinematics", report)
        found = document.Loaded(self.folder / "XBF/bike.xbf").mechanism
        self.assertEqual([(link.name, link.members) for link in found.links], [("frame", [(0,)]), ("engine", [(1,)])])
        self.assertEqual(found.as_built, {"pivot": (0.0,)})
        self.assertEqual(found.warnings, [])

    def test_a_pair_inside_one_rigid_body_is_refused_by_name(self) -> None:
        report = self.build("bike", PIVOT.format(at=ON_AXIS, extra=SHOCK), ok=False)
        self.assertIn("joint 'pivot' cannot be kept: it joins bike/frame to bike/engine, which rigid joints make one "
                      "link with 1 other parts (the unmoved ground): the pair cannot move", report["error"])


class ChainTest(_Folder):
    def test_a_chain_of_rigid_prismatic_and_revolute_joints_makes_its_links(self) -> None:
        self.build("lift", CHAIN)
        loaded = document.Loaded(self.folder / "XBF/lift.xbf")
        found = loaded.mechanism
        # The base is the ground; the clamp is rigidly joined to the carriage: one link, which the
        # lift moves, and the wrist turns the arm on it.
        self.assertEqual([(link.name, link.members) for link in found.links],
                         [("base", [(0,)]), ("carriage", [(1,), (2,)]), ("arm", [(3,)])])
        lift, wrist = found.pairs
        self.assertEqual((lift.label, lift.kind, lift.links, lift.limits), ("lift", "prismatic", (0, 1), ((10.0, 90.0),)))
        self.assertEqual((wrist.label, wrist.kind, wrist.links), ("wrist", "revolute", (1, 2)))
        self.assertEqual(found.as_built, {"lift": (40.0,), "wrist": (0.0,)})
        entity = mechanism._string(mechanism._named(
            next(label for label in mechanism._children_of(loaded.doc.Main()) if label.Tag() == mechanism.TAG)
            .FindChild(1, False).FindChild(2, False).FindChild(1, False)), "entity")
        self.assertEqual(entity, "PRISMATIC_PAIR_WITH_RANGE")
        structure = loaded.structure()
        self.assertEqual([link["instances"] for link in structure["kinematics"]["links"]], [[0], [1, 2], [3]])

        def placed(pose: dict) -> list[np.ndarray]:
            values, _named = mechanism.resolve(structure["kinematics"], pose)
            return [np.array(m).reshape(4, 4).T for m in mechanism.posed_instances(structure, values)]

        rest, raised, turned = placed({}), placed({"lift": 70}), placed({"wrist": 90})
        np.testing.assert_allclose(raised[0], rest[0], atol=1e-12)
        for at in (1, 2, 3):  # the carriage, its clamp and the arm on it rise 30 along the lift
            np.testing.assert_allclose(raised[at][:3, 3] - rest[at][:3, 3], [0, 0, 30], atol=1e-9)
        for at in (0, 1, 2):
            np.testing.assert_allclose(turned[at], rest[at], atol=1e-12)
        # The wrist turns the arm a quarter about +X through its hub: the arm's far edge, from the
        # hub, is turned v -> X x v.
        far = np.array([0.0, 40.0, 0.0, 1.0])
        hub = rest[3][:3, 3]
        np.testing.assert_allclose(turned[3][:3, 3], hub, atol=1e-9)
        np.testing.assert_allclose((turned[3] @ far)[:3] - hub, np.cross([1, 0, 0], (rest[3] @ far)[:3] - hub), atol=1e-9)
        top = placed("top")
        np.testing.assert_allclose(top[2][:3, 3] - rest[2][:3, 3], [0, 0, 50], atol=1e-9)
        np.testing.assert_allclose(top[1][:3, 3], [0, 0, 95], atol=1e-9)  # at lift 90 on the axis through z = 5


# Every kind of pair, coupler and sequence segment on one plate: a pinion geared to a wheel, a
# crank driving a rack and a slide, a lead screw whose turn drives its own travel, a free ball.
BENCH = """
import math

import build123d as bd
from cad.build123d import configuration_sequence, gear_pair, mechanism_state, rack_and_pinion_pair, screw_pair
from cad._engine import model


@model("XBF/bench.xbf")
def bench():
    plate = bd.Box(300, 200, 10, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MAX))
    plate.label = "plate"
    parts = [plate]

    def mount(joint, part, at, axis, **connect):
        bd.RigidJoint(joint.label, part, bd.Plane(origin=at, z_dir=axis).location)
        joint.attach(part.joints[joint.label], **connect)
        parts.append(part)

    for name, at, limits in (("pinion", (0, 0, 0), (-360, 360)), ("wheel", (60, 0, 0), (-720, 720)),
                             ("crank", (120, 40, 0), (-360, 360))):
        wheel = bd.Pos(*at) * bd.Cylinder(20, 8, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        wheel.label = name
        mount(bd.RevoluteJoint(name, plate, axis=bd.Axis(at, (0, 0, 1)), angular_range=limits), wheel, at, (0, 0, 1),
              angle=0)
    for name, at, axis in (("rack", (0, 40, 0), (1, 0, 0)), ("slide", (100, -40, 0), (0, 1, 0))):
        bar = bd.Pos(*at) * bd.Box(40, 10, 10, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
        bar.label = name
        mount(bd.LinearJoint(name, plate, axis=bd.Axis(at, axis), linear_range=(-50, 50)), bar, at, axis, position=0)
    screw = bd.Pos(-60, 0, 0) * bd.Cylinder(5, 60, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    screw.label = "screw"
    mount(bd.CylindricalJoint("screw", plate, axis=bd.Axis((-60, 0, 0), (0, 0, 1)), angular_range=(-720, 720),
                              linear_range=(0, 10)), screw, (-60, 0, 0), (0, 0, 1), angle=0, position=0)
    ball = bd.Pos(0, -60, 10) * bd.Sphere(10)
    ball.label = "ball"
    mount(bd.BallJoint("ball", plate, bd.Location((0, -60, 10)), angular_range=((-30, 30), (-30, 30), (-30, 30))),
          ball, (0, -60, 10), (0, 0, 1), angles=(0, 0, 0))
    bench = bd.Compound(children=parts, label="bench")
    gear_pair(bench, "drive", pinion=1, wheel=-0.5)
    rack_and_pinion_pair(bench, "traverse", crank=1, rack=0.1, slide=0.2)
    screw_pair(bench, "feed", screw=10)
    mechanism_state(bench, "home", drive=10, ball=(5, 0, 0))
    configuration_sequence(bench, "run", [(0, "home"), (1, {"drive": 100}), (2, {"drive": -100, "feed": 180})], ease="linear")
    configuration_sequence(bench, "ease", sweep={"feed": (0, 360)}, duration=1)
    return configuration_sequence(bench, "wobble", lambda t: {"ball": (20 * math.sin(math.pi * t), 0, 0)}, duration=2)
"""
# AP242's names, as Part 21 writes them (edition 4's domain model's where Part 21 has none):
# the entities the subtree may hold, each attribute it may set, and the enumerations' values.
AP242_ENTITIES = {
    "MECHANISM_REPRESENTATION", "KINEMATIC_LINK", "MECHANISM_STATE_REPRESENTATION",
    "INTERPOLATED_CONFIGURATION_SEQUENCE", "INTERPOLATED_CONFIGURATION_SEGMENT", "SCREW_PAIR",
    "KinematicPairWithMotionCoupling",
    *(pair + suffix for pair in ("REVOLUTE_PAIR", "PRISMATIC_PAIR", "CYLINDRICAL_PAIR", "SPHERICAL_PAIR")
      for suffix in ("", "_WITH_RANGE"))}
AP242_ATTRIBUTES = {
    "transform_item_1", "transform_item_2", "t_parameter", "interpolation", "pitch",
    "Kind", "CouplingRatios", "Scales", "CouplingTypes",
    *(f"{side}_limit_{value}" for side in ("lower", "upper")
      for value in ("actual_rotation", "actual_translation", "yaw", "pitch", "roll"))}
AP242_VALUES = {
    "interpolation": {"discontinuous_interpolation_type", "synchronous_interpolation_type",
                      "linear_interpolation_type", "cubic_interpolation_type"},
    "Kind": {"gear_pair", "rack_and_pinion_pair", "two_joint_coupler", "three_joint_coupler"}}
# The container's own: what the root says of the subtree, and the attribute types that hold it.
CONTAINER_ATTRIBUTES = {"schema", "angle_unit", "length_unit"}
OCAF_ATTRIBUTES = {"TDataStd_Name", "TDataStd_NamedData", "TDataStd_ReferenceList", "TDataStd_RealArray",
                   "TDataStd_IntegerArray", "XCAFDoc_AssemblyItemRef"}


class ConformanceTest(_Folder):
    def test_the_mechanism_subtree_holds_ap242_names_and_nothing_else(self) -> None:
        from nanocct.Standard import Standard_GUID
        from nanocct.TDF import TDF_AttributeIterator, TDF_ChildIterator

        report = self.build("bench", BENCH)
        self.assertNotIn("kinematics", report, "no warning")
        loaded = document.Loaded(self.folder / "XBF/bench.xbf")
        found = loaded.mechanism
        self.assertEqual(sorted(found.couplings), ["drive", "feed", "traverse"])
        self.assertEqual(sorted(found.motions), ["ease", "run", "wobble"])
        root = next(label for label in mechanism._children_of(loaded.doc.Main())
                    if label.IsAttribute(Standard_GUID(mechanism.GUID)))
        labels = [root]
        walk = TDF_ChildIterator(root, True)
        while walk.More():
            labels.append(walk.Value())
            walk.Next()
        entities, kinds, interpolations = set(), set(), set()
        for label in labels:
            where = document._entry(label)
            types = set()
            attributes = TDF_AttributeIterator(label)
            while attributes.More():
                types.add(attributes.Value().DynamicType().Name())
                attributes.Next()
            self.assertLessEqual(types - {"TDataStd_UAttribute"} if label.IsEqual(root) else types, OCAF_ATTRIBUTES,
                                 where)
            if "TDataStd_NamedData" not in types:
                continue
            data = mechanism._named(label)
            allowed = CONTAINER_ATTRIBUTES if label.IsEqual(root) else {"entity", *AP242_ATTRIBUTES}
            # Every key the label holds is an allowed one: of each kind, the count OCCT dumps is
            # the allowed keys it has (the binding iterates none of the maps), and of the others none.
            dumped = data.DumpJson().encode()
            sizes = {kind: int(size)
                     for kind, size in re.findall(rb'"(\w+)->Map\(\)\.Size": (\d+)', dumped)}
            for kind, one in ((b"Strings", data.HasString), (b"Reals", data.HasReal),
                              (b"ArraysOfReals", data.HasArrayOfReals)):
                self.assertEqual(sizes.pop(kind, 0), sum(bool(one(mechanism._text(key))) for key in allowed),
                                 (where, kind))
            self.assertEqual({kind: size for kind, size in sizes.items() if size}, {}, where)
            if label.IsEqual(root):
                continue
            entity = mechanism._string(data, "entity")
            self.assertIn(entity, AP242_ENTITIES, where)
            entities.add(entity)
            for key, values in AP242_VALUES.items():
                value = mechanism._string(data, key)
                if value is not None:
                    self.assertIn(value, values, (where, key))
            kinds.add(mechanism._string(data, "Kind"))
            interpolations.add(mechanism._string(data, "interpolation"))
            types_ = mechanism._string(data, "CouplingTypes")
            if types_ is not None:
                self.assertLessEqual(set(types_.split(",")), {"rotation", "translation"}, where)
        # The walk saw every kind the bench makes: a vacuous pass proves nothing.
        self.assertLessEqual({"REVOLUTE_PAIR_WITH_RANGE", "PRISMATIC_PAIR_WITH_RANGE", "CYLINDRICAL_PAIR_WITH_RANGE",
                              "SPHERICAL_PAIR_WITH_RANGE", "SCREW_PAIR", "KinematicPairWithMotionCoupling",
                              "INTERPOLATED_CONFIGURATION_SEGMENT"}, entities)
        self.assertEqual(kinds - {None}, {"gear_pair", "rack_and_pinion_pair"})
        self.assertEqual(interpolations - {None}, {"discontinuous_interpolation_type",
                                                   "synchronous_interpolation_type", "linear_interpolation_type"})


class ReaderTest(unittest.TestCase):
    """A mechanism with every reference list kind (ground, pair links, states, a motion's configuration and values,
    a coupling) round-trips through a document unchanged."""

    def test_every_reference_list_round_trips(self) -> None:
        pairs = [mechanism.Pair("a", "revolute", (0, 1), None, ((0.0, 90.0),)),
                 mechanism.Pair("b", "revolute", (1, 2), None, ((None, None),))]
        written = mechanism.Mechanism(
            "arm", [mechanism.Link("base", []), mechanism.Link("upper", []), mechanism.Link("lower", [])], 0, pairs,
            {"a": (10.0,), "b": (0.0,)}, {"up": {"a": (45.0,), "b": (30.0,)}},
            motions={"wave": mechanism.Motion("wave", [(0.0, "up", {}), (1.0, None, {"a": (5.0,), "b": (6.0,)})], "linear")},
            couplings={"pair": mechanism.Coupling("pair", {"a": (1.0,), "b": (-2.0,)})})
        # Written into a document by libcad, as a build's is (``document.saved_bytes``), and read back by the kernel.
        import build123d as bd

        tree = document.collect(bd.Box(1, 1, 1), "arm")
        tree.mechanism = written
        read = mechanism.read(document.read_bytes(document.saved_bytes(tree, "arm")), {})
        self.assertEqual(read.signature(), written.signature())
        self.assertEqual((read.as_built, read.configurations), (written.as_built, written.configurations))
        self.assertEqual(read.motions, written.motions)
        self.assertEqual(read.couplings, written.couplings)


if __name__ == "__main__":
    unittest.main()
