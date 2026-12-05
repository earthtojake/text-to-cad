# Place the parts

Read this for [layout](layout.md)'s third step: where each part goes, how a move is written, and how a
placement is checked. Placement settles most of what routing can do: no track repairs a large loop or an
unreachable pad afterwards.

## Contents

- [Decide where each part goes](#decide-where-each-part-goes)
- [Keep every pad reachable](#keep-every-pad-reachable)
- [Move, then check](#move-then-check)

## Decide where each part goes

Every rule here serves a small current loop, a short sensitive connection, or a pad a track can still
reach. Where a rule and that purpose disagree on a board, follow the purpose. The datasheet's layout notes
and the vendor's reference layout outrank both: when they call for a ground pad joined to a single pin, a
via that reaches only one layer, or a length limit, that is a requirement.

Read the schematic first ([its netlist](schematic.md#read-it)): for each part, note what it does and which
pin or part it is there for. Where a pin is on the package comes from the board's pads (the footprint's
`definition.pads`), never from how the sheet draws the symbol. Place only the schematic's parts: a ferrite,
a capacitor or a via pattern that the schematic and the vendor's reference design both lack is not yours to
add. A choice the documents do not settle is yours: decide, say that you inferred it, and go on.

Rank the connections by how little length each bears, and place in that order, so the shortest get the
room at the pins first:

1. What the mechanics fix: connectors, buttons, LEDs, mounting holes, an antenna and its keep-out, anything
   the enclosure locates. These go first and are locked. A horizontal connector sits at a board edge with
   its mating face out over it: check it in a GLB export opened in the viewer (`cad export
   board.kicad_pcb tmp/board.glb`).
2. What the vendor fixes, and the high-frequency paths: an RF network, a regulator's hot loop, a ground
   tied to one pin.
3. Decoupling and filter capacitors, each at its own pin with its supply pad the nearer one, even if a
   neighbour's escape must then bend or take a via. With a capacitor for every supply pin, each pin gets its
   own, on whichever side of the package it is; with fewer, neighbouring pins share as the vendor groups them.
4. Crystals and their load capacitors.
5. Bulk capacitors, ferrites, series resistors and pull-ups: close to the part each serves, clear of the
   above.
6. Everything that tolerates distance.

Keep the parts on one side, and ask the person before putting any on the other.

A large IC's position and rotation follow from where its pins have to go: those wired to a fixed part (a
connector, the RF port) face that part, those whose tracks leave the area face the edge they leave by, and
those with local parts face room for them. Score all four rotations and keep the best. The distance to a
fixed part is the length of what sits between: an RF pin is its matching network's length from the port.
When the network does not fit, move the IC rather than stretch the links between its parts; if the IC has
to stay where it is, keep the network together, take the extra length in the port's track, and say so.

When a part that must be close cannot reach its pin, move what holds the space and tolerates distance (a
bulk capacitor, a resistor, a crystal, the IC itself), never the close part. Parts competing for one region
(round a regulator, at neighbouring pins) are placed as one group, and the orders compared. Before a
critical part gives up its place at the pin, measure two or more other arrangements (the part turned, the
part on a neighbour's far side, two parts at adjacent pins exchanged) and keep whichever has the smallest
worst gap with a way out left for every pad. Report what could not be satisfied, and why.

Where it most often goes wrong:

- **Two parts at adjacent pins.** Each can sit in line with its own pin, beside the other, only if the two
  courtyard widths together are at most twice the pin pitch. Otherwise stagger them, set one a part's
  length further out, or give the nearer place to the other pin.
- **A switch pin beside the regulated pin**, usual where the DC/DC converter is inside the IC. The inductor
  joins the two, and the output capacitor belongs at the regulated pin. Laid along the pin row, the
  inductor keeps both pads near their pins; turned across it, it pushes its output pad, and the capacitor
  behind that, away.
- **A matching network.** The series parts go in schematic order along a single line between the RF pin
  and the port, each shunt's signal pad on that line in a gap between them: put a shunt next to a series
  pad instead and it wants a branch track back to the line, which the part values never allowed for. A
  ground the vendor ties to one pin or one layer still wins: put the ground pad there, bring the signal pad
  as near the line as the courtyards let it, and report the branch. Count the gaps before fixing how far
  the IC sits from the port.
- **A two-pad part across two pins** (a crystal, a flying capacitor). Each pin's track adds to its load
  capacitance, so keep the two gaps close to equal: rotate, mirror or slide the part to even them,
  trading a little length for balance, not much. A crystal with four pads has its signal pads on a
  diagonal, so measure all four rotations.
- **A row of capacitors with a part beyond it.** Its tracks need a gap through the row: leave one while
  placing the row.

## Keep every pad reachable

Every size here comes from the board's own rules ([where they live](board-api.md#design-rules)), never
from habit, and every position from pad coordinates (each pad's `position` and the courtyard, from KiPy's
`Board`: [checks](checks.md#read-it)): a
position judged from a plot is easily a few tenths of a millimetre out, half a small part.

- **A channel** wherever a track passes between parts: a track's width and a clearance each side.
- **A clear front** before each fine-pitch row, deep enough for its tracks to spread before they turn.
  Keep a part out of the front of any pin it has no connection to, unless the pin can still leave at 45°.
- **A via site** next to the ground pad of every decoupler, crystal and shunt that returns to a plane: a
  via's diameter plus its clearance to other nets. If the vendor joins that pad somewhere else, add no via.
- **Courtyards apart.** Touching passes DRC; wherever a track or a via has to go between two parts, leave
  it a gap.
- **In line with the pin, not across the row,** so both neighbours keep a straight way out.

Where an escaping track and a short critical connection compete for one space, the critical part stays:
say what the escape needs instead (a bend, a via, another edge).

## Move, then check

Move each group in one `kicad_pcb.edit` block: position and rotation set on the footprints read back from
the board and sent with `b.update_items(...)`, and a change of side with `b.flip_items(...)`, KiCad's own
flip, which mirrors pads, courtyard and graphics to the other side, only for a part not on that side
already. Never set a footprint's layer by hand.

**On the back** a part keeps KiCad's orientation: its pads are its library footprint's mirrored top to
bottom (each local y negated), then turned by its orientation. So 0 on the back is the library footprint
upside down (a SOT-23's pin 1 at the bottom left), and `flip_items` leaves a part that was at θ on the
front at 180° − θ, mirrored left to right as seen from the front. For a back part that reads as the front
part at θ seen through the board, flip it and set 180° − θ; read the pads back to check.

**A footprint's own zones** (a module's antenna keep-out, a jack's) are moved twice by KiPy's position
setter: KiCad hands their outlines over in the footprint's frame, and KiPy shifts them by the move all the
same, so the keep-out lands off the part and keeps nothing out. DRC says at most `lib_footprint_mismatch`.
Keep each outline as it was across the move; KiCad then places it with the footprint (a turn and a flip
are right):

```python
from copy import deepcopy
from kicode.board_types import Zone
from kicode.geometry import Angle, Vector2

def place(footprint, x_mm, y_mm, degrees):
    zones = [item for item in footprint.definition.items if isinstance(item, Zone)]
    outlines = [deepcopy(zone.proto.outline) for zone in zones]
    footprint.position = Vector2.from_xy_mm(x_mm, y_mm)
    footprint.orientation = Angle.from_degrees(degrees)
    for zone, outline in zip(zones, outlines):
        zone.proto.outline.CopyFrom(outline)
```

A zone already off its part goes back to its library footprint's outline, in the footprint's frame: each
point as the library has it, its y negated on the back (KiCad's flip mirrors it), never turned and moved
onto the board by hand, which KiCad then places a second time.

**A nanometre off.** `Vector2.from_xy_mm` and `from_mm` truncate, so 8.2 mm is saved as 8.199999: compare
what you read back within a tolerance. KiPy turns a footprint's pads, fields and drawings itself. A turn
by a multiple of 90° is exact, as are a move and KiCad's flip; any other angle rounds each to the
nanometre, and after several such turns some stay 1 nm off (`3.169999`) even with the part turned back.
DRC then warns `lib_footprint_mismatch` ("does not match copy in library") on a footprint nobody changed.

After each group:

- **DRC.** `cad kicad drc board.kicad_pcb`: clear all courtyard, clearance and board-edge errors.
  Until the board is routed, unconnected items are normal.
- **Your own measurements.** A check script reading the saved board measures each pin to its part,
  each ground pad's via site and each crystal's gaps ([layout's list](layout.md#a-property-check)).
- **The ratsnest**, DRC's unconnected items, each a line between two pads
  ([SKILL.md](../SKILL.md#check-each-change)), read against the parts' plot. A line that must cross a
  pad row, or ends at a pad walled in by parts, is a lane still to open.

Routing shows where lanes run short, so expect to move parts again. A routed part moved leaves its tracks
and vias where they were, and those now cross other pads (`shorting_items` at the next DRC): delete its
nets' copper round it before the move (`b.remove_items(...)`), and route them again after.

A placement that passes these checks has its distances, order and lanes right. It does not tune an RF
match or prove a regulator stable or a clock within its budget, and a placement that was hard to reach
does not show the board unroutable.
