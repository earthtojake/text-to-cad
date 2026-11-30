"""The board as the router sees it: every piece of copper, hole and keep-out, as exact shapes, read through KiPy.

``read_copper(board)`` takes the board a ``kicad_pcb.edit`` block has open (KiPy's ``Board``), so the router sees
what the block has done to it so far, not the file on disk, and it reads KiCad's own objects, never the file's
text. Every shape is the item's own (``shapes``): a pad by its padstack's shape, size, corner rounding, chamfers,
offset and turn on each layer, a custom pad's anchor and its primitives; a track as a segment or an arc of its
width; a via as a disc on each layer it spans. A pad whose padstack draws other shapes on other layers is all of
them on every layer (more copper, never less), each at its own offset, and a track ends in it inside a disc that
lies in its copper on every layer; a chamfered corner is the square corner (likewise). A copper pour is not read:
KiCad refills it round the new copper, so it is neither an obstacle nor a connection to the router. The outline
and the copper graphics (a footprint's as well as the board's) are sampled here, their arcs as chords within
``CHORD_TOLERANCE`` and their curves as chords within ``curve_reach``, which the router grows them by. The texts,
text boxes, tables, barcodes and dimensions on a copper layer (a footprint's too) are each as large as what KiCad
draws or larger (see their section): a stroke-font text by KiCad's own font's measured advances, a TrueType one by
KiCad's own outline of it (``get_text_as_shapes``), and each of them never smaller than KiCad's own bounding box of
it (``get_item_bounding_box``).

KiPy's lengths are nanometres; the router's are millimetres, KiCad's frame (y down): a value read here is its
nanometres over a million, the double nearest the millimetres the file writes.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Sequence

from .geometry import CHAIN, CHORD_TOLERANCE, arc_points, bezier_points, chain, circle, close, cos_sin_degrees, hull, rotate
from .shapes import Shape, segment_point_distance

__all__ = ["BoardCopper", "Graphic", "Keepout", "Pad", "Track", "Via", "read_copper"]

XY = tuple[float, float]
NM = 1_000_000


@dataclass(frozen=True)
class Pad:
    """A pad: ``ref`` is ``U1.3`` (its part's reference and its number), ``at`` KiCad's anchor (its hole's centre,
    for a through-hole pad), ``copper`` its copper on each of ``layers`` (a union of shapes), ``inner`` where a
    track may end and be in its copper on every layer (for a padstack of several shapes, a disc round ``end``
    that lies in each layer's), ``hole`` its drill, ``clearance`` its own (or its footprint's) clearance where it
    overrides the netclass, ``end`` where a route to it ends: ``at``, or the middle of its shape where its copper
    is offset past its anchor (an SMD pad's ``offset``); ``mask`` its solder-mask opening on each outer copper
    layer it has one over, as (layer, how far it reaches past the copper: its expansion)."""

    ref: str
    part: str
    number: str
    net: str | None
    layers: tuple[str, ...]
    at: XY
    copper: tuple[Shape, ...]
    inner: tuple[Shape, ...]
    hole: Shape | None = None
    clearance: float | None = None
    end: XY | None = None
    mask: tuple[tuple[str, float], ...] = ()

    @property
    def anchor(self) -> XY:
        """Where a route to the pad ends: in its copper, on its anchor where that is."""
        return self.end or self.at


@dataclass(frozen=True)
class Track:
    """A track: a segment or an arc of ``width`` on ``layer``; ``shape`` its copper, ``ends`` its two ends."""

    net: str | None
    layer: str
    width: float
    shape: Shape
    ends: tuple[XY, XY]
    id: str | None = None


@dataclass(frozen=True)
class Via:
    """A via: its copper a disc of ``diameter`` on each of ``layers`` (the copper layers it spans), its drill
    ``drill``; ``mask`` the outer copper layers KiCad leaves it untented on (a solder-mask opening round it)."""

    net: str | None
    at: XY
    diameter: float
    drill: float
    layers: tuple[str, ...]
    id: str | None = None
    mask: tuple[str, ...] = ()


@dataclass(frozen=True)
class Graphic:
    """Copper that is neither a pad, a track nor a via: a graphic, a text, a text box, a table, a barcode or a
    dimension on a copper layer (``net`` when KiCad gives it one), as large as what KiCad draws or larger (its
    arcs' chords grown by ``CHORD_TOLERANCE``, a text by its font's measured reach); ``clearance`` what other copper
    keeps from it where DRC holds it to more than its net's (a barcode's visual separation)."""

    net: str | None
    layer: str
    shapes: tuple[Shape, ...]
    clearance: float | None = None


@dataclass(frozen=True)
class Keepout:
    """A rule area (KiCad's keep-out zone), the board's or a footprint's: no track on ``layers`` where
    ``tracks``, no via where ``vias``; ``shape`` its outline, an arc in it as chords within ``CHORD_TOLERANCE``
    grown by that, so that it covers the true arc."""

    layers: tuple[str, ...]
    tracks: bool
    vias: bool
    shape: Shape


@dataclass(frozen=True)
class BoardCopper:
    """What the router reads of a board: its copper layers (front first) and every item it routes round."""

    copper: tuple[str, ...]
    pads: tuple[Pad, ...]
    tracks: tuple[Track, ...]
    vias: tuple[Via, ...]
    graphics: tuple[Graphic, ...]
    keepouts: tuple[Keepout, ...]
    holes: tuple[Shape, ...]  # unplated holes
    outline: tuple[tuple[XY, ...], ...]  # closed rings: the edge, and any cutout
    open_outline: tuple[tuple[XY, ...], ...]  # Edge.Cuts pieces that close on nothing
    # The solder mask, as DRC's solder_mask_bridge judges it: an opening of a pad's or an untented via's exposes
    # any copper of another net within it (or within mask_to_copper of it), and two openings closer than
    # mask_min_width are one. New vias are untented on the outer layers ``untented`` names (the board's setting),
    # their opening ``via_mask`` round them (the board's pad-to-mask clearance).
    untented: tuple[str, ...] = ()
    via_mask: float = 0.0
    mask_min_width: float = 0.0
    mask_to_copper: float = 0.0

    def pad(self, ref: str) -> Pad:
        """The pad ``U1.3`` (the first of several sharing that number)."""
        for pad in self.pads:
            if pad.ref == ref:
                return pad
        part, _, number = ref.rpartition(".")
        numbers = sorted({pad.number for pad in self.pads if pad.part == part})
        if not numbers:
            raise ValueError(f"no part {part!r} on the board" if part else f"{ref!r} names no pad: a pad is PART.NUMBER (U1.3)")
        raise ValueError(f"{part} has no pad {number!r}; its pads are {', '.join(numbers)}")


# --- KiPy's values, in the router's units ------------------------------------------------------------------------


def _mm(value: Any) -> XY:
    """A KiPy ``Vector2`` (nanometres) as millimetres."""
    return value.x / NM, value.y / NM


def _layer_name(layer: int) -> str:
    """KiCad's own name of a board layer (``BL_F_Cu`` is ``F.Cu``, ``BL_In1_Cu`` is ``In1.Cu``)."""
    from kicode.proto.board.board_types_pb2 import BoardLayer  # pyrefly: ignore[missing-import] - the kicad extra

    return BoardLayer.Name(layer).removeprefix("BL_").replace("_", ".")


def _net(item: Any) -> str | None:
    net = getattr(item, "net", None)
    return (net.name or None) if net is not None else None


def _polyline(line: Any, tolerance: float | None) -> list[XY]:
    """A KiPy ``PolyLine``'s points, an arc in it sampled within ``tolerance`` of it."""
    out: list[XY] = []
    for node in line.nodes:
        if node.has_point:
            out.append(_mm(node.point))
        elif node.has_arc:
            sampled = arc_points(_mm(node.arc.start), _mm(node.arc.mid), _mm(node.arc.end), tolerance)
            out.extend(sampled[1:] if out and close(out[-1], sampled[0]) else sampled)
    return out


def _has_arc(line: Any) -> bool:
    return any(node.has_arc for node in line.nodes)


# --- pads ----------------------------------------------------------------------------------------------------


def _local(layer: Any) -> dict[str, Any]:
    """One padstack layer's shape fields: shape, size, offset, corner ratios, its custom primitives."""
    from kicode.proto.board.board_types_pb2 import PadStackShape  # pyrefly: ignore[missing-import]

    corners = layer.chamfered_corners
    named = PadStackShape.Name(layer.shape)
    shape = {"PSS_CIRCLE": "circle", "PSS_RECTANGLE": "rect", "PSS_OVAL": "oval", "PSS_TRAPEZOID": "trapezoid",
             "PSS_ROUNDRECT": "roundrect", "PSS_CHAMFEREDRECT": "chamfered_rect", "PSS_CUSTOM": "custom"}.get(named)
    if shape is None:
        raise ValueError(f"its shape {named}")
    width, height = _mm(layer.size)
    return {
        "shape": shape,
        "size": (abs(width), abs(height)),
        "offset": _mm(layer.offset),
        # A chamfered rectangle KiCad also rounds keeps its rounding ratio (KiPy's default 0.25 where none is set
        # is no rounding: only a roundrect or a rounded chamfered rectangle is rounded).
        "rratio": layer.corner_rounding_ratio if shape in ("roundrect", "chamfered_rect") else 0.0,
        "chamfer": layer.chamfer_ratio,
        "corners": tuple(name for name in ("top_left", "top_right", "bottom_left", "bottom_right")
                         if getattr(corners, name)) if shape == "chamfered_rect" else (),
        "delta": _mm(layer.trapezoid_delta),
        "anchor": "circle" if PadStackShape.Name(layer.custom_anchor_shape) != "PSS_RECTANGLE" else "rect",
        "primitives": list(layer.custom_shapes) if shape == "custom" else [],
    }


def _rect_core(hw: float, hh: float, radius: float) -> Shape:
    """The rectangle of half sizes ``hw`` x ``hh``, its corners rounded by ``radius``: the smaller rectangle inside
    the corners grown by the radius (a segment or a point where that rectangle is flat)."""
    radius = max(0.0, min(radius, hw, hh))
    iw, ih = hw - radius, hh - radius
    if iw <= 1e-9 and ih <= 1e-9:
        return Shape.point(0.0, 0.0, radius)
    if ih <= 1e-9:
        return Shape.segment((-iw, 0.0), (iw, 0.0), radius)
    if iw <= 1e-9:
        return Shape.segment((0.0, -ih), (0.0, ih), radius)
    return Shape.polygon(((-iw, -ih), (iw, -ih), (iw, ih), (-iw, ih)), radius)


def curve_reach(points: Sequence[XY]) -> float:
    """How far a cubic Bezier strays from its chords, sampled at even steps of its parameter (``points``, as
    ``bezier_points`` samples it): each chord is within h^2/8 |B''| of the curve, and a cubic's second difference
    is h^2 B'' exactly, which is linear along the curve, so its largest is at an end."""
    if len(points) < 4:
        return 0.0
    second = [(a[0] - 2 * b[0] + c[0], a[1] - 2 * b[1] + c[1]) for a, b, c in zip(points, points[1:], points[2:])]
    first, step = second[0], (second[1][0] - second[0][0], second[1][1] - second[0][1])
    ends = ((first[0] - step[0], first[1] - step[1]),
            (first[0] + (len(points) - 2) * step[0], first[1] + (len(points) - 2) * step[1]))
    return max(math.hypot(*end) for end in ends) / 8


def _primitive(shape: Any) -> list[Shape]:
    """One of a custom pad's primitives (a KiPy ``BoardShape``, in the pad's frame), grown by its stroke: a polygon,
    a rectangle and a circle are filled (KiCad fills a custom pad's primitives), a line, an arc and a curve are
    strokes. A primitive it does not know is a ``ValueError``: copper the router would not see."""
    kind = type(shape).__name__
    reach = shape.attributes.stroke.width / NM / 2
    if kind == "BoardPolygon":
        found = []
        for polygon in shape.polygons:
            points = _polyline(polygon.outline, CHORD_TOLERANCE)
            if points:
                found.append(Shape.polygon(points, reach + CHORD_TOLERANCE))
        return found
    if kind == "BoardBezier":
        points = bezier_points([_mm(shape.start), _mm(shape.control1), _mm(shape.control2), _mm(shape.end)])
        grown = reach + curve_reach(points)
        return [Shape.segment(a, b, grown) for a, b in zip(points, points[1:])]
    if kind == "BoardSegment":
        return [Shape.segment(_mm(shape.start), _mm(shape.end), reach)]
    if kind == "BoardRectangle":
        (x0, y0), (x1, y1) = _mm(shape.top_left), _mm(shape.bottom_right)
        return [Shape.polygon(((x0, y0), (x1, y0), (x1, y1), (x0, y1)), reach)]
    if kind == "BoardArc":
        return [Shape.arc_through(_mm(shape.start), _mm(shape.mid), _mm(shape.end), reach)]
    if kind == "BoardCircle":
        center = _mm(shape.center)
        return [Shape.point(center[0], center[1], shape.radius() / NM + reach)]
    raise ValueError(f"its primitive {kind}")


def _shapes_of(fields: dict[str, Any]) -> tuple[list[Shape], list[Shape]]:
    """A pad's copper and the part of it a track may end in, in the pad's own frame (before its offset and turn):
    for a chamfered pad, the copper is its square corners and the inside its rectangle short of the chamfers."""
    shape, (width, height) = fields["shape"], fields["size"]
    hw, hh = width / 2, height / 2
    if shape == "circle":
        core = Shape.point(0.0, 0.0, hw)
        return [core], [core]
    if shape == "oval":
        core = _rect_core(hw, hh, min(hw, hh))
        return [core], [core]
    if shape == "trapezoid":
        dx, dy = fields["delta"][0] / 2, fields["delta"][1] / 2
        core = Shape.polygon([(-hw - dy, hh + dx), (hw + dy, hh - dx), (hw - dy, -hh + dx), (-hw + dy, -hh - dx)])
        return [core], [core]
    if shape in ("rect", "roundrect", "chamfered_rect"):
        radius = fields["rratio"] * min(width, height)
        core = _rect_core(hw, hh, radius)
        if fields["corners"] and fields["chamfer"] > 0:
            cut = fields["chamfer"] * min(width, height)
            return [core], [_rect_core(max(hw - cut, 0.0), max(hh - cut, 0.0), 0.0)]
        return [core], [core]
    # custom: its anchor and its primitives
    core = Shape.point(0.0, 0.0, hw) if fields["anchor"] == "circle" else _rect_core(hw, hh, 0.0)
    drawn = [piece for primitive in fields["primitives"] for piece in _primitive(primitive)]
    return [core, *drawn], [core]


def _placed(shape: Shape, offset: XY, angle: float, center: XY) -> Shape:
    """``shape``, from a pad's frame onto the board: offset, turned by the pad's (absolute) angle, moved to it."""

    def place(point: XY) -> XY:
        x, y = rotate(point[0] + offset[0], point[1] + offset[1], angle)
        return center[0] + x, center[1] + y

    if shape.kind == "point":
        x, y = place(shape.points[0])
        return Shape.point(x, y, shape.radius)
    if shape.kind == "segment":
        return Shape.segment(place(shape.points[0]), place(shape.points[1]), shape.radius)
    if shape.kind == "polygon":
        return Shape.polygon([place(point) for point in shape.points], shape.radius)
    assert shape.arc is not None
    _, start, end = shape.points
    through = shape.arc[1]  # the point it was drawn through: placed with its ends, the same arc
    return Shape.arc_through(place(start), place(through), place(end), shape.radius)


def _hole(drill: Any, center: XY, angle: float) -> Shape | None:
    """A pad's drilled hole: a circle, or an oval slot along its longer side."""
    from kicode.proto.board.board_types_pb2 import DrillShape  # pyrefly: ignore[missing-import]

    sizes = list(_mm(drill.diameter))
    if sizes[0] <= 0:
        return None
    if DrillShape.Name(drill.shape) != "DS_OBLONG" or abs(sizes[0] - sizes[1]) < 1e-9:
        return Shape.point(center[0], center[1], min(sizes) / 2)
    core = _rect_core(sizes[0] / 2, sizes[1] / 2, min(sizes) / 2)
    return _placed(core, (0.0, 0.0), angle, center)


def _positive(nm: int | None) -> float | None:
    return nm / NM if nm is not None and nm > 0 else None


def _read_pads(board: Any, copper: Sequence[str], parts: dict[str, Any], expansion: float) -> tuple[list[Pad], list[Shape]]:
    """Every pad on the board and the unplated holes; ``expansion`` the board's pad-to-mask clearance, a pad's
    solder-mask expansion where neither it nor its footprint gives one (KiCad's order)."""
    from kicode.proto.board.board_types_pb2 import PadStackType, PadType  # pyrefly: ignore[missing-import]

    pads: list[Pad] = []
    holes: list[Shape] = []
    for pad in board.get_pads():
        part = parts.get(pad.parent.value) if pad.parent is not None else None
        ref = part.reference_field.text.value if part is not None else ""
        overrides = part.overrides if part is not None else None
        stack = pad.padstack
        kind = PadType.Name(pad.pad_type)
        center = _mm(pad.position)
        angle = stack.angle.degrees
        hole = _hole(stack.drill, center, angle)
        named = {_layer_name(layer) for layer in stack.layers}
        layers = tuple(layer for layer in copper if layer in named)
        if kind == "PT_NPTH":
            if hole is not None:
                holes.append(hole)
            continue
        if not layers:
            continue  # paste or mask only: no copper
        number = pad.number
        name = f"{ref or 'of a part'}.{number}"
        specs = list(stack.copper_layers)
        mode = PadStackType.Name(stack.type)

        def placed(local: dict[str, Any], shapes: Sequence[Shape]) -> list[Shape]:
            return [_placed(shape, local["offset"], angle, center) for shape in shapes]

        try:
            fields = _local(specs[0])
            made, inner = _shapes_of(fields)
            copper_shapes, inside = placed(fields, made), placed(fields, inner)
            # The other layers' shapes (KiCad's padstack), each at its own offset: all of them on every layer, more
            # copper, never less, and where a track may end on each layer. A front/inner/back padstack's inner
            # entry is every inner layer's ("Inner"); a custom one names each layer.
            other: dict[str, list[Shape]] = {}
            for spec in specs[1:] if mode != "PST_NORMAL" else ():
                local = _local(spec)
                drawn, within = _shapes_of(local)
                copper_shapes += placed(local, drawn)
                layer = _layer_name(spec.layer)
                other["Inner" if mode == "PST_FRONT_INNER_BACK" and layer not in ("F.Cu", "B.Cu") else layer] = \
                    placed(local, within)
        except ValueError as error:
            raise ValueError(f"route cannot see all the copper of pad {name}: {error} is no shape "
                             "it reads, so it routes nothing on this board") from None
        middle = _placed(Shape.point(0.0, 0.0, 0.0), fields["offset"], angle, center).points[0]
        end = center if any(shape.contains(*center) for shape in inside) else middle
        if other:
            inside, end = _common_inside(name, layers, inside, other, (center, middle))
        margin = stack.front_outer_layers.solder_mask_settings.solder_mask_margin
        if margin is None:
            margin = stack.back_outer_layers.solder_mask_settings.solder_mask_margin
        if margin is None and overrides is not None and overrides.solder_mask is not None:
            margin = overrides.solder_mask.solder_mask_margin
        margin = margin / NM if margin is not None else expansion
        sides = {side for side, mask in (("F", "F.Mask"), ("B", "B.Mask")) if mask in named}
        outer = {"F": copper[0], "B": copper[-1]} if copper else {}
        mask = tuple((outer[side], margin) for side in ("F", "B") if side in sides and outer.get(side) in layers)
        own = _positive(overrides.copper_clearance) if overrides is not None else None
        pads.append(Pad(
            ref=f"{ref}.{number}" if ref and number else "", part=ref, number=number, net=_net(pad),
            layers=layers, at=center, copper=tuple(copper_shapes), inner=tuple(inside),
            hole=hole if kind == "PT_PTH" else None, clearance=_positive(pad.copper_clearance_override) or own,
            end=end, mask=mask,
        ))
    return pads, holes


def _depth(shape: Shape, point: XY) -> float:
    """How deep ``point`` lies in ``shape``: the radius of a disc round it inside the shape, the largest for a
    point, a segment or a polygon grown by its radius (an arc, which no pad's inside is, answers 0 at most);
    0 or less outside it."""
    x, y = point
    if shape.kind == "polygon":
        ring = shape.points
        edge = min(segment_point_distance(a[0], a[1], b[0], b[1], x, y) for a, b in zip(ring, ring[1:] + ring[:1]))
        return shape.radius + edge if Shape.polygon(ring).contains(x, y) else shape.radius - edge
    if shape.kind == "point":
        return shape.radius - math.dist(point, shape.points[0])
    if shape.kind == "segment":
        (ax, ay), (bx, by) = shape.points
        return shape.radius - segment_point_distance(ax, ay, bx, by, x, y)
    return -shape.point_distance(x, y)


def _common_inside(name: str, layers: Sequence[str], main: Sequence[Shape], stack: dict[str, list[Shape]],
                   candidates: Sequence[XY]) -> tuple[list[Shape], XY]:
    """Where a track may end in a padstack pad, on whichever of its ``layers`` it lands: a disc round the first of
    ``candidates`` (its anchor, then its main shape's middle) that lies in its copper on every layer, of the least
    over the layers of how deep it lies there (on each layer, the deepest it lies in any of that layer's shapes,
    a lower bound of the disc that fits). ``stack`` is the padstack's own layers: a copper layer's name, or
    ``Inner`` for the inner layers it does not name; any other layer draws the main shape (``main``)."""

    def shapes_on(layer: str) -> list[Shape]:
        if layer in stack:
            return stack[layer]
        if layer not in ("F.Cu", "B.Cu") and "Inner" in stack:
            return stack["Inner"]
        return list(main)

    on = [shapes_on(layer) for layer in layers]
    for point in candidates:
        depth = min(max(_depth(shape, point) for shape in shapes) for shapes in on)
        if depth > 0:
            return [Shape.point(point[0], point[1], depth)], point
    raise ValueError(f"route cannot end a track in pad {name}: no point of its anchor or its shape's middle lies in "
                     f"its copper on every layer its padstack draws ({', '.join(layers)}), so a track could end off "
                     "the copper on one of them; give its layers' shapes a common point (round its anchor) in KiCad's "
                     "pad properties, or route to it by hand")


# --- the rest of the copper ------------------------------------------------------------------------------------


def _span(via: Any, copper: Sequence[str]) -> tuple[str, ...]:
    """The copper layers a via joins: all of them for a through via, those between its two for the others."""
    from kicode.proto.board.board_types_pb2 import ViaType  # pyrefly: ignore[missing-import]

    ends = [_layer_name(via.padstack.drill.start_layer), _layer_name(via.padstack.drill.end_layer)]
    if ViaType.Name(via.type) == "VT_THROUGH" or not all(layer in copper for layer in ends):
        return tuple(copper)
    a, b = sorted(copper.index(layer) for layer in ends)
    return tuple(copper[a:b + 1])


def _untented(via: Any | None, tented: dict[str, bool], copper: Sequence[str], layers: Sequence[str]) -> tuple[str, ...]:
    """The outer copper layers of ``layers`` a via is untented on: its own solder-mask mode on each side where it
    sets one, else the board's (``tented``, its via protection)."""
    from kicode.proto.board.board_types_pb2 import SolderMaskMode  # pyrefly: ignore[missing-import]

    if not copper:
        return ()
    found = []
    for side, layer in (("front", copper[0]), ("back", copper[-1])):
        covered = tented[side]
        if via is not None:
            outer = via.padstack.front_outer_layers if side == "front" else via.padstack.back_outer_layers
            mode = SolderMaskMode.Name(outer.solder_mask_mode)
            covered = True if mode == "SMM_MASKED" else False if mode == "SMM_UNMASKED" else covered
        if not covered and layer in layers:
            found.append(layer)
    return tuple(dict.fromkeys(found))


def _keepout(zone: Any, copper: Sequence[str], part: Any | None = None) -> Keepout | None:
    """A rule area that forbids tracks or vias, on the copper layers it names; None for any other zone. A
    footprint's (``part``) KiPy gives in the footprint's own frame, as KiCad holds it: placed here by the
    footprint's position and turn."""
    if not zone.is_rule_area():
        return None
    rules = zone.proto.rule_area_settings
    # An arc in the outline as chords within CHORD_TOLERANCE of it, the keep-out grown by that so that it covers
    # the true arc where it bulges past them (a plain outline is exact as written).
    line = zone.outline.outline
    outline = _polyline(line, CHORD_TOLERANCE)
    if part is not None:
        (x, y), angle = _mm(part.position), part.orientation.degrees
        outline = [(x + dx, y + dy) for dx, dy in (rotate(px, py, angle) for px, py in outline)]
    named = {_layer_name(layer) for layer in zone.layers}
    layers = tuple(layer for layer in copper if layer in named)
    if len(outline) < 3 or not layers or not (rules.keepout_tracks or rules.keepout_vias):
        return None
    return Keepout(layers, rules.keepout_tracks, rules.keepout_vias,
                   Shape.polygon(outline, CHORD_TOLERANCE if _has_arc(line) else 0.0))


def _drawn(points: Sequence[XY], closed: bool, filled: bool, reach: float) -> tuple[Shape, ...]:
    if filled and closed and len(points) >= 3:
        return (Shape.polygon(points, reach),)
    ring = list(points) + ([points[0]] if closed and len(points) > 2 else [])
    return tuple(Shape.segment(a, b, reach) for a, b in zip(ring, ring[1:]))


def _graphic(shape: Any) -> tuple[list[XY], bool, float] | None:
    """A graphic (a KiPy ``BoardShape``, on the board's frame) as points, whether they close, and how far past
    them it is drawn beyond half its stroke: an arc's and a circle's chords lie within ``CHORD_TOLERANCE`` of it,
    a curve's within its ``curve_reach``."""
    kind = type(shape).__name__
    if kind == "BoardSegment":
        return [_mm(shape.start), _mm(shape.end)], False, 0.0
    if kind == "BoardArc":
        return arc_points(_mm(shape.start), _mm(shape.mid), _mm(shape.end), CHORD_TOLERANCE), False, CHORD_TOLERANCE
    if kind == "BoardCircle":
        return circle(_mm(shape.center), shape.radius() / NM), True, CHORD_TOLERANCE
    if kind == "BoardRectangle":
        (x0, y0), (x1, y1) = _mm(shape.top_left), _mm(shape.bottom_right)
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True, 0.0
    if kind == "BoardPolygon":
        points = [point for polygon in shape.polygons for point in _polyline(polygon.outline, CHORD_TOLERANCE)]
        return (points, True, CHORD_TOLERANCE) if points else None
    if kind == "BoardBezier":
        points = bezier_points([_mm(shape.start), _mm(shape.control1), _mm(shape.control2), _mm(shape.end)])
        return points, False, curve_reach(points)
    return None


# --- texts, text boxes, tables, barcodes and dimensions on a copper layer ------------------------------------
#
# Each is an obstacle as large as what KiCad draws or larger, never smaller: a stroke-font text a box its letters
# lie in (``_letters``), a TrueType one the hull of KiCad's own outline of it, a knockout the box KiCad fills round
# its letters, a text box or a table's cell its box (its border's stroke round it) and its text where that may
# spill past the box, a barcode its symbol and its text, a dimension what KiCad draws of it; and each holds KiCad's
# own bounding box of it besides.

#: KiCad's stroke font (newstroke), measured with kicode 10.99 (KiCad's own outline of each text,
#: ``get_text_as_shapes``): each character's advance, space to ``~``, in 21sts of the text's width (a whole number
#: each); any other character takes 34, past the widest measured (``Ж`` 32, CJK 31, Latin-1, Greek, kana 26 or
#: less). Its letters lie within a tenth of the width before the pen's start and a quarter after its end (0.05 and
#: 0.19 measured), within 0.45 of the height below the baseline (0.41 measured: a bracket's foot) and above the
#: capitals (0.41: an accented capital, an overbar 0.30), 0.25 for ASCII with no overbar (0.19: a bracket's head).
#: Lines are 1.62 heights apart (1.61 measured); the capitals of
#: one line stand 0.04 heights below a top-justified anchor, centre 0.04 above a centred one and their baseline 0.13
#: above a bottom-justified one; an italic letter leans an eighth of its height above the baseline.
_ADVANCE = (16, 10, 16, 21, 20, 24, 26, 10, 14, 14, 16, 26, 10, 26, 10, 22, 20, 20, 20, 20, 20, 20, 20, 20, 20, 20,
            10, 10, 26, 26, 26, 18, 27, 18, 21, 21, 21, 19, 18, 21, 22, 10, 16, 21, 17, 24, 22, 22, 21, 22, 21, 20, 16,
            22, 18, 24, 20, 18, 20, 14, 14, 14, 12, 16, 8, 19, 19, 18, 19, 18, 12, 19, 19, 10, 10, 17, 11, 28, 19, 19,
            19, 19, 13, 17, 12, 19, 16, 22, 17, 16, 17, 14, 20, 14, 15)
_ADVANCE_OTHER = 34
_BEFORE, _AFTER, _OVER, _OVER_ASCII, _PITCH, _LEAN = 0.1, 0.25, 0.45, 0.25, 1.62, 0.2


@dataclass(frozen=True)
class _Effects:
    """A text's look as KiCad lays it out: its size (height, width), stroke, justification (``left``, ``right``,
    ``top``, ``bottom``, ``mirror``), slant, and whether it is a TrueType face or a knockout."""

    size: tuple[float, float]
    thickness: float
    justify: tuple[str, ...]
    italic: bool
    truetype: bool
    knockout: bool


def _effects(attributes: Any, knockout: bool = False) -> _Effects:
    """KiPy's ``TextAttributes`` as the layout below reads them."""
    from kicode.proto.common.types.enums_pb2 import HorizontalAlignment, VerticalAlignment  # pyrefly: ignore

    width, height = _mm(attributes.size)
    across = HorizontalAlignment.Name(attributes.horizontal_alignment)
    down = VerticalAlignment.Name(attributes.vertical_alignment)
    justify = tuple(name for name, on in (("left", across == "HA_LEFT"), ("right", across == "HA_RIGHT"),
                                          ("top", down == "VA_TOP"), ("bottom", down == "VA_BOTTOM"),
                                          ("mirror", attributes.mirrored)) if on)
    face = attributes.font_name
    return _Effects((abs(height), abs(width)), attributes.stroke_width / NM, justify, attributes.italic,
                    bool(face) and face != "KiCad Font", knockout)


def _advance(line: str) -> float:
    """A line's width in KiCad's stroke font, in widths of its text: each character's advance, its markup's
    characters as glyphs too (more, never less)."""
    return sum(_ADVANCE[ord(c) - 32] if 32 <= ord(c) <= 126 else _ADVANCE_OTHER for c in line) / 21


def _letters(text: str, fx: _Effects) -> list[XY]:
    """A box ``text``'s letters lie in, in KiCad's stroke font as ``fx`` lays it out, in the text's frame (unturned
    about its anchor): its widest line by the font's advances, its lines by their pitch, each justified as KiCad
    justifies them, with the margins the font's letters keep within (the table's note), its stroke round it."""
    (height, width), thickness, justify = fx.size, fx.thickness, fx.justify
    lines = text.split("\n")
    wide = max(_advance(line) for line in lines) * width
    tall = height + (len(lines) - 1) * _PITCH * height
    if "left" in justify:
        x0, x1 = -_BEFORE * width, wide + _AFTER * width
    elif "right" in justify:
        x0, x1 = -wide - _BEFORE * width, _AFTER * width
    else:
        x0, x1 = -wide / 2 - _BEFORE * width, wide / 2 + _AFTER * width
    if "mirror" in justify:
        x0, x1 = -x1, -x0
    if "top" in justify:
        y0, y1 = 0.0, tall + 0.05 * height
    elif "bottom" in justify:
        y0, y1 = -tall - 0.15 * height, -0.1 * height
    else:
        y0, y1 = -tall / 2 - 0.05 * height, tall / 2
    lean = _LEAN * height if fx.italic else 0.0
    grow = thickness / 2
    over = (_OVER_ASCII if text.isascii() and "~{" not in text else _OVER) * height
    return _box_of([(x0 - lean - grow, y0 - over - grow), (x1 + lean + grow, y1 + _OVER * height + grow)])


def _turned(points: Sequence[XY], at: XY, angle: float) -> list[XY]:
    """``points``, in a text's frame (unturned about its anchor), on the board: turned as KiCad turns text."""
    cos, sin = cos_sin_degrees(angle)
    return [(at[0] + x * cos + y * sin, at[1] - x * sin + y * cos) for x, y in points]


def _unturned(points: Sequence[XY], at: XY, angle: float) -> list[XY]:
    cos, sin = cos_sin_degrees(angle)
    return [((x - at[0]) * cos - (y - at[1]) * sin, (x - at[0]) * sin + (y - at[1]) * cos) for x, y in points]


def _box_of(points: Sequence[XY], grow: float = 0.0) -> list[XY]:
    x0, y0 = min(x for x, _ in points) - grow, min(y for _, y in points) - grow
    x1, y1 = max(x for x, _ in points) + grow, max(y for _, y in points) + grow
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


class _Outlines:
    """KiCad's own outline of a text (``KiCad.get_text_as_shapes``), its strokes grown by half their width: what a
    TrueType text draws, which no table of advances measures. Asked of the KiCad the edit has open, through the
    board's own client."""

    def __init__(self, board: Any) -> None:
        self.board = board
        self.kicad: Any = None

    def points(self, text: Any) -> list[XY]:
        """The corners of a box round each stroke and the points of each polygon of KiCad's outline of ``text`` (a
        KiPy ``Text``), on the board."""
        if self.kicad is None:
            from kicode.kicad import KiCad  # pyrefly: ignore[missing-import]

            self.kicad = KiCad.from_client(self.board.client)
        found: list[XY] = []
        for compound in self.kicad.get_text_as_shapes(text):
            for shape in compound.shapes:
                reach = (shape.attributes.stroke.width / NM / 2) if shape.attributes.stroke is not None else 0.0
                ends = [_mm(getattr(shape, name)) for name in ("start", "end", "mid", "center")
                        if hasattr(shape, name) and not callable(getattr(shape, name))]
                if hasattr(shape, "radius") and hasattr(shape, "center") and callable(shape.radius):
                    reach += shape.radius() / NM
                for polygon in getattr(shape, "polygons", None) or ():
                    found += _polyline(polygon.outline, CHORD_TOLERANCE)
                    reach = max(reach, CHORD_TOLERANCE)
                found += [(x + dx, y + dy) for x, y in ends for dx in (-reach, reach) for dy in (-reach, reach)]
        return found

    def close(self) -> None:
        """Let the KiCad object go without closing the edit's own client (KiPy's ``KiCad`` closes its client when
        it is collected)."""
        if self.kicad is not None:
            del self.kicad._client
            self.kicad = None


def _text_copper(fx: _Effects, text: str, at: XY, angle: float, outline: Any = None, outlines: _Outlines | None = None,
                 upright: bool = False) -> tuple[Shape, ...]:
    """A text's copper, the text ``text`` anchored ``at`` and turned ``angle`` as KiCad places it; an ``upright``
    one (a footprint's, which KiCad turns half round where it would read upside down, about its anchor, measured)
    at both angles. A TrueType one (``outline``, the KiPy ``Text``) is KiCad's own outline of it."""
    if upright and not fx.truetype and cos_sin_degrees(angle)[0] < 1e-9:
        return (*_text_copper(fx, text, at, angle, outline, outlines),
                *_text_copper(fx, text, at, angle - 180, outline, outlines))
    if fx.truetype:
        drawn = outlines.points(outline) if outlines is not None and outline is not None else []
        if not drawn:
            return ()
        letters = _unturned(drawn, at, angle)
    else:
        letters = _letters(text, fx)
    if fx.knockout:
        # KiCad's knockout: the letters' box in their frame grown by max(stroke / 2, height / 9)
        # (GetKnockoutTextMargin), filled, square cornered.
        return (Shape.polygon(_turned(_box_of(letters, max(fx.thickness / 2, fx.size[0] / 9)), at, angle)),)
    if fx.truetype:
        return (Shape.polygon(hull(_turned(letters, at, angle))),)
    return (Shape.polygon(_turned(letters, at, angle)),)


def _text_box_copper(box: Any, stroke: float, outlines: _Outlines) -> tuple[Shape, ...]:
    """A text box's (or a table cell's) copper: its box, filled, grown by half of ``stroke`` (its border's, drawn
    or not), and its text where that may lie past the box. A TrueType text is KiCad's outline of it. A stroke-font
    text is laid out as KiCad lays out a text box's (``GetDrawPos``: from the margin of the side it is justified to,
    or the middle, in the box's own frame, along its text); one whose every line is no wider than the box inside
    its margins is not wrapped, and is the box and its letters' box (``_letters``) there. One wider KiCad wraps, and
    it may spill past the box however it is wrapped: the box is grown along and across its text by the most its
    letters can reach from their anchor (the widest and tallest of the text unwrapped and of one word a line), the
    anchor in the box (or as far past it as a margin is wider than the box). ``box`` is KiPy's ``TextBox``."""
    (x0, y0), (x1, y1) = _mm(box.top_left), _mm(box.bottom_right)
    (x0, x1), (y0, y1) = sorted((x0, x1)), sorted((y0, y1))
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    shape = Shape.polygon(corners, stroke / 2)
    text = box.value
    if not text.strip():
        return (shape,)
    fx = _effects(box.attributes)
    if fx.truetype:
        drawn = outlines.points(box)
        return (shape, Shape.polygon(hull(drawn))) if drawn else (shape,)
    # The text's frame: x along it, y down across it, from where the box's corners are least on both: KiCad holds
    # a text box square to the board, its text turned by its own angle.
    angle = box.attributes.angle
    u, v = rotate(1.0, 0.0, angle), rotate(0.0, 1.0, angle)
    along = [c[0] * u[0] + c[1] * u[1] for c in corners]
    down_ = [c[0] * v[0] + c[1] * v[1] for c in corners]
    u0, v0 = min(along), min(down_)
    across, down = max(along) - u0, max(down_) - v0

    def board_point(x: float, y: float) -> XY:
        return (u0 + x) * u[0] + (v0 + y) * v[0], (u0 + x) * u[1] + (v0 + y) * v[1]

    proto = box.proto
    margins = [abs(getattr(proto, name).value_nm) / NM for name in ("margin_left", "margin_top", "margin_right",
                                                                     "margin_bottom")]
    left, top, right, bottom = margins
    (_, wide), justify = fx.size, fx.justify
    ax = left if "left" in justify else across - right if "right" in justify else across / 2
    ay = top if "top" in justify else down - bottom if "bottom" in justify else down / 2
    letters = [(ax + x, ay + y) for x, y in _letters(text, fx)]
    if max(_advance(line) for line in text.split("\n")) * wide <= across - left - right:  # not wrapped
        (lx0, ly0), (lx1, ly1) = letters[0], letters[2]
        if 0 <= lx0 and lx1 <= across and 0 <= ly0 and ly1 <= down:
            return (shape,)
        return (shape, Shape.polygon([board_point(x, y) for x, y in letters]))
    words = _letters("\n".join(text.split()), fx)
    reach = (max(letters[1][0] - letters[0][0], letters[2][1] - letters[0][1], words[1][0] - words[0][0],
                 words[2][1] - words[0][1]) + max([0.0] + [margin - min(across, down) for margin in margins]))
    grown = [(-reach, -reach), (across + reach, -reach), (across + reach, down + reach), (-reach, down + reach)]
    return (Shape.polygon([board_point(x, y) for x, y in grown], stroke / 2),)


#: A barcode's text, below its symbol (KiCad 10.99, measured with its bounding box): of the text height, centred,
#: its foot 1 mm + 1.125 text heights below the symbol; the router takes 1 mm + 1.25 text heights, and the text's
#: advance a quarter of a text height wider. A knockout fills a box 0.4 mm round both.
_BARCODE_GAP, _BARCODE_TEXT, _BARCODE_KNOCKOUT = 1.0, 1.25, 0.4
#: What KiCad's DRC holds other copper to from a barcode, whatever its net's clearance ("barcode visual
#: separation", a default constraint of 1 mm, measured).
_BARCODE_SEPARATION = 1.0


def _barcode_copper(barcode: Any, part: Any | None) -> tuple[Shape, ...]:
    """A barcode's copper: its symbol fills its size round its anchor, its text (unless hidden) below it, turned
    by its angle; in a footprint, the disc round its anchor that holds that box however it is turned."""
    width, height = barcode.width / NM, barcode.height / NM
    if width <= 0 or height <= 0:
        return ()
    center, angle = _mm(barcode.position), barcode.orientation.degrees
    half, top, foot = width / 2, -height / 2, height / 2
    text, size = barcode.text, barcode.text_height / NM
    if text.strip() and size > 0 and barcode.show_text:
        half = max(half, _advance(text) * size / 2 + size / 4)
        foot = height / 2 + _BARCODE_GAP + _BARCODE_TEXT * size
    grow = _BARCODE_KNOCKOUT if barcode.knockout else 0.0
    box = [(-half - grow, top - grow), (half + grow, top - grow), (half + grow, foot + grow), (-half - grow, foot + grow)]
    if part is not None:
        # KiCad 10.99's DRC takes a footprint's barcode's position in the footprint's frame as the board's (measured):
        # both places.
        reach = max(math.hypot(x, y) for x, y in box)
        origin, turn = _mm(part.position), part.orientation.degrees
        local = rotate(center[0] - origin[0], center[1] - origin[1], -turn)
        return tuple(Shape.point(x, y, reach) for x, y in (center, local))
    return (Shape.polygon([(center[0] + x, center[1] + y) for x, y in (rotate(px, py, angle) for px, py in box)]),)


def _bounds(box: Any) -> Shape:
    """KiCad's own bounding box of an item (a KiPy ``Box2``), filled."""
    (x, y), (w, h) = _mm(box.pos), _mm(box.size)
    return Shape.polygon([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])


_VARIABLE = re.compile(r"\$\{([^}]+)\}")


def _drawn_copper(board: Any, copper: Sequence[str], footprints: Sequence[Any]) -> list[Graphic]:
    """Every text, text box, table, barcode and dimension on a copper layer, the board's and the footprints' (their
    fields and texts with ``${REFERENCE}`` and its kin substituted, as KiCad shows them); a hidden field draws none.
    Each holds KiCad's own bounding box of it as well (``get_item_bounding_box``)."""
    from kicode.board_types import BoardText, BoardTextBox, Dimension, Field  # pyrefly: ignore[missing-import]

    outlines = _Outlines(board)
    found: list[tuple[Any, Graphic]] = []
    try:
        items: list[tuple[Any, Any, Any]] = []  # (item, its footprint or None, the text it shows)
        items += [(item, None, None) for item in (*board.get_text(), *board.get_tables(), *board.get_barcodes(),
                                                  *board.get_dimensions())]
        for part in footprints:
            ref, value = part.reference_field.text.value, part.value_field.text.value
            fields = {field.name: field.text.value for field in part.definition.items if isinstance(field, Field)}
            fields.update({"Reference": ref, "Value": value})
            for item in (*part.texts_and_fields, *(item for item in part.definition.items
                                                   if type(item).__name__ in ("Table", "Barcode")
                                                   or isinstance(item, Dimension))):
                if isinstance(item, Field):
                    if not item.visible:
                        continue
                    item = item.text
                shown = None
                if isinstance(item, BoardText):
                    shown = _VARIABLE.sub(lambda match: {"REFERENCE": ref, "VALUE": value}.get(
                        match.group(1), fields.get(match.group(1), match.group(0))), item.value)
                items.append((item, part, shown))
        for item, part, shown in items:
            kind = type(item).__name__
            if kind == "Table":
                strokes = [stroke.width / NM for stroke in (item.border_stroke, item.separators_stroke) if stroke is not None]
                stroke = max(strokes + [0.0])
                for cell in item.cells:
                    layer = _layer_name(cell.text.layer)
                    if layer in copper:
                        found.append((cell.text, Graphic(None, layer, _text_box_copper(cell.text.as_textbox(), stroke,
                                                                                        outlines))))
                continue
            layer = _layer_name(item.layer)
            if layer not in copper:
                continue
            if isinstance(item, BoardText):
                text = shown if shown is not None else item.value
                if not text.strip():
                    continue
                fx = _effects(item.attributes, item.proto.knockout)
                outline = item.as_text()
                if fx.truetype and shown is not None:
                    outline.value = shown
                shapes = _text_copper(fx, text, _mm(item.position), item.attributes.angle, outline, outlines,
                                      upright=part is not None)
                found.append((item, Graphic(None, layer, shapes)))
            elif isinstance(item, BoardTextBox):
                # its border: KiCad's bounding box of it holds the stroke, which KiPy's text box does not give
                found.append((item, Graphic(None, layer, _text_box_copper(item.as_textbox(), 0.0, outlines))))
            elif kind == "Barcode":
                found.append((item, Graphic(None, layer, _barcode_copper(item, part), _BARCODE_SEPARATION)))
            else:  # a dimension: KiCad's own box of what it draws (its lines, arrows and text), and its text's copper
                text = item.text
                shapes: tuple[Shape, ...] = ()
                if text.value.strip():
                    shapes = _text_copper(_effects(text.attributes), text.value, _mm(text.position), text.attributes.angle,
                                          text, outlines)
                found.append((item, Graphic(None, layer, shapes)))
    finally:
        outlines.close()
    out = []
    for item, graphic in found:
        box = board.get_item_bounding_box(item, include_text=True)
        shapes = graphic.shapes + ((_bounds(box),) if box is not None else ())
        if shapes:
            out.append(Graphic(graphic.net, graphic.layer, shapes, graphic.clearance))
    return out


# --- the board -------------------------------------------------------------------------------------------------


def read_copper(board: Any) -> BoardCopper:
    """The board an edit has open (KiPy's ``Board``), as the router sees it."""
    from kicode.board_types import ArcTrack  # pyrefly: ignore[missing-import]

    count = board.get_copper_layer_count()
    copper = ("F.Cu", *(f"In{index}.Cu" for index in range(1, count - 1)), "B.Cu") if count >= 2 else ("F.Cu",)
    rules = board.get_design_rules().rules
    masks = rules.solder_mask_paste
    expansion, min_width = masks.mask_expansion / NM, masks.mask_min_width / NM
    mask_to_copper = masks.mask_to_copper_clearance / NM
    tented = {"front": rules.via_protection.tent_front, "back": rules.via_protection.tent_back}
    footprints = list(board.get_footprints())
    parts = {part.id.value: part for part in footprints}
    pads, holes = _read_pads(board, copper, parts, expansion)
    tracks: list[Track] = []
    for track in board.get_tracks():
        layer, width = _layer_name(track.layer), track.width / NM
        if layer not in copper or width <= 0:
            continue
        start, end = _mm(track.start), _mm(track.end)
        if isinstance(track, ArcTrack):
            shape = Shape.arc_through(start, _mm(track.mid), end, width / 2)
        else:
            shape = Shape.segment(start, end, width / 2)
        tracks.append(Track(_net(track), layer, width, shape, (start, end), track.id.value.lower() or None))
    vias = []
    for via in board.get_vias():
        span = _span(via, copper)
        vias.append(Via(_net(via), _mm(via.position), via.diameter / NM, via.drill_diameter / NM, span,
                        via.id.value.lower() or None, _untented(via, tented, copper, span)))
    zones = [*((zone, None) for zone in board.get_zones()),
             *((item, part) for part in footprints for item in part.definition.items if type(item).__name__ == "Zone")]
    keepouts = [keepout for keepout in (_keepout(zone, copper, part) for zone, part in zones) if keepout is not None]
    shapes = [*board.get_shapes(), *(shape for part in footprints for shape in part.definition.shapes)]
    graphics: list[Graphic] = []
    edges: list[list[XY]] = []
    for shape in shapes:
        drawn = _graphic(shape)
        if drawn is None:
            continue
        points, closed, past = drawn
        layer = _layer_name(shape.layer)
        if layer == "Edge.Cuts":
            edges.append(points + [points[0]] if closed else points)
        elif layer in copper:
            filled = closed and shape.attributes.fill.filled
            graphics.append(Graphic(_net(shape), layer, _drawn(points, closed, filled,
                                                               shape.attributes.stroke.width / NM / 2 + past)))
    graphics += _drawn_copper(board, copper, footprints)
    lines = chain(edges)
    rings = tuple(tuple(line) for line in lines if len(line) > 3 and math.dist(line[0], line[-1]) <= CHAIN)
    open_ = tuple(tuple(line) for line in lines if tuple(line) not in rings)
    return BoardCopper(copper, tuple(pads), tuple(tracks), tuple(vias), tuple(graphics), tuple(keepouts),
                       tuple(holes), rings, open_, _untented(None, tented, copper, copper), expansion, min_width,
                       mask_to_copper)
