// A model's declared parameters as a page reads and edits them: the `parameters` of the engine's
// structure JSON (`xbfDocument.js`), each a named number its script declares -- its value as the
// document was built, its kind (a whole number or a float), its range and step where declared, its
// unit, and whether the engine can write it back (`writable`, else `reason`). A page holds new
// values as drafts, shows the model at them as they move (`client.previewModelParameters`: the engine
// builds it for that page alone and writes nothing), and saves the changed ones in one request
// (`client.setModelParameters`): the engine rewrites the numbers in the script and builds the model
// again, and the page reads the rebuilt document as it reads any new version. Nothing here draws or
// fetches.
//
// The rules a page holds parameters by, whoever declares them, are `lib/viewer/parameters.js`'s, and
// are exported from here too.

export {
  PARAMETER_REASONS, PARAMETER_REFUSALS, changedParameters, formatParameterValue, parameterIsRanged, parameterStep, parameterUnitSuffix,
  parameterValue, sameParameterValue, savedParametersNote, settledDrafts, unsavedParametersNote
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
