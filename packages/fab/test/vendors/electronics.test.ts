import { expect, test } from "vitest";
import { fixtureFetch } from "../../src/testing/replay.js";
import { arrow } from "../../src/vendors/arrow.js";
import { element14 } from "../../src/vendors/element14.js";
import { nexar } from "../../src/vendors/nexar.js";

test("Arrow uses the product detail URL rather than a credentialed API link", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/arrow.json", { mode: "replay" });
  const parts = await arrow.searchParts({ query: "AEP-LCJC-D24", limit: 1 }, {
    env: { FAB_ARROW_LOGIN: "test", FAB_ARROW_API_KEY: "example" },
    signal: AbortSignal.timeout(1000), fetch: http.fetch,
  });
  expect(parts).toEqual([{
    partNumber: "AEP-LCJC-D24", manufacturer: "Aero Conesys", description: "AEP-LCJC-D24",
    url: "https://www.arrow.com/en/products/aep-lcjc-d24/aero-electric-connector.html",
  }]);
  await http.done();
});

test("element14 separates supplier SKU and MPN and respects the chosen store", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/element14.json", { mode: "replay" });
  const parts = await element14.searchParts({ query: "fuse", limit: 1 }, {
    env: { FAB_ELEMENT14_API_KEY: "example", FAB_ELEMENT14_STORE: "uk.farnell.com" },
    signal: AbortSignal.timeout(1000), fetch: http.fetch,
  });
  expect(parts).toMatchObject([{
    partNumber: "0001.1001", manufacturer: "SCHURTER", vendorPartNumber: "1360825",
    url: expect.stringContaining("https://uk.farnell.com/"),
  }]);
  await http.done();
});

test("Nexar requests only supply access and stops on OAuth failure", async () => {
  const sent: Request[] = [];
  await expect(nexar.searchParts({ query: "resistor", limit: 2 }, {
    env: { FAB_NEXAR_CLIENT_ID: "test", FAB_NEXAR_CLIENT_SECRET: "one+two" },
    signal: AbortSignal.timeout(1000),
    async fetch(input, init) {
      sent.push(new Request(input, init));
      throw new Error("offline");
    },
  })).rejects.toHaveProperty("code", "vendor-failure");
  expect(sent.map(r => r.url)).toEqual(["https://identity.nexar.com/connect/token"]);
  expect(await sent[0]?.text()).toContain("client_secret=one%2Btwo&scope=supply.domain");
});

test("Nexar keeps user input in GraphQL variables and sends no client secret to search", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/nexar-token.json", { mode: "replay" });
  const sent: Request[] = [];
  const query = 'LED "blue"';
  await expect(nexar.searchParts({ query, limit: 2 }, {
    env: { FAB_NEXAR_CLIENT_ID: "test", FAB_NEXAR_CLIENT_SECRET: "private-value" },
    signal: AbortSignal.timeout(1000),
    async fetch(input, init) {
      if (String(input) === "https://identity.nexar.com/connect/token") return http.fetch(input, init);
      sent.push(new Request(input, init));
      throw new Error("offline");
    },
  })).rejects.toHaveProperty("code", "vendor-failure");
  expect(sent.map(r => r.url)).toEqual(["https://api.nexar.com/graphql"]);
  expect(sent[0]?.headers.get("authorization")).toBe("Bearer <your_access_token>");
  const payload = await sent[0]?.json();
  expect(payload).toMatchObject({ variables: { q: query, limit: 2 }, query: expect.stringContaining("supSearch") });
  expect(JSON.stringify(payload)).not.toContain("private-value");
  await http.done();
});
