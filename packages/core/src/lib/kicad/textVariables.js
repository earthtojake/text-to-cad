/**
 * The text variables a board's or a sheet's texts name (`${TITLE}`, `${REVISION}`, a project's own): its
 * title block, its file and paper, and the project's `.kicad_pro` `text_variables`. A port of the engine's
 * `cad.engine.formats.kicad.text_variables`; a project is its text (null for none) where the engine reads the
 * file, and the answer a Map (a project may name a variable `__proto__`), in the engine's order.
 *
 * Pure: no DOM, no Node.
 */
import { floatRepr, strip, truthy } from "./builtins.js";
import { find, head, number, text } from "./sexpr.js";

const NAMES = { title: "TITLE", date: "ISSUE_DATE", rev: "REVISION", company: "COMPANY" };

/**
 * What a text's `${...}` names: the title block, the file, the paper, and the project's own text variables.
 *
 * @param {any[]} tree the parsed board or sheet
 * @param {{ fileName: string, project?: string | null }} options the file's name, and the `.kicad_pro`'s text
 * @returns {Map<string, string>}
 */
export function titleVariables(tree, { fileName, project = null }) {
  const paper = find(tree, "paper");
  const generated = find(tree, "generator_version");
  const version = generated !== null && generated.length > 1 && truthy(generated[1]) ? text(generated, 1) : "";
  const block = find(tree, "title_block") ?? [];
  const values = new Map([
    ["KICAD_VERSION", strip(`KiCad E.D.A. ${version}`)], ["FILENAME", fileName],
    ["PAPER", paper !== null && paper.length > 1 ? text(paper, 1) : "A4"],
    ["TITLE", ""], ["ISSUE_DATE", ""], ["REVISION", ""], ["COMPANY", ""],
  ]);
  for (let n = 1; n < 10; n += 1) values.set(`COMMENT${n}`, "");
  for (const entry of block.slice(1)) {
    const name = head(entry);
    if (name !== null && Object.hasOwn(NAMES, name) && entry.length > 1) {
      values.set(NAMES[name], text(entry, 1));
    } else if (name === "comment" && entry.length > 2) {
      values.set(`COMMENT${Math.trunc(number(entry[1], 0))}`, text(entry, 2));
    }
  }
  for (const [name, value] of projectVariables(project)) {
    if (!values.has(name)) values.set(name, value);
  }
  return values;
}

// The project's own text variables (`.kicad_pro`'s `text_variables`), in its order.
function projectVariables(project) {
  if (project === null || project === undefined) return [];
  let found;
  try {
    const settings = JSON.parse(project);
    if (settings === null || typeof settings !== "object" || Array.isArray(settings)) return []; // .get on a non-dict
    found = Object.hasOwn(settings, "text_variables") ? settings.text_variables : null;
  } catch {
    return [];
  }
  if (!truthy(found)) found = {};
  if (typeof found !== "object" || Array.isArray(found)) return [];
  return Object.entries(found).map(([key, value]) => [key, pyStr(value)]);
}

// Python's `str()` of a JSON value (a whole number taken for an int: JSON.parse cannot tell `1.0` from `1`).
function pyStr(value) {
  if (typeof value === "string") return value;
  if (value === null) return "None";
  if (typeof value === "boolean") return value ? "True" : "False";
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : floatRepr(value);
  return JSON.stringify(value); // a list or an object: Python's repr, which no project means
}
