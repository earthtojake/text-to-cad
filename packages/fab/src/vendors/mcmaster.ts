import { defineVendor } from "../vendor.js";

export const mcmaster = defineVendor({
  id: "mcmaster",
  name: "McMaster-Carr",
  url: "https://www.mcmaster.com/",
  access: {
    kind: "restricted", env: [],
    docs: "https://www.mcmaster.com/help/api/",
    gate: "Approved product subscriptions and client certificate required. No documented keyword search.",
  },
  capabilities: {
    processes: ["catalog-parts"],
    materials: [],
    fileFormats: [],
    source: "https://www.mcmaster.com/help/api/",
    retrieved: "2026-12-14",
  },
});
