---
title: kineticad
description: The kineticad skill gets a part CNC machined by KinetiCAD's partner machine shops in the US, with a price from a machining plan and an order request only after you say yes.
---

KinetiCAD is a service that gets custom parts CNC milled and turned by partner machine shops in the US. The `kineticad` skill takes a part from text-to-cad to a price and, when you want it, an order: it checks the part for CNC, exports its STEP file, uploads it to KinetiCAD's API and shows you the price and its cost lines. Uploading and pricing are free and need no account or API key. An order request takes no payment; KinetiCAD confirms the price and the delivery date by email, and you pay only after you agree.

## How it works

The part is checked first with text-to-cad's own CNC check ([manufacturing checks](/docs/cad#manufacturing-checks)), with the material you will order, and its errors are fixed before it is priced:

```bash
cad model dfm "$ID" --process cnc --material aluminum
cad model export "$ID" part.step
```

The STEP file is uploaded with `curl`. The response gives the measured size, the holes and round faces with their diameters, any warnings, and a link to see the part in 3D. The measured size is compared with the model's, which catches a file exported in the wrong unit.

The price comes from a machining plan made for the part: the machine, the setups, the tools and the cycle time, priced at a US shop rate plus material. You see the unit price, the total, each cost line (setup once, then machining and material per part), the delivery date, and what makes the plan expensive, so a design change can bring the price down. Planning a new part takes from about ten seconds to a few minutes.

An order request is sent only after you have seen the price and said yes. It carries your name, email address and US shipping address, and notes for what a STEP file does not carry: threads, fits that matter and the finish.

## Limits

- CNC milled and turned parts in aluminum 6061-T6 and 7075-T6, steel 1045, stainless steel 304 and acetal (POM-C), 1 to 1,000 pieces, up to 1,000 mm long, shipped within the US.
- Not offered: sheet metal ([sendcutsend](/docs/sendcutsend)), 3D printing ([print3d](/docs/print3d)), castings, firearm parts and other regulated items, export-controlled (ITAR) work, and parts that need a certificate of conformance.
- The upload sends the STEP file to KinetiCAD, which keeps it for 30 days. It needs network access.

## Ask for it

- "What would this bracket cost to machine in aluminum, 4 pieces?"
- "Price `housing.step` for CNC machining in 6061, then order 2 if it is under $150 each."

## The skill

The skill is [`kineticad`](repo:skills/kineticad/SKILL.md).

Related pages: [manufacturing checks](/docs/cad#manufacturing-checks), [engineering-drawing](/docs/engineering-drawing) and [sendcutsend](/docs/sendcutsend).
