# The KiCad port's parity harness

`lib/kicad` makes a KiCad board's and a schematic's plot payload from the files' text, a port of the engine's
`cad.engine.formats.kicad`. Here is what holds it to the engine, all of it written by the engine's
`tests/python/packages/cad/test_kicad_plot_parity.py`, which fails when any file here is not what the engine
now makes:

- `fixtures/<name>/`: a fixture's KiCad files (from `tests/python/support/kicad_plot_fixtures.py`: the boards
  `blinky`, `look`, `parts`, `legacy`, the schematics `divider` and `busses`) and the engine's payload of each
  case in `fixtures/index.json`; `board.parity.test.js` and `schematic.parity.test.js` hold the ports to them
  by `payloadEqual.js`'s rule (the same structure and key order, every number the same double);
- `sexpr.parity.json`, `names.parity.json`, `geometry.parity.json`: the engine's trees of every fixture file
  and its answers for the reader, the naming and text variables, Python's arithmetic and the geometry, to the bit.

Rewrite them after a change to the engine or a fixture:

```sh
.venv/bin/python -m tests.python.packages.cad.test_kicad_plot_parity --write
```

`compare.mjs` runs one file through the port against a payload of the engine's;
`scripts/bench/kicad_plot_parity.py` runs it over the sample boards, by hand.
