/**
 * Points and polygons the KiCad readers share: ported from the engine's Python geometry (until 0.12), function for
 * function (camelCase), the same bits from the same numbers (`harness/geometry.parity.test.js` holds it to the
 * answers recorded from it). A point is `[x, y]` in millimetres, in whatever frame the caller works in.
 *
 * The angles are the engine's own (`cosSin`, `cosSinDegrees`, `atan2`), IEEE-754's + - * / and sqrt alone,
 * never `Math.sin`, `Math.cos` or `Math.atan2`; lengths are CPython's `math.hypot` (`builtins.hypot`). So
 * every answer here is the engine's, bit for bit, on every platform. (`format_xy`, which only the engine's
 * messages use, is not ported.)
 *
 * Pure: no DOM, no Node.
 */
import { hypot, pyMax, pyMin, pyMod, pySum, roundHalfEven, sortedBy } from "./builtins.js";

// --- angles: IEEE arithmetic alone ----------------------------------------------------------------

const factorial = (n) => (n <= 1 ? 1 : n * factorial(n - 1)); // exact to 19!, the largest needed
// Taylor's coefficients, each the double nearest (-1)^k / n!.
const S = Array.from({ length: 9 }, (_, i) => (-1) ** (i + 1) / factorial(2 * (i + 1) + 1));
const C = Array.from({ length: 9 }, (_, i) => (-1) ** (i + 1) / factorial(2 * (i + 1)));
// pi/2 in two parts, fdlibm's: the first 33 bits (0x1.921fb544p+0) and the rest.
const PIO2_HI = 0x1921fb544 / 2 ** 32;
const PIO2_LO = 6.07710050650619224932e-11;
const TWO_OVER_PI = 2 / Math.PI;
const MAX_RADIANS = 2 ** 19 * PIO2_HI;
const DEGREE = Math.PI / 180; // what math.radians multiplies by

function kernel(x) {
  const z = x * x;
  const s = S[0] + z * (S[1] + z * (S[2] + z * (S[3] + z * (S[4] + z * (S[5] + z * (S[6] + z * (S[7] + z * S[8])))))));
  const c = C[0] + z * (C[1] + z * (C[2] + z * (C[3] + z * (C[4] + z * (C[5] + z * (C[6] + z * (C[7] + z * C[8])))))));
  return [1 + z * c, x + x * (z * s)];
}

// cos and sin of t + n * 90 degrees, given those of t; `0 - v` so a zero is never -0.
function quadrant(n, c, s) {
  switch (pyMod(n, 4)) {
    case 0: return [c, s];
    case 1: return [0 - s, c];
    case 2: return [0 - c, 0 - s];
    default: return [s, 0 - c];
  }
}

/** `[cos(radians), sin(radians)]`, the same bits on every platform; |radians| under 8e5. */
export function cosSin(radians) {
  if (!(Math.abs(radians) < MAX_RADIANS)) throw new RangeError(`cosSin takes an angle under ${MAX_RADIANS.toFixed(0)} radians, not ${radians}`);
  const n = roundHalfEven(radians * TWO_OVER_PI);
  const t = (radians - n * PIO2_HI) - n * PIO2_LO;
  return quadrant(n, ...kernel(t));
}

/** `[cos, sin]` of an angle in degrees, the same bits on every platform; a multiple of 90 degrees exactly. */
export function cosSinDegrees(degrees) {
  if (!Number.isFinite(degrees)) throw new RangeError(`cosSinDegrees takes a finite angle, not ${degrees}`);
  const turn = degrees % 360; // math.fmod
  const n = roundHalfEven(turn / 90);
  const t = turn - n * 90;
  if (t === 0) return quadrant(n, 1, 0);
  return quadrant(n, ...kernel(t * DEGREE));
}

const ATAN_HI = [4.63647609000806093515e-01, 7.85398163397448278999e-01, 9.82793723247329054082e-01, 1.57079632679489655800e+00];
const ATAN_LO = [2.26987774529616870924e-17, 3.06161699786838301793e-17, 1.39033110312309984516e-17, 6.12323399573676603587e-17];
const AT = [3.33333333333329318027e-01, -1.99999999998764832476e-01, 1.42857142725034663711e-01,
  -1.11111104054623557880e-01, 9.09088713343650656196e-02, -7.69187620504482999495e-02,
  6.66107313738753120669e-02, -5.83357013379057348645e-02, 4.97687799461593236017e-02,
  -3.65315727442169155270e-02, 1.62858201153657823623e-02];
const PI_LO = 1.2246467991473531772e-16; // pi - Math.PI

// atan(x) for x >= 0, fdlibm's (s_atan.c).
function atan(x) {
  let part;
  if (x < 0.4375) {
    if (x < 2 ** -27) return x;
    part = -1;
  } else if (x < 0.6875) {
    part = 0;
    x = (2 * x - 1) / (2 + x);
  } else if (x < 1.1875) {
    part = 1;
    x = (x - 1) / (x + 1);
  } else if (x < 2.4375) {
    part = 2;
    x = (x - 1.5) / (1 + 1.5 * x);
  } else {
    part = 3;
    x = -1 / x;
  }
  const z = x * x;
  const w = z * z;
  const s1 = z * (AT[0] + w * (AT[2] + w * (AT[4] + w * (AT[6] + w * (AT[8] + w * AT[10])))));
  const s2 = w * (AT[1] + w * (AT[3] + w * (AT[5] + w * (AT[7] + w * AT[9]))));
  if (part < 0) return x - x * (s1 + s2);
  return ATAN_HI[part] - ((x * (s1 + s2) - ATAN_LO[part]) - x);
}

const positive = (x) => x > 0 || Object.is(x, 0); // math.copysign(1.0, x) > 0

/** The angle of `(x, y)`, in (-pi, pi], as `math.atan2` answers it, the same bits everywhere (fdlibm's e_atan2.c). */
export function atan2(y, x) {
  if (!(Number.isFinite(x) && Number.isFinite(y))) throw new RangeError(`atan2 takes finite numbers, not ${y}, ${x}`);
  if (y === 0) return positive(x) ? y : positive(y) ? Math.PI : -Math.PI;
  if (x === 0) return positive(y) ? Math.PI / 2 : -Math.PI / 2;
  const ratio = Math.abs(y / x);
  let z;
  if (ratio > 2 ** 60) z = Math.PI / 2 + 0.5 * PI_LO;
  else if (x < 0 && ratio < 2 ** -60) z = 0;
  else z = atan(ratio);
  if (x > 0) return y > 0 ? z : -z;
  return y > 0 ? Math.PI - (z - PI_LO) : (z - PI_LO) - Math.PI;
}

// acos(x) for 0 <= x <= 1: the angle of (x, sqrt(1 - x^2)), 1 - x^2 as (1 - x)(1 + x).
function acos(x) {
  return atan2(Math.sqrt((1 - x) * (1 + x)), x);
}

const ARC_STEP = 10 * DEGREE; // math.radians(10)
/** How far a board graphic's chord may stray from its arc or circle, millimetres. */
export const CHORD_TOLERANCE = 0.005;

/** How many chords an arc of `radius` turning `sweep` radians is drawn with: one each 10 degrees at least, and
 * with `tolerance` (null for none), as many more as keep each chord within it of the arc. */
export function chords(radius, sweep, tolerance = null) {
  let steps = Math.max(2, Math.ceil(Math.abs(sweep) / ARC_STEP));
  if (tolerance !== null && radius > tolerance) {
    steps = Math.max(steps, Math.ceil(Math.abs(sweep) / turn(tolerance, radius)));
  }
  return counted(steps, radius);
}

/**
 * The most chords one arc, circle or pen's cap is drawn with. An arc a KiCad board can hold (its coordinates are
 * nanometres in 32 bits, under 2.2 m) takes under 2,000; one past this is refused, a RangeError, where the engine
 * would spend minutes and gigabytes on it, or never finish.
 */
export const MAX_CHORDS = 2 ** 20;

// A count of chords as the engine's math.ceil gives it, which refuses infinity (OverflowError) and NaN (ValueError).
function counted(steps, radius) {
  if (!(steps <= MAX_CHORDS)) throw new RangeError(`an arc of radius ${radius} would be ${steps} chords, over ${MAX_CHORDS}: not a shape on a board`);
  return steps;
}

// The angle a chord within `tolerance` of an arc of `radius` turns: Python's float division by it refuses zero
// (ZeroDivisionError), the turn of an arc so large that 1 - tolerance / radius is 1.
function turn(tolerance, radius) {
  const angle = 2 * acos(1 - tolerance / radius);
  if (angle === 0) throw new RangeError(`float division by zero: an arc of radius ${radius} turns by nothing in ${tolerance}`);
  return angle;
}

/** KiCad's rotation of a point in its y-down frame: counter-clockwise on screen. */
export function rotate(x, y, degrees) {
  if (degrees === 0) return [x, y]; // Python's `not degrees`: NaN is true there, and cosSinDegrees refuses it
  const [cos, sin] = cosSinDegrees(degrees);
  return [x * cos + y * sin, -x * sin + y * cos];
}

/** Points along the circular arc from `start` through `mid` to `end`: one each 10 degrees, or as `chords` keeps
 * them within `tolerance` of it. */
export function arcPoints(start, mid, end, tolerance = null) {
  const [ax, ay] = start;
  const [bx, by] = mid;
  const [cx, cy] = end;
  const determinant = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by));
  if (Math.abs(determinant) < 1e-12) return [start, end];
  const a2 = ax * ax + ay * ay;
  const b2 = bx * bx + by * by;
  const c2 = cx * cx + cy * cy;
  const ox = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / determinant;
  const oy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / determinant;
  const radius = hypot(ax - ox, ay - oy);
  const first = atan2(ay - oy, ax - ox);
  const through = pyMod(atan2(by - oy, bx - ox) - first, 2 * Math.PI);
  let sweep = pyMod(atan2(cy - oy, cx - ox) - first, 2 * Math.PI);
  if (through > sweep) sweep -= 2 * Math.PI; // the mid point lies the other way round
  const steps = chords(radius, sweep, tolerance);
  const points = [];
  for (let step = 0; step < steps; step += 1) {
    const [cos, sin] = cosSin(first + sweep * step / steps);
    points.push([ox + radius * cos, oy + radius * sin]);
  }
  points.push(end);
  return points;
}

/** The cubic Bezier of four control points as `segments` + 1 points, both ends included. */
export function bezierPoints(points, segments = 16) {
  if (points.length !== 4) return [...points];
  const [[x0, y0], [x1, y1], [x2, y2], [x3, y3]] = points;
  const out = [];
  for (let step = 0; step <= segments; step += 1) {
    const t = step / segments;
    const u = 1 - t;
    out.push([
      u * u * u * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x3,
      u * u * u * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y3,
    ]);
  }
  return out;
}

/** The signed area: positive when the points run counter-clockwise (in a y-up frame). */
export function area(polygon) {
  if (!polygon.length) return 0;
  return 0.5 * pySum(polygon.map((a, index) => {
    const b = polygon[(index + 1) % polygon.length];
    return a[0] * b[1] - b[0] * a[1];
  }));
}

/** Even-odd: KiCad's fills are single outlines with their holes cut in by slits. */
export function inside(point, polygon) {
  const [x, y] = point;
  let found = false;
  const count = polygon.length;
  for (let index = 0; index < count; index += 1) {
    const [x1, y1] = polygon[index];
    const [x2, y2] = polygon[(index + 1) % count];
    if ((y1 > y) !== (y2 > y) && x < x1 + (y - y1) * (x2 - x1) / (y2 - y1)) found = !found;
  }
  return found;
}

const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);

/** The convex hull, counter-clockwise (in a y-up frame), without repeated points. */
export function hull(points) {
  const seen = new Map(); // Python's set: the first of equal points stays
  for (const point of points) {
    const key = `${point[0]},${point[1]}`;
    if (!seen.has(key)) seen.set(key, point);
  }
  const unique = sortedBy(seen.values());
  if (unique.length < 3) return unique;
  const lower = [];
  for (const p of unique) {
    while (lower.length >= 2 && cross(lower.at(-2), lower.at(-1), p) <= 0) lower.pop();
    lower.push(p);
  }
  const upper = [];
  for (const p of [...unique].reverse()) {
    while (upper.length >= 2 && cross(upper.at(-2), upper.at(-1), p) <= 0) upper.pop();
    upper.push(p);
  }
  return [...lower.slice(0, -1), ...upper.slice(0, -1)];
}

/** The corners of the box round `points`; none for no points. */
export function box(points) {
  points = [...points];
  if (!points.length) return [];
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const left = pyMin(xs);
  const top = pyMin(ys);
  const right = pyMax(xs);
  const bottom = pyMax(ys);
  return [[left, top], [right, top], [right, bottom], [left, bottom]];
}

// --- distances ------------------------------------------------------------------------------------

// Python's min(a, b) and max(a, b) of two numbers: the first unless the second is beyond it.
const lesser = (a, b) => (b < a ? b : a);
const greater = (a, b) => (b > a ? b : a);

/** How far `point` is from the segment `a`-`b`. */
export function segmentDistance(point, a, b) {
  const [px, py] = point;
  const [ax, ay] = a;
  const [bx, by] = b;
  const dx = bx - ax;
  const dy = by - ay;
  const length = dx * dx + dy * dy;
  const t = length === 0 ? 0 : greater(0, lesser(1, ((px - ax) * dx + (py - ay) * dy) / length));
  return hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/** How far `point` is from the open polyline `points`. */
export function polylineDistance(point, points) {
  if (points.length === 1) return hypot(point[0] - points[0][0], point[1] - points[0][1]);
  let best = null;
  for (let index = 0; index + 1 < points.length; index += 1) {
    const distance = segmentDistance(point, points[index], points[index + 1]);
    if (best === null || distance < best) best = distance;
  }
  if (best === null) throw new RangeError("min() of nothing"); // Python's, for no points
  return best;
}

/** 0 inside `polygon`, else the distance to its edge. */
export function polygonDistance(point, polygon) {
  if (polygon.length >= 3 && inside(point, polygon)) return 0;
  if (!polygon.length) return Infinity;
  return polylineDistance(point, [...polygon, polygon[0]]);
}

function orientation(a, b, c) {
  return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
}

// Whether the segments a-b and c-d meet (a shared point counts).
function segmentsCross(a, b, c, d) {
  const o1 = orientation(a, b, c);
  const o2 = orientation(a, b, d);
  const o3 = orientation(c, d, a);
  const o4 = orientation(c, d, b);
  if ((o1 > 0) !== (o2 > 0) && (o3 > 0) !== (o4 > 0) && o1 !== 0 && o2 !== 0 && o3 !== 0 && o4 !== 0) return true;
  // Collinear or touching: an end of one lies on the other.
  return [[a, b, c], [a, b, d], [c, d, a], [c, d, b]].some(([p, q, r]) => orientation(p, q, r) === 0
    && lesser(p[0], q[0]) <= r[0] && r[0] <= greater(p[0], q[0]) && lesser(p[1], q[1]) <= r[1] && r[1] <= greater(p[1], q[1]));
}

/** How far the segment `a`-`b` is from the segment `c`-`d`: 0 when they meet. */
export function segmentsDistance(a, b, c, d) {
  if (segmentsCross(a, b, c, d)) return 0;
  return pyMin([segmentDistance(a, c, d), segmentDistance(b, c, d), segmentDistance(c, a, b), segmentDistance(d, a, b)]);
}

function bounds(points) {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  return [pyMin(xs), pyMin(ys), pyMax(xs), pyMax(ys)];
}

// The polygon's edges whose bounding box reaches `region`: only those can meet an edge inside it.
function edgesIn(points, region) {
  const [left, top, right, bottom] = region;
  const out = [];
  points.forEach((a, index) => {
    const b = points[(index + 1) % points.length];
    if (lesser(a[0], b[0]) <= right && greater(a[0], b[0]) >= left && lesser(a[1], b[1]) <= bottom && greater(a[1], b[1]) >= top) {
      out.push([a, b]);
    }
  });
  return out;
}

// Below this many edge pairs every pair is tested; above it the second polygon's edges are bucketed.
const PAIRS_DIRECT = 4096;

/** Whether two polygons share any area or touch: a point of one inside the other, or two edges that meet. */
export function polygonsOverlap(first, second) {
  if (first.length < 3 || second.length < 3) return false;
  if (inside(first[0], second) || inside(second[0], first)) return true;
  const a = bounds(first);
  const b = bounds(second);
  const region = [greater(a[0], b[0]), greater(a[1], b[1]), lesser(a[2], b[2]), lesser(a[3], b[3])];
  if (region[0] > region[2] || region[1] > region[3]) return false;
  const mine = edgesIn(first, region);
  const theirs = edgesIn(second, region);
  if (!mine.length || !theirs.length) return false;
  if (mine.length * theirs.length <= PAIRS_DIRECT) {
    return mine.some(([p, q]) => theirs.some(([c, d]) => segmentsCross(p, q, c, d)));
  }
  const across = Math.max(1, Math.floor(Math.sqrt(theirs.length)));
  const [left, top] = region;
  const width = greater(region[2] - left, 1e-9) / across;
  const height = greater(region[3] - top, 1e-9) / across;
  const clamp = (value) => lesser(across - 1, greater(0, Math.trunc(value)));
  const cells = (p, q) => {
    const x0 = clamp((lesser(p[0], q[0]) - left) / width);
    const x1 = clamp((greater(p[0], q[0]) - left) / width);
    const y0 = clamp((lesser(p[1], q[1]) - top) / height);
    const y1 = clamp((greater(p[1], q[1]) - top) / height);
    const out = [];
    for (let x = x0; x <= x1; x += 1) for (let y = y0; y <= y1; y += 1) out.push(x * across + y);
    return out;
  };
  const grid = new Map();
  theirs.forEach(([c, d], index) => {
    for (const cell of cells(c, d)) {
      if (!grid.has(cell)) grid.set(cell, []);
      grid.get(cell).push(index);
    }
  });
  for (const [p, q] of mine) {
    const tested = new Set();
    for (const cell of cells(p, q)) {
      for (const index of grid.get(cell) ?? []) {
        if (tested.has(index)) continue;
        tested.add(index);
        const [c, d] = theirs[index];
        if (segmentsCross(p, q, c, d)) return true;
      }
    }
  }
  return false;
}

// --- union ----------------------------------------------------------------------------------------

// Points this close are one point (mm): what the union's edges are joined by.
const SNAP = 1e-6;
// How far off an edge the union looks to see which side is inside (mm).
const PROBE = 1e-5;

/**
 * What a round pen `width` wide covers along `points`, as polygons to unite (`union`): a stadium round each
 * segment, a disc for a single point; with `closed`, the segment back to the first point as well.
 */
export function penOutlines(points, width, { closed = false, tolerance = CHORD_TOLERANCE } = {}) {
  const half = width / 2;
  if (half <= 0 || !points.length) return [];
  const steps = half > tolerance ? counted(Math.max(4, Math.ceil(Math.PI / turn(tolerance, half))), half) : 4;
  const pts = [...points];
  const pairs = pts.slice(1).map((b, index) => [pts[index], b]);
  if (closed && pts.length > 2) pairs.push([pts.at(-1), pts[0]]);
  if (!pairs.length) return [disc(pts[0], half, { tolerance })];
  const out = [];
  for (const [[ax, ay], [bx, by]] of pairs) {
    const length = hypot(bx - ax, by - ay);
    if (length < SNAP) {
      out.push(disc([ax, ay], half, { tolerance }));
      continue;
    }
    const heading = atan2(by - ay, bx - ax);
    const outline = [];
    for (const [centre, start] of [[[bx, by], heading - Math.PI / 2], [[ax, ay], heading + Math.PI / 2]]) {
      for (let step = 0; step <= steps; step += 1) {
        const [cos, sin] = cosSin(start + Math.PI * step / steps);
        outline.push([centre[0] + half * cos, centre[1] + half * sin]);
      }
    }
    out.push(outline);
  }
  return out;
}

/** A circle as a polygon, its chords within `tolerance` of it (24 at least). */
export function disc(centre, radius, { tolerance = CHORD_TOLERANCE } = {}) {
  const steps = Math.max(24, chords(radius, 2 * Math.PI, tolerance));
  const out = [];
  for (let k = 0; k < steps; k += 1) {
    const [cos, sin] = cosSin(2 * Math.PI * k / steps);
    out.push([centre[0] + radius * cos, centre[1] + radius * sin]);
  }
  return out;
}

// A point's place on the snap grid, as the engine's (kx, ky) tuple: whole numbers, and their text as a key.
function snapped(point) {
  return [roundHalfEven(point[0] / SNAP), roundHalfEven(point[1] / SNAP)];
}
const keyText = (key) => `${key[0]},${key[1]}`;
const sameKey = (a, b) => a[0] === b[0] && a[1] === b[1];

// Where the segments p + t r and q + u s meet, as t on `mine` and u on `theirs`.
function cuts(p, r, q, s, mine, theirs) {
  const crossed = r[0] * s[1] - r[1] * s[0];
  const qp = [q[0] - p[0], q[1] - p[1]];
  const rr = hypot(r[0], r[1]);
  const ss = hypot(s[0], s[1]);
  if (rr < SNAP || ss < SNAP) return;
  if (Math.abs(crossed) > 1e-12 * rr * ss) {
    const t = (qp[0] * s[1] - qp[1] * s[0]) / crossed;
    const u = (qp[0] * r[1] - qp[1] * r[0]) / crossed;
    const slackT = SNAP / rr;
    const slackU = SNAP / ss;
    if (-slackT <= t && t <= 1 + slackT && -slackU <= u && u <= 1 + slackU) {
      mine.push(lesser(1, greater(0, t)));
      theirs.push(lesser(1, greater(0, u)));
    }
    return;
  }
  if (Math.abs(qp[0] * r[1] - qp[1] * r[0]) / rr > SNAP) return; // parallel, apart
  // Along each other: each end of one that lies within the other cuts it.
  for (const end of [q, [q[0] + s[0], q[1] + s[1]]]) {
    const t = ((end[0] - p[0]) * r[0] + (end[1] - p[1]) * r[1]) / (rr * rr);
    if (t > 0 && t < 1) mine.push(t);
  }
  for (const end of [p, [p[0] + r[0], p[1] + r[1]]]) {
    const u = ((end[0] - q[0]) * s[0] + (end[1] - q[1]) * s[1]) / (ss * ss);
    if (u > 0 && u < 1) theirs.push(u);
  }
}

// Python's `x or 1.0` of a number: 0 is false (NaN is true there, false in JavaScript).
const orOne = (value) => (value === 0 ? 1 : value);

/**
 * The region any of `polygons` covers, as its pieces `[outline, holes]`: each outline counter-clockwise (in a
 * y-up frame) with its holes clockwise, the largest piece first (the engine's `union`, step for step).
 */
export function union(polygons) {
  const shapes = [];
  for (const polygon of polygons) {
    const ring = [];
    for (const point of polygon) {
      if (!ring.length || !sameKey(snapped(point), snapped(ring.at(-1)))) ring.push([Number(point[0]), Number(point[1])]);
    }
    if (ring.length > 1 && sameKey(snapped(ring[0]), snapped(ring.at(-1)))) ring.pop();
    if (ring.length >= 3 && Math.abs(area(ring)) > SNAP * SNAP) shapes.push([ring, bounds(ring)]);
  }
  if (!shapes.length) return [];
  if (shapes.length === 1) {
    const [ring] = shapes[0];
    return [[area(ring) > 0 ? ring : [...ring].reverse(), []]];
  }
  const edges = [];
  for (const [ring] of shapes) ring.forEach((a, index) => edges.push([a, ring[(index + 1) % ring.length]]));
  const spans = edges.map(([a, b]) => [lesser(a[0], b[0]), lesser(a[1], b[1]), greater(a[0], b[0]), greater(a[1], b[1])]);
  const along = edges.map(() => [0, 1]);
  const order = sortedBy(edges.map((_, index) => index), (index) => spans[index][0]);
  order.forEach((i, position) => {
    const [p, pe] = edges[i];
    const [, y0, x1, y1] = spans[i];
    const r = [pe[0] - p[0], pe[1] - p[1]];
    for (let next = position + 1; next < order.length; next += 1) {
      const j = order[next];
      const other = spans[j];
      if (other[0] > x1 + SNAP) break;
      if (other[1] > y1 + SNAP || other[3] < y0 - SNAP) continue;
      const [q, qe] = edges[j];
      cuts(p, r, q, [qe[0] - q[0], qe[1] - q[1]], along[i], along[j]);
    }
  });

  // The shapes filed in a grid by their boxes: a point is tested against the few whose box holds it.
  const left = pyMin(shapes.map(([, b]) => b[0])) - PROBE;
  const top = pyMin(shapes.map(([, b]) => b[1])) - PROBE;
  const across = Math.max(1, Math.floor(Math.sqrt(shapes.length)));
  const cellW = orOne((pyMax(shapes.map(([, b]) => b[2])) + PROBE - left) / across);
  const cellH = orOne((pyMax(shapes.map(([, b]) => b[3])) + PROBE - top) / across);
  const grid = new Map();
  shapes.forEach(([, b], number) => {
    for (let gx = Math.trunc((b[0] - left) / cellW); gx <= Math.trunc((b[2] - left) / cellW); gx += 1) {
      for (let gy = Math.trunc((b[1] - top) / cellH); gy <= Math.trunc((b[3] - top) / cellH); gy += 1) {
        const cell = `${gx},${gy}`;
        if (!grid.has(cell)) grid.set(cell, []);
        grid.get(cell).push(number);
      }
    }
  });

  // Each shape's edges filed in horizontal bands: a point's winding number reads the edges of its band alone.
  const bands = shapes.map(([ring, b]) => {
    const rows = Math.max(1, Math.floor(ring.length / 4));
    const height = orOne((b[3] - b[1]) / rows);
    const filed = new Map();
    ring.forEach((p, index) => {
      const q = ring[(index + 1) % ring.length];
      for (let row = Math.trunc((lesser(p[1], q[1]) - b[1]) / height); row <= Math.trunc((greater(p[1], q[1]) - b[1]) / height); row += 1) {
        if (!filed.has(row)) filed.set(row, []);
        filed.get(row).push([p, q]);
      }
    });
    return [b[1], height, filed];
  });

  const winds = (point, number) => {
    const [, y] = point;
    const [base, height, filed] = bands[number];
    let turns = 0;
    for (const [a, b] of filed.get(Math.trunc((y - base) / height)) ?? []) {
      if (a[1] <= y) {
        if (b[1] > y && orientation(a, b, point) > 0) turns += 1;
      } else if (b[1] <= y && orientation(a, b, point) < 0) {
        turns -= 1;
      }
    }
    return turns !== 0;
  };
  const covered = (point) => {
    const [x, y] = point;
    for (const number of grid.get(`${Math.trunc((x - left) / cellW)},${Math.trunc((y - top) / cellH)}`) ?? []) {
      const b = shapes[number][1];
      if (b[0] <= x && x <= b[2] && b[1] <= y && y <= b[3] && winds(point, number)) return true;
    }
    return false;
  };

  const kept = new Map(); // key text -> [key, [next keys]]
  const keep = (from, to) => {
    const text = keyText(from);
    if (!kept.has(text)) kept.set(text, [from, []]);
    kept.get(text)[1].push(to);
  };
  const seen = new Set();
  edges.forEach(([p, pe], index) => {
    const ts = [...new Set(along[index])].sort((a, b) => a - b);
    const keys = ts.map((t) => snapped([p[0] + t * (pe[0] - p[0]), p[1] + t * (pe[1] - p[1])]));
    for (let k = 0; k + 1 < keys.length; k += 1) {
      const a = keys[k];
      const b = keys[k + 1];
      const pairText = `${keyText(a)}|${keyText(b)}`;
      if (sameKey(a, b) || seen.has(pairText) || seen.has(`${keyText(b)}|${keyText(a)}`)) continue;
      seen.add(pairText);
      const ax = a[0] * SNAP;
      const ay = a[1] * SNAP;
      const bx = b[0] * SNAP;
      const by = b[1] * SNAP;
      const length = hypot(bx - ax, by - ay);
      const nx = -(by - ay) / length * PROBE;
      const ny = (bx - ax) / length * PROBE;
      const mx = (ax + bx) / 2;
      const my = (ay + by) / 2;
      const onLeft = covered([mx + nx, my + ny]);
      const onRight = covered([mx - nx, my - ny]);
      if (onLeft && !onRight) keep(a, b);
      else if (onRight && !onLeft) keep(b, a);
    }
  });

  const pointOf = (key) => [key[0] * SNAP, key[1] * SNAP];
  const rings = [];
  while (kept.size) {
    const [startText, [start, startChoices]] = kept.entries().next().value;
    const ringKeys = [start];
    let previous = start;
    let current = startChoices.pop();
    if (!startChoices.length) kept.delete(startText);
    while (!sameKey(current, start)) {
      const entry = kept.get(keyText(current));
      const choices = entry?.[1];
      if (!choices?.length) break;
      // Where rings touch at a point, turn as far right as the edges allow: each ring stays its own.
      const heading = atan2(current[1] - previous[1], current[0] - previous[0]);
      const turn = (k) => pyMod(atan2(choices[k][1] - current[1], choices[k][0] - current[0]) - heading + Math.PI, 2 * Math.PI);
      const index = pyMin(choices.map((_, k) => k), turn);
      ringKeys.push(current);
      previous = current;
      current = choices.splice(index, 1)[0];
      if (!choices.length) kept.delete(keyText(previous));
    }
    if (sameKey(current, start) && ringKeys.length >= 3) {
      const ring = ringKeys.map(pointOf);
      // Points along a straight run are not corners.
      const simple = ring.filter((_, k) => Math.abs(orientation(ring.at(k - 1), ring[k], ring[(k + 1) % ring.length])) > SNAP * SNAP);
      if (simple.length >= 3) rings.push(simple);
    }
  }
  const outers = sortedBy(rings.filter((ring) => area(ring) > 0), (ring) => -area(ring));
  const pieces = outers.map((ring) => [ring, []]);
  for (const hole of rings.filter((ring) => area(ring) < 0)) {
    const [[ax, ay], [bx, by]] = hole;
    const length = orOne(hypot(bx - ax, by - ay));
    const probe = [(ax + bx) / 2 - (by - ay) / length * PROBE, (ay + by) / 2 + (bx - ax) / length * PROBE];
    const holders = pieces.filter((piece) => inside(probe, piece[0]));
    if (holders.length) pyMin(holders, (piece) => area(piece[0]))[1].push(hole);
  }
  return pieces;
}
