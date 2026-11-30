# Read and check the saved board

Read this to read a board in a script, to answer a reference the viewer handed you, or to read DRC's
findings as data.

## Read it

A board is read through KiPy's open `Board`, in a `kicad_pcb.edit` block that changes nothing and so
saves nothing:

```python
from cad import kicad_pcb
from kicode.proto.board.board_types_pb2 import BoardLayer
from kicode.util.units import to_mm                  # KiPy's lengths and positions are integer nanometres

with kicad_pcb.edit("board.kicad_pcb") as b:         # changes nothing, so saves nothing
    for f in b.get_footprints():
        print(f.reference_field.text.value, f.value_field.text.value, f.definition.id, BoardLayer.Name(f.layer),
              to_mm(f.position.x), to_mm(f.position.y), f.orientation.degrees)
        for pad in f.definition.pads:                # placed: the board's frame, the part's turn and side applied
            print("   ", pad.number, pad.net.name, to_mm(pad.position.x), to_mm(pad.position.y))
    classes = b.get_netclass_for_nets(b.get_nets())  # every net, the unnamed "" among them
    print({name: netclass.name for name, netclass in classes.items()})
```

```text
J1 PinHeader_1x02_P2.54mm_Vertical Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical BL_F_Cu -15.0 0.0 0.0
    1 VBUS -15.0 0.0
    2 GND -15.0 2.54
...
{'VBUS': 'Default', 'LED': 'Default', '': 'Default', 'GND': 'Default'}
```

Run it with `cad run read_board.py`: it starts KiCad (about a second) and reads the file as it is now, so
read again after an edit. Everything is in the board's frame (y down), in nanometres. Enums are ints:
`BoardLayer.Name(f.layer)` names one, `f.layer == BoardLayer.BL_B_Cu` tests one (`PadType`, `ViaType` from
the same module). What a check reads:

- **Parts**, `b.get_footprints()`: `reference_field.text.value`, `value_field.text.value`, `definition.id`,
  `position`, `orientation.degrees` (-180 to 180: the file's 270 reads -90), `layer`,
  `attributes.do_not_populate`, the fields (each `Field` of `texts_and_fields`: `name`, `text.value`), the
  courtyard among `definition.shapes` (on `BL_F_CrtYd` or `BL_B_CrtYd`), the 3D models (`definition.models`).
- **Pads**, `f.definition.pads`: `number`, `net.name`, `position` (placed on the board, though KiPy's
  docstring calls it relative), `pad_type` (`PT_SMD`, `PT_PTH`), `padstack.copper_layers[0].size`, and
  `symbol_pin.type`, the schematic pin's type (`ElectricalPinType.EPT_POWER_INPUT`, from
  `kicode.proto.common.types.base_types_pb2`; `EPT_UNKNOWN` on a board made without one). Pads sharing a
  number (a shell, a tab, a thermal pad's islands) are one pin: measure over them all. A pad with no number
  is a hole or a paste opening. `b.get_pads()` names each pad's footprint by id alone.
- **Copper**: `b.get_tracks()`, `Track` or `ArcTrack` (`kicode.board_types`): `net.name`, `layer`, `width`,
  `start`, `end` (an arc's `mid`), `length()` (a method; an arc's true length). `b.get_vias()`: `position`,
  `diameter`, `drill_diameter`, `padstack.layers`, `type`. `b.get_zones()`: `net`, `name`, `layers`,
  `priority`, `outline`, and `filled_polygons`, KiCad's fill: each layer's list of `PolygonWithHoles`
  (`outline.nodes`, `holes`, each node's `point`). `is_rule_area()` is a method; a rule area has no net.
- **Nets**: `b.get_nets()` (the unnamed `""` among them), `b.get_netclass_for_nets(nets)`, and
  `b.get_items_by_net(Net(name="GND"))` (`Net` from `kicode.board_types`), everything on one.
- **The rest**: the outline is `b.get_shapes()` on `BL_Edge_Cuts`, its pieces (`BoardSegment`, `BoardArc`,
  `BoardPolygon`, ...) in no order; `b.get_text()` (`attributes.size.y` a text's height, `.x` its width,
  `attributes.stroke_width`); `b.get_dimensions()`; `b.get_design_rules().rules.constraints`;
  `b.get_copper_layer_count()`.

There is no point-in-polygon test for a pour (`b.hit_test` answers false for a zone). Test a fill by the
even-odd rule:

```python
def inside(x_mm, y_mm, polygon):             # a PolygonWithHoles: a zone's fill, or its outline
    crossings = 0
    for line in [polygon.outline, *polygon.holes]:
        points = [(node.point.x / 1e6, node.point.y / 1e6) for node in line.nodes]
        for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
            if (y0 > y_mm) != (y1 > y_mm) and x_mm < x0 + (y_mm - y0) * (x1 - x0) / (y1 - y0):
                crossings += 1
    return crossings % 2 == 1
```

The board in one look is the script above with KiCad's report, `cad run kicad-cli pcb export stats -o
tmp/stats.txt board.kicad_pcb` (`--format json`): size, thickness, narrowest track, clearance and drill, and
the pads, vias, parts and holes counted by kind and side.

What DRC does not establish (decoupling distances, width for current, a pair's geometry, the ground under a
fast net) is measured from the board read this way, each threshold from the circuit, the datasheets and the
stackup: [layout](layout.md#a-property-check) has the script.

## DRC as data

```bash
cad kicad drc board.kicad_pcb --json
```

`findings` are the lines it prints without `--json` (`severity`, `code`, `message`, `location`), and
`measurements.drc` each one as KiCad reported it (`check`, `severity`, `type`, `description`, `at`, `layer`).
Both carry the finding's `items`, each with KiCad's `uuid`, `description` and `pos`, and what the board says
it is: `kind` (track, via, pad, zone, footprint, shape, text, field), `layers`, `net`, `part`, and `ref`, the
reference [below](#references) names (`#track:<uuid>`, `#U3.7`, `#U3`). KiCad reports a copper sliver with no item
and no position: the check finds it again in that layer's saved copper (`at_source: "board"`), and where it
cannot, `note` says why. `cad.kicad.drc(path)` answers the same in a script run with `cad run` (`.ok`,
`.findings`, `.measurements["drc"]`, `.human_lines()`).

DRC checks the copper as saved and refills nothing. A zone outline is not proof of connected copper: a
missing or stale fill says nothing true of what the zone joins, so refill in an edit (`b.refill_zones()`)
and save before trusting the result.

## References

The viewer hands you what the person picked as references, the file then `#` then selectors
(comma-joined, one token). Find each in the open `Board` (`b`, [above](#read-it)): a part by its
reference, `fp = next(f for f in b.get_footprints() if f.reference_field.text.value == "U1")`, and an
item by its uuid, `(item,) = b.get_items_by_id(KIID(value=uuid))` (`from kicode.proto.common.types import KIID`):

| Reference | Names | Find it in KiPy |
| --- | --- | --- |
| `#U1` | a part (footprint) by reference | `fp`, a `FootprintInstance` |
| `#U1.3` | its pad 3 | `[p for p in fp.definition.pads if p.number == "3"]`: one `Pad`, or a shell's several |
| `#net:GND` | a net, everything on it | `b.get_items_by_net(Net(name="GND"))`; its class `b.get_netclass_for_nets(Net(name="GND"))["GND"].name` |
| `#net:GND@x12y8` | that net's copper at a point (a board saved without uuids names copper so) | that net's items at the point, as for `#@x12y8` |
| `#track:<uuid>` | a track or an arc | by uuid: `Track` or `ArcTrack`: net, layer, width, `length()`, `start`, `end` |
| `#via:<uuid>` | a via | by uuid: `Via`: net, `position`, `diameter`, `drill_diameter`, `padstack.layers` (its two ends), `type` |
| `#zone:<uuid>` | a zone, on each of its layers, or a rule area (a keepout) | by uuid: `Zone`, all its layers: net, `layers`, `name`, `priority`, `filled_polygons`; a rule area's `is_rule_area()` is true, its net none |
| `#text:<uuid>` | a board's text, or a footprint's shown field or `fp_text` | by uuid: `BoardText`, or a footprint's `Field` (`name`, `text.value`, `text.attributes`) |
| `#dimension:<uuid>` | a dimension | by uuid: `AlignedDimension` (or `Orthogonal...`, `Radial...`, `Leader...`, `CenterDimension`): layer, `text.value` as KiCad shows it, `start`, `end` |
| `#shape:<uuid>` | a graphic: a `gr_*` or `fp_*` line, rect, circle, arc, poly or curve | by uuid: `BoardSegment`, `BoardRectangle`, `BoardCircle`, `BoardArc`, `BoardPolygon` or `BoardBezier`: layer, its points |
| `#@x12y8` | a point | no call answers it: below |
| `#F.Cu@x12y8` | a point on a layer | the same, kept to the items on that layer |
| `#@x10y5..x20y15` | an area, the box between two corners | the items whose KiCad box lies wholly inside: below |
| `#F.Cu@x10y5..x20y15` | an area on a layer | the same, kept to that layer |

```python
from cad import kicad_pcb
from kicode.board_types import Zone
from kicode.geometry import Vector2
from kicode.util.units import from_mm

with kicad_pcb.edit("board.kicad_pcb") as b:  # inside() as above
    items = b.get_items()                     # footprints, pads, tracks, vias, zones, graphics, board texts
    boxes = b.get_item_bounding_box(items)    # KiCad's box of each; it leaves out an item that has none
    x, y = from_mm(12), from_mm(8)            # #@x12y8
    under = [i for i, box in zip(items, boxes)
             if box.pos.x <= x <= box.pos.x + box.size.x and box.pos.y <= y <= box.pos.y + box.size.y]
    at = [i for i in under if not isinstance(i, Zone) and b.hit_test(i, Vector2.from_xy(x, y))]
    at += [z for z in b.get_zones() if any(inside(12, 8, f) for fills in z.filled_polygons.values() for f in fills)]
    x0, y0, x1, y1 = map(from_mm, (10, 5, 20, 15))   # #@x10y5..x20y15
    within = [i for i, box in zip(items, boxes)
              if x0 <= box.pos.x and box.pos.x + box.size.x <= x1 and y0 <= box.pos.y and box.pos.y + box.size.y <= y1]
```

`hit_test` is one call per item (about 10 ms each, so narrow by box first) and false for a zone, whose fill
`inside` tests. A footprint's own texts and graphics are not among `get_items()` (they are its
`texts_and_fields` and `definition.shapes`); a point on one finds its footprint. An area counts by KiCad's
boxes, which take in a track's width and a part's whole footprint, and holds unnumbered pads, so its counts
can differ from what the person saw boxed. On a layer, keep what has it: an item's `layer`, a pad's or via's
`padstack.layers`, a zone's `layers`.

- **An area** is what the viewer names when the person's box takes nothing (it names no point; a point is
  yours to write). Its layer is the one they were working on (the copper nearest them, or the layer they
  isolated), so put what they ask for there unless the note says otherwise.
- **A `<uuid>`** is the one the board file saved the item with (`(uuid "...")`), kept by every save and by
  KiCad's API, so it still names the item after you move it: find it in the file by that uuid
  (case-insensitive), or with `b.get_items_by_id` as above. Copies of one footprint can share their items'
  uuids; such an item is named under its footprint's uuid, `#text:<footprint uuid>/<uuid>`, and
  `get_items_by_id` answers one copy's for them all: find it among that footprint's own
  (`texts_and_fields`, `definition.shapes`, `definition.pads`). An item that is gone raises `ApiError`
  ("none of the requested IDs were found").
- **A path containing spaces** is quoted before its reference: `"my board.kicad_pcb"#U1.3`.
- **A Quick Edit's packet** comes with the references the person picked: find each as the table says, and plot the box
  round them ([views](views.md#board-plots)) to see the place. The plot marks neither the picks nor the
  person's ink.
