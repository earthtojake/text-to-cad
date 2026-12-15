import { z } from "zod";
import { defineVendor, VendorError } from "../vendor.js";
import { credential, request } from "./api.js";

const key = "FAB_ELEMENT14_API_KEY";
const docs = "https://partner.element14.com/docs/Product_Search_API_REST__Description";
const product = z.object({
  sku: z.string().min(1), displayName: z.string(), brandName: z.string(),
  translatedManufacturerPartNumber: z.string().min(1),
  productURL: z.url({ protocol: /^https$/ }).optional(),
});

export const element14 = defineVendor({
  id: "element14", name: "Newark / Farnell", url: "https://www.newark.com/",
  access: { kind: "api", docs, env: [key] },
  capabilities: {
    processes: ["catalog-parts"], materials: [], fileFormats: [], source: docs, retrieved: "2026-12-14",
  },
  async searchParts({ query, limit }, ctx) {
    const store = ctx.env.FAB_ELEMENT14_STORE || "www.newark.com";
    if (store !== "www.newark.com" && store !== "uk.farnell.com") {
      throw new VendorError("unsupported", "Select www.newark.com or uk.farnell.com.");
    }
    const url = new URL("https://api.element14.com/catalog/products");
    url.search = new URLSearchParams({
      term: "any:" + query, "storeInfo.id": store, "resultsSettings.offset": "0",
      "resultsSettings.numberOfResults": String(limit), "resultsSettings.responseGroup": "small",
      "callInfo.responseDataFormat": "json", "callInfo.apiKey": credential(ctx, key),
    }).toString();
    const data = await request(ctx, url, z.object({
      keywordSearchReturn: z.object({ numberOfResults: z.number(), products: z.array(product).optional() }),
    }));
    const { numberOfResults, products } = data.keywordSearchReturn;
    if (numberOfResults > 0 && !products) throw new VendorError("vendor-failure", "Missing element14 products.");
    return (products ?? []).slice(0, limit).map(p => ({
      manufacturer: p.brandName, description: p.displayName, vendorPartNumber: p.sku,
      partNumber: p.translatedManufacturerPartNumber,
      url: p.productURL ?? "https://" + store + "/search?st=" + encodeURIComponent(p.sku),
    }));
  },
});
