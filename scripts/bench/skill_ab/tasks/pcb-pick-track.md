skill: pcb
fixtures: models/electronics/servo_power/servo_power.kicad_pcb -> servo_power.kicad_pcb, models/electronics/servo_power/servo_power.kicad_pro -> servo_power.kicad_pro, models/electronics/servo_power/servo_power.kicad_dru -> servo_power.kicad_dru, models/electronics/servo_power/fp-lib-table -> fp-lib-table
seed: pcb_pick_track

## Request

This track runs too close to this pin for my liking. Reroute just this one segment so it clears the pad by at least 0.5 mm, and leave the rest of the net alone.

File: servo_power.kicad_pcb
References:
servo_power.kicad_pcb#track:7a3e5f0c-2b91-4d6a-9c1e-5f2d8b4a6e13
servo_power.kicad_pcb#J5.5
Snapshot JSON (cad kicad_pcb snapshot --annotation):
```json
{"input":"servo_power.kicad_pcb","jobs":[{"camera":{"position":[21.1875,-6.8125,32.5],"target":[21.1875,-6.8125,0],"up":[0,1,0],"orthographicHalfHeight":8.125},"display":{"mode":"copper","side":"top","poured":true,"others":"shown","zones":0.6,"tracks":1},"outputs":[{"path":"/tmp/cad-quick-edit-rmt1032j/servo_power-1-current-view.png","label":"current view","width":1600,"height":1000}]}],"references":["#track:7a3e5f0c-2b91-4d6a-9c1e-5f2d8b4a6e13","#J5.5"]}
```

## Expect

`skill_ab/grade.py pcb-pick-track WORK`: the named +3V3 diagonal (20.7, 7.25) to (23.75, 4.2), seeded 0.25 mm from J5.5's pad, is gone or moved; every +3V3 track clears J5.5's pad by 0.5 mm or more (edge to edge, from the pad's polygon); the other +3V3 tracks (the run from (16.5, 7.25) to (20.7, 7.25), the stub into J5.4, the rest) exactly as they were; the new +3V3 copper 0.5 mm wide like the segment it replaces; no other net's copper, no part and no pad's net changed; DRC no worse than the board as laid out (0 unconnected). Reported: the new segments, their vias and any off 45 degrees. The request is the message the viewer's Quick Edit sends, its packet drawn by `cad kicad_pcb snapshot --job`.
