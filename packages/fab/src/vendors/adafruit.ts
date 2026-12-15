import { z } from "zod";
import { defineVendor, VendorError, type VendorContext } from "../vendor.js";
import { request } from "./api.js";

const docs = "https://www.adafruit.com/products_api";
const permission = "FAB_ADAFRUIT_APPROVED";
const contact = "FAB_ADAFRUIT_CONTACT";
const rows = z.array(z.object({
  product_id: z.string(), product_name: z.string(), product_mpn: z.string(),
  product_manufacturer: z.string().nullish(), product_url: z.string(),
  discontinue_status: z.string(),
}));

// Share one refresh across simultaneous searches using the same transport.
const cache = new WeakMap<typeof fetch, { expires: number; pending: Promise<z.infer<typeof rows>> }>();

function catalog(ctx: VendorContext) {
  if (ctx.env[permission] !== "1") throw new VendorError("auth", "Adafruit content permission required.");
  const email = z.email().safeParse(ctx.env[contact]);
  if (!email.success) throw new VendorError("auth", "Provide an Adafruit integration contact email.");
  const current = cache.get(ctx.fetch);
  if (current && current.expires > Date.now()) return current.pending;
  const pending = request(ctx, "https://www.adafruit.com/api/products", rows, {
    headers: { "User-Agent": `fab/0.1 (${email.data})` },
  });
  const entry = { expires: Date.now() + 60 * 60_000, pending };
  cache.set(ctx.fetch, entry);
  // Back off after failure, including when a request gets cancelled.
  void pending.catch(() => { entry.expires = Date.now() + 60_000; });
  return pending;
}

export const adafruit = defineVendor({
  id: "adafruit", name: "Adafruit", url: "https://www.adafruit.com/",
  access: {
    kind: "restricted", docs, env: [permission, contact],
    gate: "Obtain Adafruit permission for non-store use and provide a contact email.",
  },
  capabilities: {
    processes: ["catalog-parts"], materials: [], fileFormats: [], source: docs, retrieved: "2026-12-14",
  },
  async searchParts({ query, limit }, ctx) {
    const words = query.toLowerCase().trim().split(/\s+/);
    const data = await catalog(ctx);
    return data.filter(p => {
      if (p.discontinue_status !== "None" || !p.product_url.startsWith("https://www.adafruit.com/")) return false;
      const text = [p.product_name, p.product_mpn, p.product_manufacturer].join(" ").toLowerCase();
      return query === p.product_id || words.every(word => text.includes(word));
    }).slice(0, limit).map(p => ({
      partNumber: p.product_mpn, vendorPartNumber: p.product_id, manufacturer: p.product_manufacturer ?? "",
      description: p.product_name + " (Data from Adafruit)", url: p.product_url,
    }));
  },
});
