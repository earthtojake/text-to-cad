/**
 * What Python's built-ins and `math` answer where JavaScript's namesakes answer otherwise: the
 * arithmetic, text and ordering the engine's KiCad reader (`cad.engine.formats.kicad`) is written in,
 * so the port of it here gives the same numbers, bit for bit, and the same order.
 *
 * - `round` (`roundHalfEven`, `pyRound`): half to even on the double's exact value, not `Math.round`'s
 *   half up nor `toFixed`'s half away from zero.
 * - `%` and `//` (`pyMod`, `pyFloorDiv`): the sign of the divisor, not of the dividend; a float's floor quotient
 *   as CPython snaps it.
 * - `sum` of floats (`pySum`): CPython 3.12's compensated (Neumaier) sum, not a plain loop.
 * - `math.hypot` and `math.dist` (`hypot`, `dist`): CPython's own algorithm, which is not V8's.
 * - `x ** n` for a small whole `n` (`powInt`): the C library's `pow`, which glibc rounds correctly and
 *   V8 does not always.
 * - `repr(float)` (`floatRepr`): `1.0`, `1e-05`, `1e+16`, where `String` writes `1`, `0.00001`; `f"{x:.4g}"`
 *   (`formatG`), where `toPrecision` takes a tie up and keeps trailing zeros.
 * - `str.strip`, `str.split()`, `\s` (`strip`, `splitWords`, `SPACE`): Python's whitespace, which is not
 *   JavaScript's `\s`.
 * - `\d`, `int()` of Unicode digits (`DIGIT`, `digitValue`): Python's decimal digits (Unicode 15.1).
 * - `<` between strings and tuples (`compareText`, `pyCompare`): code points, not UTF-16 units.
 * - `if x:`, `x or y` (`truthy`): an empty list, dict or string is false, as are 0 and None.
 *
 * Pure: no DOM, no Node.
 */

// --- rounding -------------------------------------------------------------------------------------

/** Python's `round(x)`: the nearest whole number, a half to the even one; never -0. */
export function roundHalfEven(x) {
  if (!Number.isFinite(x)) throw new RangeError(`cannot round ${x} to a whole number`);
  const floor = Math.floor(x);
  const rest = x - floor; // exact: x and its floor share their binary point
  let out = floor;
  if (rest > 0.5 || (rest === 0.5 && floor % 2 !== 0)) out = floor + 1;
  return out === 0 ? 0 : out;
}

/**
 * Python's `round(x, digits)` of a float, `digits` >= 0: the double nearest the decimal nearest `x`'s
 * exact value, a tie to the even last digit; -0 stays -0, as Python's does.
 */
export function pyRound(x, digits) {
  if (!Number.isInteger(digits) || digits < 0 || digits > 20) throw new RangeError(`pyRound takes 0 to 20 digits, not ${digits}`);
  if (!Number.isFinite(x) || x === 0 || Math.abs(x) >= 1e21) return x;
  // A tie is a double exactly halfway between two decimals of `digits` places: x * 2^(digits+1) odd.
  const scaled = x * 2 ** (digits + 1); // exact: a power of two
  if (Number.isInteger(scaled) && scaled % 2 !== 0) {
    // x * 10^digits = scaled * 5^digits / 2 exactly; take the even of the two whole numbers about it.
    const twice = BigInt(scaled) * 5n ** BigInt(digits); // odd
    const below = (twice - 1n) / 2n;
    const n = below % 2n === 0n ? below : below + 1n;
    if (n === 0n) return x < 0 ? -0 : 0;
    return Number(decimal(n, digits));
  }
  // Not a tie: the nearest decimal is the one toFixed writes (it rounds the exact value).
  return Number(x.toFixed(digits));
}

function decimal(n, digits) {
  const negative = n < 0n;
  let text = (negative ? -n : n).toString().padStart(digits + 1, "0");
  if (digits) text = `${text.slice(0, -digits)}.${text.slice(-digits)}`;
  return negative ? `-${text}` : text;
}

/** Python's `a % b`: the remainder with the sign of `b` (`math.fmod`, JavaScript's `%`, takes `a`'s). */
export function pyMod(a, b) {
  let mod = a % b;
  if (mod) {
    if ((b < 0) !== (mod < 0)) mod += b;
  } else {
    mod = b < 0 ? -0 : 0;
  }
  return mod;
}

/** Python's `a // b` of floats: CPython's floor quotient (fmod, then the quotient snapped to a whole number). */
export function pyFloorDiv(a, b) {
  let mod = a % b;
  let div = (a - mod) / b;
  if (mod) {
    if ((b < 0) !== (mod < 0)) {
      mod += b;
      div -= 1;
    }
  }
  if (div) {
    let floor = Math.floor(div);
    if (div - floor > 0.5) floor += 1;
    return floor;
  }
  return (a / b < 0 || Object.is(a / b, -0)) ? -0 : 0; // a zero with the sign of the true quotient
}

// --- sums and lengths -----------------------------------------------------------------------------

/**
 * Python's `sum(values)` of floats (CPython 3.12 and later): Neumaier's compensated sum from 0.
 * Python 3.11, the packages' floor, adds plainly; the two can differ in the last bit.
 */
export function pySum(values) {
  let total = 0;
  let compensation = 0;
  let any = false;
  for (const x of values) {
    any = true;
    const t = total + x;
    if (Math.abs(total) >= Math.abs(x)) compensation += (total - t) + x;
    else compensation += (x - t) + total;
    total = t;
  }
  if (!any) return 0;
  if (compensation && Number.isFinite(compensation)) total += compensation;
  return total;
}

const view = new DataView(new ArrayBuffer(8));

// C's frexp exponent of a finite, non-zero x: x = m * 2^e with 0.5 <= |m| < 1.
function frexpExponent(x) {
  view.setFloat64(0, x);
  const biased = (view.getUint16(0) >> 4) & 0x7ff;
  if (biased === 0) return frexpExponent(x * 2 ** 64) - 64; // subnormal: scaled exactly into the normals
  return biased - 1022;
}

// 2^n exactly, for -1074 <= n <= 1023.
function powerOfTwo(n) {
  if (n < -1022) return powerOfTwo(-1022) / powerOfTwo(-1022 - n); // a subnormal, exact
  view.setUint32(0, (n + 1023) << 20);
  view.setUint32(4, 0);
  return view.getFloat64(0);
}

const SPLIT = 134217729; // 2^27 + 1: Veltkamp's splitter

// x * y as an unevaluated sum hi + lo, exactly (Dekker's product: what CPython's dl_mul does with fma).
function twoProduct(x, y) {
  const hi = x * y;
  const cx = SPLIT * x;
  const xh = cx - (cx - x);
  const xl = x - xh;
  const cy = SPLIT * y;
  const yh = cy - (cy - y);
  const yl = y - yh;
  const lo = ((xh * yh - hi) + xh * yl + xl * yh) + xl * yl;
  return [hi, lo];
}

// CPython's vector_norm (Modules/mathmodule.c): the length of `values` (each >= 0, `max` the largest).
function vectorNorm(values, max) {
  if (max === Infinity) return max;
  if (values.some(Number.isNaN)) return NaN;
  if (max === 0 || values.length <= 1) return max;
  const maxE = frexpExponent(max);
  if (maxE < -1023) {
    const min = 2.2250738585072014e-308; // DBL_MIN
    return min * vectorNorm(values.map((value) => value / min), max / min);
  }
  const scale = powerOfTwo(-maxE);
  let csum = 1;
  let frac1 = 0;
  let frac2 = 0;
  for (const value of values) {
    const x = value * scale;
    const [hi, lo] = twoProduct(x, x);
    const sum = csum + hi;
    frac2 += (csum - sum) + hi;
    csum = sum;
    frac1 += lo;
  }
  let h = Math.sqrt(csum - 1 + (frac1 + frac2));
  const [hi, lo] = twoProduct(-h, h);
  const sum = csum + hi;
  frac2 += (csum - sum) + hi;
  csum = sum;
  frac1 += lo;
  const x = csum - 1 + (frac1 + frac2);
  h += x / (2 * h);
  return h / scale;
}

/** Python's `math.hypot(...coordinates)`: CPython's own, correctly rounded nearly always. */
export function hypot(...coordinates) {
  if (coordinates.length === 2) return hypot2(coordinates[0], coordinates[1]);
  let max = 0;
  const values = coordinates.map((value) => {
    const x = Math.abs(value);
    if (x > max) max = x;
    return x;
  });
  return vectorNorm(values, max);
}

// vectorNorm of two values, unrolled: the readers' hot path (every distance between two points).
function hypot2(a, b) {
  const x0 = Math.abs(a);
  const x1 = Math.abs(b);
  let max = 0;
  if (x0 > max) max = x0;
  if (x1 > max) max = x1;
  if (max === Infinity) return max;
  if (Number.isNaN(x0) || Number.isNaN(x1)) return NaN;
  if (max === 0) return max;
  if (max < 2 ** -1000) return vectorNorm([x0, x1], max);
  const scale = powerOfTwo(-frexpExponent(max));
  let csum = 1;
  let frac1 = 0;
  let frac2 = 0;
  for (const value of [x0, x1]) {
    const x = value * scale;
    const [hi, lo] = twoProduct(x, x);
    const sum = csum + hi;
    frac2 += (csum - sum) + hi;
    csum = sum;
    frac1 += lo;
  }
  let h = Math.sqrt(csum - 1 + (frac1 + frac2));
  const [hi, lo] = twoProduct(-h, h);
  const sum = csum + hi;
  frac2 += (csum - sum) + hi;
  csum = sum;
  frac1 += lo;
  h += (csum - 1 + (frac1 + frac2)) / (2 * h);
  return h / scale;
}

/** Python's `math.dist(p, q)`: the length of `p - q`, CPython's own. */
export function dist(p, q) {
  if (p.length !== q.length) throw new RangeError("both points must have the same number of dimensions");
  return hypot(...p.map((value, index) => value - q[index]));
}

/**
 * Python's `x ** n` for a float `x` and a whole `n` from 0 to 8, which is C's `pow`: the exact power rounded
 * once (a double-double product). glibc's `pow` is within 0.52 of a unit in the last place, so it agrees on
 * all but about one cube in a thousand; V8's `**` disagrees with it on about one in fourteen. Exact on both
 * sides where the power is exact (a Bezier's `t = k / 16`).
 */
export function powInt(x, n) {
  if (!Number.isInteger(n) || n < 0 || n > 8) throw new RangeError(`powInt takes a whole power from 0 to 8, not ${n}`);
  if (n === 0) return 1;
  // Far from 1 the product's error term would underflow or overflow: no length in millimetres is there.
  if (n === 1 || !(Math.abs(x) > 2 ** -100 && Math.abs(x) < 2 ** 100)) return x ** n;
  let hi = x;
  let lo = 0;
  for (let step = 1; step < n; step += 1) {
    const [p, e] = twoProduct(hi, x);
    const tail = lo * x + e;
    hi = p + tail; // the power so far, rounded once
    lo = tail - (hi - p); // and what that rounding left out, exactly
  }
  return hi;
}

// --- numbers as text ------------------------------------------------------------------------------

/** Python's `repr(x)` (and `str(x)`) of a float: the shortest text that reads back as it, Python's way. */
export function floatRepr(x) {
  if (Number.isNaN(x)) return "nan";
  if (x === Infinity) return "inf";
  if (x === -Infinity) return "-inf";
  if (x === 0) return Object.is(x, -0) ? "-0.0" : "0.0";
  const [mantissa, exponentText] = Math.abs(x).toExponential().split("e");
  const exponent = Number(exponentText);
  const digits = mantissa.replace(".", "");
  const sign = x < 0 ? "-" : "";
  const point = exponent + 1; // where the decimal point falls after the first digit's place
  if (point <= -4 || point > 16) {
    const lead = digits.length > 1 ? `${digits[0]}.${digits.slice(1)}` : digits;
    return `${sign}${lead}e${exponent < 0 ? "-" : "+"}${String(Math.abs(exponent)).padStart(2, "0")}`;
  }
  if (point <= 0) return `${sign}0.${"0".repeat(-point)}${digits}`;
  if (point >= digits.length) return `${sign}${digits}${"0".repeat(point - digits.length)}.0`;
  return `${sign}${digits.slice(0, point)}.${digits.slice(point)}`;
}

// The exact decimal value of a finite double x > 0: [digits, exponent], x = digits * 10^exponent.
function exactDecimal(x) {
  view.setFloat64(0, x);
  const high = view.getUint32(0);
  const biased = (high >>> 20) & 0x7ff;
  let mantissa = (BigInt(high & 0xfffff) << 32n) | BigInt(view.getUint32(4));
  let exponent;
  if (biased === 0) exponent = -1074;
  else {
    mantissa |= 1n << 52n;
    exponent = biased - 1075;
  }
  if (exponent >= 0) return [(mantissa << BigInt(exponent)).toString(), 0];
  return [(mantissa * 5n ** BigInt(-exponent)).toString(), exponent];
}

/**
 * Python's `format(x, f".{precision}g")` of a float (`f"{x:.4g}"`): `precision` significant digits, rounded half
 * to even on the double's exact value (`toPrecision` takes a tie up), in fixed notation for a decimal exponent
 * from -4 to `precision` - 1 and `1.235e+04` beyond, trailing zeros dropped.
 */
export function formatG(x, precision = 6) {
  if (Number.isNaN(x)) return "nan";
  if (!Number.isFinite(x)) return x > 0 ? "inf" : "-inf";
  const places = Math.max(1, precision);
  const sign = x < 0 || Object.is(x, -0) ? "-" : "";
  if (x === 0) return `${sign}0`;
  const [digits, exponent] = exactDecimal(Math.abs(x));
  let lead = digits.length - 1 + exponent; // the decimal exponent of the first digit
  let kept = digits.slice(0, places);
  const rest = digits.slice(places);
  if (rest && /[1-9]/.test(rest)) {
    const half = rest[0] > "5" || (rest[0] === "5" && /[1-9]/.test(rest.slice(1)));
    const tie = rest[0] === "5" && !/[1-9]/.test(rest.slice(1));
    if (half || (tie && Number(kept.at(-1)) % 2 === 1)) {
      kept = (BigInt(kept) + 1n).toString();
      if (kept.length > places) {
        kept = kept.slice(0, places);
        lead += 1;
      }
    }
  }
  kept = kept.padEnd(places, "0");
  let out;
  if (lead >= -4 && lead < places) {
    if (lead < 0) out = `0.${"0".repeat(-lead - 1)}${kept}`;
    else out = `${kept.slice(0, lead + 1)}.${kept.slice(lead + 1)}`;
    out = out.replace(/\.?0*$/, "");
  } else {
    const mantissa = `${kept[0]}.${kept.slice(1)}`.replace(/\.?0*$/, "");
    out = `${mantissa}e${lead < 0 ? "-" : "+"}${String(Math.abs(lead)).padStart(2, "0")}`;
  }
  return sign + out;
}

// --- text -----------------------------------------------------------------------------------------

/** Python's whitespace (`str.isspace`, `\s` in a `str` pattern), as a character class's body. */
export const SPACE = "\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const SPACES = new RegExp(`^[${SPACE}]+|[${SPACE}]+$`, "g");

/** Python's `text.strip()`, or `text.strip(chars)`. */
export function strip(text, chars = null) {
  if (chars === null) return text.replace(SPACES, "");
  const set = new Set(chars);
  let start = 0;
  let end = text.length;
  while (start < end && set.has(text[start])) start += 1;
  while (end > start && set.has(text[end - 1])) end -= 1;
  return text.slice(start, end);
}

/** Python's `text.split()` with no separator: the runs between Python's whitespace, none empty. */
export function splitWords(text) {
  const trimmed = strip(text);
  return trimmed ? trimmed.split(new RegExp(`[${SPACE}]+`)) : [];
}

/** Python's `text.isspace()`... of one character: whether `\s` matches it. */
export function isSpace(character) {
  return new RegExp(`^[${SPACE}]$`).test(character);
}

// The code point of each decimal digit zero Python's `\d` knows (its Unicode, 15.1): each starts a run of ten.
const DIGIT_ZEROS = [
  0x30, 0x660, 0x6f0, 0x7c0, 0x966, 0x9e6, 0xa66, 0xae6, 0xb66, 0xbe6, 0xc66, 0xce6, 0xd66, 0xde6, 0xe50, 0xed0,
  0xf20, 0x1040, 0x1090, 0x17e0, 0x1810, 0x1946, 0x19d0, 0x1a80, 0x1a90, 0x1b50, 0x1bb0, 0x1c40, 0x1c50, 0xa620,
  0xa8d0, 0xa900, 0xa9d0, 0xa9f0, 0xaa50, 0xabf0, 0xff10, 0x104a0, 0x10d30, 0x11066, 0x110f0, 0x11136, 0x111d0,
  0x112f0, 0x11450, 0x114d0, 0x11650, 0x116c0, 0x11730, 0x118e0, 0x11950, 0x11c50, 0x11d50, 0x11da0, 0x11f50,
  0x16a60, 0x16ac0, 0x16b50, 0x1d7ce, 0x1d7d8, 0x1d7e2, 0x1d7ec, 0x1d7f6, 0x1e140, 0x1e2f0, 0x1e4f0, 0x1e950,
  0x1fbf0,
];

const hex = (code) => `\\u{${code.toString(16)}}`;
/** Python's `\d` in a `str` pattern, as a character class's body: use it in a pattern with the `u` flag. */
export const DIGIT = DIGIT_ZEROS.map((zero) => `${hex(zero)}-${hex(zero + 9)}`).join("");

/** The value of one decimal digit (`int()` of it), or -1 for a character that is none. */
export function digitValue(character) {
  const code = character.codePointAt(0);
  for (const zero of DIGIT_ZEROS) {
    if (code >= zero && code <= zero + 9) return code - zero;
  }
  return -1;
}

/** Decimal digits of any script as ASCII ones (what `int()` and `float()` read them as). */
export function asciiDigits(text) {
  let out = "";
  for (const character of text) {
    const value = character.charCodeAt(0) < 0x80 ? -1 : digitValue(character);
    out += value < 0 ? character : String(value);
  }
  return out;
}

// --- truth --------------------------------------------------------------------------------------

/** Python's truth of a value: None (null, undefined), false, 0, "" and an empty array, object or Map are false; NaN is true. */
export function truthy(value) {
  if (value === null || value === undefined) return false;
  if (Array.isArray(value) || typeof value === "string") return value.length > 0;
  if (value instanceof Map || value instanceof Set) return value.size > 0;
  if (typeof value === "object") return Object.getPrototypeOf(value) !== Object.prototype || Object.keys(value).length > 0;
  if (typeof value === "number") return value !== 0; // NaN is true to Python
  return Boolean(value);
}

// --- order ----------------------------------------------------------------------------------------

/** Python's order of two strings: by code point (JavaScript's `<` compares UTF-16 units). -1, 0 or 1. */
export function compareText(a, b) {
  const length = Math.min(a.length, b.length);
  for (let index = 0; index < length; index += 1) {
    const x = a.charCodeAt(index);
    const y = b.charCodeAt(index);
    if (x === y) continue;
    const xs = x >= 0xd800 && x <= 0xdfff;
    const ys = y >= 0xd800 && y <= 0xdfff;
    if (xs === ys) return x < y ? -1 : 1; // both in the same plane (or both low halves of one high half)
    return xs ? 1 : -1; // a surrogate is a code point past U+FFFF: after every other
  }
  return a.length === b.length ? 0 : a.length < b.length ? -1 : 1;
}

/**
 * Python's order of two sort keys: numbers (bigints, booleans as 0 and 1) by value, strings by code point, arrays
 * (tuples) element by element; -1, 0 or 1. Anything Python cannot order (None, a number against a string)
 * throws, as Python's `<` does.
 */
export function pyCompare(a, b) {
  if (typeof a === "boolean") a = Number(a);
  if (typeof b === "boolean") b = Number(b);
  if ((typeof a === "number" || typeof a === "bigint") && (typeof b === "number" || typeof b === "bigint")) {
    return a < b ? -1 : a > b ? 1 : 0; // a bigint and a number compare exactly
  }
  if (typeof a === "string" && typeof b === "string") return compareText(a, b);
  if (Array.isArray(a) && Array.isArray(b)) {
    const length = Math.min(a.length, b.length);
    for (let index = 0; index < length; index += 1) {
      const order = pyCompare(a[index], b[index]);
      if (order) return order;
    }
    return a.length === b.length ? 0 : a.length < b.length ? -1 : 1;
  }
  throw new TypeError(`Python cannot order ${typeof a} against ${typeof b}`);
}

/**
 * Python's `min(values, key=key)`: the first of the least (where JavaScript's `Math.min` takes -0 under 0 and
 * NaN over all). Throws for no values, as Python does.
 */
export function pyMin(values, key = (value) => value) {
  return extreme(values, key, (a, b) => pyCompare(a, b) < 0, "min");
}

/** Python's `max(values, key=key)`: the first of the greatest. */
export function pyMax(values, key = (value) => value) {
  return extreme(values, key, (a, b) => pyCompare(a, b) > 0, "max");
}

function extreme(values, key, beats, name) {
  let best;
  let bestKey;
  let any = false;
  for (const value of values) {
    const k = key(value);
    if (!any || beats(k, bestKey)) {
      best = value;
      bestKey = k;
      any = true;
    }
  }
  if (!any) throw new RangeError(`${name}() of nothing`);
  return best;
}

/** Python's `sorted(items, key=key, reverse=reverse)`: stable, by `pyCompare` of the keys. */
export function sortedBy(items, key = (item) => item, { reverse = false } = {}) {
  const keyed = [...items].map((item, index) => ({ item, index, key: key(item) }));
  // Python's reverse keeps equal items in their order, as a stable sort of the reversed comparison does.
  keyed.sort((a, b) => (reverse ? pyCompare(b.key, a.key) : pyCompare(a.key, b.key)) || a.index - b.index);
  return keyed.map(({ item }) => item);
}
