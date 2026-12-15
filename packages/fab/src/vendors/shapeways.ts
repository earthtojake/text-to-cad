import { z } from "zod";
import { defineVendor, type Capabilities } from "../vendor.js";
import { credential, request, token } from "./api.js";

const client = "FAB_SHAPEWAYS_CLIENT_ID";
const secret = "FAB_SHAPEWAYS_CLIENT_SECRET";
const docs = "https://developers.shapeways.com/quick-start";
const capabilities: Capabilities = {
  processes: ["3d-printing"], fileFormats: ["stl"], materials: ["White Natural Versatile Plastic"],
  source: docs, retrieved: "2026-12-14",
};

export const shapeways = defineVendor({
  id: "shapeways", name: "Shapeways", url: "https://www.shapeways.com/",
  access: { kind: "api", docs, env: [client, secret] }, capabilities,
  async getCapabilities(ctx) {
    const bearer = await token(ctx, "https://api.shapeways.com/oauth2/token",
      credential(ctx, client), credential(ctx, secret));
    const response = await request(ctx, "https://api.shapeways.com/materials/v1", z.object({
      result: z.literal("success"), Materials: z.record(z.string(), z.object({ title: z.string() })),
    }), { headers: { Authorization: "Bearer " + bearer, "Content-Type": "application/json" } });
    return { ...capabilities, materials: Object.values(response.Materials).map(m => m.title) };
  },
});
