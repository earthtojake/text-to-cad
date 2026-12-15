import { expect, test } from "vitest";
import { fixtureFetch } from "../../src/testing/replay.js";
import { tme } from "../../src/vendors/tme.js";

test("TME uses Basic only for token exchange, then Bearer for v2 search", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/tme.json", { mode: "replay" });
  const auth: (string | null)[] = [];
  const parts = await tme.searchParts({ query: "AX-1000", limit: 2 }, {
    env: { FAB_TME_TOKEN: "demo", FAB_TME_APP_SECRET: "example" },
    signal: AbortSignal.timeout(1000),
    async fetch(input, init) {
      auth.push(new Headers(init?.headers).get("authorization"));
      return http.fetch(input, init);
    },
  });
  expect(auth).toEqual(["Basic " + Buffer.from("demo:example").toString("base64"), "Bearer ACCESS_TOKEN_CONTENT_VALUE"]);
  expect(parts).toMatchObject([{ partNumber: "AX-1000", manufacturer: "TALEMA / NT Magnetics s.r.o." }]);
  await http.done();
});
