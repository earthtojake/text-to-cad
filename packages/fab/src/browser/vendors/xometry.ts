/**
 * Xometry Instant Quoting Engine, https://www.xometry.com/quoting/home/
 *
 * Verified live on 2026-12-14, signed out: the page takes a file, then opens
 * an "Enter Your Email" dialog and shows no price until an email address is
 * given. This adapter goes that far, recognises the dialog and reports
 * `needs-login`. What the site shows to a signed-in customer after an upload
 * has not been seen, so nothing past the dialog is automated and no price is
 * ever read: that path throws instead of guessing.
 */
import { parse } from "node-html-parser";
import { VendorError, type Quote, type QuoteRequest } from "../../vendor.js";
import type { BrowserAdapter } from "../adapter.js";
import type { Site } from "../runtime.js";

const QUOTE_URL = "https://www.xometry.com/quoting/home/";
/** The dialog sits in a shadow root; Playwright's CSS engine reaches into it. */
const EMAIL_WALL = "dialog.modal:has(#business-email)";

export const xometry: BrowserAdapter = {
  id: "xometry",
  consentEnv: "FAB_XOMETRY_ALLOW_BROWSER",
  termsRestricted: true,
  note:
    "Opens Xometry's Instant Quoting Engine (https://www.xometry.com/quoting/home/) and hands it your part file. " +
    "Signed out, Xometry then asks for an email address before showing any price, so fab stops there and reports needs-login; reading a price for a signed-in customer is not implemented. " +
    "Xometry's Service Agreement (https://www.xometry.com/service-agreement/, last updated July 28, 2026) prohibits this kind of automation: section 7.1.2 says you shall not " +
    '"use any manual or automated software devices or other processes (including but not limited to spiders, robots, scrapers, crawlers, avatars, data mining tools or the like) to “scrape” or download data from any web pages contained in the Website". ' +
    "Setting this switch means you accept that risk to your Xometry account.",
  loginUrl: "https://www.xometry.com/login?domain=www&destination=%2Fquoting%2Fhome%2F",

  async quote(request: QuoteRequest, site: Site): Promise<Quote> {
    await site.goto(QUOTE_URL);
    const upload = site.page.locator('input[type="file"]').first();
    await upload.waitFor({ state: "attached" });
    await upload.setInputFiles(request.file.path);

    const wall = site.page.locator(EMAIL_WALL);
    const walled = await wall.waitFor({ state: "attached" }).then(
      () => true,
      () => false,
    );
    if (walled) {
      const seen = readEmailWall(await site.html("email-wall", EMAIL_WALL));
      if (seen) {
        throw new VendorError(
          "needs-login",
          `Xometry shows prices only after you identify yourself: it asked "${seen.heading}" (${seen.message}) before pricing ${seen.fileName ?? request.file.name}. ` +
            "Reading the price after sign-in is not implemented yet.",
        );
      }
    }
    // Signed in, or the page changed. The page a signed-in customer gets has not been verified, so no price is read from it.
    throw new VendorError(
      "vendor-failure",
      `Xometry did not show its email prompt after the upload (now at ${site.page.url()}). ` +
        "The signed-in quote page has not been verified, so fab does not read a price from it.",
    );
  },
};

export interface EmailWall {
  /** The dialog's heading, as the page words it. */
  heading: string;
  /** The dialog's explanation, as the page words it. */
  message: string;
  /** The uploaded file the dialog names, when it names one. */
  fileName?: string;
}

/**
 * Pure: the HTML of Xometry's dialog in, what it asks for out. Returns
 * `undefined` when the HTML is not the email prompt.
 */
export function readEmailWall(html: string): EmailWall | undefined {
  const root = parse(html);
  const field = root.querySelector("input#business-email");
  const heading = root.querySelector("h3")?.text.trim() ?? "";
  if (!field || !/email/i.test(heading)) return undefined;
  const message = root.querySelector("h5")?.text.trim() ?? "";
  const fileName = root.querySelector("l-chip span")?.text.trim();
  return { heading, message, ...(fileName ? { fileName } : {}) };
}
