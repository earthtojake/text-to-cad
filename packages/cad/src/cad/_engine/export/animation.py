"""An animation (``engine/animations.py``) baked into glTF channels: keys where its curves need them.

Each animation of a built source is one glTF animation of its name, its duration in its
``extras``, as a motion's is. Every part the animation moves has a channel per path it changes
(``translation``, ``rotation``, ``scale``), its true place at time ``t`` worked out as
``engine/animations.py`` says the channels compose: the references holding it, outermost the
largest, each its translations after its rotations about their pivots, after the mechanism's
forward kinematics at the ``pose`` channel's keys; its scale the product of its references'.

A path's interpolation is its channels': all ``STEP``, STEP keys at each jump (the value after
it); all ``LINEAR``, LINEAR keys; otherwise CUBICSPLINE, from the channels' own key times and the
middle of each two. A LINEAR or CUBICSPLINE step is halved while, at any eighth of it, glTF's
interpolation of its two keys strays from the true place by more than ``LINEAR_TOLERANCE`` of the
model's size in an origin, ``ANGULAR_TOLERANCE`` radians in a rotation or 1e-3 in a scale, or its
two keys turn more than ``MOST_TURN_DEGREES`` apart: a straight move keeps its two keys, a turn
about a pivot off the part's origin gets as many as its arc needs. A CUBICSPLINE key's in- and
out-tangents are the one-sided derivatives of the true curve there -- the old clip baker's rates,
central differences of its samples, in the limit, and zero where a channel starts or stops eased
-- so a speed may jump where one channel hands over to the next. Every sampler runs from 0 to the
duration, so a player's clip is the animation once. The GLB writes every channel but a STEP one
as LINEAR keys within a tenth of a millimetre and of a degree of this bake (``keys.py``).

A channel is a node of the GLB's tree (``motion.Target``): a sub-assembly whose every part the same
references and the same link move, and none scales, keyed on its own node, so it moves as one; every
other moving part on its own (a scale is about the part's own origin); the topmost such node of each
branch (``motion.chosen``). Its values are its place in the document's frame; the GLB makes them its
parent's (``glb._local_rows``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from cad._engine.arithmetic import dot, inverse, matmul, norm
from cad._engine.export.motion import CHECKS, Target, chosen, hermite, quaternion, quaternions

__all__ = ["Baked", "Channel", "bake"]

SCALE_TOLERANCE = 1e-3
MOST_TURN_DEGREES = 120.0
_INTERPOLATION = {"step": "STEP", "linear": "LINEAR", "cubic": "CUBICSPLINE"}


@dataclass
class Channel:
    """One glTF channel: its node (``instance``: its target's ``node``), its path, its interpolation,
    its key times and its outputs in the document's frame (a row per key; three per key, in-tangent,
    value, out-tangent, for CUBICSPLINE)."""

    instance: int
    path: str
    interpolation: str
    times: np.ndarray
    values: np.ndarray


@dataclass
class Baked:
    name: str
    duration: float
    channels: list[Channel] = field(default_factory=list)
    deviation: tuple[float, float] = (0.0, 0.0)  # mm, radians: the worst at the checks


def _turn(axis: np.ndarray, radians: list[float], pivot: np.ndarray) -> np.ndarray:
    """The rigid turns by each of ``radians`` about the line through ``pivot`` along unit ``axis``
    (n x 4 x 4)."""
    x, y, z = axis
    c, s = np.array([math.cos(value) for value in radians]), np.array([math.sin(value) for value in radians])
    k = 1.0 - c
    rotation = np.stack([np.stack([c + x * x * k, x * y * k - z * s, x * z * k + y * s], axis=-1),
                         np.stack([y * x * k + z * s, c + y * y * k, y * z * k - x * s], axis=-1),
                         np.stack([z * x * k - y * s, z * y * k + x * s, c + z * z * k], axis=-1)], axis=-2)
    return _about(rotation, pivot)


def _about(rotation: np.ndarray, pivot: np.ndarray) -> np.ndarray:
    """A rotation (or a stack of them) about ``pivot``, as 4 x 4s."""
    matrix = np.broadcast_to(np.eye(4), rotation.shape[:-2] + (4, 4)).copy()
    matrix[..., :3, :3] = rotation
    matrix[..., :3, 3] = pivot - dot(rotation, pivot)
    return matrix


def _rotation(q: np.ndarray) -> np.ndarray:
    x, y, z, w = q / norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _slerp(a: np.ndarray, b: np.ndarray, s: float) -> np.ndarray:
    along = float(dot(a, b))
    if along < 0:
        b, along = -b, -along
    if along > 0.9995:
        found = a + s * (b - a)
        return found / norm(found)
    theta = math.acos(min(1.0, along))
    return (math.sin((1 - s) * theta) * a + math.sin(s * theta) * b) / math.sin(theta)


class _Keyed:
    """One authored channel's curve (see ``engine/animations.py``): None before its first key, its
    last key's value after its last; between two keys ``STEP`` holds, ``LINEAR`` runs at constant
    speed (a quaternion slerped), ``CUBICSPLINE`` eases in and out (zero tangents: a Hermite of
    zero rates, a quaternion normalized after, as glTF's own CUBICSPLINE is)."""

    def __init__(self, keys: Any, interpolation: str, quaternion: bool = False) -> None:
        self.times = np.array([float(t) for t, _value in keys])
        self.values = np.array([np.atleast_1d(np.asarray(value, dtype=float)) for _t, value in keys])
        self.interpolation, self.quaternion = interpolation, quaternion
        if quaternion:
            for at in range(1, len(self.values)):
                if float(dot(self.values[at], self.values[at - 1])) < 0:
                    self.values[at] = -self.values[at]

    @property
    def start(self) -> float:
        return float(self.times[0])

    @property
    def last(self) -> np.ndarray:
        return self.values[-1]

    def at(self, t: float) -> np.ndarray | None:
        times, values = self.times, self.values
        if t < times[0]:
            return None
        if t >= times[-1]:
            return values[-1]
        k = int(np.searchsorted(times, t, side="right")) - 1
        if self.interpolation == "STEP":
            return values[k]
        s = (t - times[k]) / (times[k + 1] - times[k])
        if self.interpolation == "LINEAR":
            return _slerp(values[k], values[k + 1], s) if self.quaternion else values[k] + s * (values[k + 1] - values[k])
        w = s * s * (3.0 - 2.0 * s)
        found = values[k] + w * (values[k + 1] - values[k])
        return found / norm(found) if self.quaternion else found


class _Group:
    """One reference's channels, ready to place it at any time (see the module)."""

    def __init__(self, leaves: tuple, first: int) -> None:
        self.leaves, self.size, self.first = leaves, len(leaves), first
        self.translations: list[_Keyed] = []
        # Per rotation: its curve, and the axis (a curve of degrees) or None (a curve of quaternions), its pivot.
        self.rotations: list[tuple[_Keyed, np.ndarray | None, np.ndarray]] = []
        self.scales: list[_Keyed] = []
        self.centre = np.zeros(3)

    def matrices(self, times: list[float]) -> np.ndarray:
        """Its place at each of ``times`` (n x 4 x 4), each product over the stack at once."""
        found = np.repeat(np.eye(4)[None], len(times), axis=0)
        for curve, axis, pivot in self.rotations:
            rows = [row for row, t in enumerate(times) if t >= curve.start]
            if not rows:
                continue
            values = [curve.at(times[row]) for row in rows]
            turns = _turn(axis, [math.radians(float(value[0])) for value in values], pivot) if axis is not None \
                else _about(np.stack([_rotation(value) for value in values]), pivot)
            found[rows] = matmul(turns, found[rows])
        for curve in self.translations:
            rows = [row for row, t in enumerate(times) if t >= curve.start]
            if rows:
                found[rows, :3, 3] += np.stack([curve.at(times[row]) for row in rows])
        return found

    def factor(self, t: float) -> float:
        value = 1.0
        for curve in self.scales:
            found = curve.at(t)
            if found is None:
                break
            value = float(found[0])
        return value


_EASE = {"CUBICSPLINE": "cubic", "LINEAR": "linear"}


class _Pose:
    """The mechanism over the animation: each link's motion from as built at ``t``."""

    def __init__(self, kinematics: dict[str, Any], tracks: list[Any]) -> None:
        from cad._engine import mechanism

        self.kinematics = kinematics
        self.tracks = sorted(tracks, key=lambda track: track.start)
        self.labels = sorted(kinematics["asBuilt"])
        rest = {label: mechanism._as_tuple(value) for label, value in kinematics["asBuilt"].items()}
        self.sizes = [len(rest[label]) for label in self.labels]
        self.worlds = mechanism.LinkWorlds(kinematics)
        self.unrest = [inverse(matrix) for matrix in self.worlds(rest)]
        self.tables = []
        for track in self.tracks:
            times = np.array([when for when, _values in track.keys], dtype=float)
            rows = [[value for label in self.labels for value in dict(values).get(label, rest[label])]
                    for _when, values in track.keys]
            self.tables.append((times, np.array(rows, dtype=float)))
        self.held: dict[float, list[np.ndarray]] = {}

    def values(self, t: float) -> dict[str, tuple[float, ...]]:
        at = 0
        for index, track in enumerate(self.tracks):
            if track.start <= t:
                at = index
        times, table = self.tables[at]
        interpolation = self.tracks[at].interpolation
        if interpolation == "STEP" or len(times) == 1:
            row = table[max(0, int(np.searchsorted(times, t, side="right")) - 1)]
        else:
            from cad._engine.mechanism import _interpolated

            row = _interpolated(times, table, _EASE[interpolation], t)
        found, offset = {}, 0
        for label, size in zip(self.labels, self.sizes):
            found[label] = tuple(float(value) for value in row[offset:offset + size])
            offset += size
        return found

    def deltas(self, t: float) -> list[np.ndarray]:
        found = self.held.get(t)
        if found is None:
            worlds = self.worlds(self.values(t))
            found = self.held[t] = [matmul(now, unrest) for now, unrest in zip(worlds, self.unrest)]
        return found

    @property
    def times(self) -> list[float]:
        return sorted({float(when) for times, _table in self.tables for when in times})


def _occurrences(structure: dict[str, Any]) -> dict[tuple[int, ...], int]:
    """Each part's occurrence path (component indices from the root) to its instance index."""
    found: dict[tuple[int, ...], int] = {}

    def visit(node: dict[str, Any], path: tuple[int, ...]) -> None:
        if "children" in node:
            for at, child in enumerate(node["children"]):
                visit(child, path + (at,))
        else:
            found[path] = node["instance"]

    visit(structure["tree"], ())
    return found


def _ramp(keys: tuple, first: Any, last: Any) -> tuple:
    """A start-to-end channel's keys with its two values given now."""
    return ((keys[0][0], last),) if len(keys) == 1 else ((keys[0][0], first), (keys[-1][0], last))


class _Animation:
    """One resolved animation over the view's nodes: each one's true translation, rotation and
    scale at any time."""

    def __init__(self, view: Any, resolved: Any, held: dict[int, Any], shown: list[Any]) -> None:
        from cad._engine.export.mesh import placed_points

        structure = view.source.structure
        self.duration = resolved.duration
        placed = {item.instance: item for item in shown}
        index_of = _occurrences(structure)
        corners: dict[int, np.ndarray] = {}

        def box(instances: list[int]) -> np.ndarray | None:
            low, high = np.full(3, np.inf), np.full(3, -np.inf)
            for index in instances:
                item = placed[index]
                found = corners.get(item.prototype)
                if found is None:
                    points = np.asarray(held[item.prototype].positions, dtype=np.float32).reshape(-1, 3)
                    least, most = points.min(axis=0), points.max(axis=0)
                    found = corners[item.prototype] = np.array(
                        [[(least, most)[i][0], (least, most)[j][1], (least, most)[k][2]]
                         for i in (0, 1) for j in (0, 1) for k in (0, 1)], dtype=np.float32)
                moved = placed_points(found, item.matrix)
                low, high = np.minimum(low, moved.min(axis=0)), np.maximum(high, moved.max(axis=0))
            return (low + high) / 2 if np.all(np.isfinite(low)) else None

        def point(value: Any) -> np.ndarray:
            return np.asarray(value, dtype=float)

        def vector(value: Any) -> np.ndarray:
            return np.asarray(value, dtype=float)

        groups: dict[tuple, _Group] = {}
        members: dict[tuple, list[int]] = {}

        def group(leaves: tuple, order: int) -> _Group:
            found = groups.get(leaves)
            if found is None:
                instances = [index_of[leaf] for leaf in leaves if leaf in index_of and index_of[leaf] in placed]
                found = groups[leaves] = _Group(leaves, order)
                members[leaves] = instances
                centre = box(instances)
                found.centre = centre if centre is not None else np.zeros(3)
            return found

        pose_tracks = []
        for track in sorted(resolved.tracks, key=lambda track: (track.start, track.end, track.order)):
            if track.path == "pose":
                pose_tracks.append(track)
                continue
            extra = track.extra
            if track.path == "translation" and extra is not None and extra[0] == "explode":
                _kind, how, given, distance = extra
                held_groups = [group(leaves, track.order) for leaves in track.groups]
                if how == "direction":
                    axis = vector(given)
                    ranked = sorted(range(len(held_groups)),
                                    key=lambda at: (float(dot(held_groups[at].centre, axis)), at))
                    moves = {at: axis * distance * rank for rank, at in enumerate(ranked)}
                else:
                    # The centres' mean: their sum in order, over their count.
                    middle = point(given) if given is not None else \
                        sum((item.centre for item in held_groups), np.zeros(3)) / len(held_groups)
                    moves = {}
                    for at, item in enumerate(held_groups):
                        away = item.centre - middle
                        length = float(norm(away))
                        moves[at] = away / length * distance if length > 1e-9 else np.zeros(3)
                for at, item in enumerate(held_groups):
                    item.translations.append(_Keyed(_ramp(track.keys, np.zeros(3), moves[at]), track.interpolation))
                continue
            for leaves in track.groups:
                item = group(leaves, track.order)
                if track.path == "translation":
                    if extra is None:
                        keys = tuple((t, vector(value)) for t, value in track.keys)
                    else:
                        before = sum((curve.last for curve in item.translations), np.zeros(3))
                        keys = _ramp(track.keys, np.zeros(3), point(extra[1]) - item.centre - before)
                    item.translations.append(_Keyed(keys, track.interpolation))
                elif track.path == "rotation":
                    if extra[0] == "quaternion":
                        keys = tuple((t, quaternion(_about(_rotation(np.asarray(value)), np.zeros(3))))
                                     for t, value in track.keys)
                        pivot = point(extra[1]) if extra[1] is not None else item.centre
                        item.rotations.append((_Keyed(keys, track.interpolation, quaternion=True), None, pivot))
                    else:
                        _kind, axis, given, absolute = extra
                        turned = vector(axis)
                        keys = track.keys
                        if absolute:
                            before = sum(float(curve.last[0]) * float(dot(other, turned))
                                         for curve, other, _pivot in item.rotations if other is not None)
                            keys = _ramp(keys, 0.0, keys[-1][1] - before)
                        item.rotations.append((_Keyed(keys, track.interpolation), turned,
                                               point(given) if given is not None else item.centre))
                else:
                    if track.keys[0][1] is None:
                        now = item.scales[-1].last[0] if item.scales else 1.0
                        keys = ((track.keys[0][0], now), *track.keys[1:])
                    else:
                        keys = track.keys
                    item.scales.append(_Keyed(keys, track.interpolation))
        # Outermost first: the largest reference, then the first named.
        ordered = sorted(groups.values(), key=lambda item: (-item.size, item.first))
        self.of: dict[int, list[_Group]] = {}
        for item in ordered:
            for index in members[item.leaves]:
                self.of.setdefault(index, []).append(item)
        self.base = {index: np.asarray(item.matrix, dtype=float) for index, item in placed.items()}
        # What a channel moves: a node of the GLB (``aim``), its place at rest, its references and its link.
        self.targets: dict[int, tuple[np.ndarray, list[_Group], int | None]] = {}
        self.pose: _Pose | None = None
        self.link: dict[int, int] = {}
        if pose_tracks:
            kinematics = structure["kinematics"]
            self.pose = _Pose(kinematics, pose_tracks)
            owner = {index: link for link, entry in enumerate(kinematics["links"]) for index in entry["instances"]}
            times = self.pose.times
            checks = sorted(set(times) | {(a + b) / 2 for a, b in zip(times, times[1:])})
            moved = {link for t in checks for link, delta in enumerate(self.pose.deltas(t))
                     if not np.allclose(delta, np.eye(4), rtol=0, atol=1e-9)}
            for index in placed:
                if owner.get(index) in moved:
                    self.link[index] = owner[index]

    def aim(self, target: Target) -> None:
        """Key ``target``'s node: it stands where its members do, moved by their references and link."""
        first = target.members[0]
        self.targets[target.node] = (np.asarray(target.matrix, dtype=float), self.of.get(first, []),
                                     self.link.get(first))

    def signature(self, index: int) -> tuple | None:
        """What moves an instance (``motion.chosen``): its references and its link, None for nothing;
        a part that scales is keyed alone."""
        paths = self._paths(self.of.get(index, ()), self.link.get(index))
        if not paths:
            return None
        if "scale" in paths:
            return (("scale", index), False)
        return ((tuple(id(item) for item in self.of.get(index, ())), self.link.get(index)), True)

    def paths(self, key: int) -> dict[str, tuple[set[str], set[float]]]:
        """The paths the animation changes on a node (``aim``): per path, its channels' interpolations
        and their key times."""
        _base, of, link = self.targets[key]
        return self._paths(of, link)

    def _paths(self, of: Any, link: int | None) -> dict[str, tuple[set[str], set[float]]]:
        found: dict[str, tuple[set[str], set[float]]] = {}

        def add(path: str, curve: Any, times: Any) -> None:
            kinds, breaks = found.setdefault(path, (set(), set()))
            kinds.add(curve)
            breaks.update(float(t) for t in times)

        for item in of:
            for curve in item.translations:
                add("translation", curve.interpolation, curve.times)
            for curve, _axis, _pivot in item.rotations:
                add("translation", curve.interpolation, curve.times)
                add("rotation", curve.interpolation, curve.times)
            for curve in item.scales:
                add("scale", curve.interpolation, curve.times)
        if link is not None:
            for track in self.pose.tracks:
                for path in ("translation", "rotation"):
                    add(path, track.interpolation, [when for when, _values in track.keys])
        return found

    def matrices(self, key: int, times: list[float]) -> np.ndarray:
        """The node's place at each of ``times``, one stack (n x 4 x 4): each product taken over the
        whole stack at once, the same arithmetic per sample as one at a time."""
        found, of, link = self.targets[key]
        found = np.repeat(found[None], len(times), axis=0)
        if link is not None:
            found = matmul(np.stack([self.pose.deltas(t)[link] for t in times]), found)
        for item in reversed(of):
            found = matmul(item.matrices(times), found)
        return found

    def values(self, key: int, path: str, times: list[float]) -> np.ndarray:
        """The node's ``path`` at each of ``times``, a row each."""
        if path == "scale":
            found = []
            for t in times:
                factor = 1.0
                for item in self.targets[key][1]:
                    factor *= item.factor(t)
                found.append(np.full(3, factor))
            return np.array(found)
        matrices = self.matrices(key, times)
        return matrices[:, :3, 3].copy() if path == "translation" else quaternions(matrices)


def _distance(path: str, got: np.ndarray, truth: np.ndarray) -> float:
    if path == "rotation":
        got = got / norm(got)
        return 2 * math.acos(min(1.0, abs(float(dot(got, truth)))))
    return float(np.max(np.abs(got - truth))) if path == "scale" else float(norm(got - truth))


def _channel(motion: _Animation, index: int, path: str, kinds: set[str], breaks: set[float],
             tolerance: dict[str, float], name: str) -> tuple[Channel, float]:
    """The channel of ``path`` on node ``index`` (``name``, its path below the root, what a refusal
    names it by), and the worst it strays from the animation between its keys."""
    from cad._engine import mechanism
    from cad._engine.export import ExportRefused

    duration = motion.duration
    ease = {"STEP": "step", "LINEAR": "linear"}.get(next(iter(kinds)), "cubic") if len(kinds) == 1 else "cubic"
    at = lambda times: motion.values(index, path, times)  # noqa: E731
    limit = tolerance[path]
    if ease == "step":
        times = sorted({0.0, duration} | breaks)
        return Channel(index, path, "STEP", np.array(times), _signed(path, at(times))), 0.0
    times = sorted({0.0, duration} | {t for t in breaks if 0.0 <= t <= duration})
    if ease == "cubic":
        times = sorted(set(times) | {(a + b) / 2 for a, b in zip(times, times[1:])})
    h = 1e-5 * duration
    keys: dict[float, np.ndarray] = {}

    def key(t: float) -> np.ndarray:
        found = keys.get(t)
        if found is None:
            value = at([t])[0]
            if ease == "linear":
                found = keys[t] = value
                return found

            def near(u: float) -> np.ndarray:
                other = at([u])[0]
                return -other if path == "rotation" and float(dot(other, value)) < 0 else other

            before = (3 * value - 4 * near(t - h) + near(t - 2 * h)) / (2 * h) if t - 2 * h >= 0 else None
            after = (-3 * value + 4 * near(t + h) - near(t + 2 * h)) / (2 * h) if t + 2 * h <= duration else None
            before = before if before is not None else after
            after = after if after is not None else before
            found = keys[t] = np.stack([before, value, after])
        return found

    def deviation(a: float, b: float, truths: np.ndarray) -> float:
        """The most the curve between the keys at ``a`` and ``b`` strays from ``truths``, the
        animation at its ``CHECKS``."""
        first, second = key(a), key(b)
        worst = 0.0
        if path == "rotation":
            along = float(dot(first[1] if ease == "cubic" else first, second[1] if ease == "cubic" else second))
            if along < 0:
                second, along = -second, -along
            # Two keys turn less than this apart, well short of the half turn where the way between them
            # stops being one rotation (the old clip baker's bound).
            if 2 * math.acos(min(1.0, along)) > math.radians(MOST_TURN_DEGREES):
                return math.inf
        for s, truth in zip(CHECKS, truths):
            if ease == "cubic":
                got = hermite(first, second, b - a, s)
            elif path == "rotation":
                got = _slerp(first, second, s)
            else:
                got = first + s * (second - first)
            worst = max(worst, _distance(path, got, truth))
        return worst

    while True:
        # The animation at every span's checks, one stack a pass.
        spans = list(zip(times, times[1:]))
        truths = at([a + (b - a) * s for a, b in spans for s in CHECKS]) if spans else None
        split, worst = [], 0.0
        for at_, (a, b) in enumerate(spans):
            found = deviation(a, b, truths[at_ * len(CHECKS):(at_ + 1) * len(CHECKS)])
            worst = max(worst, found)
            if found > limit:
                split.append((a + b) / 2)
        if not split:
            break
        grown = sorted(set(times) | set(split))
        # A split whose midpoints round onto existing keys adds no time (two key times one ulp
        # apart): the key count then never reaches MOST_KEYS and the loop would not end, so a pass
        # that does not grow the keys is refused, as too many keys already is.
        if len(grown) == len(times) or len(grown) > mechanism.MOST_KEYS:
            raise ExportRefused(f"the {path} of {name!r} does not settle within the tolerance in "
                                f"{mechanism.MOST_KEYS} keys")
        times = grown
    rows = np.array([key(t) for t in times])
    return Channel(index, path, _INTERPOLATION[ease], np.array(times), _signed(path, rows)), worst


def _signed(path: str, rows: np.ndarray) -> np.ndarray:
    """Each rotation key on its predecessor's side, so the curve between two never takes the long way."""
    if path != "rotation":
        return rows
    rows = rows.copy()
    middle = (lambda row: row[1]) if rows.ndim == 3 else (lambda row: row)
    for at in range(1, len(rows)):
        if float(dot(middle(rows[at]), middle(rows[at - 1]))) < 0:
            rows[at] = -rows[at]
    return rows


def bake(view: Any, held: dict[int, Any], shown: list[Any], targets: list[Target], size: float) -> list[Baked]:
    """Every animation of the view's source baked (see the module): ``shown`` the placements the
    GLB draws, ``targets`` its nodes in its tree's order, ``size`` the model's (mm)."""
    from cad._engine import mechanism

    found: list[Baked] = []
    tolerance = {"translation": mechanism.LINEAR_TOLERANCE * max(1.0, size),
                 "rotation": mechanism.ANGULAR_TOLERANCE, "scale": SCALE_TOLERANCE}
    for resolved in (view.source.animations or {}).values():
        motion = _Animation(view, resolved, held, shown)
        baked = Baked(resolved.name, resolved.duration)
        worst = [0.0, 0.0]
        for target in chosen(targets, motion.signature):
            motion.aim(target)
            for path, (eases, breaks) in sorted(motion.paths(target.node).items()):
                channel, deviation = _channel(motion, target.node, path, eases, breaks, tolerance, target.name)
                matrix = np.asarray(target.matrix, dtype=float)
                rest = {"translation": matrix[:3, 3], "rotation": quaternion(matrix), "scale": np.ones(3)}[path]
                if not _moves(channel, rest):
                    continue
                baked.channels.append(channel)
                if path == "translation":
                    worst[0] = max(worst[0], deviation)
                elif path == "rotation":
                    worst[1] = max(worst[1], deviation)
        baked.deviation = (worst[0], worst[1])
        found.append(baked)
    return found


def _moves(channel: Channel, rest: np.ndarray) -> bool:
    """Whether a channel puts its node anywhere but where it stands at rest: a path a channel
    names but never changes (the translation of a part turned about its own origin) has none."""
    values = channel.values if channel.values.ndim == 2 else channel.values[:, 1]
    if channel.path == "rotation":
        return bool(np.any(np.abs(np.abs(dot(values, rest)) - 1.0) > 1e-9))
    return bool(np.any(np.abs(values - rest) > 1e-9))
