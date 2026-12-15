# fab

A command line that connects AI agents, and people, to manufacturing
services. Ask it which vendors make a part, what they can make it from,
whether it fits their limits, what it costs, and where to buy the catalog
parts around it. It prints JSON.

fab only reports what a vendor gave it: an answer from the vendor's
documented API, or, where you allow it, a price read off the vendor's own
website in a browser. Each quote says which. Where neither exists, fab says
so and gives a link. It never estimates a price, and it has no command that
orders or pays.

## Commands

| Command | What it does |
|---------|--------------|
| `fab vendors` | Vendors, how each is reached (`api`, `browser`, `restricted`, `manual`), and whether its credentials or consent switch are set. `--process` and `--supports` narrow the list |
| `fab capabilities <vendor>` | Processes, materials, file formats, tolerances and maximum size, with the source page and the date it was read. `--live` asks the vendor's API for its current catalog |
| `fab quote <file>` | Prices a STEP, STL or DXF file. `--quantity`, `--material`, `--process`, `--finish`, and `--vendors a,b` to name who is asked. One result per vendor |
| `fab check <file> --vendor <id>` | The vendor's own DFM API where it has one, otherwise a comparison with its published limits. `--size x,y,z` is the bounding box in millimetres, needed for STEP and DXF |
| `fab search <query>` | Catalog parts from distributors: part number, description, link, and stock and price breaks where the API gives them. `--limit`, `--vendors` |
| `fab status <vendor> <order-id>` | Status and tracking of an order you already placed |
| `fab login <vendor>` | Opens a browser window on the vendor's site for you to sign in |

`fab --help` prints the full usage. Every command but `login` prints one JSON
document on standard output and exits 0, also when a vendor gave no price:
the JSON says why. A command asked for wrongly (an unknown vendor, a missing
file, a bad flag) prints one line on standard error and exits 2.

```sh
fab quote plate.dxf --quantity 10 --material "5052 aluminum .125" --vendors sendcutsend
```

What that printed on 2026-12-14 for the plate of [example 2](examples/02-sheet-plate/README.md),
with the file's path shortened. `cachedFrom` is there because this was the
second time of asking within the hour:

```json
{
  "file": "/path/to/plate.dxf",
  "quantity": 10,
  "results": [
    {
      "kind": "quote",
      "vendor": "sendcutsend",
      "source": "browser",
      "retrievedAt": "2026-12-15T02:36:43.518Z",
      "quantity": 10,
      "currency": "USD",
      "total": 25.8,
      "unitPrice": 2.58,
      "leadTimeDays": 2,
      "url": "https://app.sendcutsend.com/customer#/quote",
      "excludes": [
        "shipping",
        "tax"
      ],
      "notes": [
        "Material: 5052 H32 Aluminum, .125\" (3.2 MM).",
        "SendCutSend read the drawing as 60 x 40 mm.",
        "Cut only: no bending, tapping, hardware or finishing was selected.",
        "Arrives as soon as: Wed, Dec 16 (SendCutSend's estimate, shown before a delivery address is known)."
      ],
      "cachedFrom": "2026-12-15T02:36:43.518Z"
    }
  ]
}
```

Every `fab quote` result has a `kind`:

| `kind` | Meaning |
|--------|---------|
| `quote` | A price from the vendor, with currency, what it excludes, and when it was read. `source` is `vendor-api` or `browser`. `provisional` holds the vendor's own words when it says the price is not final |
| `handoff` | The vendor has no quoting API. A link to quote by hand. No price |
| `not-configured` | Credentials or the consent switch are missing. Names the variables |
| `needs-login` | The vendor's website wants you signed in. Gives the command that opens a window for you to do it |
| `skipped` | The vendor does not take this file type |
| `error` | The vendor refused or failed, with a code and its message |

## Vendors

`fab vendors` is the current list. [docs/VENDORS.md](docs/VENDORS.md) has the
API docs, rate limits and terms behind each API vendor. The ones that price a
part or search a catalog today:

| Vendor | Access | What fab can do | Set |
|--------|--------|--------------------|-----|
| Sculpteo | api | Live materials, STL quotes | `FAB_SCULPTEO_ACCEPT_TERMS=1` |
| OSH Cut | api | Live capabilities, DXF sheet DFM check | `FAB_OSHCUT_ALLOW_UPLOAD=1` |
| DigiKey | api | Part search | `FAB_DIGIKEY_CLIENT_ID`, `FAB_DIGIKEY_CLIENT_SECRET` |
| Mouser | restricted | Part search, order status | `FAB_MOUSER_API_KEY` |
| SendCutSend | browser | DXF sheet quotes | `FAB_SENDCUTSEND_ALLOW_BROWSER=1` |
| JLCPCB (JLC3DP) | browser | 3D printing quotes | `FAB_JLCPCB_ALLOW_BROWSER=1` |
| PCBWay | browser | CNC and 3D printing pre-quotations | `FAB_PCBWAY_ALLOW_BROWSER=1` |
| Craftcloud | browser | Cheapest marketplace offer for a 3D print | `FAB_CRAFTCLOUD_ALLOW_BROWSER=1` |

Several more API vendors and distributors are registered; see `fab vendors`.
Digital Metal is left out: it sells binder-jet machines and no parts service
could be verified.

The `ALLOW`, `ACCEPT` and `ALLOW_BROWSER` variables are consent switches and
not secrets. Each one lets fab send your file to that vendor, which may
keep it. Leave them unset and no file leaves your machine.

## Browser vendors

Some vendors price a part on their website and have no API for it. With that
vendor's switch set, fab opens the site in Chrome, uploads the file, picks
the material and quantity, reads the price the page shows, and closes the
browser. The quote comes back with `source: "browser"` and notes on exactly
what was priced.

What a live run on 2026-12-14 returned, signed out, with sample parts:

| Vendor | Result | Limits |
|--------|--------|--------|
| SendCutSend | Real price | DXF only. Name a material and thickness, such as "5052 aluminum .125". Cut only, no finishes |
| JLCPCB | Real price from JLC3DP, marked provisional | 3D printing only, not circuit boards. Single-body files; an assembly STEP is refused |
| PCBWay | Real price, marked provisional | CNC and 3D printing. PCBWay calls it a "pre-quotation (for reference ONLY)" pending engineer review. Slows down after about 15 page loads |
| Craftcloud | Real price | Needs a visible window: its bot check turns a headless browser away. Clicks "Confirm & continue", which accepts Craftcloud's Terms of Use |
| Xometry | `needs-login` | Asks for an email before showing a price |
| Protolabs | `needs-login` | Asks for an account before taking a file |
| Fictiv | `needs-login` | Shows only a sign-in form |
| McMaster-Carr | `needs-login` | Shows the catalog only to signed-in customers |

For the four `needs-login` vendors, reading a price after you sign in is not
built yet, because the signed-in pages have not been seen. Signing in today
gets an honest "not verified" error, not a price.

**Four of these are off by default.** Xometry, Fictiv and McMaster-Carr
prohibit automated access to their sites in their terms, and Protolabs
restricts it. fab leaves their browser adapters out, so they stay plain
links, unless you set `FAB_ENABLE_RESTRICTED_BROWSER=1`. That is
your decision and your account's risk, and each still needs its own
`ALLOW_BROWSER` switch. Each vendor's `accessNote` in `fab vendors` quotes
what its terms say: read it before you set a switch.

What the browser layer will and will not do:

- **It stops at the quote.** It refuses to click anything that reads as
  checkout, order, pay, buy or add to cart, and aborts any navigation or form
  post to a checkout or payment address.
- **It never signs in for you.** `fab login <vendor>` opens a window on
  the vendor's site; you sign in, close it, and the session stays in
  `~/.fab/browser/<vendor>`. fab never sees the password.
- **It does not dodge bot checks.** Plain Chrome, no stealth. A bot check
  comes back as a `blocked` error.
- **It is gentle.** One site at a time, five seconds between runs on a site,
  no retries. Quotes are cached for an hour and part searches for a day; a
  cached quote carries `cachedFrom`.

A window appears while a browser vendor runs. Set `FAB_BROWSER_HEADLESS=1`
to hide it for vendors that allow that. Browser vendors take about a minute
each, so name the vendors you want with `--vendors`.

Websites change. When a page no longer matches what an adapter expects, the
adapter returns an error saying so; it does not guess. Writing one is
described in [docs/BROWSER-ADAPTERS.md](docs/BROWSER-ADAPTERS.md).

## Install

fab lives in the text-to-cad repository and is not published to npm. It
needs Node 20 or later. Browser vendors also need Google Chrome installed.
From the root of a text-to-cad checkout:

```sh
npm ci --workspace @cad/fab
npm run build --workspace @cad/fab
npm install --global ./packages/fab     # puts "fab" on your PATH, linked to this checkout
fab --version
```

Without the last step, run it as `node packages/fab/dist/bin.js`.

The text-to-cad plugin does not install fab: the `fab-quote` skill uses it
when it is on the PATH and says so when it is not.

Credentials and consent switches are read from environment variables and
nowhere else. fab works with none set: you get capabilities and links, and
each result names the variables it would need.

```sh
FAB_SENDCUTSEND_ALLOW_BROWSER=1 fab quote plate.dxf --material "5052 aluminum .125"
```

## Demo

```sh
npm run demo                        # an example plate, written to examples/out/
npm run demo -- path/to/part.step   # your own part
```

The demo runs one fab command after another and prints a summary of what each
returned. With no credentials you see handoff links and `not-configured`
results, and no prices.

## Examples

[examples/](examples/README.md) has four runs from start to finish, each with
its exact command and the output it gave: an agent that models a part and
quotes it, a sheet-metal plate at SendCutSend and OSH Cut, a printed bracket at
four vendors, and a BOM search. Three short videos show them:
[an agent quoting a part it just made](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-agent-quote.mp4),
[a live browser quote at SendCutSend](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-sendcutsend-live-quote.mp4)
and [the demo script](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-demo.mp4).

## Ordering

fab is quote-only. There is no order, buy or pay command, and the browser
layer refuses checkout pages. To order, follow the vendor's link from a quote
and place the order yourself.

## Use with text-to-cad

The `fab-quote` skill (`skills/fab-quote` in this repository) teaches the
agent to export a part with `cad`, check it against vendor limits and quote it
by running `fab`. With fab on the PATH, ask the agent something like
"model a 60 x 40 mm mounting plate in 3 mm aluminium and get quotes for 10".
Without fab the skill says it is not installed and stops.

text-to-cad stays in charge of geometry. fab never reads a model's source
and never changes a file: it receives the path of an exported STEP, STL or
DXF, and the quantity, material and size the agent passes.

## Use as a library

```ts
import { createFab, vendors } from "@cad/fab";

const fab = createFab({ vendors, env: process.env });
const { results } = await fab.getQuotes({ file: "/abs/part.stl", quantity: 10 });
```

`createFab` is the whole behaviour with no command line in it, and `runCli`
is the command line over it. Pass your own `vendors` array to add or drop
adapters.

## Add a vendor

An adapter is one file in `src/vendors/` that exports a `Vendor`
([src/vendor.ts](src/vendor.ts)): metadata, plus a method for each operation
the vendor's documented API supports. The rules are in
[docs/VENDORS.md](docs/VENDORS.md). The two that matter most:

- A method exists only if a documented API backs it. No estimates.
- A vendor with no public API is `access.kind: "manual"` and has no methods.
  fab refuses to start otherwise.

## Tests

```sh
npm test
npm run typecheck
```

Tests touch no network. API adapter tests replay recorded HTTP fixtures and
browser adapter tests read saved pages, both from `test/fixtures/`. The
browser runtime's own tests start Chrome against a local test site and are
skipped where Chrome is not installed. `test/contract.test.ts` holds every shipped adapter to the
rules above. To re-record a fixture, run its test with `FAB_RECORD=1` and
real credentials; request headers are not stored and secrets are scrubbed.

## License

MIT
