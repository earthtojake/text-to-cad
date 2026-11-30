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

// A board or project the engine cannot plot either: where it raises Python's own error (or would run for minutes,
// or never finish), the port refuses at once, a PlotError the page can show; never a hang or another error type.
test("a board the engine cannot plot is a PlotError, at once", () => {
  const refusal = (board, project = null) => {
    const started = performance.now();
    try {
      plotBoard({ name: "x.kicad_pcb", board, project });
    } catch (error) {
      assert.ok(performance.now() - started < 5000, "refused at once");
      return error instanceof PlotError ? error.message.replace(/^x\.kicad_pcb could not be plotted: /, "") : `not a PlotError: ${error}`;
    }
    return "not refused";
  };
  const board = (body) => `(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (44 "Edge.Cuts" user) (5 "F.SilkS" user)) (net 0 "") (net 1 "A") ${body})`;
  // A number past a double's range is infinity: the engine's math.floor of it raises OverflowError.
  assert.match(refusal(board('(segment (start 1e999 0) (end 1 0) (width 0.2) (layer "F.Cu") (net 1))')), /reaches Infinity: not a place on a board/);
  // An arc so large its chord turns by nothing: the engine's ZeroDivisionError; one of 22 million chords: minutes.
  assert.match(refusal(board('(gr_circle (center 0 0) (end 1e14 0) (stroke (width 0.1) (type solid)) (fill none) (layer "F.SilkS"))')), /^float division by zero/);
  assert.match(refusal(board('(gr_arc (start 0 0) (mid 1e12 1) (end 0 2) (stroke (width 0.1) (type solid)) (layer "Edge.Cuts"))')), /would be 22223298 chords, over 1048576/);
  // A zone's hatch across 10^300 mm: the engine never finishes.
  const zone = (xy) => `(zone (net 0) (net_name "") (layer "F.Cu") (hatch edge 0.5) (polygon (pts ${xy})))`;
  assert.match(refusal(board(zone("(xy 0 0) (xy 1e300 0) (xy 1e300 1e300) (xy 0 1e300)"))), /crosses hatch lines 0 to 2e\+300, over 1048576/);
  // Infinity and NaN in the payload: the engine's payload_bytes (json.dumps, allow_nan=False) refuses them.
  assert.equal(refusal(board('(gr_line (start 0 0) (end 1e999 5) (stroke (width 0.1) (type solid)) (layer "F.SilkS"))')), "Out of range float values are not JSON compliant: Infinity");
  assert.equal(refusal(board('(gr_rect (start -1.7e308 -1.7e308) (end 1.7e308 1.7e308) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts"))')), "Out of range float values are not JSON compliant: Infinity"); // a sheet 3.4e308 wide
  // A project's net_settings of the wrong shape: the engine's AttributeError.
  assert.equal(refusal(board(""), JSON.stringify({ net_settings: { netclass_assignments: [1] } })), "netclass_assignments is not an object");
  assert.match(refusal(board(""), JSON.stringify({ net_settings: [1] })), /^a project's netclass_assignments is read from an object/);
  // KiCad 5's renamed copper over nesting past the engine's recursion limit: its RecursionError.
  const deep = `(kicad_pcb (version 20171130) (layers (0 top signal) (31 bottom signal)) (gr_text "x" (at 0 0) (layer top) ${"(layer ".repeat(100000)}${")".repeat(100000)}))`;
  assert.match(refusal(deep), /Maximum call stack size exceeded/);
});
