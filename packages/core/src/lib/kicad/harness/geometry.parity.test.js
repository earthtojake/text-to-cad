// The shared arithmetic answers as the engine's does, to the bit (`geometry.parity.json`, which the engine's
// test_kicad_plot_parity.py writes and holds current): Python's round, %, //, repr, sum and math.hypot, the
// geometry module's angles, arcs, distances and union, and the stroke font's placing.
import assert from "node:assert/strict";
import test from "node:test";

import { floatRepr, hypot, pyFloorDiv, pyMod, pyRound, pySum, roundHalfEven } from "../builtins.js";
import * as geometry from "../geometry.js";
import { textStrokes } from "../../plot2d/strokeFont.js";
import { harnessText } from "./fixtures.js";

const parity = JSON.parse(harnessText("geometry.parity.json"));

// Where two answers part, comparing every number as its bits (Object.is: -0 is not 0 here), or null.
function parted(actual, expected, path = "") {
  if (typeof expected === "number") return Object.is(actual, expected) ? null : `${path}: ${actual} is not ${expected}`;
  if (Array.isArray(expected)) {
    if (!Array.isArray(actual) || actual.length !== expected.length) return `${path}: ${JSON.stringify(actual)?.slice(0, 80)} is not ${JSON.stringify(expected).slice(0, 80)}`;
    for (let index = 0; index < expected.length; index += 1) {
      const found = parted(actual[index], expected[index], `${path}[${index}]`);
      if (found) return found;
    }
    return null;
  }
  return actual === expected ? null : `${path}: ${JSON.stringify(actual)} is not ${JSON.stringify(expected)}`;
}

// Each case is its inputs then its answer; `outputs` > 1 where the engine answers a tuple spread at the end.
function holds(name, answer, outputs = 1) {
  test(`${name} answers as the engine's, bit for bit`, () => {
    assert.ok(parity[name].length, name);
    parity[name].forEach((item, index) => {
      const expected = outputs === 1 ? item.at(-1) : item.slice(-outputs);
      const found = parted(answer(item), expected, `${name}[${index}]`);
      assert.equal(found, null, found ?? "");
    });
  });
}

holds("round", ([x, digits]) => pyRound(x, digits));
holds("roundInt", ([x]) => roundHalfEven(x));
holds("repr", ([x]) => floatRepr(x));
holds("hypot", ([x, y]) => hypot(x, y));
holds("mod", ([x, y]) => pyMod(x, y));
holds("floorDiv", ([x, y]) => pyFloorDiv(x, y));
holds("sum", ([values]) => pySum(values));
holds("cosSin", ([x]) => geometry.cosSin(x), 2);
holds("cosSinDegrees", ([x]) => geometry.cosSinDegrees(x), 2);
holds("atan2", ([y, x]) => geometry.atan2(y, x));
holds("chords", ([radius, sweep, tolerance]) => geometry.chords(radius, sweep, tolerance));
holds("rotate", ([x, y, angle]) => geometry.rotate(x, y, angle), 2);
holds("arcPoints", ([a, b, c, tolerance]) => geometry.arcPoints(a, b, c, tolerance));
holds("bezierPoints", ([points, segments]) => geometry.bezierPoints(points, segments));
holds("area", ([polygon]) => geometry.area(polygon));
holds("inside", ([polygon, points]) => points.map((point) => geometry.inside(point, polygon)));
holds("hull", ([points]) => geometry.hull(points));
holds("box", ([points]) => geometry.box(points));
holds("segmentDistance", ([p, a, b]) => geometry.segmentDistance(p, a, b));
holds("polylineDistance", ([p, line]) => geometry.polylineDistance(p, line));
holds("polygonDistance", ([p, polygon]) => geometry.polygonDistance(p, polygon));
holds("segmentsDistance", ([a, b, c, d]) => geometry.segmentsDistance(a, b, c, d));
holds("polygonsOverlap", ([a, b]) => geometry.polygonsOverlap(a, b));
holds("penOutlines", ([points, width, closed, tolerance]) => geometry.penOutlines(points, width, { closed, tolerance }));
holds("disc", ([centre, radius, tolerance]) => geometry.disc(centre, radius, { tolerance }));
holds("union", ([polygons]) => geometry.union(polygons));
holds("textStrokes", ([text, options]) => textStrokes(text, { ...options, markup: true }));
