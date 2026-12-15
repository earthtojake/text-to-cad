#!/usr/bin/env node
// Walks through fab the way an agent would: list the vendors, read one
// vendor's capabilities, check a part, ask for quotes, search for a bought
// part. Each step prints the fab command it ran and a summary of the JSON that
// came back. With no credentials set you see handoff links and
// "not-configured" results, and no prices.
//
//   npm run demo                      the example plate
//   npm run demo -- path/to/part.step your own part
import { resolve } from "node:path";
import { fab, shown } from "../examples/lib/fab.mjs";
import { writePlateDxf, writePlateStl } from "../examples/lib/parts.mjs";

const given = process.argv[2];
// With no file given, the demo writes its own plate: Git holds no CAD files here.
const files = (given ? [resolve(given)] : [writePlateDxf().path, writePlateStl().path]).map(shown);

// The first sentence of a message says what is missing; the rest is the vendor's long note.
const brief = (message) => message.split(/(?<=\.)\s/)[0];

const { vendors } = await fab("vendors");
for (const v of vendors) {
  const state =
    v.supports.length === 0 ? "link only" : v.configured ? `ready: ${v.supports.join(", ")}` : `needs ${v.missingEnv.join(", ")}`;
  console.log(`  ${v.id.padEnd(14)} ${v.access.padEnd(11)} ${state}`);
}

const maker = vendors.find((v) => v.fileFormats.length > 0);
if (maker) {
  const { capabilities } = await fab("capabilities", maker.id);
  console.log(`  processes   ${capabilities.processes.join(", ")}`);
  console.log(`  materials   ${capabilities.materials.slice(0, 6).join(", ")}${capabilities.materials.length > 6 ? ", ..." : ""}`);
  console.log(`  formats     ${capabilities.fileFormats.join(", ")}`);
  if (capabilities.tolerances) console.log(`  tolerances  ${capabilities.tolerances}`);
  if (capabilities.maxSize) console.log(`  max size    ${capabilities.maxSize}`);
  console.log(`  source      ${capabilities.source} (read ${capabilities.retrieved})`);
}

for (const file of files) {
  const takers = vendors.filter((v) => v.fileFormats.some((format) => file.toLowerCase().endsWith(`.${format}`)));
  if (takers[0]) {
    const report = await fab("check", file, "--vendor", takers[0].id);
    if (report.findings) {
      console.log(`  ${report.verdict} (basis: ${report.basis})`);
      for (const f of report.findings) console.log(`  [${f.severity}] ${f.message}`);
    } else {
      console.log(`  ${report.kind}: ${report.message}`);
    }
  }

  const { results } = await fab("quote", file, "--quantity", 10);
  if (results.length === 0) console.log("  No vendor accepts this file type.");
  for (const r of results) {
    if (r.kind === "quote") {
      const lead = r.leadTimeDays === undefined ? "" : `, ${r.leadTimeDays} days`;
      const excludes = r.excludes?.length ? `, excludes ${r.excludes.join(" and ")}` : "";
      const how = r.source === "browser" ? "read off the vendor's website" : "from the vendor's API";
      console.log(`  ${r.vendor.padEnd(14)} ${"quote".padEnd(15)} ${r.total.toFixed(2)} ${r.currency}${lead}${excludes}  (${how}, ${r.retrievedAt})`);
    } else {
      console.log(`  ${r.vendor.padEnd(14)} ${r.kind.padEnd(15)} ${r.kind === "handoff" ? r.url : brief(r.message)}`);
    }
  }
}

const { results: searches } = await fab("search", "M3 socket head screw", "--limit", 3);
if (searches.length === 0) console.log("  No distributor with a search API is registered.");
for (const s of searches) {
  if (s.kind !== "parts") console.log(`  ${s.vendor.padEnd(14)} ${s.kind.padEnd(15)} ${brief(s.message)}`);
  else for (const p of s.parts) console.log(`  ${s.vendor.padEnd(14)} ${p.partNumber}  ${p.description}  ${p.url}`);
}
