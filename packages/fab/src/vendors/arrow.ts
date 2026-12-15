import { z } from "zod";
import { defineVendor, VendorError } from "../vendor.js";
import { credential, request } from "./api.js";

const login = "FAB_ARROW_LOGIN";
const key = "FAB_ARROW_API_KEY";
const docs = "https://developers.arrow.com/api/index.php/site/page?view=v4isSearchToken";
const part = z.object({
  partNum: z.string().min(1), manufacturer: z.object({ mfrName: z.string() }),
  desc: z.string().nullish(), resources: z.array(z.object({ type: z.string(), uri: z.string() })).optional(),
});
const payload = z.object({
  itemserviceresult: z.object({
    transactionArea: z.array(z.object({ response: z.object({ success: z.boolean() }) })).nonempty(),
    data: z.array(z.object({ PartList: z.array(part) })),
  }),
});

export const arrow = defineVendor({
  id: "arrow", name: "Arrow", url: "https://www.arrow.com/",
  access: { kind: "restricted", docs, env: [login, key], gate: "Requires Pricing & Availability access." },
  capabilities: {
    processes: ["catalog-parts"], materials: [], fileFormats: [], source: docs, retrieved: "2026-12-14",
  },
  async searchParts({ query, limit }, ctx) {
    const url = new URL("https://api.arrow.com/itemservice/v4/en/search/token");
    const rows = Math.min(limit, 25);
    url.search = new URLSearchParams({
      login: credential(ctx, login), apikey: credential(ctx, key), search_token: query, rows: String(rows),
    }).toString();
    const { itemserviceresult: result } = await request(ctx, url, payload, { cache: "no-store" } as RequestInit);
    if (result.transactionArea.some(t => !t.response.success)) {
      throw new VendorError("rejected", "Arrow rejected the search.");
    }
    return result.data.flatMap(d => d.PartList).slice(0, rows).map(p => ({
      partNumber: p.partNum, manufacturer: p.manufacturer.mfrName, description: p.desc ?? "",
      url: p.resources?.find(r => r.type === "cloud_part_detail" && r.uri.startsWith("https://www.arrow.com/"))?.uri
        ?? "https://www.arrow.com/en/products/search?q=" + encodeURIComponent(p.partNum),
    }));
  },
});
