import { z } from "zod";
import { defineVendor, VendorError, type Capabilities, type Finding } from "../vendor.js";
import { request } from "./api.js";

const api = "https://app.oshcut.com/api";
const capabilities: Capabilities = {
  processes: ["laser-cutting", "sheet-metal-forming"], fileFormats: ["step", "dxf", "iges", "svg", "ai"],
  materials: ["Stainless Steel", "Brass and Bronze", "Steel", "Aluminum", "Copper", "Nickel"],
  tolerances: '+/- 0.005" for most materials and thicknesses',
  maxSize: "119 × 59 in (sheet)", source: api + "/capabilities", retrieved: "2026-12-14",
};

const summary = z.object({
  manufacturable: z.boolean(),
  findings: z.array(z.object({
    severity: z.enum(["error", "warning", "info"]), key: z.string(), title: z.string(),
    detail: z.string().nullish(),
  })),
});

export const oshcut = defineVendor({
  id: "oshcut", name: "OSH Cut", url: "https://www.oshcut.com/", quoteUrl: "https://app.oshcut.com/",
  access: { kind: "api", docs: api + "/docs", env: ["FAB_OSHCUT_ALLOW_UPLOAD"] },
  capabilities,
  async getCapabilities(ctx) {
    const data = await request(ctx, api + "/v2/materials", z.object({
      materialSheets: z.array(z.object({
        id: z.number(), material_id: z.number(), thickness: z.number(), enabled: z.number(),
      })),
      materialTypes: z.array(z.object({ material_id: z.number(), name: z.string() })),
    }));
    const names = new Map(data.materialTypes.map(t => [t.material_id, t.name]));
    const materials = data.materialSheets.filter(s => s.enabled && names.has(s.material_id))
      .map(s => `${s.id}: ${names.get(s.material_id)} (${s.thickness} in)`);
    return { ...capabilities, materials, source: api + "/v2/materials" };
  },
  async checkManufacturability({ file, material, process }, ctx) {
    if (ctx.env.FAB_OSHCUT_ALLOW_UPLOAD !== "1") {
      throw new VendorError("auth", "Set FAB_OSHCUT_ALLOW_UPLOAD=1 for remote sheet checks.");
    }
    if (!capabilities.fileFormats.includes(file.format) || (process && !capabilities.processes.includes(process))) {
      throw new VendorError("unsupported", "Select a supported sheet process and CAD format.");
    }
    const id = material?.match(/^([1-9]\d*)(?:: .+)?$/)?.[1];
    if (!id) throw new VendorError("rejected", "Specify the numeric OSH Cut sheet ID from live capabilities.");
    const body = new FormData();
    body.set("materialId", id);
    body.set("summary", "true");
    body.set("units", "mm");
    body.set("file", new Blob([new Uint8Array(await file.read())]), "part." + file.format);
    const response = await request({
      ...ctx,
      async fetch(input, init) {
        const res = await ctx.fetch(input, init);
        if (!res.ok) return res;
        // The documented stream ends in a single JSON line after progress messages.
        return new Response((await res.text()).trim().split("\n").at(-1));
      },
    }, api + "/dfm_check", summary, {
      method: "POST", headers: { "X-Requested-By": "oshcut" }, body,
    });
    const findings: Finding[] = response.findings.map(f => ({
      severity: f.severity, code: f.key, message: [f.title, f.detail].filter(Boolean).join(". "),
    }));
    if (!response.manufacturable && !findings.some(f => f.severity === "error")) {
      findings.push({ severity: "error", code: "not-manufacturable", message: "OSH Cut rejected this design." });
    }
    return findings;
  },
});
