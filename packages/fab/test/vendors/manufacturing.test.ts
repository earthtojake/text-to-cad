import { expect, test } from "vitest";
import { fixtureFetch } from "../../src/testing/replay.js";
import { macrofab } from "../../src/vendors/macrofab.js";
import { slant3d } from "../../src/vendors/slant3d.js";
import { materialise } from "../../src/vendors/materialise.js";

test("MacroFab returns only the matching order's status", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/macrofab.json", { mode: "replay" });
  const status = await macrofab.getOrderStatus("m03tdk", {
    env: { FAB_MACROFAB_API_KEY: "demo" }, signal: AbortSignal.timeout(1000), fetch: http.fetch,
  });
  expect(status).toEqual({ orderId: "m03tdk", status: "processing" });
  await http.done();
});

test("Slant 3D status never invokes the payment method on the same route", async () => {
  const sent: Request[] = [];
  const ctx = {
    env: { FAB_SLANT3D_API_KEY: "demo" }, signal: AbortSignal.timeout(1000),
    fetch: async (input: Request | URL | string, init?: RequestInit) => {
      sent.push(new Request(input, init));
      throw new Error("offline");
    },
  };
  await expect(slant3d.getOrderStatus("../orders", ctx)).rejects.toHaveProperty("code", "rejected");
  await expect(slant3d.getOrderStatus("SLANT_1234567890", ctx)).rejects.toHaveProperty("code", "vendor-failure");
  expect(sent.map(r => [r.method, r.url])).toEqual([
    ["GET", "https://slant3dapi.com/v2/api/orders/SLANT_1234567890"],
  ]);
});

test("OnSite never uploads a model to retrieve a catalog", async () => {
  const sent: Request[] = [];
  await expect(materialise.getCapabilities({
    env: { FAB_MATERIALISE_CLIENT_ID: "demo", FAB_MATERIALISE_CLIENT_SECRET: "example" },
    signal: AbortSignal.timeout(1000),
    async fetch(input, init) {
      sent.push(new Request(input, init));
      throw new Error("offline");
    },
  })).rejects.toHaveProperty("code", "vendor-failure");
  expect(sent.map(r => r.url)).toEqual(["https://auth.onsite.materialise.com/connect/token"]);
  expect(await sent[0]?.text()).toContain("scope=API");
});
