# Schematic renderer fixtures

`schematic.plot.json` is a schematic's plot payload with every sheet, as the page's KiCad reader makes it (schema
version 4, `@cad/core`'s `docs/plot-payload.md`): the reader's golden of the schematic `divider` (`@cad/core`'s
`lib/kicad/harness/fixtures/`, the test schematic of the Python suite, `tests/python/support/kicad_schematic.py`, in
KiCad 9's format), so the tests need neither KiCad nor a schematic, nor the reader. Two A4 pages, each on KiCad's drawing sheet (its frame and title block, as the reader draws
it), and the hierarchy's `schematic` index, which the suites hand to the view a sheet at a time in the reader's place:

- the root sheet `/` (`divider.kicad_sch`, page 1): `R1` and `R2` (10k) from `+5V` to `GND`, the `MID`
  node (a junction, the local label `MID`) running to the pin `IN` of the sheet `Load` at
  (127, 57.15), 31.75 x 19.05; `J1` on the global label `VOUT` and a second `GND`;
- the sheet `/Load/` (`load.kicad_sch`, page 2): `C1` (100n) on `IN` and `GND`, `R3` (1k) on `VOUT`, its
  pin 2 under a no-connect (`unconnected-(R3-Pad2)`).

`SchematicRenderer.test.tsx` and `SchematicRenderer.browser.test.mjs` serve it a sheet at a time, as the
reader plots one a page names.

Write it again with the reader's other goldens, after a change to the reader or to the schematic, and read the
diff (`--check` says whether it is current; `scripts/test/test-js.sh` runs that with @cad/core's suite):

```sh
node scripts/generated/kicad-goldens.mjs
```
