import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { chooseMaterial, daysUntil, dxfUnits, readMaterials, readQuote, sendcutsend } from "../../../src/browser/vendors/sendcutsend.js";
import type { Site } from "../../../src/browser/runtime.js";
import type { QuoteRequest } from "../../../src/vendor.js";

// Saved from the live site on 2026-12-14: clamp_plate.dxf, 5052 H32 Aluminum .125", quantity 2.
const fixture = (name: string) => readFileSync(new URL(`../../fixtures/browser/sendcutsend/${name}.html`, import.meta.url), "utf8");
const rows = readMaterials(fixture("materials"));
const aluminum = { name: "5052 H32 Aluminum", thickness: ".125" };
const context = { quantity: 2, shownQuantity: "2", material: aluminum, today: new Date(2026, 11, 14) };

test("reads every material and thickness in the List View", () => {
  expect(rows).toHaveLength(181);
  expect(rows[0]).toEqual({ index: 0, name: "ABS Black", thickness: ".125" });
  expect(rows.filter((row) => row.name === "5052 H32 Aluminum").map((row) => row.thickness)).toEqual([
    ".040", ".063", ".080", ".090", ".100", ".125", ".187", ".250", ".313", ".375", ".500",
  ]);
});

test("finds the one row a request means", () => {
  expect(chooseMaterial(rows, "5052 H32 Aluminum .125")).toEqual({ index: 32, ...aluminum });
  expect(chooseMaterial(rows, '5052 aluminum 0.125"')).toMatchObject(aluminum);
  expect(chooseMaterial(rows, "0.125 in 5052 h32 aluminum")).toMatchObject(aluminum);
  expect(chooseMaterial(rows, "5052 aluminum 3.2mm")).toMatchObject(aluminum);
  expect(chooseMaterial(rows, "304 stainless .125")).toMatchObject({ name: "Stainless Steel (304 series)", thickness: ".125" });
  expect(chooseMaterial(rows, "Brass .125")).toMatchObject({ name: "Brass", thickness: ".125" });
});

test("refuses to pick a material or a thickness for the person", () => {
  expect(() => chooseMaterial(rows, "aluminum .125")).toThrow(/more than one SendCutSend material: 2024 T3 Aluminum; 5052 H32 Aluminum/);
  expect(() => chooseMaterial(rows, "5052 aluminum")).toThrow(/Name a thickness: 5052 H32 Aluminum comes in \.040", \.063"/);
  expect(() => chooseMaterial(rows, "5052 aluminum 3mm")).toThrow(/no 5052 H32 Aluminum at 3mm/);
  expect(() => chooseMaterial(rows, "5052 aluminum .130")).toThrow(/no 5052 H32 Aluminum at \.130/);
  expect(() => chooseMaterial(rows, "unobtainium .125")).toThrow(/lists no material matching "unobtainium"/);
  expect(() => chooseMaterial(rows, ".125")).toThrow(/needs a material name/);
});

test("reads the subtotal the page showed for the quantity and material asked for", () => {
  expect(readQuote(fixture("quote"), context)).toEqual({
    quantity: 2,
    currency: "USD",
    total: 7.76,
    unitPrice: 3.88,
    leadTimeDays: 1,
    url: "https://app.sendcutsend.com/customer#/quote",
    excludes: ["shipping", "tax"],
    notes: [
      'Material: 5052 H32 Aluminum, .125" (3.2 MM).',
      "SendCutSend read the drawing as 70 x 40 mm.",
      "Cut only: no bending, tapping, hardware or finishing was selected.",
      "Arrives as soon as: Tue, Dec 15 (SendCutSend's estimate, shown before a delivery address is known).",
    ],
  });
});

test("refuses a price for another quantity than the one asked for", () => {
  expect(() => readQuote(fixture("quote"), { ...context, shownQuantity: "1" })).toThrow(/priced quantity 1, not the 2 asked for/);
});

test("refuses a subtotal that is not the quantity times the price each", () => {
  // The page's subtotal is for 2; asking it to stand for 5 must fail even if the box said 5.
  expect(() => readQuote(fixture("quote"), { ...context, quantity: 5, shownQuantity: "5" })).toThrow(/subtotal of 7.76 that is not 5 x 3.88/);
});

test("refuses a price when the site read a millimetre drawing as inches, or the other way round", () => {
  const html = fixture("quote");
  expect(readQuote(html, { ...context, units: "mm" }).total).toBe(7.76);
  // What the site showed on 2026-12-14 for a 60 x 40 mm plate before fab chose the units: 60" x 40", and $2,976.30 for ten.
  const asInches = html.replace(">70 x 40 mm<", '>70" x 40"<');
  expect(asInches).not.toBe(html);
  expect(() => readQuote(asInches, { ...context, units: "mm" })).toThrow(/read the drawing as 70" x 40", but the DXF says it is drawn in millimetres/);
  expect(() => readQuote(html, { ...context, units: "in" })).toThrow(/but the DXF says it is drawn in inches/);
  // A DXF that states no units leaves the site's reading alone; the size is still reported in the notes.
  expect(readQuote(asInches, context).notes).toContain('SendCutSend read the drawing as 70" x 40".');
});

test("refuses a price for another material or thickness than the one asked for", () => {
  const html = fixture("quote");
  expect(() => readQuote(html, { ...context, material: { name: "6061 T6 Aluminum", thickness: ".125" } })).toThrow(/priced 5052 H32 Aluminum/);
  expect(() => readQuote(html, { ...context, material: { name: "5052 H32 Aluminum", thickness: ".250" } })).toThrow(/priced 5052 H32 Aluminum \.125"/);
});

test("throws when the page is not the quote dialog", () => {
  expect(() => readQuote("<div>Welcome Back!</div>", context)).toThrow(/Could not find the selected material/);
  expect(() => readMaterials("<table><tbody></tbody></table>")).toThrow(/Could not find the material and thickness list/);
  expect(() => readQuote(fixture("quote").replace(/class="cash"/g, 'class="gone"'), context)).toThrow(/Could not find the price each/);
});

test("turns a printed arrival date into days, across a year end", () => {
  expect(daysUntil("Tue, Dec 15", new Date(2026, 11, 14))).toBe(1);
  expect(daysUntil("Mon, Jan 4", new Date(2026, 11, 28))).toBe(7);
  expect(daysUntil("soon", new Date(2026, 11, 14))).toBeUndefined();
});

test("asks for a material, DXF and no finish before opening any page", async () => {
  const file = { path: "/tmp/a.dxf", name: "a.dxf", format: "dxf", sizeBytes: 1, read: async () => new Uint8Array() } as const;
  const untouched = undefined as unknown as Site;
  const quote = (request: QuoteRequest) => sendcutsend.quote?.(request, untouched);
  await expect(quote({ file, quantity: 1 })).rejects.toMatchObject({ code: "rejected", message: expect.stringContaining("no default material") });
  await expect(quote({ file: { ...file, name: "a.step", format: "step" }, quantity: 1, material: "5052 .125" })).rejects.toMatchObject({ code: "unsupported" });
  await expect(quote({ file, quantity: 1, material: "5052 .125", finish: "anodize" })).rejects.toMatchObject({ code: "unsupported" });
});

test("the drawing's own units are read from its header, and only inches or millimetres", () => {
  const header = (code: number) => `0\nSECTION\n  2\nHEADER\n  9\n$INSUNITS\n 70\n${code}\n0\nENDSEC\n`;
  expect(dxfUnits(header(4))).toBe("mm");
  expect(dxfUnits(header(1))).toBe("in");
  expect(dxfUnits(header(0))).toBeUndefined();
  expect(dxfUnits("0\nSECTION\n2\nENTITIES\n0\nENDSEC\n")).toBeUndefined();
});
