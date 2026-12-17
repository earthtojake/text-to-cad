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
- **Polylines.** A program may flatten every curve before the PDF exists (NX does): a circle arrives as its
  chords, and a straight edge with corners along it. Straight segments drawn one after the other in a subpath
  are read together. Three or more whose corners lie on one circle within ``ARC_FLAT`` (each chord's middle
  near it too, so a polygon is none) and turn ``ARC_TURN`` degrees or more are an arc, a whole turn a circle,
  the residual its corners'; where an arc goes on from a line, the fragment at the joint is the line's if it
  lies nearer the line than the circle, so on a page that rounds its numbers an arc's end is good to a
  fragment. A curve no one circle fits (an ellipse, a spline) leaves a circle little by little, at no joint:
  it is followed to twice ``ARC_FLAT``, and what lies farther from its circle than an arc's corners do is a
  piece of one and stays its fragments; so do two that go on from one another with no corner, bending one way
  (an arc that goes on into a tighter or a wider one is not told from them). Fragments that lie on one line
  (``_one_line``) are that line, once; so are ones of paths of their own that touch end to end with nothing
  else ending there.
- **Dashes.** A program may draw a dashed line as its dashes, each a path of its own, with no dash pattern left
  in the PDF, and a dash as several fragments end to end. Three or more dashes of one width, drawn one after
  the other along one line, each gap no longer than ``DASH_GAP`` and than twice the longer dash beside it, and
  neither dash beside it longer than ``DASH_LONG`` gaps (an edge that goes on from a dashed line is none of its
  dashes), with nothing else ending at the ends a gap lies between, are one line again: ``dashed``, and saying how many
  ``dashes`` it was joined from. Dashed lines that lie over each other stay each its own.
- **Texts.** Characters are joined into a string while each starts where the one before ended, on one baseline,
  at one height, whatever the angle.
- **Dimensions.** A text that reads as a value (``349.3 ±1.5``, ``Ø40 H7``, ``4x M8``, ``45°``) is one; it names
  the two points it measures between only where two arrowheads on one line bracket it. An arrowhead is a filled
  triangle, or its two sides as strokes of one width from one point (NX fills its own with strokes, not a fill):
  two long sides of one length, ``ARROW_SHORT`` to ``ARROW_SIDE``, at a tip no wider than ``ARROW_ANGLE``. Two
  arrowheads that point apart at the ends of one stroked line, with none between them, are a dimension whatever
  the text layer holds: where no value names them, they are one with its value null, so a page of outlined text
  still says what each dimension measures on the page.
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
ARROW_SHORT = 0.5  # the shortest an arrowhead's long sides are, mm: a smaller filled triangle is a point's mark
DASH_GAP = 3.0  # the longest gap between two dashes of one line, mm
DASH_LONG = 9.0  # the longest a dash is, in gaps beside it: the long dash of a chain line is eight
ON_LINE = 0.01  # how far a point may lie from a line and be on it, mm
OFF_SPAN = 0.05  # how far a line or an arrowhead's tip may lie from the line between two arrowheads and be on it, mm
LINE_CELL = 5.0  # the side of the cells lines are kept by, mm
LINE_CELLS = 1000  # the most cells a line is followed through: 5 m of it, and an A0 sheet is 1.5 m corner to corner
ARROW_ANGLE = 45.0  # the widest tip of an arrowhead, degrees
ARROW_NARROW = 5.0  # the narrowest tip of an arrowhead drawn as its two sides, degrees
ARC_FLAT = 0.01  # how far the corners of a polyline may lie from a circle it is an arc of, mm
ARC_CHORDS = 3  # the fewest chords an arc drawn as a polyline has
ARC_TURN = 5.0  # the least an arc drawn as a polyline turns, degrees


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


def _turns(samples: list[Point], centre: Point) -> list[float]:
    """The signed angle, in radians, each sample turns about ``centre`` from the one before: positive
    counter-clockwise."""
    turns = []
    previous = math.atan2(samples[0][1] - centre[1], samples[0][0] - centre[0])
    for point in samples[1:]:
        angle = math.atan2(point[1] - centre[1], point[0] - centre[0])
        turns.append((angle - previous + math.pi) % (2 * math.pi) - math.pi)
        previous = angle
    return turns


def _sweep(samples: list[Point], centre: Point) -> float:
    """The signed angle, in degrees, the samples turn about ``centre``: positive counter-clockwise."""
    return math.degrees(sum(_turns(samples, centre)))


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


class _Grid:
    """Points kept by the cell they lie in, to find those near another without looking at every one."""

    def __init__(self, cell: float) -> None:
        self.cell = cell
        self.cells: dict[tuple[int, int], list[Point]] = {}

    def add(self, point: Point) -> None:
        key = (math.floor(point[0] / self.cell), math.floor(point[1] / self.cell))
        self.cells.setdefault(key, []).append(point)

    def near(self, point: Point, reach: float) -> list[Point]:
        """Every point kept within ``reach`` of ``point``."""
        span = math.ceil(reach / self.cell)
        x, y = math.floor(point[0] / self.cell), math.floor(point[1] / self.cell)
        return [other for dx in range(-span, span + 1) for dy in range(-span, span + 1)
                for other in self.cells.get((x + dx, y + dy), ()) if math.dist(point, other) <= reach]


class _LineGrid:
    """The lines near each of some points, found without looking at every line for every point: each line is kept
    in those points' cells it comes within ``reach`` of. One too long to follow (a file may state any coordinate)
    is near every point."""

    def __init__(self, lines: list[tuple[Point, Point]], points: list[Point], cell: float, reach: float) -> None:
        self.cell = cell
        self.cells: dict[tuple[int, int], list[tuple[Point, Point]]] = {self._key(point): [] for point in points}
        self.long: list[tuple[Point, Point]] = []
        for line in lines:
            (x0, y0), (x1, y1) = sorted(line)
            if not (x1 - x0 + abs(y1 - y0)) / cell <= LINE_CELLS:  # nor is one whose length is no number
                self.long.append(line)
                continue
            for column in range(math.floor((x0 - reach) / cell), math.floor((x1 + reach) / cell) + 1):
                low, high = y0, y1
                if x1 - x0 > 1e-9:  # what of it lies in this column, and no farther than the reach beside it
                    left = max(x0, min(x1, column * cell - reach))
                    right = max(x0, min(x1, (column + 1) * cell + reach))
                    low, high = y0 + (y1 - y0) * (left - x0) / (x1 - x0), y0 + (y1 - y0) * (right - x0) / (x1 - x0)
                low, high = min(low, high) - reach, max(low, high) + reach
                for row in range(math.floor(low / cell), math.floor(high / cell) + 1):
                    if (column, row) in self.cells:
                        self.cells[column, row].append(line)

    def _key(self, point: Point) -> tuple[int, int]:
        return math.floor(point[0] / self.cell), math.floor(point[1] / self.cell)

    def near(self, point: Point) -> list[tuple[Point, Point]]:
        """Every line within the reach of ``point``, one of the points given, and others not far from it."""
        return self.cells[self._key(point)] + self.long


def _off_line(point: Point, start: Point, end: Point) -> float:
    """How far ``point`` lies from the line through ``start`` and ``end``."""
    length = math.dist(start, end)
    if length < 1e-9:
        return math.dist(point, start)
    return abs((point[0] - start[0]) * (end[1] - start[1]) - (point[1] - start[1]) * (end[0] - start[0])) / length


def _one_line(points: list[Point]) -> bool:
    """Whether the corners of a polyline lie on the line from its first to its last, in their order: none farther
    from it than ``ON_LINE``, nor they to one side of it by more than a fifth of that on average (the chords of a
    curve bulge to one side of the line through their ends, and what a page's rounding does to a line does
    not)."""
    start, end = points[0], points[-1]
    length = math.dist(start, end)
    if sum(math.dist(one, other) for one, other in zip(points, points[1:])) - length > ON_LINE or length < 1e-9:
        return False
    aside = [((point[0] - start[0]) * (end[1] - start[1]) - (point[1] - start[1]) * (end[0] - start[0])) / length
             for point in points[1:-1]]
    return not aside or (max(map(abs, aside)) <= ON_LINE and abs(sum(aside)) / len(aside) <= ON_LINE / 5)


def _on_circle(points: list[Point]) -> tuple[Point, float, float, float] | None:
    """The circle a polyline lies along -- its centre, its radius, the residual of its corners and the signed
    angle it turns -- or None: its corners lie within twice ``ARC_FLAT`` of one circle (an arc's lie within
    ``ARC_FLAT``: the rest is how far a curve that leaves a circle little by little is followed, to be told from
    one that ends at a joint), the middle of each chord within that and a hundredth of the radius (a polygon's
    sides are no chords of a circle), and it goes one way round, no more than once."""
    fitted = fit_circle(points)
    if fitted is None or fitted[1] >= 1e5 or fitted[2] > 2 * ARC_FLAT:
        return None
    centre, radius, residual = fitted
    for one, other in zip(points, points[1:]):
        middle = ((one[0] + other[0]) / 2, (one[1] + other[1]) / 2)
        if abs(math.dist(middle, centre) - radius) > 2 * ARC_FLAT + radius / 100:
            return None
    turns = _turns(points, centre)
    if not (all(turn > 0 for turn in turns) or all(turn < 0 for turn in turns)):
        return None
    sweep = math.degrees(sum(turns))
    return (centre, radius, residual, sweep) if abs(sweep) <= 360.5 else None


def _reach(fits: Any, first: int, least: int, last: int) -> int | None:
    """The farthest end up to ``last`` that ``fits(first, end)`` holds for, where it holds for ``least`` and for
    every end between; None where it does not hold for ``least``."""
    if least > last or not fits(first, least):
        return None
    good, step = least, 1
    while good < last:
        probe = min(good + step, last)
        if fits(first, probe):
            good, step = probe, 2 * step
            continue
        while probe - good > 1:
            middle = (good + probe) // 2
            if fits(first, middle):
                good = middle
            else:
                probe = middle
        break
    return good


def _pieces(points: list[Point]) -> list[tuple[int, int, tuple[Point, float, float, float] | None]]:
    """A polyline as the pieces it is drawn of, each from one corner to another: an arc with its circle
    (``_on_circle``), a straight run as one line, and every other fragment as it is (the module's
    **Polylines**)."""
    last = len(points) - 1
    fitted: dict[tuple[int, int], tuple[Point, float, float, float] | None] = {}

    def on(arc: list[int]) -> tuple[Point, float, float, float] | None:
        key = (arc[0], arc[1])
        if key not in fitted:
            fitted[key] = _on_circle(points[arc[0]:arc[1] + 1])
        return fitted[key]

    def fits(first: int, end: int) -> bool:
        return on([first, end]) is not None

    arcs: list[list[int]] = []
    first = 0
    while first + ARC_CHORDS <= last:
        end = _reach(fits, first, first + ARC_CHORDS, last)
        if end is None:
            first += 1
        elif abs(on([first, end])[3]) >= ARC_TURN:  # type: ignore[index]
            arcs.append([first, end])
            first = end
        elif end == last:
            break
        else:
            # It lies on a circle and turns too little to say so (a straight run, the fragments about a line's
            # end): an arc that starts in it goes on past its end, so it starts no sooner than one that does.
            low, high = first + 1, end + 1 - ARC_CHORDS
            if low > high or not fits(high, end + 1):
                first = max(low, high + 1)
                continue
            while low < high:
                middle = (low + high) // 2
                low, high = (low, middle) if fits(middle, end + 1) else (middle + 1, high)
            first = high

    # A fitted arc reaches a fragment or two into a line it goes on from, which lie as near its circle as the
    # line: an end that lies nearer the line of the fragment beyond it than the circle is the line's. One that
    # has no three chords left was the fragments about a line's end, and the arc after it starts where it did.
    place = 0
    while place < len(arcs):
        arc = arcs[place]
        low = arcs[place - 1][1] if place else 0
        high = arcs[place + 1][0] if place + 1 < len(arcs) else last
        while arc[0] > low and fits(arc[0] - 1, arc[1]):
            arc[0] -= 1
        while arc[1] < high and fits(arc[0], arc[1] + 1):
            arc[1] += 1
        moved = True
        while moved and arc[1] - arc[0] >= ARC_CHORDS:
            moved = False
            centre, radius = on(arc)[:2]  # type: ignore[index]
            for side, step, free in ((1, 1, arc[1] < high), (0, -1, arc[0] > low)):
                edge = arc[side]
                inner = points[edge - step]
                if free and (_off_line(inner, points[edge], points[edge + step])
                             <= abs(math.dist(inner, centre) - radius)):
                    shorter = [arc[0], arc[1]]
                    shorter[side] = edge - step
                    if shorter[1] - shorter[0] < ARC_CHORDS or on(shorter) is not None:
                        arc[side], moved = edge - step, True
                        break
        if arc[1] - arc[0] < ARC_CHORDS:
            del arcs[place]
        else:
            place += 1

    for one, other in zip(arcs, arcs[1:]):  # where two meet, a fragment the first reached is the nearer circle's
        # Both must still lie along a circle once it has changed hands: a shorter run of an arc's corners is not
        # always one (too few of them left to turn one way, say).
        while (one[1] == other[0] and one[1] - one[0] > ARC_CHORDS and fits(one[0], one[1] - 1)
               and fits(other[0] - 1, other[1])):
            inner = points[one[1] - 1]
            (own, radius), (next_centre, next_radius) = on(one)[:2], on(other)[:2]  # type: ignore[index]
            if abs(math.dist(inner, next_centre) - next_radius) > abs(math.dist(inner, own) - radius):
                break
            one[1] -= 1
            other[0] -= 1

    place = 0
    while place + 1 < len(arcs):  # two that are one circle's, once the line's fragments are off the first
        if arcs[place][1] == arcs[place + 1][0] and fits(arcs[place][0], arcs[place + 1][1]):
            arcs[place:place + 2] = [[arcs[place][0], arcs[place + 1][1]]]
        else:
            place += 1

    lengths = [0.0]
    for one, other in zip(points, points[1:]):
        lengths.append(lengths[-1] + math.dist(one, other))

    def straight(one: int, other: int) -> bool:
        start, end = points[one], points[other]
        return (lengths[other] - lengths[one] - math.dist(start, end) <= ON_LINE
                and all(_off_line(points[index], start, end) <= ON_LINE for index in range(one + 1, other)))

    def ahead(arc: list[int], side: int) -> Point:
        """The way an arc goes on past its end (1), or back past its start (0): a unit vector."""
        centre, radius, _residual, sweep = on(arc)  # type: ignore[misc]
        point = points[arc[side]]
        way = (1.0 if sweep > 0 else -1.0) * (1 if side else -1)
        return (-way * (point[1] - centre[1]) / radius, way * (point[0] - centre[0]) / radius)

    # A curve no one circle fits (an ellipse, a spline) leaves each circle little by little, at no joint: what
    # lies along a circle and farther from it than an arc's corners do is a piece of one, and so are two that
    # go on from one another with no corner, bending one way. None of those is an arc.
    arcs = [arc for arc in arcs if on(arc) is not None]
    smooth = [on(arc)[2] > ARC_FLAT for arc in arcs]  # type: ignore[index]
    for place in range(len(arcs) - 1):
        one, other = arcs[place], arcs[place + 1]
        if one[1] == other[0] and (on(one)[3] > 0) == (on(other)[3] > 0):  # type: ignore[index]
            a, b = ahead(one, 1), ahead(other, 0)
            if a[0] * b[0] + a[1] * b[1] < -0.94:  # within 20 degrees of straight on
                smooth[place] = smooth[place + 1] = True

    pieces: list[tuple[int, int, tuple[Point, float, float, float] | None]] = []

    def run(first: int, end: int) -> None:
        while first < end:
            reached = _reach(straight, first, first + 1, end)
            assert reached is not None
            while reached > first + 1 and not _one_line(points[first:reached + 1]):
                reached -= 1  # the chords of a curve are each as they are
            pieces.append((first, reached, None))
            first = reached

    at = 0
    for place, arc in enumerate(arcs):
        circle = on(arc)
        if circle is None or abs(circle[3]) < ARC_TURN:
            continue  # its fragments are lines, with those about it
        run(at, arc[0])
        if smooth[place]:
            pieces.extend((index, index + 1, None) for index in range(arc[0], arc[1]))
        else:
            pieces.append((arc[0], arc[1], circle))
        at = arc[1]
    run(at, last)
    return pieces


def _turned(circles: list[dict[str, Any]], arcs: list[dict[str, Any]], centre: Point, radius: float, sweep: float,
            start: Point, end: Point, residual: float, pen: dict[str, Any]) -> None:
    """What turns ``sweep`` degrees about ``centre`` from ``start`` to ``end``, as a circle or an arc."""
    if abs(sweep) >= FULL_TURN:
        circles.append({"center": _point(centre), "diameter": _round(2 * radius), "residual": _round(residual),
                        **pen})
    else:
        first, last = (start, end) if sweep > 0 else (end, start)
        arcs.append({"center": _point(centre), "radius": _round(radius),
                     "start_angle": _angle(first, centre), "end_angle": _angle(last, centre),
                     "residual": _round(residual), **pen})


def _entities(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]],
                                   list[dict[str, Any]]]:
    """A stroked subpath as lines, circles, arcs and the curves no circle fits."""
    pen = {"width": _round(path.width), "dashed": path.dashed}
    lines: list[dict[str, Any]] = []
    circles: list[dict[str, Any]] = []
    arcs: list[dict[str, Any]] = []
    curves: list[dict[str, Any]] = []
    run: list[_Arc] = []
    corners: list[Point] = []  # the straight segments drawn one after the other: a polyline

    def flush() -> None:
        if not run:
            return
        samples = [point for arc in run for point in arc.samples]
        centre = (sum(arc.centre[0] for arc in run) / len(run), sum(arc.centre[1] for arc in run) / len(run))
        radius = sum(arc.radius for arc in run) / len(run)
        residual = max(abs(math.dist(point, centre) - radius) for point in samples)
        _turned(circles, arcs, centre, radius, sum(arc.sweep for arc in run), samples[0], samples[-1], residual, pen)
        run.clear()

    def polyline() -> None:
        points = list(corners)
        corners.clear()
        if len(points) < 2:
            return
        pieces = _pieces(points)
        if len(pieces) > 1 and math.dist(points[0], points[-1]) <= 10 ** -DECIMALS:
            turn = pieces[0][1]  # a closed one is read from where a piece ends, where its start cut one in two
            turned = points[turn:-1] + points[:turn + 1]
            again = _pieces(turned)
            if len(again) < len(pieces):
                points, pieces = turned, again
        for first, end, fitted in pieces:
            if fitted is None:
                lines.append({"start": _point(points[first]), "end": _point(points[end]), **pen})
            else:
                _turned(circles, arcs, fitted[0], fitted[1], fitted[3], points[first], points[end], fitted[2], pen)

    def straight(start: Point, end: Point) -> None:
        if not corners:
            corners.append(start)
        if math.dist(corners[-1], end) > 10 ** -DECIMALS:
            corners.append(end)

    at = path.start
    for segment in path.segments:
        end = segment[-1]
        if segment[0] == "l" or _off_chord(at, segment[1], segment[2], end) <= 0.005:
            flush()
            straight(at, end)
            at = end
            continue
        polyline()
        p1, p2, p3 = segment[1], segment[2], segment[3]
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
        straight(at, path.start)
    polyline()
    return lines, circles, arcs, curves


def _ends(lines: list[dict[str, Any]], arcs: list[dict[str, Any]], curves: list[dict[str, Any]]) -> _Grid:
    """Where every line, arc and curve ends: an end another one shares is a corner or a joint, and no dash's."""
    ends = _Grid(1.0)
    for line in lines:
        ends.add(tuple(line["start"]))
        ends.add(tuple(line["end"]))
    for arc in arcs:
        for angle in (arc["start_angle"], arc["end_angle"]):
            ends.add((arc["center"][0] + arc["radius"] * math.cos(math.radians(angle)),
                      arc["center"][1] + arc["radius"] * math.sin(math.radians(angle))))
    for curve in curves:
        ends.add(tuple(curve["points"][0]))
        ends.add(tuple(curve["points"][3]))
    return ends


def _join_dashes(lines: list[dict[str, Any]], arcs: list[dict[str, Any]], curves: list[dict[str, Any]]
                 ) -> list[dict[str, Any]]:
    """``lines`` with every run of dashes one line again (the module's **Dashes**), where its first fragment
    was."""
    ends = _ends(lines, arcs, curves)

    def gap_to(one: dict[str, Any], other: dict[str, Any]) -> float | None:
        """The gap from ``one``'s end to ``other``'s start where ``other`` goes on as ``one``, straight: 0 where
        they touch and nothing else ends there. None where it does not go on."""
        if one["dashed"] or other["dashed"] or one["width"] != other["width"]:
            return None
        back, here, there, far = tuple(one["start"]), tuple(one["end"]), tuple(other["start"]), tuple(other["end"])
        gap = math.dist(here, there)
        if (gap > DASH_GAP or max(_off_line(here, back, far), _off_line(there, back, far)) > ON_LINE
                or abs(math.dist(back, here) + gap + math.dist(there, far) - math.dist(back, far)) > ON_LINE):
            return None
        shared = len(ends.near(here, ON_LINE / 2))
        if gap <= ON_LINE / 2:
            return 0.0 if shared == 2 else None
        return gap if shared == 1 and len(ends.near(there, ON_LINE / 2)) == 1 else None

    joined: list[dict[str, Any]] = []
    run: list[dict[str, Any]] = []
    gaps: list[float] = []

    def close() -> None:
        """The run, each fragment going on as the one before, as the dashed lines it holds and the fragments
        that are none."""
        if not run:
            return
        dashes = [[0, 0]]  # each dash: its first and its last fragment
        between: list[float] = []
        for place, gap in enumerate(gaps):
            if gap:
                between.append(gap)
                dashes.append([place + 1, place + 1])
            else:
                dashes[-1][1] = place + 1
        lengths = [math.dist(tuple(run[first]["start"]), tuple(run[last]["end"])) for first, last in dashes]
        first = 0
        while first < len(dashes):
            last = first
            while (last < len(between) and between[last] <= 2 * max(lengths[last], lengths[last + 1])
                   and max(lengths[last], lengths[last + 1]) <= DASH_LONG * between[last]):
                last += 1
            fragments = run[dashes[first][0]:dashes[last][1] + 1]
            start, end = tuple(fragments[0]["start"]), tuple(fragments[-1]["end"])
            if last - first >= 2 and all(_off_line(tuple(fragment[side]), start, end) <= ON_LINE
                                         for fragment in fragments for side in ("start", "end")):
                joined.append({"start": list(start), "end": list(end), "width": run[0]["width"], "dashed": True,
                               "dashes": last - first + 1})
            else:
                for one, other in dashes[first:last + 1]:  # touching fragments on one line are that line, once
                    touching = run[one:other + 1]
                    start, end = tuple(touching[0]["start"]), tuple(touching[-1]["end"])
                    if other > one and _one_line([start, *(tuple(fragment["end"]) for fragment in touching)]):
                        joined.append({**touching[0], "end": list(end)})
                    else:
                        joined.extend(touching)
            first = last + 1
        run.clear()
        gaps.clear()

    for line in lines:
        gap = gap_to(run[-1], line) if run else None
        if gap is None:
            close()
        else:
            gaps.append(gap)
        run.append(line)
    close()
    return joined


@dataclass(frozen=True)
class _Arrow:
    tip: Point
    axis: Point  # a unit vector, from the middle of its base to its tip
    length: float  # from the middle of its base to its tip


def _head(tip: Point, one: Point, other: Point, narrowest: float = 0.0) -> _Arrow | None:
    """The arrowhead whose two long sides run from ``tip`` to ``one`` and to ``other``: of one length, neither
    shorter than ``ARROW_SHORT`` nor longer than ``ARROW_SIDE``, meeting at a sharp tip."""
    a, b = math.dist(tip, one), math.dist(tip, other)
    if max(a, b) > ARROW_SIDE or min(a, b) < ARROW_SHORT or abs(a - b) > 0.15 * max(a, b):
        return None
    cosine = ((one[0] - tip[0]) * (other[0] - tip[0]) + (one[1] - tip[1]) * (other[1] - tip[1])) / (a * b)
    if not narrowest <= math.degrees(math.acos(max(-1.0, min(1.0, cosine)))) <= ARROW_ANGLE:
        return None
    middle = ((one[0] + other[0]) / 2, (one[1] + other[1]) / 2)
    length = math.dist(tip, middle)
    return _Arrow(tip, ((tip[0] - middle[0]) / length, (tip[1] - middle[1]) / length), length)


def _arrow(path: Path) -> _Arrow | None:
    """A filled triangle that is an arrowhead: two long sides of one length meeting at a sharp tip, neither
    shorter than ``ARROW_SHORT`` (the filled triangle that marks a point is a tenth of that)."""
    if not path.fill or any(segment[0] != "l" for segment in path.segments):
        return None
    corners: list[Point] = []
    for point in (path.start, *(segment[1] for segment in path.segments)):
        if all(math.dist(point, corner) > 1e-4 for corner in corners):
            corners.append(point)
    if len(corners) != 3:
        return None

    def cosine(index: int) -> float:
        tip, one, other = corners[index], corners[(index + 1) % 3], corners[(index + 2) % 3]
        return (((one[0] - tip[0]) * (other[0] - tip[0]) + (one[1] - tip[1]) * (other[1] - tip[1]))
                / (math.dist(tip, one) * math.dist(tip, other)))

    index = max(range(3), key=cosine)  # its sharpest corner is its tip
    return _head(corners[index], corners[(index + 1) % 3], corners[(index + 2) % 3])


def _stroked_arrows(lines: list[dict[str, Any]], filled: list[_Arrow]) -> list[_Arrow]:
    """The arrowheads drawn as their two sides and not filled (a program may fill one with strokes): two stroked
    lines of one width and one length from one point, ``ARROW_NARROW`` to ``ARROW_ANGLE`` apart. One that a
    filled arrowhead already is (a triangle filled and stroked) is not said twice, nor is one whose sides are
    drawn more than once."""
    sides: list[tuple[Point, Point, float]] = []  # a tip, the side's other end, its width
    cells: dict[tuple[int, int], list[int]] = {}
    for line in lines:
        start, end = tuple(line["start"]), tuple(line["end"])
        if line["dashed"] or not ARROW_SHORT <= math.dist(start, end) <= ARROW_SIDE:
            continue
        for tip, far in ((start, end), (end, start)):
            cells.setdefault((math.floor(tip[0] / ON_LINE), math.floor(tip[1] / ON_LINE)), []).append(len(sides))
            sides.append((tip, far, line["width"]))
    arrows: list[_Arrow] = []
    for index, (tip, far, width) in enumerate(sides):
        x, y = math.floor(tip[0] / ON_LINE), math.floor(tip[1] / ON_LINE)
        for other in (other for dx in (-1, 0, 1) for dy in (-1, 0, 1) for other in cells.get((x + dx, y + dy), ())):
            if other <= index or sides[other][2] != width or math.dist(tip, sides[other][0]) > ON_LINE:
                continue
            arrow = _head(tip, far, sides[other][1], ARROW_NARROW)
            if arrow is not None and not any(
                    math.dist(arrow.tip, known.tip) <= ON_LINE
                    and arrow.axis[0] * known.axis[0] + arrow.axis[1] * known.axis[1] > 0.995
                    for known in (*filled, *arrows)):
                arrows.append(arrow)
    return arrows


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
_REST = re.compile(rf"^(?:\s*±\s*{_NUMBER}|(?:\s*\+|\s+[\-−])\s*{_NUMBER}(?:\s*/?\s*[+\-−]\s*{_NUMBER})?"
                   rf"|\s*[A-Za-z]{{1,2}}\d{{1,2}})?\s*$")
_KINDS = {"R": "radius", "SR": "radius", "M": "thread"}


def _value(text: str) -> dict[str, Any] | None:
    """A text that reads as a dimension's value: its number, what it measures, and how many times. A count
    stands before a diameter, a radius or a thread (``4x Ø6.6``, ``4x M8``): two numbers about an x are a chamfer
    (``2x45°``) or a size (``10 x 20``), and no one value. A number a hyphen follows at once is a date or a part
    number (``2024-05-01``), not a value with its limit."""
    inner = text.strip()
    if inner.startswith("(") and inner.endswith(")"):
        inner = inner[1:-1].strip()
    found = _VALUE.match(inner)
    if found is None or not _REST.match(found["rest"]):
        return None
    prefix = found["prefix"] or ""
    if found["count"] and not prefix:
        return None
    kind = "angle" if found["degree"] else _KINDS.get(prefix, "diameter" if prefix else "linear")
    read: dict[str, Any] = {"value": float(found["value"].replace(",", ".")), "kind": kind}
    if found["count"]:
        read["count"] = int(found["count"])
    return read


def _pairs(arrows: list[_Arrow]) -> list[tuple[_Arrow, _Arrow, float]]:
    """Every two arrowheads that may end one dimension line: pointing opposite ways, and at least one of them along
    the line between their tips. The other may be a few degrees off it (an arrowhead's sides are drawn to the
    page's rounding), and which of the two comes first says nothing."""
    pairs = []
    for index, one in enumerate(arrows):
        for other in arrows[index + 1:]:
            if one.axis[0] * other.axis[0] + one.axis[1] * other.axis[1] > -0.995:
                continue
            length = math.dist(one.tip, other.tip)
            if length < 1e-3:
                continue
            dx, dy = (other.tip[0] - one.tip[0]) / length, (other.tip[1] - one.tip[1]) / length
            if min(abs(arrow.axis[0] * dy - arrow.axis[1] * dx) for arrow in (one, other)) < 0.05:
                pairs.append((one, other, length))
    return pairs


def _spans(arrows: list[_Arrow], pairs: list[tuple[_Arrow, _Arrow, float]], lines: list[dict[str, Any]]
           ) -> list[tuple[Point, Point, float]]:
    """The arrowhead pairs that are a dimension by the vectors alone: the two point apart, no other arrowhead's
    tip lies between them, and one stroked line runs on their line from one head to the other."""
    apart = [(one, other, length) for one, other, length in pairs
             if one.length + other.length < length
             and one.axis[0] * (other.tip[0] - one.tip[0]) + one.axis[1] * (other.tip[1] - one.tip[1]) <= 0]
    if not apart:
        return []
    # A line from head to head passes the middle of what lies between the heads: OFF_SPAN beside it at most, and
    # ON_LINE short of it where the heads all but touch.
    middles = []
    for one, other, length in apart:
        part = (one.length + length - other.length) / 2 / length
        middles.append((one.tip[0] + part * (other.tip[0] - one.tip[0]),
                        one.tip[1] + part * (other.tip[1] - one.tip[1])))
    grid = _LineGrid([(tuple(line["start"]), tuple(line["end"])) for line in lines], middles, LINE_CELL,
                     OFF_SPAN + ON_LINE)
    spans: list[tuple[Point, Point, float]] = []
    for (one, other, length), middle in zip(apart, middles):
        dx, dy = (other.tip[0] - one.tip[0]) / length, (other.tip[1] - one.tip[1]) / length

        def along(point: Point) -> float:
            return (point[0] - one.tip[0]) * dx + (point[1] - one.tip[1]) * dy

        def joins(start: Point, end: Point) -> bool:
            low, high = sorted((along(start), along(end)))
            return (low <= one.length + ON_LINE and high >= length - other.length - ON_LINE
                    and max(_off_line(start, one.tip, other.tip), _off_line(end, one.tip, other.tip)) <= OFF_SPAN)

        if not any(joins(*line) for line in grid.near(middle)):
            continue
        if any(1e-3 < along(arrow.tip) < length - 1e-3 and _off_line(arrow.tip, one.tip, other.tip) <= OFF_SPAN
               for arrow in arrows):
            continue
        if not any(math.dist(one.tip, ends[0]) <= ON_LINE and math.dist(other.tip, ends[1]) <= ON_LINE
                   for start, end, _length in spans for ends in ((start, end), (end, start))):
            spans.append((one.tip, other.tip, length))  # two heads at one point are one end
    return spans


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
    page mm), only what lies wholly inside it: a text where it starts, an arc where its whole circle does, a
    dimension with no value where both points it measures between do. ``fills`` counts the whole page."""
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
    lines = _join_dashes(lines, arcs, curves)
    arrows += _stroked_arrows(lines, arrows)
    facing = _pairs(arrows)
    spans = _spans(arrows, facing, lines)
    if region is not None:
        lines = [line for line in lines if _inside(line["start"], region) and _inside(line["end"], region)]
        circles = [circle for circle in circles if _round_inside(circle["center"], circle["diameter"] / 2, region)]
        arcs = [arc for arc in arcs if _round_inside(arc["center"], arc["radius"], region)]
        curves = [curve for curve in curves if all(_inside(point, region) for point in curve["points"])]
        texts = [text for text in texts if _inside(text["at"], region)]
        spans = [span for span in spans if _inside(_point(span[0]), region) and _inside(_point(span[1]), region)]
    pairs = [(one.tip, other.tip, length) for one, other, length in facing]
    dims: list[dict[str, Any]] = []
    for string in texts:
        read = _value(string["text"])
        if read is None:
            continue
        found = _between(string, pairs)
        dims.append({"text": string["text"], **read, "at": string["at"],
                     "between": [_point(found[0]), _point(found[1])] if found else None,
                     "measured": _round(found[2]) if found else None})
    named = [dim["between"] for dim in dims if dim["between"]]
    for start, end, length in spans:  # a dimension no value names: what it measures is still said
        between = [_point(start), _point(end)]
        if between not in named and between[::-1] not in named:
            dims.append({"text": None, "value": None, "kind": None, "at": None, "between": between,
                         "measured": _round(length)})
    counted = Counter(entity["width"] for group in (lines, circles, arcs, curves) for entity in group)
    weights = [{"width": width, "count": count} for width, count in sorted(counted.items(), key=lambda item: -item[1])]
    return {"lines": lines, "circles": circles, "arcs": arcs, "curves": curves, "texts": texts, "dims": dims,
            "weights": weights, "fills": fills}
