/** Checks every real adapter against the rules in docs/VENDORS.md. */
import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import { createFab } from "../src/core.js";
import { FILE_FORMATS, PROCESSES, VENDOR_METHODS } from "../src/vendor.js";
import { withBrowser } from "../src/browser/adapter.js";
import { createCache } from "../src/browser/cache.js";
import { createBrowserRuntime } from "../src/browser/runtime.js";
import { browserAdapters } from "../src/browser/vendors/index.js";
import { vendors as apiVendors } from "../src/vendors/index.js";

const vendors = withBrowser(apiVendors, browserAdapters, createBrowserRuntime({}), createCache({}));

const isHttps = (url: string) => URL.canParse(url) && new URL(url).protocol === "https:";

test("the registry accepts the shipped vendors", () => {
  expect(() => createFab({ vendors, env: {} })).not.toThrow();
});

describe.each(vendors.map((vendor) => [vendor.id, vendor] as const))("%s", (_id, vendor) => {
  test("links to the vendor and to the page its capabilities were read from", () => {
    expect(isHttps(vendor.url)).toBe(true);
    expect(isHttps(vendor.quoteUrl ?? vendor.url)).toBe(true);
    expect(isHttps(vendor.capabilities.source)).toBe(true);
    expect(vendor.capabilities.retrieved).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  test("uses the shared vocabulary for processes and file formats", () => {
    expect(PROCESSES).toEqual(expect.arrayContaining([...vendor.capabilities.processes]));
    expect(FILE_FORMATS).toEqual(expect.arrayContaining([...vendor.capabilities.fileFormats]));
    expect(vendor.capabilities.processes.length).toBeGreaterThan(0);
  });

  test("backs every method with a documented API and namespaced credentials", () => {
    const methods = VENDOR_METHODS.filter((method) => vendor[method] !== undefined);
    if (vendor.access.kind === "manual") {
      expect(methods).toEqual([]);
      expect(vendor.access.reason).not.toBe("");
      return;
    }
    if (vendor.access.kind === "browser") {
      expect(vendor.access.env).toEqual([`FAB_${vendor.id.toUpperCase().replace(/-/g, "_")}_ALLOW_BROWSER`]);
      expect(vendor.access.note).not.toBe("");
      expect(methods.length).toBeGreaterThan(0);
      return;
    }
    expect(isHttps(vendor.access.docs)).toBe(true);
    for (const name of vendor.access.env) expect(name).toMatch(/^FAB_[A-Z0-9_]+$/);
  });

  test("asks for nothing and reaches no network when credentials are missing", async () => {
    if (vendor.access.kind === "manual" || vendor.access.kind === "browser" || vendor.access.env.length === 0) return;
    const fab = createFab({
      vendors: [vendor],
      env: {},
      fetch: async () => {
        throw new Error("network reached without credentials");
      },
    });
    const { liveFailure } = await fab.getCapabilities(vendor.id, { live: true });
    if (vendor.getCapabilities) expect(liveFailure).toMatchObject({ kind: "not-configured" });
  });
});

describe("browser adapters", () => {
  const dir = new URL("../src/browser/vendors/", import.meta.url);
  const sources = readdirSync(dir)
    .filter((name) => name.endsWith(".ts") && name !== "index.ts")
    .map((name) => [name, readFileSync(new URL(name, dir), "utf8")] as const);

  test.each(sources)("%s clicks only through the guarded site.click", (_name, source) => {
    const unguarded = source.match(/(?<!site)\.(click|dblclick|tap|check)\(/g) ?? [];
    expect(unguarded).toEqual([]);
    // A synthetic change event on a field is fine. A synthetic click or submit would go around the guard.
    expect(source).not.toMatch(/dispatchEvent\(\s*["'](?!change|input|blur)/);
    expect(source).not.toMatch(/requestSubmit|\.submit\(|press\(\s*["']Enter/);
  });

  test("a vendor without consent never opens a browser", async () => {
    let opened = 0;
    const runtime = { ...createBrowserRuntime({}), run: async () => { opened++; throw new Error("browser opened without consent"); } };
    const fab = createFab({ vendors: withBrowser(apiVendors, browserAdapters, runtime, createCache({})), env: {} });
    await fab.searchParts({ query: "M3 screw", limit: 1 });
    expect(opened).toBe(0);
  });
});
