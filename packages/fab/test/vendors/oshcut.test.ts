import { expect, test } from "vitest";
import { oshcut } from "../../src/vendors/oshcut.js";
import { fixtureFetch } from "../../src/testing/replay.js";

/** A 40 x 40 square of four lines, with no $INSUNITS header. */
const SQUARE_DXF = ["0", "SECTION", "2", "ENTITIES", "0", "LINE", "8", "0", "10", "0", "20", "0", "11", "40", "21", "0", "0", "LINE", "8", "0", "10", "40", "20", "0", "11", "40", "21", "40", "0", "LINE", "8", "0", "10", "40", "20", "40", "11", "0", "21", "40", "0", "LINE", "8", "0", "10", "0", "20", "40", "11", "0", "21", "0", "0", "ENDSEC", "0", "EOF"];

test("recorded OSH Cut check flags a DXF with missing drawing units", async () => {
  const http = await fixtureFetch("test/fixtures/vendors/oshcut.json", { mode: "replay" });
  const ctx = { fetch: http.fetch, env: { FAB_OSHCUT_ALLOW_UPLOAD: "1" }, signal: AbortSignal.timeout(1000) };
  const caps = await oshcut.getCapabilities(ctx);
  expect(caps.materials[0]).toMatch(/^360: .*0.003 in/);
  // The repository tracks no CAD files, so the square the recording was made with is written out here.
  const path = "square.dxf";
  const data = Buffer.from(`${SQUARE_DXF.join("\n")}\n`);
  const findings = await oshcut.checkManufacturability({
    material: "360", file: { path, name: "square.dxf", format: "dxf", sizeBytes: data.length, read: async () => data },
  }, ctx);
  expect(findings).toMatchObject([{ severity: "error", code: "missingUnits" }]);
  await http.done();
});
