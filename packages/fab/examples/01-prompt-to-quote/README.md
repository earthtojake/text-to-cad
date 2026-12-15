# 1. A prompt, a part, and quotes for it

One headless Claude Code session: the `cad` skill models the part and exports it,
then the `fab-quote` skill prices it at four vendors by running `fab`.

[Video](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-agent-quote.mp4): the session below, replayed with the waits
shortened.

## Run it

From the repository's root:

```sh
npm run build --workspace @cad/fab
packages/fab/examples/01-prompt-to-quote/run.sh
```

Running it is your consent to upload the part the agent makes to JLCPCB
(JLC3DP), PCBWay, Craftcloud and Sculpteo. [`run.sh`](run.sh) puts this
checkout's `fab` on the PATH, sets those four switches, loads this checkout as
the plugin, and runs:

```sh
claude -p "$(cat prompt.txt)" --plugin-dir <checkout> --permission-mode acceptEdits \
  --allowedTools Skill Read Write Edit Glob Grep "Bash(cad:*)" "Bash(fab:*)"
```

The prompt, in [`prompt.txt`](prompt.txt):

> Design a 50 x 30 x 5 mm mounting plate with two 5 mm through holes 30 mm apart and 2 mm rounded vertical edges. Export it as STL. Then use the fab-quote skill to compare what 5 of them would cost to 3D print at JLCPCB, PCBWay, Craftcloud and Sculpteo. I agree to the STL being uploaded to those four vendors.

## What it did

Captured on 2026-12-14. The session took 129 seconds. The capture added
`--output-format stream-json --verbose` to record the calls, ran the browsers
headless, and used a `cad` built from this checkout.

The agent made 8 tool calls, most of them one shell command
that ran several `cad` and `fab` commands in a row. Below, each of those
commands is on its own line with the first line of what it printed, or a
one-line summary of its JSON. Left out: a look at `cad model dfm --help` and
the pipes the agent used to trim output. Model ids are shortened to `<id>`.

```text
● Skill   text-to-cad:cad
● Skill   text-to-cad:fab-quote
● Bash    cad --version
  ⎿ cad 0.11.25
● Bash    fab --version
  ⎿ 0.11.25
● Bash    cad server start
  ⎿ started the cad server (cad 0.11.25)
● Bash    cat > src/mounting_plate.py
● Bash    cad run src/mounting_plate.py
  ⎿ built src/mounting_plate.py::mounting_plate cold in 10.04s: bodies 1 run; 14 misses, 0 hits; body 0.63s, names 0.02s, …
● Bash    cad model export <id> STL/mounting_plate.stl
  ⎿ wrote STL/mounting_plate.stl (16.7 KB) in 0.20s
● Bash    cad model snapshot <id> snap.png
  ⎿ wrote snap.png (1600x1200, solid) in 5.07s
● Bash    fab --help
  ⎿ fab asks manufacturing vendors what they can make and what a part costs.
● Bash    fab vendors --process 3d-printing
  ⎿ 8 vendors
● Bash    fab capabilities jlcpcb
  ⎿ 29 materials, formats: stl, step, 3mf, obj
● Bash    fab check STL/mounting_plate.stl --vendor jlcpcb --process 3d-printing
  ⎿ no-issues-found (basis: published-limits)
● Bash    fab capabilities pcbway
  ⎿ 28 materials, formats: step, iges, stl, obj, 3mf
● Bash    fab check STL/mounting_plate.stl --vendor pcbway --process 3d-printing
  ⎿ no-issues-found (basis: published-limits)
● Bash    fab capabilities craftcloud
  ⎿ 1 materials, formats: step, stl, obj, 3mf
● Bash    fab check STL/mounting_plate.stl --vendor craftcloud --process 3d-printing
  ⎿ no-issues-found (basis: published-limits)
● Bash    fab capabilities sculpteo
  ⎿ 3 materials, formats: stl
● Bash    fab check STL/mounting_plate.stl --vendor sculpteo --process 3d-printing
  ⎿ no-issues-found (basis: published-limits)
● Read    snap.png
● Bash    fab quote STL/mounting_plate.stl --quantity 5 --process 3d-printing --material white_plastic --vendors sculpteo
  ⎿ quote: 28.75 USD, source: vendor-api
● Bash    fab quote STL/mounting_plate.stl --quantity 5 --process 3d-printing --material "PA12-HP Nylon" --vendors jlcpcb
  ⎿ quote: 13.75 USD, source: browser, provisional
● Bash    fab quote STL/mounting_plate.stl --quantity 5 --process 3d-printing --material Nylon --vendors pcbway
  ⎿ quote: 24.89 USD, source: browser, provisional
● Bash    fab quote STL/mounting_plate.stl --quantity 5 --process 3d-printing --material "SLS Nylon PA12" --vendors craftcloud
  ⎿ quote: 30.00 USD, source: browser
```

Three of the four prices were read off the vendor's website in Chrome, and
Sculpteo's came from its API.

## What it answered

The agent's reply, as it wrote it. The link to the local viewer is shortened.

---

The plate is designed and exported, and all four vendors returned a price for 5 pieces in nylon PA12. JLCPCB is cheapest before shipping at $13.75.

## Part

- **Geometry:** 50 × 30 × 5 mm plate, four vertical edges rounded at 2 mm, two 5 mm through holes 30 mm apart.
- **Hole placement (my assumption):** the holes sit on the plate's long centreline, symmetric about the centre, so each is 10 mm from a short edge.
- **Check:** the built bounds are 50 × 30 × 5 mm and the volume matches the analytic value for this shape.
- **Viewer:** http://127.0.0.1:3246/...

## Quotes for 5 pieces, nylon PA12

You didn't name a material, so I chose nylon PA12 as the one material all four offer.

| Vendor | Total (USD) | Unit | Configuration priced | Lead time | Excludes | Source |
| --- | --- | --- | --- | --- | --- | --- |
| JLCPCB (JLC3DP) | $13.75 | $2.75 | PA12-HP Nylon, MJF, black, default finish | not shown | shipping, import duties and taxes | [website](https://jlc3dp.com/3d-printing-quote) |
| PCBWay | $24.89 | $4.98 | PA12, white | 3–4 business days before shipping | shipping, VAT, customs duties | [website](https://www.pcbway.com/rapid-prototyping/manufacture/) |
| Sculpteo | $28.75 | $5.75 | white_plastic | not given | shipping, tax | vendor API |
| Craftcloud | $30.00 | $6.00 | SLS Nylon PA12, standard finish, solid white | 3–5 business days production, plus 1–3 shipping | shipping | [offer](https://craftcloud3d.com/en/material/offer?materialId=03a417a3-d9c9-5717-ab7f-3966a8ad4555&finishGroupId=2a7697fc-b7bb-5b3d-908f-e05500773201&materialConfigId=6c633df0-aca1-5b95-aaab-5c19b4e0d24f) |

Unit prices are the total divided by 5, except Sculpteo's, which the vendor gave.

- **JLCPCB:** the price is provisional; the site says "The final price is subject to review." This is JLC's 3D printing service, not its circuit board service.
- **PCBWay:** the price is provisional; the site says "The price currently displayed is the system's pre-quotation (for reference ONLY), and the official quotation will be generated after manual review by engineer in according to the complexity of the part structure and process requirements." It showed a shipping estimate of $26.55 by DHL to the United States, which would make about $51.44 delivered.
- **Craftcloud:** this is a marketplace, and the price is its cheapest offer by delivered price, from Panashape in Texas. Shipping is $10.00 by UPS, so $40.00 delivered, with arrival estimated Dec. 18–24. The page words the price line as "Production (incl. minimum)".
- **Sculpteo:** I assumed white_plastic is its PA12; the quote itself does not say so.
- **Delivered cost:** only PCBWay and Craftcloud showed shipping, so the ranking by delivered cost is not settled. On the figures shown, Craftcloud ($40.00) beats PCBWay (about $51.44).

All quotes were read on 2026-12-15 around 02:40 UTC and none gave an expiry date. The vendor fit checks only compared file type and size with published limits; no printability check of the geometry was run. Nothing was ordered or added to a cart.

Files are in `/tmp/fab-quote-demo2`:
- `STL/mounting_plate.stl`
- `src/mounting_plate.py`
