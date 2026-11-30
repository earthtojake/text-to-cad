# shared

Code the KiCad samples here share, example code, not part of cad. A script puts `models/electronics` on its
path (`sys.path.insert(0, str(Path(__file__).resolve().parents[N]))`, N its depth below it) and imports it.

- `facts.py`: what the checks and build steps measure of a board, read through KiPy in an edit that changes
  nothing (`with kicad_pcb.edit(path) as b: board = facts.read(b)`): parts, pads, tracks, vias, pours, rule
  areas, holes, graphics, the outline and the nets, in millimetres; `schematic_pins(path)`, each symbol pin's
  net from KiCad's own netlist (`cad run kicad-cli sch export netlist --format kicadxml`); `inside`, the
  even-odd test.
- `sexpr.py`: KiCad's S-expressions read and written as text, for the scripts that copy a project's libraries
  from KiCad's stock ones and write schematic sheets.

The router is its own folder, [`../router`](../router/README.md).
