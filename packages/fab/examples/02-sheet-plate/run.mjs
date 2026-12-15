#!/usr/bin/env node
// A sheet-metal plate as a DXF: a check at OSH Cut, a quote at SendCutSend.
//
//   FAB_SENDCUTSEND_ALLOW_BROWSER=1 FAB_OSHCUT_ALLOW_UPLOAD=1 node examples/02-sheet-plate/run.mjs
//
// Each switch lets fab upload the generated plate to that vendor. Leave one
// out and that vendor's row says "not-configured".
import { fab, printFindings, printQuotes, shown } from "../lib/fab.mjs";
import { writePlateDxf } from "../lib/parts.mjs";

const plate = writePlateDxf();
const file = shown(plate.path);
const size = plate.sizeMm.join(",");
const material = "5052 aluminum .125";

// Who cuts sheet and takes a DXF.
const { vendors } = await fab("vendors", "--process", "laser-cutting");
for (const v of vendors.filter((v) => v.fileFormats.includes("dxf"))) {
  console.log(`  ${v.id.padEnd(12)} ${v.access.padEnd(10)} ${v.supports.join(", ") || "link only"}`);
}

// OSH Cut names a material by the number of one of its sheets, so read its live catalog first.
const { capabilities } = await fab("capabilities", "oshcut", "--live");
const sheet = capabilities.materials.find((name) => /5052/.test(name) && /\(0\.125 in\)/.test(name));
console.log(`  ${capabilities.materials.length} sheets. Using "${sheet}"`);

// OSH Cut checks the file with its own DFM API.
printFindings(await fab("check", file, "--vendor", "oshcut", "--material", sheet.split(":")[0], "--size", size));

// SendCutSend has no such API, so this compares the part with its published limits.
printFindings(await fab("check", file, "--vendor", "sendcutsend", "--process", "laser-cutting", "--size", size));

const { results } = await fab("quote", file, "--quantity", 10, "--material", material, "--vendors", "sendcutsend,oshcut");
printQuotes(results);
