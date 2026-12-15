import { describe, expect, test } from "vitest";
import { createFab } from "../src/core.js";
import { InputError } from "../src/files.js";
import { byHand, catalog, cutter, slow, stlOfSize, tempFile } from "./support/fakes.js";

const vendors = [cutter, byHand, catalog];
const now = () => new Date("2026-03-01T00:00:00.000Z");
const configured = { CUTTER_KEY: "k", CATALOG_KEY: "k" };

describe("registry", () => {
  test("rejects a manual vendor that defines a network method", () => {
    const liar = { ...byHand, quote: cutter.quote };
    expect(() => createFab({ vendors: [liar], env: {} })).toThrow(/marked manual.*quote/);
  });

  test("rejects duplicate and malformed ids", () => {
    expect(() => createFab({ vendors: [cutter, cutter], env: {} })).toThrow(/twice/);
    expect(() => createFab({ vendors: [{ ...cutter, id: "Cutter Inc" }], env: {} })).toThrow(/kebab/);
  });
});

describe("listVendors", () => {
  test("reports access, credentials and supported operations", () => {
    const fab = createFab({ vendors, env: { CUTTER_KEY: "k" } });
    const byId = Object.fromEntries(fab.listVendors().map((v) => [v.id, v]));
    expect(byId["cutter"]).toMatchObject({ access: "api", configured: true, supports: ["quote", "getOrderStatus"] });
    expect(byId["by-hand"]).toMatchObject({ access: "manual", configured: false, supports: [] });
    expect(byId["catalog"]).toMatchObject({ access: "restricted", configured: false, missingEnv: ["CATALOG_KEY"] });
    const { searchParts: _search, ...metadata } = catalog;
    const linkOnly = { ...metadata, id: "link-only", access: { ...catalog.access, env: [] } };
    expect(createFab({ vendors: [linkOnly], env: {} }).listVendors()[0]).toMatchObject({ configured: false, supports: [] });
  });

  test("filters by process and by operation", () => {
    const fab = createFab({ vendors, env: {} });
    expect(fab.listVendors({ process: "catalog-parts" }).map((v) => v.id)).toEqual(["catalog"]);
    expect(fab.listVendors({ supports: "quote" }).map((v) => v.id)).toEqual(["cutter"]);
  });
});

describe("getQuotes", () => {
  test("returns the vendor's price for API vendors and a priceless handoff for manual ones", async () => {
    const fab = createFab({ vendors, env: configured, now });
    const { results } = await fab.getQuotes({ file: await tempFile("bracket.dxf"), quantity: 4 });

    expect(results).toHaveLength(2);
    expect(results[0]).toEqual({
      kind: "quote",
      vendor: "cutter",
      source: "vendor-api",
      retrievedAt: "2026-03-01T00:00:00.000Z",
      quantity: 4,
      currency: "USD",
      total: 50,
      quoteId: "Q-1",
      expiresAt: "2026-06-01T00:00:00.000Z",
      excludes: ["shipping"],
    });
    expect(results[1]).toMatchObject({ kind: "handoff", vendor: "by-hand", url: "https://byhand.example.test/upload" });
    expect(JSON.stringify(results[1])).not.toMatch(/total|unitPrice|currency/);
  });

  test("names the missing credentials instead of calling the vendor", async () => {
    const fab = createFab({ vendors, env: {} });
    const { results } = await fab.getQuotes({ file: await tempFile("bracket.step"), quantity: 1 });
    expect(results).toEqual([expect.objectContaining({ kind: "not-configured", vendor: "cutter", missingEnv: ["CUTTER_KEY"] })]);
  });

  test("skips a named vendor that does not take the file type", async () => {
    const fab = createFab({ vendors, env: configured });
    const { results } = await fab.getQuotes({ file: await tempFile("bracket.step"), quantity: 1, vendors: ["by-hand"] });
    expect(results).toEqual([expect.objectContaining({ kind: "skipped", vendor: "by-hand" })]);
  });

  test("reports a vendor's refusal as an error result", async () => {
    const fab = createFab({ vendors, env: configured });
    const { results } = await fab.getQuotes({ file: await tempFile("b.dxf"), quantity: 1, material: "Unobtainium", vendors: ["cutter"] });
    expect(results).toEqual([{ kind: "error", vendor: "cutter", code: "unsupported", message: "Cutter does not stock Unobtainium." }]);
  });

  test("reports a vendor that never answers as a timeout", async () => {
    const fab = createFab({ vendors: [slow], env: configured, timeoutMs: 20 });
    const { results } = await fab.getQuotes({ file: await tempFile("b.dxf"), quantity: 1 });
    expect(results).toEqual([expect.objectContaining({ kind: "error", code: "timeout" })]);
  });

  test("rejects unknown vendors, missing files and unknown file types", async () => {
    const fab = createFab({ vendors, env: configured });
    await expect(fab.getQuotes({ file: await tempFile("b.dxf"), quantity: 1, vendors: ["nope"] })).rejects.toThrow(InputError);
    await expect(fab.getQuotes({ file: "/nonexistent/part.step", quantity: 1 })).rejects.toThrow(/No file/);
    await expect(fab.getQuotes({ file: await tempFile("part.docx"), quantity: 1 })).rejects.toThrow(/not a supported file type/);
  });
});

describe("checkManufacturability", () => {
  const fab = createFab({ vendors, env: {} });
  const codes = (report: Awaited<ReturnType<typeof fab.checkManufacturability>>) =>
    "findings" in report ? report.findings.filter((f) => f.severity !== "info").map((f) => f.code) : [];

  test("flags a part larger than the published envelope, in any orientation", async () => {
    const tooBig = await fab.checkManufacturability({ file: await tempFile("a.step"), vendor: "cutter", sizeMm: [120, 40, 5] });
    expect(tooBig).toMatchObject({ basis: "published-limits", verdict: "issues-found" });
    expect(codes(tooBig)).toEqual(["too-large"]);

    const rotated = await fab.checkManufacturability({ file: await tempFile("a.step"), vendor: "cutter", sizeMm: [8, 90, 45] });
    expect(rotated).toMatchObject({ verdict: "no-issues-found" });
  });

  test("measures an STL when no size is given", async () => {
    const report = await fab.checkManufacturability({ file: await tempFile("a.stl", stlOfSize(200, 20, 5)), vendor: "cutter" });
    expect(codes(report)).toEqual(["too-large"]);
  });

  test("flags a file type, process or material the vendor does not list", async () => {
    const report = await fab.checkManufacturability({
      file: await tempFile("a.step"),
      vendor: "by-hand",
      process: "cnc-machining",
      material: "Titanium",
      sizeMm: [10, 10, 1],
    });
    expect(codes(report)).toEqual(["format-not-accepted", "process-not-offered", "material-not-listed"]);
  });

  test("always says it is a limits check and not a geometry review", async () => {
    const report = await fab.checkManufacturability({ file: await tempFile("a.dxf"), vendor: "cutter", material: "6061" });
    expect(report).toMatchObject({ verdict: "no-issues-found", source: "https://cutter.example.test/specs" });
    expect("findings" in report && report.findings.map((f) => f.code)).toEqual(["size-not-checked", "limits-only"]);
  });

  test("uses the vendor's own check when it is configured, and says so when it is not", async () => {
    const checker = {
      ...cutter,
      checkManufacturability: async () => [{ severity: "error" as const, code: "kerf", message: "Slot narrower than the kerf." }],
    };
    const file = await tempFile("a.dxf");
    const on = createFab({ vendors: [checker], env: configured });
    expect(await on.checkManufacturability({ file, vendor: "cutter" })).toEqual({
      vendor: "cutter",
      basis: "vendor-api",
      verdict: "issues-found",
      findings: [{ severity: "error", code: "kerf", message: "Slot narrower than the kerf." }],
    });
    const off = createFab({ vendors: [checker], env: {} });
    const report = await off.checkManufacturability({ file, vendor: "cutter" });
    expect(report).toMatchObject({ basis: "published-limits" });
    expect("findings" in report && report.findings[0]).toMatchObject({ code: "vendor-check-not-configured", message: expect.stringContaining("CUTTER_KEY") });
  });
});

describe("searchParts and getOrderStatus", () => {
  test("searches every distributor with a search API", async () => {
    const fab = createFab({ vendors, env: configured });
    expect(await fab.searchParts({ query: "M3", limit: 5 })).toEqual([
      { kind: "parts", vendor: "catalog", parts: [expect.objectContaining({ partNumber: "M3-10" })] },
    ]);
  });

  test("explains the approval gate when a restricted vendor has no credentials", async () => {
    const fab = createFab({ vendors, env: {} });
    const [result] = await fab.searchParts({ query: "M3", limit: 5 });
    expect(result).toMatchObject({ kind: "not-configured", message: expect.stringContaining("approves API accounts by hand") });
  });

  test("returns order status from the vendor", async () => {
    const fab = createFab({ vendors, env: configured });
    expect(await fab.getOrderStatus({ vendor: "cutter", orderId: "O-9" })).toEqual({ kind: "status", vendor: "cutter", orderId: "O-9", status: "In production" });
    await expect(fab.getOrderStatus({ vendor: "by-hand", orderId: "O-9" })).rejects.toThrow(/no order status API/);
  });
});
