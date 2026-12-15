import assert from "node:assert/strict";
import test from "node:test";
import {
  changedParameters, formatParameterValue, parameterFileLabel, parameterIsRanged, parameterStep, parameterValue, parametersPrompt, settledDrafts, xbfLiveParameters, xbfParameters
} from "./xbfParameters.js";
import { draftedParametersNote } from "../viewer/parameters.js";

// A structure's `parameters` as the engine serves them: two of the model's own, one of another module.
const structure = { parameters: [
  { name: "wall", value: 2.0, kind: "float", min: 1, max: 5, step: null, unit: "mm", writable: true, reason: null, source: "bracket.py" },
  { name: "holes", value: 6, kind: "int", min: 3, max: 12, step: null, unit: null, writable: true, reason: null, source: "bracket.py" },
  { name: "pitch", value: 30.0, kind: "float", min: null, max: null, step: null, unit: "deg", writable: false, reason: "shared", source: "lib/spec.py" },
] };
const [wall, holes, pitch] = xbfParameters(structure);

test("a structure's parameters are read as the engine records them, and a structure without them has none", () => {
  assert.deepEqual(xbfParameters(structure).map(parameter => [parameter.name, parameter.value, parameter.kind, parameter.writable, parameter.reason, parameter.source]),
    [["wall", 2, "float", true, null, "bracket.py"], ["holes", 6, "int", true, null, "bracket.py"], ["pitch", 30, "float", false, "shared", "lib/spec.py"]]);
  assert.deepEqual([parameterIsRanged(wall), parameterIsRanged(holes), parameterIsRanged(pitch)], [true, true, false]);
  for (const none of [null, {}, { parameters: [] }, { parameters: "wall" }]) assert.deepEqual(xbfParameters(none), []);
  // What is no parameter is left out: no name, no number, a name twice. Only `true` is writable.
  assert.deepEqual(xbfParameters({ parameters: [{ value: 1 }, { name: "a", value: "1" }, { name: "b", value: 1, writable: "yes" }, { name: "b", value: 2 }] }),
    [{ name: "b", value: 1, kind: "float", min: null, max: null, step: null, unit: null, writable: false, reason: "", source: null }]);
});

test("every write crosses one boundary: inside the range, a whole number for an integer, six decimals for a float", () => {
  assert.deepEqual([parameterValue(wall, 9), parameterValue(wall, -1), parameterValue(wall, 2.3000000000000003), parameterValue(wall, "2.5")], [5, 1, 2.3, 2.5]);
  assert.deepEqual([parameterValue(holes, 7.6), parameterValue(holes, 99), parameterValue(holes, 0.2)], [8, 12, 3]);
  assert.equal(parameterValue(pitch, 1 / 3), 0.333333);
  for (const none of [null, undefined, "", "wide", NaN, Infinity]) assert.equal(parameterValue(wall, none), null);
  // An integer parameter steps by whole numbers whatever it declares; a float by its step, else a hundred to a thousand steps across its range.
  assert.deepEqual([parameterStep(holes), parameterStep({ ...holes, step: 2 }), parameterStep({ ...holes, step: 0.4 })], [1, 2, 1]);
  assert.deepEqual([parameterStep(wall), parameterStep({ ...wall, step: 0.25 }), parameterStep(pitch)], [0.01, 0.25, null]);
  assert.deepEqual([parameterStep({ ...wall, min: 0, max: 90 }), parameterStep({ ...wall, min: 0, max: 1000 }), parameterStep({ ...wall, min: 0, max: 0.004 })], [0.1, 10, 0.00001]);
});

test("a value is said with its unit, an integer whole and a float at its step's precision", () => {
  assert.deepEqual([formatParameterValue(wall, 2), formatParameterValue({ ...wall, step: 0.5 }, 2.5), formatParameterValue(holes, 6), formatParameterValue(pitch, 30)],
    ["2.00 mm", "2.5 mm", "6", "30°"]);
  // A value finer than its step is never rounded away.
  assert.equal(formatParameterValue({ ...wall, step: 0.5, unit: null }, 2.125), "2.125");
});

test("what changes the model is the writable parameters whose drafts are other values than the document's", () => {
  const parameters = xbfParameters(structure);
  assert.deepEqual(changedParameters(parameters, {}), {});
  assert.deepEqual(changedParameters(parameters, { wall: 2.5, holes: 6, pitch: 45, gone: 1 }), { wall: 2.5 });
  assert.deepEqual(changedParameters(parameters, { wall: 2.0000001, holes: 7.4 }), { holes: 7 });
});

test("a new version of the document takes the drafts it now holds, and keeps the others", () => {
  const drafts = { wall: 2.5, holes: 8 };
  assert.equal(settledDrafts(xbfParameters(structure), drafts), drafts);
  const rebuilt = xbfParameters({ parameters: structure.parameters.map(parameter => (parameter.name === "wall" ? { ...parameter, value: 2.5 } : parameter)) });
  assert.deepEqual(settledDrafts(rebuilt, drafts), { holes: 8 });
  // A parameter gone from the document, or no longer writable, keeps no draft.
  const unheld = xbfParameters({ parameters: [{ ...structure.parameters[0], writable: false, reason: "shared" }] });
  assert.deepEqual(settledDrafts(unheld, drafts), {});
});

test("the values a person chose are one line of the prompt, the code's value beside each and what the agent does", () => {
  const parameters = xbfParameters({ parameters: [
    { name: "wall", value: 2, kind: "float", writable: true, source: "/work/bracket.py" },
    { name: "holes", value: 6, kind: "int", writable: true, source: "/work/lib/spec.py" },
    { name: "pitch", value: 30, kind: "float", writable: true, source: "C:\\parts\\spec.py" }] });
  assert.equal(parametersPrompt(parameters, {}), "");
  assert.equal(parametersPrompt(parameters, { wall: 3.5, holes: 8, pitch: 45 }),
    "Parameters chosen in the viewer: wall 2 -> 3.5 (/work/bracket.py), holes 6 -> 8 (/work/lib/spec.py), pitch 30 -> 45 (C:\\parts\\spec.py); set these values in the code and run the script again");
});

test("a page shows a declaring file short: under the model's own script's folder from there, else by its name", () => {
  const parameters = xbfParameters({ parameters: [
    { name: "wall", value: 2, kind: "float", writable: true, reason: null, source: "/work/src/bracket.py" },
    { name: "holes", value: 6, kind: "int", writable: false, reason: "shared", source: "/work/src/lib/spec.py" },
    { name: "pitch", value: 30, kind: "float", writable: false, reason: "shared", source: "/work/vendor/spec.py" },
    { name: "gap", value: 1, kind: "float", writable: false, reason: "shared", source: "C:\\parts\\src\\gap.py" }] });
  assert.deepEqual(parameters.map(parameter => parameterFileLabel(parameter.source, parameters)),
    ["bracket.py", "lib/spec.py", "spec.py", "gap.py"]);
  const windows = xbfParameters({ parameters: [
    { name: "wall", value: 2, kind: "float", writable: true, reason: null, source: "C:\\parts\\bracket.py" },
    { name: "holes", value: 6, kind: "int", writable: false, reason: "shared", source: "C:\\parts\\lib\\spec.py" }] });
  assert.equal(parameterFileLabel(windows[1].source, windows), "lib/spec.py");
  assert.equal(parameterFileLabel("/elsewhere/spec.py", []), "spec.py", "no script of its own: its name");
});

test("a document shows parameters only with a live worker's rows: each as the worker says it; none with no worker", () => {
  const recorded = { parameters: [{ name: "width", value: 40, kind: "float" }, { name: "holes", value: 2, kind: "int" }] };
  const rows = [{ name: "width", writable: true, reason: null, source: "bracket.py" }, { name: "holes", writable: false, reason: "expression", source: null }];
  assert.deepEqual(xbfLiveParameters(recorded, rows).map(({ name, writable, reason, source }) => [name, writable, reason, source]),
    [["width", true, null, "bracket.py"], ["holes", false, "expression", null]]);
  // No worker holds the build (no rows): no parameters at all, so no tab, whatever the file records.
  assert.deepEqual(xbfLiveParameters(recorded, null), []);
  assert.deepEqual(xbfLiveParameters(recorded, undefined), []);
  // A parameter the worker does not name is not set here.
  assert.deepEqual(xbfLiveParameters(recorded, rows.slice(0, 1)).map(({ writable }) => writable), [true, false]);
});

test("a model file's values drawn and never saved (a GSL model's sliders) are named for the agent, each with the file's", () => {
  const parameters = [
    { name: "r", value: 8, kind: "float", min: 2, max: 15, step: null, unit: null, writable: true, reason: null, source: null },
    { name: "teeth", value: 20, kind: "int", min: 6, max: 40, step: null, unit: null, writable: true, reason: null, source: null }];
  assert.equal(draftedParametersNote(parameters, {}, "/models/gear.gsl"), "");
  assert.equal(draftedParametersNote(parameters, { r: 10.5, teeth: 21 }, "/models/gear.gsl"),
    "Set in the viewer's Params tab, not in gear.gsl: r = 10.5 (was 8.0), teeth = 21 (was 20); write them into the file if the message asks for them");
  assert.match(draftedParametersNote(parameters, { teeth: 7 }), /^Set in the viewer's Params tab, not in the file: teeth = 7 \(was 20\);/);
});
