import { mkdtemp } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test } from "vitest";
import { enabledBrowserAdapters, withBrowser, type BrowserAdapter } from "../../src/browser/adapter.js";
import { createCache } from "../../src/browser/cache.js";
import { browserAdapters } from "../../src/browser/vendors/index.js";
import { parseLeadTimeDays, parseMoney } from "../../src/browser/parse.js";
import type { BrowserRuntime, Site } from "../../src/browser/runtime.js";
import { createFab } from "../../src/core.js";
import { VendorError } from "../../src/vendor.js";
import { byHand, tempFile } from "../support/fakes.js";

/** A runtime that counts runs and opens nothing. Adapters here never touch `site`. */
function countingRuntime(): BrowserRuntime & { runs: number } {
  const runtime = {
    runs: 0,
    profileDir: () => "",
    login: async () => undefined,
    run: async <T>(_vendor: string, automate: (site: Site) => Promise<T>) => {
      runtime.runs++;
      return automate(undefined as never);
    },
  };
  return runtime;
}

const adapter: BrowserAdapter = {
  id: "by-hand",
  consentEnv: "FAB_BY_HAND_ALLOW_BROWSER",
  note: "Uploads the file to By Hand's quote page",
  loginUrl: "https://byhand.example.test/login",
  quote: async (request) => ({ quantity: request.quantity, currency: "USD", total: 9 * request.quantity, leadTimeDays: 4 }),
};
const consent = { FAB_BY_HAND_ALLOW_BROWSER: "1" };

async function setup(overrides: Partial<BrowserAdapter> = {}, clock = () => new Date("2026-03-01T00:00:00.000Z")) {
  const env = { ...consent, FAB_HOME: await mkdtemp(join(tmpdir(), "fab-cache-")) };
  const runtime = countingRuntime();
  const vendors = withBrowser([byHand], [{ ...adapter, ...overrides }], runtime, createCache(env, clock));
  return { runtime, env, vendors, fab: (e: Record<string, string> = env) => createFab({ vendors, env: e, now: clock }) };
}

test("a browser quote is a real quote, labelled with its source", async () => {
  const { fab } = await setup();
  expect(fab().listVendors()[0]).toMatchObject({ access: "browser", configured: true, supports: ["quote"], accessNote: "Uploads the file to By Hand's quote page" });
  const { results } = await fab().getQuotes({ file: await tempFile("a.dxf"), quantity: 2 });
  expect(results).toEqual([
    { kind: "quote", vendor: "by-hand", source: "browser", retrievedAt: "2026-03-01T00:00:00.000Z", quantity: 2, currency: "USD", total: 18, leadTimeDays: 4 },
  ]);
});

test("without the consent switch nothing is uploaded and no browser opens", async () => {
  const { fab, runtime } = await setup();
  const { results } = await fab({}).getQuotes({ file: await tempFile("a.dxf"), quantity: 2 });
  expect(results).toEqual([
    expect.objectContaining({ kind: "not-configured", missingEnv: ["FAB_BY_HAND_ALLOW_BROWSER"], message: expect.stringContaining("website in a browser") }),
  ]);
  expect(runtime.runs).toBe(0);
});

test("a site that wants a sign-in gives a needs-login result with the command to run", async () => {
  const { fab } = await setup({
    quote: async () => {
      throw new VendorError("needs-login", "By Hand shows prices only to signed-in customers");
    },
  });
  const { results } = await fab().getQuotes({ file: await tempFile("a.dxf"), quantity: 1 });
  expect(results).toEqual([
    {
      kind: "needs-login",
      vendor: "by-hand",
      loginCommand: "fab login by-hand",
      message: expect.stringContaining('To sign in, run "fab login by-hand"'),
    },
  ]);
});

test.each([
  ["blocked", "By Hand showed a bot check"],
  ["vendor-failure", "Could not find the price on By Hand's page. The site may have changed."],
] as const)("a bot check or a changed page gives an error result marked %s, never a price", async (code, message) => {
  const { fab } = await setup({
    quote: async () => {
      throw new VendorError(code, message);
    },
  });
  const { results } = await fab().getQuotes({ file: await tempFile("a.dxf"), quantity: 1 });
  expect(results).toEqual([expect.objectContaining({ kind: "error", vendor: "by-hand", code, message: expect.stringContaining(message) })]);
  expect(results[0]).not.toHaveProperty("total");
});

test("the same question within the hour is answered from the cache and says so", async () => {
  let time = "2026-03-01T00:00:00.000Z";
  const { fab, runtime } = await setup({}, () => new Date(time));
  const file = await tempFile("a.dxf");
  await fab().getQuotes({ file, quantity: 2 });
  time = "2026-03-01T00:30:00.000Z";
  const again = await fab().getQuotes({ file, quantity: 2 });
  expect(runtime.runs).toBe(1);
  expect(again.results[0]).toMatchObject({ kind: "quote", total: 18, cachedFrom: "2026-03-01T00:00:00.000Z", retrievedAt: "2026-03-01T00:00:00.000Z" });

  await fab().getQuotes({ file, quantity: 3 });
  expect(runtime.runs).toBe(2);
  time = "2026-03-01T02:00:00.000Z";
  await fab().getQuotes({ file, quantity: 2 });
  expect(runtime.runs).toBe(3);
});

test("failures are not cached", async () => {
  let calls = 0;
  const { fab } = await setup({
    quote: async (request) => {
      if (calls++ === 0) throw new VendorError("blocked", "bot check");
      return { quantity: request.quantity, currency: "USD", total: 1 };
    },
  });
  const file = await tempFile("a.dxf");
  expect((await fab().getQuotes({ file, quantity: 1 })).results[0]).toMatchObject({ kind: "error", code: "blocked" });
  expect((await fab().getQuotes({ file, quantity: 1 })).results[0]).toMatchObject({ kind: "quote", total: 1 });
});

test("an adapter must name a vendor that exists", () => {
  expect(() => withBrowser([], [adapter], countingRuntime(), createCache({}))).toThrow(/no vendor to attach to/);
});

test("reads prices without guessing a currency", () => {
  expect(parseMoney("Total: $1,234.56")).toEqual({ amount: 1234.56, currency: "USD" });
  expect(parseMoney("US$ 12.30 each")).toEqual({ amount: 12.3, currency: "USD" });
  expect(parseMoney("12,50 €")).toEqual({ amount: 12.5, currency: "EUR" });
  expect(parseMoney("1.234,50 €")).toEqual({ amount: 1234.5, currency: "EUR" });
  expect(parseMoney("USD 40")).toEqual({ amount: 40, currency: "USD" });
  expect(parseMoney("Qty 25")).toBeUndefined();
  expect(parseMoney("Call for pricing")).toBeUndefined();
});

test("reads lead times as the longest day count", () => {
  expect(parseLeadTimeDays("Ships in 5-7 business days")).toBe(7);
  expect(parseLeadTimeDays("2 weeks")).toBe(14);
  expect(parseLeadTimeDays("3 days")).toBe(3);
  expect(parseLeadTimeDays("Ships tomorrow")).toBeUndefined();
});

test("adapters for vendors whose terms restrict automation are off until switched on", () => {
  const restricted = ["fictiv", "mcmaster", "protolabs", "xometry"];
  const ids = (env: Record<string, string>) => enabledBrowserAdapters(browserAdapters, env).map((a) => a.id);

  expect(ids({})).toEqual(["craftcloud", "jlcpcb", "pcbway", "sendcutsend"]);
  // A vendor's own consent switch does not switch a restricted adapter on.
  expect(ids({ FAB_XOMETRY_ALLOW_BROWSER: "1" })).not.toContain("xometry");
  expect(ids({ FAB_ENABLE_RESTRICTED_BROWSER: "1" })).toEqual(expect.arrayContaining(restricted));
  expect(browserAdapters.filter((a) => a.termsRestricted).map((a) => a.id)).toEqual(restricted);
});
