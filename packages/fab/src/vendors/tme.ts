import { z } from "zod";
import { defineVendor, VendorError } from "../vendor.js";
import { credential, request } from "./api.js";

const token = "FAB_TME_TOKEN";
const secret = "FAB_TME_APP_SECRET";
const docs = "https://developers.tme.eu/en/api-doc/v2";
const product = z.object({
  symbol: z.string().min(1),
  manufacturer_symbols: z.array(z.string()).nullish(),
  manufacturer: z.object({ name: z.string() }).nullish(),
  description: z.string().nullish(),
});

export const tme = defineVendor({
  id: "tme", name: "TME", url: "https://www.tme.eu/en/",
  access: { kind: "api", docs, env: [token, secret] },
  capabilities: {
    processes: ["catalog-parts"], materials: [], fileFormats: [], source: docs, retrieved: "2026-12-14",
  },
  async searchParts({ query, limit }, ctx) {
    const phrase = query.trim();
    if (phrase.length < 2 || phrase.length > 40) {
      throw new VendorError("rejected", "TME accepts search phrases of 2–40 characters.");
    }
    const basic = Buffer.from(credential(ctx, token) + ":" + credential(ctx, secret)).toString("base64");
    const auth = await request(ctx, "https://api.tme.eu/auth/token", z.object({ access_token: z.string().min(1) }), {
      method: "POST", headers: { Authorization: "Basic " + basic },
      body: new URLSearchParams({ grant_type: "client_credentials" }),
    });
    const url = new URL("https://api.tme.eu/products/search");
    url.search = new URLSearchParams({ "scope[]": "products", phrase, limit: String(Math.min(100, limit)) }).toString();
    const response = await request(ctx, url, z.object({
      status: z.literal("OK"),
      data: z.object({ products: z.object({ elements: z.array(product) }) }),
    }), { headers: { Authorization: "Bearer " + auth.access_token, "Accept-Language": "en" } });
    return response.data.products.elements.slice(0, limit).map(p => ({
      partNumber: p.manufacturer_symbols?.[0] || p.symbol, vendorPartNumber: p.symbol,
      manufacturer: p.manufacturer?.name ?? "", description: p.description ?? "",
      url: "https://www.tme.eu/en/katalog/?search=" + encodeURIComponent(p.symbol),
    }));
  },
});
