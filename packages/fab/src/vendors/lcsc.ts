import { defineVendor } from "../vendor.js";

const docs = "https://www.lcsc.com/agent/list?urlKey=list";

export const lcsc = defineVendor({
  id: "lcsc", name: "LCSC", url: "https://www.lcsc.com/",
  access: {
    kind: "restricted", docs, env: [],
    gate: "LCSC reviews applications. Search response schema unverified. Use the catalog.",
  },
  capabilities: {
    processes: ["catalog-parts"], fileFormats: [], materials: [], source: docs, retrieved: "2026-12-14",
  },
});
