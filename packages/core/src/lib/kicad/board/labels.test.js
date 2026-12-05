// A label's size counts a name's characters as Python's len() does (code points, not UTF-16 units); a blind via's layer
// pair. The answers are the engine's (labels.pad_labels and via_labels with the same arguments).
import assert from "node:assert/strict";
import test from "node:test";

import { padLabels, viaLabels } from "./labels.js";

test("a pad's name of four emoji is four characters long", () => {
  const labels = padLabels({ number: "1", net: "/x/\u{1f600}\u{1f600}\u{1f600}\u{1f600}", pinType: null, box: [0, 0, 2, 1], size: [2, 1], roundShape: false, custom: false });
  assert.deepEqual(labels.map(({ text, at, size, w, lod }) => ({ text, at, size, w, lod })), [
    { text: "\u{1f600}\u{1f600}\u{1f600}\u{1f600}", at: [1, 0.7857142857142858], size: [0.34, 0.306], w: 0.051, lod: 1.7913 },
    { text: "1", at: [1, 0.2647058823529411], size: [0.34, 0.306], w: 0.051, lod: 1.7913 },
  ]);
});

test("a blind via names its net and its layer pair, counted F.Cu 1 to B.Cu the last", () => {
  const labels = viaLabels({ net: "GND", at: [1, 2], width: 0.6, kind: "blind", span: ["In1.Cu", "B.Cu"], copper: ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"] });
  assert.deepEqual(labels.map(({ text, at, size, w, lod }) => ({ text, at, size, w, lod })), [
    { text: "GND", at: [1, 2.073125], size: [0.1125, 0.1125], w: 0.0112, lod: 59.7113 },
    { text: "2-4", at: [1, 1.9268750000000001], size: [0.1125, 0.1125], w: 0.0112, lod: 59.7113 },
  ]);
});
