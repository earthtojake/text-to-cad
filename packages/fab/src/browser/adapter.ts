/**
 * Browser adapters: how fab reaches a vendor that has no usable API.
 *
 * An adapter drives the vendor's own website up to the point where it shows
 * a price, reads it, and stops. `withBrowser` turns adapters into ordinary
 * vendor methods, so the core treats them like any other vendor.
 */
import type { Capabilities, Part, PartSearch, Quote, QuoteRequest, Vendor } from "../vendor.js";
import { sha256, type Cache } from "./cache.js";
import type { BrowserRuntime, Site } from "./runtime.js";

export interface BrowserAdapter {
  /** The id of the vendor in `src/vendors/` this adapter gives methods to. */
  id: string;
  /** The switch the person sets to "1" to allow this automation. `FAB_<VENDOR>_ALLOW_BROWSER`. */
  consentEnv: string;
  /** One or two sentences: what gets automated, what is uploaded, and what the vendor's terms say. */
  note: string;
  /** Where the person signs in. `fab login <id>` opens it. */
  loginUrl: string;
  /** True when the site turns a headless browser away, so a window must show even if FAB_BROWSER_HEADLESS=1. */
  headed?: boolean;
  /**
   * True when the vendor's terms prohibit or restrict automated use of its website.
   * Such an adapter is left out unless the person sets FAB_ENABLE_RESTRICTED_BROWSER=1.
   */
  termsRestricted?: boolean;
  /** Replaces the vendor's capabilities when the automated service differs from the one recorded there. */
  capabilities?: Capabilities;
  /** Upload the file, set material and quantity, read the price. Stop there. */
  quote?(request: QuoteRequest, site: Site): Promise<Quote>;
  searchParts?(search: PartSearch, site: Site): Promise<readonly Part[]>;
}

/** The switch that lets in adapters whose vendor's terms restrict automation. Off by default. */
export const RESTRICTED_BROWSER_ENV = "FAB_ENABLE_RESTRICTED_BROWSER";

/** The adapters to use: those marked `termsRestricted` only when the person switched them on. */
export function enabledBrowserAdapters(
  adapters: readonly BrowserAdapter[],
  env: Readonly<Record<string, string | undefined>>,
): BrowserAdapter[] {
  const restricted = env[RESTRICTED_BROWSER_ENV] === "1";
  return adapters.filter((adapter) => restricted || adapter.termsRestricted !== true);
}

const QUOTE_TTL_MS = 60 * 60 * 1000;
const SEARCH_TTL_MS = 24 * 60 * 60 * 1000;

export function withBrowser(
  vendors: readonly Vendor[],
  adapters: readonly BrowserAdapter[],
  runtime: BrowserRuntime,
  cache: Cache,
): Vendor[] {
  const known = new Set(vendors.map((vendor) => vendor.id));
  for (const adapter of adapters) {
    if (!known.has(adapter.id)) throw new Error(`Browser adapter "${adapter.id}" has no vendor to attach to.`);
  }
  return vendors.map((vendor) => {
    const adapter = adapters.find((candidate) => candidate.id === vendor.id);
    if (!adapter) return vendor;

    const upgraded: Vendor = {
      ...vendor,
      capabilities: adapter.capabilities ?? vendor.capabilities,
      access: { kind: "browser", env: [adapter.consentEnv], note: adapter.note },
    };
    const options = { headed: adapter.headed === true };
    const quote = adapter.quote;
    if (quote && !vendor.quote) {
      upgraded.quote = async (request) => {
        const key = ["quote", vendor.id, sha256(await request.file.read()), request.quantity, request.material, request.process, request.finish];
        const hit = await cache.get(key, QUOTE_TTL_MS);
        // The cache holds only what this function stored below.
        if (hit) return { ...(hit.value as Quote), cachedFrom: hit.storedAt };
        const fresh = await runtime.run(vendor.id, (site) => quote(request, site), options);
        await cache.set(key, fresh);
        return fresh;
      };
    }
    const searchParts = adapter.searchParts;
    if (searchParts && !vendor.searchParts) {
      upgraded.searchParts = async (search) => {
        const key = ["search", vendor.id, search.query.trim().toLowerCase(), search.limit];
        const hit = await cache.get(key, SEARCH_TTL_MS);
        if (hit) return hit.value as readonly Part[];
        const fresh = await runtime.run(vendor.id, (site) => searchParts(search, site), options);
        await cache.set(key, fresh);
        return fresh;
      };
    }
    return upgraded;
  });
}
