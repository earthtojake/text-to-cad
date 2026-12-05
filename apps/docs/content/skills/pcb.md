---
title: pcb
description: The pcb skill designs, checks and reviews native KiCad schematics and boards, and exports the fabrication files a manufacturer asks for.
---

The `pcb` skill works on native KiCad files. A schematic (`.kicad_sch`) says what connects to what, and a board (`.kicad_pcb`) carries it out. With it, your agent reads and edits those files, checks them with KiCad's own rule checks, reviews the board before you order, and exports the fabrication files.

There is no separate text-to-cad board model. The skill edits the native files in place and keeps the companion `.kicad_pro`, `.kicad_dru` and libraries.

## What it makes

- Your project's own files, changed in place.
- Fabrication files where you choose, the file you name or a folder or a `.zip` of several: Gerbers, Excellon drill files, a placement CSV, a BOM CSV, ODB++, IPC-2581, PDFs, and a DXF of the outline and holes. The BOM comes from the schematic, so a change goes in its fields and the BOM is exported again.
- A STEP or GLB of the board and its parts, for enclosure design. A part without a 3D model is named in the result and left out. The GLB also holds copper, mask and silkscreen.
- A pre-order review of the board, with each finding marked pass, fail, review or unverified.

In the [viewer](/docs/viewer), a board shows with layers, selection, Measure and annotations, and a schematic shows one sheet at a time with a parts, nets and hierarchy panel; a board shared earlier shows the same, and `cad clone` still writes its project from its link, though a board is not shared from `cad` now. For the board in 3D with its parts, your agent exports the board's GLB, which the viewer opens and `cad push --share` shares.

## How it works

The work starts from the saved parts, nets, outline and constraints, and from the schematic, read through KiCad itself: its netlist says what connects to what, and its Python API (KiPy) reads the board. Each sheet is checked with ERC (electrical rules check, KiCad's check of a schematic) and looked at in KiCad's own plot of it:

```bash
cad kicad erc board.kicad_sch
cad run kicad-cli sch export png -e -n --dpi 600 -o tmp/sheets/ board.kicad_sch
```

Parts and footprints are checked against the datasheet: pad numbering, pitch, polarity, connector mating side.

The board is laid out from the schematic's netlist, one part or functional group at a time, with rules set from the fab's limits and each net's current. There is no autorouter: your agent routes each net itself, creating its tracks and vias in an edit. Edits are Python scripts, run with `cad run board.py`, that state the result they want ("U1 at (10, 20)"), so running one twice is harmless:

```python
from cad import kicad_pcb
from kicode.util.units import from_mm

with kicad_pcb.edit("board.kicad_pcb") as b:
    power = [t for t in b.get_tracks() if t.net.name in {"+5V", "+3V3"}]
    for track in power:
        track.width = from_mm(0.8)
    b.update_items(power)
    b.refill_zones()
```

Every step is followed by DRC (design rule check, KiCad's check of a board against its own rules) and by measurements of what DRC does not check, such as each decoupling capacitor's distance from its pin:

```bash
cad kicad drc board.kicad_pcb
```

DRC exits 1 on errors or unconnected items. The warnings are read too, because a fab's CAM engineer flags them. A placement, the silkscreen and anything you ask to see are looked at in KiCad's own plots of the board.

Before you order, the board is reviewed against the fab's capability page for your layer count, copper weight and finish, or JLCPCB's standard service if you name no fab. The review covers fabrication limits, electrical points such as decoupling distance and track width for current, and assembly and BOM sourcing. The report lists what was not checked.

Exports come from the revision that was checked, and only the files you asked for:

```bash
cad export board.kicad_pcb fab/gerbers/ --as gerbers
cad export board.kicad_pcb board.step
```

The destination says what is written. A file is written by its suffix: `.step`, `.glb`, `.dxf` (the outline), `.xml` (IPC-2581) or `.csv` (`--as pos` for the placement, `--as bom` for the BOM). The Gerbers, the drill files, the ODB++ and the PDF are several files each, so they go into a folder (a path ending in `/`) or a `.zip`, and `--as gerbers`, `drill`, `odb` or `pdf` says which. A schematic exports a `.pdf` of every sheet, its `.net` netlist, a `.csv` BOM, or its SVGs into a folder or a `.zip`.

## What it needs

- Reading, plotting, DRC, ERC, every export and every edit run KiCad itself through the `kicad` integration (`cad[kicad]`), installed the first time a board command needs it: about 100 MB to download and 340 MB on disk, once. It runs headless and never opens the KiCad app. A KiCad you installed yourself is never run.
- Reading a board and editing it start a local KiCad server on a Unix socket in a private temporary folder (a named pipe on Windows); it reaches no network host. A sandbox that refuses local sockets, as Codex's default does, stops that run, and your agent asks you to approve that one run for that socket. DRC, ERC, exports and plots run inside the sandbox.

## Ask for it

- "Design a schematic and a two-layer board for an ESP32 sensor node with a USB-C power input and a 3.3 V regulator."
- "Place the parts on this board so the decoupling capacitors sit next to the IC power pins, then route it."
- "Run ERC on the schematic and DRC on the board and fix what they report."
- "Review this board before I order it from JLCPCB, assembled."
- "Export Gerbers, drill files, a BOM and a placement file, and a STEP so I can fit an enclosure around it."

## Limits

- A clean DRC proves the board meets its own rules, not that the circuit is right or that a fab can make it. A review is a guided check, not a fab's engineering approval.
- A fab's standard tier is a price, not a physical limit. The review records the source and conditions of every limit it uses.
- DRC or ERC errors block writing fabrication files unless you explicitly say to go ahead. The report then names every error you went ahead with.
- The viewer approximates mask and paste openings, and shows copper pours as the file saved them. KiCad's DRC and exports are authoritative, so look at the exported Gerbers in a Gerber viewer before ordering.
- A board or schematic that text-to-cad saves is in KiCad's nightly format (10.99), which a stable KiCad app refuses. The viewer's Open in says which KiCad on your computer can open the file.
- Your agent never places an order for you.

## The skill

The skill is [`pcb`](repo:skills/pcb/SKILL.md). Its references:

- [Schematic](repo:skills/pcb/references/schematic.md), [parts](repo:skills/pcb/references/parts.md), [layout](repo:skills/pcb/references/layout.md) and [placement](repo:skills/pcb/references/placement.md)
- [Checks](repo:skills/pcb/references/checks.md) and [manufacturing](repo:skills/pcb/references/manufacturing.md)
- The pre-order reviews: [fabrication](repo:skills/pcb/references/review-fabrication.md), [electrical](repo:skills/pcb/references/review-electrical.md) and [assembly](repo:skills/pcb/references/review-assembly.md)

Related pages: [the viewer](/docs/viewer), and [cad](/docs/cad) for the enclosure you fit round the board's STEP.
