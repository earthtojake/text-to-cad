import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { cheapestOption, craftcloud, findOption, readOffers, readOptions, readQuote, readSelectedModels } from "../../../src/browser/vendors/craftcloud.js";

// Saved from the live site on 2026-12-14: planetary_gear_assembly.stl, quantity 2, no account.
// The plain names are a run with no material asked for; "petg-" is a run that asked for "petg".
// "offers-loading" is the offers page saved while Craftcloud was still collecting offers.
const fixture = (name: string) => readFileSync(new URL(`../../fixtures/browser/craftcloud/${name}.html`, import.meta.url), "utf8");
const asked = { quantity: 2, fileName: "planetary_gear_assembly.stl" };

test("says what is automated and where the terms are", () => {
  expect(craftcloud.id).toBe("craftcloud");
  expect(craftcloud.consentEnv).toBe("FAB_CRAFTCLOUD_ALLOW_BROWSER");
  expect(craftcloud.note).toMatch(/Terms of Use/);
  expect(craftcloud.note).toMatch(/never adds anything to the cart/);
});

test("reads the one model ticked for the quote, among older uploads left in the session", () => {
  expect(fixture("upload").match(/class="UploadModelCard[ "]/g)?.length).toBeGreaterThan(1);
  expect(readSelectedModels(fixture("upload"))).toEqual([{ name: "planetary_gear_assembly.stl", quantity: 2 }]);
  expect(readSelectedModels(fixture("offers"))).toEqual([{ name: "planetary_gear_assembly.stl", quantity: 2 }]);
});

test("reads the materials, finishes and colours a step lists", () => {
  expect(readOptions(fixture("material")).map((option) => option.name)).toEqual(["SLS Nylon PA12", "PETG", "316L Stainless Steel", "Aluminum (AlSi10Mg)"]);
  expect(readOptions(fixture("petg-material")).map((option) => option.name)).toEqual(["PETG", "PETG-ESD", "PETG-HT", "Recycled rPETG"]);
  expect(readOptions(fixture("finish")).slice(0, 2)).toEqual([
    { name: "Standard", total: { amount: 94.07, currency: "USD" } },
    { name: "Shot Peened", total: { amount: 94.78, currency: "USD" } },
  ]);
  expect(readOptions(fixture("petg-finish"))).toEqual([
    { name: "Standard", total: { amount: 32.67, currency: "USD" } },
    { name: "Sanded", total: { amount: 77.82, currency: "USD" } },
  ]);
  const colors = readOptions(fixture("color"));
  expect(colors).toHaveLength(13);
  expect(colors[0]).toEqual({ name: "Solid White", total: { amount: 94.07, currency: "USD" } });
});

test("matches a material by its exact name only, and picks the cheapest finish and colour", () => {
  const searched = readOptions(fixture("petg-material"));
  expect(findOption(searched, "petg", "material")).toBe(0);
  expect(findOption(searched, " PETG-HT ", "material")).toBe(2);
  expect(() => findOption(searched, "PET", "material")).toThrow(/no material named "PET".*It lists: PETG, PETG-ESD, PETG-HT, Recycled rPETG/);
  expect(findOption(readOptions(fixture("finish")), "polished", "finish")).toBe(4);
  expect(cheapestOption(readOptions(fixture("finish")), "finish")).toBe(0);
  expect(cheapestOption(readOptions(fixture("color")), "colour")).toBe(0);
  expect(cheapestOption([{ name: "a", total: { amount: 3, currency: "USD" } }, { name: "b" }, { name: "c", total: { amount: 2, currency: "USD" } }], "x")).toBe(2);
  // The material list was saved before Craftcloud had priced it: there is nothing to rank.
  expect(() => cheapestOption(readOptions(fixture("material")), "material")).toThrow(/Could not find a priced material/);
});

test("reads every offer row with its production and shipping split", () => {
  const offers = readOffers(fixture("offers"));
  expect(offers).toHaveLength(10);
  expect(offers[0]).toEqual({
    delivered: { amount: 94.07, currency: "USD" },
    production: { amount: 86.07, currency: "USD" },
    productionLabel: "Production",
    shipping: { amount: 8, currency: "USD" },
    carrier: "YunExpress",
    arrives: "Dec. 25 - Jan. 7",
    productionTime: "4-7 business days",
    shippingTime: "4-10 business days",
    producedIn: "Hong Kong",
    service: "3DSPRO Limited",
    technology: "SLS",
    importFees: true,
  });
  for (const offer of offers) expect(offer.production.amount + offer.shipping.amount).toBeCloseTo(offer.delivered.amount, 2);
  // A badge ("Economy") sits between the production and shipping times on this row.
  expect(readOffers(fixture("petg-offers"))[0]).toMatchObject({ productionTime: "5-10 business days", shippingTime: "1-4 business days", service: "Detroit 3D Manufacturing", importFees: false });
});

test("returns the cheapest offer for the default material as the quote", () => {
  expect(readQuote(fixture("offers"), { ...asked, url: "https://craftcloud3d.com/en/material/offer" })).toEqual({
    quantity: 2,
    currency: "USD",
    total: 86.07,
    leadTimeDays: 7,
    url: "https://craftcloud3d.com/en/material/offer",
    excludes: ["shipping (8.00 USD via YunExpress, which makes 94.07 USD delivered)", "import fees"],
    notes: [
      "Craftcloud is a marketplace. This is its cheapest offer by delivered price: 3DSPRO Limited, produced in Hong Kong (SLS).",
      "Priced: SLS Nylon PA12, Standard finish, Solid White, 2 × planetary_gear_assembly.stl. No material was asked for, so this is the first material Craftcloud listed. Finish and colour are the cheapest Craftcloud listed.",
      'The page words the price line as "Production". Lead time is production only (4-7 business days); shipping adds 4-10 business days; Craftcloud estimates arrival Dec. 25 - Jan. 7.',
      "56 offers available for this configuration, up to 114.66 USD delivered among the 10 cheapest. Currency and destination are the ones Craftcloud chose for this browser's location.",
    ],
  });
});

test("returns the cheapest offer for the material asked for", () => {
  const quote = readQuote(fixture("petg-offers"), { ...asked, material: "petg" });
  expect(quote).toMatchObject({ quantity: 2, currency: "USD", total: 25.42, leadTimeDays: 10, excludes: ["shipping (7.25 USD via USPS, which makes 32.67 USD delivered)"] });
  expect(quote.notes?.[0]).toMatch(/Detroit 3D Manufacturing, produced in Michigan, United States \(FDM\)/);
  expect(quote.notes?.[1]).toBe("Priced: PETG, Standard finish, White, 2 × planetary_gear_assembly.stl. Finish and colour are the cheapest Craftcloud listed.");
});

test("refuses a page that priced something other than what was asked", () => {
  expect(() => readQuote(fixture("offers"), { ...asked, quantity: 3 })).toThrow(/set the quantity to 2, not the 3 asked for/);
  expect(() => readQuote(fixture("offers"), { ...asked, fileName: "mirror_left.step" })).toThrow(/is pricing "planetary_gear_assembly.stl", not mirror_left.step/);
  expect(() => readQuote(fixture("offers"), { ...asked, material: "PETG" })).toThrow(/priced SLS Nylon PA12, not the PETG asked for/);
  expect(() => readQuote(fixture("offers"), { ...asked, finish: "Polished" })).toThrow(/priced the Standard finish, not the Polished asked for/);
});

test("refuses to read offers that are still loading, or a page that is not the offers page", () => {
  expect(() => readQuote(fixture("offers-loading"), asked)).toThrow(/still collecting offers/);
  expect(() => readQuote(fixture("color"), asked)).toThrow(/Could not find .* on the Craftcloud page/);
  expect(() => readQuote(fixture("upload"), asked)).toThrow();
});

test("an offer with free shipping is read with a shipping price of zero", () => {
  const free = readOffers(fixture("free-shipping-offers")).filter((offer) => offer.shipping.amount === 0);
  expect(free).toHaveLength(1);
  expect(free[0]).toMatchObject({ delivered: { amount: 66.85, currency: "USD" }, production: { amount: 66.85, currency: "USD" }, importFees: true });
});
