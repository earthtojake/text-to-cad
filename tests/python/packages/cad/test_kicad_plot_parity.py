"""The JavaScript KiCad plotter's parity fixtures are the engine's own answers.

`@cad/core`'s `lib/kicad` makes a board's and a schematic's plot payload in the page, a port of
`cad.engine.formats.kicad`; its tests hold it to what is checked in under `lib/kicad/harness/`: each fixture's
KiCad files (`tests/python/support/kicad_plot_fixtures.py` writes them) and the payload this engine makes of
them (`fixtures/`, listed in `fixtures/index.json`), the reader's trees (`sexpr.parity.json`) and the shared
arithmetic's and the naming's answers (`geometry.parity.json`, `names.parity.json`). Here each is made again from the engine and compared byte for
byte, so none can drift from the Python while the Python exists. Rewrite them all, after a change to the
engine or to a fixture:

    .venv/bin/python -m tests.python.packages.cad.test_kicad_plot_parity --write
"""

from __future__ import annotations

import json
import math
import random
import sys
import unittest
from pathlib import Path

from tests.python.support.kicad_plot_fixtures import BOARDS, PARTS, PARTS_PROJECT, canonical_tree, fixture_files, tree_digest
from tests.python.support.paths import add_repo_path, repo_path
from tests.python.support.tmp_root import temporary_directory

add_repo_path("packages/cad/src")

from cad.engine.formats.kicad import geometry, naming, sexpr  # noqa: E402
from cad.engine.formats.kicad.plot import build_plot, payload_bytes  # noqa: E402
from cad.engine.formats.kicad.schematic_plot import schematic_payload_bytes  # noqa: E402
from cad.engine.formats.kicad.stroke_font import text_strokes  # noqa: E402
from cad.engine.formats.kicad.text_variables import title_variables  # noqa: E402

HARNESS = repo_path("packages", "core", "src", "lib", "kicad", "harness")
FIXTURES = HARNESS / "fixtures"

#: Each payload the JavaScript must make: the board's (beside its project, when it has one), or a schematic's
#: as the viewer's route asks for it, on the drawing sheet (every sheet and the index; or one sheet without it).
CASES = [
    *({"name": name, "kind": "board", "board": f"{name}/{name}.kicad_pcb",
       "project": f"{name}/{name}.kicad_pro" if f"{name}.kicad_pro" in files else None,
       "expected": f"{name}/{name}.plot.json"} for name, files in BOARDS.items()),
    {"name": "divider", "kind": "schematic", "folder": "divider", "root": "divider.kicad_sch", "sheets": None,
     "index": True, "expected": "divider/divider.plot.json"},
    {"name": "divider's /Load/ alone", "kind": "schematic", "folder": "divider", "root": "load.kicad_sch",
     "sheets": ["/Load/"], "index": False, "expected": "divider/divider.load.plot.json"},
    {"name": "busses", "kind": "schematic", "folder": "busses", "root": "busses.kicad_sch", "sheets": None,
     "index": True, "expected": "busses/busses.plot.json"},
    {"name": "kitchen", "kind": "schematic", "folder": "kitchen", "root": "kitchen.kicad_sch", "sheets": None,
     "index": True, "expected": "kitchen/kitchen.plot.json"},
    {"name": "kitchen's Repeat B and Deep, opened at its child", "kind": "schematic", "folder": "kitchen",
     "root": "child.kicad_sch", "sheets": ["Repeat B", "/Repeat B/Deep"], "index": False,
     "expected": "kitchen/kitchen.repeat.plot.json"},
    {"name": "kitchen's orphan", "kind": "schematic", "folder": "kitchen", "root": "orphan.kicad_sch", "sheets": None,
     "index": True, "expected": "kitchen/kitchen.orphan.plot.json"},
    {"name": "vintage", "kind": "schematic", "folder": "vintage", "root": "vintage.kicad_sch", "sheets": None,
     "index": True, "expected": "vintage/vintage.plot.json"},
    {"name": "odd", "kind": "schematic", "folder": "odd", "root": "odd.kicad_sch", "sheets": None, "index": True,
     "expected": "odd/odd.plot.json"},
]
#: CPython 3.12 sums floats with compensation, 3.11 (the packages' floor) does not: what reads a sum is held on 3.12.
SUMMED = ("sum", "area")


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _payload(case: dict) -> bytes:
    """The engine's payload for ``case``, made from the fixture's files in a folder of their own."""
    name = case["name"] if case["kind"] == "board" else case["folder"]
    with temporary_directory(prefix="kicad-parity-") as folder:
        for file, text in fixture_files()[name].items():
            (Path(folder) / file).write_text(text, encoding="utf-8", newline="")
        if case["kind"] == "board":
            return payload_bytes(build_plot(Path(folder) / Path(case["board"]).name))
        return schematic_payload_bytes(Path(folder) / case["root"], sheets=case["sheets"], index=case["index"],
                                       drawing_sheet=True)


# --- the trees --------------------------------------------------------------------------------------------


_ATOMS = [
    '(a 1 -0 +5 007 1.0 2. .5 -.5e+2 1e3 1E-2 -0.0 1.5.2 - + e5 inf nan 0x10 \u0661\u0662 \u0661.\u0665 12345678901234)',
    '(kicad_pcb (version 20240108) ("at" 1 2) (layer "F.Cu" F.Cu) () (hide) (t "a\\"b" "c\\\\d"))',
    '(a\n\t(x)\r\n)', '(a\u00a0b\u2003c)', '(a\u000bb\u001cc\u0085d\ufeffe)', '(\u00e9t\u00e9 "\u00fcber \U0001f600")',
]
_ESCAPES = ['plain', 'a\\"b', 'a\\\\b', '\\a\\b\\f\\n\\r\\t\\v', '\\x41\\x4', '\\xZZ', '\\101\\7777', '\\q C:\\Users',
            '\\xe2\\x82\\xac', '\\xff', '\\xe2\\x82', '\\xc0\\x80', '\\xed\\xa0\\x80', '\\u00e9', '\u00e9\\x41',
            '\\xef\\xbb\\xbfbom', '\\0', '\\\n']
_INVALID = ['', '   ', '(', ')', 'a', '(a)(b)', '(a "open)', '(1 2)', '("q")', '(a) junk', '(a))']


def _sexpr_document() -> dict:
    trees = {}
    for name, files in fixture_files().items():
        for file, text in files.items():
            if not file.endswith(".kicad_pro"):
                trees[f"{name}/{file}"] = tree_digest(text)
    invalid = []
    for text in _INVALID:
        try:
            sexpr.parse(text)
        except sexpr.SexprError:
            invalid.append(text)
        else:
            raise AssertionError(f"{text!r} parses")
    return {"trees": trees,
            "atomCases": [{"text": text, "tree": canonical_tree(sexpr.parse(text))} for text in _ATOMS],
            "unescapeCases": [{"text": text, "value": sexpr.unescape(text)} for text in _ESCAPES],
            "invalid": invalid}


# --- names -----------------------------------------------------------------------------------------------

_NAMES = ["R10", "R2", "R02", "r1", "U1A", "U1", "1", "01", "", "a1b2", "a1b10", "\u0394" "5", "\u0663", "R\u00b2", "C1.2",
          "C1.10", "\U0001f6001", "\uffff1", "Net-(R1-Pad2)", "/power/VBUS", "12345678901234567890", "12345678901234567891",
          "x" "\u0661\u0660", "x9"]
_PATTERNS = [{"pattern": "*CLK*", "netclass": "Clock"}, {"pattern": "[A-C]?", "netclass": "Abc"},
             {"pattern": "[!x]9", "netclass": "NotX"}, {"pattern": "[z-a]q", "netclass": "Empty"},
             {"pattern": "[]]b", "netclass": "Bracket"}, {"pattern": "[", "netclass": "Open"},
             {"pattern": "N\\d+", "netclass": "Numbered"}, {"pattern": "(?P<n>M)x", "netclass": "Named"},
             {"pattern": "(", "netclass": "Broken"}, {"pattern": "a|b", "netclass": "Either"},
             {"pattern": "\u00e9*", "netclass": "Accent"}, {"pattern": 5, "netclass": "Five"}, {"pattern": "", "netclass": "None"}]
_PROJECTS = [
    PARTS_PROJECT,
    json.dumps({"net_settings": {"netclass_assignments": {"A": [], "B": ["", "x"], "C": 7, "D{slash}E": "Power", "1": "One"},
                                 "netclass_patterns": _PATTERNS}}),
    json.dumps({"net_settings": {"netclass_patterns": {"a": 1}}}), json.dumps({"net_settings": None}), "[]", "not json", None,
]
_NETS = ["VCC", "GND", "GNDA", "SIG", "SAG", "DATA/CLK", "DATA{slash}CLK", "clk", "SYS_CLK", "B7", "y9", "x9", "zq", "]b", "[",
         "N12", "Mx", "a", "b", "\u00c9COLE", "1", "5", "D/E", "other"]
_TITLED = [
    PARTS[:PARTS.index("  (layers")] + ")",  # its header and title block
    '(kicad_pcb (version 20240108) (generator "pcbnew") (generator_version 9.0) (paper User 100 80)\n'
    '  (title_block (title "T") (comment 3 "c3") (comment 1.0 "c1") (rev 2) (company)))',
    '(kicad_sch (version 20250114) (generator "eeschema"))',
]
_VARIABLES = [None, json.dumps({"text_variables": {"N": 5, "F": 1.5, "B": True, "Z": None, "S": "s", "TITLE": "kept out"}}),
              json.dumps({"text_variables": []}), "{"]


def _names_document() -> dict:
    """What the engine's naming and text variables answer: KiCad's order, a net's class, a text's variables."""
    with temporary_directory(prefix="kicad-parity-projects-") as folder:
        files: dict[str, Path] = {}

        def project(text: str | None) -> Path | None:  # the engine reads a project from its file; None: no file
            if text is None:
                return None
            if text not in files:
                files[text] = Path(folder) / f"p{len(files)}.kicad_pro"
                files[text].write_text(text, encoding="utf-8", newline="")
            return files[text]

        return {
            "natural": {"names": _NAMES, "sorted": sorted(_NAMES, key=naming.natural)},
            "unescapeNetName": [[name, naming.unescape_net_name(name)] for name in
                                ["TX{slash}RX", "{lt}{gt}{nope}", "{SLASH}", "{brace}x{dollar}", "plain", "{space}{tab}{return}"]],
            "nets": _NETS,
            "netclasses": [{"project": text, "classes": _plain(naming.project_netclasses(project(text))),
                            "of": [naming.netclass_of(name, *naming.project_netclasses(project(text))) for name in _NETS]}
                           for text in _PROJECTS],
            "titleVariables": [{"tree": tree, "fileName": "board.kicad_pcb", "project": text,
                                "values": list(title_variables(sexpr.parse(tree), file_name="board.kicad_pcb",
                                                               project=project(text)).items())}
                               for tree in _TITLED for text in _VARIABLES],
        }


# --- the arithmetic ---------------------------------------------------------------------------------------


def _geometry_document() -> dict:
    """What the engine answers for inputs that reach every branch of the shared arithmetic, to the bit."""
    rng = random.Random(2611)
    pt = lambda spread=30.0: (rng.uniform(-spread, spread), rng.uniform(-spread, spread))  # noqa: E731
    ring = lambda cx, cy, count, radius: [  # noqa: E731
        (cx + radius * (0.6 + 0.4 * rng.random()) * math.cos(2 * math.pi * k / count),
         cy + radius * (0.6 + 0.4 * rng.random()) * math.sin(2 * math.pi * k / count)) for k in range(count)]
    square = lambda x, y, size: [(x, y), (x + size, y), (x + size, y + size), (x, y + size)]  # noqa: E731
    numbers = ([rng.uniform(-100, 100) for _ in range(60)] + [rng.randint(-10 ** 6, 10 ** 6) / 32 for _ in range(60)]
               + [k / 10 ** rng.randint(1, 6) for k in (rng.randint(-10 ** 6, 10 ** 6) for _ in range(40))]
               + [0.0, -0.0, 0.5, -0.5, 1.5, 2.5, -2.5, 0.03125, -0.03125, 0.00015, 1e-05, 1e-07, 1e16, 1e22, 5e-324])
    degrees = ([k * 7.5 for k in range(-96, 97)] + [rng.uniform(-720, 720) for _ in range(60)]
               + [0.0, -0.0, 90.0, -90.0, 360.0, 1e6 + 0.25])
    radians = [rng.uniform(-30, 30) for _ in range(120)] + [0.0, -0.0, math.pi / 4, math.pi, 1e5 + 0.5]
    pairs = [pt(50) for _ in range(120)] + [(0.0, 0.0), (0.0, -0.0), (-0.0, 1.0), (1.0, 0.0), (-1.0, 0.0), (0.0, -2.0),
                                            (3e-300, 4e-300), (1e300, 1e300), (1e-20, 1.0)]
    arcs = [(pt(), pt(), pt()) for _ in range(10)] + [((0.0, 0.0), (1.0, 1.0), (2.0, 2.0)), ((1.0, 0.0), (0.0, 1.0), (-1.0, 0.0))]
    polygons = [ring(*pt(5), rng.choice((3, 5, 8, 13)), rng.uniform(1, 10)) for _ in range(25)]
    lines = [[pt(10) for _ in range(rng.randint(1, 5))] for _ in range(12)]
    overlap = [(ring(0, 0, 8, 10), ring(rng.uniform(-22, 22), rng.uniform(-22, 22), 8, 10)) for _ in range(14)]
    overlap += [(ring(0, 0, 70, 10), ring(rng.uniform(-18, 18), rng.uniform(-18, 18), 70, 10)) for _ in range(2)]  # bucketed
    unions = [
        [square(0, 0, 2), square(1, 1, 2)],                       # two overlapping
        [square(0, 0, 1), square(1, 0, 1)],                       # sharing an edge
        [square(0, 0, 1), square(3, 0, 1)],                       # apart: the larger first (alike: the first)
        [square(0, 0, 4), square(1, 1, 2)[::-1]],                 # one inside the other, running the other way
        [[(0, 0), (6, 0), (6, 6), (0, 6)], [(1, 1), (5, 1), (5, 2), (1, 2)]],
        [*geometry.pen_outlines([(0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0)], 0.4, closed=True)],  # a ring with a hole
        [geometry.disc((0.0, 0.0), 1.0), *geometry.pen_outlines([(0.0, 0.0), (3.0, 1.0)], 0.5)],
        [square(0, 0, 1)],
        [[(0, 0), (1, 0), (1, 1e-9)]],                            # too thin to be anything
    ]
    strokes = [("Ag~{RST}_{3}^{x}", {"size": [1.0, 1.0]}), ("TWO\nlines", {"size": [1.27, 1.1], "at": [3.5, -2.0], "angle": 90.0,
                                                                             "justify": ["left", "top"]}),
               ("mirrored", {"size": [0.8, 0.8], "at": [10.0, 5.0], "angle": 180.0, "justify": ["mirror"], "mirror": True}),
               ("lean", {"size": [1.5, 1.5], "angle": 270.0, "italic": True, "justify": ["right", "bottom"]}),
               ("x", {"size": [0.0, 0.0]})]
    return {
        "note": "the engine's answers, bit for bit (tests/python/packages/cad/test_kicad_plot_parity.py writes them)",
        "round": [[x, digits, round(x, digits)] for x in numbers for digits in (0, 3, 4, 9) if abs(x) < 1e300],
        "roundInt": [[x, round(x)] for x in numbers if abs(x) < 1e15],
        "repr": [[x, repr(x)] for x in numbers + [p[0] / 7 for p in pairs]],
        "hypot": [[x, y, math.hypot(x, y)] for x, y in pairs],
        "mod": [[x, y, x % y] for x, y in pairs if y],
        "floorDiv": [[x, y, x // y] for x, y in pairs + [(7.0, 0.1), (-7.0, 0.1), (0.3, 0.1), (-0.0, 3.0), (0.0, -3.0), (1e-300, 1e300)] if y],
        "sum": [[values, sum(values)] for values in ([rng.uniform(-1, 1) * 10 ** rng.randint(-3, 3) for _ in range(20)]
                                                    for _ in range(10))] + [[[1e100, 1.0, -1e100], 1.0], [[], 0]],
        "cosSin": [[x, *geometry.cos_sin(x)] for x in radians],
        "cosSinDegrees": [[x, *geometry.cos_sin_degrees(x)] for x in degrees],
        "atan2": [[y, x, geometry.atan2(y, x)] for x, y in pairs if abs(x) < 1e200],
        "chords": [[radius, sweep, tolerance, geometry.chords(radius, sweep, tolerance)]
                   for radius, sweep, tolerance in ((r, rng.uniform(-7, 7), rng.choice((None, 0.005, 0.02))) for r in
                                                    [rng.uniform(0.001, 60) for _ in range(40)] + [0.004, 0.005])],
        "rotate": [[x, y, angle, *geometry.rotate(x, y, angle)] for (x, y), angle in zip(pairs[:100], degrees)],
        "arcPoints": [[a, b, c, tolerance, geometry.arc_points(a, b, c, tolerance)] for (a, b, c), tolerance in
                      zip(arcs, [None, 0.05] * 6)],
        "bezierPoints": [[points, segments, geometry.bezier_points(points, segments)] for points, segments in
                         [([pt() for _ in range(4)], 16) for _ in range(6)] + [([pt() for _ in range(4)], 7), ([pt(), pt()], 16)]],
        "area": [[polygon, geometry.area(polygon)] for polygon in polygons + [[]]],
        "inside": [[polygon, points, [geometry.inside(point, polygon) for point in points]]
                   for polygon, points in ((polygon, [pt(8) for _ in range(8)]) for polygon in polygons[:10])],
        "hull": [[points, geometry.hull(points)] for points in [[pt(5) for _ in range(n)] for n in (2, 3, 9, 30)]
                 + [[(0.0, 0.0), (1.0, 0.0), (-0.0, 0.0), (1.0, 0.0), (0.5, 0.0), (0.0, 1.0)]]],
        "box": [[points, geometry.box(points)] for points in [[pt() for _ in range(5)], [(0.0, 1.0), (-0.0, -1.0)], []]],
        "segmentDistance": [[pt(), pt(), pt(), None] for _ in range(40)] + [[(1.0, 1.0), (0.0, 0.0), (0.0, 0.0), None]],
        "polylineDistance": [[pt(8), line, None] for line in lines],
        "polygonDistance": [[pt(8), polygon, None] for polygon in polygons[:12]],
        "segmentsDistance": [[pt(5), pt(5), pt(5), pt(5), None] for _ in range(40)]
                            + [[(0.0, 0.0), (2.0, 0.0), (1.0, 0.0), (3.0, 0.0), None], [(0.0, 0.0), (1.0, 1.0), (1.0, 1.0), (2.0, 0.0), None]],
        "polygonsOverlap": [[a, b, geometry.polygons_overlap(a, b)] for a, b in overlap],
        "penOutlines": [[points, width, closed, tolerance, geometry.pen_outlines(points, width, closed=closed, tolerance=tolerance)]
                        for points, width, closed, tolerance in [([(0.0, 0.0), (2.0, 1.0), (2.0, 1.0 + 1e-8), (3.0, -1.0)], 0.4, False, 0.005),
                                                                 ([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)], 0.3, True, 0.02),
                                                                 ([(5.0, 5.0)], 1.0, False, 0.005), ([(0.0, 0.0), (1.0, 0.0)], 0.004, False, 0.005),
                                                                 ([], 1.0, False, 0.005), ([(0.0, 0.0), (1.0, 0.0)], 0.0, False, 0.005)]],
        "disc": [[centre, radius, tolerance, geometry.disc(centre, radius, tolerance=tolerance)]
                 for centre, radius, tolerance in [((1.0, 2.0), 0.5, 0.005), ((0.0, 0.0), 8.0, 0.005), ((-3.0, 4.0), 2.0, 0.1)]],
        "union": [[polygons_, geometry.union(polygons_)] for polygons_ in unions],
        "textStrokes": [[text, options, text_strokes(text, size=tuple(options["size"]), at=tuple(options.get("at", (0.0, 0.0))),
                                                     angle=options.get("angle", 0.0), justify=options.get("justify", ()),
                                                     mirror=options.get("mirror", False), italic=options.get("italic", False), markup=True)]
                        for text, options in strokes],
    }


def _distances(document: dict) -> dict:
    """The distance cases' answers, filled in (their inputs drew the random numbers before the answers were known)."""
    for case in document["segmentDistance"]:
        case[3] = geometry.segment_distance(case[0], case[1], case[2])
    for case in document["polylineDistance"]:
        case[2] = geometry.polyline_distance(case[0], case[1])
    for case in document["polygonDistance"]:
        case[2] = geometry.polygon_distance(case[0], case[1])
    for case in document["segmentsDistance"]:
        case[4] = geometry.segments_distance(*case[:4])
    return document


def _plain(value):
    """Tuples as lists, as JSON writes them: the document as the file holds it."""
    return json.loads(json.dumps(value))


def documents() -> dict[Path, bytes]:
    """Every file under the harness this module writes, by path: what each must hold."""
    out: dict[Path, bytes] = {}
    for name, files in fixture_files().items():
        for file, text in files.items():
            out[FIXTURES / name / file] = text.encode("utf-8")
    for case in CASES:
        out[FIXTURES / case["expected"]] = _payload(case) + b"\n"
    out[FIXTURES / "index.json"] = (json.dumps({"cases": CASES}, indent=1) + "\n").encode("utf-8")
    out[HARNESS / "sexpr.parity.json"] = (json.dumps(_sexpr_document(), ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    out[HARNESS / "names.parity.json"] = (json.dumps(_names_document(), ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    out[HARNESS / "geometry.parity.json"] = (json.dumps(_plain(_distances(_geometry_document())), separators=(",", ":"),
                                                     allow_nan=False) + "\n").encode("utf-8")
    return out


def write() -> None:
    for path in sorted(FIXTURES.glob("*/*")):
        path.unlink()
    for path, data in documents().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class ParityFixturesAreTheEnginesTest(unittest.TestCase):
    REWRITE = "rewrite them: .venv/bin/python -m tests.python.packages.cad.test_kicad_plot_parity --write"

    @classmethod
    def setUpClass(cls) -> None:
        cls.documents = documents()

    def test_every_fixture_file_is_the_one_the_engine_and_the_generators_make(self) -> None:
        for path, data in self.documents.items():
            if path.name == "geometry.parity.json" and sys.version_info < (3, 12):
                continue  # held below without what reads a sum
            with self.subTest(path=path.relative_to(HARNESS).as_posix()):
                self.assertTrue(path.is_file(), f"{path.name} is missing: {self.REWRITE}")
                self.assertEqual(path.read_bytes().replace(b"\r\n", b"\n"), data, f"{path.name} is stale: {self.REWRITE}")

    def test_no_fixture_file_is_left_over(self) -> None:
        tracked = {path for path in FIXTURES.glob("*/*") if path.is_file()} | {FIXTURES / "index.json"}
        self.assertEqual(sorted(path.name for path in tracked - set(self.documents)), [], self.REWRITE)

    def test_the_arithmetic_is_the_engines_on_the_floor_too(self) -> None:
        if sys.version_info >= (3, 12):
            self.skipTest("held whole above")
        saved = json.loads((HARNESS / "geometry.parity.json").read_text(encoding="utf-8"))
        made = json.loads(self.documents[HARNESS / "geometry.parity.json"])
        for key in SUMMED:
            saved.pop(key), made.pop(key)
        self.assertEqual(saved, made, self.REWRITE)

    def test_the_fixtures_reach_what_the_plotters_draw(self) -> None:
        board = json.loads(self.documents[FIXTURES / "parts/parts.plot.json"])
        items = [item for layer in board["sheets"][0]["layers"] for item in layer["items"]]
        self.assertTrue(any(item.get("knockout") for item in items), "a knocked-out text")
        self.assertTrue(any(item.get("via") == "micro" for item in items) and any(item.get("via") == "blind" for item in items))
        self.assertTrue(any(item.get("pairs") for item in items), "a hatch")
        self.assertTrue(any(item.get("grown") for item in items), "a custom pad's clearance")
        self.assertTrue(any(item.get("hole") == "npth" for item in items) and any(item.get("teardrop") for item in items))
        self.assertEqual(len(board["board"]["dimensions"]), 5)
        layers = {layer["id"] for layer in board["sheets"][0]["layers"]}
        self.assertTrue({"In1.Cu", "In2.Cu", "B.SilkS", "User.1", "Margin"} <= layers)


if __name__ == "__main__":
    if "--write" in sys.argv:
        write()
    else:
        unittest.main()
