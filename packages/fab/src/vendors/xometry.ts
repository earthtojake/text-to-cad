import { defineVendor } from "../vendor.js";

export const xometry = defineVendor({
  id: "xometry",
  name: "Xometry",
  url: "https://www.xometry.com/",
  quoteUrl: "https://www.xometry.com/capabilities/cnc-machining-service/cnc-milling-service/",
  access: { kind: "manual", reason: "Use the Instant Quoting Engine." },
  capabilities: {
    processes: ["cnc-machining"],
    materials: ["Aluminum", "Steel", "Stainless Steel", "Brass"],
    fileFormats: ["step", "iges"],
    tolerances: "Metals ±.005” (±0.127 mm), plastics and composites ±0.010”",
    maxSize: "Milled parts up to 80” x 48” x 24” (2,032 x 1,219 x 610 mm).",
    maxSizeMm: [2032, 1219, 610],
    source: "https://www.xometry.com/capabilities/cnc-machining-service/cnc-milling-service/",
    retrieved: "2026-12-14",
  },
});
