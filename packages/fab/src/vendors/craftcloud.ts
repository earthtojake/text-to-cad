import { defineVendor } from "../vendor.js";

export const craftcloud = defineVendor({
  id: "craftcloud",
  name: "Craftcloud",
  url: "https://craftcloud3d.com/",
  quoteUrl: "https://craftcloud3d.com/en/upload",
  access: {
    kind: "restricted", env: [],
    docs: "https://swagger.craftcloud3d.com/",
    gate: "Pricing requires model IDs. Public file submission contract unverified.",
  },
  capabilities: {
    processes: ["3d-printing"],
    materials: ["SLS Nylon PA12"],
    fileFormats: ["step", "stl", "obj", "3mf"],
    tolerances: "SLS Nylon PA12 ±0.3% (lower limit of ±0.3 mm)",
    maxSize: "SLS Nylon PA12 700 × 380 × 580 mm",
    source: "https://craftcloud3d.com/en/material-guide/sls-nylon-pa12",
    retrieved: "2026-12-14",
  },
});
