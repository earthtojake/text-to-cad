import { z } from "zod";
import { defineVendor, VendorError, type Capabilities, type VendorContext } from "../vendor.js";
import { request } from "./api.js";

const base = "https://www.sculpteo.com/en";
const geometry = { unit: "mm", scale: "1" };
const catalog = base + "/api/material/list/";
const capabilities: Capabilities = {
  processes: ["3d-printing"], fileFormats: ["stl"],
  materials: ["white_plastic", "black_plastic", "high_detailed_resin"],
  source: catalog, retrieved: "2026-12-14",
};

function materials(ctx: VendorContext) {
  return request(ctx, catalog, z.array(z.object({
    id: z.string().min(1), name: z.string().min(1),
  })).nonempty());
}

const money = z.union([z.number(), z.string().regex(/^\d+(\.\d+)?$/).transform(Number)])
  .pipe(z.number().positive());
const price = z.object({
  success: z.literal(true),
  price: z.object({ total_cost_raw: money, unit_price_raw: money, has_tax: z.boolean().optional() }),
  warning: z.string().nullish(),
});

export const sculpteo = defineVendor({
  id: "sculpteo", name: "Sculpteo", url: base + "/",
  access: { kind: "api", docs: base + "/developer/webapi/", env: ["FAB_SCULPTEO_ACCEPT_TERMS"] },
  capabilities,
  async getCapabilities(ctx) {
    return { ...capabilities, materials: (await materials(ctx)).map(m => m.id) };
  },
  async quote({ file, quantity, material, finish, process }, ctx) {
    if (ctx.env.FAB_SCULPTEO_ACCEPT_TERMS !== "1") {
      throw new VendorError("auth", "Private uploads require FAB_SCULPTEO_ACCEPT_TERMS=1.");
    }
    if (file.format !== "stl" || finish || (process && process !== "3d-printing")) {
      throw new VendorError("unsupported", "Use a millimetre STL and specify finish via the material ID.");
    }
    if (!material || !Number.isSafeInteger(quantity) || quantity < 1) {
      throw new VendorError("rejected", "Supply a material ID and positive integer quantity.");
    }
    const product = (await materials(ctx)).find(m => m.id === material || m.name === material);
    if (!product) throw new VendorError("unsupported", "Unknown Sculpteo material. Check its live capabilities.");

    const form = new FormData();
    form.set("file", new Blob([new Uint8Array(await file.read())]), "part.stl");
    const fields = { name: "part", share: "0", print_authorization: "0", customizable: "0", ...geometry };
    for (const [key, value] of Object.entries(fields)) form.set(key, value);
    const result = await request(ctx, base + "/upload_design/a/3D/",
      z.union([z.object({ error: z.unknown().refine(v => v != null) }),
        z.object({ uuid: z.string().min(1), unit: z.literal("mm"), scale: z.coerce.number().pipe(z.literal(1)) })]),
      { method: "POST", headers: { "X-Requested-With": "XMLHttpRequest" }, body: form });
    if ("error" in result) throw new VendorError("rejected", "Sculpteo rejected the upload.");

    return priceDesign({ uuid: result.uuid, quantity, material: product.id }, ctx);
  },
});

export async function priceDesign(
  { uuid, quantity, material }: { uuid: string; quantity: number; material: string },
  ctx: VendorContext,
) {
  const url = new URL(base + "/api/design/3D/price_by_uuid/");
  url.search = new URLSearchParams({
    uuid, quantity: String(quantity), ...geometry, currency: "USD", productname: material,
  }).toString();
  const response = await request(ctx, url, z.object({
    error: z.object({ id: z.number() }), body: z.unknown(), warning: z.string().nullish(),
  }));
  if (response.error.id !== 0) throw new VendorError("rejected", "Sculpteo could not price the design.");
  const parsed = price.safeParse(response.body);
  if (!parsed.success) throw new VendorError("vendor-failure", "No confirmed Sculpteo price.");
  const { price: amounts, warning } = parsed.data;
  const notes = [`Sculpteo ${material}, STL in mm at scale 1.`];
  for (const note of [warning, response.warning]) if (note) notes.push(note);
  return {
    quantity, currency: "USD", total: amounts.total_cost_raw, unitPrice: amounts.unit_price_raw, notes,
    excludes: amounts.has_tax === false ? ["shipping", "tax"] : ["shipping"],
  };
}
