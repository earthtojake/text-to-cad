"""What the samples' checks and build steps read of a board and a schematic, through KiCad itself.

``read(b)`` takes the board a ``kicad_pcb.edit`` block has open (a block that changes nothing saves nothing) and
reads KiPy's objects into plain values the scripts measure with: parts, pads, tracks, vias, pours, rule areas, unplated holes, graphics,
the Edge.Cuts outline and the nets, in millimetres in KiCad's frame (y down). ``schematic_pins(path)`` is each
symbol pin's net, from KiCad's own netlist (``cad run kicad-cli sch export netlist --format kicadxml``): KiPy's
schematic netlist names no pins. ``inside(point, fill)`` is the even-odd test a check measures a pour with.

The shapes are sampled as the samples were written against: an arc every 10 degrees (a graphic's within
``CHORD_TOLERANCE``), a pad's outline from its padstack (a circle as 24 points, a rounded corner as 4 chords),
a footprint's graphic in its own frame and then placed, so that a check reads the same numbers it always has.
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from router.geometry import CHORD_TOLERANCE, arc_points, bezier_points, chain, chords, cos_sin, hull, rotate

__all__ = ["Board", "inside", "natural", "read", "schematic_pins"]

XY = tuple[float, float]
NM = 1_000_000
_CIRCLE_SEGMENTS = 24
_CORNER_SEGMENTS = 4


def natural(text: str) -> tuple:
    """A sort key that orders ``R2`` before ``R10``, as KiCad sorts references."""
    return tuple((0, int(chunk), "") if chunk.isdigit() else (1, 0, chunk) for chunk in re.split(r"(\d+)", str(text)) if chunk)


def inside(point: XY, fill: Sequence) -> bool:
    """Even-odd over every ring of ``fill`` (a pour's outline and its holes, or one ring of points)."""
    rings = fill if fill and isinstance(fill[0][0], (tuple, list)) else [fill]
    x, y = point
    found = False
    for ring in rings:
        count = len(ring)
        for index in range(count):
            (x1, y1), (x2, y2) = ring[index], ring[(index + 1) % count]
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                found = not found
    return found


# --- references, as the pcb skill writes them ---------------------------------------------------------------

_REF = re.compile(r"[A-Za-z_][A-Za-z0-9_+\-]*")
_PAD = re.compile(r"[A-Za-z_][A-Za-z0-9_+\-]*\.[A-Za-z0-9_+\-]+")
_QUOTES = re.compile(r'[\s"@#,]')


def _pad_selector(ref: str, number: str) -> str | None:
    return f"#{ref}.{number}" if _REF.fullmatch(ref or "") and _PAD.fullmatch(f"{ref}.{number}") else None


def _net_selector(name: str) -> str:
    import json

    return f"#net:{json.dumps(name, ensure_ascii=False) if _QUOTES.search(name) else name}"


def _item_selector(kind: str, uid: str | None) -> str | None:
    return f"#{kind}:{uid.lower()}" if uid else None


# --- what a board holds --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Pad:
    part: str
    number: str
    net: str | None
    side: str  # "top", "bottom" or "both"
    at: XY
    polygon: tuple[XY, ...]
    drill: float | None = None

    @property
    def selector(self) -> str | None:
        return _pad_selector(self.part, self.number)


@dataclass(frozen=True)
class Part:
    ref: str
    value: str
    footprint: str
    side: str  # "top" or "bottom"
    at: XY
    rotation: float
    outline: tuple[XY, ...]
    pads: tuple[Pad, ...] = ()

    @property
    def selector(self) -> str:
        return f"#{self.ref}"

    def pads_numbered(self, number: str) -> tuple[Pad, ...]:
        """Every pad of the part numbered ``number``: one, or the several a shell or a tab has."""
        found = tuple(pad for pad in self.pads if pad.number == str(number))
        if not found:
            self.pad(number)  # raises, naming the numbers there are
        return found

    def pad(self, number: str) -> Pad:
        for pad in self.pads:
            if pad.number == str(number):
                return pad
        numbers = ", ".join(sorted({pad.number for pad in self.pads if pad.number}, key=natural)) or "none"
        raise ValueError(f"{self.ref} has no pad {number}; its pads are {numbers}")


@dataclass(frozen=True)
class Track:
    net: str | None
    layer: str
    width: float
    points: tuple[XY, ...]
    arc: bool = False
    id: str | None = None

    @property
    def selector(self) -> str | None:
        return _item_selector("track", self.id)

    @property
    def length(self) -> float:
        return sum(math.dist(a, b) for a, b in zip(self.points, self.points[1:]))


@dataclass(frozen=True)
class Via:
    net: str | None
    at: XY
    diameter: float
    drill: float
    layers: tuple[str, ...] = ("F.Cu", "B.Cu")
    id: str | None = None

    @property
    def selector(self) -> str | None:
        return _item_selector("via", self.id)


@dataclass(frozen=True)
class Zone:
    """A pour on one copper layer (``fills`` each a filled polygon's rings: its outline, then its holes), or a
    rule area (``rule``) on one of the layers it keeps out of."""

    net: str | None
    layer: str
    outline: tuple[XY, ...]
    fills: tuple[tuple[tuple[XY, ...], ...], ...] = ()
    id: str | None = None
    name: str | None = None
    layers: tuple[str, ...] = ()
    rule: bool = False

    @property
    def selector(self) -> str | None:
        return _item_selector("zone", self.id)


@dataclass(frozen=True)
class Hole:
    at: XY
    diameter: float
    part: str | None = None


@dataclass(frozen=True)
class Shape:
    shape: str  # line, rect, circle, arc, poly, curve
    layer: str
    width: float
    points: tuple[XY, ...]
    closed: bool = False
    filled: bool = False
    part: str | None = None
    net: str | None = None


@dataclass(frozen=True)
class Net:
    name: str
    pads: tuple[Pad, ...] = ()
    tracks: tuple[Track, ...] = ()
    vias: tuple[Via, ...] = ()
    zones: tuple[Zone, ...] = ()

    @property
    def selector(self) -> str:
        return _net_selector(self.name)


@dataclass
class Board:
    path: Path
    parts: tuple[Part, ...]
    tracks: tuple[Track, ...]
    vias: tuple[Via, ...]
    zones: tuple[Zone, ...]
    rule_areas: tuple[Zone, ...]
    holes: tuple[Hole, ...]
    shapes: tuple[Shape, ...]
    outline: tuple[tuple[XY, ...], ...]
    layers: tuple[str, ...]
    names: tuple[str, ...] = ()
    nets: tuple[Net, ...] = field(init=False)

    def __post_init__(self) -> None:
        on: dict[str, tuple[list, list, list, list]] = {name: ([], [], [], []) for name in self.names}
        for slot, items in enumerate((self.pads, self.tracks, self.vias, self.zones)):
            for item in items:
                if item.net in on:
                    on[item.net][slot].append(item)
        self.nets = tuple(Net(name, *(tuple(group) for group in on[name])) for name in self.names)
        self._parts = {part.ref: part for part in self.parts}
        self._nets = {net.name: net for net in self.nets}

    @property
    def pads(self) -> tuple[Pad, ...]:
        return tuple(pad for part in self.parts for pad in part.pads)

    def part(self, ref: str) -> Part:
        found = self._parts.get(str(ref))
        if found is None:
            raise ValueError(f"{self.path.name} has no part {ref}")
        return found

    def net(self, name: str) -> Net:
        found = self._nets.get(str(name))
        if found is None:
            raise ValueError(f"{self.path.name} has no net {name!r}")
        return found


# --- reading it through KiPy ---------------------------------------------------------------------------------


def _mm(value: Any) -> XY:
    return value.x / NM, value.y / NM


def _layer(layer: int) -> str:
    from kicode.proto.board.board_types_pb2 import BoardLayer  # pyrefly: ignore[missing-import]

    return BoardLayer.Name(layer).removeprefix("BL_").replace("_", ".")


def _net(item: Any) -> str | None:
    net = getattr(item, "net", None)
    return (net.name or None) if net is not None else None


def _circle(center: XY, radius: float, segments: int = _CIRCLE_SEGMENTS) -> list[XY]:
    return [(center[0] + radius * cos, center[1] + radius * sin)
            for cos, sin in (cos_sin(2 * math.pi * k / segments) for k in range(segments))]


def _close(a: XY, b: XY, within: float = 1e-4) -> bool:
    return abs(a[0] - b[0]) <= within and abs(a[1] - b[1]) <= within


def _polyline(line: Any, tolerance: float | None = None) -> list[XY]:
    out: list[XY] = []
    for node in line.nodes:
        if node.has_point:
            out.append(_mm(node.point))
        elif node.has_arc:
            sampled = arc_points(_mm(node.arc.start), _mm(node.arc.mid), _mm(node.arc.end), tolerance)
            out.extend(sampled[1:] if out and _close(out[-1], sampled[0]) else sampled)
    return out


def _rounded_rect(width: float, height: float, radius: float, chamfer: float = 0.0, corners: frozenset = frozenset()) -> list[XY]:
    hw, hh = width / 2, height / 2
    radius = max(0.0, min(radius, hw, hh))
    out: list[XY] = []
    for k, (name, cx, cy, sx, sy) in enumerate((
        ("top_left", -hw, -hh, 1, 1), ("top_right", hw, -hh, -1, 1),
        ("bottom_right", hw, hh, -1, -1), ("bottom_left", -hw, hh, 1, -1),
    )):
        if name in corners and chamfer > 0:
            on_side, on_top_or_bottom = (cx, cy + sy * chamfer), (cx + sx * chamfer, cy)
            out.extend([on_side, on_top_or_bottom] if k % 2 == 0 else [on_top_or_bottom, on_side])
        elif radius > 0:
            ox, oy = cx + sx * radius, cy + sy * radius
            for step in range(_CORNER_SEGMENTS + 1):
                angle = math.pi + k * math.pi / 2 + (math.pi / 2) * step / _CORNER_SEGMENTS
                out.append((ox + radius * math.cos(angle), oy + radius * math.sin(angle)))
        else:
            out.append((cx, cy))
    return out


def _oval(width: float, height: float) -> list[XY]:
    if abs(width - height) < 1e-9:
        return _circle((0.0, 0.0), width / 2)
    out: list[XY] = []
    half = _CIRCLE_SEGMENTS // 2
    if width > height:
        radius, reach = height / 2, width / 2 - height / 2
        for step in range(half + 1):
            angle = -math.pi / 2 + math.pi * step / half
            out.append((reach + radius * math.cos(angle), radius * math.sin(angle)))
        for step in range(half + 1):
            angle = math.pi / 2 + math.pi * step / half
            out.append((-reach + radius * math.cos(angle), radius * math.sin(angle)))
    else:
        radius, reach = width / 2, height / 2 - width / 2
        for step in range(half + 1):
            angle = math.pi + math.pi * step / half
            out.append((radius * math.cos(angle), -reach + radius * math.sin(angle)))
        for step in range(half + 1):
            angle = math.pi * step / half
            out.append((radius * math.cos(angle), reach + radius * math.sin(angle)))
    return out


def _pad_outline(board: Any, pad: Any, layer: Any, center: XY, angle: float) -> list[XY]:
    """A pad's copper outline on the board: its padstack's first layer's shape, offset and turned; a custom pad
    KiCad's own polygon of it."""
    from kicode.proto.board.board_types_pb2 import PadStackShape  # pyrefly: ignore[missing-import]

    shape = PadStackShape.Name(layer.shape)
    width, height = (abs(value) for value in _mm(layer.size))
    if shape == "PSS_CUSTOM":
        found = board.get_pad_shapes_as_polygons(pad, layer.layer)
        return _polyline(found.outline) if found is not None else []
    if shape == "PSS_CIRCLE":
        local = _circle((0.0, 0.0), width / 2)
    elif shape == "PSS_OVAL":
        local = _oval(width, height)
    elif shape == "PSS_TRAPEZOID":
        dx, dy = (value / 2 for value in _mm(layer.trapezoid_delta))
        hw, hh = width / 2, height / 2
        local = [(-hw - dy, hh + dx), (hw + dy, hh - dx), (hw - dy, -hh + dx), (-hw + dy, -hh - dx)]
    else:
        radius = layer.corner_rounding_ratio * min(width, height) if shape in ("PSS_ROUNDRECT", "PSS_CHAMFEREDRECT") else 0.0
        named = layer.chamfered_corners
        corners = frozenset(name for name in ("top_left", "top_right", "bottom_left", "bottom_right")
                            if shape == "PSS_CHAMFEREDRECT" and getattr(named, name))
        chamfer = layer.chamfer_ratio * min(width, height) if corners else 0.0
        local = _rounded_rect(width, height, radius, chamfer, corners)
    offset = _mm(layer.offset)
    out = []
    for x, y in local:
        dx, dy = rotate(x + offset[0], y + offset[1], angle)
        out.append((center[0] + dx, center[1] + dy))
    return out


def _local_points(shape: Any, origin: XY, turn: float, tolerance: float | None) -> tuple[list[XY], bool] | None:
    """A graphic's points, sampled in its footprint's frame (``origin``, ``turn``; the board's for a board
    graphic) and placed, and whether they close."""

    def local(point: Any) -> XY:
        x, y = _mm(point)
        return rotate(x - origin[0], y - origin[1], -turn)

    def placed(points: Sequence[XY]) -> list[XY]:
        return [(origin[0] + dx, origin[1] + dy) for dx, dy in (rotate(x, y, turn) for x, y in points)]

    kind = type(shape).__name__
    if kind == "BoardSegment":
        return placed([local(shape.start), local(shape.end)]), False
    if kind == "BoardArc":
        return placed(arc_points(local(shape.start), local(shape.mid), local(shape.end), tolerance)), False
    if kind == "BoardCircle":
        center = local(shape.center)
        radius = shape.radius() / NM
        return placed(_circle(center, radius, max(_CIRCLE_SEGMENTS, chords(radius, 2 * math.pi, tolerance)))), True
    if kind == "BoardRectangle":
        (x0, y0), (x1, y1) = local(shape.top_left), local(shape.bottom_right)
        return placed([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]), True
    if kind == "BoardPolygon":
        points = [_mm(n.point) if n.has_point else None for polygon in shape.polygons for n in polygon.outline.nodes]
        if any(point is None for point in points):  # an arc in it: sampled where it lies
            points = [point for polygon in shape.polygons for point in _polyline(polygon.outline, tolerance)]
        return (points, True) if points else None
    if kind == "BoardBezier":
        return placed(bezier_points([local(shape.start), local(shape.control1), local(shape.control2),
                                     local(shape.end)])), False
    return None


_SHAPE_NAMES = {"BoardSegment": "line", "BoardArc": "arc", "BoardCircle": "circle", "BoardRectangle": "rect",
                "BoardPolygon": "poly", "BoardBezier": "curve"}


def _area(polygon: Sequence[XY]) -> float:
    return 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(polygon, [*polygon[1:], polygon[0]])) if polygon else 0.0


def _courtyard(items: list[tuple[list[XY], bool]]) -> list[XY]:
    if not items:
        return []
    loops = [points for points, closed in items if closed]
    loops += [line[:-1] for line in chain([points for points, closed in items if not closed])
              if len(line) > 3 and line[0] == line[-1]]
    if loops:
        return list(max(loops, key=lambda loop: abs(_area(loop))))
    return hull(point for points, _ in items for point in points)


def _box(points: Sequence[XY]) -> list[XY]:
    if not points:
        return []
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]


def read(b: Any, path: str | Path = "") -> Board:
    """The board an edit has open (``with kicad_pcb.edit(path) as b``: KiPy's ``Board``), as plain values; ``path``
    names it in a message."""
    from kicode.board_types import ArcTrack  # pyrefly: ignore[missing-import]
    from kicode.proto.board.board_types_pb2 import PadType, ViaType  # pyrefly: ignore[missing-import]

    count = b.get_copper_layer_count()
    copper = ("F.Cu", *(f"In{index}.Cu" for index in range(1, count - 1)), "B.Cu")
    parts: list[Part] = []
    holes: list[Hole] = []
    shapes: list[Shape] = []
    edges: list[list[XY]] = []
    pads_of: dict[str, list[Any]] = {}
    for pad in b.get_pads():
        if pad.parent is not None:
            pads_of.setdefault(pad.parent.value, []).append(pad)
    for footprint in b.get_footprints():
        ref = footprint.reference_field.text.value
        bottom = _layer(footprint.layer) == "B.Cu"
        origin, turn = _mm(footprint.position), footprint.orientation.degrees
        pads = []
        for pad in pads_of.get(footprint.id.value, []):
            stack = pad.padstack
            center, angle = _mm(pad.position), stack.angle.degrees
            kind = PadType.Name(pad.pad_type)
            diameter = _mm(stack.drill.diameter)
            if kind == "PT_NPTH":
                holes.append(Hole(center, diameter[0] if diameter[0] > 0 else _mm(stack.copper_layers[0].size)[0], ref))
                continue
            named = {_layer(layer) for layer in stack.layers}
            on = [layer for layer in copper if layer in named]
            if not on:
                continue
            front, back = "F.Cu" in named, "B.Cu" in named
            side = "both" if front and back or (on and not front and not back) else "top" if front else "bottom"
            pads.append(Pad(ref, pad.number, _net(pad), side, center,
                            tuple(_pad_outline(b, pad, stack.copper_layers[0], center, angle)),
                            min(diameter) if kind == "PT_PTH" and min(diameter) > 0 else None))
        courtyard: dict[str, list[tuple[list[XY], bool]]] = {"F.CrtYd": [], "B.CrtYd": []}
        fab: list[XY] = []
        for shape in footprint.definition.shapes:
            layer = _layer(shape.layer)
            drawn = _local_points(shape, origin, turn, CHORD_TOLERANCE)
            if drawn is None:
                continue
            points, closed = drawn
            shapes.append(Shape(_SHAPE_NAMES[type(shape).__name__], layer, shape.attributes.stroke.width / NM,
                                tuple(points), closed, closed and shape.attributes.fill.filled, ref or None,
                                _net(shape) if layer in copper else None))
            if layer in courtyard:
                courtyard[layer].append((points, closed))
            elif layer in ("F.Fab", "B.Fab"):
                fab.extend(points)
            elif layer == "Edge.Cuts":
                edges.append(points + [points[0]] if closed else points)
        sides = ("B.CrtYd", "F.CrtYd") if bottom else ("F.CrtYd", "B.CrtYd")
        outline = _courtyard(courtyard[sides[0]]) or _courtyard(courtyard[sides[1]])
        if not outline:
            drawn = [point for pad in pads for point in pad.polygon] + fab
            for hole in holes:
                if hole.part == ref:
                    reach = hole.diameter / 2
                    drawn += [(hole.at[0] - reach, hole.at[1] - reach), (hole.at[0] + reach, hole.at[1] + reach)]
            outline = _box(drawn)
        library = footprint.definition.id
        parts.append(Part(ref, footprint.value_field.text.value,
                          f"{library.library}:{library.name}" if library.library else library.name,
                          "bottom" if bottom else "top", origin, turn % 360.0, tuple(outline), tuple(pads)))
    for shape in b.get_shapes():
        layer = _layer(shape.layer)
        drawn = _local_points(shape, (0.0, 0.0), 0.0, CHORD_TOLERANCE)
        if drawn is None:
            continue
        points, closed = drawn
        shapes.append(Shape(_SHAPE_NAMES[type(shape).__name__], layer, shape.attributes.stroke.width / NM, tuple(points),
                            closed, closed and shape.attributes.fill.filled, None, _net(shape) if layer in copper else None))
        if layer == "Edge.Cuts":
            edges.append(points + [points[0]] if closed else points)
    tracks = []
    for track in b.get_tracks():
        start, end = _mm(track.start), _mm(track.end)
        arc = isinstance(track, ArcTrack)
        points = arc_points(start, _mm(track.mid), end) if arc else [start, end]
        tracks.append(Track(_net(track), _layer(track.layer), track.width / NM, tuple(points), arc,
                            track.id.value.lower() or None))
    vias = []
    for via in b.get_vias():
        ends = (_layer(via.padstack.drill.start_layer), _layer(via.padstack.drill.end_layer))
        vias.append(Via(_net(via), _mm(via.position), via.diameter / NM, via.drill_diameter / NM,
                        ("F.Cu", "B.Cu") if ViaType.Name(via.type) == "VT_THROUGH" else ends,
                        via.id.value.lower() or None))
    zones: list[Zone] = []
    rules: list[Zone] = []
    found = [(zone, None) for zone in b.get_zones()]
    found += [(item, part) for part in b.get_footprints() for item in part.definition.items if type(item).__name__ == "Zone"]
    for zone, part in found:
        outline = _polyline(zone.outline.outline)
        if part is not None:  # KiPy gives a footprint's zone in the footprint's own frame
            (x, y), angle = _mm(part.position), part.orientation.degrees
            outline = [(x + dx, y + dy) for dx, dy in (rotate(px, py, angle) for px, py in outline)]
        named = [_layer(layer) for layer in zone.layers]  # in the order the zone names them, as KiCad saves it
        on = [layer for layer in named if layer in copper]
        name = zone.name or None
        uid = zone.id.value.lower() or None
        if zone.is_rule_area():
            every = [*on, *(layer for layer in named if layer not in copper)]
            rules += [Zone(None, layer, tuple(outline), (), uid, name, tuple(every), True) for layer in every]
            continue
        fills = {_layer(layer): [tuple(tuple(_polyline(ring)) for ring in (polygon.outline, *polygon.holes))
                                 for polygon in polygons] for layer, polygons in zone.filled_polygons.items()}
        zones += [Zone(_net(zone), layer, tuple(outline), tuple(fills.get(layer, ())), uid, name, tuple(on))
                  for layer in on]
    names = sorted({net.name for net in b.get_nets() if net.name}, key=natural)
    lines = chain(edges)
    layers = tuple(_layer(layer) for layer in b.get_enabled_layers())
    return Board(Path(path), tuple(sorted(parts, key=lambda part: natural(part.ref))), tuple(tracks), tuple(vias),
                 tuple(zones), tuple(rules), tuple(holes), tuple(shapes), tuple(tuple(line) for line in lines), layers,
                 tuple(names))


@dataclass(frozen=True)
class Pin:
    ref: str
    number: str
    net: str | None

    @property
    def selector(self) -> str | None:
        return _pad_selector(self.ref, self.number)


def schematic_pins(path: str | Path) -> list[Pin]:
    """Every symbol pin of the schematic's whole hierarchy and its net, as KiCad's netlist names them (the board's
    names): ``kicad-cli sch export netlist --format kicadxml``, run as ``cad run kicad-cli``."""
    cad = shutil.which("cad")
    if cad is None:
        raise SystemExit("no `cad` command on PATH: KiCad's netlist is made by `cad run kicad-cli`")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "netlist.xml"
        subprocess.run([cad, "run", "kicad-cli", "sch", "export", "netlist", "--format", "kicadxml", "-o", str(out),
                        str(path)], check=True, stdout=subprocess.DEVNULL)
        root = ElementTree.parse(out).getroot()
    return [Pin(node.get("ref", ""), node.get("pin", ""), net.get("name") or None)
            for net in root.iter("net") for node in net.iter("node")]
