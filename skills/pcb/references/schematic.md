# Read and check the schematic

Read this to read, look at, check or edit a schematic (`.kicad_sch`), to carry it into the board, and to hold
the board to it.

## Contents

- [Read it](#read-it)
- [References](#references)
- [Look at it](#look-at-it)
- [Check it](#check-it)
- [Edit it](#edit-it)
- [Into the board, and back](#into-the-board-and-back)

## Read it

What connects to what is KiCad's netlist of the saved files, the whole hierarchy from any sheet:

```bash
cad run kicad-cli sch export netlist --format kicadxml -o tmp/board.xml board.kicad_sch
```

```python
import xml.etree.ElementTree as ET

netlist = ET.parse("tmp/board.xml").getroot()
for sheet in netlist.iter("sheet"):                  # each sheet: its path ("/", "/Power/"), page, file
    print(sheet.get("name"), sheet.get("number"), sheet.findtext("title_block/source"))
pins = {(node.get("ref"), node.get("pin")): (net.get("name"), node.get("pintype"))
        for net in netlist.iter("net") for node in net.iter("node")}
print(pins["U3", "7"])                               # a pin: its net and electrical type
print([pin for pin, (net, _) in pins.items() if net == "/Power/VBUS"])  # a net, by KiCad's name: its pins
for comp in netlist.iter("comp"):                    # each part, all its units in one
    fields = {field.get("name"): field.text for field in comp.iter("field")}
    print(comp.get("ref"), comp.findtext("value"), comp.findtext("footprint"), fields.get("MPN"),
          comp.find("sheetpath").get("names"))
```

Export it again after each change. Its parts leave out power symbols, and its nets are named as the board
names them: a local net carries its sheet's path (`/Power/VBUS`), a pin on nothing has a net of its own
(`unconnected-(R3-Pad2)`), and a pin with a no-connect flag reads `passive+no_connect`. Pin names are in
each `libpart`'s pins (`num`, `name`, `type`); a node's `pinfunction` can differ (`Pin_1_1` for `Pin_1`).

Where things are on the page is KiPy's open `Schematic`, in a `kicad_sch.edit` block that changes nothing
([edit it](#edit-it)): `s.get_hierarchy()` (each sheet's `name`, `page_number`, `filename`; its `path` is
uuids), `s.get_symbols()` (every sheet's units: `reference`, `value`, `unit`, `position`, and
`definition.pins`' `number`, `name` and `electrical_type`, in the symbol's own frame), `s.get_lines()`,
`s.get_labels()` (`text.value`), `s.get_junctions()`, `s.get_no_connects()`: nanometres on each sheet's
page, y down. `s.get_netlist()` names the nets and lists no pins.

## References

A schematic reference names what a board reference names where both hold it, so one cross-probes
the other:

| Reference | Names | Find it |
| --- | --- | --- |
| `#U3` | a part, every unit of it | the netlist's `comp` `U3`; each unit placed, the `s.get_symbols()` whose `reference` is `U3` |
| `#U3.7` | its pin 7: the board's pad 7 | the netlist's `node` `U3` pin `7`, inside its `net`; on the page, that symbol's `definition.pins` |
| `#net:/Power/VBUS` | a net, by KiCad's name (the board's) | the netlist's `net` of that name and its nodes; its labels among `s.get_labels()` |
| `#sheet:/Power/` | a sheet, by its path | the netlist's `sheet` of that name (page, file); in KiPy, the `s.get_hierarchy()` sheet of that name |
| `#wire:<uuid>` | a wire, by the uuid KiCad saved it with; so `#bus:`, `#label:`, `#junction:`, `#no_connect:`, `#bus_entry:`, `#symbol:` (one unit) | `s.get_items_by_id(KIID(value=uuid))`; KiPy gives no item's net: a label's text names it |

## Look at it

```bash
cad run kicad-cli sch export png -e -n --dpi 600 -o tmp/sheets/ board.kicad_sch
cad run python -c "
import sys
from PIL import Image
page = Image.open(sys.argv[1])
left, top, right, bottom = page.getbbox()                 # what the sheet draws
sheet = Image.new('RGBA', page.size, 'white')
sheet.alpha_composite(page)
sheet.crop((left - 60, top - 60, right + 60, bottom + 60)).save(sys.argv[2])
" tmp/sheets/board-Power.png tmp/power.png
```

The export writes every sheet of the hierarchy, each its own whole page, and prints each
file's name: the root's `board.png`, a sheet's `board-<sheet name>.png`. `--pages 2` writes page 2
alone; a sheet's page is its `number` in the netlist ([read it](#read-it)), or its `page_number` in KiPy's
`s.get_hierarchy()`.
`-e` leaves the drawing sheet out and `-n` the paper, so the crop keeps what the sheet draws, on white;
a page whole at the default 300 dpi is too small to read. The netlist proves the connections, the
picture that a person can read them: after an edit, look at each sheet changed and redraw until nothing
overlaps or runs long.

## Check it

```bash
cad kicad erc board.kicad_sch --json
```

KiCad's electrical rules check on the whole hierarchy, every finding with its sheet and where it is on that
sheet's page. It exits 1 on errors; warnings are said. Beside KiCad's own findings:

- `pin_on_wire_span`, `wire_end_on_wire_span` (warnings, the check's own): a pin's end that is joined some
  other way too (a wire ending on it, a label, another pin), or a wire's end, lying on another wire's span
  with no junction there. KiCad joins them, and its ERC and the board comparison both pass, so a wire drawn
  past a pin on its way elsewhere shorts the pin into that wire's net (a transistor's drain onto its
  supply). Each names the pin (`#Q1.3`) or the wire's end, and the wire it lies on (`#wire:<uuid>`), in
  `items`. Route the wire clear of the pin's end; where the join is meant, place a junction on it. A pin
  whose one connection is a straight wire across it is no finding: KiCad saves a rail drawn to each of a
  row of pins that way.
- `bus_to_bus_conflict`: two buses joined whose names share no member. KiCad still joins their members by
  index (`D3` meets `Q3`), so rename one to say what it is.
- `libraries_not_checked` is a note, not a finding: the check runs KiCad with private settings, so it sees a
  project's own `sym-lib-table` and `fp-lib-table` and no global table ([SKILL.md](../SKILL.md#setup)).
  `lib_symbol_issues` saying a library "was not found" at a stock path is a row naming a stock library
  with no KiCad installed: copy the library into the project.

A clean ERC says no rule broke, not that each pin is on the net the circuit means. Read the pins of each
driver, regulator and connector back from the netlist (`pins["Q1", "3"]`, the pins on `/Power/VBUS`,
[above](#read-it)) against the circuit you meant.

## Edit it

`with kicad_sch.edit(...) as s:` works as `kicad_pcb.edit` does for a board
([SKILL.md](../SKILL.md#native-files-are-the-source)): `s` is KiPy's open `Schematic` (kicode's
`kicode.schematic.Schematic`), the project's symbol libraries already loaded. A schematic not there yet is
made, with its project. Place a symbol only when its reference is not there yet, so a second run changes
nothing. Run the script with `cad run schematic.py`.

```python
from cad import kicad_sch
from kicode.geometry import Vector2
from kicode.schematic_types import SchematicLine, SchematicLineType

def pin_at(symbol, number):                  # a pin's end on the sheet, for a symbol placed at 0 degrees
    pin = next(pin for pin in symbol.definition.pins if pin.number == number)
    return symbol.position + pin.position    # its definition's frame, y down, unrotated and unmirrored

with kicad_sch.edit("board.kicad_sch") as s:  # any sheet of the project
    placed = {symbol.reference: symbol for symbol in s.get_symbols()}
    for ref, y in (("R1", 50.8), ("R2", 63.5)):
        if ref not in placed:
            placed[ref] = s.place_symbol_from_library("parts:R", Vector2.from_xy_mm(50.8, y), reference=ref)
    if not s.get_lines():
        wire = SchematicLine()
        wire.type = SchematicLineType.SLT_WIRE  # a new line is a graphic, joining nothing, until it is a wire
        wire.start, wire.end = pin_at(placed["R1"], "2"), pin_at(placed["R2"], "1")
        s.create_items(wire)
```

- **Place a symbol with `s.place_symbol_from_library("<library>:<symbol>", position, reference="R1")`**
  (`orientation=`, `unit=` for the rest): KiCad copies the library's symbol, its pins and drawing, into the
  file and keeps its library link. A `SchematicSymbolInstance` made from a library id alone and created
  comes out hollow, with no pins or drawing.
- **Change an item as it was read back**: `s.get_symbols()`, `s.get_lines()`, `s.get_labels()` (and
  `s.for_sheet(sheet)` for a sheet of `s.get_hierarchy()`), sent with `s.update_items(...)`. Make wires,
  labels, junctions and no-connects with `s.create_items(...)`, a group of edits in one commit
  (`commit = s.begin_commit()`, `s.push_commit(commit)`). `s.get_netlist()` says what connects while the
  script runs.
- **A wire's ends must land exactly on a pin's end** (`pin_at` above; turn the pin's offset with the
  symbol's orientation for a turned or mirrored one), a junction or another wire's end.
- **KiCad finds a differential pair by its two nets' names**: matching suffixes, `+`/`-` or `P`/`N`
  (`USB_D+`, `USB_D-`).
- **After redrawing a symbol, prove every pin kept its number, name and type**: compare
  `{(u.reference, p.number): (p.name, p.electrical_type) for u in s.get_symbols() for p in u.definition.pins}`
  before and after. A new symbol's pins
  follow [KLC S4.2](https://klc.kicad.org/symbol/s4/s4.2/): inputs left, outputs right, power at the top,
  ground at the bottom.

Report the liberties taken: a symbol redrawn, a sheet split or merged, a choice the documents left open.

**Libraries.** A symbol is placed from the project's own symbol libraries: the rows of its `sym-lib-table`,
beside the `.kicad_pro` (`${KIPRJMOD}` is that folder). No global library table is there, and a placement
from a library the table does not list fails in one line naming the row to add. A row may name a stock
library (`${KICAD10_SYMBOL_DIR}/Device.kicad_sym`), read in the KiCad the person installed; for a project
that opens anywhere, copy each library a design needs (its `.kicad_sym`) into the project and list it:

```
(sym_lib_table
  (version 7)
  (lib (name "parts")(type "KiCad")(uri "${KIPRJMOD}/parts.kicad_sym")(options "")(descr ""))
)
```

**Fragile on this nightly** (KiCad 10.99 over IPC; check the saved file after each):

- A sheet symbol made over IPC (`create_items(SheetSymbol())`) cannot be saved, whether its file is there
  or not: KiCad looks for the new sheet's file inside a folder named after the root's file, and the edit
  raises with KiCad's words ("failed to save schematic"), every file as it was. Write a hierarchy as text,
  as below, then fill its sheets over IPC.
- Changing a placed symbol's field (`update_items`) can save it on a private copy of its library symbol: a
  `(lib_name "C_1")` beside its `lib_id`, and a `C_1` among the file's `lib_symbols`. Look for `lib_name` in
  the saved file after changing one.

Editing the `.kicad_sch` as text (KiCad's
[file format](https://dev-docs.kicad.org/en/file-formats/sexpr-schematic/)) is the fallback, for what the
API cannot do: keep every `uuid` (references and the board's links to its symbols are made of them), and
give a new symbol its `lib_symbols` entry and its reference in the `instances` entry for its sheet's path.

**A hierarchy.** Each sheet is a block in its parent, written as text with a new uuid, a pin for each
hierarchical label inside, and its page under the root's uuid:

```
(sheet (at 101.6 50.8) (size 25.4 15.24) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)
  (stroke (width 0.1524) (type solid)) (fill (color 0 0 0 0.0000)) (uuid "<new uuid>")
  (property "Sheetname" "Power" (at 101.6 50.1 0) (effects (font (size 1.27 1.27)) (justify left bottom)))
  (property "Sheetfile" "power.kicad_sch" (at 101.6 66.68 0) (effects (font (size 1.27 1.27)) (justify left top)))
  (pin "VIN" input (at 101.6 55.88 180) (uuid "<new uuid>") (effects (font (size 1.27 1.27)) (justify left)))
  (instances (project "<project>" (path "/<root's uuid>" (page "2")))))
```

and the sheet's own file beside the root, `(kicad_sch (version 20250114) (generator "eeschema") (uuid
"<new uuid>") (paper "A4") (lib_symbols) (embedded_fonts no))`. Then fill each sheet in an edit of the
root: `sheet = next(item for item in s.get_hierarchy() if item.name == "Power")`, and
`s.for_sheet(sheet)` places its symbols, wires and its `VIN` hierarchical label. A sheet used twice is two
blocks naming one file, each of its symbols then holding a reference for each block's path in its
`instances`. A symbol written as text whose library symbol `extends` another is embedded in `lib_symbols`
flattened, as KiCad saves it: the parent's units and pins under the child's name, with every property of
the parent's that the child does not set (a lost one is ERC's `lib_symbol_mismatch`).

## Into the board, and back

The board takes its parts and nets from the schematic's netlist. There is no "Update PCB": a schematic
edit reaches the board through the netlist exported from the saved schematic (`cad export
board.kicad_sch tmp/board.net`) and imported in a board's edit. One script does
both, the schematic's block first:

```python
import cad
from cad import kicad_pcb, kicad_sch

with kicad_sch.edit("board.kicad_sch") as s:
    ...                                       # saved at this block's end
(netlist,) = cad.export("board.kicad_sch", "tmp/board.net").written
with kicad_pcb.edit("board.kicad_pcb") as b:
    print(b.import_netlist(str(netlist)).report)  # dry_run=True first, to see what it would change
```

`report` is a property, KiCad's account of what the import changed. The two edits of one project can also
share one `with` line and one KiCad (`with kicad_sch.edit(...) as s, kicad_pcb.edit(...) as b:`), each saved
at its own end, the board's first: the netlist is read from the saved schematic, so import it after the
schematic's block all the same.

An import replaces a footprint only when the netlist names another library footprint for it, so a project
footprint changed in its library keeps its old copy on the board, `update_footprints=True` or not. To
refresh such parts in place (their place, side and nets kept), list the library a second time in the
project's `fp-lib-table` under another name (`lib_refresh`, the same `uri`), import a copy of the netlist
that names them through it (`(footprint "lib_refresh:NAME")`), then import the schematic's own netlist again.

After a layout or a schematic edit, hold the board to the schematic pin by pin: export the netlist as
[above](#read-it), then compare each pad's net in the board with it:

```python
import xml.etree.ElementTree as ET

from cad import kicad_pcb

netlist = ET.parse("tmp/board.xml").getroot()
want = {(node.get("ref"), node.get("pin")): net.get("name") for net in netlist.iter("net") for node in net.iter("node")}
with kicad_pcb.edit("board.kicad_pcb") as b:  # changes nothing
    have = {(footprint.reference_field.text.value, pad.number): pad.net.name or None
            for footprint in b.get_footprints() for pad in footprint.definition.pads if pad.number}
for key in sorted(set(want) | set(have)):
    if want.get(key) != have.get(key):
        print(key, "schematic:", want.get(key), "board:", have.get(key))
```

A part on one and not the other, or a pin on another net, is a change the netlist import has not
carried, or one made on the board alone.

The schematic's other exports: a `.pdf` (every sheet), a folder (`sheets/`) or a `.zip` of its SVGs (a
file per sheet), a `.csv` (its BOM, a line per value, footprint and `MPN`: `Refs` in ranges such as
`C103-C106`, `Value`, `Footprint`, `MPN`, `Qty`, `DNP`). An assembler's BOM is the board's
([manufacturing](manufacturing.md#exports)).
