skill: pcb
fixtures: models/electronics/usb_uart/usb_uart.kicad_pcb -> usb_uart.kicad_pcb, models/electronics/usb_uart/usb_uart.kicad_pro -> usb_uart.kicad_pro, models/electronics/usb_uart/usb_uart.kicad_dru -> usb_uart.kicad_dru, models/electronics/usb_uart/fp-lib-table -> fp-lib-table
seed: pcb_place

## Request

usb_uart.kicad_pcb is my USB-to-serial board (the KiCad project and rules are beside it). I was shuffling parts around and C3, the 1 µF cap on the CH343's 3.3 V output, ended up down by the bottom edge with its tracks gone. Put it back right beside the pin it decouples, wire it up again, and make sure the board still passes DRC. Please don't move anything else.

## Expect

`skill_ab/grade.py pcb-place WORK`: C3's +3V3 pad within 3 mm of U1.6, the pin it decouples (pad centres, the skill's decoupling guide); DRC no worse than the unseeded usb_uart (no error kind counts more, 0 unconnected: C3 wired); every part but C3 where it was (0.01 mm, rotation, side); every pad on its original net. Seeded: C3 moved from (17.35, 8.95) to (25, 15), 8.5 mm from U1.6, its two +3V3 tracks, its GND stub and that stub's via removed, pours refilled.
