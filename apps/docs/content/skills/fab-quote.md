---
title: fab-quote
description: The fab-quote skill asks real manufacturing vendors what a part costs through the optional fab command line, and never orders.
---

The `fab-quote` skill prices an exported part with manufacturing vendors: which of them can make it, what it costs and how long it takes, and where to buy the catalog parts around it. It works by running `fab`, a command line in this repository that is optional and that the plugin does not install. Until `fab` is on your PATH, the skill says so and stops.

## How it works

Your agent exports the part (a STEP, a DXF or an STL), lists the vendors for the process, checks the part against each vendor's published limits, tells you which vendors will receive the file, and asks them for a quote. The report is one table: vendor, price or link, lead time, and what the price leaves out.

A price in the report is always one a vendor gave, and its `source` says how fab read it:

- `vendor-api`: from the vendor's documented API, with your own credentials.
- `browser`: read off the vendor's website in a Chrome window on your computer. SendCutSend, JLCPCB's 3D printing, PCBWay and Craftcloud gave prices this way when tested signed out. PCBWay's and JLCPCB's are marked `provisional`: the vendor reviews them before an order.

Where a vendor has neither, the row is a link to its own quote page and no price. Nothing is estimated.

## See it

- [From a part to the cheapest quote](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-visual-demo.mp4): a plate in the viewer, the vendors' own pages, and the four prices side by side.
- [An agent quotes a part it just made](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-agent-quote.mp4): Claude Code models a plate with `cad`, then compares four vendors.
- [A live browser quote at SendCutSend](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-sendcutsend-live-quote.mp4): fab drives SendCutSend's quote page and stops at the price.
- [The demo script](https://github.com/amywork777/text-to-cad-upstream/releases/download/fab-demo-videos/fab-demo.mp4): what fab answers with nothing configured.

The [examples](repo:packages/fab/examples/README.md) give the command and the real output of each run.

## Add fab

fab is at [`packages/fab`](repo:packages/fab/README.md). From a checkout of the repository:

```bash
npm ci --workspace @cad/fab
npm run build --workspace @cad/fab
npm install --global ./packages/fab
```

Your agent then runs commands such as `fab quote plate.dxf --quantity 10 --vendors sendcutsend` and reads the JSON they print.

Nothing is uploaded until you switch a vendor on: its API credentials, or `FAB_<VENDOR>_ALLOW_BROWSER=1` for a website, set in the environment your agent runs in. The README lists each vendor's variables.

## Limits

- It never orders or pays: fab has no command for it. The browser stops at the quote and refuses checkout, order, pay and add-to-cart controls.
- The check against a vendor's published limits covers file type, process, material and size. It is no geometry review: that is the cad skill's [manufacturing checks](/docs/cad#manufacturing-checks).
- Xometry, Protolabs, Fictiv and McMaster-Carr restrict automated use of their websites in their terms. Their browser adapters are off unless you set `FAB_ENABLE_RESTRICTED_BROWSER=1`, and today they stop at the vendor's sign-in wall.
- A website changes without notice. When a page no longer reads as expected, the result is an error, never a guess.

## Ask for it

- "What would 10 of `bracket.dxf` cost in 3 mm 5052 aluminium?"
- "Who can print `housing.stl`, and what does each charge for 5?"
- "Find an M5 x 16 socket head screw in stock."

## The skill

The skill is [`fab-quote`](repo:skills/fab-quote/SKILL.md).

Related pages: [sendcutsend](/docs/sendcutsend) for a pre-upload check of a file, and [print3d](/docs/print3d) for printing it yourself.
