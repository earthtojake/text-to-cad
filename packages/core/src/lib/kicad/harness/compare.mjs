#!/usr/bin/env node
/**
 * One file through the port, against the engine's payload of it: what `scripts/bench/kicad_plot_parity.py` runs
 * for each sample, and a porter's quick look at a fixture.
 *
 *   node packages/core/src/lib/kicad/harness/compare.mjs board <x.kicad_pcb> <engine.plot.json>
 *   node packages/core/src/lib/kicad/harness/compare.mjs schematic <root.kicad_sch> <engine.plot.json>
 *
 * A board is read with the `.kicad_pro` beside it; a schematic with every `.kicad_sch` and `.kicad_pro` under its
 * folder. Prints one line of JSON: `trees` (each file's canonical tree digest, as the engine's test writes them),
 * and `same: true`, or the first difference (`path`, `why`, `port`, `engine`), or the port's `error`.
 */
import { existsSync, readFileSync, readdirSync } from "node:fs";
import path from "node:path";

import { plotBoard } from "../board.js";
import { plotSchematic } from "../schematic.js";
import { treeDigest } from "./fixtures.js";
import { payloadDifference } from "./payloadEqual.js";

const [kind, input, expectedFile] = process.argv.slice(2);
if (!["board", "schematic"].includes(kind) || !input || !expectedFile) {
  console.error("usage: compare.mjs board|schematic <file> <engine.plot.json>");
  process.exit(2);
}

function walk(folder, base = folder) {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(folder, entry.name);
    if (entry.isDirectory()) return entry.name.startsWith(".") ? [] : walk(full, base);
    return /\.kicad_(sch|pro)$/.test(entry.name) ? [path.relative(base, full).split(path.sep).join("/")] : [];
  });
}

const out = { file: input, trees: {} };
let plot;
if (kind === "board") {
  const project = input.replace(/\.kicad_pcb$/, ".kicad_pro");
  const files = { name: path.basename(input), board: readFileSync(input, "utf8"), project: existsSync(project) ? readFileSync(project, "utf8") : null };
  out.trees[path.basename(input)] = treeDigest(files.board);
  plot = () => plotBoard(files);
} else {
  const folder = path.dirname(input);
  const files = Object.fromEntries(walk(folder).map((name) => [name, readFileSync(path.join(folder, name), "utf8")]));
  for (const [name, text] of Object.entries(files)) if (name.endsWith(".kicad_sch")) out.trees[name] = treeDigest(text);
  plot = () => plotSchematic({ root: path.basename(input), files });
}
try {
  const found = payloadDifference(plot(), JSON.parse(readFileSync(expectedFile, "utf8")));
  if (found) Object.assign(out, { same: false, path: found.path, why: found.why, port: found.actual, engine: found.expected });
  else out.same = true;
} catch (error) {
  Object.assign(out, { same: false, error: String(error?.message ?? error) });
}
console.log(JSON.stringify(out));
