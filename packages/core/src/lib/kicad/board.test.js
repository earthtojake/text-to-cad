// What the board parity fixtures cannot hold: the refusals (the engine's PlotError, word for word) and a name's stem.
import assert from "node:assert/strict";
import test from "node:test";

import { PlotError, plotBoard } from "./board.js";

test("a file that is no KiCad board is refused as the engine refuses it", () => {
  const message = (name, board) => {
    try {
      plotBoard({ name, board });
    } catch (error) {
      return error instanceof PlotError ? error.message : `not a PlotError: ${error}`;
    }
    return "not refused";
  };
  assert.equal(message("x.txt", "(kicad_pcb)"), "x.txt is not a KiCad board (.kicad_pcb)");
  assert.equal(message(".kicad_pcb", "(kicad_pcb)"), ".kicad_pcb is not a KiCad board (.kicad_pcb)"); // Python's suffix of a dot file is ""
  assert.equal(message("a.kicad_pcb", "(kicad_pcb"), "a.kicad_pcb is not a readable KiCad board (1 list(s) never closed)");
  assert.equal(message("a.kicad_pcb", "(foo)"), "a.kicad_pcb is not a KiCad board: a .kicad_pcb starts with (kicad_pcb ...)");
});

test("the sheet is named by the file's stem, its suffix in any case", () => {
  const payload = plotBoard({ name: "a.b.KICAD_PCB", board: "(kicad_pcb)" });
  assert.equal(payload.sheets[0].name, "a.b");
  assert.equal(payload.generator, "");
  assert.deepEqual(payload.sheets[0].layers.map((layer) => layer.id), ["B.Cu", "F.Cu"]);
  assert.equal("pours" in payload, false); // the page draws the saved fills: no refill, no pours
});

test("copper over more cells than the grids file plots as the engine would (the far fixture holds the parity)", () => {
  // A track 10^9 mm long: the engine's grid walks its 5 * 10^8 cells; the port pairs it by where its cells meet.
  const payload = plotBoard({ name: "x.kicad_pcb", board: '(kicad_pcb (net 1 "A") (segment (start 0 0) (end 1e9 0) (width 0.2) (layer "F.Cu") (net 1)) (segment (start 1e9 0) (end 1e9 5) (width 0.2) (layer "F.Cu") (net 1)))' });
  assert.equal(payload.unrouted, 0);
  assert.equal(payload.sheets[0].width, 1e9 + 2);
});
