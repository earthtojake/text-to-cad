# The KiCad reader's goldens

`lib/kicad` makes a KiCad board's and a schematic's plot payload from the files' text: the page's one reader of
either. It began as a port of the engine's Python reader, held to it here until that reader was removed (0.12);
what is here now holds it to what it made then and since:

- `fixtures/<name>/`: a fixture's KiCad files (the boards `blinky`, `look`, `parts`, `legacy`, `extras`, `empty`,
  `far`, `unrouted`, the schematics `divider`, `busses`, `kitchen`, `vintage`, `odd`), edited by hand, and the
  golden payload of each case in `fixtures/index.json`; `board.parity.test.js` and `schematic.parity.test.js` hold
  the reader to them by `payloadEqual.js`'s rule (the same structure and key order, every number the same double);
- `sexpr.parity.json`, `names.parity.json`, `geometry.parity.json`: answers recorded from CPython and the engine's
  Python reader before it went, which nothing writes now: the trees of the fixture files then, and the answers for
  the reader, the naming and text variables, Python's arithmetic and the geometry, to the bit. They hold the
  reader's arithmetic to the Python the goldens were first made with (`builtins.js`, `geometry.js`: their
  deterministic trigonometry and rounding are what the goldens depend on). A fixture file edited by hand has its
  entry in `sexpr.parity.json`'s `trees` taken out with it.

A golden is what the reader made when it was last written. Write them again, after a change to the reader that is
meant to change a payload or after a fixture's change, and read the diff (the board and schematic renderers'
fixtures in `@cad/ui` are written with them):

```sh
node scripts/generated/kicad-goldens.mjs           # write
node scripts/generated/kicad-goldens.mjs --check   # nothing written: exit 1 naming each stale one
```
