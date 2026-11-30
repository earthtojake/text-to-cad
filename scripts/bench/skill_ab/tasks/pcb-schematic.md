skill: pcb
seed: pcb_schematic

## Request

divider.kicad_sch is a little divider I'm drawing in KiCad: the divider on the root sheet, and a Load sheet it feeds. On the Load sheet, add a 10k bleed resistor, R4, across C1 (from the sheet's input to ground) so the cap discharges when the input goes away. ERC should stay exactly as it is now, and the sheet must still read cleanly: nothing drawn on top of anything else. Show me how the Load sheet looks when you're done.

## Expect

`skill_ab/grade.py pcb-schematic WORK`: a symbol R4 of value 10k on /Load/, one pin on /MID (the Load sheet's IN) and the other on GND (KiCad's netlist, `cad run kicad-cli sch export netlist`); every other pin on the net it was on; ERC no worse than the original (no error or warning kind counts more); R4's body clear of every other symbol's body, every wire, label, junction and no-connect on /Load/ (measured from the saved file). Reported, not graded: R4's fields and the new wires over the sheet's other symbols, and KiCad's plot of /Load/ (`cad run kicad-cli sch export png`) for a human look.
