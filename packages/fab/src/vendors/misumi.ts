import { defineVendor } from "../vendor.js";

export const misumi = defineVendor({
  id: "misumi", name: "MISUMI", url: "https://us.misumi-ec.com/",
  access: {
    kind: "restricted", docs: "https://www.misumi.co.jp/news/press_260630", env: [],
    gate: "Partner catalog integration. Configure dimensions and check price on the regional site.",
  },
  capabilities: {
    processes: ["catalog-parts"], fileFormats: [], materials: [],
    source: "https://us.misumi-ec.com/service/eprocurement/", retrieved: "2026-12-14",
  },
});
