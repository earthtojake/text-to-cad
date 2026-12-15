/**
 * PCBWay: online prices for CNC machining and 3D printing from the public
 * "CNC | 3D Printing" quote page. PCB and Gerber quoting is not touched.
 *
 * Seen on 2026-12-14, signed out: https://www.pcbway.com/rapid-prototyping/manufacture/
 * has one tile per service (CNC machining, Sheet metal, 3D printing, Injection
 * molding). Dropping a file on the active tile's upload box prices it within a
 * few seconds with that tile's default material, and a panel on the right
 * shows "Subtotal (1 part)", the lead time, the file name, the material, the
 * quantity and the price. Clicking a material and a grade, or changing the
 * quantity box, reprices it. The adapter stops there. The panel ends in a
 * "Submit Request" button, which is never clicked.
 *
 * Under the price the page says: "Note: The price currently displayed is the
 * system's pre-quotation (for reference ONLY), and the official quotation will
 * be generated after manual review by engineer ...". That sentence is returned
 * as the first note of every quote.
 *
 * Runs made: a STEP file on the CNC machining tile (default material, and
 * "316L" as a named material, quantities 1 and 2) and an STL file on the 3D
 * printing tile (default material, quantity 2). IGES, OBJ and 3MF uploads,
 * naming a material on the 3D printing tile, sheet metal, injection molding,
 * finishes and every other option on the page were not run. After about
 * fifteen page loads in half an hour the site answered one load with a 403.
 */
import { parse, type HTMLElement } from "node-html-parser";
import type { Capabilities, FileFormat, Process, Quote } from "../../vendor.js";
import { VendorError } from "../../vendor.js";
import type { BrowserAdapter } from "../adapter.js";
import { parseLeadTimeDays, parseMoney, siteChanged } from "../parse.js";

const NAME = "PCBWay";
const QUOTE_URL = "https://www.pcbway.com/rapid-prototyping/manufacture/";
const PANEL = ".order-price";
/** The one uploaded part's own block of options. */
const PART = '.js-calc-div[data-hasfile="true"]';

interface Service {
  /** The name on the page's tile. */
  label: string;
  /** `data-type` of the tile, and the suffix of the `js-cnctype-display-N` class on that service's materials. */
  tab: string;
  /** An extension only this service's upload box accepts, to tell which service is showing. */
  onlyAccepts: string;
  /** Formats the page lists for this service that fab knows. */
  formats: readonly FileFormat[];
}

const SERVICES: Partial<Record<Process, Service>> = {
  "cnc-machining": { label: "CNC machining", tab: "1", onlyAccepts: ".x_t", formats: ["step", "iges"] },
  "3d-printing": { label: "3D printing", tab: "2", onlyAccepts: ".stl", formats: ["stl", "obj", "step", "3mf"] },
};

/** Read from the quote page's own material lists and upload hints for the two automated services. */
const capabilities: Capabilities = {
  processes: ["cnc-machining", "3d-printing"],
  materials: [
    "Aluminum",
    "Stainless steel",
    "Brass",
    "Copper",
    "Titanium",
    "Mild steel",
    "Alloy steel",
    "Tool steel",
    "Spring steel",
    "ABS",
    "Polycarbonate (PC)",
    "Nylon",
    "Polypropylene (PP)",
    "POM-C (Polyoxymethylene Copolymer)",
    "PTFE (Teflon)",
    "PMMA (Acrylic)",
    "Polyethylene (PE)",
    "PEEK",
    "Bakelite",
    "FR4",
    "Rubber",
    "Resin",
    "PLA",
    "PETG",
    "TPU",
    "PC",
    "ASA",
    "PPS",
  ],
  fileFormats: ["step", "iges", "stl", "obj", "3mf"],
  tolerances: "Tolerances will be controlled with ISO 2768-1. For other tighter tolerances, technical drawing will be required to indicate critical dimensions.",
  maxSize: "File size < 200 MB (CNC machining), File size < 500 MB (3D printing); the page gives no part size limit",
  source: QUOTE_URL,
  retrieved: "2026-12-14",
};

export interface MaterialOption {
  /** The page's own id for the option (`data-val`), which is what the adapter clicks. */
  id: string;
  /** The name as the page prints it, such as "Aluminum" or "Aluminum 6061-T6". */
  name: string;
  /** For a grade, the id of the material it belongs to. Absent for a material. */
  parent?: string;
}

export interface MaterialChoice {
  /** The material to click, such as "Stainless steel". */
  material: MaterialOption;
  /** The grade to click. Absent when only the material was named: the site's default grade is then used. */
  grade?: MaterialOption;
  /** Every name the panel may show for this choice. */
  accepted: readonly string[];
}

export interface QuoteContext {
  /** The quantity that was asked for. */
  quantity: number;
  /** The name of the uploaded file, which the panel must show. */
  fileName: string;
  /** The service tile that was used, such as "CNC machining". */
  service: string;
  /** The material names the panel may show, when a material was asked for. */
  accepted?: readonly string[];
}

export const pcbway: BrowserAdapter = {
  id: "pcbway",
  consentEnv: "FAB_PCBWAY_ALLOW_BROWSER",
  note:
    `Uploads the part file to PCBWay's public CNC | 3D Printing quote page (${QUOTE_URL}) without signing in, picks the CNC machining or 3D printing tile, ` +
    "clicks the requested material if one was named, sets the quantity, and reads the subtotal. It never clicks Submit Request. PCB and Gerber quoting is not automated. " +
    'PCBWay labels the price a "pre-quotation (for reference ONLY)" that an engineer reviews before it becomes official. ' +
    "PCBWay's Terms of Service (https://www.pcbway.com/terms_service.html, effective Dec 08, 2026) say that using the site or submitting files is agreement to the terms, " +
    "and have no clause that forbids automated access as such; section 14 says " +
    '"You must not upload, transmit, distribute, or introduce worms, viruses, malware, malicious code, scraping tools, automated abuse, or other harmful materials that may damage, disrupt, interfere with, overload, or compromise the Site".',
  loginUrl: "https://www.pcbway.com/Member/Login/",
  capabilities,
  async quote(request, site) {
    const process = request.process ?? (request.file.format === "step" || request.file.format === "iges" ? "cnc-machining" : "3d-printing");
    const service = SERVICES[process];
    if (!service) {
      throw new VendorError("unsupported", `fab automates ${NAME}'s website for CNC machining and 3D printing only, not ${process}.`);
    }
    if (!service.formats.includes(request.file.format)) {
      throw new VendorError(
        "unsupported",
        `${NAME}'s ${service.label} upload does not list .${request.file.format} files. It lists: ${service.formats.join(", ")}.`,
      );
    }
    if (request.finish) {
      throw new VendorError("unsupported", `fab reads ${NAME}'s price with the page's default options and does not select finishes ("${request.finish}").`);
    }

    const page = site.page;
    // The price is recomputed by the site's server after each change. Track those calls so the page is read once they are done.
    let pending = 0;
    let lastActivity = Date.now();
    const isPricing = (url: string) => /\/Quote\/|\/Order\/GetShipTypeIncludePrice|\/common\/upfile/i.test(url);
    page.on("request", (sent) => {
      if (sent.method() !== "POST" || !isPricing(sent.url())) return;
      pending++;
      lastActivity = Date.now();
      const done = () => {
        pending--;
        lastActivity = Date.now();
      };
      void sent.response().then(done, done);
    });
    const settled = async () => {
      const giveUp = Date.now() + 25_000;
      while ((pending > 0 || Date.now() - lastActivity < 1_500) && Date.now() < giveUp) await page.waitForTimeout(250);
    };

    await site.goto(QUOTE_URL);
    // The upload box is built by script after the page loads: three file inputs under the drop area, with the accept
    // list of the tile that is showing. A file set before the page has finished starting up is silently dropped,
    // so wait for the page's load event, all three inputs and its opening calls.
    await page.waitForLoadState("load");
    const inputs = page.locator('#js-container .moxie-shim input[type="file"]');
    await inputs.nth(2).waitFor({ state: "attached" });
    await settled();
    const upload = page.locator(`#js-container .moxie-shim input[type="file"][accept*="${service.onlyAccepts}"]`).first();
    if ((await upload.count()) === 0) {
      await site.click(page.locator(`a.js-cnctype[data-type="${service.tab}"]`).first());
      await upload.waitFor({ state: "attached" });
      await settled();
    }
    await upload.setInputFiles(request.file.path);

    const line = page.locator(`${PANEL} .expected`).filter({ hasText: request.file.name });
    await line.locator(".price").filter({ hasText: /\S/ }).waitFor();
    await settled();

    let accepted: readonly string[] | undefined;
    if (request.material?.trim()) {
      const shows = `li.js-cnctype-display-${service.tab}`;
      const materials = await page
        .locator(`${PART} ul.js-select-Material > ${shows}`)
        .evaluateAll((nodes) => nodes.map((node) => ({ id: node.getAttribute("data-val") ?? "", name: (node.firstChild?.textContent ?? "").trim() })));
      const grades = await page
        .locator(`${PART} ul.js-select-SubMaterial > ${shows}`)
        .evaluateAll((nodes) =>
          nodes.map((node) => ({ id: node.getAttribute("data-val") ?? "", parent: node.getAttribute("data-parent") ?? "", name: (node.firstChild?.textContent ?? "").trim() })),
        );
      const choice = chooseMaterial([...materials, ...grades], request.material, service.label);
      accepted = choice.accepted;
      const material = page.locator(`${PART} ul.js-select-Material > ${shows}[data-val="${choice.material.id}"]`);
      if (!/\bactive\b/.test((await material.first().getAttribute("class")) ?? "")) {
        await site.click(material);
        await settled();
      }
      if (choice.grade) {
        const grade = page.locator(`${PART} ul.js-select-SubMaterial > ${shows}[data-val="${choice.grade.id}"]`);
        if (!/\bactive\b/.test((await grade.first().getAttribute("class")) ?? "")) {
          await site.click(grade);
          await settled();
        }
      }
    }

    if (request.quantity !== 1) {
      const quantityBox = page.locator(`${PART} input[name="hidNum_1"]`);
      await quantityBox.fill(String(request.quantity));
      await quantityBox.dispatchEvent("change");
      // If the panel never shows the new quantity, `readQuote` catches the mismatch.
      await line
        .locator(".qty")
        .filter({ hasText: new RegExp(`^\\s*${request.quantity}\\s*$`) })
        .waitFor({ timeout: 15_000 })
        .catch(() => undefined);
      await settled();
    }

    const html = await site.html("quote", PANEL);
    return readQuote(html, { quantity: request.quantity, fileName: request.file.name, service: service.label, ...(accepted && { accepted }) });
  },
};

const text = (node: HTMLElement | null | undefined) => (node?.text ?? "").replace(/\s+/g, " ").trim();
const plain = (value: string) => value.toLowerCase().replace(/\s+/g, " ").trim();

/**
 * Pure: find the material, or the one grade, a request such as "Stainless steel", "Aluminum 7075-T6" or "316L" means.
 * A material name alone keeps the site's default grade of it. Throws `unsupported` when the request fits nothing or
 * more than one grade. Never picks for the person.
 */
export function chooseMaterial(options: readonly MaterialOption[], requested: string, service: string): MaterialChoice {
  const materials = options.filter((option) => !option.parent);
  const grades = options.filter((option) => option.parent);
  if (materials.length === 0 || grades.length === 0 || options.some((option) => !option.id || !option.name)) {
    throw siteChanged(NAME, "the material list");
  }
  const wanted = plain(requested);
  const gradesOf = (material: MaterialOption) => grades.filter((grade) => grade.parent === material.id);
  const withGrade = (grade: MaterialOption): MaterialChoice => {
    const material = materials.find((candidate) => candidate.id === grade.parent);
    if (!material) throw siteChanged(NAME, `the material that "${grade.name}" belongs to`);
    return { material, grade, accepted: [grade.name] };
  };

  const exactGrades = grades.filter((grade) => plain(grade.name) === wanted);
  if (exactGrades.length === 1 && exactGrades[0]) return withGrade(exactGrades[0]);

  const material = materials.find((candidate) => plain(candidate.name) === wanted);
  if (material) {
    const accepted = gradesOf(material).map((grade) => grade.name);
    if (accepted.length === 0) throw siteChanged(NAME, `the grades of ${material.name}`);
    return { material, accepted };
  }

  const partial = exactGrades.length > 1 ? exactGrades : grades.filter((grade) => plain(grade.name).includes(wanted));
  if (partial.length === 1 && partial[0]) return withGrade(partial[0]);
  if (partial.length > 1) {
    const names = partial.map((grade) => grade.name);
    throw new VendorError("unsupported", `"${requested}" fits more than one ${NAME} ${service} material: ${names.slice(0, 12).join("; ")}${names.length > 12 ? "; ..." : ""}. Name one.`);
  }
  throw new VendorError(
    "unsupported",
    `${NAME} lists no ${service} material matching "${requested}". It lists: ${materials.map((candidate) => candidate.name).join(", ")}.`,
  );
}

/** Pure: the saved price panel in, the quote out. Throws when the panel does not show one part, at the asked quantity, with a price. */
export function readQuote(html: string, context: QuoteContext): Quote {
  const root = parse(html);
  const partCount = text(root.querySelector(".js-title-totalpart"));
  const lines = root.querySelectorAll(".expected").filter((line) => line.querySelector(".info-title"));
  const line = lines[0];
  if (partCount !== "1" || lines.length !== 1 || !line) {
    throw siteChanged(NAME, `a price panel with exactly one part (it shows "${partCount || lines.length}")`);
  }
  const fileName = text(line.querySelector(".info-title"));
  if (fileName !== context.fileName) throw siteChanged(NAME, `${context.fileName} in the price panel (it shows "${fileName}")`);

  const [material, ...options] = line.querySelectorAll(".cell").map(text);
  if (!material) throw siteChanged(NAME, "the material in the price panel");
  if (context.accepted && !context.accepted.includes(material)) {
    throw new VendorError("unsupported", `${NAME} priced "${material}", not the requested material (${context.accepted.join(" / ")}).`);
  }

  const shownQuantity = text(line.querySelector(".the-combined .qty"));
  if (!/^\d+$/.test(shownQuantity)) throw siteChanged(NAME, "the quantity in the price panel");
  if (Number(shownQuantity) !== context.quantity) {
    throw new VendorError("unsupported", `${NAME} priced a quantity of ${shownQuantity}, not the requested ${context.quantity}.`);
  }

  const priceText = text(line.querySelector(".the-combined .price"));
  const subtotalText = text(root.querySelector(".js-title-price"));
  if (!priceText || !subtotalText) throw siteChanged(NAME, "the price");
  const price = parseMoney(priceText);
  const subtotal = parseMoney(subtotalText);
  if (!price || !subtotal) {
    throw new VendorError(
      "unsupported",
      `${NAME} showed "${subtotalText}" instead of a price for ${context.quantity} x ${fileName} in ${material}. It quotes this by manual review.`,
    );
  }
  if (price.amount !== subtotal.amount || price.currency !== subtotal.currency) {
    throw siteChanged(NAME, `a subtotal equal to the part's price (subtotal "${subtotalText}", part "${priceText}")`);
  }

  const excludesText = text(root.querySelector(".exclud-tips"));
  if (!/VAT and freight excluded/i.test(excludesText)) throw siteChanged(NAME, 'the "VAT and freight excluded" line under the subtotal');
  const excludes = ["shipping", "VAT"];
  if (/customs duties/i.test(text(root.querySelector(".tariff-tips")))) excludes.push("customs duties");

  const notes: string[] = [];
  const caveat = text(root.querySelector(".js-note"));
  notes.push(`Priced on ${NAME}'s ${context.service} page: ${[material, ...options].join(", ")}, quantity ${shownQuantity}.`);
  const leadTime = text(root.querySelector(".js-lead-time .radio-item.active .item-name"));
  const leadTimeDays = leadTime ? parseLeadTimeDays(leadTime) : undefined;
  if (leadTime) notes.push(`Lead time shown: ${leadTime}, before shipping.`);
  const shipping = text(root.querySelector("#cncShipMoney"));
  if (parseMoney(shipping)) {
    const how = [text(root.querySelector("#cncShipName")), text(root.querySelector("#cncCountryName"))].filter(Boolean).join(" to ");
    notes.push(`Shipping estimate shown, not in the total: ${shipping}${how ? ` (${how})` : ""}.`);
  }

  return {
    quantity: context.quantity,
    currency: price.currency,
    total: price.amount,
    ...(leadTimeDays !== undefined && { leadTimeDays }),
    url: QUOTE_URL,
    excludes,
    notes,
    ...(caveat && { provisional: caveat }),
  };
}
