// A model's declared parameters as a page reads and tries them: the `parameters` of the engine's
// structure JSON (`xbfDocument.js`), each a named number its script declares -- its value as the
// document was built, its kind (a whole number or a float), its range and step where declared, its
// unit -- with what the live worker that holds the model's build says of each (`xbfLiveParameters`: whether the
// engine can preview it at another value, `writable`, else `reason`). A document no live worker holds has none
// here: its page has no Parameters tab. A page holds
// new values as drafts and shows the model at them as they move (its document's `parameters.preview`: the
// engine builds it for that page alone and writes nothing). The drafts go to the agent in a prompt
// (`parametersPrompt`), and the agent sets them in the code; the page reads the rebuilt document as it reads
// any new version. Nothing here draws or fetches.
//
// The rules a page holds parameters by, whoever declares them, are `lib/viewer/parameters.js`'s, and are exported from
// here too.

export {
  PARAMETER_REASONS, PARAMETER_REFUSALS, changedParameters, formatParameterValue, parameterFileLabel, parameterIsRanged, parameterStep,
  parameterUnitSuffix, parameterValue, parametersPrompt, sameParameterValue, settledDrafts
} from "../viewer/parameters.js";

const NONE = Object.freeze([]);
const finite = value => (typeof value === "number" && Number.isFinite(value) ? value : null);

/** @typedef {import("../viewer/parameters.js").Parameter} XbfParameter */

/**
 * The parameters a structure records, in its order; none for a structure without the key (an
 * engine before parameters) or a record that is no parameter (no name, no finite value).
 * @param {{ parameters?: unknown } | null | undefined} structure
 * @returns {readonly XbfParameter[]}
 */
export function xbfParameters(structure) {
  const listed = structure?.parameters;
  if (!Array.isArray(listed) || !listed.length) return NONE;
  const seen = new Set();
  const parameters = [];
  for (const record of listed) {
    const name = typeof record?.name === "string" ? record.name : "";
    const value = finite(record?.value);
    if (!name || value === null || seen.has(name)) continue;
    seen.add(name);
    const step = finite(record.step);
    const writable = record.writable === true;
    parameters.push(Object.freeze({
      name, value, kind: record.kind === "int" ? "int" : "float",
      min: finite(record.min), max: finite(record.max), step: step !== null && step > 0 ? step : null,
      unit: typeof record.unit === "string" && record.unit.trim() ? record.unit.trim() : null,
      writable, reason: writable ? null : typeof record.reason === "string" && record.reason ? record.reason : "",
      source: typeof record.source === "string" && record.source ? record.source : null
    }));
  }
  return parameters.length ? Object.freeze(parameters) : NONE;
}

/**
 * The parameters a page shows of a document: those its structure records, each with what the live worker that holds
 * the model's build says of it (`rows`, the document's `parameters.rows`: whether a preview may set it, why not, the
 * file that declares it). None where no live worker holds it (`rows` null: a model after its worker went, an `.xbf`
 * opened as a file, a page with no engine), so there is no tab of them to show.
 * @param {{ parameters?: unknown } | null | undefined} structure
 * @param {readonly object[] | null | undefined} rows
 * @returns {readonly XbfParameter[]}
 */
export function xbfLiveParameters(structure, rows) {
  if (!Array.isArray(rows) || !Array.isArray(structure?.parameters)) return NONE;
  const said = new Map(rows.filter(row => typeof row?.name === "string").map(row => [row.name, row]));
  return xbfParameters({ parameters: structure.parameters.map((record) => {
    const row = said.get(record?.name);
    const writable = row?.writable === true;
    return { ...record, writable, reason: writable ? null : (typeof row?.reason === "string" && row.reason) || "",
      source: typeof row?.source === "string" && row.source ? row.source : null };
  }) });
}
