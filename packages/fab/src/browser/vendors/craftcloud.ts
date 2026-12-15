/**
 * Craftcloud (craftcloud3d.com): a 3D printing marketplace.
 *
 * The flow, as walked on 2026-12-14 without an account:
 *   /en/upload            upload the model, set its quantity
 *   /en/material          pick a material (search box, "Select material")
 *   /en/material/finish   pick a finish ("Select finish")
 *   /en/material/color    pick a colour ("See offers")
 *   /en/material/offer    offers from many print services, cheapest first
 *
 * The quote returned is the cheapest offer on that last page. The adapter
 * never clicks "Add to cart".
 */
import { parse, type HTMLElement } from "node-html-parser";
import type { Quote, QuoteRequest } from "../../vendor.js";
import { VendorError } from "../../vendor.js";
import type { BrowserAdapter } from "../adapter.js";
import { parseLeadTimeDays, parseMoney, siteChanged, type Money } from "../parse.js";

const VENDOR = "Craftcloud";
const UPLOAD_URL = "https://craftcloud3d.com/en/upload";
/** The step bar and the step's content: what every reader below needs. */
const STEP_ROOT = ".PageLayout";
const OFFERS_TIMEOUT_MS = 60_000;

export const craftcloud: BrowserAdapter = {
  id: "craftcloud",
  consentEnv: "FAB_CRAFTCLOUD_ALLOW_BROWSER",
  headed: true,
  note:
    "Uploads the part to craftcloud3d.com/en/upload (no account), sets the quantity, picks the material, then the cheapest finish and colour, " +
    "and reads the cheapest offer on the offers page; it never adds anything to the cart. Needs a visible browser window: Craftcloud's bot check " +
    "turns the headless browser away. On first use Craftcloud asks to confirm currency and file unit with a button that reads 'By clicking " +
    "\"Confirm & continue\" you agree to our Terms of Use'; the adapter clicks it, so setting this switch is your acceptance of those terms " +
    "(https://craftcloud3d.com/documents/Craftcloud_-_Terms_of_Use.pdf) and of sharing the model with Craftcloud's print services " +
    "(https://craftcloud3d.com/en/p/terms-and-conditions). Neither document, as read on 2026-12-14, mentions automated access, bots or scraping. " +
    "Each run leaves the uploaded model in the browser profile's Craftcloud session.",
  loginUrl: UPLOAD_URL,
  async quote(request, site) {
    if (request.process && request.process !== "3d-printing") {
      throw new VendorError("unsupported", `The Craftcloud adapter quotes 3D printing only, not ${request.process}.`);
    }
    const page = site.page;
    const stepDone = page.locator('[data-testid="price-request-progress"][data-test-status="done"]');

    // 1. Upload. Models from earlier runs stay in the session, so take them out of the quote first.
    await site.goto(UPLOAD_URL);
    const fileInput = page.locator('input[type="file"].UploadArea__input');
    await fileInput.waitFor({ state: "attached" });
    await page.waitForTimeout(3000); // the session's earlier models render after the page does
    const cards = page.locator(".UploadModelCard");
    const before = await cards.count();
    const deselectAll = page.getByText("Deselect all files", { exact: true });
    if ((await deselectAll.count()) > 0) {
      await site.click(deselectAll);
      await page.locator(".UploadModelCard--selected").first().waitFor({ state: "detached" });
    }
    await fileInput.setInputFiles(request.file.path);

    // First use only: currency and file unit, and with it Craftcloud's Terms of Use. See `note`.
    const confirm = page.getByRole("button", { name: "Confirm & continue" });
    await confirm.or(cards.nth(before)).first().waitFor();
    if (await confirm.isVisible()) await site.click(confirm);

    await cards.nth(before).waitFor();
    const selected = page.locator(".UploadModelCard--selected");
    await selected.locator(".UploadModelCard__dimensions").first().waitFor();
    const quantityField = selected.locator("input.NumberField__input");
    await quantityField.fill(String(request.quantity));
    await quantityField.blur();
    await page.waitForTimeout(1000);
    expectOneModel(readSelectedModels(await site.html("upload", ".UploadModelList__list")), request);

    // 2. Material.
    await site.click(page.getByRole("button", { name: "See Materials & Prices" }));
    await page.waitForURL(/\/material(\?|$)/);
    await page.locator(".MaterialListItem").first().waitFor();
    if (request.material) {
      await page.locator('input[name="material-search"]').fill(request.material);
      await page.waitForTimeout(2500);
    }
    const materials = readOptions(await site.html("material", STEP_ROOT));
    const material = request.material ? findOption(materials, request.material, "material") : 0;
    if (materials.length === 0) throw siteChanged(VENDOR, "any material");
    await site.click(page.locator(".MaterialListItem").nth(material).getByRole("button", { name: "Select material" }));

    // 3. Finish: the one asked for, or the cheapest listed.
    await page.waitForURL(/\/material\/finish/);
    await stepDone.waitFor({ timeout: OFFERS_TIMEOUT_MS });
    const finishes = readOptions(await site.html("finish", STEP_ROOT));
    const finish = request.finish ? findOption(finishes, request.finish, "finish") : cheapestOption(finishes, "finish");
    await site.click(page.locator(".MaterialListItem").nth(finish).getByRole("button", { name: "Select finish" }));

    // 4. Colour: the cheapest listed.
    await page.waitForURL(/\/material\/color/);
    await page.locator(".MaterialColorListItem").first().waitFor();
    await stepDone.waitFor({ timeout: OFFERS_TIMEOUT_MS });
    const colors = readOptions(await site.html("color", STEP_ROOT));
    const color = cheapestOption(colors, "colour");
    await site.click(page.locator(".MaterialColorListItem").nth(color).getByRole("button", { name: "See offers" }));

    // 5. Offers. They stream in from the print services; read only once Craftcloud says it is done.
    await page.waitForURL(/\/material\/offer/);
    await page.locator(".OfferTableRow").first().waitFor();
    await stepDone.waitFor({ timeout: OFFERS_TIMEOUT_MS });
    return readQuote(await site.html("offers", STEP_ROOT), {
      quantity: request.quantity,
      fileName: request.file.name,
      url: page.url(),
      ...(request.material !== undefined && { material: request.material }),
      ...(request.finish !== undefined && { finish: request.finish }),
    });
  },
};

const clean = (text: string) => text.replace(/ /g, " ").replace(/\s+/g, " ").trim();
const same = (a: string, b: string) => clean(a).toLowerCase() === clean(b).toLowerCase();

export interface SelectedModel {
  name: string;
  quantity: number;
}

/** The models ticked for this quote, from the upload list or the side panel of a later step. */
export function readSelectedModels(html: string): SelectedModel[] {
  return parse(html)
    .querySelectorAll(".UploadModelCard--selected")
    .map((card) => {
      const name = card.querySelector(".FileName")?.text.replace(/\s+/g, "");
      const quantity = Number(card.querySelector("input.NumberField__input")?.getAttribute("value"));
      if (!name || !Number.isInteger(quantity)) throw siteChanged(VENDOR, "the name and quantity of the selected model");
      return { name, quantity };
    });
}

function expectOneModel(models: readonly SelectedModel[], asked: { file?: { name: string }; fileName?: string; quantity: number }): void {
  const fileName = asked.fileName ?? asked.file?.name ?? "";
  const only = models[0];
  if (models.length !== 1 || !only) {
    throw new VendorError("vendor-failure", `Craftcloud has ${models.length} models selected for this quote, not just ${fileName}. The price would not be for this part alone.`);
  }
  if (!same(only.name, fileName)) throw new VendorError("vendor-failure", `Craftcloud is pricing "${only.name}", not ${fileName}.`);
  if (only.quantity !== asked.quantity) {
    throw new VendorError("unsupported", `Craftcloud set the quantity to ${only.quantity}, not the ${asked.quantity} asked for.`);
  }
}

export interface Option {
  name: string;
  /** Best price for this option including shipping, as its card shows it. Absent while Craftcloud is still pricing it. */
  total?: Money;
}

/** The material, finish or colour cards on a step page, in page order. */
export function readOptions(html: string): Option[] {
  const root = parse(html);
  const cards = root.querySelectorAll(".MaterialListItem, .MaterialColorListItem");
  return cards.map((card) => {
    const name = clean(card.querySelector(".MaterialListItem__main .MaterialListItem__name, .MaterialColorListItem__title")?.text ?? "");
    if (!name) throw siteChanged(VENDOR, "the name of a material, finish or colour");
    // The price summary behind each card ends in its total; the card face reads "$94.07 total price".
    const face = card.querySelectorAll(".MaterialListItem__priceDetails .LinkButton__label, .MaterialColorListItem__priceDetails .LinkButton__label").map((node) => clean(node.text));
    const stated = face.find((text) => /total price/i.test(text));
    const summary = card.querySelector(".DetailedPrices__total .Price__value")?.text;
    const total = parseMoney(stated ?? summary ?? "");
    return total ? { name, total } : { name };
  });
}

/** Index of the option the person named. Exact name only: a near match could be a different material. */
export function findOption(options: readonly Option[], wanted: string, kind: string): number {
  const index = options.findIndex((option) => same(option.name, wanted));
  if (index >= 0) return index;
  const listed = options.map((option) => option.name).join(", ");
  throw new VendorError("unsupported", `Craftcloud lists no ${kind} named "${wanted}" for this part.${listed ? ` It lists: ${listed}.` : ""}`);
}

/** Index of the cheapest option on the page. Earlier in page order wins a tie. */
export function cheapestOption(options: readonly Option[], kind: string): number {
  let best = -1;
  options.forEach((option, index) => {
    if (option.total && (best < 0 || option.total.amount < (options[best]?.total?.amount ?? Infinity))) best = index;
  });
  if (best < 0) throw siteChanged(VENDOR, `a priced ${kind}`);
  return best;
}

export interface Offer {
  /** Production plus shipping, as the row's headline price. */
  delivered: Money;
  production: Money;
  /** How the page words the production line, such as "Production (incl. minimum)". */
  productionLabel: string;
  shipping: Money;
  carrier?: string;
  arrives: string;
  productionTime: string;
  shippingTime: string;
  producedIn: string;
  service: string;
  technology?: string;
  importFees: boolean;
}

/** The rows of the "All Offers" table, in page order. */
export function readOffers(html: string): Offer[] {
  return parse(html)
    .querySelectorAll(".OfferTableRow")
    .map((row) => {
      const importFees = /import fees may apply/i.test(row.text);
      // Each row hides a price summary tooltip that repeats the prices. Read the row itself.
      for (const tooltip of row.querySelectorAll(".Tooltip")) tooltip.remove();
      const cells = row.querySelectorAll(".OfferTableCell");
      const [price, delivery, origin] = cells;
      if (!price || !delivery || !origin) throw siteChanged(VENDOR, "the price, delivery and origin of an offer");
      const delivered = parseMoney(price.querySelector(".OfferTableCell__content")?.text ?? "");
      const lines = clean(price.querySelector(".OfferTableCell__subline")?.text ?? "");
      const productionLine = /(\S+)\s*-\s*(Production(?:\s*\([^)]*\))?)/.exec(lines);
      const shippingLine = /(\S+)\s*-\s*Shipping(?:\s*\(([^)]*)\))?/.exec(lines);
      const production = parseMoney(productionLine?.[1] ?? "");
      // An offer with shipping included words it "Free shipping" and shows no shipping amount.
      const shipping = production && /\bfree shipping\b/i.test(lines) ? { amount: 0, currency: production.currency } : parseMoney(shippingLine?.[1] ?? "");
      if (!delivered || !production || !shipping) throw siteChanged(VENDOR, "the production and shipping price of an offer");
      if (delivered.currency !== production.currency || Math.abs(production.amount + shipping.amount - delivered.amount) > 0.011) {
        throw siteChanged(VENDOR, "an offer whose production and shipping add up to its total");
      }
      // "5-10 business days (Production)" may carry a badge such as "Economy" before the shipping line.
      const times = clean(delivery.querySelector(".OfferTableCell__subline")?.text ?? "");
      const service = clean(origin.querySelector(".OfferTableCell__subline a")?.text ?? "");
      const producedIn = clean(origin.querySelector(".OfferTableCell__content")?.text ?? "");
      const productionTime = /(\d[^()]*?)\s*\(Production\)/.exec(times)?.[1];
      const shippingTime = /(\d[^()]*?)\s*\(Shipping\)/.exec(times)?.[1];
      if (!service || !producedIn || !productionTime || !shippingTime) throw siteChanged(VENDOR, "the print service and lead time of an offer");
      const technology = /Technology:\s*(.+)$/.exec(clean(origin.querySelector(".OfferTableCell__subline p")?.text ?? ""))?.[1];
      const carrier = shippingLine?.[2];
      return {
        delivered,
        production,
        productionLabel: productionLine?.[2] ?? "Production",
        shipping,
        ...(carrier !== undefined && { carrier }),
        arrives: clean(delivery.querySelector(".OfferTableCell__content")?.text ?? ""),
        productionTime,
        shippingTime,
        producedIn,
        service,
        ...(technology !== undefined && { technology }),
        importFees,
      };
    });
}

export interface Asked {
  quantity: number;
  fileName: string;
  material?: string;
  finish?: string;
  url?: string;
}

const money = (value: Money) => `${value.amount.toFixed(2)} ${value.currency}`;

/** The cheapest offer on the offers page, as a quote. Throws unless the page priced this part, quantity and material. */
export function readQuote(html: string, asked: Asked): Quote {
  const root = parse(html);
  const status = root.querySelector('[data-testid="price-request-progress"]')?.getAttribute("data-test-status");
  if (status !== "done") throw new VendorError("vendor-failure", "Craftcloud was still collecting offers, so the cheapest one is not known yet.");

  expectOneModel(readSelectedModels(html), asked);
  const headline = clean(root.querySelector(".MaterialPageHeadline")?.text ?? "");
  if (!/^Offers for your 1 model(?![a-z])/.test(headline)) throw siteChanged(VENDOR, 'the "Offers for your 1 model" headline');

  // The highlighted offers say how many parts their totals cover.
  const labels = root.querySelectorAll(".OfferCard__priceLabel").map((node) => clean(node.text));
  const counts = labels.map((label) => /·\s*(\d+)\s+parts?/i.exec(label)?.[1]).filter((count) => count !== undefined);
  if (counts.length === 0) throw siteChanged(VENDOR, "the number of parts the offers are priced for");
  const other = counts.find((count) => Number(count) !== asked.quantity);
  if (other !== undefined) throw new VendorError("unsupported", `Craftcloud priced ${other} parts, not the ${asked.quantity} asked for.`);

  const config = stepValues(root);
  if (asked.material && !same(config.material, asked.material)) {
    throw new VendorError("unsupported", `Craftcloud priced ${config.material}, not the ${asked.material} asked for.`);
  }
  if (asked.finish && !same(config.finish, asked.finish)) {
    throw new VendorError("unsupported", `Craftcloud priced the ${config.finish} finish, not the ${asked.finish} asked for.`);
  }

  const offers = readOffers(html);
  const best = offers.reduce<Offer | undefined>((low, offer) => (!low || offer.delivered.amount < low.delivered.amount ? offer : low), undefined);
  if (!best) throw new VendorError("unsupported", `Craftcloud showed no offers for ${config.material}, ${config.finish}, ${config.color}.`);
  const available = clean(root.querySelector(".MaterialListHeader__column")?.text ?? "");
  const leadTimeDays = parseLeadTimeDays(best.productionTime);

  return {
    quantity: asked.quantity,
    currency: best.production.currency,
    total: best.production.amount,
    ...(leadTimeDays !== undefined && { leadTimeDays }),
    ...(asked.url !== undefined && { url: asked.url }),
    excludes: [
      `shipping (${money(best.shipping)}${best.carrier ? ` via ${best.carrier}` : ""}, which makes ${money(best.delivered)} delivered)`,
      ...(best.importFees ? ["import fees"] : []),
    ],
    notes: [
      `Craftcloud is a marketplace. This is its cheapest offer by delivered price: ${best.service}, produced in ${best.producedIn}${best.technology ? ` (${best.technology})` : ""}.`,
      `Priced: ${config.material}, ${config.finish} finish, ${config.color}, ${asked.quantity} × ${asked.fileName}.` +
        (asked.material ? "" : " No material was asked for, so this is the first material Craftcloud listed.") +
        ` ${asked.finish ? "Colour is" : "Finish and colour are"} the cheapest Craftcloud listed.`,
      `The page words the price line as "${best.productionLabel}". Lead time is production only (${best.productionTime}); shipping adds ${best.shippingTime}; Craftcloud estimates arrival ${best.arrives}.`,
      `${available || "Other offers"} for this configuration${offers.length > 1 ? `, up to ${money(offers.reduce((high, offer) => (offer.delivered.amount > high.amount ? offer.delivered : high), best.delivered))} delivered among the ${offers.length} cheapest` : ""}. Currency and destination are the ones Craftcloud chose for this browser's location.`,
    ],
  };
}

function stepValues(root: HTMLElement): { material: string; finish: string; color: string } {
  const values = new Map<string, string>();
  for (const label of root.querySelectorAll(".StepBarItem__label")) {
    const value = label.querySelector(".StepBarItem__value");
    if (value) values.set(clean(label.text).split(" - ")[0]?.toLowerCase() ?? "", clean(value.text));
  }
  const [material, finish, color] = [values.get("material"), values.get("finish"), values.get("color")];
  if (!material || !finish || !color) throw siteChanged(VENDOR, "the material, finish and colour the offers are for");
  return { material, finish, color };
}
