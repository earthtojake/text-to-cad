"""A robot description -- a URDF, or an SRDF with the URDF it plans for -- as the stills
hold it: every link visual's mesh a part, placed where its link stands at the pose asked.

**Reading** is the engine's, once for the stills and the viewer's payload alike: a URDF and an SRDF's
group states over it by ``cad._engine.urdf_source``, into
the one articulation (``cad._engine.robot_model``: every link's frame at rest in the robot's space, in
metres -- the description as written, every joint at zero -- its visuals, its joints with their mimics
and four-bars, its named poses), which the viewer's payload took its own view of (made in the viewer's page now, ``@cad/core``'s port of it). This is the
stills' view: numpy frames, each visual's shape as the stills draw it (``_drawn``), its colour, the
joints the stills pose (fixed, revolute, continuous, prismatic), an SRDF's group states the poses and its
``home`` the opening. Where the stills have always read a detail differently from the payload, the stills'
dialect keeps it (``_STILLS``).

**Posing**: a control is a revolute or continuous joint (degrees) or a prismatic one (metres);
a mimic joint follows its leader (``multiplier * leader + offset`` in radians or metres) and a
four-bar input its driver (the planar linkage's closed form, on the branch its zero angles
describe, as the page's ``robotDescription.js`` solves it, ``fourBarInputAngle``). A link moves with every joint above it:
each joint turns its subtree about its axis through its origin (or slides it along the axis), from
the root down, held to a golden its own code made. The robot opens as the viewer opens it -- every
control at zero, an SRDF's ``home`` group state over that -- and ``--pose`` names a group state
(``group/name``, or a name only one group has), or gives joint values
over the opening pose; an unknown joint, a joint that is not a control and a value past its limits
are refused by name.

**Meshes**: a link mesh is an STL or a 3MF (its numbers as they are, which the description's
mesh scale makes metres) or a GLB (metres), each drawn as the stills draw that file; a box,
cylinder or sphere is meshed in numpy as the viewer meshes it (``lib/urdf/primitiveMesh.js``). The
robot is drawn in millimetres, and a length of it -- where ``display.clip.at`` stands, a Quick Edit
packet's camera, Measure's points, the ink -- is read in its metres, as the viewer reads and draws one
(``millimetresPerUnit`` and ``millimetresPerSceneUnit`` 1000). A ``package://NAME/REST`` mesh is
REST in the ROS package the description is in: the nearest folder at or above it named NAME, or
holding a ``package.xml`` that names it (``mesh_uri.package_file``, which every reader resolves by).
A description naming a mesh in any other format (DAE, MuJoCo's MSH), a package no folder above it
is, or a file that is not there, is refused by name.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from cad._engine import mesh_uri, urdf_source
from cad._engine.formats import Foreign, FormatError, Part, Placed, assemble, files_of
from cad._engine.formats.buffer import buffer
from cad._engine.mesh_uri import package_root
from cad._engine.robot_model import Dialect, SourceError
from cad._engine.said import plain, quoted

__all__ = ["Robot", "RobotError", "package_file", "package_root", "read_robot", "robot_file"]

MOVING = ("revolute", "continuous", "prismatic")
ANGULAR = ("revolute", "continuous")
DRAWABLE = (".stl", ".3mf", ".glb")
LIMIT_TOLERANCE = 1e-6  # degrees or metres a value may pass a limit by: its own rounding
_INTERSECTION_TOLERANCE = 1e-12


class RobotError(FormatError):
    """What a description says that the stills cannot draw or pose, by name."""


# --- transforms --------------------------------------------------------------------------------


def translation(x: float, y: float, z: float) -> np.ndarray:
    matrix = np.eye(4)
    matrix[:3, 3] = (x, y, z)
    return matrix


def axis_angle(axis: Any, angle: float) -> np.ndarray:
    """A turn of ``angle`` radians about the unit ``axis``, as ``kinematics.js``'s ``axisAngleTransform``."""
    x, y, z = axis
    c, s = math.cos(angle), math.sin(angle)
    t = 1 - c
    matrix = np.eye(4)
    matrix[:3, :3] = [[c + x * x * t, x * y * t - z * s, x * z * t + y * s],
                      [y * x * t + z * s, c + y * y * t, y * z * t - x * s],
                      [z * x * t - y * s, z * y * t + x * s, c + z * z * t]]
    return matrix


# --- the description ---------------------------------------------------------------------------


@dataclass
class Visual:
    """A link visual: its placement in its link's frame (metres, rigid), its mesh -- a file
    (``("file", path, scale)``) or a shape (``(kind, dimensions)``) -- its colour (``#rrggbb``,
    sRGB, or "") and the name a row calls it."""

    local: np.ndarray
    mesh: tuple
    color: str
    label: str


@dataclass
class Joint:
    name: str
    type: str
    parent: str
    child: str
    frame: np.ndarray = field(default_factory=lambda: np.eye(4))  # at rest, in the robot's space
    axis: np.ndarray | None = None  # a unit vector in the robot's space at rest
    lower: float | None = None  # native: radians or metres
    upper: float | None = None
    mimic: tuple[str, float, float] | None = None  # leader, multiplier, offset
    four_bar: dict[str, Any] | None = None


@dataclass
class Robot:
    kind: str
    name: str
    root: str
    links: dict[str, np.ndarray]  # each link's frame at rest, in the robot's space (metres)
    visuals: dict[str, list[Visual]]
    joints: list[Joint]
    poses: dict[str, dict[str, float]] = field(default_factory=dict)  # group/name: control values
    home: dict[str, float] = field(default_factory=dict)
    files: list[Path] = field(default_factory=list)

    # --- controls and values ---

    def unit(self, joint: Joint) -> float:
        """Degrees per native unit: a turn's values are degrees, a slide's metres."""
        return 180 / math.pi if joint.type in ANGULAR else 1.0

    def controls(self) -> dict[str, Joint]:
        return {joint.name: joint for joint in self.joints
                if joint.type in MOVING and joint.mimic is None and joint.four_bar is None}

    def opening(self) -> dict[str, float]:
        """Where the viewer opens the robot: every control at zero, an SRDF's home over that."""
        return {**{name: 0.0 for name in self.controls()}, **self.home}

    def values(self, asked: Any) -> tuple[dict[str, float], str | None]:
        """The controls' values for ``asked``: None (the opening pose), a group state's name, or
        ``{joint: value}`` over the opening pose. Refused by name: an unknown state or joint, a
        joint that is no control, a value that is no number or past its limits."""
        values, named = self.opening(), None
        if asked is None:
            return values, None
        if isinstance(asked, str):
            if asked in self.poses:
                named = asked
            else:
                found = [key for key in self.poses if key.split("/", 1)[-1] == asked]
                if len(found) != 1:
                    states = ", ".join(sorted(self.poses)) or "none"
                    raise ValueError(f"{plain(self.name)} has {'no group state' if not found else 'several group states'} "
                                     f"{asked!r}{'' if not found else ' (' + ', '.join(found) + ')'}; its group states: {states}")
                named = found[0]
            asked = self.poses[named]
        if not isinstance(asked, dict):
            raise ValueError("a pose is a group state's name or {joint: value}")
        controls = self.controls()
        by_name = {joint.name: joint for joint in self.joints}
        for name, value in asked.items():
            joint = by_name.get(name)
            if joint is None:
                raise ValueError(f"{plain(self.name)} has no joint {quoted(name)}; its joints: {plain(', '.join(sorted(controls)) or 'none')}")
            if name not in controls:
                why = (f"follows {joint.mimic[0]!r}" if joint.mimic else f"follows its driver {joint.four_bar['driver']!r}"
                       if joint.four_bar else "is fixed")
                raise ValueError(f"joint {quoted(name)} {why}: pose {plain(', '.join(sorted(controls)) or 'nothing')}")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"joint {quoted(name)} takes a number ({'degrees' if joint.type in ANGULAR else 'metres'}), not {value!r}")
            if joint.type != "continuous" and joint.lower is not None and joint.upper is not None:
                low, high = joint.lower * self.unit(joint), joint.upper * self.unit(joint)
                if not low - LIMIT_TOLERANCE <= value <= high + LIMIT_TOLERANCE:
                    raise ValueError(f"joint {quoted(name)} at {value:g} is past its limits {low:g} to {high:g} "
                                     f"{'degrees' if joint.type in ANGULAR else 'metres'}")
            values[name] = float(value)
        return values, named

    def native(self, values: dict[str, float]) -> dict[str, float]:
        """Every moving joint's value in radians or metres: the controls', and their followers'."""
        by_name = {joint.name: joint for joint in self.joints}
        found: dict[str, float] = {}

        def value(joint: Joint, trail: tuple[str, ...] = ()) -> float:
            if joint.name in found:
                return found[joint.name]
            if joint.name in trail:
                raise RobotError(f"{plain(self.name)}: joint {quoted(joint.name)} follows itself")
            if joint.mimic is not None:
                leader = by_name[joint.mimic[0]]
                result = joint.mimic[1] * value(leader, (*trail, joint.name)) + joint.mimic[2]
            elif joint.four_bar is not None:
                result = four_bar_angle(joint.four_bar, value(by_name[joint.four_bar["driver"]], (*trail, joint.name)))
            else:
                result = float(values.get(joint.name, 0.0)) / self.unit(joint)
            if joint.mimic is not None and joint.type != "continuous" and joint.lower is not None:
                result = min(max(result, joint.lower), joint.upper)  # a follower is clamped, as the viewer clamps it
            found[joint.name] = result
            return result

        for joint in self.joints:
            if joint.type in MOVING:
                value(joint)
        return found

    def placements(self, values: dict[str, float]) -> dict[str, np.ndarray]:
        """Each link's frame at ``values`` (controls), in millimetres: every joint above it turning
        its subtree about its axis through its origin, or sliding it, from the root down."""
        native = self.native(values)
        moved: dict[str, np.ndarray] = {self.root: np.eye(4)}
        children: dict[str, list[Joint]] = {}
        for joint in self.joints:
            children.setdefault(joint.parent, []).append(joint)
        pending = [self.root]
        while pending:
            parent = pending.pop(0)
            for joint in children.get(parent, ()):
                motion = np.eye(4)
                if joint.type in ANGULAR:
                    origin = joint.frame[:3, 3]
                    motion = translation(*origin) @ axis_angle(joint.axis, native[joint.name]) @ translation(*-origin)
                elif joint.type == "prismatic":
                    motion = translation(*(joint.axis * native[joint.name]))
                moved[joint.child] = moved[parent] @ motion
                pending.append(joint.child)
        millimetres = np.diag([1000.0, 1000.0, 1000.0, 1.0])
        return {name: millimetres @ moved.get(name, np.eye(4)) @ rest @ np.linalg.inv(millimetres)
                for name, rest in self.links.items()}


def four_bar_angle(four_bar: dict[str, Any], driver: float) -> float:
    """The four-bar input joint's angle (radians, in (-pi, pi]) at its driver's (``fourBarCoupling.js``'s
    ``solveFourBarCoupling``): the crank's pin where the coupler from the output pin closes the
    loop, on the configured branch."""
    first, second = _four_bar_candidates(four_bar, driver)
    angle = (second if four_bar.get("branch") == 1 else first) - four_bar["input_zero"]
    wrapped = (angle + math.pi) % (2 * math.pi) - math.pi
    return math.pi if wrapped == -math.pi and angle > 0 else wrapped


def _four_bar_candidates(four_bar: dict[str, Any], driver: float) -> tuple[float, float]:
    output = four_bar["output_zero"] + driver
    pin_x = four_bar["ground_length"] + four_bar["output_length"] * math.cos(output)
    pin_y = four_bar["output_length"] * math.sin(output)
    distance = math.hypot(pin_x, pin_y)
    crank, coupler = four_bar["input_length"], four_bar["coupler_length"]
    if distance <= _INTERSECTION_TOLERANCE or not abs(crank - coupler) - _INTERSECTION_TOLERANCE <= distance \
            <= crank + coupler + _INTERSECTION_TOLERANCE:
        raise ValueError(f"the four-bar linkage of {quoted(four_bar.get('joint', 'a joint'))} cannot close at driver angle "
                         f"{math.degrees(driver):g} degrees")
    along = (crank * crank - coupler * coupler + distance * distance) / (2 * distance)
    height = math.sqrt(max(0.0, crank * crank - along * along))
    unit_x, unit_y = pin_x / distance, pin_y / distance
    base_x, base_y = along * unit_x, along * unit_y
    return (math.atan2(base_y + height * unit_x, base_x - height * unit_y),
            math.atan2(base_y - height * unit_x, base_x + height * unit_y))


def _branch(four_bar: dict[str, Any]) -> int:
    first, second = _four_bar_candidates(four_bar, 0.0)

    def error(angle: float) -> float:
        return abs((angle - four_bar["input_zero"] + math.pi) % (2 * math.pi) - math.pi)

    return 0 if error(first) <= error(second) else 1


# --- URDF and SRDF (the engine's reader, cad._engine.urdf_source) -----------------------------------------
#
# Where the stills and the viewer's payload have read a description differently, the stills read it as
# they always have: their own words for a refusal, no fact read.

_STILLS = Dialect(
    words={
        "urdf_joint_type": "{file} joint {joint!r} is a {kind} joint; the stills pose fixed, revolute, continuous "
                           "and prismatic joints",
    },
    facts=False,
)


def _hex(values: Any) -> str:
    return "#" + "".join(f"{round(min(max(value, 0.0), 1.0) * 255):02x}" for value in list(values)[:3])


def package_file(reference: str, base: Path, where: str) -> Path:
    """``package://NAME/REST``, named by a description in ``base``: REST in package NAME's folder
    (``package_root``), never above it (``mesh_uri.package_file``, refused here as the stills refuse)."""
    try:
        return mesh_uri.package_file(reference, base, where)
    except mesh_uri.PackageError as error:
        raise RobotError(plain(error)) from None


def _read(reader: Any, path: Path, **options: Any) -> Any:
    try:
        return reader(path, _STILLS, **options)
    except SourceError as error:
        raise RobotError(plain(error)) from None


def _drawn(visual: Any, base: Path, where: str) -> tuple:
    """A visual's shape as the stills draw it: ``("file", path, scale)`` -- an STL, 3MF or GLB that
    is there -- ``("box", (x, y, z))``, ``("cylinder", (radius, length))`` or ``("sphere", (radius,))``;
    refused by name where the stills cannot draw it."""
    shape = visual.shape
    if shape[0] == "file":
        reference, found = visual.reference, shape[1]
        if not reference:
            raise RobotError(f"{plain(where)} is a <mesh> with no filename")
        if mesh_uri.scheme(reference) == "package":
            found = package_file(reference, base, where)
        elif found is None:
            raise RobotError(f"{plain(where)} names {quoted(reference)}, which is not a local file: copy it beside the description "
                             "and name it by a relative path")
        if found.suffix.lower() not in DRAWABLE:
            raise RobotError(f"{plain(where)} names {plain(found.name)}: the stills draw STL, 3MF and GLB link meshes, not "
                             f"{found.suffix or 'this'} files")
        if not found.is_file():
            raise RobotError(f"{plain(where)} names {quoted(reference)}, and no file is at {plain(found)}")
        return ("file", found, tuple(float(value) for value in shape[2]))
    dimensions = shape[1] if len(shape) > 1 else {}
    if shape[0] == "box":
        return ("box", tuple(float(value) for value in dimensions["size"]))
    if shape[0] == "cylinder":
        return ("cylinder", (float(dimensions.get("radius", 0.0)), float(dimensions.get("length", 0.0))))
    if shape[0] == "sphere":
        return ("sphere", (float(dimensions.get("radius", 0.0)),))
    raise RobotError(f"{plain(where)} uses geometry the stills cannot draw; give it a mesh, box, cylinder or sphere")


def _robot(kind: str, path: Path, articulation: Any) -> Robot:
    """An articulation of the engine's (``robot_model``) as the stills hold it: numpy frames, each visual's
    shape as the stills draw it, its colour as the stills spell one, a four-bar on the branch its zero angles
    describe."""
    described = Path(articulation.sources[-1])
    base, file = described.parent, described.name
    files: list[Path] = [Path(source) for source in articulation.sources]
    visuals: dict[str, list[Visual]] = {}
    for link, found in articulation.visuals.items():
        visuals[link] = []
        for index, visual in enumerate(found, 1):
            mesh = _drawn(visual, base, f"{file} link {link!r} visual {index}")
            if mesh[0] == "file":
                files.append(mesh[1])
            visuals[link].append(Visual(np.asarray(visual.local, float), mesh, _hex(visual.rgba) if visual.rgba else "",
                                        visual.label))
    joints = []
    for joint in articulation.joints:
        bounded = joint.lower is not None and joint.upper is not None
        four_bar = None
        if joint.four_bar is not None:
            four_bar = {**joint.four_bar}
            four_bar["branch"] = _branch(four_bar)
        joints.append(Joint(joint.name, joint.type, joint.parent, joint.child, frame=np.asarray(joint.frame, float),
                            axis=None if joint.axis is None else np.asarray(joint.axis, float),
                            lower=joint.lower if bounded else None, upper=joint.upper if bounded else None,
                            mimic=joint.mimic, four_bar=four_bar))
    links = {name: np.asarray(frame, float) for name, frame in articulation.links.items()}
    # A four-bar's crank follows its driver: no group state sets it.
    cranks = {joint.name for joint in joints if joint.four_bar is not None}
    return Robot(kind, articulation.name or described.stem, articulation.root, links, visuals, joints,
                 poses={key: {name: value for name, value in values.items() if name not in cranks}
                        for key, values in articulation.poses.items()},
                 home={name: value for name, value in articulation.home.items() if name not in cranks}, files=files)


def read_urdf(path: Path) -> Robot:
    path = Path(path)
    robot = _robot("urdf", path, _read(urdf_source.read_urdf, path))
    _followers(robot, path.name)
    return robot


def read_srdf(path: Path) -> Robot:
    path = Path(path)
    articulation = _read(urdf_source.read_srdf, path)
    robot = _robot("srdf", path, articulation)
    _followers(robot, Path(articulation.sources[-1]).name)
    return robot


def _followers(robot: Robot, name: str) -> None:
    """A mimic's leader and a four-bar's driver are joints of the robot that move."""
    by_name = {joint.name: joint for joint in robot.joints}
    for joint in robot.joints:
        leader = joint.mimic[0] if joint.mimic else joint.four_bar["driver"] if joint.four_bar else None
        if leader is not None and (leader not in by_name or by_name[leader].type not in MOVING):
            raise RobotError(f"{plain(name)} joint {quoted(joint.name)} follows {quoted(leader)}, which is no moving joint of the robot")


def read_robot(path: Path) -> Robot:
    suffix = Path(path).suffix.lower()
    return read_urdf(path) if suffix == ".urdf" else read_srdf(path)


# --- meshes and the structure -------------------------------------------------------------------


# A primitive's circles: the segments a circle takes (the viewer's ``lib/urdf/primitiveMesh.js``, whose numbers these are).
CHORD, ANGLE, MIN_SEGMENTS, MAX_SEGMENTS = 5e-4, 0.35, 8, 512


def primitive_segments(radius: float, diagonal: float) -> int:
    """How many segments a circle of ``radius`` takes on a shape of bounding ``diagonal``."""
    chord, theta = CHORD * diagonal, ANGLE
    if 0 < chord < radius:
        theta = min(theta, 2 * math.acos(1 - chord / radius))
    return max(MIN_SEGMENTS, min(MAX_SEGMENTS, math.ceil(2 * math.pi / theta)))


def _ring(segments: int, radius: float, latitude: float, z: float) -> tuple[np.ndarray, np.ndarray]:
    angle = np.arange(segments) * (2 * math.pi / segments)
    direction = np.stack([np.cos(angle) * math.cos(latitude), np.sin(angle) * math.cos(latitude),
                          np.full(segments, math.sin(latitude))], 1)
    return direction * radius + [0.0, 0.0, z], direction


def _join(upper: int, lower: int, segments: int) -> np.ndarray:
    at = np.arange(segments)
    following = (at + 1) % segments
    a, b, c, d = upper + at, upper + following, lower + at, lower + following
    return np.stack([a, c, d, a, d, b], 1).reshape(-1, 3)


def _fan(ring: int, pole: int, segments: int, top: bool) -> np.ndarray:
    at = np.arange(segments)
    following = (at + 1) % segments
    first, second = (ring + at, ring + following) if top else (ring + following, ring + at)
    return np.stack([first, second, np.full(segments, pole)], 1)


def primitive_mesh(kind: str, size: list[float]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A box (``size`` its sides), a cylinder (radius, length; along Z) or a sphere (radius), centred on its own
    origin as URDF places them: points, unit normals and triangles, as the viewer meshes it."""
    points: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    triangles: list[np.ndarray] = []
    count = 0

    def add(where: np.ndarray, normal: np.ndarray) -> int:
        nonlocal count
        points.append(np.asarray(where, float).reshape(-1, 3))
        normals.append(np.broadcast_to(np.asarray(normal, float), points[-1].shape))
        count += len(points[-1])
        return count - len(points[-1])

    if kind == "box":
        h = np.asarray(size, float) / 2
        for normal, corners in (((1, 0, 0), [(1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)]),
                                ((-1, 0, 0), [(-1, 1, -1), (-1, -1, -1), (-1, -1, 1), (-1, 1, 1)]),
                                ((0, 1, 0), [(1, 1, -1), (-1, 1, -1), (-1, 1, 1), (1, 1, 1)]),
                                ((0, -1, 0), [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]),
                                ((0, 0, 1), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),
                                ((0, 0, -1), [(-1, 1, -1), (1, 1, -1), (1, -1, -1), (-1, -1, -1)])):
            base = add(np.asarray(corners, float) * h, normal)
            triangles.append(np.array([[base, base + 1, base + 2], [base, base + 2, base + 3]]))
    elif kind == "cylinder":
        radius, length = size
        segments = primitive_segments(radius, math.sqrt(2 * (2 * radius) ** 2 + length ** 2))
        top = add(*_ring(segments, radius, 0.0, length / 2))
        bottom = add(*_ring(segments, radius, 0.0, -length / 2))
        triangles.append(_join(top, bottom, segments))
        for ring, z, up in ((top, length / 2, True), (bottom, -length / 2, False)):
            normal = (0.0, 0.0, 1.0 if up else -1.0)
            centre = add([0.0, 0.0, z], normal)
            rim = add(np.concatenate(points)[ring:ring + segments], normal)
            triangles.append(_fan(rim, centre, segments, up))
    else:
        radius = size[0]
        segments = primitive_segments(radius, 2 * radius * math.sqrt(3))
        rings = max(2, math.ceil(segments / 2))
        north = add([0.0, 0.0, radius], (0.0, 0.0, 1.0))
        south = add([0.0, 0.0, -radius], (0.0, 0.0, -1.0))
        starts = [add(*_ring(segments, radius, math.pi / 2 - math.pi * ring / rings, 0.0)) for ring in range(1, rings)]
        triangles.append(_fan(starts[0], north, segments, True))
        triangles += [_join(upper, lower, segments) for upper, lower in zip(starts, starts[1:])]
        triangles.append(_fan(starts[-1], south, segments, False))
    shading = np.concatenate(normals)
    return np.concatenate(points), shading / np.linalg.norm(shading, axis=1, keepdims=True), np.concatenate(triangles)


def _primitive(kind: str, dimensions: tuple, where: str) -> Any:
    """A box, cylinder or sphere (metres) as a part, in millimetres, meshed as the viewer meshes it
    (``primitive_mesh``); its lines the edges where its faces fold (``buffer.py``'s rule: its rims and a box's
    edges, no seam)."""
    size = [1000.0 * float(value) for value in dimensions]
    if any(value <= 0 for value in size):
        raise RobotError(f"{plain(where)} is a {kind} with a dimension that is not positive")
    points, normals, triangles = primitive_mesh(kind, size)
    mesh, _uvs = buffer(points, triangles, normals=normals)
    return mesh


def _mesh_parts(mesh: tuple, colour: str, where: str) -> list[tuple[Part, np.ndarray]]:
    """A visual's mesh as parts, each with its placement in the visual's frame (millimetres)."""
    from cad._engine.formats.meshes import mesh_part

    if mesh[0] != "file":
        return [(Part(mesh[0], _primitive(mesh[0], mesh[1], where)), np.eye(4))]
    source, scale = mesh[1], np.asarray(mesh[2], float)
    uniform = float(np.cbrt(abs(np.prod(scale)))) or 1.0
    if not np.allclose(scale, uniform):
        raise RobotError(f"{plain(where)} scales its mesh unevenly ({' '.join(f'{value:g}' for value in scale)}); "
                         "the stills scale a link mesh alike along every axis")
    suffix = source.suffix.lower()
    if suffix == ".stl":
        from cad._engine.formats.stl import read_stl

        corners = read_stl(source)
        points = corners.reshape(-1, 3)
        return [(mesh_part(source.stem, points, np.arange(len(points)).reshape(-1, 3), scale=1000.0 * uniform), np.eye(4))]
    if suffix == ".3mf":
        from cad._engine.formats.threemf import ThreeMfError, read_3mf

        try:
            model = read_3mf(source)
        except ThreeMfError as error:
            raise RobotError(plain(error)) from None
        made: dict[int, Part] = {}
        found = []
        for part_index, matrix, _at in model.placed:
            part = model.parts[part_index]
            if part_index not in made:
                made[part_index] = mesh_part(part.name, part.points, part.triangles, scale=1000.0 * uniform,
                                             paints=None if colour else part.paints, palette=model.paints)
            placed = np.asarray(matrix, float).copy()
            placed[:3, 3] *= 1000.0 * uniform
            found.append((made[part_index], placed))
        return found
    from cad._engine.formats.glb import read_glb

    parts, placed, _tree, _warnings = read_glb(source)
    found = []
    for item in placed:
        part = parts[item.part]
        if uniform != 1.0:
            part = Part(part.name, _scaled(part.mesh, uniform), part.color, part.face_colors, part.material,
                        part.face_materials, part.uvs, part.textures)
        matrix = item.matrix.copy()
        matrix[:3, 3] *= uniform
        found.append((part, matrix))
    return found


def _scaled(mesh: Any, factor: float) -> Any:
    from cad._engine.mesh import Mesh

    return Mesh(mesh.positions * np.float32(factor), mesh.normals, mesh.indices, mesh.faces, mesh.edges,
                mesh.edge_points * np.float32(factor), mesh.vertices)


def _linear(colour: str) -> tuple[float, float, float, float]:
    channels = [int(colour[at:at + 2], 16) / 255 for at in (1, 3, 5)]
    return tuple(round(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4, 6) for c in channels) + (1.0,)


def robot_file(path: Path) -> Foreign:
    """The robot at ``path`` as the stills hold it: a part per link mesh (shared by every visual of
    one file, scale and colour), an instance per visual placed at the opening pose, each link's
    visuals one colour of the Parts palette; ``pose`` places them at another."""
    path = Path(path)
    robot = read_robot(path)
    parts: list[Part] = []
    made: dict[tuple, list[tuple[int, np.ndarray]]] = {}
    visuals: list[tuple[str, np.ndarray, str, str]] = []  # link, placement in the link's frame (mm), path, colour
    rows: list[tuple[int, int]] = []  # each instance: its part, its visual
    # Each instance's visual as the viewer names it (``link:v1``), and its place
    # among the visual's objects when it draws several (the viewer's ``link:v1/object/0``): what a
    # view of the robot says it hid (``selection.hide``), which the stills leave out alike.
    named: list[tuple[str, int | None]] = []
    to_mm = np.diag([1000.0, 1000.0, 1000.0, 1.0])
    links = list(robot.links)
    tree_links: dict[str, dict[str, Any]] = {}
    for link in links:
        for index, visual in enumerate(robot.visuals.get(link, ()), 1):
            where = f"{path.name} link {link!r} visual {index}"
            key = (visual.mesh, visual.color)
            if key not in made:
                made[key] = []
                for part, placement in _mesh_parts(visual.mesh, visual.color, where):
                    made[key].append((len(parts), placement))
                    parts.append(part)
            local = to_mm @ visual.local @ np.linalg.inv(to_mm)
            for at, (part, placement) in enumerate(made[key]):
                visuals.append((link, local @ placement, f"{robot.name}/{link}/{visual.label}", visual.color))
                rows.append((part, len(visuals) - 1))
                named.append((f"{link}:v{index}", at if len(made[key]) > 1 else None))
    if not rows:
        raise RobotError(f"{plain(path.name)}: no link of {plain(robot.name)} has a visual to draw")

    def instances(values: dict[str, float]) -> list[Placed]:
        frames = robot.placements(values)
        return [Placed(part, frames[visuals[at][0]] @ visuals[at][1], visuals[at][2],
                       _linear(visuals[at][3]) if visuals[at][3] else None,
                       links.index(visuals[at][0]), *named[at])
                for part, at in rows]

    opening, _named = robot.values(None)
    placed = instances(opening)
    for at, item in enumerate(placed):
        link = visuals[rows[at][1]][0]
        node = tree_links.setdefault(link, {"name": link, "children": []})
        node["children"].append({"name": item.path.rsplit("/", 1)[-1], "prototype": item.part, "instance": at})
    tree = {"name": robot.name, "children": [tree_links[link] for link in links if link in tree_links]}

    def posed(structure: dict[str, Any], asked: Any) -> dict[str, Any]:
        values, named = robot.values(asked)
        moved = instances(values)
        found = dict(structure)
        found["instances"] = [{**instance, "matrix": [float(v) for v in item.matrix.T.reshape(-1)]}
                              for instance, item in zip(structure["instances"], moved)]
        found["kinematics"] = {"pose": {"values": {name: round(value, 9) for name, value in values.items()},
                                        "configuration": named}}
        return found

    return assemble(robot.kind, path, robot.name, parts, placed, tree, files_of(robot.files), pose=posed,
                    unit=1000.0)  # the robot's metres, which its scene is drawn in too
