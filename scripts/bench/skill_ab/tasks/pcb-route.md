skill: pcb
fixtures: models/electronics/pi_servo_hat/pi_servo_hat.kicad_pcb -> pi_servo_hat.kicad_pcb, models/electronics/pi_servo_hat/pi_servo_hat.kicad_pro -> pi_servo_hat.kicad_pro, models/electronics/pi_servo_hat/pi_servo_hat.kicad_dru -> pi_servo_hat.kicad_dru, models/electronics/pi_servo_hat/fp-lib-table -> fp-lib-table
seed: pcb_route

## Request

pi_servo_hat.kicad_pcb is my Raspberry Pi servo HAT (project and rules beside it). I deleted the RXD trace by mistake while tidying up: it goes from the Pi header through R4 to U2. Can you route it again so it looks like the rest of the routing on the board? Keep everything else exactly as it is, and it has to pass DRC.

## Expect

`skill_ab/grade.py pcb-route WORK`: RXD has copper and no unconnected item (J1.10, R4.1, U2.4 joined); DRC no worse than the unseeded pi_servo_hat; RXD's copper under 1.3x the shortest tree through its pads (the board's other signals are); no part moved; every pad on its net; every track and via of every other net exactly as it was. Reported, not graded: RXD's segments off 45 degrees, its layers and vias. Seeded: all five RXD tracks removed, pours refilled.
