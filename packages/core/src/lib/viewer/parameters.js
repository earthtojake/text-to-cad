// A model's declared parameters as a page tries them, whoever declares them: named numbers, each with its value, its
// kind (a whole number or a float), its range and step where declared, its unit, and whether the page may set it
// (`writable`, else `reason`). A page holds new values as drafts and shows the model at them; these are the rules every
// page holds them by (a value as a parameter takes it, its step, its text, the drafts that change the model, what an
// agent is told). An engine document's are read from its structure with what the live worker that holds its build says
// of each (`lib/xbf/xbfParameters.js`), the model at the drafts built by the engine for that page alone; a GSL model's
// from its field's sliders, drawn at their drafts in the page (`draftedParametersNote`). Nothing here draws or fetches.

/** Why a parameter cannot be previewed at another value, the engine's closed set (any other reads as read-only, unexplained). */
export const PARAMETER_REASONS = Object.freeze(["shared", "expression"]);
/** Why a preview was refused, the engine's closed set of `code`s. */
export const PARAMETER_REFUSALS = Object.freeze([
  "no_worker", "unknown_parameter", "not_writable", "not_a_number", "out_of_range", "script_changed", "busy", "build_failed"
]);
// A float keeps at most this many decimals (the engine's own rounding of a value).
const FLOAT_DECIMALS = 6;
const rounded = value => Number(Number(value).toFixed(FLOAT_DECIMALS));

/**
 * @typedef {object} Parameter
 * @property {string} name
 * @property {number} value  The value the model holds (the document was built with, the file says).
 * @property {"int" | "float"} kind
 * @property {number | null} min
 * @property {number | null} max
 * @property {number | null} step
 * @property {string | null} unit  `"mm"`, `"deg"` or none: how the value is read, never converted.
 * @property {boolean} writable  Whether the page may set it (an engine document's: whether a preview may).
 * @property {string | null} reason  Why it is not writable (`PARAMETER_REASONS`); null when it is.
 * @property {string | null} source  The file that declares it, by its absolute path, where the engine knows
 *   (`parameterFileLabel` is how a page shows it).
 */

/** Whether a parameter has both ends of a range: what a slider needs. */
export const parameterIsRanged = parameter => parameter.min !== null && parameter.max !== null && parameter.max > parameter.min;

/**
 * The value `parameter` takes from `value`, the one boundary every write crosses (a slider, a typed
 * number, the request): inside its range where one is declared, a whole number for an integer
 * parameter, a float of at most six decimals otherwise. Null for no number.
 * @param {Parameter} parameter @param {unknown} value @returns {number | null}
 */
export function parameterValue(parameter, value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  if (!Number.isFinite(number)) return null;
  const min = parameter.min ?? -Infinity, max = parameter.max ?? Infinity;
  if (parameter.kind === "int") {
    // The whole numbers inside the range: a bound that is no whole number is not one of them.
    const low = Math.ceil(min), high = Math.floor(max);
    return low > high ? null : Math.min(Math.max(Math.round(number), low), high) + 0;
  }
  return rounded(Math.min(Math.max(number, min), max)) + 0;
}

/** Whether two values of a parameter are the same value as the engine takes them. */
export function sameParameterValue(parameter, left, right) {
  if (left === null || left === undefined || right === null || right === undefined) return false;
  return parameter.kind === "int" ? Math.round(left) === Math.round(right) : rounded(left) === rounded(right);
}

// The decimals a number is written with ("0.25": 2), at most six.
function decimalsOf(number) {
  const text = String(number);
  const exponent = text.match(/e-(\d+)$/);
  return Math.min(FLOAT_DECIMALS, exponent ? Number(exponent[1]) + (text.split("e")[0].split(".")[1] || "").length : (text.split(".")[1] || "").length);
}

/**
 * The step a parameter's control moves by: whole numbers for an integer parameter (its declared
 * step, where that is one), the declared step for a float, else a power of ten that crosses its range
 * in a hundred to a thousand steps; none for a float with neither.
 * @param {Parameter} parameter @returns {number | null}
 */
export function parameterStep(parameter) {
  if (parameter.kind === "int") return Math.max(1, Math.round(parameter.step ?? 1));
  if (parameter.step !== null) return parameter.step;
  if (!parameterIsRanged(parameter)) return null;
  const range = parameter.max - parameter.min;
  return Number(Math.max(10 ** Math.floor(Math.log10(range / 100)), 10 ** -FLOAT_DECIMALS).toPrecision(12));
}

/** A unit as a value's text carries it: degrees as the sign, any other after a space. */
export function parameterUnitSuffix(unit) {
  const text = String(unit || "").trim();
  return !text ? "" : /^(deg|degrees?|°)$/i.test(text) ? "°" : ` ${text}`;
}

/**
 * A parameter's value as text, with its unit: a whole number for an integer parameter; a float at
 * its step's precision where it has a step (so a dragged slider's text keeps its width), else as
 * few decimals as say it, at most six.
 * @param {Parameter} parameter @param {number} value @returns {string}
 */
export function formatParameterValue(parameter, value) {
  const number = Number(value);
  const suffix = parameterUnitSuffix(parameter.unit);
  if (!Number.isFinite(number)) return `0${suffix}`;
  if (parameter.kind === "int") return `${Math.round(number)}${suffix}`;
  const step = parameterStep(parameter);
  // A value finer than the step (a declared 2.125 on a step of 0.1) is said whole, never rounded away.
  const decimals = step === null ? 0 : Math.max(decimalsOf(step), decimalsOf(rounded(number)));
  return `${step === null ? String(rounded(number)) : number.toFixed(Math.min(FLOAT_DECIMALS, decimals))}${suffix}`;
}

/**
 * The drafts that change the model: each writable parameter whose draft is another value than the document's, by
 * name, as the number the engine takes (`parameterValue`); never a value the document already holds.
 * @param {readonly Parameter[]} parameters @param {Record<string, number>} drafts
 * @returns {Record<string, number>}
 */
export function changedParameters(parameters, drafts) {
  const changed = {};
  for (const parameter of parameters) {
    if (!parameter.writable || !Object.hasOwn(drafts || {}, parameter.name)) continue;
    const value = parameterValue(parameter, drafts[parameter.name]);
    if (value === null || sameParameterValue(parameter, value, parameter.value)) continue;
    changed[parameter.name] = value;
  }
  return changed;
}

/**
 * The drafts a new version of the document leaves standing: a draft whose parameter now holds its
 * value, is gone or can no longer be previewed is dropped. The same object when none is.
 * @param {readonly Parameter[]} parameters @param {Record<string, number>} drafts
 * @returns {Record<string, number>}
 */
export function settledDrafts(parameters, drafts) {
  const byName = new Map(parameters.map(parameter => [parameter.name, parameter]));
  const kept = Object.entries(drafts || {}).filter(([name, value]) => {
    const parameter = byName.get(name);
    return Boolean(parameter?.writable) && !sameParameterValue(parameter, value, parameter.value);
  });
  return kept.length === Object.keys(drafts || {}).length ? drafts : Object.fromEntries(kept);
}

const slashed = file => String(file || "").replace(/\\/g, "/");

/**
 * A declaring file (a parameter's `source`, an absolute path) as a page shows it, short: relative to the folder of the
 * model's own script (the file of any of `parameters` not `shared`) where it is under it, else its name. Display
 * alone: what the agent is told names the file whole (`parametersPrompt`).
 * @param {string | null} source @param {readonly Parameter[]} parameters @returns {string}
 */
export function parameterFileLabel(source, parameters) {
  const file = slashed(source);
  const own = (parameters || []).find(parameter => parameter.reason !== "shared" && parameter.source)?.source;
  const folder = own ? slashed(own).replace(/[^/]*$/, "") : "";
  if (folder && file.startsWith(folder) && file.length > folder.length) return file.slice(folder.length);
  return file.split("/").pop() || "";
}

/**
 * The values a person chose in the viewer, as the prompt carries them to the agent: one line of plain text, each
 * parameter's value in the code and the one chosen, and the file that declares it by its absolute path, then what
 * the agent does with them ("Parameters chosen in the viewer: wall 2 -> 3.5 (/work/bracket.py), holes 6 -> 8
 * (/work/bracket.py); set these values in the code and run the script again"), so the line alone says what it
 * means. "" for none.
 * @param {readonly Parameter[]} parameters @param {Record<string, number>} changed  `changedParameters`'s.
 * @returns {string}
 */
export function parametersPrompt(parameters, changed) {
  const said = (parameters || []).filter(parameter => Object.hasOwn(changed || {}, parameter.name))
    .map(parameter => `${parameter.name} ${parameter.value} -> ${changed[parameter.name]}${parameter.source ? ` (${parameter.source})` : ""}`);
  return said.length ? `Parameters chosen in the viewer: ${said.join(", ")}; set these values in the code and run the script again` : "";
}

const baseName = file => String(file || "").replace(/\\/g, "/").split("/").pop() || "";

/**
 * What a page tells an agent of the values a model FILE's own parameters are drawn at and the file does not hold (a GSL
 * model's sliders, which the viewer draws at once and never saves: the agent writes them), as one line of plain text
 * for the message that carries them (Quick Edit's Params chip): each by name, the value on screen as its control shows it, and the file's
 * ("Set in the viewer's Params tab, not in model.gsl: r = 10.5 (was 8.0), teeth = 21 (was 20); write them into the
 * file if the message asks for them"). "" for none.
 * @param {readonly Parameter[]} parameters @param {Record<string, number>} changed  `changedParameters`'s.
 * @param {string} [file]  The file's path or name; its name is said.
 * @returns {string}
 */
export function draftedParametersNote(parameters, changed, file = "") {
  const said = (parameters || []).filter(parameter => Object.hasOwn(changed || {}, parameter.name))
    .map(parameter => `${parameter.name} = ${formatParameterValue(parameter, changed[parameter.name])} (was ${formatParameterValue(parameter, parameter.value)})`);
  const name = baseName(file);
  return said.length ? `Set in the viewer's Params tab, not in ${name || "the file"}: ${said.join(", ")}; write them into the file if the message asks for them` : "";
}
