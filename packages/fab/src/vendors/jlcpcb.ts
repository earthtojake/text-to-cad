import { defineVendor } from "../vendor.js";

export const jlcpcb = defineVendor({
  id: "jlcpcb",
  name: "JLCPCB",
  url: "https://jlcpcb.com/",
  quoteUrl: "https://cart.jlcpcb.com/",
  access: {
    kind: "restricted", env: [],
    docs: "https://api.jlcpcb.com/",
    gate: "Apply for developer access. Submit Gerbers in a ZIP for manual PCB pricing.",
  },
  capabilities: {
    processes: ["pcb-fabrication"],
    materials: ["FR-4", "Aluminum", "Copper"],
    fileFormats: ["zip"],
    maxSize: "FR4(2-layer): 670 × 600 mm (thickness ≥ 0.8 mm)",
    source: "https://jlcpcb.com/capabilities/Capabilities%2C/",
    retrieved: "2026-12-14",
  },
});
