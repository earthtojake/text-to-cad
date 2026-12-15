# router

A PCB router for the KiCad samples here: copper for the connections a plan names, written into the board a
`kicad_pcb.edit` block has open. It is example code the samples share, not part of cad: it was cad's
`cad.kicad.route` until 0.12, and goes on here while it matures. `eurorack_lfo` routes its board with it
(`scripts/board_03_route.py`).

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # models/electronics, from a sample's scripts/
from router import route

from cad import kicad_pcb

with kicad_pcb.edit("board.kicad_pcb") as b:
    routed = route(b, [{"net": "/CLK", "layers": ["F.Cu"]}, ("U1.3", "C4.1")], layers=["F.Cu", "B.Cu"], via_cost=2)
print("\n".join(routed.human_lines()))
```

Run the script with `cad run`, which gives it KiCad (the script's own `kicad_pcb.edit` names the kicad
integration). The plan is a list, in order: a net, a pair of pads, or a dict of either with `layers` (required,
in the entry or the call), `width`, `clearance`, `vias` and `via_cost` (`route.py` says each). It routes only what
the plan names, round everything on the board, by the board's own rules (netclasses, the board's minimums, the
custom rules it can keep), moves and deletes nothing, and writes the tracks and vias in one commit; the block's
save writes the file. A connection it cannot route is said by name with what walls it in, and the rest go on.

How: the board is read through KiPy (`board.py`: every pad by its padstack, track, via, keep-out, hole,
graphic, text and the outline, as exact shapes, a TrueType text by KiCad's own outline of it), a clearance field
is made on a grid (`field.py`), each connection is searched octolinear with vias between layers (`search.py`),
pulled tight and checked exactly (`tighten.py`), in the plan's order (`plan.py`). numpy and the standard library;
its arithmetic is IEEE-754 alone (`geometry.py`), so the same board and plan give the same copper on any computer.

Limits: no differential pairs (a net KiCad pairs by name is refused), no length, skew or track-angle rule, no
choice of what to route or in what order; a pour is neither an obstacle nor a connection (refill after); a
custom rule with a condition is a warning, a `disallow` or an `assertion` refuses the board; a region past its
memory (600 MB) is narrowed or refused. A rectangle's rounded corners, a text box's or table cell's text, and
a dimension are taken as large as KiCad's own bounding box of them or larger, never smaller. No test holds it:
KiCad's DRC of the board it routed is the check.
