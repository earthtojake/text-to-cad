"""A DXF drawn by OCCT as the viewer's DXF pane draws it (``@cad/core`` ``lib/drawing2d``):
the whole drawing from above, fitted to the picture with the pane's margin, or the window a plan
view names (a Quick Edit view's camera: ``plan_view``), its strokes one pixel wide in their pens, its
fills flat in theirs (even-odd), its strings in their pens, set in the platform's UI face at their cap
height, stretched along their baselines to the width the drawing gives, and painted over the frame
(sRGB over, as a canvas paints), its points dots, the default pen in the look's ink, on the look's
paper (``look.DRAWING``: the light theme's, as every snapshot is); an annotation's ink over it, on
the sheet, as the pane paints it (``paint_ink``), and Measure's dimensions over that
(``overlay.paint_measurements``, through the view). A drawing has no scene: no lights, no modes, no
camera to turn, no grid, clip, Explode or Preview, and no display at all: those are refused by name
before anything is drawn.

What is drawn is what cad-occt reads of the file (``vc_drawing``, schema 4: the drawing the pane draws),
read in a reader process of the server's (``serve.Server.drawing``): the daemon's for its render process,
which it hands the drawing with the file's state, or a server of this process's own (``draw_here``).
A drawing is held as a document is (``service.Held``): ``open`` flattens the drawing (``flattened``) and
makes its shapes -- one compound of polygon edges per pen, one triangulation per fill pen, crafted as a
part's are (``shapes.py``) -- and ``draw`` frames and draws it, warm on its canvas. What the drawing holds
and does not draw (its ``skipped``) is said in a warning, ``not drawn: ...``.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

__all__ = ["Drawing", "Held", "flattened", "paint_ink", "plan_view", "refusals"]

REFUSED = {"mode": "display.mode", "grid": "the grid", "clip": "Clip", "exploded": "Explode",
           "camera": "display.camera (a lens)", "hidden": "display.hidden", "isolated": "display.isolated",
           "edges": "display.edges"}
PLAN_KEYS = frozenset({"position", "target", "up", "orthographicHalfHeight"})
PLAN_TOLERANCE = 1e-6  # how far off straight down, or off +Y up, a plan view may be: rounding, never a tilt
TEXT_LINE_HEIGHT = 1.25  # a text mark's line pitch, of its words' size (``marks.js``)
CAP_PER_EM = 0.7  # a face's cap height in ems, where the face does not say (the pane's fallback)
DESCENT = 0.2853  # a drawing string's box below its baseline, of its cap height (vc_drawing's)
POINT_RADIUS = 1.6  # a point's dot, in pixels of the picture (``DRAWING_POINT_RADIUS_CSS_PX``)
# How far a flattened curve may stray from the curve, of the drawing's size: a hundred-thousandth, so a
# drawing's own window zoomed a hundred times still shows its curves round within a pixel.
FLATNESS = 1e-5
MOST_PIECES = 64  # a cubic's most segments


def plan_view(camera: Any, name: str) -> tuple[float, float, float]:
    """A drawing's camera, checked: its plan view, the window the viewer's drawing pane shows in the
    camera shape every view speaks (``lib/drawing2d/planView.js``'s ``planCamera``) -- looking
    straight down at the sheet, +Y up, centred on ``target``, ``orthographicHalfHeight`` drawing
    units above and below. Its centre and half height; any other camera is refused by name."""
    from cad.engine.snapshot import SnapshotRefused, _numbers

    refused = SnapshotRefused(
        f"{name} is a drawing, seen from above: its camera is a plan view, {{\"position\": [x, y, d], \"target\": "
        "[x, y, 0], \"up\": [0, 1, 0], \"orthographicHalfHeight\": h}, looking straight down at the sheet with +Y up "
        "(the window a Quick Edit view of it names)", part="camera")
    if not isinstance(camera, dict) or set(camera) - PLAN_KEYS or not _numbers(camera.get("position"), 3) \
            or not _numbers(camera.get("target"), 3) or not _numbers(camera.get("up", [0, 1, 0]), 3):
        raise refused
    look = np.subtract(camera["position"], camera["target"], dtype=float)
    up = np.asarray(camera.get("up", [0, 1, 0]), float)
    half = camera.get("orthographicHalfHeight")
    reach, rise = float(np.linalg.norm(look)), float(np.linalg.norm(up))
    if not (reach > 0 and rise > 0 and abs(look[0]) <= PLAN_TOLERANCE * reach and abs(look[1]) <= PLAN_TOLERANCE * reach
            and look[2] > 0 and abs(up[0]) <= PLAN_TOLERANCE * rise and abs(up[2]) <= PLAN_TOLERANCE * rise and up[1] > 0
            and isinstance(half, (int, float)) and not isinstance(half, bool) and math.isfinite(half) and half > 0):
        raise refused
    return float(camera["target"][0]), float(camera["target"][1]), float(half)


def refusals(still: Any, name: str) -> None:
    """What a drawing does not offer, refused by name before anything renders: its camera, given,
    is a plan view (``plan_view``)."""
    from cad.engine.snapshot import SnapshotRefused

    if still.camera is not None:
        plan_view(still.camera, name)
    asked = [key for key in REFUSED if still.display.get(key) not in (None, False)]
    for flag, given in (("--preview", still.preview), ("--pose", still.pose is not None)):
        if given:
            asked.append(flag)
    if asked:
        named = ", ".join(REFUSED.get(key, key) for key in asked)
        raise SnapshotRefused(f"{name} is a drawing, drawn from above in its pens: {named} "
                              f"{'do' if len(asked) > 1 else 'does'} not apply to it. It takes no display, its "
                              "camera is a plan view, and ink and dimensions lie on its sheet", part="display")


# --- the drawing, flattened ------------------------------------------------------------------------------


@dataclass
class Drawing:
    """A drawing (``vc_drawing``'s JSON, read) as OCCT and the painter draw it: each pen's strokes as polylines
    (``strokes``: by pen, ``#rrggbb`` or None for the default, its points (P, 2) and each polyline's count), its fills
    as triangles ((M, 3, 2) and a pen), its strings (the drawing's text primitives) and the faces they are set in, its
    points (x, y and a pen); its bounds (the drawing's), the entities that drew and the layers drawn on, and what it
    holds and does not draw (``skipped``, the drawing's)."""

    strokes: dict[str | None, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)
    fills: list[tuple[np.ndarray, str | None]] = field(default_factory=list)
    texts: list[dict[str, Any]] = field(default_factory=list)
    fonts: list[dict[str, Any]] = field(default_factory=list)
    points: list[tuple[float, float, str | None]] = field(default_factory=list)
    bounds: tuple[float, float, float, float] | None = None
    entities: int = 0
    layers: int = 0
    skipped: dict[str, int] = field(default_factory=dict)

    @property
    def lines(self) -> int:
        """How many polylines are stroked."""
        return sum(len(counts) for _points, counts in self.strokes.values())

    @property
    def warnings(self) -> list[str]:
        if not self.skipped:
            return []
        listed = ", ".join(f"{count} {what}" for what, count in sorted(self.skipped.items()))
        return [f"not drawn: {listed}"]


def _paths(paths: list[list[list[Any]]], tolerance: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Paths' commands (``M``, ``L``, ``Q``, ``C``, ``Z``, a canvas's) as polylines, every path at once: their points
    (P, 2), each polyline's count and the path it is of. A ``Z`` closes its subpath back to where it began, and what
    follows it begins there; a curve is flattened into as many even pieces as keep it within ``tolerance`` of it (at
    most ``MOST_PIECES``); a polyline of one point is none."""
    vertices: list[tuple[float, float]] = []  # each entry's point, or a curve's end (its points are made below)
    curves: list[tuple[int, float, float, float, float, float, float, float, float]] = []  # entry, its 4 points
    lines: list[int] = []  # each entry's polyline
    owners: list[int] = []  # each polyline's path
    for owner, commands in enumerate(paths):
        start = current = None
        for command in commands:
            letter = command[0]
            if letter == "M" or (current is None and letter != "Z"):
                start = current = (float(command[-2]), float(command[-1]))
                owners.append(owner)
            elif letter == "L":
                current = (float(command[1]), float(command[2]))
            elif letter in ("C", "Q") and current is not None:
                if letter == "Q":
                    (x1, y1), (x2, y2) = command[1:3], command[3:5]
                    controls = (current[0] + 2 / 3 * (x1 - current[0]), current[1] + 2 / 3 * (y1 - current[1]),
                                x2 + 2 / 3 * (x1 - x2), y2 + 2 / 3 * (y1 - y2), x2, y2)
                else:
                    controls = tuple(command[1:7])
                curves.append((len(vertices), *current, *map(float, controls)))
                current = (float(controls[4]), float(controls[5]))
            elif letter == "Z" and start is not None:
                vertices.append(start)
                lines.append(len(owners) - 1)
                owners.append(owner)  # what follows begins where the closed subpath began
                current = start
            else:
                continue
            vertices.append(current)
            lines.append(len(owners) - 1)
    if not vertices:
        return np.zeros((0, 2)), np.zeros(0, np.int64), np.zeros(0, np.int64)
    ends = np.array(vertices, float)
    made = np.ones(len(ends), np.int64)  # the points each entry makes
    curve = np.array(curves, float).reshape(-1, 9)
    entry = curve[:, 0].astype(np.int64)
    p0, p1, p2, p3 = curve[:, 1:3], curve[:, 3:5], curve[:, 5:7], curve[:, 7:9]
    bend = np.maximum(np.hypot(*(p0 - 2 * p1 + p2).T), np.hypot(*(p1 - 2 * p2 + p3).T))
    pieces = np.clip(np.ceil(np.sqrt(0.75 * bend / tolerance)), 1, MOST_PIECES).astype(np.int64)
    made[entry] = pieces
    at = np.cumsum(made) - made
    points = np.empty((int(made.sum()), 2))
    plain = np.ones(len(ends), bool)
    plain[entry] = False
    points[at[plain]] = ends[plain]
    which = np.repeat(np.arange(len(curve)), pieces)
    step = np.arange(len(which)) - np.repeat(np.cumsum(pieces) - pieces, pieces)
    t = ((step + 1) / pieces[which])[:, None]
    points[at[entry][which] + step] = ((1 - t) ** 3 * p0[which] + 3 * (1 - t) ** 2 * t * p1[which]
                                       + 3 * (1 - t) * t * t * p2[which] + t ** 3 * p3[which])
    counts = np.bincount(np.array(lines), weights=made, minlength=len(owners)).astype(np.int64)
    kept = counts > 1
    keep = np.repeat(kept, counts)
    return points[keep], counts[kept], np.array(owners, np.int64)[kept]


def _area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _rings(rings: list[np.ndarray]) -> list[np.ndarray]:
    """Rings as a fill takes them: each without the point that closes it again, none of fewer than three points or of
    no area."""
    rings = [ring[:-1] if len(ring) > 3 and np.array_equal(ring[0], ring[-1]) else ring for ring in rings]
    return [ring for ring in rings if len(ring) >= 3 and abs(_area(ring)) > 0]


def covered(rings: list[np.ndarray], width: int, height: int) -> np.ndarray:
    """Which pixels of a ``width`` x ``height`` picture rings filled together cover, even-odd, as the pane fills them:
    each pixel by its centre, the rings in pixels (x right, y down). A row's crossings of the rings' edges at its
    centre, in order, bound the spans it fills in pairs; an edge crosses the rows whose centres lie in its half-open
    span of y, so a vertex on a row's centre is crossed once."""
    found = np.zeros((height, width + 1), np.int32)
    if not rings:
        return found[:, :width] > 0
    a = np.concatenate(rings)
    b = np.concatenate([np.roll(ring, -1, axis=0) for ring in rings])
    sloped = a[:, 1] != b[:, 1]
    a, b = a[sloped], b[sloped]
    low, high = np.minimum(a[:, 1], b[:, 1]), np.maximum(a[:, 1], b[:, 1])
    first = np.clip(np.ceil(low - 0.5), 0, height).astype(np.int64)
    last = np.clip(np.ceil(high - 0.5), 0, height).astype(np.int64)
    counts = np.maximum(last - first, 0)
    edge = np.repeat(np.arange(len(a)), counts)
    rows = first[edge] + (np.arange(int(counts.sum())) - np.repeat(np.cumsum(counts) - counts, counts))
    y = rows + 0.5
    x = a[edge, 0] + (y - a[edge, 1]) * (b[edge, 0] - a[edge, 0]) / (b[edge, 1] - a[edge, 1])
    order = np.lexsort((x, rows))
    rows, x = rows[order], x[order]
    # Every row a whole ring crosses is crossed an even number of times: its crossings pair up, in order.
    start = np.clip(np.ceil(x[0::2] - 0.5), 0, width).astype(np.int64)
    end = np.clip(np.ceil(x[1::2] - 0.5), 0, width).astype(np.int64)
    np.add.at(found, (rows[0::2], start), 1)
    np.add.at(found, (rows[0::2], end), -1)
    return np.cumsum(found, axis=1)[:, :width] > 0


def flattened(payload: dict[str, Any]) -> Drawing:
    """A drawing's JSON (``vc_drawing``, schema 4), read, as OCCT and the painter draw it (``Drawing``): its segments
    and paths stroked, curves flattened within ``FLATNESS`` of its size (``_paths``); its filled paths and polygons
    as the rings each fills together (``_rings``); a segment of no length a point; its strings and points as they are."""
    bounds = payload.get("bounds")
    span = max(bounds[2] - bounds[0], bounds[3] - bounds[1]) if bounds else 0.0
    tolerance = (span or 1.0) * FLATNESS
    strokes: dict[str | None, tuple[list[np.ndarray], list[np.ndarray]]] = {}
    drawing = Drawing(texts=[], fonts=list(payload.get("fonts") or []),
                      bounds=tuple(float(value) for value in bounds) if bounds else None,
                      entities=len(payload.get("entities") or []), layers=len(payload.get("layers") or []),
                      skipped=dict(payload.get("skipped") or {}))

    def stroke(pen: str | None, points: np.ndarray, counts: np.ndarray) -> None:
        if len(counts):
            chunks = strokes.setdefault(pen, ([], []))
            chunks[0].append(points)
            chunks[1].append(counts)

    paths: list[tuple[list[Any], str | None]] = []  # every path, flattened at once
    filled: list[tuple[str, Any, str | None]] = []  # every fill, in order
    for primitive in payload.get("primitives") or []:
        kind, pen, geometry = primitive["type"], primitive.get("color"), primitive.get("geometry")
        if kind == "lines":
            segments = np.asarray(geometry, float).reshape(-1, 4)
            dots = (segments[:, 0] == segments[:, 2]) & (segments[:, 1] == segments[:, 3])
            drawing.points.extend((float(x), float(y), pen) for x, y in segments[dots, :2])
            segments = segments[~dots]
            stroke(pen, segments.reshape(-1, 2), np.full(len(segments), 2))
        elif kind == "path":
            paths.append((geometry, pen))
        elif kind in ("filled-paths", "filled-polygon"):
            filled.append((kind, geometry, pen))
        elif kind == "point":
            drawing.points.append((float(geometry[0]), float(geometry[1]), pen))
        elif kind == "text":
            drawing.texts.append(primitive)
    points, counts, owners = _paths([commands for commands, _pen in paths], tolerance)
    pens = np.array([paths[owner][1] or "" for owner in owners], object) if len(owners) else np.zeros(0, object)
    for pen in dict.fromkeys(pens.tolist()):
        mine = pens == pen
        stroke(pen or None, points[np.repeat(mine, counts)], counts[mine])
    rings_of = [commands for kind, geometry, _pen in filled if kind == "filled-paths" for commands in geometry]
    ring_points, ring_counts, ring_owners = _paths(rings_of, tolerance)
    ring_starts = np.cumsum(ring_counts) - ring_counts
    by_path: dict[int, list[np.ndarray]] = {}
    for owner, at, count in zip(ring_owners.tolist(), ring_starts.tolist(), ring_counts.tolist()):
        by_path.setdefault(owner, []).append(ring_points[at:at + count])
    path = 0
    for kind, geometry, pen in filled:
        if kind == "filled-paths":
            rings = [ring for at in range(path, path + len(geometry)) for ring in by_path.get(at, [])]
            path += len(geometry)
        else:
            rings = [np.asarray(geometry, float).reshape(-1, 2)]
        rings = _rings(rings)
        if rings:
            drawing.fills.append((rings, pen))
    drawing.strokes = {pen: (np.concatenate(points), np.concatenate(counts)) for pen, (points, counts) in strokes.items()}
    return drawing


class Held:
    """One DXF as a still draws it: its drawing, read and flattened once, each still drawn from it."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.kind = "dxf"
        self.drawing: Drawing | None = None
        self.files: dict[str, Any] = {}
        self.warnings: list[str] = []

    def open(self) -> dict[str, Any]:
        """The drawing held: the file read by cad-occt here (``serve._read_drawing``), flattened."""
        from cad.engine.serve import _read_drawing

        started = time.perf_counter()
        payload, files = _read_drawing(str(self.path))
        self.drawing = flattened(json.loads(payload))
        self.files, self.warnings = dict(files), self.drawing.warnings
        return {"readMs": round((time.perf_counter() - started) * 1000), "kind": "dxf", "files": self.files,
                "warnings": self.warnings, "entities": self.drawing.entities}

    def close(self) -> None:
        """Nothing is held between stills but the drawing."""

    def draw(self, still: Any) -> tuple[bytes, dict[str, Any]]:
        """``still`` (a ``snapshot.Still``) drawn: the PNG's bytes and what was drawn."""
        from cad.engine.render.core import samples_for
        from cad.engine.render.look import DRAWING
        from cad.engine.render.overlay import REFERENCE_HEIGHT, paint_measurements
        from cad.engine.render.service import finished, picture

        if self.drawing is None:
            raise RuntimeError("the renderer holds no drawing")
        refusals(still, self.path.name)
        started = time.perf_counter()
        timings: dict[str, int] = {}
        width, height = still.drawn  # supersampled (a job's renderScale), brought down after (``picture``)
        samples_for(width, height)  # refused past what the renderer draws at one sample a pixel
        ink = DRAWING.ink
        bounds = self.drawing.bounds or (0.0, 0.0, 1.0, 1.0)
        span_x, span_y = abs(bounds[2] - bounds[0]), abs(bounds[3] - bounds[1])
        if still.camera is not None:  # a plan view: the window it names, its half height half the picture's
            centre_x, centre_y, half = plan_view(still.camera, self.path.name)
            centre, scale = (centre_x, centre_y), height / (2 * half)
        else:  # the whole drawing, fitted with the pane's margin
            margin = DRAWING.margin * still.scale
            usable_x = max(width - 2 * margin, width * 0.5)
            usable_y = max(height - 2 * margin, height * 0.5)
            scale = min(usable_x / span_x if span_x > 0 else np.inf, usable_y / span_y if span_y > 0 else np.inf)
            scale = scale if np.isfinite(scale) and scale > 0 else 1.0  # pixels a unit, the pane's fit
            centre = ((bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2)
        canvas = Canvas(self.drawing, width, height, centre, scale)
        clock = time.perf_counter()
        texts, points = self.drawing.texts, self.drawing.points

        def place(point: Any) -> tuple[float, float]:
            return ((point[0] - centre[0]) * scale + width / 2, height / 2 - (point[1] - centre[1]) * scale)

        marks = (still.annotation or {}).get("marks") or []
        dimensions = still.measurements or []

        def paint(frame: np.ndarray) -> None:  # the strings and points, the ink over them, Measure's dimensions over all
            if texts:
                paint_strings(frame, texts, self.drawing.fonts, (centre, scale), ink)
            if points:
                paint_points(frame, points, place, POINT_RADIUS * still.scale, ink)
            if marks:
                paint_ink(frame, marks, place, height / REFERENCE_HEIGHT)
            if dimensions:
                paint_measurements(frame, dimensions, lambda points: np.array([place(point) for point in points]))

        data = picture(canvas, paint if texts or points or marks or dimensions else None, still, canvas.backdrop)
        timings["drawMs"] = round((time.perf_counter() - clock) * 1000)
        timings["softwareMs"] = round(canvas.seconds * 1000)
        timings["renderMs"] = round((time.perf_counter() - started) * 1000)
        return data, {"width": still.size[0], "height": still.size[1], **finished(still),
                      "camera": "plan" if still.camera is not None else "top", "projection": "orthographic",
                      "displayMode": "drawing", "preview": False,
                      "entities": self.drawing.entities, "layers": self.drawing.layers,
                      "lines": self.drawing.lines, "fills": len(self.drawing.fills),
                      "texts": len(self.drawing.texts), "pose": None,
                      "exploded": None, "unmeshed": {}, "renderer": "software", "samples": 1, "kind": "dxf",
                      "warnings": self.warnings, "timings": timings}


def _linear(colour: str) -> list[float]:
    from cad.engine.render.finish import linear

    return [float(c) for c in linear(colour)]


class Canvas:
    """A drawing framed on a picture of ``width`` x ``height`` (``centre`` in the drawing, ``scale`` pixels a unit),
    drawn by cad-occt's renderer each time its frame is asked: the paper and the fills under everything -- each pixel
    a fill covers by its centre (``covered``) in its pen, the later fill over the earlier -- as the frame's backdrop,
    and each pen's strokes over them, a pixel wide, aliased (one sample a pixel), as a 2D CAD viewer draws hairlines."""

    def __init__(self, drawing: Drawing, width: int, height: int, centre: tuple[float, float], scale: float) -> None:
        self.drawing, self.width, self.height, self.centre, self.scale = drawing, width, height, centre, scale
        self.behind: tuple[float, ...] | None = None  # the colour behind (a transparent picture's matte); None: paper
        self.seconds = 0.0  # what the renderer drew for, every frame of the picture

    def backdrop(self, colour: Any) -> None:
        self.behind = None if colour is None else tuple(colour)

    def _paper(self) -> np.ndarray:
        """The paper (or the colour behind) and the fills over it, sRGB bytes (height, width, 3), rows top first."""
        from cad.engine.render.look import DRAWING

        if self.behind is None:
            ground = [int(DRAWING.paper[at:at + 2], 16) for at in (1, 3, 5)]
        else:
            ground = [int(round(float(value) * 255)) for value in self.behind]
        found = np.empty((self.height, self.width, 3), np.uint8)
        found[...] = np.asarray(ground, np.uint8)
        (cx, cy), scale = self.centre, self.scale
        for rings, pen in self.drawing.fills:
            placed = [np.column_stack([(ring[:, 0] - cx) * scale + self.width / 2,
                                       self.height / 2 - (ring[:, 1] - cy) * scale]) for ring in rings]
            colour = (pen or DRAWING.ink).lstrip("#")
            found[covered(placed, self.width, self.height)] = [int(colour[at:at + 2], 16) for at in (0, 2, 4)]
        return found

    def frame(self) -> np.ndarray:
        """The drawing drawn, as sRGB bytes (height, width, 3)."""
        from cad.engine.render.core import _Payloads, render
        from cad.engine.render.look import DRAWING

        payloads = _Payloads()
        paper = self._paper()
        bounds = self.drawing.bounds or (0.0, 0.0, 1.0, 1.0)
        reach = max(abs(bounds[2] - bounds[0]), abs(bounds[3] - bounds[1]), 1.0)
        (cx, cy) = self.centre
        draw = []
        for pen, (points, counts) in self.drawing.strokes.items():
            draw.append({"lines": {"positions": payloads.array(np.column_stack([points, np.zeros(len(points))]), "<f4"),
                                   "counts": payloads.array(counts, "<u4")},
                         "color": _linear(pen or DRAWING.ink), "width": DRAWING.line_width, "clip": False})
        scene = {"width": self.width, "height": self.height, "samples": 1, "format": "rgba",
                 "backdrop": {"payload": payloads.add(paper.tobytes()), "width": self.width, "height": self.height},
                 "camera": {"projection": "orthographic", "eye": [cx, cy, reach], "target": [cx, cy, 0.0],
                            "up": [0.0, 1.0, 0.0], "height": self.height / self.scale,
                            "near": 0.0, "far": 2.0 * reach},
                 "draw": draw}
        data, seconds = render(scene, payloads.data)
        self.seconds += seconds
        return np.frombuffer(data, np.uint8).reshape(self.height, self.width, 4)[..., :3].copy()


@lru_cache(maxsize=64)
def font(size: float, weight: float = 400) -> Any:
    """The platform's UI face (``render/text.py``'s) at ``size`` pixels to the em and CSS ``weight``."""
    from cad.engine.render.text import _pillow_font, face

    found = face(weight, 100.0)
    return _pillow_font(found.path, float(size), found.values)


@lru_cache(maxsize=1)
def cap_per_em() -> float:
    """The face's cap height in ems: its H's top above the baseline, measured; else ``CAP_PER_EM``."""
    try:
        top = -font(100.0).getbbox("H", anchor="ls")[1] / 100.0
    except Exception:  # noqa: BLE001 - a face without the glyph: the pane's own fallback
        return CAP_PER_EM
    return top if 0.3 < top < 1.0 else CAP_PER_EM


def paint_strings(frame: np.ndarray, texts: list[dict[str, Any]], fonts: list[dict[str, Any]],
                  view: tuple[tuple[float, float], float], ink: str) -> None:
    """Each string of a drawing (its text primitives) over ``frame`` (sRGB bytes, rows top first, in place), as the
    pane sets one: in the platform's UI face at the string's weight, its cap height the string's ``height``,
    stretched along its baseline to its ``width``, and laid on the drawing through its ``transform`` (its width
    factor, oblique, rotation, mirroring and place), then through the view (``view``: the drawing's point at the
    picture's centre and the pixels a drawing unit), in its pen's colour. A string less than a pixel to the em is
    not set."""
    from PIL import Image, ImageDraw

    height, width = frame.shape[:2]
    (centre_x, centre_y), scale = view
    # Drawing to picture pixels: x right, y down.
    picture = np.array([[scale, 0.0, width / 2 - centre_x * scale], [0.0, -scale, height / 2 + centre_y * scale]])
    cap = cap_per_em()
    for text in texts:
        words = str(text.get("text") or "")
        a, b, c, d, e, f = (float(value) for value in text["transform"])
        laid = picture @ np.array([[a, c, e], [b, d, f], [0.0, 0.0, 1.0]])  # the string's space to pixels
        rise = float(np.hypot(*laid[:, 1])) * float(text["height"])  # its cap height in pixels
        size = rise / cap
        if not words.strip() or size < 1 or abs(np.linalg.det(laid[:, :2])) < 1e-12:
            continue
        weight = (fonts[text["font"]].get("weight") if 0 <= int(text.get("font", 0)) < len(fonts) else None) or 400
        natural = float(font(round(size, 2), float(weight)).getlength(words))
        if natural <= 0:
            continue
        # A string stretched wider than its face sets it (a fit, a wide width factor) is set that many times larger
        # and brought down to its height, so its strokes are as sharp along it as across it.
        across = float(np.hypot(*laid[:, 0])) * float(text["width"]) / natural if float(text["width"]) > 0 else 1.0
        times = int(min(8, max(1, math.ceil(across - 0.25))))
        face = font(round(size * times, 2), float(weight))
        ascent, descent = face.getmetrics()
        natural = float(face.getlength(words))
        pad = 2 * times
        mask = Image.new("L", (int(math.ceil(natural)) + 2 * pad, ascent + descent + 2 * pad), 0)
        ImageDraw.Draw(mask).text((pad, pad + ascent), words, fill=255, font=face, anchor="ls")
        tall = mask.height
        if times > 1:
            mask = mask.resize((mask.width, max(1, round(tall / times))), Image.Resampling.BOX)
        # The mask's pixels (u right, v down) to the string's space: its baseline's left end at (pad, pad + ascent),
        # its length stretched to the string's width, its cap height the string's height.
        unit = float(text["height"]) / (rise * times) * tall / mask.height  # string units a pixel up the mask
        along = float(text["width"]) / natural if float(text["width"]) > 0 else unit
        baseline = (pad + ascent) * mask.height / tall
        local = np.array([[along, 0.0, -pad * along], [0.0, -unit, baseline * unit], [0.0, 0.0, 1.0]])
        placed = laid @ local  # the mask's pixels to the picture's
        corners = placed[:, :2] @ np.array([[0, mask.width, mask.width, 0], [0, 0, mask.height, mask.height]]) \
            + placed[:, 2:]
        left, top = int(math.floor(corners[0].min())) - 1, int(math.floor(corners[1].min())) - 1
        right, bottom = int(math.ceil(corners[0].max())) + 1, int(math.ceil(corners[1].max())) + 1
        left, top, right, bottom = max(left, 0), max(top, 0), min(right, width), min(bottom, height)
        if right <= left or bottom <= top:
            continue
        # Each pixel of the region read from the mask: (u, v) = inverse . ((x, y) - offset).
        inverse = np.linalg.inv(placed[:, :2])
        shift = inverse @ (np.array([left, top], float) - placed[:, 2])
        coefficients = (inverse[0, 0], inverse[0, 1], shift[0], inverse[1, 0], inverse[1, 1], shift[1])
        cover = mask.transform((right - left, bottom - top), Image.Transform.AFFINE, coefficients,
                               resample=Image.Resampling.BILINEAR)
        rgb = np.array([int((text.get("color") or ink)[at:at + 2], 16) for at in (1, 3, 5)], float)
        _laid(frame, left, top, np.asarray(cover, float) / 255.0, rgb, 1.0)


def paint_points(frame: np.ndarray, points: list[tuple[float, float, str | None]], place: Any, radius: float,
                 ink: str) -> None:
    """Each point of a drawing over ``frame`` (in place) as the pane marks one: a dot ``radius`` pixels round, in its
    pen's colour, wherever the drawing is zoomed."""
    from PIL import Image, ImageDraw

    ss = INK_SUPERSAMPLE
    reach = int(math.ceil(radius)) + 1
    mask = Image.new("L", (2 * reach * ss, 2 * reach * ss), 0)
    ImageDraw.Draw(mask).ellipse([(reach - radius) * ss, (reach - radius) * ss, (reach + radius) * ss,
                                  (reach + radius) * ss], fill=255)
    for x, y, pen in points:
        at_x, at_y = place((x, y))
        left, top = int(math.floor(at_x)) - reach, int(math.floor(at_y)) - reach
        # The dot drawn where the point falls within its pixel: its mask moved by the fraction, on the samples.
        shifted = Image.new("L", mask.size, 0)
        shifted.paste(mask, (round((at_x - math.floor(at_x)) * ss), round((at_y - math.floor(at_y)) * ss)))
        rgb = np.array([int((pen or ink)[at:at + 2], 16) for at in (1, 3, 5)], float)
        _laid(frame, left, top, np.asarray(shifted.reduce(ss), float) / 255.0, rgb, 1.0)


INK_SUPERSAMPLE = 4  # a mark's coverage is taken on this many samples a pixel, each way


def _laid(frame: np.ndarray, left: int, top: int, cover: np.ndarray, rgb: np.ndarray, opacity: float) -> None:
    """``cover`` (0 to 1, rows top first) laid over ``frame`` at ``(left, top)`` in ``rgb``, at
    ``opacity``, sRGB over, as a canvas composites; what falls outside the frame is dropped."""
    height, width = frame.shape[:2]
    x0, y0 = max(left, 0), max(top, 0)
    x1, y1 = min(left + cover.shape[1], width), min(top + cover.shape[0], height)
    if x1 <= x0 or y1 <= y0:
        return
    alpha = cover[y0 - top:y1 - top, x0 - left:x1 - left, None] * opacity
    region = frame[y0:y1, x0:x1].astype(float)
    frame[y0:y1, x0:x1] = np.rint(region * (1 - alpha) + rgb * alpha).astype(np.uint8)


def paint_ink(frame: np.ndarray, marks: list[dict[str, Any]], place: Any, line_scale: float) -> None:
    """An annotation's ink over a drawing (sRGB bytes, rows top first, in place), as the viewer's
    drawing pane paints it (``@cad/core`` ``lib/drawing2d/marks.js``): each mark on the sheet,
    its points in drawing coordinates placed through the view (``place``: drawing to pixels), in its
    colour at its opacity. A stroke is round-capped and -joined, ``width`` pixels times ``line_scale``
    wide (the picture as heavy as the viewer was against its height; a segment of a stroke with
    ``widths`` the mean of its two ends'); an area is its outline filled; a text mark's words fill the
    box of its four corners, set in the face the pane sets them in, line after line."""
    from PIL import Image, ImageDraw

    from cad.engine.render.text import coverage, face

    ss = INK_SUPERSAMPLE
    for mark in marks:
        screen = np.array([place(point) for point in np.asarray(mark["points"], float).reshape(-1, 3)], float)
        rgb = np.array([int(mark["color"][at:at + 2], 16) for at in (1, 3, 5)], float)
        opacity = float(mark.get("opacity", 1.0))
        if mark["kind"] == "text":
            _paint_text(frame, mark, screen, rgb, opacity, coverage, face)
            continue
        if mark["kind"] == "area":
            screen, reach = screen[:int(mark.get("outline") or len(screen))], 1.0
        else:
            widths = mark.get("widths")
            shares = (np.asarray(widths, float) if widths and len(widths) == len(screen)
                      else np.ones(len(screen)))
            if mark.get("closed"):
                screen, shares = np.vstack([screen, screen[:1]]), np.append(shares, shares[:1])
            ends = float(mark.get("width") or 0) * line_scale * shares
            reach = float(ends.max(initial=0.0)) / 2 + 1.0
        if not len(screen):
            continue
        left, top = (int(math.floor(value - reach)) for value in screen.min(0))
        right, bottom = (int(math.ceil(value + reach)) for value in screen.max(0))
        height, width = frame.shape[:2]  # ink beyond the frame is never seen; clip before allocating
        margin = int(math.ceil(reach)) + 1
        left, top = max(left, -margin), max(top, -margin)
        right, bottom = min(right, width + margin), min(bottom, height + margin)
        if right <= left or bottom <= top:
            continue
        mask = Image.new("L", ((right - left) * ss, (bottom - top) * ss), 0)
        draw = ImageDraw.Draw(mask)
        local = [((x - left) * ss, (y - top) * ss) for x, y in screen]
        if mark["kind"] == "area":
            if len(local) >= 3:
                draw.polygon(local, fill=255)
        else:
            for at, (start, end) in enumerate(zip(local, local[1:] or local)):
                wide = (ends[at] + ends[min(at + 1, len(ends) - 1)]) / 2 * ss
                if wide <= 0:
                    continue
                draw.line([start, end], fill=255, width=max(1, round(wide)))
                for x, y in (start, end):  # round caps and joins
                    draw.ellipse([x - wide / 2, y - wide / 2, x + wide / 2, y + wide / 2], fill=255)
        cover = np.asarray(mask.reduce(ss), float) / 255.0
        _laid(frame, left, top, cover, rgb, opacity)


def _paint_text(frame: np.ndarray, mark: dict[str, Any], corners: np.ndarray, rgb: np.ndarray, opacity: float,
                coverage: Any, face: Any) -> None:
    """A text mark's words filling the box of its corners (0 its top-left, 1 its top-right, 3 its
    bottom-left), as the pane fills it: a line's em box its height over the line pitch, the face's
    weight 500, the lines from the box's top, the box turned and stretched as its corners lie."""
    from PIL import Image

    if len(corners) != 4:
        return
    a, b, d = corners[0], corners[1], corners[3]
    across, down = float(np.linalg.norm(b - a)), float(np.linalg.norm(d - a))
    lines = str(mark.get("text", "")).split("\n")
    if not (across > 0 and down > 0) or not any(line.strip() for line in lines):
        return
    size = down / (len(lines) * TEXT_LINE_HEIGHT)
    if size < 1:
        return
    local = coverage(lines, face(500, size), (int(math.ceil(across)) + 2, int(math.ceil(down)) + 2), (0.0, 0.0),
                     size * TEXT_LINE_HEIGHT)
    # The box's own frame (u along its top, v down its side) laid on the picture through its corners.
    basis = np.column_stack([(b - a) / across, (d - a) / down])
    inverse = np.linalg.inv(basis)
    left, top = (int(math.floor(value)) - 1 for value in corners.min(0))
    right, bottom = (int(math.ceil(value)) + 1 for value in corners.max(0))
    # Each pixel of the box's region read from the box's frame: (u, v) = inverse . (pixel - a).
    shift = inverse @ (np.array([left, top], float) - a)
    coefficients = (inverse[0, 0], inverse[0, 1], shift[0], inverse[1, 0], inverse[1, 1], shift[1])
    picture = Image.fromarray(np.rint(local * 255).astype(np.uint8), "L")
    laid = picture.transform((right - left, bottom - top), Image.Transform.AFFINE, coefficients,
                             resample=Image.Resampling.BILINEAR)
    _laid(frame, left, top, np.asarray(laid, float) / 255.0, rgb, opacity)
