/**
 * Fictiv: the quoting app sits behind an account.
 *
 * Seen on 2026-12-14, signed out: https://app.fictiv.com/ redirects to
 * https://app.fictiv.com/login?return_to=/home ("Log in to your account"),
 * and every "Get Instant Quote" link on https://www.fictiv.com/ goes to
 * https://www.fictiv.com/signup. No file can be uploaded without an account.
 *
 * This adapter goes that far, recognises the sign-in form and reports
 * `needs-login`. It uploads nothing. What the app shows to a signed-in
 * customer has not been seen, so there is no code that reads a price: with a
 * session the adapter says so and stops. Fictiv's terms also forbid automated
 * use without written consent (see `note`), so that path should stay unbuilt
 * unless Fictiv agrees to it.
 */
import { parse } from "node-html-parser";
import { VendorError } from "../../vendor.js";
import type { BrowserAdapter } from "../adapter.js";

const NAME = "Fictiv";
const APP_URL = "https://app.fictiv.com/";

export const fictiv: BrowserAdapter = {
  id: "fictiv",
  consentEnv: "FAB_FICTIV_ALLOW_BROWSER",
  termsRestricted: true,
  note:
    "Opens Fictiv's quoting app (https://app.fictiv.com/). Signed out, Fictiv shows only a sign-in form, so fab uploads nothing and reports needs-login; uploading and reading a price for a signed-in customer is not implemented. " +
    'Fictiv\'s terms (https://www.fictiv.com/terms, last revised May 7, 2026, section 16 "Site Restrictions") prohibit automated access: no "manual or automated software devices or other processes (including but not limited to spiders, robots, scrapers, crawlers, avatars, data mining tools or the like)" ' +
    'to scrape or download data from the site, and no use of "any applications that interact with our Services without our prior written consent". Ask Fictiv for written consent before automating anything past the sign-in page.',
  loginUrl: "https://app.fictiv.com/login",
  async quote(_request, site) {
    await site.goto(APP_URL);
    // The app redirects a signed-out visitor to its sign-in form. Give it time to; a signed-in session never shows one.
    await site.page.locator('input[type="password"]').first().waitFor({ timeout: 20_000 }).catch(() => undefined);
    const html = await site.html("login", "body");
    if (isSignInPage(html)) {
      throw new VendorError("needs-login", `${NAME} shows its quoting app, and any price, only to signed-in customers. Reading the price after sign-in is not implemented yet.`);
    }
    throw new VendorError(
      "vendor-failure",
      `${NAME} did not show its sign-in form, so a session may exist, but fab has not been verified against ${NAME}'s signed-in quoting pages and reads no price there. ` +
        `${NAME}'s terms require written consent for applications that interact with its services.`,
    );
  },
};

/** Pure: true when the saved page is Fictiv's sign-in form. */
export function isSignInPage(html: string): boolean {
  const root = parse(html);
  const asksForPassword = root.querySelector('input[type="password"]') !== null;
  const says = root.text.replace(/\s+/g, " ");
  return asksForPassword && /log in to your account|sign in to your account|\blog in\b/i.test(says);
}
