import { defineVendor } from "../vendor.js";

export const sendcutsend = defineVendor({
  id: "sendcutsend",
  name: "SendCutSend",
  url: "https://sendcutsend.com/",
  quoteUrl: "https://app.sendcutsend.com/customer",
  access: { kind: "manual", reason: "CAD add-ins and web quotes only." },
  capabilities: {
    processes: ["laser-cutting", "waterjet-cutting", "cnc-routing"],
    materials: ["Aluminum", "Steel", "Acrylic", "Rubber", "Wood"],
    fileFormats: ["step", "dxf", "ai", "dwg", "eps"],
    tolerances: "±0.005″ on laser-cut and CNC routed parts, ±0.009″ on the waterjet.",
    maxSize: "2024 T3 Aluminum .025″, instant quote 56″ x 44″, custom quote 119″ x 59″",
    source: "https://sendcutsend.com/services/sheet-cutting/",
    retrieved: "2026-12-14",
  },
});
