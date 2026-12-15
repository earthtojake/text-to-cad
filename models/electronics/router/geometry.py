"""The router's plane geometry: angles, arcs, curves and hulls, the same bits on every platform.

Taken with the router from the KiCad file reader it read boards through before, so that a board read through
KiPy samples its arcs, circles and curves exactly as before. A point is ``(x, y)`` in millimetres, KiCad's frame
(y down). The angles are this module's own (``cos_sin``, ``cos_sin_degrees``, ``atan2``), written with IEEE-754's
+ - * / and sqrt alone, which every platform rounds the same way, never the C library's sin, cos, atan2 or acos,
which differ in the last bit between glibc, Apple's libm and the MSVC runtime; lengths are CPython's
``math.hypot`` and ``math.dist``. So what the router decides from these points it decides alike on Linux, macOS
and Windows.
"""

from __future__ import annotations

import functools
import math
from collections import deque
from typing import Iterable, Sequence

XY = tuple[float, float]

#: How far a chord may stray from its arc or circle, millimetres: the router grows what it samples by this.
CHORD_TOLERANCE = 0.005
#: KiCad's outline chaining epsilon (DEFAULT_CHAINING_EPSILON_MM): pieces whose ends are this close are one outline.
CHAIN = 0.01
#: The fewest points a circle is drawn with.
CIRCLE_SEGMENTS = 24
_JOIN = 1e-4  # a point this close to another is that point, mm


# --- angles: IEEE arithmetic alone ------------------------------------------------------
#
# The C library's sin, cos, atan2 and acos are not correctly rounded, and glibc, Apple's libm and the MSVC
# runtime round some arguments differently in the last bit. These are written with + - * / and sqrt, which
# IEEE-754 rounds correctly (so alike everywhere), and Python's round and math.fmod, which are exact. Each is
# within a unit in the last place of the true value (measured against mpmath when they were written), and within
# two of the C library's (the router's determinism test holds them to it).

# Taylor's coefficients, each the double nearest (-1)^k / n! (an int over an int: correctly rounded).
_S1, _S2, _S3, _S4, _S5, _S6, _S7, _S8, _S9 = ((-1) ** k / math.factorial(2 * k + 1) for k in range(1, 10))
_C1, _C2, _C3, _C4, _C5, _C6, _C7, _C8, _C9 = ((-1) ** k / math.factorial(2 * k) for k in range(1, 10))
# pi/2 in two parts, fdlibm's (e_rem_pio2.c: pio2_1, pio2_1t): the first 33 bits, so n * _PIO2_HI is exact for
# any |n| < 2^20, and the rest.
_PIO2_HI = float.fromhex("0x1.921fb544p+0")
_PIO2_LO = 6.07710050650619224932e-11
_TWO_OVER_PI = 2 / math.pi
_MAX_RADIANS = 2.0 ** 19 * _PIO2_HI
_DEGREE = math.pi / 180.0  # what math.radians multiplies by


def _kernel(x: float) -> XY:
    """cos and sin of ``x``, |x| <= pi/4 (a little over is as good): the Taylor series to x^19, whose next term
    is below 1e-19 there."""
    z = x * x
    s = _S1 + z * (_S2 + z * (_S3 + z * (_S4 + z * (_S5 + z * (_S6 + z * (_S7 + z * (_S8 + z * _S9)))))))
    c = _C1 + z * (_C2 + z * (_C3 + z * (_C4 + z * (_C5 + z * (_C6 + z * (_C7 + z * (_C8 + z * _C9)))))))
    return 1.0 + z * c, x + x * (z * s)


def _quadrant(n: int, c: float, s: float) -> XY:
    """cos and sin of ``t + n * 90 degrees``, given those of ``t``; ``0.0 - v`` so a zero is never -0.0."""
    n %= 4
    if n == 0:
        return c, s
    if n == 1:
        return 0.0 - s, c
    if n == 2:
        return 0.0 - c, 0.0 - s
    return s, 0.0 - c


def cos_sin(radians: float) -> XY:
    """``(cos(radians), sin(radians))``, the same bits on every platform. Reduced by the nearest multiple of pi/2
    (fdlibm's two-part pi/2, so exact enough), |radians| under 8e5 (an angle this module makes is a few turns at
    most); a larger one is a ``ValueError``."""
    if not abs(radians) < _MAX_RADIANS:
        raise ValueError(f"cos_sin takes an angle under {_MAX_RADIANS:.0f} radians, not {radians!r}")
    n = round(radians * _TWO_OVER_PI)
    t = (radians - n * _PIO2_HI) - n * _PIO2_LO
    return _quadrant(n, *_kernel(t))


@functools.lru_cache(maxsize=4096)
def cos_sin_degrees(degrees: float) -> XY:
    """``(cos, sin)`` of an angle in degrees, the same bits on every platform; a multiple of 90 degrees exactly
    (0, 1, -1), as KiCad's own rotation gives it. Reduced exactly: ``math.fmod`` by 360, then the nearest
    multiple of 90 taken off (exact: the two are within a factor of 2 of each other, Sterbenz)."""
    if not math.isfinite(degrees):
        raise ValueError(f"cos_sin_degrees takes a finite angle, not {degrees!r}")
    turn = math.fmod(degrees, 360.0)
    n = round(turn / 90.0)
    t = turn - n * 90.0
    if t == 0.0:
        return _quadrant(n, 1.0, 0.0)
    return _quadrant(n, *_kernel(t * _DEGREE))


# fdlibm's arctangent (s_atan.c): atan(x) for x >= 0 is atan(c) + atan((x - c) / (1 + x c)) about the nearest of
# c = 1/2, 1, 3/2, infinity, then an odd polynomial of degree 23.
_ATAN_HI = (4.63647609000806093515e-01, 7.85398163397448278999e-01, 9.82793723247329054082e-01,
            1.57079632679489655800e+00)
_ATAN_LO = (2.26987774529616870924e-17, 3.06161699786838301793e-17, 1.39033110312309984516e-17,
            6.12323399573676603587e-17)
_AT = (3.33333333333329318027e-01, -1.99999999998764832476e-01, 1.42857142725034663711e-01,
       -1.11111104054623557880e-01, 9.09088713343650656196e-02, -7.69187620504482999495e-02,
       6.66107313738753120669e-02, -5.83357013379057348645e-02, 4.97687799461593236017e-02,
       -3.65315727442169155270e-02, 1.62858201153657823623e-02)
_PI_LO = 1.2246467991473531772e-16  # pi - math.pi


def _atan(x: float) -> float:
    """atan(x) for x >= 0, fdlibm's (s_atan.c)."""
    if x < 0.4375:
        if x < 2.0 ** -27:
            return x
        part = -1
    elif x < 0.6875:
        part, x = 0, (2.0 * x - 1.0) / (2.0 + x)
    elif x < 1.1875:
        part, x = 1, (x - 1.0) / (x + 1.0)
    elif x < 2.4375:
        part, x = 2, (x - 1.5) / (1.0 + 1.5 * x)
    else:
        part, x = 3, -1.0 / x
    z = x * x
    w = z * z
    s1 = z * (_AT[0] + w * (_AT[2] + w * (_AT[4] + w * (_AT[6] + w * (_AT[8] + w * _AT[10])))))
    s2 = w * (_AT[1] + w * (_AT[3] + w * (_AT[5] + w * (_AT[7] + w * _AT[9]))))
    if part < 0:
        return x - x * (s1 + s2)
    return _ATAN_HI[part] - ((x * (s1 + s2) - _ATAN_LO[part]) - x)


def atan2(y: float, x: float) -> float:
    """The angle of ``(x, y)``, in (-pi, pi], as ``math.atan2`` answers it, the same bits on every platform
    (fdlibm's e_atan2.c, finite arguments): the axes exactly (0, +-pi/2, pi)."""
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"atan2 takes finite numbers, not {y!r}, {x!r}")
    if y == 0.0:
        return y if math.copysign(1.0, x) > 0 else math.copysign(math.pi, y)
    if x == 0.0:
        return math.copysign(math.pi / 2, y)
    ratio = abs(y / x)
    if ratio > 2.0 ** 60:
        z = math.pi / 2 + 0.5 * _PI_LO
    elif x < 0 and ratio < 2.0 ** -60:
        z = 0.0
    else:
        z = _atan(ratio)
    if x > 0:
        return z if y > 0 else -z
    return math.pi - (z - _PI_LO) if y > 0 else (z - _PI_LO) - math.pi


def _acos(x: float) -> float:
    """acos(x) for 0 <= x <= 1: the angle of ``(x, sqrt(1 - x^2))``, 1 - x^2 as (1 - x)(1 + x)."""
    return atan2(math.sqrt((1.0 - x) * (1.0 + x)), x)


_ARC_STEP = math.radians(10)


def chords(radius: float, sweep: float, tolerance: float | None = None) -> int:
    """How many chords an arc of ``radius`` turning ``sweep`` radians is drawn with: one each 10 degrees at
    least, and with ``tolerance``, as many more as keep each chord within it of the arc (a 120 mm circle
    is 244 at :data:`CHORD_TOLERANCE`)."""
    steps = max(2, math.ceil(abs(sweep) / _ARC_STEP))
    if tolerance is not None and radius > tolerance:
        steps = max(steps, math.ceil(abs(sweep) / (2 * _acos(1 - tolerance / radius))))
    return steps


def rotate(x: float, y: float, degrees: float) -> XY:
    """KiCad's rotation of a point in its y-down frame: counter-clockwise on screen."""
    if not degrees:
        return x, y
    cos, sin = cos_sin_degrees(degrees)
    return x * cos + y * sin, -x * sin + y * cos


def arc_points(start: XY, mid: XY, end: XY, tolerance: float | None = None) -> list[XY]:
    """Points along the circular arc from ``start`` through ``mid`` to ``end``: one each 10 degrees, or as
    :func:`chords` keeps them within ``tolerance`` of it."""
    (ax, ay), (bx, by), (cx, cy) = start, mid, end
    determinant = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(determinant) < 1e-12:
        return [start, end]
    a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ox = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / determinant
    oy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / determinant
    radius = math.hypot(ax - ox, ay - oy)
    first = atan2(ay - oy, ax - ox)
    through = (atan2(by - oy, bx - ox) - first) % (2 * math.pi)
    sweep = (atan2(cy - oy, cx - ox) - first) % (2 * math.pi)
    if through > sweep:  # the mid point lies the other way round
        sweep -= 2 * math.pi
    steps = chords(radius, sweep, tolerance)
    points = []
    for step in range(steps):
        cos, sin = cos_sin(first + sweep * step / steps)
        points.append((ox + radius * cos, oy + radius * sin))
    return points + [end]


def bezier_points(points: Sequence[XY], segments: int = 16) -> list[XY]:
    """The cubic Bezier of four control points as ``segments`` + 1 points, both ends included."""
    if len(points) != 4:
        return list(points)
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points
    out = []
    for step in range(segments + 1):
        t = step / segments
        u = 1 - t
        out.append((
            u ** 3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3,
            u ** 3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3,
        ))
    return out


def hull(points: Iterable[XY]) -> list[XY]:
    """The convex hull, counter-clockwise (in a y-up frame), without repeated points."""
    unique = sorted(set(points))
    if len(unique) < 3:
        return unique

    def cross(o: XY, a: XY, b: XY) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[XY] = []
    for p in unique:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[XY] = []
    for p in reversed(unique):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]




def circle(center: XY, radius: float) -> list[XY]:
    """A circle as points, its chords within ``CHORD_TOLERANCE`` of it (``CIRCLE_SEGMENTS`` at least)."""
    segments = max(CIRCLE_SEGMENTS, chords(radius, 2 * math.pi, CHORD_TOLERANCE))
    return [(center[0] + radius * cos, center[1] + radius * sin)
            for cos, sin in (cos_sin(2 * math.pi * k / segments) for k in range(segments))]


def close(a: XY, b: XY, within: float = _JOIN) -> bool:
    return abs(a[0] - b[0]) <= within and abs(a[1] - b[1]) <= within


def chain(pieces: list[list[XY]]) -> list[list[XY]]:
    """Open polylines joined end to end, as KiCad chains an outline's segments: from each line's
    end, on to the piece whose end is nearest it within KiCad's chaining epsilon (``CHAIN``),
    until none is; then, if that end meets the line's start, the line is closed (a closed line
    repeats its first point), else it grows from its start the same way.

    Each piece's ends are filed in a grid of ``CHAIN`` cells, so a line's end meets only its
    neighbours: linear in the pieces, which an outline imported from a drawing has thousands
    of, in no order.
    """
    pending = [list(piece) for piece in pieces if len(piece) >= 2]
    cells: dict[tuple[int, int], list[int]] = {}

    def cell(point: XY) -> tuple[int, int]:
        return math.floor(point[0] / CHAIN), math.floor(point[1] / CHAIN)

    for index, piece in enumerate(pending):
        for end in (piece[0], piece[-1]):
            cells.setdefault(cell(end), []).append(index)
    used = [False] * len(pending)

    def nearest(point: XY) -> tuple[int, bool] | None:
        """The unused piece with an end nearest ``point`` (the first in the outline's order of
        those as near), and whether that end is its start."""
        x, y = cell(point)
        best = None
        for index in sorted({index for dx in (-1, 0, 1) for dy in (-1, 0, 1) for index in cells.get((x + dx, y + dy), ())}):
            if used[index]:
                continue
            for at_start, end in ((True, pending[index][0]), (False, pending[index][-1])):
                if close(point, end, CHAIN):
                    distance = (point[0] - end[0]) ** 2 + (point[1] - end[1]) ** 2
                    if best is None or distance < best[0]:
                        best = (distance, index, at_start)
        return None if best is None else best[1:]

    def closed(line) -> bool:
        return len(line) > 2 and close(line[0], line[-1], CHAIN)

    lines: list[list[XY]] = []
    for first, start in enumerate(pending):
        if used[first]:
            continue
        used[first] = True
        line = deque(start)
        while (found := nearest(line[-1])) is not None:
            index, at_start = found
            used[index] = True
            line.extend(pending[index][1:] if at_start else reversed(pending[index][:-1]))
        while not closed(line) and (found := nearest(line[0])) is not None:
            index, at_start = found
            used[index] = True
            line.extendleft(pending[index][1:] if at_start else reversed(pending[index][:-1]))
        joined = list(line)
        if closed(joined):
            joined[-1] = joined[0]
        lines.append(joined)
    return lines
