/**
 * The browser runtime against a local site, in real Chrome. Skipped where
 * Chrome is not installed.
 */
import { existsSync } from "node:fs";
import { mkdtemp, readFile } from "node:fs/promises";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, describe, expect, test } from "vitest";
import { createBrowserRuntime, isForbiddenLabel, isForbiddenUrl, sanitizeHtml } from "../../src/browser/runtime.js";

const CHROME = [
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/usr/bin/google-chrome",
  "/opt/google/chrome/chrome",
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
];
const hasChrome = CHROME.some((path) => existsSync(path));

const PAGES: Record<string, string> = {
  "/quote": `<html><body><h1>Your quote</h1><p id="price">$12.50</p><p>me@real-person.com</p>
    <script>window.secret = 1</script>
    <button id="recalc" onclick="document.querySelector('#price').textContent = '$20.00'">Update price</button>
    <button id="buy"><span id="inner">Proceed to Checkout</span></button>
    <a id="cart" href="/cart/checkout">Continue</a>
    <a id="go" href="/checkout">Next</a>
    <script>document.cookie = "seen=1; max-age=3600"</script></body></html>`,
  "/checkout": "<html><body>CHECKOUT PAGE</body></html>",
  "/cookie": "<html><body><script>document.body.textContent = document.cookie</script></body></html>",
  "/wall": "<html><head><title>Just a moment...</title></head><body>Verify you are human</body></html>",
};

describe.skipIf(!hasChrome)("browser runtime", () => {
  let server: Server;
  let origin: string;
  let home: string;
  let saved: string;
  const requests: string[] = [];
  const runtime = () =>
    createBrowserRuntime({ FAB_HOME: home, FAB_BROWSER_HEADLESS: "1", FAB_BROWSER_MIN_GAP_MS: "0", FAB_BROWSER_SAVE_HTML: saved });

  beforeAll(async () => {
    home = await mkdtemp(join(tmpdir(), "fab-home-"));
    saved = await mkdtemp(join(tmpdir(), "fab-html-"));
    server = createServer((request, response) => {
      requests.push(`${request.method} ${request.url}`);
      response.setHeader("content-type", "text/html");
      response.end(PAGES[request.url ?? ""] ?? "<html><body>not found</body></html>");
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  });
  afterAll(() => new Promise((resolve) => server.close(resolve)));

  test("reads a page, clicks ordinary controls, and saves sanitized HTML", async () => {
    const html = await runtime().run("shop", async (site) => {
      await site.goto(`${origin}/quote`);
      await site.click(site.page.locator("#recalc"));
      return site.html("quote");
    });
    expect(html).toContain("$20.00");
    expect(html).not.toContain("secret");
    expect(html).not.toContain("real-person");
    expect(await readFile(join(saved, "shop", "quote.html"), "utf8")).toBe(html);
  });

  test("refuses to click checkout, by label, by inner node, or by link target", async () => {
    await runtime().run("shop", async (site) => {
      await site.goto(`${origin}/quote`);
      for (const id of ["#buy", "#inner", "#cart"]) {
        await expect(site.click(site.page.locator(id))).rejects.toThrow(/refuses to click/);
      }
    });
    expect(requests).not.toContain("GET /cart/checkout");
  });

  test("aborts a navigation to checkout even when the link looks harmless", async () => {
    await runtime().run("shop", async (site) => {
      await site.goto(`${origin}/quote`);
      await site.page.locator("#go").evaluate("(node) => node.setAttribute('href', '/checkout?x=1')");
      await site.page.evaluate("location.assign('/checkout')").catch(() => undefined);
      await site.page.waitForTimeout(300);
      expect(await site.page.locator("body").innerText()).not.toContain("CHECKOUT PAGE");
    });
    expect(requests).not.toContain("GET /checkout");
  });

  test("keeps the session between runs, per vendor", async () => {
    const cookie = (vendor: string) =>
      runtime().run(vendor, async (site) => {
        await site.goto(`${origin}/cookie`);
        return site.page.locator("body").innerText();
      });
    expect(await cookie("shop")).toContain("seen=1");
    expect(await cookie("other-shop")).not.toContain("seen=1");
  });

  test("reports a bot check as blocked", async () => {
    await expect(runtime().run("shop", (site) => site.goto(`${origin}/wall`))).rejects.toMatchObject({ code: "blocked" });
  });

  test("runs one at a time", async () => {
    const shared = runtime();
    const order: string[] = [];
    const visit = (name: string) =>
      shared.run("shop", async (site) => {
        order.push(`${name} start`);
        await site.goto(`${origin}/quote`);
        order.push(`${name} end`);
      });
    await Promise.all([visit("a"), visit("b")]);
    expect(order).toEqual(["a start", "a end", "b start", "b end"]);
  });
});

test("recognises checkout, order and payment controls and addresses", () => {
  for (const label of ["Checkout", "Proceed to check out", "Place your order", "Pay now", "Buy Now", "Add to Cart", "Submit Order", "Complete purchase"]) {
    expect(isForbiddenLabel(label), label).toBe(true);
  }
  for (const label of ["Get instant quote", "Upload file", "Continue", "Update price", "6061 Aluminum", "Reorder list", "Order history"]) {
    expect(isForbiddenLabel(label), label).toBe(false);
  }
  expect(isForbiddenUrl("https://x.test/cart/checkout?a=1")).toBe(true);
  expect(isForbiddenUrl("https://x.test/api/payments")).toBe(true);
  expect(isForbiddenUrl("https://x.test/quote/123")).toBe(false);
  expect(isForbiddenUrl("https://x.test/payload/upload")).toBe(false);
});

test("strips scripts, styles, images and email addresses from saved HTML", () => {
  const html = sanitizeHtml('<div style="x"><!-- c --><script>a()</script><img src="data:image/png;base64,AAAA"><p>a@b.co $5</p></div>');
  expect(html).toBe("<div><p>person@example.test $5</p></div>");
});
