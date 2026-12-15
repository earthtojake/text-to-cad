/**
 * Bus names as KiCad reads them (the engine's `schematic.is_bus_name`, `bus_members`, `_slots`): a vector
 * `D[0..7]` and a group `USB{DP DM}`, and the nets each holds.
 *
 * Python's patterns, spelt out: `\s` is Python's whitespace, `\d` any script's decimal digit, and `$` also
 * matches before a newline that ends the text. A vector's indices are read as Python's ints (no bound).
 *
 * Pure: no DOM, no Node.
 */
import { DIGIT, SPACE, asciiDigits, splitWords } from "../builtins.js";

const VECTOR = new RegExp(`^([^\\[\\]{}${SPACE}]*)\\[(-?[${DIGIT}]+)\\.\\.(-?[${DIGIT}]+)\\]([^\\[\\]{}${SPACE}]*)(?=\\n?$)`, "u");
const GROUP = new RegExp(`^([^{}${SPACE}]*)\\{([^{}]*)\\}(?=\\n?$)`, "u");

/** Whether a label's text names a bus: a vector `D[0..7]` or a group `{SDA SCL}`. */
export function isBusName(text) {
  text = String(text);
  return VECTOR.test(text) || GROUP.test(text);
}

// A vector's indices, start to end inclusive, as Python's `range(start, end + step, step)`.
function indices(start, end) {
  const first = BigInt(asciiDigits(start));
  const last = BigInt(asciiDigits(end));
  const step = last >= first ? 1n : -1n;
  const out = [];
  for (let index = first; step > 0n ? index <= last : index >= last; index += step) out.push(String(index));
  return out;
}

/**
 * The nets a bus name holds, as KiCad names them: `D[0..3]` is `D0`..`D3`, `USB{DP DM}` is `USB.DP`, `USB.DM`,
 * `{SDA SCL}` is `SDA`, `SCL`; a group's vector members expand. A net name is its own one member.
 */
export function busMembers(text) {
  text = String(text);
  const vector = VECTOR.exec(text);
  if (vector) return indices(vector[2], vector[3]).map((index) => `${vector[1]}${index}${vector[4]}`);
  const group = GROUP.exec(text);
  if (group) {
    const prefix = group[1] ? `${group[1]}.` : "";
    const members = [];
    for (const member of splitWords(group[2].replaceAll(",", " "))) {
      for (const name of busMembers(member)) members.push(prefix + name);
    }
    return members;
  }
  return [text];
}

/**
 * A bus name's members with the slot each is matched by on a bus (`[slot, member]`, a slot `["v", index]` or
 * `["g", name]`): a vector's by its index (`D3` of `D[0..7]` meets `Q3` of `Q[0..7]`), a group's by its member's
 * own name.
 */
export function slots(text) {
  text = String(text);
  const vector = VECTOR.exec(text);
  if (vector) return indices(vector[2], vector[3]).map((index) => [["v", index], `${vector[1]}${index}${vector[4]}`]);
  const group = GROUP.exec(text);
  if (group) {
    const prefix = group[1] ? `${group[1]}.` : "";
    const out = [];
    for (const member of splitWords(group[2].replaceAll(",", " "))) {
      for (const name of busMembers(member)) out.push([["g", name], prefix + name]);
    }
    return out;
  }
  return [[["g", text], text]];
}
