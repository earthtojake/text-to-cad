import { defineVendor } from "../vendor.js";

export const protolabs = defineVendor({
  id: "protolabs",
  name: "Protolabs",
  url: "https://www.protolabs.com/",
  quoteUrl: "https://buildit.protolabs.com/?getaquote=true&lang=en-US",
  access: { kind: "manual", reason: "Interactive quote via web upload." },
  capabilities: {
    processes: ["cnc-machining", "3d-printing", "metal-3d-printing"],
    materials: ["Aluminum 2024", "Aluminum 6061", "Aluminum 7075", "Titanium (6Al-4V)", "Stainless Steel 316"],
    fileFormats: ["step", "iges", "stl"],
    tolerances: "Aluminum milling ±0.005 in., SLS ±0.010 in.",
    maxSize: "Two-sided aluminum milling 22 in. x 14 in. x 3.75 in., SLS 19 in. x 19 in. x 17 in.",
    source: "https://www.protolabs.com/help-center/basic-design-guidelines/",
    retrieved: "2026-12-14",
  },
});
