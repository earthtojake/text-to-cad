"""Assembly guides: ``@assembly_guide``, :class:`Guide` and :class:`Step`.

An assembly guide is a DOCUMENT derived from an assembly: the build split into steps,
each drawn as clean line art projected from the parts' own geometry -- the parts
fitted so far in grey, the parts this step adds in black and pulled back along the
way they go on, a dashed line to where each one lands, and a lettered balloon per
kind of part. It is the picture book that comes in a flat-pack box, made from the
model, so moving a hole moves the drawing.

Usage::

    from cad.assembly_guide import assembly_guide, Guide
    from bracket import bracket, base_plate, screws      # the model's own parts

    @assembly_guide(out="../guide")
    def bracket_guide():
        guide = Guide("Bracket", base=[base_plate()])
        step = guide.step("Fit the bracket to the base plate")
        step.add(bracket(), item="A", name="bracket", move=(0, 0, 40))
        step.add(screws(), item="B", name="M4x10 socket head screw", move=(0, 0, 25),
                 true_size=True, bom="m4-x-10-socket-head-screw")
        return guide

    if __name__ == "__main__":
        bracket_guide()

Running the script writes, in ``out``:

- ``step-01.svg``, ... one drawing per step;
- ``item-A.svg``, ... one picture per item, and for an item marked ``true_size``
  a side view sized in millimetres, so it prints at 1:1 and a screw can be held
  against the page;
- ``guide.json``: the steps, the items each uses and how many, and the items with
  their totals and the BOM ids given, for a viewer or a BOM tool to build on.

Each step's grey context is the guide's ``base`` and every part added by an
earlier step, where it was fitted; ``guide.step(..., base=[...])`` starts the
context again from those shapes, for a sub-assembly built on its own: the steps after
it carry on from there. ``move`` is the vector, in model millimetres, from
where a part ends up to where the step draws it: the way it goes on, reversed.
A part that is not moved is drawn in place.

The drawings carry no hidden lines and no dimensions: an assembly step shows what
you see from where you stand. Bytes are a function of the content.

Import discipline: nothing here pulls in the CAD kernel at module scope.
"""
from __future__ import annotations

import functools
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

__all__ = ["assembly_guide", "Guide", "Step", "VIEWS"]

#: Where the reader stands relative to the assembly, and which way is up. ``iso``
#: and its three turns are the pictorial views a guide is drawn in; the six
#: orthographic ones are there for a step that reads best square on.
VIEWS = {
    "iso": ((1.0, -1.0, 1.0), (0.0, 0.0, 1.0)),
    "iso-back": ((-1.0, 1.0, 1.0), (0.0, 0.0, 1.0)),
    "iso-left": ((-1.0, -1.0, 1.0), (0.0, 0.0, 1.0)),
    "iso-right": ((1.0, 1.0, 1.0), (0.0, 0.0, 1.0)),
    "top": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    "bottom": ((0.0, 0.0, -1.0), (0.0, -1.0, 0.0)),
    "front": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "back": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "right": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "left": ((-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
}

_ITEM_ID = re.compile(r"^[A-Za-z0-9]{1,3}$")
#: Drawing width in SVG units; heights follow the picture.
_STEP_W, _ICON_W = 1000.0, 220.0
_PAD = 70.0
_INK, _GREY = "#111111", "#a3a3a3"
_FONT = "Helvetica, Arial, sans-serif"


@dataclass
class _Added:
    shapes: list
    item: str
    move: tuple[float, float, float]


@dataclass
class Step:
    """One step of a guide: the parts it adds, where from, and what it is drawn against."""

    guide: "Guide"
    title: str
    note: str = ""
    view: str = "iso"
    base: Sequence | None = None
    #: The margin around the step's own parts, as a fraction of their size; None
    #: draws the whole assembly.
    zoom: float | None = 0.35
    _added: list[_Added] = field(default_factory=list)

    def add(self, shapes, *, item: str, name: str | None = None, move=(0.0, 0.0, 0.0), bom: str | None = None,
            true_size: bool = False) -> "Step":
        """Fit ``shapes`` (one shape or a list of the same part, placed where they end
        up) as ``item``. ``name``, ``bom`` and ``true_size`` describe the item the
        first time it is used and must agree if given again."""
        if isinstance(shapes, (list, tuple)):
            shapes = list(shapes)
        else:
            shapes = [shapes]
        if not shapes:
            raise ValueError(f"step {self.title!r}: item {item!r} was given no shapes")
        try:
            move = tuple(float(v) for v in move)
        except (TypeError, ValueError) as exc:
            raise TypeError(f"move= must be an (x, y, z) vector in millimetres, got {move!r}") from exc
        if len(move) != 3 or not all(math.isfinite(v) for v in move):
            raise ValueError(f"move= must be a finite (x, y, z) vector in millimetres, got {move!r}")
        self.guide._item(item, name, bom, true_size, shapes[0])
        self._added.append(_Added(shapes, item, move))
        return self

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for a in self._added:
            out[a.item] = out.get(a.item, 0) + len(a.shapes)
        return out


@dataclass
class Guide:
    """A guide: a title, the context every step starts from, and its steps in order."""

    title: str
    base: Sequence = ()
    steps: list[Step] = field(default_factory=list)
    items: dict[str, dict] = field(default_factory=dict)

    def step(self, title: str, *, note: str = "", view: str = "iso", base: Sequence | None = None,
             zoom: float | None = 0.35) -> Step:
        if view not in VIEWS:
            raise ValueError(f"unknown view {view!r}; one of {sorted(VIEWS)}")
        if not str(title).strip():
            raise ValueError("a step needs a title: the one line a reader follows")
        if zoom is not None and not (zoom >= 0):
            raise ValueError("zoom= is a margin, 0 or more, or None for the whole assembly")
        step = Step(self, str(title), str(note), view, None if base is None else list(base), zoom)
        self.steps.append(step)
        return step

    def _item(self, item, name, bom, true_size, shape) -> None:
        if not isinstance(item, str) or not _ITEM_ID.match(item):
            raise ValueError(f"item {item!r} must be 1-3 letters or digits, as printed in its balloon")
        known = self.items.get(item)
        if known is None:
            self.items[item] = {"id": item, "name": name or getattr(shape, "label", None) or item, "bom": bom,
                                "true_size": bool(true_size), "_shape": shape}
            return
        for key, value in (("name", name), ("bom", bom)):
            if value is not None and known[key] != value:
                raise ValueError(f"item {item!r} is {known[key]!r} already; a second {key} {value!r} "
                                 "would print two parts under one letter")
        if true_size and not known["true_size"]:
            known["true_size"] = True


# --- geometry ---------------------------------------------------------------------------

def _camera(shapes, view):
    from build123d import Compound, Vector
    from OCP.gp import gp_Ax1, gp_Ax2

    direction, up = VIEWS[view]
    bbox = Compound(children=list(shapes)).bounding_box()
    d = Vector(*direction).normalized()
    origin = bbox.center() + d * (max(bbox.size.length, 1.0) * 10.0)
    ax = gp_Ax2()
    ax.SetAxis(gp_Ax1(origin.to_pnt(), d.to_dir()))
    ax.SetYDirection(Vector(*up).normalized().to_dir())
    x, y, o = ax.XDirection(), ax.YDirection(), ax.Location()

    def to2d(p) -> tuple[float, float]:
        v = (p[0] - o.X(), p[1] - o.Y(), p[2] - o.Z())
        return (v[0] * x.X() + v[1] * x.Y() + v[2] * x.Z(), v[0] * y.X() + v[1] * y.Y() + v[2] * y.Z())

    return ax, to2d


def _polylines(compound) -> list[list[tuple[float, float]]]:
    from build123d import Edge, GeomType
    from build123d.topology import downcast
    from OCP.BRepLib import BRepLib
    from OCP.TopAbs import TopAbs_ShapeEnum
    from OCP.TopExp import TopExp_Explorer

    out = []
    if compound is None or compound.IsNull():
        return out
    explorer = TopExp_Explorer(downcast(compound), TopAbs_ShapeEnum.TopAbs_EDGE)
    while explorer.More():
        raw = downcast(explorer.Current())
        # Without this the curve is 2D only and later reads segfault.
        BRepLib.BuildCurves3d_s(raw, 1e-9)
        edge = Edge(raw)
        n = 1 if edge.geom_type == GeomType.LINE else max(8, min(96, int(edge.length / 0.6)))
        out.append([(p.X, p.Y) for p in (edge.position_at(i / n) for i in range(n + 1))])
        explorer.Next()
    return out


def _project(groups, view):
    """Hidden-line projection of several groups at once, so each hides the others,
    returned per group as (outline polylines, inner polylines). Tangent transitions
    are left out: line art draws where a surface turns away, not where a fillet
    meets a face."""
    from build123d import Compound
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape

    groups = [list(g) for g in groups]
    every = [s for g in groups for s in g]
    ax, to2d = _camera(every, view)
    hlr = HLRBRep_Algo()
    # HLR numbers the shapes it is given from 1; an empty group is given none.
    index, numbers = 0, []
    for g in groups:
        if g:
            index += 1
            hlr.Add(Compound(children=g).wrapped)
        numbers.append(index if g else None)
    hlr.Projector(HLRAlgo_Projector(ax))
    hlr.Update()
    hlr.Hide()
    out = []
    for number in numbers:
        if number is None:
            out.append(([], []))
            continue
        hlr.Select(number)
        shapes = HLRBRep_HLRToShape(hlr)
        out.append((_polylines(shapes.OutLineVCompound()), _polylines(shapes.VCompound())))
    return out, to2d


class _Frame:
    """Model-projected millimetres to SVG units: fitted to a width, y down."""

    def __init__(self, points, width, pad):
        xs, ys = [p[0] for p in points] or [0.0], [p[1] for p in points] or [0.0]
        self.x0, self.y1 = min(xs), max(ys)
        span = max(max(xs) - self.x0, max(ys) - min(ys), 1e-6)
        self.s = (width - 2 * pad) / span
        self.pad = pad
        self.w = width
        self.h = (max(ys) - min(ys)) * self.s + 2 * pad

    def __call__(self, p):
        return (self.pad + (p[0] - self.x0) * self.s, self.pad + (self.y1 - p[1]) * self.s)


def _path(lines, f) -> str:
    return "".join("M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in map(f, line)) for line in lines if line)


def _moved(shape, move):
    from build123d import Location, Vector

    return shape.moved(Location(Vector(*move))) if any(move) else shape


def _centre(shape):
    c = shape.bounding_box().center()
    return (c.X, c.Y, c.Z)


# --- drawing ----------------------------------------------------------------------------

def _balloon_spots(anchors, centre, frame, r):
    """Each balloon pushed out from the picture's centre along its own ray, then
    nudged clear of the balloons already placed."""
    spots = []
    for ax_, ay in anchors:
        dx, dy = ax_ - centre[0], ay - centre[1]
        n = math.hypot(dx, dy) or 1.0
        dx, dy = dx / n, dy / n
        if n < 1.0:
            dx, dy = 0.7071, -0.7071
        dist = 60.0
        for _ in range(40):
            bx, by = ax_ + dx * dist, ay + dy * dist
            bx = min(max(bx, r + 4), frame.w - r - 4)
            by = min(max(by, r + 4), frame.h - r - 4)
            if all(math.hypot(bx - sx, by - sy) > 2.4 * r for sx, sy in spots):
                break
            dist += 18.0
        spots.append((bx, by))
    return spots


def _window(focus, every, zoom):
    """Corners of the region to draw: the focus with a margin of ``zoom`` times its
    size on each side, never smaller than a third of the whole picture, and never
    beyond it."""
    if zoom is None or not focus:
        return every
    xs, ys = [p[0] for p in focus], [p[1] for p in focus]
    ax, ay = [p[0] for p in every], [p[1] for p in every]
    whole = max(max(ax) - min(ax), max(ay) - min(ay))
    span = max(max(xs) - min(xs), max(ys) - min(ys), whole / 3.0)
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    half = span * (0.5 + zoom)
    x0, x1 = max(cx - half, min(ax)), min(cx + half, max(ax))
    y0, y1 = max(cy - half, min(ay)), min(cy + half, max(ay))
    return [(x0, y0), (x1, y1)]


def _step_svg(step: Step, context: list) -> str:
    moved = [[_moved(s, a.move) for s in a.shapes] for a in step._added]
    new = [s for group in moved for s in group]
    (base_out, base_in), (new_out, new_in) = _project([context, new], step.view)[0]
    _, to2d = _camera(context + new, step.view)
    every = [p for lines in (base_out, base_in, new_out, new_in) for line in lines for p in line]
    # Frame what the step is about: the parts it adds, where they are drawn and where
    # they land, with room around them; the context runs off the edge of the picture.
    focus = [p for lines in (new_out, new_in) for line in lines for p in line]
    focus += [to2d(_centre(s)) for a in step._added for s in a.shapes]
    points = _window(focus, every, step.zoom)
    frame = _Frame(points, _STEP_W, _PAD + 40)
    dashes, anchors, letters = [], [], []
    seen: set[str] = set()
    for a, group in zip(step._added, moved):
        for shape, placed in zip(a.shapes, group):
            if any(a.move):
                dashes.append((frame(to2d(_centre(placed))), frame(to2d(_centre(shape)))))
        if a.item not in seen:
            seen.add(a.item)
            anchors.append(frame(to2d(_centre(group[0]))))
            letters.append(a.item)
    r = 19.0
    middle = (sum(x for x, _ in anchors) / max(len(anchors), 1), sum(y for _, y in anchors) / max(len(anchors), 1))
    cx = frame.w / 2 if not points else middle[0]
    spots = _balloon_spots(anchors, (cx, frame.h / 2), frame, r)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {frame.w:.0f} {frame.h:.0f}" '
         f'font-family="{_FONT}">',
         '<rect width="100%" height="100%" fill="#fff"/>',
         f'<clipPath id="c"><rect width="{frame.w:.0f}" height="{frame.h:.0f}"/></clipPath>',
         f'<g fill="none" stroke-linecap="round" stroke-linejoin="round" clip-path="url(#c)">',
         f'<path stroke="{_GREY}" stroke-width="1.1" d="{_path(base_in, frame)}"/>',
         f'<path stroke="{_GREY}" stroke-width="1.8" d="{_path(base_out, frame)}"/>',
         f'<g stroke="{_INK}" stroke-width="1.3" stroke-dasharray="7 6">']
    o += [f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}"/>' for a, b in dashes]
    o += ['</g>',
          f'<path stroke="{_INK}" stroke-width="1.3" d="{_path(new_in, frame)}"/>',
          f'<path stroke="{_INK}" stroke-width="2.4" d="{_path(new_out, frame)}"/>', '</g>']
    for (ax_, ay), (bx, by), letter in zip(anchors, spots, letters):
        n = math.hypot(bx - ax_, by - ay) or 1.0
        ex, ey = bx - (bx - ax_) / n * r, by - (by - ay) / n * r
        o.append(f'<line x1="{ax_:.1f}" y1="{ay:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" stroke="{_INK}" stroke-width="1.2"/>'
                 f'<circle cx="{ax_:.1f}" cy="{ay:.1f}" r="2.6" fill="{_INK}"/>'
                 f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{r}" fill="#fff" stroke="{_INK}" stroke-width="2"/>'
                 f'<text x="{bx:.1f}" y="{by + 7.5:.1f}" text-anchor="middle" font-size="21" font-weight="700" '
                 f'fill="{_INK}">{letter}</text>')
    o.append("</svg>")
    return "\n".join(o) + "\n"


def _icon_svg(shape) -> str:
    (out, inner), = _project([[shape]], "iso")[0]
    frame = _Frame([p for line in out + inner for p in line], _ICON_W, 14)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {frame.w:.0f} {frame.h:.0f}">\n'
            f'<g fill="none" stroke="{_INK}" stroke-linecap="round" stroke-linejoin="round">'
            f'<path stroke-width="1.6" d="{_path(inner, frame)}"/><path stroke-width="3" d="{_path(out, frame)}"/>'
            "</g>\n</svg>\n")


def _true_size_svg(shape) -> tuple[str, float]:
    """A side view at 1:1: the part's longest axis across the page, the SVG sized in
    millimetres. Returns the SVG and the length it shows."""
    size = shape.bounding_box().size
    dims = [size.X, size.Y, size.Z]
    longest = max(range(3), key=lambda i: dims[i])
    look = next(i for i in (1, 2, 0) if i != longest)
    up = next(i for i in range(3) if i not in (longest, look))
    direction = tuple(-1.0 if i == look else 0.0 for i in range(3))
    upv = tuple(1.0 if i == up else 0.0 for i in range(3))
    VIEWS["_true"] = (direction, upv)
    try:
        (out, inner), = _project([[shape]], "_true")[0]
    finally:
        VIEWS.pop("_true", None)
    pts = [p for line in out + inner for p in line]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    pad = 1.0
    w, h = x1 - x0 + 2 * pad, y1 - y0 + 2 * pad
    f = lambda p: (pad + p[0] - x0, pad + y1 - p[1])  # noqa: E731
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}mm" height="{h:.2f}mm" viewBox="0 0 {w:.2f} {h:.2f}">\n'
           f'<g fill="none" stroke="{_INK}" stroke-linecap="round" stroke-linejoin="round">'
           f'<path stroke-width="0.18" d="{_path(inner, f)}"/><path stroke-width="0.3" d="{_path(out, f)}"/>'
           "</g>\n</svg>\n")
    return svg, dims[longest]


def _write(guide: Guide, out: Path) -> list[Path]:
    if not isinstance(guide, Guide):
        raise TypeError(f"an @assembly_guide function returns a Guide, got {type(guide).__name__}")
    if not guide.steps:
        raise ValueError(f"guide {guide.title!r} has no steps")
    for step in guide.steps:
        if not step._added:
            raise ValueError(f"step {step.title!r} adds nothing: a step is the parts it fits")
    out.mkdir(parents=True, exist_ok=True)
    for stale in list(out.glob("step-*.svg")) + list(out.glob("item-*.svg")):
        stale.unlink()
    written, fitted = [], list(guide.base)
    steps_json, totals = [], {}
    for n, step in enumerate(guide.steps, 1):
        if step.base is not None:
            fitted = list(step.base)
        context = list(fitted)
        name = f"step-{n:02d}.svg"
        (out / name).write_text(_step_svg(step, context), encoding="utf-8")
        written.append(out / name)
        counts = step.counts()
        for item, qty in counts.items():
            totals[item] = totals.get(item, 0) + qty
        steps_json.append({"n": n, "title": step.title, "note": step.note, "image": name,
                           "items": [{"id": i, "qty": q} for i, q in counts.items()]})
        fitted += [s for a in step._added for s in a.shapes]
    items_json = []
    for item in sorted(guide.items, key=lambda i: (len(i), i)):
        meta = guide.items[item]
        shape = meta["_shape"]
        icon = f"item-{item}.svg"
        (out / icon).write_text(_icon_svg(shape), encoding="utf-8")
        written.append(out / icon)
        entry = {"id": item, "name": meta["name"], "bom": meta["bom"], "qty": totals.get(item, 0), "icon": icon}
        if meta["true_size"]:
            svg, length = _true_size_svg(shape)
            name = f"item-{item}-1to1.svg"
            (out / name).write_text(svg, encoding="utf-8")
            written.append(out / name)
            entry.update(true_size=name, length_mm=round(length, 1))
        items_json.append(entry)
    doc = {"title": guide.title, "steps": steps_json, "items": items_json}
    (out / "guide.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    written.append(out / "guide.json")
    return written


def assembly_guide(func: Callable[..., Any] | None = None, *, out: str | Path | None = None):
    """Decorate a function that returns a :class:`Guide`. Calling it writes the
    guide's files into ``out`` (resolved against the script's folder) and returns
    their paths."""

    def apply(fn: Callable[..., Any]) -> Callable[..., Any]:
        if out is None:
            raise TypeError("@assembly_guide needs out=: the folder the guide is written to")
        import inspect

        folder = Path(out)
        if not folder.is_absolute():
            folder = (Path(inspect.getfile(fn)).resolve().parent / folder).resolve()

        @functools.wraps(fn)
        def run(*args: Any, **kwargs: Any) -> list[Path]:
            paths = _write(fn(*args, **kwargs), folder)
            for p in paths:
                print(p)
            return paths

        return run

    if func is not None:
        return apply(func)
    return apply
