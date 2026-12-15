import { z } from "zod";
import { defineVendor, VendorError } from "../vendor.js";
import { credential, request } from "./api.js";

const client = "FAB_NEXAR_CLIENT_ID";
const secret = "FAB_NEXAR_CLIENT_SECRET";
const docs = "https://support.nexar.com/support/solutions/articles/101000472564-query-templates";
const search = `query Components($q: String!, $limit: Int!) {
  supSearch(q: $q, limit: $limit) {
    results { part { mpn manufacturer { name } shortDescription octopartUrl } }
  }
}`;
const result = z.object({
  part: z.object({
    mpn: z.string().min(1), manufacturer: z.object({ name: z.string() }),
    shortDescription: z.string().nullish(), octopartUrl: z.url({ protocol: /^https$/ }),
  }),
});

export const nexar = defineVendor({
  id: "nexar", name: "Octopart via Nexar", url: "https://octopart.com/",
  access: { kind: "api", docs, env: [client, secret] },
  capabilities: {
    processes: ["catalog-parts"], materials: [], fileFormats: [], source: docs, retrieved: "2026-12-14",
  },
  async searchParts({ query, limit }, ctx) {
    const auth = await request(ctx, "https://identity.nexar.com/connect/token",
      z.object({ access_token: z.string().min(1) }), {
        method: "POST", body: new URLSearchParams({
          grant_type: "client_credentials", client_id: credential(ctx, client),
          client_secret: credential(ctx, secret), scope: "supply.domain",
        }),
      });
    const response = await request(ctx, "https://api.nexar.com/graphql", z.object({
      errors: z.array(z.unknown()).optional(),
      data: z.object({ supSearch: z.object({ results: z.array(result) }) }).nullish(),
    }), {
      method: "POST", headers: { Authorization: "Bearer " + auth.access_token, "Content-Type": "application/json" },
      body: JSON.stringify({ query: search, variables: { q: query, limit: Math.min(limit, 100) } }),
    });
    if (response.errors?.length || !response.data) throw new VendorError("rejected", "Nexar search failed.");
    return response.data.supSearch.results.slice(0, limit).map(({ part }) => ({
      partNumber: part.mpn, manufacturer: part.manufacturer.name,
      description: part.shortDescription ?? "", url: part.octopartUrl,
    }));
  },
});
