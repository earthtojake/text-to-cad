skill: pcb
fixtures: models/electronics/pi_servo_hat/pi_servo_hat.kicad_pcb -> pi_servo_hat.kicad_pcb, models/electronics/pi_servo_hat/pi_servo_hat.kicad_pro -> pi_servo_hat.kicad_pro, models/electronics/pi_servo_hat/pi_servo_hat.kicad_dru -> pi_servo_hat.kicad_dru, models/electronics/pi_servo_hat/fp-lib-table -> fp-lib-table

## Request

Add two GND stitching vias in here, to tie the top and bottom ground pours together.

File: pi_servo_hat.kicad_pcb
References:
pi_servo_hat.kicad_pcb#F.Cu@x27y18..x34y26
Snapshot JSON (cad kicad_pcb snapshot --annotation):
```json
{"input":"pi_servo_hat.kicad_pcb","jobs":[{"camera":{"position":[30.25,-21.75,40],"target":[30.25,-21.75,0],"up":[0,1,0],"orthographicHalfHeight":10},"display":{"mode":"copper","side":"top","poured":true,"active":"F.Cu","others":"dimmed","zones":0.6,"tracks":1},"outputs":[{"path":"/tmp/cad-quick-edit-vamx3ny8/pi_servo_hat-1-current-view.png","label":"current view","width":1600,"height":1000}]}],"references":["#F.Cu@x27y18..x34y26"]}
```

## Expect

`skill_ab/grade.py pcb-pick-area WORK`: exactly two new vias, both GND, centres inside x 27..34, y 18..26; each joined to the GND pour on F.Cu and on B.Cu in the saved fills (points of its annulus inside a GND fill on each layer); DRC no worse than the board as laid out (no error or warning kind counts more: no clearance, no unconnected, no dangling via); every other track, via and part exactly as it was. The box's centre (30.5, 22) is on +3V3 (F.Cu, x 30.5) and DATA crosses it on B.Cu (x 29.4), which an area on F.Cu does not list; the free room is x 31.2 to 34 and a strip at x 27.6 to 28.8. The request is the message the viewer's Quick Edit sends, its packet drawn by `cad kicad_pcb snapshot --job`.
