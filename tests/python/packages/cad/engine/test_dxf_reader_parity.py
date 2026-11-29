"""cad-occt's DXF reader (vc_drawing, schema 4) held to the two Python readers it is to replace, on drawings this test
writes: the viewer's pane's (``cad.engine.drawing_payload``, through ezdxf) and the stills' (``cad.engine.formats.dxf``).

The drawings: cad-occt's DXF fixtures (``packages/cad-occt/tools/dxf_fixtures.py``, one per family of what a DXF holds,
written by ezdxf), a drawing cad's own DXF export writes (lines, arcs, circles, ellipses, splines: ``export.dxf._emit``)
and an engineering sheet's (``eng_drawing._render_sheet``: dimensions, leaders, text, linetypes).

Against ezdxf's payload, entity by entity (by handle): the same entities draw; each one's strokes and fills lie within
1e-3 of the drawing's size of ezdxf's, both ways; its pens are ezdxf's; each string ezdxf sets is one of the core's (or
inside one: the core sets a run of words where ezdxf sets each word), its baseline start within 0.25 of a cap height and
its width within 6 %. Against the stills: every word the stills set is set, and every stroke the stills draw lies within
1e-3 of the drawing's size of the core's. Where the core departs on purpose, the check that would fail is named in
``DEPARTS`` with why; nothing else is excused.
"""

from __future__ import annotations

import importlib.util
import json
import math
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

import cad_occt  # noqa: E402

REPO = Path(__file__).resolve().parents[5]
FIXTURES = REPO / "packages" / "cad-occt" / "tools" / "dxf_fixtures.py"
BAR = 1e-3  # of the drawing's size
ANCHOR = 0.25  # of a cap height
WIDTH = 0.06

# Where the core departs from a Python reader on purpose: (drawing, entity kind, the check it is excused from) and
# why: against ezdxf, "geometry", "colour" or "text" of that kind's entities; against the stills, the drawing's
# "stills strokes" or "stills words".
DEPARTS = {
    # BYBLOCK inside a dimension is the dimension's own pen (AutoCAD's rule); ezdxf draws it in the default pen.
    ("*", "DIMENSION", "colour"): "ezdxf",
    # A dashed curve's dashes start where its flattening starts, which ezdxf's flattening places otherwise: its dashes
    # lie on the same curve, at another phase.
    ("pens", "CIRCLE", "geometry"): "ezdxf",
    ("pens", "LINE", "stills strokes"): "stills drew no dashes",
    ("sheet", "LINE", "stills strokes"): "stills drew no dashes",
    ("sheet", "LWPOLYLINE", "stills strokes"): "stills drew no dashes",
    ("sheet", "CIRCLE", "stills strokes"): "stills drew no dashes",
    # A polyline's widths: a band per segment here, mitred by ezdxf where segments meet.
    ("curves", "LWPOLYLINE", "geometry"): "ezdxf",
    # An image: ezdxf writes its file's name in its frame.
    ("space", "IMAGE", "text"): "ezdxf",
    # A string an XCLIP boundary cuts is left out here (glyphs are the page's to clip); ezdxf outlines every string of
    # a clipped insert into filled paths, which are no strokes of this reader's.
    ("xclips", "INSERT", "geometry"): "ezdxf",
    # An underline ends with its word here; ezdxf runs it over the space after.
    ("text", "MTEXT", "geometry"): "ezdxf",
    # The stills draw a pattern hatch's boundary; this reader its pattern lines, as the pane does.
    ("fills", "HATCH", "stills strokes"): "stills drew a pattern's boundary",
    # The stills draw no OCS but +Z and its mirror: an edge-on circle they draw round.
    ("space", "CIRCLE", "stills strokes"): "stills drew no OCS",
    # The stills draw a polyline's widths as its centre line; this reader fills the band, as the pane does.
    ("curves", "LWPOLYLINE", "stills strokes"): "stills drew no widths",
    # The stills set an MTEXT on one line, unwrapped, and its stacked words and a TEXT's mirroring as written.
    ("text", "MTEXT", "stills words"): "stills set no wrapping",
    # The stills draw an insert whole, unclipped, a string the boundary cuts with it.
    ("xclips", "INSERT", "stills strokes"): "stills drew no XCLIP",
    ("xclips", "INSERT", "stills words"): "stills drew no XCLIP",
}


def departs(drawing: str, kind: str, check: str) -> bool:
    return any((d in (drawing, "*")) and k == kind and c == check for d, k, c in DEPARTS)


def _fixtures():
    spec = importlib.util.spec_from_file_location("dxf_fixtures", FIXTURES)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _emitted(path: Path) -> None:
    """A drawing cad's DXF export writes: every converter build123d's ExportDXF has (as the viewer's test of it)."""
    import build123d as bd

    from cad.engine.export.dxf import _emit

    with bd.BuildSketch() as blank:
        bd.Rectangle(60, 40)
    holes = [bd.Circle(6).face(), (bd.Pos(20, 0) * bd.Ellipse(8, 4).face())]
    with bd.BuildSketch() as mark:
        bd.Text("R", font_size=8)
    drawing = [("CUT", list(bd.offset(blank.sketch, amount=0.2).edges())),
               ("CUT_HOLES", [edge for hole in holes for edge in hole.edges()]), ("ENGRAVE", list(mark.sketch.edges()))]
    _, document = _emit(drawing, "parity")
    document.saveas(path)


def _sheet(path: Path) -> None:
    """An engineering sheet's drawing as it is laid out before its PDF: dimensions, leaders, notes, linetypes."""
    from build123d import Align, Box, Cylinder, Pos

    from cad.eng_drawing import Sheet, _render_sheet

    align = (Align.CENTER, Align.CENTER, Align.MIN)
    part = Box(80, 50, 12, align=align) - Pos(25, 10, 0) * Cylinder(4, 12, align=align)
    sheet = Sheet("A3", title="PARITY PLATE", part_number="P-1", revision="A", notes=["BREAK ALL EDGES 0.5"])
    sheet.three_views(part)
    top = sheet.view(part, "top", at=(150, 200))
    top.overall()
    top.hole((25, 10, 12), 8, thru=True)
    _render_sheet(sheet, index=1, count=1, label="parity").saveas(path)


# --- what each reader drew -------------------------------------------------------------------------------------------


def _bezier(points, n=48):
    t = np.linspace(0, 1, n + 1)[:, None]
    p0, p1, p2, p3 = (np.asarray(points[i:i + 2]) for i in (0, 2, 4, 6))
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3


def _parts(commands):
    parts, current, start = [], [], None
    for command in commands:
        letter = command[0]
        if letter == "M":
            if len(current) > 1:
                parts.append(current)
            current, start = [list(command[1:3])], list(command[1:3])
        elif letter == "L":
            current.append(list(command[1:3]))
        elif letter == "C":
            current.extend(_bezier([*current[-1], *command[1:7]]).tolist()[1:])
        elif letter == "Q":
            q0, q1, q2 = np.asarray(current[-1]), np.asarray(command[1:3]), np.asarray(command[3:5])
            t = np.linspace(0, 1, 25)[1:, None]
            current.extend(((1 - t) ** 2 * q0 + 2 * (1 - t) * t * q1 + t * t * q2).tolist())
        elif letter == "Z" and start is not None:
            current.append(start)
    if len(current) > 1:
        parts.append(current)
    return parts


def _polylines(primitive, strokes_only=False):
    kind, geometry = primitive["type"], primitive.get("geometry")
    if kind == "lines":
        return [[segment[:2], segment[2:]] for segment in geometry]
    if kind == "path":
        return _parts(geometry)
    if strokes_only:
        return []
    if kind == "filled-paths":
        return [part for commands in geometry for part in _parts(commands)]
    if kind == "filled-polygon":
        return [geometry + geometry[:1]]
    if kind == "point":
        return [[geometry, geometry]]
    return []


def _dense(polylines, step):
    out = []
    for line in polylines:
        points = np.asarray(line, float)
        out.append(points[:1])
        for p, q in zip(points[:-1], points[1:]):
            n = int(min(4000, max(1, math.ceil(float(np.hypot(*(q - p))) / step))))
            out.append(p + (q - p) * (np.arange(1, n + 1) / n)[:, None])
    return np.concatenate(out) if out else np.zeros((0, 2))


def _farthest(a, b):
    """How far a point of `a` lies from `b`'s points (both dense)."""
    if not len(a):
        return 0.0
    if not len(b):
        return math.inf
    return float(cKDTree(b).query(a)[0].max())


class DxfReaderParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cad.engine.drawing_payload import build_drawing_payload
        from cad.engine.formats.dxf import read_dxf

        cls.folder = Path(tempfile.mkdtemp(prefix="dxf-parity-"))
        paths = _fixtures().write(cls.folder)
        _emitted(cls.folder / "export.dxf")
        _sheet(cls.folder / "sheet.dxf")
        paths += [cls.folder / "export.dxf", cls.folder / "sheet.dxf"]
        cls.drawings = {}
        for path in paths:
            with cad_occt.open(path.read_bytes(), format="dxf") as drawing:
                core = json.loads(drawing.drawing())
            ezdxf_payload = build_drawing_payload(path)
            stills = None if path.name == "binary.dxf" else read_dxf(path)  # the stills read no binary DXF
            cls.drawings[path.stem] = (core, ezdxf_payload, stills)

    @classmethod
    def tearDownClass(cls):
        import shutil

        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_every_drawing_draws_and_says_what_it_does_not(self):
        for name, (core, _ezdxf, _stills) in self.drawings.items():
            with self.subTest(drawing=name):
                self.assertEqual(core["schemaVersion"], 4)
                self.assertTrue(core["primitives"])
                for what in core["skipped"]:
                    self.assertNotIn("unreadable", what)  # every entity these writers write reads

    def test_entity_by_entity_as_the_pane_draws_it(self):
        for name, (core, ezdxf_payload, _stills) in self.drawings.items():
            kinds = {row["handle"]: row["type"] for row in core["entities"]}
            kinds.update({row["handle"]: row["type"] for row in ezdxf_payload["entities"]})
            span = max(core["bounds"][2] - core["bounds"][0], core["bounds"][3] - core["bounds"][1]) or 1.0
            step = 2e-4 * span

            def drawn(payload, strokes_only=False):
                geometry, colours, texts = {}, {}, {}
                for primitive in payload["primitives"]:
                    handle = primitive["entity"]
                    if primitive["type"] == "text":
                        texts.setdefault(handle, []).append(primitive)
                        continue
                    geometry.setdefault(handle, []).extend(_polylines(primitive, strokes_only))
                    colours.setdefault(handle, set()).add(primitive["color"])
                return geometry, colours, texts

            cg, cc, ct = drawn(core)
            eg, ec, et = drawn(ezdxf_payload)
            eg_strokes, _, _ = drawn(ezdxf_payload, strokes_only=True)
            cg_strokes, _, _ = drawn(core, strokes_only=True)
            with self.subTest(drawing=name, check="the same entities draw"):
                self.assertEqual(set(cg) | set(ct), set(eg) | set(et))
            for handle in sorted(set(cg) | set(eg)):
                kind = kinds.get(handle, "")
                if departs(name, kind, "geometry"):
                    a, b = _dense(cg_strokes.get(handle, []), step), _dense(eg_strokes.get(handle, []), step)
                    if kind == "INSERT":  # its strokes, not ezdxf's outlined glyphs: one way, the core's to ezdxf's
                        with self.subTest(drawing=name, entity=handle, kind=kind, check="strokes"):
                            self.assertLessEqual(_farthest(a, b) / span, BAR)
                    continue
                with self.subTest(drawing=name, entity=handle, kind=kind, check="geometry"):
                    a, b = _dense(cg.get(handle, []), step), _dense(eg.get(handle, []), step)
                    self.assertLessEqual(max(_farthest(a, b), _farthest(b, a)) / span, BAR)
                if not departs(name, kind, "colour"):
                    with self.subTest(drawing=name, entity=handle, kind=kind, check="pens"):
                        self.assertEqual(cc.get(handle, set()), ec.get(handle, set()))
            for handle, strings in et.items():
                kind = kinds.get(handle, "")
                if departs(name, kind, "text"):
                    continue
                for string in strings:
                    with self.subTest(drawing=name, entity=handle, kind=kind, text=string["text"][:30]):
                        self.assertLessEqual(self._placed(string, ct.get(handle, [])), (ANCHOR, WIDTH))

    def _placed(self, string, candidates):
        """The best place among the core's strings of the entity for one of ezdxf's: (anchor apart, in cap heights;
        width apart, of its width); (inf, inf) where none holds it."""
        a, b, c, d, e, f = string["transform"]
        cap = string["height"] * math.hypot(c, d)
        best = (math.inf, math.inf)
        for candidate in candidates:
            text = candidate["text"]
            at = text.find(string["text"])
            while at >= 0:
                # The run's width shares its natural width by its characters' measures: its prefix's share of it.
                qa, qb, qc, qd, qe, qf = candidate["transform"]
                total = _measure(text)
                pre = candidate["width"] * (_measure(text[:at]) / total if total else 0.0)
                x, y = qe + qa * pre, qf + qb * pre
                own = candidate["width"] * (_measure(string["text"]) / total if total else 0.0) * math.hypot(qa, qb)
                apart = (math.hypot(x - e, y - f) / max(cap, 1e-12),
                         abs(own - string["width"] * math.hypot(a, b)) / max(string["width"] * math.hypot(a, b), 1e-12))
                best = min(best, apart)
                at = text.find(string["text"], at + 1)
        return best

    def test_what_the_stills_draw_is_drawn(self):
        for name, (core, _ezdxf, stills) in self.drawings.items():
            if stills is None:
                continue
            span = max(core["bounds"][2] - core["bounds"][0], core["bounds"][3] - core["bounds"][1]) or 1.0
            excused = {check for (drawing, _kind, check) in DEPARTS if drawing in (name, "*")}
            if "stills words" not in excused:
                with self.subTest(drawing=name, check="words"):
                    words = Counter(w for text in stills.texts for line in text.lines for w in line.split())
                    core_words = Counter(w for p in core["primitives"] if p["type"] == "text" for w in p["text"].split())
                    self.assertEqual(words - core_words, Counter())
            if "stills strokes" in excused:
                continue  # its strokes differ on purpose where its kinds are excused (DEPARTS)
            with self.subTest(drawing=name, check="strokes"):
                step = 2e-4 * span
                theirs = _dense([points.tolist() for points, _pen in stills.lines], step)
                ours = _dense([line for p in core["primitives"] for line in _polylines(p)], step)
                self.assertLessEqual(_farthest(theirs, ours) / span, BAR)


_ADVANCES = None


def _measure(text: str) -> float:
    """A string's advance in DejaVu Sans's units, as the core measures it (src/dxf_tables.inc)."""
    global _ADVANCES
    if _ADVANCES is None:
        import re

        source = (REPO / "packages" / "cad-occt" / "src" / "dxf_tables.inc").read_text(encoding="utf-8")
        runs = {int(index): [int(v) for v in body.split(",")]
                for index, body in re.findall(r"REGULAR_(\d+)\[\] = \{([\d,]+)\};", source)}
        firsts = [int(v) for v in re.findall(r"\{(\d+), \d+, REGULAR_\d+\}", source)]
        _ADVANCES = {}
        for index, first in enumerate(firsts):
            for offset, value in enumerate(runs[index]):
                if value != 0xFFFF:
                    _ADVANCES[first + offset] = value
    return float(sum(_ADVANCES.get(ord(ch), 2048) for ch in text))


if __name__ == "__main__":
    unittest.main()
