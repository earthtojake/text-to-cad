import { z } from "zod";
import { defineVendor } from "../vendor.js";
import { credential, request } from "./api.js";

const tenant = "FAB_TRACEPARTS_TENANT_UID";
const key = "FAB_TRACEPARTS_API_KEY";
const catalog = "FAB_TRACEPARTS_CATALOG";
const docs = "https://developers.traceparts.com/reference/get_v2-search-partnumber-availability";
const base = "https://api-gateway.traceparts.com/v2";

export const traceparts = defineVendor({
  id: "traceparts", name: "TraceParts", url: "https://www.traceparts.com/",
  access: {
    kind: "restricted", docs, env: [tenant, key, catalog],
    gate: "Requires a validated tenant and supplier catalog. Search by exact part number.",
  },
  capabilities: {
    processes: ["catalog-parts"], materials: [], fileFormats: [], source: docs, retrieved: "2026-12-14",
  },
  async searchParts({ query }, ctx) {
    const label = credential(ctx, catalog);
    const auth = await request(ctx, base + "/RequestToken", z.object({ token: z.string().min(1) }), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tenantUid: credential(ctx, tenant), apiKey: credential(ctx, key) }),
    });
    const url = new URL(base + "/Search/PartNumber/Availability");
    url.search = new URLSearchParams({ partNumber: query, catalog: label }).toString();
    const match = await request(ctx, url, z.object({
      partNumber: z.string().min(1), partFamilyCode: z.string().nullish(),
    }), { headers: { Authorization: "Bearer " + auth.token } });
    return [{
      partNumber: match.partNumber, manufacturer: "", description: "TraceParts catalog " + label,
      url: "https://www.traceparts.com/",
      ...(match.partFamilyCode && { specs: { "Part family": match.partFamilyCode } }),
    }];
  },
});
