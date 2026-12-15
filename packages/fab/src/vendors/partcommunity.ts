import { defineVendor } from "../vendor.js";

export const partcommunity = defineVendor({
  id: "partcommunity", name: "PARTcommunity / CADENAS", url: "https://b2b.partcommunity.com/",
  access: {
    kind: "restricted", docs: "https://status.cadenas.de/", env: [],
    gate: "CADENAS lists service APIs. No public part search integration contract verified.",
  },
  capabilities: {
    processes: ["catalog-parts"], fileFormats: [], materials: [],
    source: "https://webassistants.partcommunity.com/23d-libs/smc_jp_assistant/gui/help/help_english.htm",
    retrieved: "2026-12-14",
  },
});
