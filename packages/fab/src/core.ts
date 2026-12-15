/**
 * Everything fab does, with no command line in it. `cli.ts` is a thin shell over
 * this, and a program that wants the behaviour without the command line can call it
 * directly.
 */
import { fitsWithin, InputError, openPartFile, stlBoundingSize, type Size3 } from "./files.js";
import {
  VENDOR_METHODS,
  VendorError,
  type Capabilities,
  type Finding,
  type OrderStatus,
  type Part,
  type PartFile,
  type Process,
  type Quote,
  type Vendor,
  type VendorContext,
  type VendorErrorCode,
  type VendorMethod,
} from "./vendor.js";

export interface FabOptions {
  vendors: readonly Vendor[];
  env: Readonly<Record<string, string | undefined>>;
  fetch?: typeof fetch;
  now?: () => Date;
  /** How long one vendor call may take. Defaults to 60 seconds. */
  timeoutMs?: number;
  /** The command a person runs to sign in to a vendor's website. Defaults to `fab login <id>`. */
  loginCommand?: (vendorId: string) => string;
}

export interface VendorSummary {
  id: string;
  name: string;
  url: string;
  access: Vendor["access"]["kind"];
  /** Why the vendor is manual or restricted, in a sentence. */
  accessNote?: string;
  docs?: string;
  /** True when fab can call this vendor's API now: it has methods and their credentials are set. */
  configured: boolean;
  missingEnv: readonly string[];
  /** The operations fab can run against this vendor's API. Empty means link only. */
  supports: readonly VendorMethod[];
  processes: readonly Process[];
  fileFormats: Capabilities["fileFormats"];
}

/** Why a vendor call produced no answer. */
export type Failure =
  | { kind: "not-configured"; vendor: string; missingEnv: readonly string[]; docs?: string; message: string }
  /** The vendor's site wants the person signed in. `loginCommand` opens a window where they can. */
  | { kind: "needs-login"; vendor: string; loginCommand: string; message: string }
  | { kind: "error"; vendor: string; code: VendorErrorCode | "timeout"; message: string };

export type QuoteOutcome =
  /** `source` says how the price was read: from the vendor's API, or off its website by browser automation. */
  | ({ kind: "quote"; vendor: string; source: "vendor-api" | "browser"; retrievedAt: string } & Quote)
  | { kind: "handoff"; vendor: string; url: string; message: string }
  | { kind: "skipped"; vendor: string; message: string }
  | Failure;

export interface QuoteInput {
  file: string;
  quantity: number;
  material?: string;
  process?: Process;
  finish?: string;
  /** Vendor ids to ask. Defaults to every vendor that accepts the file. */
  vendors?: readonly string[];
}

export interface ManufacturabilityInput {
  file: string;
  vendor: string;
  material?: string;
  process?: Process;
  /** The part's bounding box in millimetres, when the caller knows it. */
  sizeMm?: Size3;
}

export interface ManufacturabilityReport {
  vendor: string;
  /** `vendor-api` findings come from the vendor. `published-limits` ones from its public spec page. */
  basis: "vendor-api" | "published-limits";
  verdict: "issues-found" | "no-issues-found";
  findings: readonly Finding[];
  source?: string;
}

export type PartSearchOutcome = { kind: "parts"; vendor: string; parts: readonly Part[] } | Failure;

const DEFAULT_TIMEOUT_MS = 60_000;
/** Browser runs queue behind one another and police their own deadline, so the outer limit is generous. */
const BROWSER_TIMEOUT_MS = 20 * 60_000;
const ID_PATTERN = /^[a-z0-9]+(-[a-z0-9]+)*$/;

function sentence(text: string): string {
  const trimmed = text.trim();
  return /[.!?]$/.test(trimmed) ? trimmed : `${trimmed}.`;
}

function checkVendors(vendors: readonly Vendor[]): void {
  const seen = new Set<string>();
  for (const vendor of vendors) {
    if (!ID_PATTERN.test(vendor.id)) {
      throw new Error(`Vendor id "${vendor.id}" must be lowercase kebab-case.`);
    }
    if (seen.has(vendor.id)) throw new Error(`Vendor id "${vendor.id}" is registered twice.`);
    seen.add(vendor.id);
    if (vendor.access.kind === "manual") {
      const defined = VENDOR_METHODS.filter((method) => vendor[method] !== undefined);
      if (defined.length > 0) {
        throw new Error(
          `Vendor "${vendor.id}" is marked manual (no public API) but defines ${defined.join(", ")}. ` +
            `Document the API in access.docs or remove the methods.`,
        );
      }
    }
  }
}

export type Fab = ReturnType<typeof createFab>;

export function createFab(options: FabOptions) {
  const { vendors, env } = options;
  const fetchImpl = options.fetch ?? fetch;
  const now = options.now ?? (() => new Date());
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  checkVendors(vendors);

  const byId = new Map(vendors.map((vendor) => [vendor.id, vendor]));

  function find(id: string): Vendor {
    const vendor = byId.get(id);
    if (!vendor) {
      throw new InputError(`No vendor "${id}". Known vendors: ${[...byId.keys()].join(", ") || "none"}.`);
    }
    return vendor;
  }

  function missingEnv(vendor: Vendor): string[] {
    if (vendor.access.kind === "manual") return [];
    return vendor.access.env.filter((name) => !env[name]);
  }

  function handoffUrl(vendor: Vendor): string {
    return vendor.quoteUrl ?? vendor.url;
  }

  /** Run one adapter method with credentials checked, a deadline, and failures as values. */
  async function call<T>(
    vendor: Vendor,
    run: (ctx: VendorContext) => Promise<T>,
  ): Promise<{ ok: true; value: T } | { ok: false; failure: Failure }> {
    const missing = missingEnv(vendor);
    if (missing.length > 0) {
      const access = vendor.access;
      const message =
        access.kind === "browser"
          ? `Set ${missing.join(", ")}=1 to let fab use ${vendor.name}'s website in a browser. ${sentence(access.note)}`
          : `Set ${missing.join(", ")} to use the ${vendor.name} API.${access.kind === "restricted" ? ` ${access.gate}` : ""}`;
      return {
        ok: false,
        failure: {
          kind: "not-configured",
          vendor: vendor.id,
          missingEnv: missing,
          ...("docs" in access && { docs: access.docs }),
          message,
        },
      };
    }
    const limitMs = vendor.access.kind === "browser" ? BROWSER_TIMEOUT_MS : timeoutMs;
    const signal = AbortSignal.timeout(limitMs);
    try {
      return { ok: true, value: await run({ env, fetch: fetchImpl, signal }) };
    } catch (error) {
      if (error instanceof VendorError && error.code === "needs-login") {
        const loginCommand = options.loginCommand?.(vendor.id) ?? `fab login ${vendor.id}`;
        return {
          ok: false,
          failure: {
            kind: "needs-login",
            vendor: vendor.id,
            loginCommand,
            message: `${sentence(error.message)} To sign in, run "${loginCommand}" and use the window that opens, then close it. fab never sees the password.`,
          },
        };
      }
      if (error instanceof VendorError) {
        return { ok: false, failure: { kind: "error", vendor: vendor.id, code: error.code, message: error.message } };
      }
      if (signal.aborted) {
        const message = `${vendor.name} did not answer within ${limitMs / 1000} seconds.`;
        return { ok: false, failure: { kind: "error", vendor: vendor.id, code: "timeout", message } };
      }
      throw error;
    }
  }

  function summarize(vendor: Vendor): VendorSummary {
    const missing = missingEnv(vendor);
    const supports = VENDOR_METHODS.filter((method) => vendor[method] !== undefined);
    const summary: VendorSummary = {
      id: vendor.id,
      name: vendor.name,
      url: vendor.url,
      access: vendor.access.kind,
      configured: supports.length > 0 && missing.length === 0,
      missingEnv: missing,
      supports,
      processes: vendor.capabilities.processes,
      fileFormats: vendor.capabilities.fileFormats,
    };
    const access = vendor.access;
    switch (access.kind) {
      case "api":
        summary.docs = access.docs;
        break;
      case "restricted":
        summary.docs = access.docs;
        summary.accessNote = access.gate;
        break;
      case "manual":
        summary.accessNote = access.reason;
        break;
      case "browser":
        summary.accessNote = access.note;
        break;
      default: {
        const _exhaustive: never = access;
      }
    }
    return summary;
  }

  async function quoteFrom(
    vendor: Vendor,
    file: PartFile,
    input: QuoteInput,
  ): Promise<QuoteOutcome> {
    if (!vendor.capabilities.fileFormats.includes(file.format)) {
      const accepted = vendor.capabilities.fileFormats.join(", ") || "no part files";
      return {
        kind: "skipped",
        vendor: vendor.id,
        message: `${vendor.name} does not take .${file.format} files. It accepts: ${accepted}.`,
      };
    }
    const quote = vendor.quote;
    if (!quote) {
      const access = vendor.access;
      const why =
        access.kind === "manual"
          ? `${vendor.name} has no public API. ${sentence(access.reason)}`
          : access.kind === "restricted"
            ? `fab cannot get quotes from ${vendor.name}'s API. ${sentence(access.gate)}`
            : access.kind === "browser"
              ? `fab does not automate quoting on ${vendor.name}'s website.`
              : `${vendor.name}'s documented API has no quoting fab can use.`;
      return {
        kind: "handoff",
        vendor: vendor.id,
        url: handoffUrl(vendor),
        message: `${why} Get a price by uploading the file at the link. fab has no price for this vendor.`,
      };
    }
    const request = {
      file,
      quantity: input.quantity,
      ...(input.material !== undefined && { material: input.material }),
      ...(input.process !== undefined && { process: input.process }),
      ...(input.finish !== undefined && { finish: input.finish }),
    };
    const result = await call(vendor, (ctx) => quote(request, ctx));
    if (!result.ok) return result.failure;
    return {
      kind: "quote",
      vendor: vendor.id,
      source: vendor.access.kind === "browser" ? "browser" : "vendor-api",
      retrievedAt: result.value.cachedFrom ?? now().toISOString(),
      ...result.value,
    };
  }

  return {
    listVendors(filter: { process?: Process; supports?: VendorMethod } = {}): VendorSummary[] {
      return vendors
        .filter((vendor) => !filter.process || vendor.capabilities.processes.includes(filter.process))
        .filter((vendor) => !filter.supports || vendor[filter.supports] !== undefined)
        .map(summarize);
    },

    async getCapabilities(
      id: string,
      options: { live?: boolean } = {},
    ): Promise<{ vendor: VendorSummary; capabilities: Capabilities; live: boolean; liveFailure?: Failure }> {
      const vendor = find(id);
      const fallback = { vendor: summarize(vendor), capabilities: vendor.capabilities, live: false };
      const getLive = vendor.getCapabilities;
      if (!options.live || !getLive) return fallback;
      const result = await call(vendor, (ctx) => getLive(ctx));
      return result.ok
        ? { ...fallback, capabilities: result.value, live: true }
        : { ...fallback, liveFailure: result.failure };
    },

    async getQuotes(input: QuoteInput): Promise<{ file: string; quantity: number; results: QuoteOutcome[] }> {
      const file = await openPartFile(input.file);
      const named = input.vendors?.map(find);
      const asked =
        named ??
        vendors.filter(
          (vendor) =>
            vendor.capabilities.fileFormats.includes(file.format) &&
            (!input.process || vendor.capabilities.processes.includes(input.process)),
        );
      const results = await Promise.all(asked.map((vendor) => quoteFrom(vendor, file, input)));
      return { file: file.path, quantity: input.quantity, results };
    },

    async checkManufacturability(input: ManufacturabilityInput): Promise<ManufacturabilityReport | Failure> {
      const vendor = find(input.vendor);
      const file = await openPartFile(input.file);
      const check = vendor.checkManufacturability;

      if (check && missingEnv(vendor).length === 0) {
        const request = {
          file,
          ...(input.material !== undefined && { material: input.material }),
          ...(input.process !== undefined && { process: input.process }),
        };
        const result = await call(vendor, (ctx) => check(request, ctx));
        if (!result.ok) return result.failure;
        return {
          vendor: vendor.id,
          basis: "vendor-api",
          verdict: result.value.some((f) => f.severity === "error") ? "issues-found" : "no-issues-found",
          findings: result.value,
        };
      }

      const caps = vendor.capabilities;
      const findings: Finding[] = [];
      if (check) {
        findings.push({
          severity: "info",
          code: "vendor-check-not-configured",
          message: `${vendor.name} has its own manufacturability API. Set ${missingEnv(vendor).join(", ")} to use it.`,
        });
      }
      if (!caps.fileFormats.includes(file.format)) {
        findings.push({
          severity: "error",
          code: "format-not-accepted",
          message: `${vendor.name} does not take .${file.format} files. It accepts: ${caps.fileFormats.join(", ") || "none"}.`,
        });
      }
      if (input.process && !caps.processes.includes(input.process)) {
        findings.push({
          severity: "error",
          code: "process-not-offered",
          message: `${vendor.name} does not list ${input.process}. It lists: ${caps.processes.join(", ")}.`,
        });
      }
      if (input.material) {
        const wanted = input.material.toLowerCase();
        const listed = caps.materials.some((m) => m.toLowerCase().includes(wanted) || wanted.includes(m.toLowerCase()));
        if (!listed) {
          findings.push({
            severity: "warning",
            code: "material-not-listed",
            message: `"${input.material}" is not among the materials read from ${vendor.name}'s page. Check the vendor's current list.`,
          });
        }
      }
      const size = input.sizeMm ?? (file.format === "stl" ? stlBoundingSize(await file.read()) : undefined);
      if (!size) {
        findings.push({
          severity: "info",
          code: "size-not-checked",
          message: "Part size was not checked. Give the bounding box in millimetres to check it.",
        });
      } else if (!caps.maxSizeMm) {
        findings.push({
          severity: "info",
          code: "size-not-checked",
          message: `No single size limit is recorded for ${vendor.name}. Published limit: ${caps.maxSize ?? "see the vendor's page"}.`,
        });
      } else if (!fitsWithin(size, caps.maxSizeMm)) {
        findings.push({
          severity: "error",
          code: "too-large",
          message: `Part is ${size.map((v) => +v.toFixed(2)).join(" x ")} mm. ${vendor.name}'s published maximum is ${caps.maxSizeMm.join(" x ")} mm.`,
        });
      }
      if (!input.sizeMm && size) {
        findings.push({
          severity: "info",
          code: "stl-units-assumed",
          message: "Size was read from the STL and taken to be millimetres. STL files carry no unit.",
        });
      }
      findings.push({
        severity: "info",
        code: "limits-only",
        message:
          "This compares the part with the vendor's published limits. It is not a geometry review: wall thickness, hole sizes, bend radii and the like are unchecked.",
      });
      return {
        vendor: vendor.id,
        basis: "published-limits",
        verdict: findings.some((f) => f.severity === "error") ? "issues-found" : "no-issues-found",
        findings,
        source: caps.source,
      };
    },

    async searchParts(input: { query: string; limit: number; vendors?: readonly string[] }): Promise<PartSearchOutcome[]> {
      const asked = input.vendors?.map(find) ?? vendors.filter((vendor) => vendor.searchParts);
      return Promise.all(
        asked.map(async (vendor): Promise<PartSearchOutcome> => {
          const search = vendor.searchParts;
          if (!search) throw new InputError(`${vendor.name} has no part search API.`);
          const result = await call(vendor, (ctx) => search({ query: input.query, limit: input.limit }, ctx));
          return result.ok ? { kind: "parts", vendor: vendor.id, parts: result.value } : result.failure;
        }),
      );
    },

    async getOrderStatus(input: { vendor: string; orderId: string }): Promise<({ kind: "status"; vendor: string } & OrderStatus) | Failure> {
      const vendor = find(input.vendor);
      const getStatus = vendor.getOrderStatus;
      if (!getStatus) throw new InputError(`${vendor.name} has no order status API. Check ${vendor.url}.`);
      const result = await call(vendor, (ctx) => getStatus(input.orderId, ctx));
      return result.ok ? { kind: "status", vendor: vendor.id, ...result.value } : result.failure;
    },

  };
}
