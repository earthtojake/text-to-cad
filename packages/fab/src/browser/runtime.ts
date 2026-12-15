/**
 * Runs vendor website automation in a real browser.
 *
 * One run at a time, across all vendors, with a pause between runs on the
 * same site. Each vendor has its own persistent profile directory, so a login
 * the person did once is still there next time. The browser is closed at the
 * end of every run.
 *
 * The runtime owns the hard rule: automation stops at the quote. It refuses
 * to click anything that looks like checkout, ordering or payment, and it
 * aborts any navigation or form post to a checkout or payment address. An
 * adapter cannot opt out.
 */
import { mkdir, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import type { BrowserContext, Locator, Page } from "playwright-core";
import { z } from "zod";
import { VendorError } from "../vendor.js";

export type Env = Readonly<Record<string, string | undefined>>;

/** What an adapter gets to drive one vendor's site. */
export interface Site {
  readonly page: Page;
  /** Go to a page on the vendor's site. Throws `blocked` if a bot check answers. */
  goto(url: string): Promise<void>;
  /** Click an element, unless it looks like checkout, ordering or payment. */
  click(target: Locator): Promise<void>;
  /**
   * The current HTML under `root`, with scripts, styles, images and email
   * addresses removed. Parse this, not the live page, so tests can replay it.
   * When FAB_BROWSER_SAVE_HTML names a directory, the HTML is also saved
   * there as `<vendor>/<name>.html` for use as a test fixture.
   */
  html(name: string, root?: string): Promise<string>;
}

export interface BrowserRuntime {
  /** `headed` forces a visible window, for a site that turns a headless browser away. */
  run<T>(vendorId: string, automate: (site: Site) => Promise<T>, options?: { headed?: boolean }): Promise<T>;
  /** Open a visible window on `url` for the person to sign in, and wait until they close it. */
  login(vendorId: string, url: string): Promise<void>;
  profileDir(vendorId: string): string;
}

const FORBIDDEN_LABEL =
  /check\s?-?out|place\s+(your\s+|my\s+)?order|submit\s+(your\s+|my\s+)?order|complete\s+(your\s+|my\s+)?order|confirm\s+(your\s+|my\s+)?order|order\s+now|pay\s+now|pay\s+with|proceed\s+to\s+pay|buy\s+now|purchase|add\s+to\s+(cart|bag|basket)/i;
const FORBIDDEN_PATH = /check-?out|place-?order|submit-?order|payments?(\/|$)|\/pay(\/|$)|billing/i;
const BOT_CHECK =
  /just a moment|verify (that )?you are (a )?human|are you a robot|unusual traffic|access denied|attention required|pardon our interruption|press & hold|captcha/i;

/** True when a control's label reads as checkout, ordering or payment. */
export function isForbiddenLabel(label: string): boolean {
  return FORBIDDEN_LABEL.test(label);
}

/** True when a URL is a checkout, order submission or payment address. */
export function isForbiddenUrl(url: string): boolean {
  if (!URL.canParse(url)) return false;
  return FORBIDDEN_PATH.test(new URL(url).pathname);
}

/** Strip what a parser does not need and a fixture should not hold. */
export function sanitizeHtml(html: string): string {
  return html
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<(script|style|svg|noscript|template|iframe)\b[\s\S]*?<\/\1>/gi, "")
    .replace(/<(link|meta|img|source|picture|video|canvas)\b[^>]*>/gi, "")
    .replace(/\s(style|srcset|src|d|nonce|integrity)="[^"]*"/gi, "")
    .replace(/data:[a-z]+\/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+/gi, "")
    .replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, "person@example.test")
    .replace(/[ \t]+\n/g, "\n")
    .replace(/\n{3,}/g, "\n\n");
}

const clickTargetSchema = z.object({ label: z.string(), href: z.string() });

const RUN_TIMEOUT_MS = 150_000;
const STEP_TIMEOUT_MS = 30_000;
const DEFAULT_GAP_MS = 5_000;
const VIEWPORT = { width: 1360, height: 900 };

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export function createBrowserRuntime(env: Env): BrowserRuntime {
  const home = env["FAB_HOME"] ?? join(homedir(), ".fab");
  const gapMs = Number(env["FAB_BROWSER_MIN_GAP_MS"] ?? DEFAULT_GAP_MS);
  const lastRunEnded = new Map<string, number>();
  let queue: Promise<unknown> = Promise.resolve();

  const profileDir = (vendorId: string) => join(home, "browser", vendorId);

  async function launch(vendorId: string, headless: boolean): Promise<BrowserContext> {
    const dir = profileDir(vendorId);
    await mkdir(dir, { recursive: true });
    const executablePath = env["FAB_BROWSER_EXECUTABLE"];
    const videoDir = env["FAB_BROWSER_RECORD_VIDEO"];
    try {
      const { chromium } = await import("playwright-core");
      return await chromium.launchPersistentContext(dir, {
        headless,
        viewport: VIEWPORT,
        // A recording of the run, for a bug report or a demonstration. Playwright writes it when the browser closes.
        ...(videoDir && { recordVideo: { dir: videoDir, size: VIEWPORT } }),
        ...(executablePath ? { executablePath } : { channel: env["FAB_BROWSER_CHANNEL"] ?? "chrome" }),
      });
    } catch (cause) {
      throw new VendorError(
        "vendor-failure",
        "Could not start the browser. Install Google Chrome, or set FAB_BROWSER_EXECUTABLE to a Chromium binary. " +
          `If another fab browser is still open on the ${vendorId} profile, close it.`,
        { cause },
      );
    }
  }

  async function guard(context: BrowserContext): Promise<void> {
    await context.route("**/*", async (route) => {
      const request = route.request();
      const leavesTheQuote = request.isNavigationRequest() || request.method() !== "GET";
      if (leavesTheQuote && isForbiddenUrl(request.url())) await route.abort("blockedbyclient");
      else await route.fallback();
    });
  }

  async function runNow<T>(vendorId: string, automate: (site: Site) => Promise<T>, headed: boolean): Promise<T> {
    const wait = (lastRunEnded.get(vendorId) ?? 0) + gapMs - Date.now();
    if (wait > 0) await sleep(wait);

    const context = await launch(vendorId, !headed && env["FAB_BROWSER_HEADLESS"] === "1");
    let timedOut = false;
    const deadline = setTimeout(() => {
      timedOut = true;
      void context.close();
    }, RUN_TIMEOUT_MS);
    try {
      await guard(context);
      context.setDefaultTimeout(STEP_TIMEOUT_MS);
      const page = context.pages()[0] ?? (await context.newPage());
      const saveDir = env["FAB_BROWSER_SAVE_HTML"];

      const throwIfBlocked = async () => {
        const seen = `${await page.title()}\n${(await page.locator("body").innerText().catch(() => "")).slice(0, 2000)}`;
        const match = BOT_CHECK.exec(seen);
        if (match && seen.length < 2500) {
          throw new VendorError("blocked", `${new URL(page.url()).host} showed a bot check ("${match[0]}") to the automated browser.`);
        }
      };

      const site: Site = {
        page,
        goto: async (url) => {
          const response = await page.goto(url, { waitUntil: "domcontentloaded" });
          const status = response?.status() ?? 200;
          await throwIfBlocked();
          if (status === 403 || status === 429) {
            throw new VendorError("blocked", `${new URL(url).host} answered ${status} to the automated browser.`);
          }
        },
        click: async (target) => {
          // Describe the control the click lands on, not just the node the adapter pointed at.
          const described: unknown = await target.first().evaluate((node) => {
            const control = node.closest("a, button, [role=button], input[type=submit], form") ?? node;
            const texts = [node.textContent, control.textContent, control.getAttribute("aria-label"), control.getAttribute("title"), control.getAttribute("value")];
            const address = control.getAttribute("href") ?? control.getAttribute("action") ?? "";
            return { label: texts.filter(Boolean).join(" ").slice(0, 400), href: address ? new URL(address, node.ownerDocument.baseURI).href : "" };
          });
          const { label, href } = clickTargetSchema.parse(described);
          if (isForbiddenLabel(label) || isForbiddenUrl(href)) {
            throw new Error(`fab refuses to click "${label.trim() || href}": it looks like checkout, ordering or payment.`);
          }
          await target.first().click();
        },
        html: async (name, root = "body") => {
          const html = sanitizeHtml(await page.locator(root).first().evaluate((node) => node.outerHTML));
          if (saveDir) {
            await mkdir(join(saveDir, vendorId), { recursive: true });
            await writeFile(join(saveDir, vendorId, `${name}.html`), html);
          }
          return html;
        },
      };
      return await automate(site);
    } catch (error) {
      if (error instanceof VendorError) throw error;
      if (timedOut) {
        throw new VendorError("vendor-failure", `The ${vendorId} site did not finish within ${RUN_TIMEOUT_MS / 1000} seconds.`);
      }
      if (error instanceof Error && error.name === "TimeoutError") {
        const line = error.message.split("\n")[0] ?? error.message;
        throw new VendorError("vendor-failure", `The ${vendorId} site did not behave as expected. It may have changed. ${line}`, { cause: error });
      }
      throw error;
    } finally {
      clearTimeout(deadline);
      await context.close().catch(() => undefined);
      lastRunEnded.set(vendorId, Date.now());
    }
  }

  return {
    profileDir,
    run(vendorId, automate, options = {}) {
      const result = queue.then(() => runNow(vendorId, automate, options.headed === true));
      queue = result.catch(() => undefined);
      return result;
    },
    async login(vendorId, url) {
      const context = await launch(vendorId, false);
      try {
        const page = context.pages()[0] ?? (await context.newPage());
        await page.goto(url, { waitUntil: "domcontentloaded" }).catch(() => undefined);
        await new Promise<void>((resolve) => {
          context.on("close", () => resolve());
          page.on("close", () => resolve());
        });
      } finally {
        await context.close().catch(() => undefined);
      }
    },
  };
}
