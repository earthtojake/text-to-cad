import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { boardReader } from "./boardReader.js";

const BOARD = JSON.parse(readFileSync(new URL("./__fixtures__/board.plot.json", import.meta.url), "utf8"));
const encode = text => new TextEncoder().encode(text);
/** A board's document: its file and its project's, each at a version. */
const documentOf = (board, project) => ({ id: "d1", kind: "kicad_pcb", name: "blinky.kicad_pcb", version: `${board}+${project}`,
  files: [{ name: "blinky.kicad_pcb", size: 11, version: board }, { name: "blinky.kicad_pro", size: 2, version: project }],
  read: async name => encode(name.endsWith(".kicad_pro") ? "{}" : "(kicad_pcb)") });
const context = (previous = [], previousDocuments = []) => ({ previous, previousDocuments, signal: new AbortController().signal, onProgress() {}, nearMemory() {} });

test("a board is plotted from its file and its project's: a version that moved either is plotted again, one that moved neither is the board held", async () => {
  const asked = [];
  const read = boardReader({ plot: async (request) => { asked.push(request.files.map(([name]) => name)); return BOARD; } });
  const first = documentOf("b1", "p1");
  const value = await read(first, context());
  assert.deepEqual(asked, [["blinky.kicad_pcb", "blinky.kicad_pro"]]);
  assert.equal(value.sheet, value.layout.sheets[0]);
  assert.equal(value.index.resolve("#R1").selector, "#R1");
  // Its project file saved: plotted again.
  const next = await read(documentOf("b1", "p2"), context([value], [first]));
  assert.equal(asked.length, 2);
  assert.notEqual(next.layout, value.layout);
  // Read again with no file moved (a Retry): the plot held, in a value of its own.
  const again = await read(documentOf("b1", "p1"), context([value], [first]));
  assert.equal(asked.length, 2);
  assert.equal(again.layout, value.layout);
  assert.notEqual(again, value);
});
