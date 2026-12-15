import { expect, test } from "vitest";
import { adafruit } from "../../src/vendors/adafruit.js";
import { traceparts } from "../../src/vendors/traceparts.js";

test("Adafruit requires use approval and combines concurrent catalog refreshes", async () => {
  const sent: Request[] = [];
  const ctx = {
    env: { FAB_ADAFRUIT_CONTACT: "contact@example.org" }, signal: AbortSignal.timeout(2000),
    fetch: async (input: string | Request | URL, init?: RequestInit) => {
      sent.push(new Request(input, init));
      throw new Error("offline");
    },
  };
  const search = { query: "LED", limit: 1 };
  await expect(adafruit.searchParts(search, ctx)).rejects.toHaveProperty("code", "auth");
  expect(sent).toHaveLength(0);
  const allowed = { ...ctx, env: { ...ctx.env, FAB_ADAFRUIT_APPROVED: "1" } };
  const results = await Promise.allSettled([adafruit.searchParts(search, allowed), adafruit.searchParts(search, allowed)]);
  expect(results.map(r => r.status)).toEqual(["rejected", "rejected"]);
  expect(sent.map(r => r.url)).toEqual(["https://www.adafruit.com/api/products"]);
  expect(sent[0]?.headers.get("User-Agent")).toContain("contact@example.org");
});

test("TraceParts exchanges tenant credentials without including part data", async () => {
  const sent: Request[] = [];
  await expect(traceparts.searchParts({ query: "ABC123", limit: 1 }, {
    env: {
      FAB_TRACEPARTS_API_KEY: "example", FAB_TRACEPARTS_TENANT_UID: "tenant",
      FAB_TRACEPARTS_CATALOG: "catalog",
    },
    signal: AbortSignal.timeout(1000),
    async fetch(input, init) { sent.push(new Request(input, init)); throw new Error("offline"); },
  })).rejects.toHaveProperty("code", "vendor-failure");
  expect(sent.map(r => r.url)).toEqual(["https://api-gateway.traceparts.com/v2/RequestToken"]);
  expect(await sent[0]?.json()).toEqual({ apiKey: "example", tenantUid: "tenant" });
});
