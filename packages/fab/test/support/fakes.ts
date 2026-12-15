/**
 * Made-up vendors for testing the core. They exist only in tests: no real
 * vendor is imitated and none of these prices mean anything.
 */
import { mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineVendor, VendorError, type Capabilities, type Vendor } from "../../src/vendor.js";

const capabilities: Capabilities = {
  processes: ["laser-cutting"],
  materials: ["6061 Aluminum", "Mild Steel"],
  fileFormats: ["dxf", "step", "stl"],
  maxSize: "100 x 50 x 10 mm",
  maxSizeMm: [100, 50, 10],
  source: "https://cutter.example.test/specs",
  retrieved: "2026-01-01",
};

export const cutter = defineVendor({
  id: "cutter",
  name: "Cutter",
  url: "https://cutter.example.test",
  access: { kind: "api", docs: "https://cutter.example.test/docs", env: ["CUTTER_KEY"] },
  capabilities,
  quote: async (request) => {
    if (request.material === "Unobtainium") throw new VendorError("unsupported", "Cutter does not stock Unobtainium.");
    return {
      quantity: request.quantity,
      currency: "USD",
      total: 12.5 * request.quantity,
      quoteId: "Q-1",
      expiresAt: "2026-06-01T00:00:00.000Z",
      excludes: ["shipping"],
    };
  },
  getOrderStatus: async (orderId) => ({ orderId, status: "In production" }),
});

export const byHand = defineVendor({
  id: "by-hand",
  name: "By Hand",
  url: "https://byhand.example.test",
  quoteUrl: "https://byhand.example.test/upload",
  access: { kind: "manual", reason: "quotes are made in the web uploader" },
  capabilities: { ...capabilities, fileFormats: ["dxf"], source: "https://byhand.example.test/specs" },
});

export const catalog = defineVendor({
  id: "catalog",
  name: "Catalog",
  url: "https://catalog.example.test",
  access: { kind: "restricted", docs: "https://catalog.example.test/api", env: ["CATALOG_KEY"], gate: "Catalog approves API accounts by hand." },
  capabilities: { processes: ["catalog-parts"], materials: [], fileFormats: [], source: "https://catalog.example.test", retrieved: "2026-01-01" },
  searchParts: async ({ query, limit }) =>
    [{ partNumber: "M3-10", manufacturer: "Acme", description: `${query} screw`, url: "https://catalog.example.test/M3-10" }].slice(0, limit),
});

export const slow: Vendor = {
  ...cutter,
  id: "slow",
  name: "Slow",
  quote: (_request, ctx) =>
    new Promise((_resolve, reject) => ctx.signal.addEventListener("abort", () => reject(ctx.signal.reason))),
};

export async function tempFile(name: string, contents: string | Uint8Array = "0\nSECTION\n"): Promise<string> {
  const path = join(await mkdtemp(join(tmpdir(), "fab-")), name);
  await writeFile(path, contents);
  return path;
}

/** A binary STL holding one triangle that spans the given size. */
export function stlOfSize(x: number, y: number, z: number): Uint8Array {
  const bytes = new Uint8Array(84 + 50);
  const view = new DataView(bytes.buffer);
  view.setUint32(80, 1, true);
  const vertices = [[0, 0, 0], [x, 0, 0], [0, y, z]];
  vertices.flat().forEach((value, i) => view.setFloat32(84 + 12 + i * 4, value, true));
  return bytes;
}
