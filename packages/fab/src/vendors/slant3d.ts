import { z } from "zod";
import { defineVendor, VendorError, type Capabilities, type VendorContext } from "../vendor.js";
import { credential, request } from "./api.js";

const base = "https://slant3dapi.com/v2/api";
const key = "FAB_SLANT3D_API_KEY";
const caps: Capabilities = {
  processes: ["3d-printing"], materials: ["PLA", "PETG", "OPM"], fileFormats: ["stl"],
  source: base + "/openapi.json", retrieved: "2026-12-14",
};

function headers(ctx: VendorContext) {
  return { Authorization: "Bearer " + credential(ctx, key) };
}

export const slant3d = defineVendor({
  id: "slant3d", name: "Slant 3D", url: "https://www.slant3d.com/",
  access: { kind: "api", docs: caps.source, env: [key] }, capabilities: caps,
  async getCapabilities(ctx) {
    const response = await request(ctx, base + "/filaments", z.object({
      success: z.literal(true),
      data: z.array(z.object({ name: z.string().min(1), available: z.boolean().optional() })),
    }), { headers: headers(ctx) });
    return { ...caps, materials: response.data.filter(f => f.available !== false).map(f => f.name) };
  },
  async getOrderStatus(orderId, ctx) {
    if (!/^SLANT_[a-zA-Z0-9]+$/.test(orderId)) throw new VendorError("rejected", "Expected SLANT_ order ID.");
    // POST on this same resource charges the customer.
    const response = await request(ctx, base + "/orders/" + orderId, z.object({
      success: z.literal(true),
      data: z.object({ order: z.object({ publicId: z.literal(orderId), status: z.string().min(1) }) }),
    }), { method: "GET", headers: headers(ctx) });
    return { orderId, status: response.data.order.status };
  },
});
