/**
 * McMaster-Carr: catalog lookup. Not usable without the person's own log-in.
 *
 * Seen on 2026-12-14, signed out, in a headless and in a visible Chrome:
 * both https://www.mcmaster.com/91290A115/ (a part number) and
 * https://www.mcmaster.com/products/M3%20socket%20head%20screw/ (a keyword
 * search) answer with a "Log in" panel that reads "To continue browsing,
 * please log in" and no catalog content at all.
 *
 * So this adapter opens the page for the query, recognises that panel and
 * reports `needs-login`. Nothing past the panel has been seen, so nothing past
 * it is read: if the panel is not there, the adapter says it has not been
 * verified and stops. It returns no part and no price.
 */
import { parse } from "node-html-parser";
import type { Part } from "../../vendor.js";
import { VendorError } from "../../vendor.js";
import type { BrowserAdapter } from "../adapter.js";

const NAME = "McMaster-Carr";
const HOME = "https://www.mcmaster.com/";

/** A McMaster-Carr part number: digits, one letter, digits, such as 91290A115 or 5234K57. */
export function isPartNumber(query: string): boolean {
  return /^\d{1,5}[A-Za-z]\d{1,4}$/.test(query.trim());
}

/** Pure: the catalog address for a query. A part number has its own page; anything else is a keyword search. */
export function pageFor(query: string): { kind: "part" | "search"; url: string } {
  const trimmed = query.trim();
  if (isPartNumber(trimmed)) return { kind: "part", url: `${HOME}${trimmed.toUpperCase()}/` };
  return { kind: "search", url: `${HOME}products/${encodeURIComponent(trimmed)}/` };
}

/** Pure: the saved page in, the log-in prompt's wording out, or `undefined` when the page is not the log-in wall. */
export function readLoginWall(html: string): string | undefined {
  const root = parse(html);
  if (!root.querySelector('input[type="password"]')) return undefined;
  const prompt = /To continue browsing,\s*please log in/i.exec(root.text.replace(/\s+/g, " "));
  return prompt?.[0];
}

export const mcmaster: BrowserAdapter = {
  id: "mcmaster",
  consentEnv: "FAB_MCMASTER_ALLOW_BROWSER",
  termsRestricted: true,
  note:
    "Opens the McMaster-Carr catalog page for a part number or a keyword search and uploads nothing. Signed out, McMaster-Carr shows only a log-in panel, so this returns needs-login; reading the catalog after a log-in has not been verified and is not implemented. " +
    "McMaster-Carr's terms (https://www.mcmaster.com/termsandconditions, last updated 9/17/2026) prohibit this kind of access: you agree not to " +
    '"page or screen scrape, web harvest, or use any robot, indexing agent or other automatic device, process or means to access the McMaster-Carr Properties unless (a) such activity is via a robot identified as a “robot” or “bot” in the user agent name, and (b) ... such activity is not to ... commercially exploit Content, including ... comparing products or prices between competitors". ' +
    "fab's browser does not identify itself as a robot in its user agent, so switching this on is not within those terms.",
  loginUrl: HOME,
  async searchParts(search, site): Promise<readonly Part[]> {
    const query = search.query.trim();
    if (!query) throw new VendorError("rejected", `${NAME} needs a part number or search words.`);
    const target = pageFor(query);
    await site.goto(target.url);
    // The log-in panel is drawn by script a moment after the page loads. If it does not come, the page is read as it is.
    await site.page
      .locator('input[type="password"]')
      .first()
      .waitFor({ state: "attached", timeout: 15_000 })
      .catch(() => undefined);
    const wall = readLoginWall(await site.html(target.kind, "body"));
    if (wall) {
      throw new VendorError("needs-login", `${NAME} shows its catalog only to signed-in customers. ${target.url} answered "${wall}".`);
    }
    throw new VendorError(
      "vendor-failure",
      `${NAME} did not show its log-in panel at ${target.url}. Reading its catalog pages has not been verified, so fab returns nothing rather than guess.`,
    );
  },
};
