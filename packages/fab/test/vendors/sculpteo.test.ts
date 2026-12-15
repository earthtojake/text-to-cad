import { expect, test } from "vitest";
import { fixtureFetch } from "../../src/testing/replay.js";
import { priceDesign, sculpteo } from "../../src/vendors/sculpteo.js";
import type { PartFile } from "../../src/vendor.js";

const file: PartFile = {
  name: "part.stl", format: "stl", path: "part.stl", sizeBytes: 1,
  read: async () => { throw new Error("Unexpected file read"); },
};

test("catalog returns vendor IDs usable for pricing", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/sculpteo.json", { mode: "replay" });
  const ctx = { fetch: http.fetch, signal: AbortSignal.timeout(1000), env: {} };
  expect((await sculpteo.getCapabilities(ctx)).materials).toEqual(["white_plastic_60u", "white_plastic"]);
  await http.done();
});

test("terms and material are checked before reading or uploading", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/sculpteo.json", { mode: "replay" });
  const ctx = { fetch: http.fetch, signal: AbortSignal.timeout(1000), env: {} };
  const input = { file, quantity: 1, material: "unknown" };
  await expect(sculpteo.quote(input, ctx)).rejects.toMatchObject({ code: "auth" });
  await expect(sculpteo.quote(input, { ...ctx, env: { FAB_SCULPTEO_ACCEPT_TERMS: "1" } }))
    .rejects.toMatchObject({ code: "unsupported" });
  await http.done();
});

test("an HTTP 200 for a missing design is a rejection, never a quote", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/sculpteo-missing.json", { mode: "replay" });
  const ctx = { fetch: http.fetch, signal: AbortSignal.timeout(1000), env: {} };
  await expect(priceDesign({ uuid: "missing", quantity: 1, material: "white_plastic" }, ctx))
    .rejects.toMatchObject({ code: "rejected" });
  await http.done();
});

test("an opted-in upload disables sharing, printing, customization and autoscaling", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/sculpteo.json", { mode: "replay" });
  const uploads: FormData[] = [];
  await expect(sculpteo.quote({
    file: { ...file, read: async () => new Uint8Array(1) }, quantity: 1, material: "white_plastic",
  }, {
    env: { FAB_SCULPTEO_ACCEPT_TERMS: "1" }, signal: AbortSignal.timeout(1000),
    async fetch(input, init) {
      if (init?.body instanceof FormData) {
        uploads.push(init.body);
        throw new Error("Stop at upload");
      }
      return http.fetch(input, init);
    },
  })).rejects.toMatchObject({ code: "vendor-failure" });
  expect(uploads.map(form => Object.fromEntries(form))).toMatchObject([{
    share: "0", print_authorization: "0", customizable: "0", unit: "mm", scale: "1",
  }]);
  await http.done();
});
