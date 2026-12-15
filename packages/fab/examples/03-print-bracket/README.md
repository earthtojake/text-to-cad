# 3. A printed bracket: the same STL at four vendors

An L bracket, 40 x 20 x 30 mm and 4 mm thick, written as an STL in
millimetres and priced for five at JLCPCB's 3D printing service (JLC3DP),
PCBWay, Craftcloud and Sculpteo.

## Run it

From `packages/fab`, after `npm run build`:

```sh
FAB_JLCPCB_ALLOW_BROWSER=1 FAB_PCBWAY_ALLOW_BROWSER=1 \
FAB_CRAFTCLOUD_ALLOW_BROWSER=1 FAB_SCULPTEO_ACCEPT_TERMS=1 \
node examples/03-print-bracket/run.mjs
```

Each switch lets fab upload the generated bracket to that vendor. The
Sculpteo switch also accepts Sculpteo's API terms, and the Craftcloud adapter
accepts Craftcloud's Terms of Use dialog. The three websites run one after
another, and Craftcloud always opens a visible Chrome window.

[`run.mjs`](run.mjs) runs the `fab` commands below one after another. Each
prints JSON; the script prints the command and a few lines read from it, and
the two quote commands are summed up in the table at the end.

## Output

Captured on 2026-12-14, signed out of every vendor.

```text
$ fab check examples/out/bracket.stl --vendor jlcpcb --process 3d-printing
  no-issues-found (basis: published-limits)
  [info] No single size limit is recorded for JLCPCB. Published limit: Max Build Size 780×780×530mm.
  [info] Size was read from the STL and taken to be millimetres. STL files carry no unit.
  [info] This compares the part with the vendor's published limits. It is not a geometry review: wall thickness, hole sizes, bend radii and the like are unchecked.

$ fab check examples/out/bracket.stl --vendor pcbway --process 3d-printing
  no-issues-found (basis: published-limits)
  [info] No single size limit is recorded for PCBWay. Published limit: File size < 200 MB (CNC machining), File size < 500 MB (3D printing); the page gives no part size limit.
  [info] Size was read from the STL and taken to be millimetres. STL files carry no unit.
  [info] This compares the part with the vendor's published limits. It is not a geometry review: wall thickness, hole sizes, bend radii and the like are unchecked.

$ fab check examples/out/bracket.stl --vendor craftcloud --process 3d-printing
  no-issues-found (basis: published-limits)
  [info] No single size limit is recorded for Craftcloud. Published limit: SLS Nylon PA12 700 × 380 × 580 mm.
  [info] Size was read from the STL and taken to be millimetres. STL files carry no unit.
  [info] This compares the part with the vendor's published limits. It is not a geometry review: wall thickness, hole sizes, bend radii and the like are unchecked.

$ fab check examples/out/bracket.stl --vendor sculpteo --process 3d-printing
  no-issues-found (basis: published-limits)
  [info] No single size limit is recorded for Sculpteo. Published limit: see the vendor's page.
  [info] Size was read from the STL and taken to be millimetres. STL files carry no unit.
  [info] This compares the part with the vendor's published limits. It is not a geometry review: wall thickness, hole sizes, bend radii and the like are unchecked.

$ fab quote examples/out/bracket.stl --quantity 5 --process 3d-printing --vendors jlcpcb,pcbway,craftcloud

$ fab capabilities sculpteo --live
  149 materials. Using "white_plastic"

$ fab quote examples/out/bracket.stl --quantity 5 --material white_plastic --vendors sculpteo

Side by side, cheapest first
----------------------------
  jlcpcb             2.05 USD   3 days   source: browser   read 2026-12-15 02:38 UTC
                 provisional: The final price is subject to review.
                 excludes shipping (JLC3DP estimates 3.12 USD by Global Standard Direct Line, 8-10 business days, to the location it chose for this browser), import duties and taxes
                 JLC3DP 3D printing, not a JLCPCB circuit board. Priced: 9600 Resin, White, surface finish Sanding-General Sanding, 5 × bracket.stl (4×3×2 cm, Volume: 5.28 cm³). No material was asked for, so this is the material JLC3DP chose by default.
                 Build time "Standard: 3 days"; lead time is build time only. Also offered: Expedited: 1 day 10.55 USD.
                 The page says: "Additional charges may apply for special cases" (https://jlc3dp.com/help/article/218-3D-Printing-Special-Charges-Case).
  pcbway             6.22 USD   3 days   source: browser   read 2026-12-15 02:37 UTC
                 provisional: Note: The price currently displayed is the system's pre-quotation (for reference ONLY), and the official quotation will be generated after manual review by engineer in according to the complexity of the part structure and process requirements.
                 excludes shipping, VAT, customs duties
                 Priced on PCBWay's 3D printing page: Standard white material (UTR 8360), Material Color: Matte white, quantity 5.
                 Lead time shown: 2-3 Business Days, before shipping.
                 Shipping estimate shown, not in the total: $26.55 (DHL to UNITED STATES OF AMERICA).
  sculpteo          28.70 USD   5.74 USD each   source: vendor-api   read 2026-12-15 02:38 UTC
                 excludes shipping, tax
                 Sculpteo white_plastic, STL in mm at scale 1.
  craftcloud        30.00 USD   5 days   source: browser   read 2026-12-15 02:38 UTC
                 excludes shipping (10.00 USD via UPS, which makes 40.00 USD delivered)
                 Craftcloud is a marketplace. This is its cheapest offer by delivered price: Panashape, produced in Texas, United States (SLS).
                 Priced: SLS Nylon PA12, Standard finish, Solid White, 5 × bracket.stl. No material was asked for, so this is the first material Craftcloud listed. Finish and colour are the cheapest Craftcloud listed.
                 The page words the price line as "Production (incl. minimum)". Lead time is production only (3-5 business days); shipping adds 1-3 business days; Craftcloud estimates arrival Dec. 18 - 24.
                 50 offers available for this configuration, up to 72.22 USD delivered among the 10 cheapest. Currency and destination are the ones Craftcloud chose for this browser's location.
```

## What to notice

- These are four different materials and processes: each website priced its
  own default. Name a `--material` from `fab capabilities` to compare like
  with like, as the agent does in [example 1](../01-prompt-to-quote/README.md).
- JLCPCB and PCBWay are marked `provisional` in the vendor's own words: an
  engineer reviews the part before an order.
- Each row says what it leaves out. Only Craftcloud's shipping is a firm
  number here, so the cheapest part is not yet the cheapest delivered.
- Sculpteo's API wants one of its own material names, so the script reads its
  live catalog first.
