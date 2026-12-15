import { z } from "zod";
import { defineVendor, type Capabilities } from "../vendor.js";
import { credential, request } from "./api.js";

const client = "FAB_MATERIALISE_CLIENT_ID";
const secret = "FAB_MATERIALISE_CLIENT_SECRET";
const host = "https://api.onsite.materialise.com";
const caps: Capabilities = {
  processes: ["3d-printing"], fileFormats: ["stl"], materials: [],
  source: "https://www.materialise.com/en/industrial/3d-printing-services/online-3d-printing",
  retrieved: "2026-12-14",
};

export const materialise = defineVendor({
  id: "materialise", name: "Materialise OnSite", url: "https://onsite.materialise.com/",
  access: {
    kind: "restricted", docs: host + "/documentation/index.html", env: [client, secret],
    gate: "Requires OnSite OAuth application credentials with API scope.",
  },
  capabilities: caps,
  async getCapabilities(ctx) {
    const auth = await request(ctx, "https://auth.onsite.materialise.com/connect/token",
      z.object({ access_token: z.string().min(1) }), {
        method: "POST",
        body: new URLSearchParams({
          grant_type: "client_credentials", scope: "API",
          client_id: credential(ctx, client), client_secret: credential(ctx, secret),
        }),
      });
    const technologies = await request(ctx, host + "/v1/technologies", z.array(z.object({
      name: z.string(), materials: z.array(z.object({ name: z.string() })),
    })), { headers: { Authorization: "Bearer " + auth.access_token } });
    return { ...caps, materials: technologies.flatMap(t => t.materials.map(m => t.name + " / " + m.name)) };
  },
});
