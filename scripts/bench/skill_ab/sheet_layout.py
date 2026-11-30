"""What one schematic sheet draws, measured from its file for ``grade.py``: each placed symbol's body box (its
library drawing, not its pins) and visible fields, the wires, labels, junctions and no-connects, in the sheet's
millimetres (y down); and what a symbol's body overlaps. A symbol is placed as its file says, by its angle and
then its mirror; text is boxed roughly (0.75 of its size a character). The standard library alone: which symbol
is which reference is KiCad's netlist's, which ``grade.py`` reads.
"""

from __future__ import annotations

import math
import re
from pathlib import Path


def sexp(text: str) -> list:
    tokens = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', text)
    stack, current = [], []
    for token in tokens:
        if token == "(":
            stack.append(current)
            current = []
        elif token == ")":
            done, current = current, stack.pop()
            current.append(done)
        else:
            current.append(token[1:-1] if token.startswith('"') else token)
    return current[0]


def kids(node, head) -> list:
    return [c for c in node if isinstance(c, list) and c and c[0] == head]


def kid(node, head):
    found = kids(node or [], head)
    return found[0] if found else None


def xy(node) -> tuple[float, float]:
    return float(node[1]), float(node[2])


def walk(node, points: list, pins: list) -> None:
    """A library symbol's drawing, its units' too: its body points into ``points``, its pins' ends into ``pins``."""
    for c in node:
        if not isinstance(c, list) or not c:
            continue
        if c[0] == "rectangle":
            points.extend([xy(kid(c, "start")), xy(kid(c, "end"))])
        elif c[0] in ("polyline", "bezier"):
            points.extend(xy(p) for p in kids(kid(c, "pts") or [], "xy"))
        elif c[0] == "circle":
            (x, y), radius = xy(kid(c, "center")), float(kid(c, "radius")[1])
            points.extend([(x - radius, y - radius), (x + radius, y + radius)])
        elif c[0] == "arc":
            points.extend(xy(kid(c, k)) for k in ("start", "mid", "end") if kid(c, k))
        elif c[0] == "pin":
            pins.append(((kid(c, "number") or ["", ""])[1], xy(kid(c, "at"))))
        elif c[0] == "symbol":
            walk(c, points, pins)


def drawings(root) -> dict:
    """Each library symbol's body points and its pins' ends (number, point), in the library's frame (y up)."""
    out = {}
    for symbol in kids(kid(root, "lib_symbols") or [], "symbol"):
        out[symbol[1]] = ([], [])
        walk(symbol, *out[symbol[1]])
    return out


def placement(angle: float, mirror: str | None) -> tuple[int, int, int, int]:
    """How a symbol's library drawing (y up) lands on the sheet (y down), as (a, b, c, d) of x' = ax + by,
    y' = cx + dy: turned ``angle`` degrees counter-clockwise, then mirrored on the sheet, ``x`` across the x axis
    (its y negated) and ``y`` across the y axis (its x negated), as KiCad places a symbol it saved so."""
    turn = math.radians(angle)
    cos, sin = round(math.cos(turn)), round(math.sin(turn))
    a, b, c, d = cos, -sin, -sin, -cos
    if mirror == "x":
        c, d = -c, -d
    elif mirror == "y":
        a, b = -a, -b
    return a, b, c, d


def place(matrix, at, point):
    a, b, c, d = matrix
    return at[0] + a * point[0] + b * point[1], at[1] + c * point[0] + d * point[1]


def text_box(x, y, angle, size, text, justify=()):
    width, height = max(1, len(text)) * size * 0.75, size
    upright = round(angle) % 180 == 90
    if upright:
        width, height = height, width
    cx = x + (0 if upright else width / 2 if "left" in justify else -width / 2 if "right" in justify else 0)
    cy = y + (0 if upright else -height / 2 if "bottom" in justify else height / 2 if "top" in justify else 0)
    return cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2


def boxes_meet(a, b, eps=0.01) -> bool:
    return a[0] < b[2] - eps and b[0] < a[2] - eps and a[1] < b[3] - eps and b[1] < a[3] - eps


def crosses(a, b, c, d) -> bool:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def wire_in_box(p, q, box, eps=0.01) -> bool:
    x0, y0, x1, y1 = box[0] + eps, box[1] + eps, box[2] - eps, box[3] - eps
    if x0 >= x1 or y0 >= y1:
        return False
    if any(x0 < r[0] < x1 and y0 < r[1] < y1 for r in (p, q)):
        return True
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return any(crosses(p, q, corners[i], corners[(i + 1) % 4]) for i in range(4))


def layout(path: Path, refs: dict[str, str]) -> dict:
    """The sheet ``path`` draws; ``refs`` names each symbol on it by its uuid (KiCad's netlist's references)."""
    root = sexp(path.read_text(encoding="utf-8"))
    library = drawings(root)
    symbols = []
    for node in kids(root, "symbol"):
        uuid = (kid(node, "uuid") or [None, ""])[1].lower()
        at = kid(node, "at")
        position, angle = xy(at), float(at[3]) if len(at) > 3 else 0.0
        ref = refs.get(uuid) or next((p[2] for p in kids(node, "property") if p[1] == "Reference"), "?")
        points, _ = library.get((kid(node, "lib_name") or kid(node, "lib_id"))[1], ([], []))
        matrix = placement(angle, (kid(node, "mirror") or [None, None])[1])
        placed = [place(matrix, position, p) for p in points]
        xs, ys = [p[0] for p in placed], [p[1] for p in placed]
        box = (min(xs), min(ys), max(xs), max(ys)) if placed else None
        fields = []
        for prop in kids(node, "property"):
            effects = kid(prop, "effects") or []
            hidden = any(isinstance(c, list) and c and c[0] == "hide" and (len(c) == 1 or c[1] == "yes")
                         for c in [*effects, *prop])
            if hidden or "hide" in effects or not prop[2]:
                continue
            fat, size = kid(prop, "at"), float((kid(kid(effects, "font"), "size") or [0, 1.27])[1])
            justify = tuple(kid(effects, "justify")[1:]) if kid(effects, "justify") else ()
            turn = float(fat[3]) if len(fat) > 3 else 0
            fields.append((prop[1], prop[2], text_box(*xy(fat), turn, size, prop[2], justify)))
        symbols.append({"ref": ref, "box": box, "fields": fields})
    wires = [(xy(kid(w, "pts")[1]), xy(kid(w, "pts")[2]), (kid(w, "uuid") or [None, ""])[1])
             for w in kids(root, "wire")]
    labels = []
    for kind in ("label", "global_label", "hierarchical_label"):
        for node in kids(root, kind):
            at = kid(node, "at")
            size = float((kid(kid(kid(node, "effects"), "font"), "size") or [0, 1.27])[1])
            (x, y), angle = xy(at), float(at[3]) if len(at) > 3 else 0
            length = len(node[1]) * size * 0.75 + (size if kind != "label" else 0)
            dx, dy = round(math.cos(math.radians(angle)), 9), round(-math.sin(math.radians(angle)), 9)
            end, half = (x + dx * length, y + dy * length), size * 0.75
            wide, tall = half if dx == 0 else 0, half if dy == 0 else 0
            labels.append((f"{kind} '{node[1]}'", (min(x, end[0]) - wide, min(y, end[1]) - tall,
                                                   max(x, end[0]) + wide, max(y, end[1]) + tall)))
    for kind, radius in (("junction", 0.5), ("no_connect", 0.7)):
        for node in kids(root, kind):
            x, y = xy(kid(node, "at"))
            labels.append((f"{kind} at {(x, y)}", (x - radius, y - radius, x + radius, y + radius)))
    return {"symbols": symbols, "wires": wires, "marks": labels}


def overlaps(path: Path, refs: dict[str, str], ref: str, old_wires: set) -> tuple[list[str], list[str]]:
    """What symbol ``ref``'s body overlaps on the sheet ``path`` (another body or a field, a wire, a label, a
    junction or a no-connect), and, for a human, its fields and the wires not in ``old_wires`` that lie over other
    things. ``refs`` is ``layout``'s."""
    drawn = layout(path, refs)
    mine = next(s for s in drawn["symbols"] if s["ref"] == ref)
    others = [s for s in drawn["symbols"] if s is not mine]
    box, hits, notes = mine["box"], [], []
    for other in others:
        if other["box"] and boxes_meet(box, other["box"]):
            hits.append(f"body of {other['ref']}")
        hits += [f"{other['ref']}'s {name} '{text}'" for name, text, field in other["fields"] if boxes_meet(box, field)]
    hits += [f"wire {p}-{q}" for p, q, _ in drawn["wires"] if wire_in_box(p, q, box)]
    hits += [mark for mark, mark_box in drawn["marks"] if boxes_meet(box, mark_box)]
    for name, _, field in mine["fields"]:
        notes += [f"{ref}'s {name} over the body of {o['ref']}" for o in others
                  if o["box"] and boxes_meet(field, o["box"])]
        notes += [f"{ref}'s {name} over wire {p}-{q}" for p, q, _ in drawn["wires"] if wire_in_box(p, q, field)]
    notes += [f"new wire {p}-{q} over the body of {o['ref']}" for p, q, uuid in drawn["wires"] if uuid not in old_wires
              for o in drawn["symbols"] if o["box"] and wire_in_box(p, q, o["box"])]
    return hits, notes
