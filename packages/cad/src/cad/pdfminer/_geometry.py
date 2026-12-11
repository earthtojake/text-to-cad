"""What a drawing's page says, worked out from its painted paths and its characters: the standard library alone.

A page arrives as ``Path`` and ``Char`` records in page millimetres, origin bottom left, y up (``_page``).
Nothing here guesses: a Bezier is called an arc only where a circle fits its own points within ``_fit_tolerance``,
and the fit's residual is said beside it; a number is paired with a dimension line only where two arrowheads
bracket it and no other line is as near.

- **Lines, circles and arcs.** A PDF has no circle: one arrives as four cubic Beziers, an arc as one to four. An
  arc's cubic starts and ends on its circle along its tangents, so the normals at its ends meet at the centre
  (Kasa's least squares where they do not meet in a point). The cubic is sampled, and it is an arc only where every
  sample lies on that circle within the tolerance; consecutive arcs of a subpath on one circle are joined, and a
  join that turns a whole turn is a circle. A cubic no circle fits stays a curve, its four control points given as
  they are.
- **Texts.** Characters are joined into a string while each starts where the one before ended, on one baseline,
  at one height, whatever the angle.
- **Dimensions.** A text that reads as a value (``349.3 ±1.5``, ``Ø40 H7``, ``4x M8``, ``45°``) is one; it names
  the two points it measures between only where two filled-triangle arrowheads on one line bracket it.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

__all__ = ["Char", "Path", "describe"]

Point = tuple[float, float]

#: Decimals of a millimetre every figure is rounded to: a tenth of a micrometre, finer than a PDF's own numbers.
DECIMALS = 4
SAMPLES = 8  # a cubic is sampled at SAMPLES + 1 points
FULL_TURN = 359.5  # degrees of sweep from which joined arcs are a circle
ARROW_SIDE = 12.0  # the longest side of an arrowhead, mm
ARROW_ANGLE = 45.0  # the widest tip of an arrowhead, degrees


@dataclass(frozen=True)
class Path:
    """One painted subpath: its segments (``("l", end)``, ``("c", control, control, end)`` after ``start``, closed
    or not), its stroke width in mm (0: the thinnest line the device draws), and how it was painted."""

    start: Point
    segments: tuple[tuple[Any, ...], ...]
    closed: bool
    width: float
    dashed: bool
    stroke: bool
    fill: bool


@dataclass(frozen=True)
class Char:
    """One character of the text layer: where its origin sits on the baseline, the direction it is set along (a
    unit vector), its font size and its advance, in mm."""

    text: str
    at: Point
    along: Point
    height: float
    advance: float


def _round(value: float) -> float:
    return round(value, DECIMALS) + 0.0  # never -0.0


def _point(point: Point) -> list[float]:
    return [_round(point[0]), _round(point[1])]


def _fit_tolerance(radius: float) -> float:
    """How far a cubic's points may lie from a circle of ``radius`` and still be an arc of it: four cubics
    approximate a circle to 0.027% of its radius, and a PDF rounds its numbers."""
    return 0.01 + 5e-4 * radius


def _cubic(p0: Point, p1: Point, p2: Point, p3: Point, t: float) -> Point:
    s = 1.0 - t
    a, b, c, d = s * s * s, 3 * s * s * t, 3 * s * t * t, t * t * t
    return (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1])


def fit_circle(points: list[Point]) -> tuple[Point, float, float] | None:
    """The circle through ``points`` by Kasa's least squares: its centre, its radius and the residual (how far
    the farthest point lies from it). None where the points are on a line."""
    count = len(points)
    mean_x = sum(point[0] for point in points) / count
    mean_y = sum(point[1] for point in points) / count
    suu = svv = suv = suuu = svvv = suvv = svuu = 0.0
    for x, y in points:
        u, v = x - mean_x, y - mean_y
        suu += u * u
        svv += v * v
        suv += u * v
        suuu += u * u * u
        svvv += v * v * v
        suvv += u * v * v
        svuu += v * u * u
    determinant = suu * svv - suv * suv
    if abs(determinant) <= 1e-12 * max(1.0, (suu + svv) ** 2):
        return None
    right_u, right_v = (suuu + suvv) / 2, (svvv + svuu) / 2
    centre_u = (right_u * svv - right_v * suv) / determinant
    centre_v = (right_v * suu - right_u * suv) / determinant
    radius = math.sqrt(centre_u * centre_u + centre_v * centre_v + (suu + svv) / count)
    centre = (centre_u + mean_x, centre_v + mean_y)
    residual = max(abs(math.dist(point, centre) - radius) for point in points)
    return centre, radius, residual


def _off_chord(p0: Point, p1: Point, p2: Point, p3: Point) -> float:
    """How far a cubic's control points lie from its chord."""
    length = math.dist(p0, p3)
    if length < 1e-9:
        return max(math.dist(p0, p1), math.dist(p0, p2))
    dx, dy = (p3[0] - p0[0]) / length, (p3[1] - p0[1]) / length
    return max(abs((p[0] - p0[0]) * dy - (p[1] - p0[1]) * dx) for p in (p1, p2))


def _angle(point: Point, centre: Point) -> float:
    """Where ``point`` is about ``centre``: degrees counter-clockwise from +x, in [0, 360)."""
    return _round(math.degrees(math.atan2(point[1] - centre[1], point[0] - centre[0])) % 360) % 360


def _sweep(samples: list[Point], centre: Point) -> float:
    """The signed angle, in degrees, the samples turn about ``centre``: positive counter-clockwise."""
    total = 0.0
    previous = math.atan2(samples[0][1] - centre[1], samples[0][0] - centre[0])
    for point in samples[1:]:
        angle = math.atan2(point[1] - centre[1], point[0] - centre[0])
        step = angle - previous
        while step > math.pi:
            step -= 2 * math.pi
        while step < -math.pi:
            step += 2 * math.pi
        total += step
        previous = angle
    return math.degrees(total)


def _arc_centre(p0: Point, p1: Point, p2: Point, p3: Point) -> Point | None:
    """Where the normals at a cubic's two ends meet: the centre of the circle it is an arc of, exactly, since an
    arc's cubic starts and ends on its circle along its tangents. None where they do not meet in a point (a half
    turn, a straight run)."""
    start = (p1[0] - p0[0], p1[1] - p0[1]) if math.dist(p0, p1) > 1e-9 else (p2[0] - p0[0], p2[1] - p0[1])
    end = (p3[0] - p2[0], p3[1] - p2[1]) if math.dist(p2, p3) > 1e-9 else (p3[0] - p1[0], p3[1] - p1[1])
    n0, n3 = (-start[1], start[0]), (-end[1], end[0])
    cross = n0[0] * n3[1] - n0[1] * n3[0]
    if abs(cross) <= 1e-6 * math.hypot(*n0) * math.hypot(*n3):
        return None
    along = ((p3[0] - p0[0]) * n3[1] - (p3[1] - p0[1]) * n3[0]) / cross
    return (p0[0] + along * n0[0], p0[1] + along * n0[1])


def _fit_arc(p0: Point, p1: Point, p2: Point, p3: Point, samples: list[Point]) -> tuple[Point, float, float] | None:
    """The circle a cubic is an arc of -- its centre, its radius and the residual of the cubic's own points -- by
    its end normals, else by least squares; None where neither gives one."""
    centre = _arc_centre(p0, p1, p2, p3)
    if centre is None:
        return fit_circle(samples)
    radius = (math.dist(p0, centre) + math.dist(p3, centre)) / 2
    return centre, radius, max(abs(math.dist(point, centre) - radius) for point in samples)


@dataclass
class _Arc:
    samples: list[Point]
    centre: Point
    radius: float
    sweep: float


def _same_circle(one: _Arc, other: _Arc) -> bool:
    tolerance = 0.01 + 1e-3 * max(one.radius, other.radius)
    return (math.dist(one.centre, other.centre) <= tolerance and abs(one.radius - other.radius) <= tolerance
            and (one.sweep > 0) == (other.sweep > 0))


def _entities(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]],
                                   list[dict[str, Any]]]:
    """A stroked subpath as lines, circles, arcs and the curves no circle fits."""
    pen = {"width": _round(path.width), "dashed": path.dashed}
    lines: list[dict[str, Any]] = []
    circles: list[dict[str, Any]] = []
    arcs: list[dict[str, Any]] = []
    curves: list[dict[str, Any]] = []
    run: list[_Arc] = []

    def line(start: Point, end: Point) -> None:
        if math.dist(start, end) > 10 ** -DECIMALS:
            lines.append({"start": _point(start), "end": _point(end), **pen})

    def flush() -> None:
        if not run:
            return
        samples = [point for arc in run for point in arc.samples]
        centre = (sum(arc.centre[0] for arc in run) / len(run), sum(arc.centre[1] for arc in run) / len(run))
        radius = sum(arc.radius for arc in run) / len(run)
        residual = max(abs(math.dist(point, centre) - radius) for point in samples)
        sweep = sum(arc.sweep for arc in run)
        if abs(sweep) >= FULL_TURN:
            circles.append({"center": _point(centre), "diameter": _round(2 * radius), "residual": _round(residual),
                            **pen})
        else:
            first, last = (samples[0], samples[-1]) if sweep > 0 else (samples[-1], samples[0])
            arcs.append({"center": _point(centre), "radius": _round(radius),
                         "start_angle": _angle(first, centre), "end_angle": _angle(last, centre),
                         "residual": _round(residual), **pen})
        run.clear()

    at = path.start
    for segment in path.segments:
        if segment[0] == "l":
            flush()
            line(at, segment[1])
            at = segment[1]
            continue
        p1, p2, p3 = segment[1], segment[2], segment[3]
        if _off_chord(at, p1, p2, p3) <= 0.005:
            flush()
            line(at, p3)
            at = p3
            continue
        samples = [_cubic(at, p1, p2, p3, step / SAMPLES) for step in range(SAMPLES + 1)]
        fitted = _fit_arc(at, p1, p2, p3, samples)
        if fitted is not None and fitted[2] <= _fit_tolerance(fitted[1]) and fitted[1] < 1e5:
            arc = _Arc(samples, fitted[0], fitted[1], _sweep(samples, fitted[0]))
            if run and not _same_circle(run[-1], arc):
                flush()
            run.append(arc)
        else:
            flush()
            curves.append({"points": [_point(at), _point(p1), _point(p2), _point(p3)], **pen})
        at = p3
    flush()
    if path.closed:
        line(at, path.start)
    return lines, circles, arcs, curves


@dataclass(frozen=True)
class _Arrow:
    tip: Point
    axis: Point  # a unit vector, from the middle of its base to its tip


def _arrow(path: Path) -> _Arrow | None:
    """A filled triangle that is an arrowhead: two long sides of one length meeting at a sharp tip."""
    if not path.fill or any(segment[0] != "l" for segment in path.segments):
        return None
    corners: list[Point] = []
    for point in (path.start, *(segment[1] for segment in path.segments)):
        if all(math.dist(point, corner) > 1e-4 for corner in corners):
            corners.append(point)
    if len(corners) != 3:
        return None
    best: tuple[float, int] | None = None
    for index in range(3):
        tip, one, other = corners[index], corners[(index + 1) % 3], corners[(index + 2) % 3]
        a, b = math.dist(tip, one), math.dist(tip, other)
        cosine = ((one[0] - tip[0]) * (other[0] - tip[0]) + (one[1] - tip[1]) * (other[1] - tip[1])) / (a * b)
        angle = math.degrees(math.acos(max(-1.0, min(1.0, cosine))))
        if best is None or angle < best[0]:
            best = (angle, index)
    assert best is not None
    angle, index = best
    tip, one, other = corners[index], corners[(index + 1) % 3], corners[(index + 2) % 3]
    a, b = math.dist(tip, one), math.dist(tip, other)
    if angle > ARROW_ANGLE or max(a, b) > ARROW_SIDE or abs(a - b) > 0.15 * max(a, b):
        return None
    middle = ((one[0] + other[0]) / 2, (one[1] + other[1]) / 2)
    length = math.dist(tip, middle)
    return _Arrow(tip, ((tip[0] - middle[0]) / length, (tip[1] - middle[1]) / length))


def _strings(chars: list[Char]) -> list[dict[str, Any]]:
    """Characters joined into strings: each next one starts where the one before ended, on its baseline, at its
    height and angle. A gap wider than a fifth of the height is a space."""
    strings: list[dict[str, Any]] = []
    text = ""
    first: Char | None = None
    end: Point = (0.0, 0.0)

    def flush() -> None:
        nonlocal text, first
        if first is not None and text.strip():
            width = (end[0] - first.at[0]) * first.along[0] + (end[1] - first.at[1]) * first.along[1]
            strings.append({"text": text.strip(), "at": _point(first.at),
                            "height": _round(first.height), "width": _round(max(width, 0.0)),
                            "rotation": _round(math.degrees(math.atan2(first.along[1], first.along[0])) % 360)})
        text, first = "", None

    for char in chars:
        if first is not None:
            gap = (char.at[0] - end[0], char.at[1] - end[1])
            along = gap[0] * first.along[0] + gap[1] * first.along[1]
            across = abs(gap[0] * first.along[1] - gap[1] * first.along[0])
            same = (first.along[0] * char.along[0] + first.along[1] * char.along[1] > 0.9995
                    and abs(char.height - first.height) <= 0.05 * first.height)
            if same and across <= 0.15 * first.height and -0.3 * first.height <= along <= 1.5 * first.height:
                if along > 0.2 * first.height and not text.endswith(" ") and char.text != " ":
                    text += " "
            else:
                flush()
        if first is None:
            if not char.text.strip():
                continue
            first = char
        text += char.text
        end = (char.at[0] + char.advance * char.along[0], char.at[1] + char.advance * char.along[1])
    flush()
    return strings


_NUMBER = r"\d+(?:[.,]\d+)?"
_VALUE = re.compile(rf"^(?:(?P<count>\d+)\s*[x×X]\s*)?(?P<prefix>S?[Ø⌀∅]|SR|R|M)?\s*(?P<value>{_NUMBER})"
                    rf"(?P<degree>\s*°)?(?P<rest>.*)$")
#: What may follow a value and leave it a dimension: a tolerance, limits, or a fit (``H7``, ``g6``).
_REST = re.compile(rf"^\s*(?:±\s*{_NUMBER}|[+\-−]\s*{_NUMBER}(?:\s*/?\s*[+\-−]\s*{_NUMBER})?|[A-Za-z]{{1,2}}\d{{1,2}})?\s*$")
_KINDS = {"R": "radius", "SR": "radius", "M": "thread"}


def _value(text: str) -> dict[str, Any] | None:
    """A text that reads as a dimension's value: its number, what it measures, and how many times."""
    inner = text.strip()
    if inner.startswith("(") and inner.endswith(")"):
        inner = inner[1:-1].strip()
    found = _VALUE.match(inner)
    if found is None or not _REST.match(found["rest"]):
        return None
    prefix = found["prefix"] or ""
    kind = "angle" if found["degree"] else _KINDS.get(prefix, "diameter" if prefix else "linear")
    read: dict[str, Any] = {"value": float(found["value"].replace(",", ".")), "kind": kind}
    if found["count"]:
        read["count"] = int(found["count"])
    return read


def _pairs(arrows: list[_Arrow]) -> list[tuple[Point, Point, float]]:
    """Every two arrowheads that end one dimension line: on one line, pointing opposite ways along it."""
    pairs = []
    for index, one in enumerate(arrows):
        for other in arrows[index + 1:]:
            length = math.dist(one.tip, other.tip)
            if length < 1e-3 or one.axis[0] * other.axis[0] + one.axis[1] * other.axis[1] > -0.995:
                continue
            dx, dy = (other.tip[0] - one.tip[0]) / length, (other.tip[1] - one.tip[1]) / length
            if abs(one.axis[0] * dy - one.axis[1] * dx) < 0.05:
                pairs.append((one.tip, other.tip, length))
    return pairs


def _between(string: dict[str, Any], pairs: list[tuple[Point, Point, float]]) -> tuple[Point, Point, float] | None:
    """The dimension line a value sits on: the arrowhead pair that brackets the text's middle and lies nearest
    it. None where there is none within reach, or where another line is as near."""
    angle = math.radians(string["rotation"])
    ux, uy = math.cos(angle), math.sin(angle)
    height, width = string["height"], string["width"]
    middle = (string["at"][0] + ux * width / 2 - uy * height / 2, string["at"][1] + uy * width / 2 + ux * height / 2)
    reach = max(3 * height, 0.6 * width + height)
    near: list[tuple[float, tuple[Point, Point, float]]] = []
    for pair in pairs:
        start, end, length = pair
        dx, dy = (end[0] - start[0]) / length, (end[1] - start[1]) / length
        along = (middle[0] - start[0]) * dx + (middle[1] - start[1]) * dy
        across = abs((middle[0] - start[0]) * dy - (middle[1] - start[1]) * dx)
        if 0 <= along <= length and across <= reach:
            near.append((across, pair))
    if not near:
        return None
    nearest = min(across for across, _pair in near)
    close = [pair for across, pair in near if across <= nearest + 0.5 * height]
    chosen = min(close, key=lambda pair: pair[2])
    start, end, length = chosen
    dx, dy = (end[0] - start[0]) / length, (end[1] - start[1]) / length
    for other_start, other_end, _length in close:  # every line as near must be this one
        if any(abs((point[0] - start[0]) * dy - (point[1] - start[1]) * dx) > 0.05 for point in (other_start, other_end)):
            return None
    return chosen


def _inside(point: list[float], region: tuple[float, float, float, float]) -> bool:
    return region[0] <= point[0] <= region[2] and region[1] <= point[1] <= region[3]


def _round_inside(centre: list[float], radius: float, region: tuple[float, float, float, float]) -> bool:
    """Whether the whole circle about ``centre`` lies inside ``region`` (an arc is kept by its circle)."""
    return (_inside([centre[0] - radius, centre[1] - radius], region)
            and _inside([centre[0] + radius, centre[1] + radius], region))


def describe(paths: list[Path], chars: list[Char], region: tuple[float, float, float, float] | None = None
             ) -> dict[str, Any]:
    """What the page's paths and characters say: ``lines``, ``circles``, ``arcs``, ``curves``, ``texts``,
    ``dims``, the line ``weights`` in use and how many paths are ``fills``. With a ``region`` (x0, y0, x1, y1 in
    page mm), only what lies wholly inside it."""
    lines: list[dict[str, Any]] = []
    circles: list[dict[str, Any]] = []
    arcs: list[dict[str, Any]] = []
    curves: list[dict[str, Any]] = []
    arrows: list[_Arrow] = []
    fills = 0
    for path in paths:
        if path.fill:
            fills += 1
            arrow = _arrow(path)
            if arrow is not None:
                arrows.append(arrow)
        if path.stroke:
            for found, into in zip(_entities(path), (lines, circles, arcs, curves)):
                into.extend(found)
    texts = _strings(chars)
    if region is not None:
        lines = [line for line in lines if _inside(line["start"], region) and _inside(line["end"], region)]
        circles = [circle for circle in circles if _round_inside(circle["center"], circle["diameter"] / 2, region)]
        arcs = [arc for arc in arcs if _round_inside(arc["center"], arc["radius"], region)]
        curves = [curve for curve in curves if all(_inside(point, region) for point in curve["points"])]
        texts = [text for text in texts if _inside(text["at"], region)]
    pairs = _pairs(arrows)
    dims: list[dict[str, Any]] = []
    for string in texts:
        read = _value(string["text"])
        if read is None:
            continue
        found = _between(string, pairs) if read["kind"] in ("linear", "diameter") else None
        dims.append({"text": string["text"], **read, "at": string["at"],
                     "between": [_point(found[0]), _point(found[1])] if found else None,
                     "measured": _round(found[2]) if found else None})
    counted = Counter(entity["width"] for group in (lines, circles, arcs, curves) for entity in group)
    weights = [{"width": width, "count": count} for width, count in sorted(counted.items(), key=lambda item: -item[1])]
    return {"lines": lines, "circles": circles, "arcs": arcs, "curves": curves, "texts": texts, "dims": dims,
            "weights": weights, "fills": fills}
