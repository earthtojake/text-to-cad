/**
 * SendCutSend: instant sheet-cutting prices from the public quote page.
 *
 * Seen on 2026-12-14, signed out: https://app.sendcutsend.com/customer#/quote
 * accepts a DXF without an account, asks to confirm the drawing units, then
 * offers a "List View" table of every material and thickness. Clicking a row
 * selects it and a side panel shows quantity, price each, subtotal and
 * "Arrives as soon as". The adapter stops there. The next steps of the site's
 * wizard (services, finishing) end in "Add to cart" and are never opened.
 *
 * Only DXF uploads were run. A sheet has no thickness in a DXF, so the
 * request must name the material and the thickness.
 */
import { parse, type HTMLElement } from "node-html-parser";
import type { Quote } from "../../vendor.js";
import { VendorError } from "../../vendor.js";
import type { BrowserAdapter } from "../adapter.js";
import { parseMoney, siteChanged } from "../parse.js";

const NAME = "SendCutSend";
const NOT_SETTLED = "The page may not have finished updating.";
const QUOTE_URL = "https://app.sendcutsend.com/customer#/quote";
const MM_PER_INCH = 25.4;
/** SendCutSend labels .125" as 3.2 mm and .118" as 3.0 mm: a millimetre request must land this close to a listed gauge. */
const MM_MATCH_TOLERANCE_IN = 0.003;

export interface MaterialRow {
  /** Position in the List View table body, which is what the adapter clicks. */
  index: number;
  /** The material as SendCutSend names it, such as "5052 H32 Aluminum". */
  name: string;
  /** The thickness in inches as SendCutSend prints it, such as ".125". */
  thickness: string;
}

export interface QuoteContext {
  /** The quantity that was asked for. */
  quantity: number;
  /** The value of the page's Qty box when the HTML was taken. It is a DOM property, so it is not in the HTML. */
  shownQuantity: string;
  /** The row that was clicked in the List View. */
  material: Pick<MaterialRow, "name" | "thickness">;
  /** The day the page was read, to turn "Arrives as soon as: Thu, Dec 17" into a day count. */
  today: Date;
  /** The units the DXF states in its header, when it states them. The size the page shows must be in the same ones. */
  units?: "in" | "mm";
}

export const sendcutsend: BrowserAdapter = {
  id: "sendcutsend",
  consentEnv: "FAB_SENDCUTSEND_ALLOW_BROWSER",
  note:
    "Uploads the DXF to SendCutSend's public quote page (https://app.sendcutsend.com/customer#/quote) without signing in, confirms the drawing units (the DXF's own where it states them, otherwise the ones the site detected), " +
    "picks the requested material and thickness in the site's List View, sets the quantity, and reads the subtotal. It never opens the cart. Only DXF is automated, and the request must name a material and a thickness. " +
    "SendCutSend's terms of service (https://sendcutsend.com/terms-of-service/, last updated June 5th, 2026) have no clause on robots, scrapers or automated access; " +
    'they do say "You agree not to reproduce, duplicate, copy, sell, resell or exploit any portion of the Service ... without express written permission by us."',
  loginUrl: QUOTE_URL,
  async quote(request, site) {
    if (request.file.format !== "dxf") {
      throw new VendorError("unsupported", `fab automates ${NAME}'s website for DXF files only; ${request.file.name} is ${request.file.format.toUpperCase()}.`);
    }
    if (request.finish) {
      throw new VendorError("unsupported", `fab reads ${NAME}'s price for the cut part only and does not select finishes ("${request.finish}").`);
    }
    if (!request.material?.trim()) {
      throw new VendorError(
        "rejected",
        `${NAME} has no default material: name a material and a thickness, such as "5052 H32 Aluminum .125" or "304 stainless .125".`,
      );
    }
    const page = site.page;
    await site.goto(QUOTE_URL);
    const upload = page.locator('input[type="file"]');
    await upload.waitFor({ state: "attached" });
    await upload.setInputFiles(request.file.path);

    // The site preselects a unit, and for some drawings it picks inches where the file says millimetres.
    // Where the DXF states its units, choose that; otherwise keep the site's choice. `readQuote` reports the size the
    // site read, and refuses the price when that size is in other units than the DXF states.
    await page.locator(".confirm-units").waitFor();
    const units = dxfUnits(Buffer.from(await request.file.read()).toString("latin1"));
    if (units) await site.click(page.locator(`.confirm-units [data-testid="drawing-units-${units}"]`));
    await site.click(page.getByRole("button", { name: "Confirm", exact: true }));

    await site.click(page.getByText("List View", { exact: true }));
    const table = ".material-list-dialog table";
    await page.locator(`${table} tbody tr .thickness-value`).first().waitFor();
    const material = chooseMaterial(readMaterials(await site.html("materials", table)), request.material);
    await site.click(page.locator(`${table} tbody tr`).nth(material.index).locator(".thickness-value"));

    const subtotal = page.locator(".quote-dialog .subtotal__summary .cash");
    await subtotal.waitFor();
    const quantityBox = page.locator('.quote-dialog .quantity__input input[type="number"]');
    if (request.quantity !== 1) {
      const before = await subtotal.innerText();
      await quantityBox.fill(String(request.quantity));
      // The subtotal is recomputed in the page. If it never changes, `readQuote` catches the mismatch.
      await subtotal.filter({ hasNotText: before.trim() }).waitFor({ timeout: 15_000 }).catch(() => undefined);
    }
    // The price each and the subtotal update separately, some time after the quantity does.
    // Read again until they agree, for up to fifteen seconds; then `readQuote`'s refusal stands.
    const deadline = Date.now() + 15_000;
    for (;;) {
      const shownQuantity = await quantityBox.inputValue();
      const html = await site.html("quote", ".quote-dialog");
      try {
        return readQuote(html, { quantity: request.quantity, shownQuantity, material, today: new Date(), ...(units && { units }) });
      } catch (error) {
        const unsettled = error instanceof VendorError && error.message.endsWith(NOT_SETTLED);
        if (!unsettled || Date.now() > deadline) throw error;
        await page.waitForTimeout(500);
      }
    }
  },
};

const text = (node: HTMLElement | null | undefined) => (node?.text ?? "").replace(/\s+/g, " ").trim();

/** Pure: the List View table in, its rows out. */
export function readMaterials(html: string): MaterialRow[] {
  const rows = parse(html)
    .querySelectorAll("tbody tr")
    .map((row, index) => ({ index, name: text(row.querySelector(".material-name")), thickness: text(row.querySelector(".thickness-value")) }));
  if (rows.length === 0 || rows.some((row) => !row.name || !/^\d*\.\d+$/.test(row.thickness))) {
    throw siteChanged(NAME, "the material and thickness list");
  }
  return rows;
}

const words = (value: string): string[] => value.toLowerCase().match(/[a-z0-9]+/g) ?? [];

/** Pure: the units a DXF states in its header ($INSUNITS: 1 is inches, 4 is millimetres), if it states either. */
export function dxfUnits(dxf: string): "in" | "mm" | undefined {
  const code = /\$INSUNITS\s+70\s+(\d+)/.exec(dxf)?.[1];
  return code === "1" ? "in" : code === "4" ? "mm" : undefined;
}

/**
 * Pure: find the one row a request such as "5052 aluminum .125", "304 stainless 3mm" or `6061 T6 Aluminum 0.25"` means.
 * Throws `unsupported` when the request fits no row or more than one. Never picks for the person.
 */
export function chooseMaterial(rows: readonly MaterialRow[], requested: string): MaterialRow {
  const mm = /(\d+(?:\.\d+)?|\.\d+)\s*mm\b/i.exec(requested);
  const inch = mm ? null : (/(\d*\.\d+)\s*(?:"|''|″|in\b|inch(?:es)?\b)?/i.exec(requested) ?? /(\d+)\s*(?:"|''|″|in\b|inch(?:es)?\b)/i.exec(requested));
  const sized = mm ?? inch;
  const wanted = words(sized ? requested.replace(sized[0], " ") : requested);
  if (wanted.length === 0) {
    throw new VendorError("unsupported", `${NAME} needs a material name with the thickness, such as "5052 H32 Aluminum .125"; got "${requested}".`);
  }

  const exact = rows.filter((row) => words(row.name).join(" ") === wanted.join(" "));
  const named = exact.length > 0 ? exact : rows.filter((row) => wanted.every((word) => words(row.name).includes(word)));
  const names = [...new Set(named.map((row) => row.name))];
  if (names.length === 0) {
    throw new VendorError("unsupported", `${NAME} lists no material matching "${wanted.join(" ")}".`);
  }
  if (names.length > 1) {
    throw new VendorError("unsupported", `"${wanted.join(" ")}" fits more than one ${NAME} material: ${names.slice(0, 12).join("; ")}${names.length > 12 ? "; ..." : ""}. Name one.`);
  }

  const gauges = `${names[0]} comes in ${named.map((row) => `${row.thickness}"`).join(", ")}`;
  if (!sized) {
    if (named.length === 1 && named[0]) return named[0];
    throw new VendorError("unsupported", `Name a thickness: ${gauges}.`);
  }
  const inches = mm ? Number(mm[1]) / MM_PER_INCH : Number(sized[1]);
  const tolerance = mm ? MM_MATCH_TOLERANCE_IN : 0.0005;
  const fits = named.filter((row) => Math.abs(Number(row.thickness) - inches) <= tolerance);
  if (fits.length !== 1 || !fits[0]) {
    throw new VendorError("unsupported", `${NAME} has no ${names[0]} at ${sized[0].trim()}: ${gauges}.`);
  }
  return fits[0];
}

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

/** Whole days from `today` to a date printed without a year, such as "Thu, Dec 17". The date is the next one on or after today. */
export function daysUntil(printed: string, today: Date): number | undefined {
  const match = /([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})\b/.exec(printed.replace(/^[A-Za-z]+,\s*/, ""));
  const month = MONTHS.indexOf((match?.[1] ?? "").toLowerCase());
  if (!match || month < 0) return undefined;
  const from = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  let to = Date.UTC(today.getFullYear(), month, Number(match[2]));
  if (to < from) to = Date.UTC(today.getFullYear() + 1, month, Number(match[2]));
  return Math.round((to - from) / 86_400_000);
}

/** Pure: the quote dialog's HTML in, the quote out. Throws when the page priced something other than what was asked. */
export function readQuote(html: string, context: QuoteContext): Quote {
  const root = parse(html);
  const { quantity, material } = context;

  if (Number(context.shownQuantity) !== quantity) {
    throw new VendorError("unsupported", `${NAME} priced quantity ${context.shownQuantity || "(empty)"}, not the ${quantity} asked for.`);
  }

  const crumbs = root.querySelectorAll(".material_breadcrumbs a").map((crumb) => text(crumb));
  const shownName = crumbs[crumbs.length - 1];
  if (!shownName) throw siteChanged(NAME, "the selected material");
  const picked = root.querySelectorAll(".sku-row.selected label .title");
  if (picked.length !== 1) throw siteChanged(NAME, "the selected thickness");
  const shownThickness = text(picked[0]);
  if (shownName !== material.name || !shownThickness.startsWith(`${material.thickness}"`)) {
    throw new VendorError("unsupported", `${NAME} priced ${shownName} ${shownThickness}, not ${material.name} ${material.thickness}".`);
  }

  const each = parseMoney(text(root.querySelector(".price__each .cash")));
  const subtotal = parseMoney(text(root.querySelector(".subtotal__summary .cash")));
  if (!each) throw siteChanged(NAME, "the price each");
  if (!subtotal) throw siteChanged(NAME, "the subtotal");
  if (each.currency !== subtotal.currency) throw siteChanged(NAME, "one currency for price and subtotal");
  // The page rounds the price each to cents, so the subtotal may differ from quantity x price by up to half a cent per part.
  if (Math.abs(subtotal.amount - each.amount * quantity) > 0.005 * quantity + 0.005) {
    throw new VendorError(
      "vendor-failure",
      `${NAME} showed a subtotal of ${subtotal.amount} that is not ${quantity} x ${each.amount}. ${NOT_SETTLED}`,
    );
  }

  const size = text(root.querySelector(".wizardBar__step--label"));
  // The page prints the size it read as `70 x 40 mm` or `60" x 40"`. Millimetres read as inches is a part 25 times too large.
  const shownUnits = /\bmm\b/i.test(size) ? "mm" : /"|\bin\b/i.test(size) ? "in" : undefined;
  if (context.units && shownUnits && shownUnits !== context.units) {
    const stated = context.units === "mm" ? "millimetres" : "inches";
    throw new VendorError("vendor-failure", `${NAME} read the drawing as ${size}, but the DXF says it is drawn in ${stated}. The price is for the wrong size, so fab reports none.`);
  }
  const arrives = text(root.querySelector(".est-ship-date"));
  const leadTimeDays = daysUntil(text(root.querySelector(".est-ship-date strong")), context.today);
  return {
    quantity,
    currency: subtotal.currency,
    total: subtotal.amount,
    unitPrice: each.amount,
    ...(leadTimeDays !== undefined && { leadTimeDays }),
    url: QUOTE_URL,
    excludes: ["shipping", "tax"],
    notes: [
      `Material: ${shownName}, ${shownThickness}.`,
      ...(size ? [`${NAME} read the drawing as ${size}.`] : []),
      "Cut only: no bending, tapping, hardware or finishing was selected.",
      ...(arrives ? [`${arrives} (${NAME}'s estimate, shown before a delivery address is known).`] : []),
    ],
  };
}
