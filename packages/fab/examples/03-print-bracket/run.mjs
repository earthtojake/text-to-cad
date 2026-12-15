#!/usr/bin/env node
// A 3D-printed L bracket as an STL: the same part priced at four vendors.
//
//   FAB_JLCPCB_ALLOW_BROWSER=1 FAB_PCBWAY_ALLOW_BROWSER=1 \
//   FAB_CRAFTCLOUD_ALLOW_BROWSER=1 FAB_SCULPTEO_ACCEPT_TERMS=1 \
//   node examples/03-print-bracket/run.mjs
//
// Each switch lets fab upload the generated bracket to that vendor. The
// three browser vendors run one after another, about a minute each, and
// Craftcloud opens a visible Chrome window.
import { fab, heading, printFindings, printQuotes, shown } from "../lib/fab.mjs";
import { writeBracketStl } from "../lib/parts.mjs";

const file = shown(writeBracketStl().path);

for (const vendor of ["jlcpcb", "pcbway", "craftcloud", "sculpteo"]) {
  printFindings(await fab("check", file, "--vendor", vendor, "--process", "3d-printing"));
}

// The three websites price their default material when none is named.
const browser = await fab("quote", file, "--quantity", 5, "--process", "3d-printing", "--vendors", "jlcpcb,pcbway,craftcloud");

// Sculpteo's API wants one of its own material names, so read its live catalog first.
const { capabilities } = await fab("capabilities", "sculpteo", "--live");
const material = capabilities.materials.find((name) => name === "white_plastic") ?? capabilities.materials[0];
console.log(`  ${capabilities.materials.length} materials. Using "${material}"`);
const api = await fab("quote", file, "--quantity", 5, "--material", material, "--vendors", "sculpteo");

heading("Side by side, cheapest first");
printQuotes([...browser.results, ...api.results]);
