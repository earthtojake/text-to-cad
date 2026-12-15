# Browser adapters

Some vendors price a part on their website and offer no API for it. For those,
fab can drive the website in a real browser, the way a person would: open
the quote page, upload the file, pick the material and quantity, read the
price, and stop. This file is the contract for writing such an adapter.

## What the framework gives you

| File | What it does |
|------|--------------|
| `src/browser/adapter.ts` | The `BrowserAdapter` interface, and `withBrowser`, which turns adapters into vendor methods and caches their results |
| `src/browser/runtime.ts` | Starts Chrome with a per-vendor profile in `~/.fab/browser/<id>`, runs one adapter at a time, pauses between runs on one site, closes the browser, and gives the adapter a `Site` |
| `src/browser/parse.ts` | `parseMoney`, `parseLeadTimeDays`, `siteChanged` |
| `scripts/live.ts` | One real run of one adapter through the whole stack |

An adapter is one file, `src/browser/vendors/<id>.ts`, where `<id>` is the id
of an existing vendor in `src/vendors/`. It exports a `BrowserAdapter` and the
pure functions that read its pages.

```ts
export const acme: BrowserAdapter = {
  id: "acme",
  consentEnv: "FAB_ACME_ALLOW_BROWSER",
  note: "Uploads the part to acme.example's instant quote page. Acme's terms (URL) do not address automated use.",
  loginUrl: "https://acme.example/login",
  async quote(request, site) {
    await site.goto("https://acme.example/quote");
    await site.page.locator('input[type="file"]').setInputFiles(request.file.path);
    // ... set material and quantity with site.click / fill / selectOption ...
    await site.page.getByText(/total/i).waitFor();
    return readQuote(await site.html("quote", "main"), request.quantity);
  },
};

/** Pure: saved HTML in, quote out. This is what the tests exercise. */
export function readQuote(html: string, quantity: number): Quote { /* node-html-parser */ }
```

To watch a run afterwards, `FAB_BROWSER_RECORD_VIDEO=<folder>` records the
browser as a `.webm` there, and `scripts/live.ts --video <folder>` sets it for
one run. The recording shows whatever the page showed, so do not use it signed
in to an account you would not show.

Where the vendor's terms prohibit or restrict automated use of its website,
set `termsRestricted: true`. fab then leaves the adapter out unless the
person starts it with `FAB_ENABLE_RESTRICTED_BROWSER=1`.

## Rules

1. **Stop at the quote.** Never click checkout, order, pay, buy or add to
   cart, never submit a request-for-quote form, never save a quote to an
   account. The runtime refuses such clicks and aborts such navigations, and
   a contract test fails any adapter that clicks other than through
   `site.click`. Treat those as a backstop, not as permission to try.
2. **Never sign in, sign up, or type a credential.** If the site will not
   show a price without an account, throw
   `new VendorError("needs-login", "<Vendor> shows prices only to signed-in customers")`.
   The person signs in themselves with `fab login <id>`, and the profile
   keeps the session. Write the adapter so it works once they have.
3. **Never accept terms on the person's behalf.** If uploading requires
   ticking a terms box, say so in `note`: setting the consent switch is then
   the person's acceptance, and only then may the adapter tick it.
4. **No evasion.** No stealth plugins, user-agent changes, fingerprint
   patches, proxies or CAPTCHA solving. If the site shows a bot check, the
   runtime throws `blocked` and that is the answer.
5. **Be gentle.** One page flow per call. No retries, no polling loops beyond
   waiting for the price to appear, no crawling.
6. **The price must be the one on the page, for what was asked.** Read the
   total, currency, quantity and material the page shows. If the page priced
   a different quantity or material than requested, throw `unsupported`. If
   no material was requested, use the site's default and name it in `notes`.
   If the page shows "manual review", "request a quote" or a price range, it
   is not a quote: throw `unsupported` with what the page said. Put what the
   total leaves out (shipping, tax) in `excludes`.
7. **Parse saved HTML, not the live page.** Navigation lives in the adapter
   method. Reading lives in pure functions that take the string from
   `site.html(name, root)`. The same string is what
   `FAB_BROWSER_SAVE_HTML` writes to disk, so fixtures and live runs go
   through one code path. When the price sits in an iframe or shadow root,
   pass a root inside it, or read `innerText` and save that text as the
   fixture.
8. **When the page is not what you expected, throw.** Use
   `siteChanged(vendor, what)`. Never fall back to a guess.

## Tests

`test/browser/vendors/<id>.test.ts` runs the pure readers over real saved
pages in `test/fixtures/browser/<id>/`. Save them with a live run:

```sh
npx tsx scripts/live.ts <id> quote path/to/part.step --qty 5 --save
```

Fixtures must come from the real site. Trim one by passing a narrower `root`,
not by editing it. The runtime strips scripts, styles, images and email
addresses before saving; check a fixture for anything personal before
committing it.

### The guards

A price that looks wrong is refused, not passed on. Each of these has a test:

| Guard | Test |
| --- | --- |
| A DXF's own units are chosen over the site's guess, and a size read in other units is refused | `test/browser/vendors/sendcutsend.test.ts` |
| A price for another quantity, material or file than asked is refused | `sendcutsend`, `jlcpcb`, `pcbway` and `craftcloud` tests |
| A subtotal that is not quantity times the price each is refused | `test/browser/vendors/sendcutsend.test.ts` |
| Checkout, order, pay and add-to-cart are not clicked or opened | `test/browser/runtime.test.ts` |
| A bot check is `blocked`, a changed page is an error, a sign-in wall is `needs-login`, and none carries a price | `test/browser/runtime.test.ts`, `test/browser/adapter.test.ts` |
| Nothing is uploaded without the vendor's switch, and failures are not cached | `test/browser/adapter.test.ts` |

### Live smoke test

`npm test` replays saved pages, so it cannot tell when a vendor changes its
site. The live smoke test can. It asks every vendor for a real answer about a
60 x 40 x 3 mm sample plate, with the cache off, and fails with the vendor's
own message when one gives anything but a price:

```sh
FAB_LIVE_SMOKE=1 npm run test:live
```

It is not part of `npm test` or CI, and without `FAB_LIVE_SMOKE=1` it stops
at once. Setting it is your consent to upload the sample plate, which the
test makes itself, to SendCutSend, JLCPCB, PCBWay and Craftcloud through
Chrome. The rest run only with their own switches and are skipped without
them:

- Sculpteo's price: `FAB_SCULPTEO_ACCEPT_TERMS=1`.
- OSH Cut's check of the DXF: `FAB_OSHCUT_ALLOW_UPLOAD=1`. Its live catalog
  needs no upload and always runs.
- Each distributor's part search: that distributor's API keys.
- Xometry, Fictiv, Protolabs and McMaster-Carr:
  `FAB_ENABLE_RESTRICTED_BROWSER=1`. For these the sign-in wall fab already
  knows counts as a pass.

Run it before a release and whenever a vendor's quote stops working. When a
test fails on a changed page, save new fixtures with `scripts/live.ts --save`
and fix the reader against them.

## Signing in

```sh
node dist/bin.js login sendcutsend
```

opens a visible browser window on the vendor's sign-in page with that
vendor's fab profile. Sign in, close the window, and later runs reuse the
session. fab never sees or stores the password; the session lives in
Chrome's own profile directory.
