/**
 * JLC's instant 3D printing quote (JLC3DP, jlc3dp.com/3d-printing-quote).
 *
 * The vendor entry describes JLCPCB's circuit board service, which prices
 * Gerber files by hand. This adapter does not touch that. It drives JLC's
 * mechanical service instead, which prices an STL or STEP on the page without
 * an account, and replaces the capabilities to match.
 *
 * The flow, as walked on 2026-12-14:
 *   upload the model      a row appears with material, quantity and price
 *   set the quantity      the row and "Charge Details" reprice
 *   other material        "Edit Specifications" shows the price for another
 *                         technology and material; the adapter reads it there
 *                         and never presses Save, which would need a customs
 *                         description from the person
 *
 * The adapter never clicks "Submit Order" or "SAVE TO CART".
 */
import { parse, type HTMLElement } from "node-html-parser";
import type { Capabilities, Quote } from "../../vendor.js";
import { VendorError } from "../../vendor.js";
import type { BrowserAdapter } from "../adapter.js";
import { parseLeadTimeDays, parseMoney, siteChanged, type Money } from "../parse.js";

const VENDOR = "JLC3DP";
const QUOTE_URL = "https://jlc3dp.com/3d-printing-quote";
/** The part list and "Charge Details", without the site's header and footer. */
const QUOTE_ROOT = "main:has(> #rightSummary)";
const SPEC_ROOT = ".tdp-quote-goods_edit-dialog";
const ANALYSIS_TIMEOUT_MS = 60_000;

/** Read from https://jlc3dp.com/capabilities/3d-printing-service on 2026-12-14. */
const capabilities: Capabilities = {
  processes: ["3d-printing", "metal-3d-printing"],
  materials: [
    // "SLA Resin" and "WJP Resin" material lists
    "9600 Resin",
    "8001 Resin",
    "Black Resin",
    "Imagine Black Resin",
    "8228 Resin",
    "LEDO 6060 Resin",
    "CBY Resin",
    "JLC Black Resin",
    "Grey Resin",
    "JLC Temp Resin",
    "9000HE Resin",
    "X Resin",
    "Full Color Resin",
    // "Common Materials" of MJF, SLS, SLM, BJ and FDM
    "PA12-HP Nylon",
    "PA11-HP Nylon",
    "PAC-HP Nylon",
    "3021PA-F Nylon",
    "3301PA Nylon",
    "3401GB Nylon",
    "1172Pro Nylon",
    "Titanium TC4",
    "316L Stainless Steel",
    "BJ-316L",
    "ABS",
    "ASA",
    "PLA",
    "PA12-CF",
    "PEBA",
    "TPU",
  ],
  fileFormats: ["stl", "step", "3mf", "obj"],
  tolerances: "Tolerance (Best) ±0.2mm. SLA: ±0.2mm (within 100mm), ±0.3% (above 100mm). MJF, SLS, SLM, FDM: ±0.3mm (within 100mm), ±0.4% (above 100mm)",
  maxSize: "Max Build Size 780×780×530mm",
  source: "https://jlc3dp.com/capabilities/3d-printing-service",
  retrieved: "2026-12-14",
};

export const jlcpcb: BrowserAdapter = {
  id: "jlcpcb",
  consentEnv: "FAB_JLCPCB_ALLOW_BROWSER",
  note:
    "Quotes JLC's 3D printing service (JLC3DP), not circuit boards: uploads the part to jlc3dp.com/3d-printing-quote (no account), sets the " +
    "quantity and reads the price; for another material it reads the price in the Edit Specifications panel without saving. It never submits " +
    "an order or saves to the cart. The page shows an 'I agree to JLC3DP's terms of use' box that is already ticked; the adapter leaves it alone. " +
    "Those terms (https://jlcpcb.com/terms-and-conditions, effective Dec 2026, read 2026-12-14) do not mention automated access, bots or " +
    "scraping; jlc3dp.com/robots.txt disallows /api and /user-center, not the quote page.",
  loginUrl: QUOTE_URL,
  capabilities,
  async quote(request, site) {
    if (request.process && request.process !== "3d-printing" && request.process !== "metal-3d-printing") {
      throw new VendorError("unsupported", `The JLC adapter quotes 3D printing (JLC3DP) only, not ${request.process}.`);
    }
    const page = site.page;
    const asked: Asked = {
      quantity: request.quantity,
      fileName: request.file.name,
      url: QUOTE_URL,
      ...(request.material !== undefined && { material: request.material }),
      ...(request.finish !== undefined && { finish: request.finish }),
    };
    const repriced = () => page.waitForResponse((response) => response.url().includes("/tdpCart/calculationGoodsCosts"));

    await site.goto(QUOTE_URL);
    const fileInput = page.locator('input[type="file"][name="file"]');
    await fileInput.waitFor({ state: "attached" });
    await page.waitForTimeout(3000); // the page lists a demo part first and wires the upload after it
    await fileInput.setInputFiles(request.file.path);

    // The row is priced once it offers "Edit Specifications"; a refused file gets a warning icon instead.
    const row = page.locator('[id^="tdpGoodsItemComp"]').filter({ hasText: request.file.name });
    await row.waitFor();
    const editSpecifications = row.getByText("Edit Specifications");
    await editSpecifications.or(row.locator(".icon-pending_icon")).first().waitFor({ timeout: ANALYSIS_TIMEOUT_MS });
    if ((await editSpecifications.count()) > 0) {
      const quantityField = row.locator('input[role="spinbutton"]');
      if ((await quantityField.getAttribute("aria-valuenow")) !== String(request.quantity)) {
        const done = repriced();
        await quantityField.fill(String(request.quantity));
        await quantityField.blur();
        await done;
      }
      await page.waitForTimeout(2500); // "Charge Details" follows the row's price
    }
    const listed = readListing(await site.html("quote", QUOTE_ROOT), asked);
    if (!request.material || same(listed.material, request.material)) return listingQuote(listed, asked);

    // Another material: look for it under each technology in the Edit Specifications panel. Never Save.
    await site.click(editSpecifications);
    const panel = page.locator(SPEC_ROOT);
    await panel.getByText("3D Technology").waitFor();
    await page.waitForTimeout(1500);
    let spec = readSpec(await site.html("spec-open", SPEC_ROOT));
    if (!spec.total || spec.total.amount !== listed.total.amount) throw siteChanged(VENDOR, "the same price in the Edit Specifications panel as in the list");
    const seen = new Set<string>();
    for (const technology of spec.technologies.map((option) => option.name)) {
      if (!spec.technologies.find((option) => option.name === technology)?.selected) {
        const done = repriced();
        await site.click(panel.getByRole("button", { name: technology, exact: true }));
        await done;
        await page.waitForTimeout(1500);
        spec = readSpec(await site.html("spec", SPEC_ROOT));
      }
      spec.materials.forEach((option) => seen.add(option.name));
      const wanted = spec.materials.find((option) => same(option.name, request.material ?? ""));
      if (!wanted) continue;
      if (!wanted.selected) {
        const done = repriced();
        await site.click(panel.getByRole("button", { name: wanted.name, exact: true }));
        await done;
        await page.waitForTimeout(1500);
      }
      return readSpecQuote(await site.html("spec", SPEC_ROOT), asked);
    }
    throw new VendorError("unsupported", `JLC3DP lists no material named "${request.material}" for this part. It lists: ${[...seen].join(", ")}.`);
  },
};

const clean = (text: string) => text.replace(/ /g, " ").replace(/\s+/g, " ").trim();
const same = (a: string, b: string) => clean(a).toLowerCase() === clean(b).toLowerCase();
const money = (value: Money) => `${value.amount.toFixed(2)} ${value.currency}`;

export interface Asked {
  quantity: number;
  fileName: string;
  material?: string;
  finish?: string;
  url?: string;
}

export interface Listing {
  material: string;
  color: string;
  finish: string;
  /** Size and volume as the row states them. */
  size: string;
  total: Money;
  /** The build time option that is ticked, such as "Standard: 3 days". */
  buildTime: string;
  /** The other build time options with their prices, as the page words them. */
  otherBuildTimes: string[];
  shipping?: { price: Money; method: string; time: string };
  subjectToReview: boolean;
  specialCases: boolean;
}

/** The uploaded part's row and "Charge Details". Throws unless the page priced this file at this quantity. */
export function readListing(html: string, asked: Asked): Listing {
  const root = parse(html);
  if (/Explore the Demo/i.test(root.text)) throw siteChanged(VENDOR, "the uploaded part (the page lists only its demo part)");
  const rows = root.querySelectorAll('[id^="tdpGoodsItemComp"]');
  const row = rows[0];
  if (rows.length !== 1 || !row) {
    throw new VendorError("vendor-failure", `JLC3DP lists ${rows.length} parts, not just ${asked.fileName}. The total would not be for this part alone.`);
  }
  const name = clean(row.querySelector(".font-bold")?.text ?? "");
  if (!same(name, asked.fileName)) throw new VendorError("vendor-failure", `JLC3DP is pricing "${name}", not ${asked.fileName}.`);

  const prices = priceLines(row);
  const total = prices.get("total price");
  if (!total) {
    // No price: the row says why, such as "Assembly detected. Please split it before placing your order."
    const reason = clean(row.querySelector(".icon-pending_icon")?.parentNode?.text ?? "");
    if (!reason) throw siteChanged(VENDOR, "a price or a reason for the uploaded part");
    throw new VendorError("unsupported", `JLC3DP did not price ${asked.fileName}: "${reason}"`);
  }
  const quantity = Number(row.querySelector('input[role="spinbutton"]')?.getAttribute("aria-valuenow"));
  if (quantity !== asked.quantity) throw new VendorError("unsupported", `JLC3DP priced a quantity of ${quantity}, not the ${asked.quantity} asked for.`);

  // "9600 Resin | White" under the file name, then the surface finish.
  const color = clean(row.querySelector(".el-divider--vertical + span")?.text ?? "");
  const material = clean(row.querySelector(".font-bold + p")?.text ?? "").replace(new RegExp(`\\s*${escapeRegExp(color)}$`), "");
  const finish = clean(row.querySelector("p.el-popover__reference")?.text ?? "");
  if (!material || !color) throw siteChanged(VENDOR, "the material and colour of the uploaded part");
  if (asked.finish && !same(finish, asked.finish)) {
    throw new VendorError("unsupported", `JLC3DP priced the surface finish "${finish}", not the ${asked.finish} asked for. The adapter does not change finishes.`);
  }

  const summary = root.querySelector("#rightSummary");
  const charged = parseMoney(summary?.querySelector(".rightbar-total")?.text ?? "");
  const options = (summary?.querySelectorAll(".delivery-price-radio") ?? []).map((option) => {
    const [label, price] = option.querySelectorAll(".el-radio__label > span").map((node) => clean(node.text));
    return { label: label ?? "", price: parseMoney(price ?? ""), ticked: option.classList.contains("is-checked") };
  });
  const ticked = options.find((option) => option.ticked);
  if (!charged || !ticked?.price) throw siteChanged(VENDOR, "the total price and the build time in Charge Details");
  if (charged.amount !== total.amount || ticked.price.amount !== total.amount || charged.currency !== total.currency) {
    throw new VendorError("vendor-failure", `JLC3DP shows ${money(total)} on the part but ${money(charged)} as the total. The page had not settled, or it lists something else.`);
  }

  const estimate = root.querySelectorAll("span").find((node) => clean(node.text) === "Shipping Estimate")?.parentNode?.parentNode;
  const shippingPrice = parseMoney(estimate?.querySelector("span + span")?.text ?? "");
  const [method, time] = (estimate?.querySelectorAll("span[title]") ?? []).map((node) => clean(node.text));
  return {
    material,
    color,
    finish,
    size: clean(row.querySelector(".tableList_item > div")?.text ?? ""),
    total,
    buildTime: ticked.label,
    otherBuildTimes: options.filter((option) => !option.ticked && option.price).map((option) => `${option.label} ${option.price ? money(option.price) : ""}`),
    ...(shippingPrice && method && time && { shipping: { price: shippingPrice, method, time } }),
    subjectToReview: /final price is subject to review/i.test(row.text),
    specialCases: /Additional charges may apply for\s+special cases/i.test(summary?.text ?? ""),
  };
}

function listingQuote(listed: Listing, asked: Asked): Quote {
  const leadTimeDays = parseLeadTimeDays(listed.buildTime);
  return {
    quantity: asked.quantity,
    currency: listed.total.currency,
    total: listed.total.amount,
    ...(leadTimeDays !== undefined && { leadTimeDays }),
    ...(asked.url !== undefined && { url: asked.url }),
    excludes: [
      listed.shipping ? `shipping (JLC3DP estimates ${money(listed.shipping.price)} by ${listed.shipping.method}, ${listed.shipping.time}, to the location it chose for this browser)` : "shipping",
      "import duties and taxes",
    ],
    notes: [
      `JLC3DP 3D printing, not a JLCPCB circuit board. Priced: ${listed.material}, ${listed.color}, surface finish ${listed.finish}, ${asked.quantity} × ${asked.fileName}${listed.size ? ` (${listed.size})` : ""}.` +
        (asked.material ? "" : " No material was asked for, so this is the material JLC3DP chose by default."),
      `Build time "${listed.buildTime}"; lead time is build time only.${listed.otherBuildTimes.length > 0 ? ` Also offered: ${listed.otherBuildTimes.join("; ")}.` : ""}`,
      ...(listed.specialCases ? ['The page says: "Additional charges may apply for special cases" (https://jlc3dp.com/help/article/218-3D-Printing-Special-Charges-Case).'] : []),
    ],
    ...(listed.subjectToReview && { provisional: "The final price is subject to review." }),
  };
}

/** The price for the uploaded part as listed, with the configuration JLC3DP chose. */
export function readQuote(html: string, asked: Asked): Quote {
  const listed = readListing(html, asked);
  if (asked.material && !same(listed.material, asked.material)) {
    throw new VendorError("unsupported", `JLC3DP priced ${listed.material}, not the ${asked.material} asked for.`);
  }
  return listingQuote(listed, asked);
}

export interface SpecOption {
  name: string;
  selected: boolean;
}

export interface Spec {
  technologies: SpecOption[];
  materials: SpecOption[];
  colors: SpecOption[];
  quantity: number;
  /** Absent when the panel shows no price for the selection. */
  total?: Money;
  subjectToReview: boolean;
}

/** The Edit Specifications panel: what can be chosen, what is chosen, and its price. */
export function readSpec(html: string): Spec {
  const root = parse(html);
  const choices = (label: string): SpecOption[] => {
    const heading = root.querySelectorAll(".form-label").find((node) => clean(node.querySelector("span")?.text ?? "") === label);
    const buttons = heading?.parentNode?.querySelectorAll("button.btn") ?? [];
    return buttons.map((button) => ({ name: clean(button.text), selected: button.classList.contains("cur") }));
  };
  const technologies = choices("3D Technology");
  const materials = choices("Material");
  if (technologies.length === 0 || materials.length === 0) throw siteChanged(VENDOR, "the technologies and materials in the Edit Specifications panel");
  const quantity = Number(root.querySelector('input[role="spinbutton"]')?.getAttribute("aria-valuenow"));
  if (!Number.isInteger(quantity)) throw siteChanged(VENDOR, "the quantity in the Edit Specifications panel");
  const total = priceLines(root).get("total price");
  return {
    technologies,
    materials,
    colors: choices("Color"),
    quantity,
    ...(total && { total }),
    subjectToReview: /final price is subject to review/i.test(root.text),
  };
}

/** The price the Edit Specifications panel shows for the selected material. Throws unless it is the one asked for. */
export function readSpecQuote(html: string, asked: Asked): Quote {
  const spec = readSpec(html);
  const technology = spec.technologies.find((option) => option.selected)?.name;
  const material = spec.materials.find((option) => option.selected)?.name;
  const color = spec.colors.find((option) => option.selected)?.name;
  if (!technology || !material) throw siteChanged(VENDOR, "the selected technology and material in the Edit Specifications panel");
  if (asked.material && !same(material, asked.material)) throw new VendorError("unsupported", `JLC3DP priced ${material}, not the ${asked.material} asked for.`);
  if (asked.finish) throw new VendorError("unsupported", `The JLC adapter does not change surface finishes, so it cannot price ${material} with ${asked.finish}.`);
  if (spec.quantity !== asked.quantity) throw new VendorError("unsupported", `JLC3DP priced a quantity of ${spec.quantity}, not the ${asked.quantity} asked for.`);
  if (!spec.total) throw new VendorError("unsupported", `JLC3DP showed no price for ${asked.fileName} in ${material} (${technology}).`);
  return {
    quantity: asked.quantity,
    currency: spec.total.currency,
    total: spec.total.amount,
    ...(asked.url !== undefined && { url: asked.url }),
    excludes: ["shipping", "import duties and taxes"],
    notes: [
      `JLC3DP 3D printing, not a JLCPCB circuit board. Priced: ${material} (${technology})${color ? `, ${color}` : ""}, ${asked.quantity} × ${asked.fileName}, with the surface finish and other options JLC3DP selects by default for this material.`,
      "Read from the Edit Specifications panel without saving it, so the page showed no build time or shipping estimate for this material.",
    ],
    ...(spec.subjectToReview && { provisional: "The final price is subject to review." }),
  };
}

/** The "Detail" breakdown next to a price: its lines by lower-case label. */
function priceLines(scope: HTMLElement): Map<string, Money> {
  const lines = new Map<string, Money>();
  for (const line of scope.querySelectorAll(".cnc-price_content dl")) {
    const label = clean(line.querySelector("dt")?.text ?? "").toLowerCase();
    const value = parseMoney(line.querySelector("dd")?.text ?? "");
    if (label && value && !lines.has(label)) lines.set(label, value);
  }
  return lines;
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
