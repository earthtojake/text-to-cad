import { z } from "zod";
import { defineVendor, VendorError } from "../vendor.js";
import { credential, request } from "./api.js";

const apiKey = "FAB_MACROFAB_API_KEY";

export const macrofab = defineVendor({
  id: "macrofab", name: "MacroFab", url: "https://www.macrofab.com/",
  access: {
    kind: "api", docs: "https://apidocs.macrofab.com/reference/get_api-v2-order-order-id", env: [apiKey],
  },
  capabilities: {
    processes: ["pcb-assembly"], materials: [], fileFormats: ["zip"],
    source: "https://www.macrofab.com/lp/competitive-advantage", retrieved: "2026-12-14",
  },
  async getOrderStatus(orderId, ctx) {
    if (!/^[\w-]+$/.test(orderId)) throw new VendorError("rejected", "Invalid MacroFab order ID.");
    const data = await request(ctx, "https://api.macrofab.com/api/v2/order/" + orderId, z.object({
      order: z.object({ order_id: z.literal(orderId), status: z.string().min(1) }),
    }), { headers: { Accept: "application/json", "X-MacroFab-API-Key": credential(ctx, apiKey) } });
    return { orderId, status: data.order.status };
  },
});
