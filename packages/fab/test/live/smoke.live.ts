/**
 * The live smoke test. It asks every vendor fab can reach for a real answer about a tiny
 * sample part, with the cache off, and fails when a vendor gives anything else: a changed
 * page, a bot check, an unexpected sign-in wall.
 *
 *   FAB_LIVE_SMOKE=1 npm run test:live
 *
 * It is not part of `npm test` or CI. FAB_LIVE_SMOKE=1 is the consent to upload the two
 * sample parts made below (a 60 x 40 mm plate as a DXF and as an STL) to SendCutSend, JLCPCB,
 * PCBWay and Craftcloud through Chrome. Vendors with their own switch or keys run only when
 * those are set and are skipped otherwise: Sculpteo (FAB_SCULPTEO_ACCEPT_TERMS=1), OSH Cut's
 * upload check (FAB_OSHCUT_ALLOW_UPLOAD=1) and each distributor's API keys. The websites whose
 * terms restrict automation run only with FAB_ENABLE_RESTRICTED_BROWSER=1.
 */
import { describe, expect, test } from "vitest";
import { enabledBrowserAdapters, withBrowser, type BrowserAdapter } from "../../src/browser/adapter.js";
import type { Cache } from "../../src/browser/cache.js";
import { createBrowserRuntime } from "../../src/browser/runtime.js";
import { browserAdapters as everyBrowserAdapter } from "../../src/browser/vendors/index.js";
import { createFab, type QuoteOutcome } from "../../src/core.js";
import { vendors } from "../../src/vendors/index.js";
import { tempFile } from "../support/fakes.js";

const on = process.env["FAB_LIVE_SMOKE"] === "1";
const QUANTITY = 2;
const [X, Y, Z] = [60, 40, 3];

/** The plate's outline with a 6 mm hole, as a DXF that states millimetres. */
function plateDxf(): string {
  const corners = [[0, 0], [X, 0], [X, Y], [0, Y]] as const;
  const lines = corners.map(([x1, y1], i) => {
    const [x2, y2] = corners[(i + 1) % 4] ?? corners[0];
    return `0\nLINE\n8\n0\n10\n${x1}\n20\n${y1}\n11\n${x2}\n21\n${y2}`;
  });
  const circle = `0\nCIRCLE\n8\n0\n10\n${X / 2}\n20\n${Y / 2}\n40\n3`;
  const header = "0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n9\n$MEASUREMENT\n70\n1\n0\nENDSEC";
  return `${header}\n0\nSECTION\n2\nENTITIES\n${[...lines, circle].join("\n")}\n0\nENDSEC\n0\nEOF\n`;
}

/** The plate as a closed box, in ASCII STL. */
function plateStl(): string {
  const v = (i: number) => [i & 1 ? X : 0, i & 2 ? Y : 0, i & 4 ? Z : 0].join(" ");
  // Two triangles a face, wound so that every normal points out of the box.
  const faces = [[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]] as const;
  const facet = (a: number, b: number, c: number) =>
    `  facet normal 0 0 0\n    outer loop\n      vertex ${v(a)}\n      vertex ${v(b)}\n      vertex ${v(c)}\n    endloop\n  endfacet`;
  const facets = faces.flatMap(([a, b, c, d]) => [facet(a, b, c), facet(a, c, d)]);
  return `solid plate\n${facets.join("\n")}\nendsolid plate\n`;
}

/** What to ask each website. An adapter with no entry here fails the test, so a new one cannot go unchecked. */
const BROWSER_CASES: Record<string, { file: "dxf" | "stl"; material?: string; process?: "3d-printing"; search?: string }> = {
  sendcutsend: { file: "dxf", material: "5052 H32 Aluminum .125" },
  jlcpcb: { file: "stl", process: "3d-printing" },
  pcbway: { file: "stl", process: "3d-printing" },
  craftcloud: { file: "stl", process: "3d-printing" },
  xometry: { file: "stl" },
  fictiv: { file: "stl" },
  protolabs: { file: "stl" },
  mcmaster: { file: "stl", search: "91290A115" },
};

const adapters = enabledBrowserAdapters(everyBrowserAdapter, process.env);
const env: Record<string, string | undefined> = {
  ...process.env,
  ...Object.fromEntries(adapters.map((adapter) => [adapter.consentEnv, "1"])),
};
const noCache: Cache = { get: async () => undefined, set: async () => undefined };
const fab = createFab({ vendors: withBrowser(vendors, adapters, createBrowserRuntime(env), noCache), env });
const has = (names: readonly string[]) => names.every((name) => Boolean(env[name]));

const files: Partial<Record<"dxf" | "stl", string>> = {};
async function sample(kind: "dxf" | "stl"): Promise<string> {
  return (files[kind] ??= await tempFile(`plate.${kind}`, kind === "dxf" ? plateDxf() : plateStl()));
}

/** Fails with the vendor's own words unless the outcome is a price for the quantity asked for. */
function expectPrice(outcome: QuoteOutcome | undefined, started: number): void {
  if (outcome?.kind !== "quote") {
    const why = outcome && "message" in outcome ? outcome.message : "no result";
    const code = outcome && "code" in outcome ? ` (${outcome.code})` : "";
    throw new Error(`${outcome?.vendor ?? "vendor"} gave "${outcome?.kind ?? "nothing"}"${code}, not a price: ${why}`);
  }
  expect(outcome.quantity).toBe(QUANTITY);
  expect(outcome.total).toBeGreaterThan(0);
  expect(outcome.currency).toMatch(/^[A-Z]{3}$/);
  console.log(`${outcome.vendor}: ${outcome.total.toFixed(2)} ${outcome.currency} for ${QUANTITY}, in ${((Date.now() - started) / 1000).toFixed(0)} s`);
}

test("is switched on", () => {
  expect(on, "Set FAB_LIVE_SMOKE=1 to run the live smoke test. It uploads two small sample parts to real vendors; see docs/BROWSER-ADAPTERS.md.").toBe(true);
});

describe.skipIf(!on)("websites, through Chrome", () => {
  test.each(adapters.map((adapter): [string, BrowserAdapter] => [adapter.id, adapter]))("%s", async (id, adapter) => {
    const ask = BROWSER_CASES[id];
    if (!ask) throw new Error(`No live smoke case for the "${id}" browser adapter. Add one to BROWSER_CASES.`);
    const started = Date.now();
    if (!adapter.quote) {
      const [found] = await fab.searchParts({ query: ask.search ?? "M3 screw", limit: 3, vendors: [id] });
      // A restricted site that still shows the wall fab knows is working as recorded.
      if (adapter.termsRestricted && found?.kind === "needs-login") return;
      if (found?.kind !== "parts") throw new Error(`${id} gave "${found?.kind}", not parts: ${found && "message" in found ? found.message : ""}`);
      expect(found.parts.length).toBeGreaterThan(0);
      return;
    }
    const { results } = await fab.getQuotes({
      file: await sample(ask.file),
      quantity: QUANTITY,
      vendors: [id],
      ...(ask.material !== undefined && { material: ask.material }),
      ...(ask.process !== undefined && { process: ask.process }),
    });
    if (adapter.termsRestricted && results[0]?.kind === "needs-login") return;
    expectPrice(results[0], started);
  });
});

describe.skipIf(!on)("documented APIs", () => {
  test("oshcut: live capabilities, without an upload", async () => {
    const { live, liveFailure, capabilities } = await fab.getCapabilities("oshcut", { live: true });
    expect(liveFailure).toBeUndefined();
    expect(live).toBe(true);
    expect(capabilities.materials.length).toBeGreaterThan(0);
  });

  test.skipIf(!has(["FAB_OSHCUT_ALLOW_UPLOAD"]))("oshcut: its check of the DXF", async () => {
    const report = await fab.checkManufacturability({ file: await sample("dxf"), vendor: "oshcut" });
    if (!("basis" in report)) throw new Error(`oshcut gave "${report.kind}": ${report.message}`);
    expect(report.basis).toBe("vendor-api");
  });

  test.skipIf(!has(["FAB_SCULPTEO_ACCEPT_TERMS"]))("sculpteo: a price for the STL", async () => {
    const started = Date.now();
    const { capabilities, liveFailure } = await fab.getCapabilities("sculpteo", { live: true });
    expect(liveFailure).toBeUndefined();
    const material = capabilities.materials.find((name) => name === "white_plastic") ?? capabilities.materials[0];
    if (!material) throw new Error("Sculpteo's live catalog listed no materials.");
    const { results } = await fab.getQuotes({ file: await sample("stl"), quantity: QUANTITY, material, vendors: ["sculpteo"] });
    expectPrice(results[0], started);
  });

  const distributors = vendors.filter((vendor) => vendor.searchParts && (vendor.access.kind === "api" || vendor.access.kind === "restricted"));
  test.each(distributors.map((vendor) => [vendor.id, vendor] as const))("%s: a part search, when its keys are set", async (id, vendor) => {
    const names = vendor.access.kind === "api" || vendor.access.kind === "restricted" ? vendor.access.env : [];
    if (!has(names)) return console.log(`${id}: skipped, set ${names.join(", ")}`);
    const [found] = await fab.searchParts({ query: "10k resistor 0603", limit: 3, vendors: [id] });
    if (found?.kind !== "parts") throw new Error(`${id} gave "${found?.kind}": ${found && "message" in found ? found.message : ""}`);
    expect(found.parts.length).toBeGreaterThan(0);
  });
});
