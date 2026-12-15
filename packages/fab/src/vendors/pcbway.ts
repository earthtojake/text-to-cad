import { defineVendor } from "../vendor.js";

export const pcbway = defineVendor({
  id: "pcbway",
  name: "PCBWay",
  url: "https://www.pcbway.com/",
  quoteUrl: "https://www.pcbway.com/rapid-prototyping/manufacture/",
  access: {
    kind: "restricted", env: [],
    docs: "https://api-partner.pcbway.com/Help",
    gate: "Partner approval required. PCB quotation does not cover these CAD uploads.",
  },
  capabilities: {
    processes: ["cnc-machining", "3d-printing"],
    materials: ["Aluminum"],
    fileFormats: ["step", "iges", "stl", "obj", "3mf"],
    source: "https://www.pcbway.com/rapid-prototyping/manufacture/",
    retrieved: "2026-12-14",
  },
});
