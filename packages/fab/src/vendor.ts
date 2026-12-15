/**
 * The vendor adapter contract.
 *
 * A vendor is static metadata plus whichever network methods its documented
 * API supports. fab offers only the methods that exist, so a vendor
 * with no public API is metadata alone and can never return a price.
 */

export const PROCESSES = [
  "laser-cutting",
  "waterjet-cutting",
  "cnc-routing",
  "sheet-metal-forming",
  "cnc-machining",
  "3d-printing",
  "metal-3d-printing",
  "injection-molding",
  "urethane-casting",
  "die-casting",
  "pcb-fabrication",
  "pcb-assembly",
  "catalog-parts",
] as const;
export type Process = (typeof PROCESSES)[number];

export const FILE_FORMATS = [
  "step",
  "stl",
  "dxf",
  "3mf",
  "obj",
  "iges",
  "dwg",
  "svg",
  "ai",
  "eps",
  "zip",
] as const;
export type FileFormat = (typeof FILE_FORMATS)[number];

/**
 * How a vendor can be reached.
 *
 * - `api`: a documented API that anyone can sign up for.
 * - `restricted`: a documented API that needs the vendor's approval or a
 *   partner contract before credentials are issued.
 * - `manual`: no public API. The vendor carries metadata and a link only.
 *   The registry rejects a manual vendor that defines any network method.
 * - `browser`: no usable API. fab drives the vendor's own website in a real
 *   browser, the way the person would, and reads the price off the page. `env`
 *   names the switch the person sets to allow it. `note` says what is
 *   automated and what the vendor's terms say about it.
 */
export type Access =
  | { kind: "api"; docs: string; env: readonly string[] }
  | { kind: "restricted"; docs: string; env: readonly string[]; gate: string }
  | { kind: "manual"; reason: string }
  | { kind: "browser"; env: readonly string[]; note: string };

export interface Capabilities {
  processes: readonly Process[];
  /** Material names as the vendor publishes them. */
  materials: readonly string[];
  /** Upload formats the vendor accepts. Empty for catalog-only vendors. */
  fileFormats: readonly FileFormat[];
  /** Tolerances as the vendor publishes them, quoted not paraphrased. */
  tolerances?: string;
  /** Maximum part size as the vendor publishes it. */
  maxSize?: string;
  /**
   * Largest part envelope in millimetres, when the vendor publishes one
   * number that holds for every process listed. Leave it out otherwise.
   */
  maxSizeMm?: readonly [number, number, number];
  /** The public page these facts came from. */
  source: string;
  /** The date the source was read, as YYYY-MM-DD. */
  retrieved: string;
}

/** What every network method receives. Adapters use nothing ambient. */
export interface VendorContext {
  /** Environment variables. Read credentials from here, never `process.env`. */
  env: Readonly<Record<string, string | undefined>>;
  /** Use this instead of the global so tests can replay recorded responses. */
  fetch: typeof fetch;
  signal: AbortSignal;
}

export interface PartFile {
  path: string;
  name: string;
  format: FileFormat;
  sizeBytes: number;
  read(): Promise<Uint8Array>;
}

export interface QuoteRequest {
  file: PartFile;
  quantity: number;
  material?: string;
  process?: Process;
  finish?: string;
}

/** A price the vendor's API returned. Every number comes from the vendor. */
export interface Quote {
  quantity: number;
  /** ISO 4217 code. */
  currency: string;
  /** Price for the whole quantity, before anything listed in `excludes`. */
  total: number;
  unitPrice?: number;
  leadTimeDays?: number;
  /** The vendor's own id for this quote, needed to order it later. */
  quoteId?: string;
  /** ISO 8601 timestamp after which the vendor no longer honours the price. */
  expiresAt?: string;
  /** Where a person can review the quote on the vendor's site. */
  url?: string;
  /** Costs the total leaves out, such as "shipping" or "tax". */
  excludes?: readonly string[];
  notes?: readonly string[];
  /**
   * Set when the vendor itself says the price is not final, such as "subject
   * to review" or "for reference only". Holds the vendor's own words.
   */
  provisional?: string;
  /** ISO 8601 time the price was read, when it was served from a cache and not just now. */
  cachedFrom?: string;
}

export interface ManufacturabilityRequest {
  file: PartFile;
  material?: string;
  process?: Process;
}

export interface Finding {
  severity: "error" | "warning" | "info";
  /** A stable short code, such as "too-large" or "wall-too-thin". */
  code: string;
  message: string;
}

export interface PartSearch {
  query: string;
  limit: number;
}

export interface PriceBreak {
  quantity: number;
  unitPrice: number;
  currency: string;
}

export interface Part {
  partNumber: string;
  manufacturer: string;
  description: string;
  url: string;
  /** The distributor's own stock number, when it differs from `partNumber`. */
  vendorPartNumber?: string;
  stock?: number;
  pricing?: readonly PriceBreak[];
  datasheetUrl?: string;
  /** Specifications as the vendor lists them, such as { "Thread Size": "M3 x 0.5 mm" }. */
  specs?: Readonly<Record<string, string>>;
}

export interface OrderStatus {
  orderId: string;
  /** The status as the vendor words it. */
  status: string;
  updatedAt?: string;
  tracking?: readonly { carrier?: string; number: string; url?: string }[];
  url?: string;
}

export interface Vendor {
  /** Lowercase kebab-case, such as "sendcutsend". */
  id: string;
  name: string;
  url: string;
  access: Access;
  /** Facts read from the vendor's public pages. Always present. */
  capabilities: Capabilities;
  /** Where a person starts a quote by hand. Defaults to `url`. */
  quoteUrl?: string;

  /** Fetch current capabilities from the vendor, such as a live catalog. */
  getCapabilities?(ctx: VendorContext): Promise<Capabilities>;
  quote?(request: QuoteRequest, ctx: VendorContext): Promise<Quote>;
  checkManufacturability?(
    request: ManufacturabilityRequest,
    ctx: VendorContext,
  ): Promise<readonly Finding[]>;
  searchParts?(search: PartSearch, ctx: VendorContext): Promise<readonly Part[]>;
  getOrderStatus?(orderId: string, ctx: VendorContext): Promise<OrderStatus>;
}

export const VENDOR_METHODS = [
  "getCapabilities",
  "quote",
  "checkManufacturability",
  "searchParts",
  "getOrderStatus",
] as const satisfies readonly (keyof Vendor)[];
export type VendorMethod = (typeof VENDOR_METHODS)[number];

export type VendorErrorCode =
  /** The vendor refused the credentials. */
  | "auth"
  /** The vendor cannot make this part as asked: format, material, size. */
  | "unsupported"
  /** The request was malformed or the vendor rejected its contents. */
  | "rejected"
  | "not-found"
  | "rate-limited"
  /** The vendor's site wants the person signed in before it shows this. */
  | "needs-login"
  /** The vendor's site showed a bot check or refused the automated browser. */
  | "blocked"
  /** The vendor failed or answered in a shape the adapter does not know. */
  | "vendor-failure";

/**
 * Throw this from an adapter for any failure the caller can act on. The
 * core reports it as a structured result. Anything else thrown is a bug.
 */
export class VendorError extends Error {
  readonly code: VendorErrorCode;
  constructor(code: VendorErrorCode, message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "VendorError";
    this.code = code;
  }
}

/** Identity helper that checks an adapter against the contract. */
export function defineVendor<const V extends Vendor>(vendor: V): V {
  return vendor;
}
