import { z } from "zod";
import { defineVendor, VendorError, type VendorContext } from "../vendor.js";
import { credential, request } from "./api.js";

const key = "FAB_MOUSER_API_KEY";
const docs = "https://api.mouser.com/api/docs/V1";
const part = z.object({
  Manufacturer: z.string(), ManufacturerPartNumber: z.string().min(1),
  MouserPartNumber: z.string(), Description: z.string(), ProductDetailUrl: z.url({ protocol: /^https$/ }),
  AvailabilityInStock: z.string().regex(/^\d+$/).transform(Number).pipe(z.int()).nullish().catch(undefined),
});

function endpoint(ctx: VendorContext, path: string) {
  const url = new URL("https://api.mouser.com/api/v1/" + path);
  url.searchParams.set("apiKey", credential(ctx, key));
  return url;
}

export const mouser = defineVendor({
  id: "mouser", name: "Mouser", url: "https://www.mouser.com/",
  access: {
    kind: "restricted", docs, env: [key],
    gate: "Enable the relevant Search or Order History API in My Mouser.",
  },
  capabilities: {
    processes: ["catalog-parts"], fileFormats: [], materials: [], source: docs, retrieved: "2026-12-14",
  },
  async searchParts({ query, limit }, ctx) {
    if (!query.trim() || !Number.isInteger(limit) || limit < 1) {
      throw new VendorError("rejected", "Provide a keyword and positive limit.");
    }
    const records = Math.min(limit, 50);
    const response = await request(ctx, endpoint(ctx, "search/keyword"), z.object({
      Errors: z.array(z.unknown()).nullish(),
      SearchResults: z.object({ Parts: z.array(part) }).nullish(),
    }), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ SearchByKeywordRequest: { keyword: query, records, startingRecord: 0 } }),
    });
    if (response.Errors?.length) throw new VendorError("rejected", "Mouser rejected this search.");
    if (!response.SearchResults) throw new VendorError("vendor-failure", "Missing Mouser results.");
    return response.SearchResults.Parts.slice(0, records).map(p => ({
      manufacturer: p.Manufacturer, partNumber: p.ManufacturerPartNumber, vendorPartNumber: p.MouserPartNumber,
      description: p.Description, url: p.ProductDetailUrl,
      ...(p.AvailabilityInStock != null && { stock: p.AvailabilityInStock }),
    }));
  },
  async getOrderStatus(orderId, ctx) {
    const url = endpoint(ctx, "orderhistory/salesOrderNumber");
    url.searchParams.set("salesOrderNumber", orderId);
    const order = await request(ctx, url, z.object({
      SalesOrderId: z.literal(orderId), OrderStatusName: z.string().min(1),
    }));
    return { orderId, status: order.OrderStatusName };
  },
});
