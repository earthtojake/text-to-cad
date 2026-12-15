import { expect, test } from "vitest";
import { fixtureFetch } from "../../src/testing/replay.js";
import { digikey } from "../../src/vendors/digikey.js";
import { mouser } from "../../src/vendors/mouser.js";
import { shapeways } from "../../src/vendors/shapeways.js";

test("Shapeways reads the documented materials response with a bearer token", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/shapeways.json", { mode: "replay" });
  const sent: Request[] = [];
  const caps = await shapeways.getCapabilities({
    env: { FAB_SHAPEWAYS_CLIENT_ID: "demo", FAB_SHAPEWAYS_CLIENT_SECRET: "example" },
    signal: AbortSignal.timeout(1000),
    async fetch(input, init) {
      sent.push(new Request(input, init));
      return http.fetch(input, init);
    },
  });
  expect(sent[1]?.headers.get("authorization")).toBe("Bearer ACCESS_TOKEN");
  expect(caps.materials).toEqual(["White Natural Versatile Plastic"]);
  await http.done();
});

function offline() {
  const requests: Request[] = [];
  const ctx = {
    env: { FAB_MOUSER_API_KEY: "sample&key", FAB_DIGIKEY_CLIENT_ID: "demo", FAB_DIGIKEY_CLIENT_SECRET: "x+y" },
    signal: AbortSignal.timeout(1000),
    fetch: async (input: string | URL | Request, init?: RequestInit) => {
      requests.push(new Request(input, init));
      throw new Error(String(input));
    },
  };
  return { ctx, requests };
}

test("Mouser encodes the sales order number and hides credentials on transport failure", async () => {
  const { ctx, requests } = offline();
  await expect(mouser.getOrderStatus("123&suffix", ctx)).rejects.toMatchObject({
    code: "vendor-failure", message: "Request to api.mouser.com failed.",
  });
  expect(requests.map(r => [r.method, r.url])).toEqual([
    ["GET", "https://api.mouser.com/api/v1/orderhistory/salesOrderNumber?apiKey=sample%26key&salesOrderNumber=123%26suffix"],
  ]);
});

test("Mouser caps a search at 50 records", async () => {
  const { ctx, requests } = offline();
  await expect(mouser.searchParts({ query: "resistor", limit: 99 }, ctx)).rejects.toHaveProperty("code", "vendor-failure");
  expect(requests[0]?.url).toContain("/api/v1/search/keyword?");
  expect(await requests[0]?.json()).toEqual({
    SearchByKeywordRequest: { keyword: "resistor", startingRecord: 0, records: 50 },
  });
});

test("DigiKey uses form-encoded client credentials and stops if token exchange fails", async () => {
  const { ctx, requests } = offline();
  await expect(digikey.searchParts({ query: "LED", limit: 1 }, ctx)).rejects.toHaveProperty("code", "vendor-failure");
  expect(requests.map(r => r.url)).toEqual(["https://api.digikey.com/v1/oauth2/token"]);
  expect(await requests[0]?.text()).toBe("grant_type=client_credentials&client_id=demo&client_secret=x%2By");
});
