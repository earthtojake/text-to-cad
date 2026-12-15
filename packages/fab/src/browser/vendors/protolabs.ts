/**
 * Protolabs quoting, https://buildit.protolabs.com/
 *
 * Verified live on 2026-12-14, signed out: the quoting app takes no file from
 * a guest. It sends the browser straight to identity.protolabs.com, to a
 * "Create an account to get a quote" form, before any upload control exists.
 * This adapter goes that far, recognises the form and reports `needs-login`.
 * Nothing is uploaded on that path. What the app shows to a signed-in
 * customer has not been seen, so nothing past the sign-in wall is automated
 * and no price is ever read: that path throws instead of guessing.
 */
import { parse } from "node-html-parser";
import { VendorError, type Quote, type QuoteRequest } from "../../vendor.js";
import type { BrowserAdapter } from "../adapter.js";
import type { Site } from "../runtime.js";

const QUOTE_URL = "https://buildit.protolabs.com/?getaquote=true&lang=en-US";
const IDENTITY_HOST = "identity.protolabs.com";
/** The sign-up or sign-in form, without the cookie banner and page chrome around it. */
const WALL_ROOT = "div.identity-app div.main";

export const protolabs: BrowserAdapter = {
  id: "protolabs",
  consentEnv: "FAB_PROTOLABS_ALLOW_BROWSER",
  termsRestricted: true,
  note:
    "Opens Protolabs' quoting app (https://buildit.protolabs.com/). Signed out, Protolabs asks you to create an account or sign in before it accepts a file, so fab uploads nothing and reports needs-login; uploading and reading a price for a signed-in customer is not implemented. " +
    "Protolabs' Terms of Use (https://www.protolabs.com/legal-notices/?tab=conditions-of-use, Rev 10-04-2024) restrict automation: under section 3.3(d) you agree not to " +
    '"use software or automated agents or scripts to produce multiple accounts on the Site, or to generate automated searches, requests, or queries to (or to strip, scrape, or mine data from) the Site, including launching or using any automated means or process, such as “spiders”, “robots”, “load testers” etc., for retrieving or sending more communication than a natural person could reasonably produce or to create users accounts". ' +
    "Setting this switch means you accept that risk to your Protolabs account.",
  loginUrl: "https://buildit.protolabs.com/?lang=en-US",

  async quote(_request: QuoteRequest, site: Site): Promise<Quote> {
    await site.goto(QUOTE_URL);
    // The app redirects a signed-out browser from its own script, a few seconds after the page loads.
    const sentToIdentity = await site.page.waitForURL((url) => url.host === IDENTITY_HOST).then(
      () => true,
      () => false,
    );
    if (sentToIdentity) {
      await site.page.locator(`${WALL_ROOT} input[type="password"]`).first().waitFor({ state: "attached" });
      const seen = readSignInWall(await site.html("signup-wall", WALL_ROOT));
      if (seen) {
        throw new VendorError(
          "needs-login",
          `Protolabs shows prices only to signed-in customers: before taking a file it asked "${seen.heading}". Nothing was uploaded. ` +
            "Reading the price after sign-in is not implemented yet.",
        );
      }
    }
    // Signed in, or the page changed. The quoting app behind the sign-in has not been verified, so nothing is uploaded and no price is read.
    throw new VendorError(
      "vendor-failure",
      `Protolabs did not show its sign-in page (now at ${new URL(site.page.url()).origin}${new URL(site.page.url()).pathname}). ` +
        "The signed-in quoting app has not been verified, so fab does not upload to it or read a price from it.",
    );
  },
};

export interface SignInWall {
  /** The form's heading, as the page words it. */
  heading: string;
  /** The button that would create an account or sign in. Never clicked. */
  action: string;
}

/**
 * Pure: the HTML of Protolabs' identity page in, what it asks for out.
 * Returns `undefined` when the HTML is not an account form.
 */
export function readSignInWall(html: string): SignInWall | undefined {
  const root = parse(html);
  const password = root.querySelector('input[type="password"]');
  const heading = root.querySelector("h1")?.text.trim() ?? "";
  if (!password || !/account|sign\s?in|log\s?in/i.test(heading)) return undefined;
  const action = root.querySelector('button[type="submit"]')?.text.trim() ?? "";
  return { heading, action };
}
