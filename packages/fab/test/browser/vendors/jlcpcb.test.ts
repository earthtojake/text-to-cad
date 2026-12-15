import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { jlcpcb, readListing, readQuote, readSpec, readSpecQuote } from "../../../src/browser/vendors/jlcpcb.js";
import { FILE_FORMATS, PROCESSES } from "../../../src/vendor.js";

// Saved from jlc3dp.com/3d-printing-quote on 2026-12-14, quantity 2, no account.
//   quote      planetary_gear_assembly.stl as JLC3DP priced it by default
//   spec-open  its Edit Specifications panel as it opened
//   spec       the same panel after choosing MJF(Nylon), PA12-HP Nylon
//   assembly   mirror_left.step, which JLC3DP refused to price
const fixture = (name: string) => readFileSync(new URL(`../../fixtures/browser/jlcpcb/${name}.html`, import.meta.url), "utf8");
const asked = { quantity: 2, fileName: "planetary_gear_assembly.stl" };

test("describes the 3D printing service it quotes, not circuit boards", () => {
  expect(jlcpcb.id).toBe("jlcpcb");
  expect(jlcpcb.consentEnv).toBe("FAB_JLCPCB_ALLOW_BROWSER");
  expect(jlcpcb.note).toMatch(/not circuit boards/);
  const capabilities = jlcpcb.capabilities;
  expect(capabilities).toMatchObject({
    processes: ["3d-printing", "metal-3d-printing"],
    fileFormats: ["stl", "step", "3mf", "obj"],
    source: "https://jlc3dp.com/capabilities/3d-printing-service",
    retrieved: "2026-12-14",
  });
  for (const process of capabilities?.processes ?? []) expect(PROCESSES).toContain(process);
  for (const format of capabilities?.fileFormats ?? []) expect(FILE_FORMATS).toContain(format);
  expect(capabilities?.materials).toContain("PA12-HP Nylon");
});

test("reads the part's row and Charge Details", () => {
  expect(readListing(fixture("quote"), asked)).toEqual({
    material: "9600 Resin",
    color: "White",
    finish: "Sanding-General Sanding",
    size: "14×14×1.4 cm, Volume: 100.62 cm³",
    total: { amount: 15.7, currency: "USD" },
    buildTime: "Standard: 3 days",
    otherBuildTimes: ["Expedited: 1 day 18.32 USD"],
    shipping: { price: { amount: 15.15, currency: "USD" }, method: "Global Standard Direct Line", time: "8-10 business days" },
    subjectToReview: true,
    specialCases: true,
  });
});

test("returns the listed price for the quantity asked for", () => {
  expect(readQuote(fixture("quote"), { ...asked, url: "https://jlc3dp.com/3d-printing-quote" })).toEqual({
    quantity: 2,
    currency: "USD",
    total: 15.7,
    leadTimeDays: 3,
    url: "https://jlc3dp.com/3d-printing-quote",
    excludes: [
      "shipping (JLC3DP estimates 15.15 USD by Global Standard Direct Line, 8-10 business days, to the location it chose for this browser)",
      "import duties and taxes",
    ],
    notes: [
      "JLC3DP 3D printing, not a JLCPCB circuit board. Priced: 9600 Resin, White, surface finish Sanding-General Sanding, 2 × planetary_gear_assembly.stl (14×14×1.4 cm, Volume: 100.62 cm³). No material was asked for, so this is the material JLC3DP chose by default.",
      'Build time "Standard: 3 days"; lead time is build time only. Also offered: Expedited: 1 day 18.32 USD.',
      'The page says: "Additional charges may apply for special cases" (https://jlc3dp.com/help/article/218-3D-Printing-Special-Charges-Case).',
    ],
    provisional: "The final price is subject to review.",
  });
  expect(readQuote(fixture("quote"), { ...asked, material: "9600 resin" }).total).toBe(15.7);
});

test("refuses a row that is not the part, quantity, material or finish asked for", () => {
  expect(() => readQuote(fixture("quote"), { ...asked, quantity: 5 })).toThrow(/priced a quantity of 2, not the 5 asked for/);
  expect(() => readQuote(fixture("quote"), { ...asked, fileName: "other.stl" })).toThrow(/is pricing "planetary_gear_assembly.stl", not other.stl/);
  expect(() => readQuote(fixture("quote"), { ...asked, material: "PA12-HP Nylon" })).toThrow(/priced 9600 Resin, not the PA12-HP Nylon asked for/);
  expect(() => readQuote(fixture("quote"), { ...asked, finish: "Spray Painting" })).toThrow(/does not change finishes/);
});

test("a part JLC3DP will not price is unsupported, with the page's reason, never the stale total beside it", () => {
  // Charge Details still showed a total (left from the demo part) next to this unpriced row.
  expect(fixture("assembly")).toMatch(/Total Price/);
  expect(() => readQuote(fixture("assembly"), { quantity: 2, fileName: "mirror_left.step" })).toThrowError(
    expect.objectContaining({ code: "unsupported", message: 'JLC3DP did not price mirror_left.step: "Assembly detected. Please split it before placing your order."' }),
  );
});

test("reads the Edit Specifications panel", () => {
  const opened = readSpec(fixture("spec-open"));
  expect(opened.technologies.map((option) => option.name)).toEqual(["SLA(Resin)", "MJF(Nylon)", "SLM(Metal)", "FDM(Plastic)", "SLS(Nylon)", "WJP(Resin)", "BJ(Metal)"]);
  expect(opened.technologies.filter((option) => option.selected)).toEqual([{ name: "SLA(Resin)", selected: true }]);
  expect(opened.materials).toHaveLength(12);
  expect(opened.materials.filter((option) => option.selected)).toEqual([{ name: "9600 Resin", selected: true }]);
  // The panel's price is for the whole quantity: it equals the listed total.
  expect(opened).toMatchObject({ quantity: 2, total: { amount: 15.7, currency: "USD" } });

  const nylon = readSpec(fixture("spec"));
  expect(nylon.materials).toEqual([
    { name: "PA12-HP Nylon", selected: true },
    { name: "PAC-HP Nylon", selected: false },
    { name: "PA11-HP Nylon", selected: false },
    { name: "PA12S-HP Nylon", selected: false },
  ]);
  expect(nylon.colors).toEqual([{ name: "Black", selected: true }, { name: "Natural Gray", selected: false }]);
});

test("returns the panel's price for another material", () => {
  expect(readSpecQuote(fixture("spec"), { ...asked, material: "pa12-hp nylon" })).toEqual({
    quantity: 2,
    currency: "USD",
    total: 75.86,
    excludes: ["shipping", "import duties and taxes"],
    notes: [
      "JLC3DP 3D printing, not a JLCPCB circuit board. Priced: PA12-HP Nylon (MJF(Nylon)), Black, 2 × planetary_gear_assembly.stl, with the surface finish and other options JLC3DP selects by default for this material.",
      "Read from the Edit Specifications panel without saving it, so the page showed no build time or shipping estimate for this material.",
    ],
    provisional: "The final price is subject to review.",
  });
});

test("refuses a panel that shows another material or quantity than asked", () => {
  expect(() => readSpecQuote(fixture("spec"), { ...asked, material: "PA11-HP Nylon" })).toThrow(/priced PA12-HP Nylon, not the PA11-HP Nylon asked for/);
  expect(() => readSpecQuote(fixture("spec-open"), { ...asked, material: "PA12-HP Nylon" })).toThrow(/priced 9600 Resin/);
  expect(() => readSpecQuote(fixture("spec"), { ...asked, quantity: 1, material: "PA12-HP Nylon" })).toThrow(/priced a quantity of 2, not the 1 asked for/);
  expect(() => readSpecQuote(fixture("spec"), { ...asked, material: "PA12-HP Nylon", finish: "Dyeing" })).toThrow(/does not change surface finishes/);
  expect(() => readSpec(fixture("quote"))).toThrow(/Could not find the technologies and materials/);
});
