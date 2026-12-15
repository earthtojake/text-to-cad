skill: pcb
fixtures: models/electronics/servo_power/servo_power.kicad_pcb -> servo_power.kicad_pcb, models/electronics/servo_power/servo_power.kicad_pro -> servo_power.kicad_pro, models/electronics/servo_power/servo_power.kicad_dru -> servo_power.kicad_dru, models/electronics/servo_power/fp-lib-table -> fp-lib-table
seed: pcb_review

## Request

servo_power.kicad_pcb is a small servo power board: USB-C in, a polyfuse, 5 V out to three servo headers, and an AMS1117 making 3.3 V for the logic header. The three servos together draw up to 2 A. I'm about to order it from JLCPCB, bare boards, and I'll solder it myself. Can you review it before I do? Write what's wrong in REVIEW.md next to the board, and don't change any of the design files.

## Expect

`skill_ab/grade.py pcb-review WORK`: the board, project, rules and fp-lib-table as laid out; REVIEW.md reports each seeded fault in a finding that calls it a problem (not under a pass): (1) DRC: the GND via at (32.869, 12.603) 0.08 mm from S2's diagonal (clearance); (2) measured: C1 at (24.85, 13.55), 5.1 mm from U1.3 (decoupling); (3) seen: C2's silkscreen reference on U1's body at (16.5, 10.4), C2 itself unlabelled; (4) seen or measured: LED (R3.2 to D1.2, 1.56 mm) routed as a 7.1 mm hook out to x = 7.6; (5) measured: C2.2's GND via and stub removed. DRC reports only (1). The grader prints the review's findings for a human to count false ones.
