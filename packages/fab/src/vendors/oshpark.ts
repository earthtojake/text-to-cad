import { defineVendor } from "../vendor.js";

export const oshpark = defineVendor({
  id: "oshpark", name: "OSH Park", url: "https://oshpark.com/",
  access: { kind: "api", docs: "https://oshpark.com/developer", env: [] },
  capabilities: {
    processes: ["pcb-fabrication"], fileFormats: ["zip"], materials: ["175Tg FR4"],
    tolerances: "2-layer drill size max +/- 2.5mil (0.0635mm)",
    source: "https://docs.oshpark.com/services/two-layer/", retrieved: "2026-12-14",
  },
});
