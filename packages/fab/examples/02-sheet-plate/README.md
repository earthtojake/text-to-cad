# 2. A sheet-metal plate: a check at OSH Cut, a quote at SendCutSend

A 60 x 40 mm plate with a 6 mm hole, written as a DXF in millimetres. OSH Cut's
own API checks the drawing against a sheet from its live catalog, and
SendCutSend's quote page prices ten in 5052 aluminium.

[Video](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-sendcutsend-live-quote.mp4): this run, with SendCutSend's
page as Chrome showed it.

## Run it

From `packages/fab`, after `npm run build`:

```sh
FAB_SENDCUTSEND_ALLOW_BROWSER=1 FAB_OSHCUT_ALLOW_UPLOAD=1 node examples/02-sheet-plate/run.mjs
```

Each switch lets fab upload the generated plate to that vendor. Leave one
out and that vendor answers `not-configured`. Add `FAB_BROWSER_HEADLESS=1`
to hide the Chrome window.

[`run.mjs`](run.mjs) runs the `fab` commands below one after another. Each
prints JSON; the script prints the command and a few lines read from it.

## Output

Captured on 2026-12-14, signed out of both vendors.

```text
$ fab vendors --process laser-cutting
  oshcut       api        getCapabilities, checkManufacturability
  sendcutsend  browser    quote

$ fab capabilities oshcut --live
  289 sheets. Using "15: Aluminum 5052 H32 (0.125 in)"

$ fab check examples/out/plate.dxf --vendor oshcut --material 15 --size 60,40,3
  no-issues-found (basis: vendor-api)

$ fab check examples/out/plate.dxf --vendor sendcutsend --process laser-cutting --size 60,40,3
  no-issues-found (basis: published-limits)
  [info] No single size limit is recorded for SendCutSend. Published limit: 2024 T3 Aluminum .025″, instant quote 56″ x 44″, custom quote 119″ x 59″.
  [info] This compares the part with the vendor's published limits. It is not a geometry review: wall thickness, hole sizes, bend radii and the like are unchecked.

$ fab quote examples/out/plate.dxf --quantity 10 --material "5052 aluminum .125" --vendors sendcutsend,oshcut
  sendcutsend       25.80 USD   2.58 USD each   2 days   source: browser   read 2026-12-15 02:36 UTC
                 excludes shipping, tax
                 Material: 5052 H32 Aluminum, .125" (3.2 MM).
                 SendCutSend read the drawing as 60 x 40 mm.
                 Cut only: no bending, tapping, hardware or finishing was selected.
                 Arrives as soon as: Wed, Dec 16 (SendCutSend's estimate, shown before a delivery address is known).
  oshcut         handoff: OSH Cut's documented API has no quoting fab can use. Get a price by uploading the file at the link. fab has no price for this vendor.  https://app.oshcut.com/
```

## What to notice

- The OSH Cut check has `basis: vendor-api`: OSH Cut's service looked at the
  drawing. The SendCutSend check has `basis: published-limits` and says what it
  did not look at.
- OSH Cut has no quoting API, so its quote row is a link and no price.
- The quote notes say how SendCutSend read the drawing: 60 x 40 mm. Its page
  first offered inches for this file; fab chose millimetres because the
  DXF's header says so (`$INSUNITS` 4). A wrong unit is a wrong price, so check
  that note on your own files.
- The price is the cut parts only, before shipping and tax.
