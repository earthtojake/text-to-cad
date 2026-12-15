import { readFile } from "node:fs/promises";
import { expect, test } from "vitest";
import { chooseMaterial, pcbway, readQuote, type MaterialOption } from "../../../src/browser/vendors/pcbway.js";
import { VendorError } from "../../../src/vendor.js";

const fixture = (name: string) => readFile(new URL(`../../fixtures/browser/pcbway/${name}.html`, import.meta.url), "utf8");
const cnc = { quantity: 2, fileName: "mirror_left.step", service: "CNC machining" };
const print = { quantity: 2, fileName: "planetary_gear_assembly.stl", service: "3D printing" };

function thrown(run: () => unknown): VendorError {
  try {
    run();
  } catch (error) {
    if (error instanceof VendorError) return error;
    throw error;
  }
  throw new Error("expected a VendorError");
}

test("the CNC machining panel for two of a STEP part is read as the price it shows", async () => {
  expect(readQuote(await fixture("cnc-step-qty2"), cnc)).toEqual({
    quantity: 2,
    currency: "USD",
    total: 377.51,
    leadTimeDays: 5,
    url: "https://www.pcbway.com/rapid-prototyping/manufacture/",
    excludes: ["shipping", "VAT", "customs duties"],
    notes: [
      "Priced on PCBWay's CNC machining page: Aluminum 6061-T6, Threads: No, Inserts: No, quantity 2.",
      "Lead time shown: 3-5 Business Days, before shipping.",
      "Shipping estimate shown, not in the total: $28.95 (DHL to UNITED STATES OF AMERICA).",
    ],
    provisional: "Note: The price currently displayed is the system's pre-quotation (for reference ONLY), and the official quotation will be generated after manual review by engineer in according to the complexity of the part structure and process requirements.",
  });
});

test("the 3D printing panel for two of an STL part is read as the price it shows", async () => {
  const quote = readQuote(await fixture("print-stl-qty2"), print);
  expect(quote).toMatchObject({ quantity: 2, currency: "USD", total: 32.57, leadTimeDays: 3, excludes: ["shipping", "VAT", "customs duties"] });
  expect(quote.provisional).toContain("pre-quotation (for reference ONLY)");
  expect(quote.notes?.[0]).toBe("Priced on PCBWay's 3D printing page: Standard white material (UTR 8360), Material Color: Matte white, quantity 2.");
});

test("the panel after a named material was clicked shows that material and its price", async () => {
  const quote = readQuote(await fixture("cnc-step-316l-qty2"), { ...cnc, accepted: ["Stainless steel 316L"] });
  expect(quote).toMatchObject({ quantity: 2, currency: "USD", total: 1462.28, leadTimeDays: 5 });
  expect(quote.notes?.[0]).toBe("Priced on PCBWay's CNC machining page: Stainless steel 316L, Threads: No, Inserts: No, quantity 2.");
});

test("the total is the subtotal, without the shipping the panel adds below it", async () => {
  const html = await fixture("cnc-step-qty2");
  expect(html).toContain('id="cncTotalMoney">$406.46');
  expect(readQuote(html, cnc).total).toBe(377.51);
});

test("a panel that priced another quantity is refused", async () => {
  const html = await fixture("cnc-step-qty2");
  expect(thrown(() => readQuote(html, { ...cnc, quantity: 5 }))).toMatchObject({ code: "unsupported", message: "PCBWay priced a quantity of 2, not the requested 5." });
});

test("a panel that priced another material than the one asked for is refused", async () => {
  const html = await fixture("cnc-step-qty2");
  expect(readQuote(html, { ...cnc, accepted: ["Aluminum 6061-T6"] }).total).toBe(377.51);
  expect(thrown(() => readQuote(html, { ...cnc, accepted: ["Stainless steel 316L"] }))).toMatchObject({
    code: "unsupported",
    message: 'PCBWay priced "Aluminum 6061-T6", not the requested material (Stainless steel 316L).',
  });
});

test("a panel for another file, or no panel at all, is not read", async () => {
  const html = await fixture("print-stl-qty2");
  expect(thrown(() => readQuote(html, cnc))).toMatchObject({ code: "vendor-failure", message: expect.stringContaining("mirror_left.step") });
  expect(thrown(() => readQuote("", cnc)).code).toBe("vendor-failure");
});

test('a panel that shows "RFQ" where the price goes is not a quote', async () => {
  // The page prints "RFQ" in the price places when it will not price a part online. Only the two price texts are swapped here.
  const html = (await fixture("cnc-step-qty2")).replace('js-title-price">$377.51<', 'js-title-price">RFQ<').replace('class="price">$377.51<', 'class="price">RFQ<');
  expect(thrown(() => readQuote(html, cnc))).toMatchObject({ code: "unsupported", message: expect.stringContaining('PCBWay showed "RFQ" instead of a price') });
});

const options: MaterialOption[] = [
  { id: "3", name: "Aluminum" },
  { id: "6", name: "Stainless steel" },
  { id: "31", name: "ABS" },
  { id: "4", parent: "3", name: "Aluminum 6061-T6" },
  { id: "399", parent: "3", name: "Aluminum 6061-T651" },
  { id: "62", parent: "3", name: "Aluminum 7075-T6" },
  { id: "7", parent: "6", name: "Stainless steel 304" },
  { id: "64", parent: "6", name: "Stainless steel 316L" },
  { id: "70", parent: "31", name: "ABS" },
];

test("a grade is found by its full name, by a part of it that fits one grade, or left to the site when only the material is named", () => {
  expect(chooseMaterial(options, "aluminum 7075-t6", "CNC machining")).toEqual({ material: options[0], grade: options[5], accepted: ["Aluminum 7075-T6"] });
  expect(chooseMaterial(options, "Aluminum 6061-T6", "CNC machining").grade).toEqual(options[3]);
  expect(chooseMaterial(options, "316L", "CNC machining")).toEqual({ material: options[1], grade: options[7], accepted: ["Stainless steel 316L"] });
  expect(chooseMaterial(options, "Stainless steel", "CNC machining")).toEqual({ material: options[1], accepted: ["Stainless steel 304", "Stainless steel 316L"] });
  expect(chooseMaterial(options, "ABS", "CNC machining").grade).toEqual(options[8]);
});

test("a material that fits nothing, or more than one grade, is refused and never picked", () => {
  expect(thrown(() => chooseMaterial(options, "6061", "CNC machining"))).toMatchObject({
    code: "unsupported",
    message: '"6061" fits more than one PCBWay CNC machining material: Aluminum 6061-T6; Aluminum 6061-T651. Name one.',
  });
  expect(thrown(() => chooseMaterial(options, "Inconel", "CNC machining"))).toMatchObject({
    code: "unsupported",
    message: 'PCBWay lists no CNC machining material matching "Inconel". It lists: Aluminum, Stainless steel, ABS.',
  });
  expect(thrown(() => chooseMaterial([], "Aluminum", "CNC machining")).code).toBe("vendor-failure");
});

test("the adapter quotes parts, not boards, and its note carries PCBWay's own caveat and terms", () => {
  expect(pcbway.searchParts).toBeUndefined();
  expect(pcbway.capabilities?.processes).toEqual(["cnc-machining", "3d-printing"]);
  expect(pcbway.capabilities?.fileFormats).not.toContain("zip");
  expect(pcbway.capabilities).toMatchObject({ source: "https://www.pcbway.com/rapid-prototyping/manufacture/", retrieved: "2026-12-14" });
  expect(pcbway.note).toContain("https://www.pcbway.com/terms_service.html");
  expect(pcbway.note).toContain("pre-quotation (for reference ONLY)");
  expect(pcbway.note).toContain("never clicks Submit Request");
  expect(new URL(pcbway.loginUrl).host).toBe("www.pcbway.com");
});
