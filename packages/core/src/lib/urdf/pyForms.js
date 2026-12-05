// The forms a robot description's reader in the engine (Python) reads and writes numbers and names in, spelt
// here so the page's reader (`robotDescription.js`) reads a description to the same numbers and refuses it in the
// same words: `float()` of a description's text, `round(x, 12)` (correctly rounded, half to even), `repr()` of a
// name, `format(x, "g")`, `%` and `round()` to an integer as Python's floats do them, `math.hypot` (CPython's
// own, to the last bit: V8's rounds a third of vectors one place apart), and a description's XML read into
// ElementTree's shape (a tag `{namespace}name`, attributes in order, comments dropped).

const FLOAT_TEXT = /^[+-]?(?:(?:[0-9](?:_?[0-9])*)(?:\.(?:[0-9](?:_?[0-9])*)?)?|\.[0-9](?:_?[0-9])*)(?:[eE][+-]?[0-9](?:_?[0-9])*)?$/;
const SPECIAL = /^[+-]?(?:inf|infinity|nan)$/i;
// Python's white space (`str.isspace`: bidirectional class WS, B or S, or category Zs), which `split()` and `strip()`
// take; JavaScript's `\s` and `trim()` take U+FEFF besides and leave U+001C to U+001F and U+0085 out.
const PY_SPACE = '\\t\\n\\v\\f\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000';
const SPACES = new RegExp(`[${PY_SPACE}]+`, 'u');
const EDGES = new RegExp(`^[${PY_SPACE}]+|[${PY_SPACE}]+$`, 'gu');
// What `float()` takes for a space beyond ASCII's: Python's white space past U+007F (CPython makes each one ' '
// before it reads; an ASCII character stays itself, so U+001C to U+001F are no space to it).
const WIDE_SPACE = /^[\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]$/u;
const DIGIT = /^\p{Nd}$/u;

/** A decimal digit's value (Unicode `Nd`: each script's digits run 0 to 9 in order, runs of ten side by side). */
function digitValue(code) {
  let run = 0;
  while (DIGIT.test(String.fromCodePoint(code - run - 1))) run += 1;
  return run % 10;
}

/** Python's `float(text)`: a number, or null where Python raises (`0x10`, `""`, `1,5`, a leading U+FEFF). As CPython
 * reads it: each character past ASCII that is white space a space and each decimal digit of any script its digit
 * (`١.٥` is 1.5), any other refused; then ASCII white space stripped and the rest read as a float literal. */
export function pyFloat(text) {
  if (text === null || text === undefined) return null;
  let ascii = '';
  for (const char of String(text)) {
    const code = char.codePointAt(0);
    if (code < 0x80) ascii += char;
    else if (WIDE_SPACE.test(char)) ascii += ' ';
    else if (DIGIT.test(char)) ascii += String(digitValue(code));
    else return null;
  }
  const trimmed = ascii.replace(/^[ \t\n\r\v\f]+|[ \t\n\r\v\f]+$/g, '');
  if (FLOAT_TEXT.test(trimmed)) return Number(trimmed.replace(/_/g, ''));
  if (SPECIAL.test(trimmed)) {
    if (/nan/i.test(trimmed)) return Number.NaN;
    return trimmed.startsWith('-') ? -Infinity : Infinity;
  }
  return null;
}

/** Python's `str.split()`: the words of `text` between runs of Python's white space, none for blank. */
export function pySplit(text) {
  return String(text ?? '').split(SPACES).filter(word => word !== '');
}

/** Python's `str.strip()`: `text` without Python's white space at either end. */
export const pyStrip = text => String(text).replace(EDGES, '');

const view = new DataView(new ArrayBuffer(8));
const TEN_12 = 10n ** 12n;

/** Python's `round(value, 12) + 0.0`: the decimal nearest `value` at 12 places, half to even, exactly. */
export function round12(value) {
  if (!Number.isFinite(value) || value === 0) return value + 0;
  view.setFloat64(0, value);
  const high = view.getUint32(0), low = view.getUint32(4);
  const biased = (high >>> 20) & 0x7ff;
  let mantissa = (BigInt(high & 0xfffff) << 32n) | BigInt(low);
  let exponent;
  if (biased === 0) exponent = -1074;
  else { mantissa |= 1n << 52n; exponent = biased - 1075; }
  if (exponent >= 0) return value + 0;
  const numerator = mantissa * TEN_12, denominator = 1n << BigInt(-exponent);
  let quotient = numerator / denominator;
  const twice = (numerator % denominator) * 2n;
  if (twice > denominator || (twice === denominator && (quotient & 1n) === 1n)) quotient += 1n;
  const digits = quotient.toString().padStart(13, '0');
  return Number(`${high >>> 31 ? '-' : ''}${digits.slice(0, -12)}.${digits.slice(-12)}`) + 0;
}

/** Python's `round(value)` of a float: the nearest integer, half to even. */
export function pyRound(value) {
  const floor = Math.floor(value), difference = value - floor;
  if (difference > 0.5) return floor + 1;
  if (difference < 0.5) return floor;
  return floor % 2 === 0 ? floor : floor + 1;
}

/** Python's float `a % b`: the remainder with the sign of `b`. */
export function pyMod(a, b) {
  let mod = a % b;
  if (mod) {
    if ((b < 0) !== (mod < 0)) mod += b;
  } else {
    mod = b < 0 ? -0 : 0;
  }
  return mod;
}

export const degrees = value => value * (180 / Math.PI);
export const radians = value => value * (Math.PI / 180);

// CPython's `math.hypot` (`vector_norm`): scaled by a power of two, squared and summed without loss, and one
// differential correction. Dekker's product stands in for its fused multiply-add, which it equals exactly.
const SPLIT = 134217729;
function twoProduct(a, b) {
  const product = a * b;
  const as = SPLIT * a, ah = as - (as - a), al = a - ah;
  const bs = SPLIT * b, bh = bs - (bs - b), bl = b - bh;
  return [product, ((ah * bh - product) + ah * bl + al * bh) + al * bl];
}
function fastSum(a, b) {
  const sum = a + b;
  return [sum, (a - sum) + b];
}
function frexpExponent(value) {
  view.setFloat64(0, value);
  const biased = (view.getUint32(0) >>> 20) & 0x7ff;
  if (biased) return biased - 1022;
  view.setFloat64(0, value * 2 ** 64);
  return ((view.getUint32(0) >>> 20) & 0x7ff) - 1022 - 64;
}
function vectorNorm(vector, max, nan) {
  if (max === Infinity) return max;
  if (nan) return Number.NaN;
  if (max === 0 || vector.length <= 1) return max;
  const exponent = frexpExponent(max);
  if (exponent < -1023) {
    const least = 2.2250738585072014e-308;
    return least * vectorNorm(vector.map(value => value / least), max / least, nan);
  }
  const scale = 2 ** -exponent;
  let csum = 1, frac1 = 0, frac2 = 0;
  for (const value of vector) {
    const x = value * scale;
    const [high, low] = twoProduct(x, x);
    const [sum, rest] = fastSum(csum, high);
    csum = sum; frac1 += low; frac2 += rest;
  }
  let h = Math.sqrt(csum - 1 + (frac1 + frac2));
  const [high, low] = twoProduct(-h, h);
  const [sum, rest] = fastSum(csum, high);
  csum = sum; frac1 += low; frac2 += rest;
  h += (csum - 1 + (frac1 + frac2)) / (2 * h);
  return h / scale;
}

/** Python's `math.hypot(*values)`, to the last bit. */
export function pyHypot(...values) {
  let max = 0, nan = false;
  const vector = values.map((value) => {
    const magnitude = Math.abs(value);
    if (Number.isNaN(magnitude)) nan = true;
    else if (magnitude > max) max = magnitude;
    return magnitude;
  });
  return vectorNorm(vector, max, nan);
}

// What `str.isprintable()` is false of, which `repr()` escapes: categories Cc, Cf, Cs, Co, Cn, Zl, Zp and Zs, but
// the space itself.
const UNPRINTABLE = /^(?! )[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Cn}\p{Zl}\p{Zp}\p{Zs}]$/u;

/** Python's `repr()` of a string: in single quotes, or double where it holds a single quote and no double; a
 * character `str.isprintable()` is false of escaped as `\x..`, `\u....` or `\U........`. */
export function pyRepr(value) {
  if (Array.isArray(value)) return `[${value.map(pyRepr).join(', ')}]`;
  const text = String(value);
  const quote = text.includes("'") && !text.includes('"') ? '"' : "'";
  let out = quote;
  for (const char of text) {
    const code = char.codePointAt(0);
    if (char === '\\' || char === quote) out += `\\${char}`;
    else if (char === '\n') out += '\\n';
    else if (char === '\r') out += '\\r';
    else if (char === '\t') out += '\\t';
    else if (UNPRINTABLE.test(char)) {
      out += code < 0x100 ? `\\x${code.toString(16).padStart(2, '0')}`
        : code < 0x10000 ? `\\u${code.toString(16).padStart(4, '0')}` : `\\U${code.toString(16).padStart(8, '0')}`;
    } else out += char;
  }
  return out + quote;
}

/** Python's `format(value, "g")`: six significant digits, its trailing zeros dropped, an exponent where it is
 * under -4 or 6 and over. */
export function pyG(value) {
  if (Number.isNaN(value)) return 'nan';
  if (value === Infinity) return 'inf';
  if (value === -Infinity) return '-inf';
  if (value === 0) return Object.is(value, -0) ? '-0' : '0';
  const [mantissa, power] = value.toExponential(5).split('e');
  const exponent = Number(power);
  const strip = text => (text.includes('.') ? text.replace(/0+$/, '').replace(/\.$/, '') : text);
  if (exponent >= -4 && exponent < 6) return strip(value.toFixed(5 - exponent));
  return `${strip(mantissa)}e${exponent < 0 ? '-' : '+'}${String(Math.abs(exponent)).padStart(2, '0')}`;
}

/** Python's `repr()` of a float, as `json.dumps` writes one: `1.0`, `0.05000000074505806`, `5e-05`. */
export function pyFloatRepr(value) {
  if (value === 0) return Object.is(value, -0) ? '-0.0' : '0.0';
  const [digits, power] = value.toExponential().split('e');
  const exponent = Number(power);
  const negative = digits.startsWith('-');
  const figures = digits.replace('-', '').replace('.', '');
  let text;
  if (exponent < -4 || exponent >= 16) {
    text = `${figures[0]}${figures.length > 1 ? `.${figures.slice(1)}` : ''}e${exponent < 0 ? '-' : '+'}${String(Math.abs(exponent)).padStart(2, '0')}`;
  } else if (exponent < 0) {
    text = `0.${'0'.repeat(-exponent - 1)}${figures}`;
  } else if (figures.length > exponent + 1) {
    text = `${figures.slice(0, exponent + 1)}.${figures.slice(exponent + 1)}`;
  } else {
    text = `${figures}${'0'.repeat(exponent + 1 - figures.length)}.0`;
  }
  return negative ? `-${text}` : text;
}

// ---- XML, as ElementTree reads it ---------------------------------------------------------------------------

const XMLNS = 'http://www.w3.org/2000/xmlns/';

/**
 * An element as ElementTree holds one: its `tag` (`name`, or `{namespace}name`), its attributes in document order
 * (`attrib`, a Map: a namespaced one `{namespace}name`, no `xmlns` declaration), and its element children.
 * @typedef {{ tag: string, attrib: Map<string, string>, children: XmlElement[], text: string }} XmlElement
 */

function elementOf(node) {
  const tag = node.namespaceURI ? `{${node.namespaceURI}}${node.localName}` : node.localName;
  const attrib = new Map();
  for (const attribute of node.attributes) {
    if (attribute.namespaceURI === XMLNS) continue;
    attrib.set(attribute.namespaceURI ? `{${attribute.namespaceURI}}${attribute.localName}` : attribute.localName, attribute.value);
  }
  const children = [];
  for (let child = node.firstElementChild; child; child = child.nextElementSibling) children.push(elementOf(child));
  // ElementTree's `text`: the character data before the first child element.
  let text = '';
  for (let child = node.firstChild; child && child.nodeType !== 1; child = child.nextSibling) {
    if (child.nodeType === 3 || child.nodeType === 4) text += child.data;
  }
  return { tag, attrib, children, text };
}

/** `text` read as XML into ElementTree's shape, or an Error saying why it is not XML. `DOMParser`: the page's, by
 * default (a test under Node hands jsdom's). */
export function parseXml(text, DOMParserClass = globalThis.DOMParser) {
  if (typeof DOMParserClass !== 'function') throw new Error('This page cannot read XML: it has no DOMParser.');
  const document = new DOMParserClass().parseFromString(text, 'application/xml');
  const root = document.documentElement;
  const failed = !root || root.localName === 'parsererror' || document.getElementsByTagName('parsererror').length;
  if (failed) {
    const said = String((document.getElementsByTagName('parsererror')[0] || root)?.textContent || 'not well-formed').trim().split('\n')[0];
    return new Error(said);
  }
  return elementOf(root);
}

/** ElementTree's `get(name)`: the attribute's value, or undefined. */
export const attr = (element, name) => element?.attrib.get(name);
/** `element.findall(tag)`: the children whose tag is exactly `tag`. */
export const findAll = (element, tag) => (element ? element.children.filter(child => child.tag === tag) : []);
/** `element.find(tag)`: the first such child, or null. */
export const find = (element, tag) => findAll(element, tag)[0] ?? null;
/** A tag without its `{namespace}`. */
export const localName = tag => String(tag).split('}').pop();
/** The children whose tag's local name is `name` (any namespace). */
export const childrenNamed = (element, name) => (element ? element.children.filter(child => localName(child.tag) === name) : []);
export const firstNamed = (element, name) => childrenNamed(element, name)[0] ?? null;
/** `str(value or "").strip()`. */
export const stripped = value => pyStrip(String(value || ''));

const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };

/**
 * A description's root element's tag and `name`, read from its first start tag alone (as ElementTree's
 * `iterparse` gives the first element before it reads the rest): `{ tag, name }` with `tag` as ElementTree spells
 * it so far as the tag itself says (`{…}robot` where it is prefixed or the default namespace is declared on it), or
 * null where no start tag begins it.
 */
export function rootStartTag(text) {
  let rest = String(text).replace(/^﻿/, '');
  for (;;) {
    rest = rest.replace(/^\s+/, '');
    const skipped = /^(?:<\?[\s\S]*?\?>|<!--[\s\S]*?-->|<!DOCTYPE(?:[^[>]|\[[\s\S]*?\])*>)/i.exec(rest);
    if (!skipped) break;
    rest = rest.slice(skipped[0].length);
  }
  const start = /^<([A-Za-z_][\w.:-]*)((?:\s+[^\s=/>]+\s*=\s*(?:"[^"]*"|'[^']*'))*)\s*\/?>/.exec(rest);
  if (!start) return null;
  const attributes = new Map();
  for (const [, name, double, single] of start[2].matchAll(/([^\s=/>]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g)) {
    const raw = (double ?? single).replace(/[\t\n\r]/g, ' ');
    attributes.set(name, raw.replace(/&(#x[0-9a-f]+|#\d+|\w+);/gi, (whole, entity) => {
      if (entity[0] === '#') return String.fromCodePoint(entity[1] === 'x' || entity[1] === 'X' ? Number.parseInt(entity.slice(2), 16) : Number(entity.slice(1)));
      return ENTITIES[entity] ?? whole;
    }));
  }
  const [prefix, local] = start[1].includes(':') ? start[1].split(':') : [null, start[1]];
  const namespace = prefix ? attributes.get(`xmlns:${prefix}`) ?? '?' : attributes.get('xmlns') || '';
  return { tag: namespace ? `{${namespace}}${local}` : local, name: attributes.get('name') };
}
