# Lay out a board

Read this to place and route a board from its schematic. A layout of 100 or more nets takes hours: work in
edits ([SKILL.md](../SKILL.md#native-files-are-the-source)), one checked step each, the next reading what
the last saved.

## Contents

- [The method](#the-method)
- [Route by hand](#route-by-hand)
- [Return current and the reference plane](#return-current-and-the-reference-plane)
- [A property check](#a-property-check)

## The method

1. **Start from the schematic.** Export its netlist and bring the parts and nets onto the board in an
   edit ([schematic](schematic.md#into-the-board-and-back)): `b.import_netlist("tmp/board.net")`,
   `dry_run=True` first to see what it would change.
2. **Rules before copper.** Set the board's minimums and its netclasses from the fab's limits and each
   net's current ([where each lives](board-api.md#design-rules)). Width for current is IPC-2221's
   `I = k * dT^0.44 * A^0.725` (A in mil², k = 0.048 on outer layers, 0.024 inner): size power nets and
   their pours from it, signals at the netclass width.
3. **Place one part or one small functional group at a time** ([placement](placement.md)), fixed parts
   first, each group checked before the next.
4. **Plan the fan-outs before routing.** For each fine-pitch part, decide which way each pin escapes and
   where its vias go, so buses leave it in order and nothing has to cross back. Where tracks still
   tangle, swap pins or gates in the schematic (two inputs of one gate, two units of a quad op-amp, pins
   the datasheet says are interchangeable), export and import the netlist again, and run ERC; never swap
   on the board alone.
5. **Route by hand, in edits; never hand the board to an autorouter** (no Freerouting). cad has no router
   and headless KiCad no interactive one: a route is tracks, arcs and vias you create
   ([below](#route-by-hand)). Tracks run octolinear (0°, 45°, 90°). Route first what bears the least
   length or has the least room: power whose current or noise sets its path, and its return (a
   regulator's loops, a high-current feed), analog and reference nodes, crystals, fast nets and
   differential pairs ([below](#return-current-and-the-reference-plane)), each fine-pitch part's fan-out, a
   pin between two others, and any net a datasheet's layout notes or the person gives a reason for; the
   long nets last, each at its netclass's width. Leave a poured net to its pour: track only the pads it
   cannot reach. Route a large board one area at a time, checking after each.
6. **Check after every routing step.** DRC (its unconnected items are the routing still to do) and the
   property script ([below](#a-property-check)); fix by hand what reads badly in them: a detour, a needless
   via, a track crowding a pad. Two things DRC shows only indirectly:
   - A pour's thermal reliefs round dense small pads can neck below the minimum connection width
     (`connection_width`): connect such a pour to its pads solid (the zone's pad connection).
   - KiCad gives copper that overlaps another net's pad, on any layer the copper spans (a through via
     spans them all), that pad's net. A ground stitching via through a supply pad becomes a supply via,
     with any copper polygon joined to it, and DRC reports that net's copper, not a short. When the block
     places or moves such copper, the edit says so on stderr (`warning: board.kicad_pcb: KiCad saved via
     #via:<uuid> on +9V, not GND: it overlaps pad #J3.1 of +9V; ...`) and lists it in `b.net_changes` after
     the block (`ref`, `was`, `now`, `pad`). Treat each as an error: move the item clear of the pad and
     give it its net again in the next edit; the net alone does not hold while it still overlaps. Copper
     the file already had over another net's pad is on that pad's net as the block begins, and is not said.
7. **Check what DRC doesn't.** Write a script of the layout's own properties and run it after every
   step ([below](#a-property-check)).

## Route by hand

Tracks and vias are KiPy's `Track`, `ArcTrack` and `Via` (`kicode.board_types`), made in a
`kicad_pcb.edit` block with `b.create_items([...])`, each given its net (from `b.get_nets()`), layer and
width, and placed on the pads' own positions:

```python
from cad import kicad_pcb
from kicode.board_types import Track, Via
from kicode.geometry import Vector2
from kicode.proto.board.board_types_pb2 import BoardLayer
from kicode.util.units import from_mm, to_mm

mm = Vector2.from_xy_mm
F, B = BoardLayer.BL_F_Cu, BoardLayer.BL_B_Cu

def track(net, layer, start, end, width_mm=0.25):
    new = Track()
    new.net, new.layer, new.width = net, layer, from_mm(width_mm)  # no layer: dropped unsaid; no width: 0 mm
    new.start, new.end = start, end
    return new

def via(net, at, diameter_mm=0.6, drill_mm=0.3):                    # a through via, F.Cu to B.Cu
    new = Via()
    new.net, new.position = net, at
    new.diameter, new.drill_diameter = from_mm(diameter_mm), from_mm(drill_mm)
    return new

with kicad_pcb.edit("board.kicad_pcb") as b:
    led = next(net for net in b.get_nets() if net.name == "LED")
    pad = {(f.reference_field.text.value, p.number): p.position for f in b.get_footprints() for p in f.definition.pads}
    b.remove_items([item for item in [*b.get_tracks(), *b.get_vias()] if item.net.name == "LED"])  # its old route
    b.create_items([                                                  # R1 pad 2 to D1 pad 2, under the board
        track(led, F, pad["R1", "2"], mm(0, 7)), via(led, mm(0, 7)),
        track(led, B, mm(0, 7), mm(10.5, -3.5)), track(led, B, mm(10.5, -3.5), mm(10.5, -5)), via(led, mm(10.5, -5)),
        track(led, F, mm(10.5, -5), pad["D1", "2"]),
    ])
    b.refill_zones()                                                  # the pours round the new copper
    for t in b.get_tracks():                                          # read back: what KiCad kept
        if t.net.name == "LED":
            print(BoardLayer.Name(t.layer), to_mm(t.start.x), to_mm(t.start.y), to_mm(t.end.x), to_mm(t.end.y))
```

Removing the net's old route first makes a second run end where the first did. To move copper, change
the items read back and send them with `b.update_items(...)`; KiCad drags nothing, so move every end on
the point too:

```python
with kicad_pcb.edit("board.kicad_pcb") as b:                         # mm as above
    stub = next(t for t in b.get_tracks() if t.end == mm(7.2125, -8))  # the GND stub's end, on its via
    end = next(v for v in b.get_vias() if v.position == stub.end)
    stub.end = end.position = mm(7.2125, -7)                         # both, or the joint opens
    b.update_items([stub, end])
    b.refill_zones()
```

An arc is an `ArcTrack` with a `mid` as well. A via's `type` (`ViaType` in `board_types_pb2`) and its
`padstack.drill.start_layer` and `end_layer` make it blind or buried. A width or clearance the board's
rules do not allow is saved all the same: DRC says so.

## Return current and the reference plane

What fast nets and pairs are routed to. Each IC's layout notes come first. Sources: Henry W. Ott,
*Electromagnetic Compatibility Engineering* (Wiley, 2009); Eric Bogatin,
*Signal and Power Integrity — Simplified*, 3rd ed. (Prentice Hall, 2018); TI's
[PCB Design Guidelines for Reduced EMI](https://www.ti.com/lit/pdf/szza009) (SZZA009, 1999) and
[High-Speed Interface Layout Guidelines](https://www.ti.com/lit/pdf/spraar7) (SPRAAR7J, 2023);
IPC-2141A, *Design Guide for High-Speed Controlled Impedance Circuit Boards* (2004).

- **An unbroken reference under every fast track**, since the return runs in the plane beneath it: no
  fast signal over a split, slot or gap. Where a signal via moves the return to another plane, a ground
  via beside it (SPRAAR7J: symmetric, within 200 mil, closer better). Where the reference changes from a
  ground plane to a power plane, or a split cannot be avoided, a stitching capacitor between the two at
  the crossing (SPRAAR7J: 1 µF or less, as close as it can go).
- **The plane kept whole.** The anti-pads round a dense row of vias (a BGA's fan-out, a connector's pins)
  can merge into one slot across it: look at that layer's copper plot and space the vias so the webs
  between them survive. A pour necked down to a strip between parts, or an island held by one via, is no
  plane: widen the neck, stitch the island or remove it. On a two-layer board the plane is the other
  side's pour: a track cut into it under a fast signal is short and runs along the signal, not across.
- **Ground pours stitched together** with vias at a pitch well under λ/10 of the highest frequency of
  concern, λ taken in the board's dielectric (λ = c / (f·√εr)): a clock's harmonics, a digital edge's
  bandwidth (about 0.35 / rise time, Bogatin), an RF carrier. At 2.4 GHz on FR-4 (εr about 4.3) λ is some
  60 mm, so well under 6 mm. Stitch an unstitched finger or island of pour at both ends, or delete it.
- **Controlled impedance from the fab's stackup calculator** for the actual stackup, never a width that
  worked elsewhere: the track's width, and the gap to any pour beside it on its own layer, which lowers
  its impedance and so stays constant along the run. Set them in a netclass.
- **A differential pair's width and gap** from the same calculator, as the netclass's `diff_pair_width`
  and `diff_pair_gap` (the `.kicad_pro`). The impedance is the interface's: USB 2.0 90 Ω differential (the
  USB 2.0 Specification allows ±15 %; SPRAAR7J asks 81–99 Ω), Ethernet's MDI 100 Ω ±10 % (TI's
  [Ethernet PHY PCB Design Layout Checklist](https://www.ti.com/lit/pdf/snla387), SNLA387), LVDS 100 Ω
  (TIA/EIA-644-A; TI's [LVDS Owner's Manual](https://www.ti.com/lit/pdf/snla187), 4th ed., SNLA187). The
  PHY's or transceiver's datasheet wins.
- **The two legs together**: parallel at the one gap, symmetric round bends and pads, on one layer, with
  equal via counts placed side by side, and skew within the interface's budget (SPRAAR7J: 50 mil within
  a USB 2.0 pair), tuned with a serpentine near the end where the mismatch arises. Headless KiCad has no
  pair router or length tuner: write the pair as two offset copies of one centre path, and any tuning
  bumps as geometry too.

## A property check

Save it beside the board and run it with `cad run layout_checks.py board.kicad_pcb`. It reads the saved
board and prints what breaks the method: segments off the 45° grid, two-pad nets much longer than the
straight line between their pads, and tracks too narrow for their current.

```python
import math
import sys
from collections import defaultdict

from cad import kicad_pcb
from kicode.board_types import ArcTrack
from kicode.proto.board.board_types_pb2 import BoardLayer
from kicode.util.units import to_mm

with kicad_pcb.edit(sys.argv[1] if len(sys.argv) > 1 else "board.kicad_pcb") as b:  # changes nothing
    tracks = b.get_tracks()
    pads = defaultdict(list)  # each net's pad centres, mm
    for footprint in b.get_footprints():
        for pad in footprint.definition.pads:
            if pad.number and pad.net.name:
                pads[pad.net.name].append((to_mm(pad.position.x), to_mm(pad.position.y)))

# 1. Octolinear: every straight segment runs at a multiple of 45 degrees (arcs excluded). On a board
# whose parts are turned to their place (a ring of LEDs on a round board), measure a part's escapes
# against its own rotation instead.
off_angle = []
for track in tracks:
    if isinstance(track, ArcTrack):
        continue
    (x0, y0), (x1, y1) = (to_mm(track.start.x), to_mm(track.start.y)), (to_mm(track.end.x), to_mm(track.end.y))
    angle = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 45
    if min(angle, 45 - angle) > 0.5:
        off_angle.append((track.net.name, BoardLayer.Name(track.layer), (round(x0, 2), round(y0, 2))))
print(f"{len(off_angle)} segment(s) off 45-degree steps", off_angle[:5])

# 2. Detours: a two-pad net's copper length against the straight line between its pads.
length = defaultdict(float)
for track in tracks:
    length[track.net.name] += to_mm(track.length())
for net, at in pads.items():
    straight = math.dist(*at) if len(at) == 2 else 0
    if straight > 1 and length[net]:  # pads 1 mm or more apart
        ratio = length[net] / straight
        if ratio > 1.6:
            print(f"detour: {net} is {ratio:.1f}x its straight line")

# 3. Width for current (IPC-2221, outer layers, 10 C rise, 35 um copper): I = 0.048 * dT^0.44 * A^0.725.
def amps(width_mm, rise_c=10.0, copper_um=35.0):
    area_mil2 = (width_mm / 0.0254) * (copper_um / 25.4)
    return 0.048 * rise_c ** 0.44 * area_mil2 ** 0.725

needs = {"+5V": 1.0, "GND": 1.0}  # amps, from the circuit: fill in per net
for track in tracks:
    width = to_mm(track.width)
    if track.net.name in needs and amps(width) < needs[track.net.name]:
        print(f"narrow: {track.net.name} {width} mm carries {amps(width):.2f} A < {needs[track.net.name]} A")
```

Grow it with the board's own properties as they come up, each measured from the open `Board`
([checks](checks.md#read-it)), every threshold from the board's netclasses, its `.kicad_pro` rules and
the datasheets, never a built-in number:

- each IC pin to the part serving it, pad to pad: a capacitor near another capacitor but far from its pin;
- a decoupler the wrong way round: its ground pad nearer the pin than its supply pad;
- a via site beside each small part's ground pad, free of other nets, and a lane out of each pin front,
  straight or at 45°, each sized as [placement](placement.md#keep-every-pad-reachable) says;
- a crystal's two gaps to its pins, and their difference;
- an RF or filter chain, link by link, with each shunt's branch length from the line;
- the ground under each fast net: points along its tracks inside a fill of the ground zone on the layer
  that references it (checks' `inside`; the fills are KiCad's, so refill and save first);
- each pair's skew (the difference of its legs' `track.length()`), its legs' via counts, and the gap from
  one leg's points to the other, edge to edge, which stays at the netclass's where the pair runs coupled
  and opens only at the pads.

The script adds to KiCad's DRC and ERC, which stay the rule checks and run every step; it replaces neither.
