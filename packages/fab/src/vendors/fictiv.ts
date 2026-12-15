import { defineVendor } from "../vendor.js";

export const fictiv = defineVendor({
  id: "fictiv",
  name: "Fictiv",
  url: "https://www.fictiv.com/",
  quoteUrl: "https://www.fictiv.com/capabilities/cnc-machining-services/cnc-turning",
  access: { kind: "manual", reason: "Request a CNC turning quote through the web platform." },
  capabilities: {
    processes: ["cnc-machining"],
    materials: ["Aluminum", "Stainless Steel"],
    fileFormats: ["step"],
    source: "https://www.fictiv.com/capabilities/cnc-machining-services/cnc-turning",
    retrieved: "2026-12-14",
  },
});
