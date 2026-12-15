import { z } from "zod";
import { defineVendor, VendorError } from "../vendor.js";
import { credential, request, token } from "./api.js";

const docs = "https://developer.digikey.com/products/product-information-v4/productsearch/keywordsearch";
const client = "FAB_DIGIKEY_CLIENT_ID";
const secret = "FAB_DIGIKEY_CLIENT_SECRET";
const product = z.object({
  ManufacturerProductNumber: z.string().min(1),
  Manufacturer: z.object({ Name: z.string() }),
  Description: z.object({ ProductDescription: z.string() }),
  ProductUrl: z.url({ protocol: /^https$/ }),
  QuantityAvailable: z.number().int().nonnegative().nullish(),
});

export const digikey = defineVendor({
  id: "digikey", name: "DigiKey", url: "https://www.digikey.com/",
  access: { kind: "api", docs, env: [client, secret] },
  capabilities: {
    processes: ["catalog-parts"], fileFormats: [], materials: [], source: docs, retrieved: "2026-12-14",
  },
  async searchParts({ query, limit }, ctx) {
    if (!query.trim() || query.length > 250 || !Number.isInteger(limit) || limit < 1) {
      throw new VendorError("rejected", "DigiKey needs a keyword of 1–250 characters and a positive limit.");
    }
    const id = credential(ctx, client);
    const bearer = await token(ctx, "https://api.digikey.com/v1/oauth2/token", id, credential(ctx, secret));
    const count = Math.min(limit, 50);
    const response = await request(ctx, "https://api.digikey.com/products/v4/search/keyword",
      z.object({ Products: z.array(product), ExactMatches: z.array(product).nullish() }), {
        method: "POST",
        headers: {
          "X-DIGIKEY-Client-Id": id, Authorization: "Bearer " + bearer, "Content-Type": "application/json",
        },
        body: JSON.stringify({ Keywords: query, Limit: count, Offset: 0 }),
      });
    const parts = response.Products.length ? response.Products : response.ExactMatches ?? [];
    return parts.slice(0, count).map(p => ({
      manufacturer: p.Manufacturer.Name, partNumber: p.ManufacturerProductNumber,
      description: p.Description.ProductDescription, url: p.ProductUrl,
      ...(p.QuantityAvailable != null && { stock: p.QuantityAvailable }),
    }));
  },
});
