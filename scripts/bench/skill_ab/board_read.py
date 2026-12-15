"""What ``grade.py`` measures of a board, read through KiCad's IPC API (KiPy) in a ``kicad_pcb.edit`` block that
changes nothing, so no board is saved:

    cad run scripts/bench/skill_ab/board_read.py OUT.json BOARD.kicad_pcb [BOARD.kicad_pcb ...]

``OUT.json`` maps each board's path to its parts (reference, position, rotation, side, and pads: number, net,
centre, and KiCad's own polygon of the pad's copper), tracks (net, layer, width, ends, an arc's points, KiCad's
length), vias (net, centre, diameter, drill) and copper pours (net, layers, fills by layer: each filled polygon
its outline and then its holes), in millimetres in KiCad's frame (y down). A rule area has no net and is left
out. Run by ``cad run``, which gives it ``cad[kicad]``; nothing of the bench imports it.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

NM = 1_000_000


def mm(vector) -> list[float]:
    return [vector.x / NM, vector.y / NM]


def layer_name(layer: int) -> str:
    from kicode.proto.board.board_types_pb2 import BoardLayer

    return BoardLayer.Name(layer).removeprefix("BL_").replace("_", ".")


def net_of(item) -> str | None:
    net = getattr(item, "net", None)
    return (net.name or None) if net is not None else None


def arc_points(start, mid, end, step: float = 5.0) -> list[list[float]]:
    """The arc through ``start``, ``mid`` and ``end`` as points at most ``step`` degrees apart."""
    (ax, ay), (bx, by), (cx, cy) = start, mid, end
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return [list(start), list(end)]
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    radius = math.hypot(ax - ux, ay - uy)
    a0, a1, am = (math.atan2(p[1] - uy, p[0] - ux) for p in (start, end, mid))
    sweep = (a1 - a0) % (2 * math.pi)
    if (am - a0) % (2 * math.pi) > sweep:  # the mid is on the other way round
        sweep -= 2 * math.pi
    count = max(2, math.ceil(abs(math.degrees(sweep)) / step))
    return [list(start)] + [[ux + radius * math.cos(a0 + sweep * k / count), uy + radius * math.sin(a0 + sweep * k / count)]
                            for k in range(1, count)] + [list(end)]


def polyline(line) -> list[list[float]]:
    out: list[list[float]] = []
    for node in line.nodes:
        if node.has_point:
            out.append(mm(node.point))
        elif node.has_arc:
            out.extend(arc_points(mm(node.arc.start), mm(node.arc.mid), mm(node.arc.end)))
    return out


def rings(polygon) -> list[list[list[float]]]:
    return [polyline(polygon.outline), *(polyline(hole) for hole in polygon.holes)]


def read(b) -> dict:
    from kicode.board_types import ArcTrack
    from kicode.proto.board.board_types_pb2 import BoardLayer

    parts, pads = [], []
    for footprint in b.get_footprints():
        part = {"ref": footprint.reference_field.text.value, "at": mm(footprint.position),
                "rotation": footprint.orientation.degrees % 360.0,
                "side": "bottom" if layer_name(footprint.layer) == "B.Cu" else "top", "pads": []}
        for pad in footprint.definition.pads:  # each position already in the board's frame
            named = {layer_name(layer) for layer in pad.padstack.layers}
            on = "F.Cu" if "F.Cu" in named or "B.Cu" not in named else "B.Cu"
            part["pads"].append({"number": pad.number, "net": net_of(pad), "at": mm(pad.position), "layer": on,
                                 "polygon": []})
            pads.append((pad, part["pads"][-1]))
        parts.append(part)
    for side in ("F.Cu", "B.Cu"):
        chosen = [(pad, out) for pad, out in pads if out["layer"] == side]
        if chosen:
            shapes = b.get_pad_shapes_as_polygons([pad for pad, _ in chosen], getattr(BoardLayer, f"BL_{side[0]}_Cu"))
            for (_, out), shape in zip(chosen, shapes):
                out["polygon"] = polyline(shape.outline) if shape is not None else []
    tracks = []
    for track in b.get_tracks():
        arc = isinstance(track, ArcTrack)
        start, end = mm(track.start), mm(track.end)
        tracks.append({"id": track.id.value.lower(), "net": net_of(track), "layer": layer_name(track.layer),
                       "width": track.width / NM, "arc": arc,
                       "points": arc_points(start, mm(track.mid), end) if arc else [start, end],
                       "length": track.length() / NM})
    vias = [{"id": via.id.value.lower(), "net": net_of(via), "at": mm(via.position), "diameter": via.diameter / NM,
             "drill": via.drill_diameter / NM} for via in b.get_vias()]
    zones = []
    for zone in b.get_zones():
        if zone.is_rule_area():
            continue
        zones.append({"net": net_of(zone), "layers": [layer_name(layer) for layer in zone.layers],
                      "fills": {layer_name(layer): [rings(polygon) for polygon in polygons]
                                for layer, polygons in zone.filled_polygons.items()}})
    return {"parts": parts, "tracks": tracks, "vias": vias, "zones": zones}


def main() -> int:
    from cad import kicad_pcb

    out, boards = Path(sys.argv[1]), sys.argv[2:]
    read_boards = {}
    for board in boards:
        with kicad_pcb.edit(board) as b:
            read_boards[board] = read(b)
    out.write_text(json.dumps(read_boards), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
