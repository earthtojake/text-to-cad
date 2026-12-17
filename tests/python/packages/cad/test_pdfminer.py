"""``cad.pdfminer.read``: a drawing's page read back -- lines, circles and arcs from its vectors, texts and
dimensions from its text layer, and a warning for what the page does not hold.

Every PDF here is written by the test, by hand: one page whose content stream is the operators under test, drawn
in millimetres (a ``cm`` of 72/25.4), with Helvetica for its text.
"""

from __future__ import annotations

import math
from pathlib import Path
import tempfile
import unittest

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

from cad import pdfminer as drawing  # noqa: E402
from cad._internal.refused import ArgumentRefused  # noqa: E402
from cad.pdfminer import _geometry  # noqa: E402

MM = 72 / 25.4
KAPPA = 0.5522847498  # a quarter circle's control point, as a fraction of its radius


def pdf(content: str, *, size: tuple[float, float] = (210.0, 297.0), rotate: int = 0, pages: int = 1,
        xobjects: dict[str, str] | None = None, states: str = "") -> bytes:
    """A PDF of ``pages`` pages, each drawing ``content`` in millimetres; ``xobjects`` are its named XObjects, each
    a whole object body (a form or an image), and ``states`` its named graphics state dictionaries."""
    body = f"q {MM:.6f} 0 0 {MM:.6f} 0 0 cm\n{content}\nQ".encode("latin-1")
    named = xobjects or {}
    first_xobject = 5
    resources = "/Font << /F1 4 0 R >>" + (f" /ExtGState << {states} >>" if states else "")
    if named:
        resources += " /XObject << " + " ".join(f"/{name} {first_xobject + index} 0 R"
                                                for index, name in enumerate(named)) + " >>"
    first_page = first_xobject + len(named)
    kids = " ".join(f"{first_page + 2 * index} 0 R" for index in range(pages))
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode(),
        b"null",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        *(text.encode("latin-1") for text in named.values()),
    ]
    for index in range(pages):
        contents = first_page + 2 * index + 1
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {size[0] * MM:.4f} {size[1] * MM:.4f}] "
                       f"/Rotate {rotate} /Resources << {resources} >> /Contents {contents} 0 R >>".encode())
        objects.append(b"<< /Length %d >>\nstream\n" % len(body) + body + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, text in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + text + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def circle(x: float, y: float, r: float, *, squash: float = 1.0) -> str:
    """A circle as the four Beziers a PDF draws it as, counter-clockwise from its east point; ``squash`` scales
    its height, which makes it an ellipse."""
    k, ry, ky = r * KAPPA, r * squash, r * KAPPA * squash
    return (f"{x + r} {y} m {x + r} {y + ky} {x + k} {y + ry} {x} {y + ry} c "
            f"{x - k} {y + ry} {x - r} {y + ky} {x - r} {y} c {x - r} {y - ky} {x - k} {y - ry} {x} {y - ry} c "
            f"{x + k} {y - ry} {x + r} {y - ky} {x + r} {y} c")


def arrow(tip: tuple[float, float], towards: tuple[float, float], *, size: float = 1.0) -> str:
    """A filled arrowhead, 3 long and 1 wide times ``size``, its tip at ``tip``, pointing along ``towards``."""
    dx, dy = towards
    bx, by = tip[0] - 3 * size * dx, tip[1] - 3 * size * dy
    half = 0.5 * size
    return f"{tip[0]} {tip[1]} m {bx - half * dy} {by + half * dx} l {bx + half * dy} {by - half * dx} l h f"


def dashes(start: tuple[float, float], towards: tuple[float, float], count: int, *, dash: float = 0.5,
           gap: float = 0.3, pieces: int = 1) -> str:
    """A dashed line as a program that flattens its dashes draws it: ``count`` dashes one after the other, each
    ``pieces`` paths of two points end to end, and no dash pattern."""
    drawn = []
    for index in range(count * pieces):
        at = (index // pieces) * (dash + gap) + (index % pieces) * dash / pieces
        drawn.append(f"{start[0] + at * towards[0]:.4f} {start[1] + at * towards[1]:.4f} m "
                     f"{start[0] + (at + dash / pieces) * towards[0]:.4f} "
                     f"{start[1] + (at + dash / pieces) * towards[1]:.4f} l S")
    return " ".join(drawn)


def around(x: float, y: float, r: float, start: float, end: float, chords: int) -> list[tuple[float, float]]:
    """The corners of an arc drawn as ``chords`` straight segments, from ``start`` to ``end`` degrees."""
    return [(x + r * math.cos(math.radians(start + (end - start) * step / chords)),
             y + r * math.sin(math.radians(start + (end - start) * step / chords))) for step in range(chords + 1)]


def polyline(points: list[tuple[float, float]], *, close: bool = False) -> str:
    """One stroked subpath through ``points``, as a program that flattens its curves draws them."""
    drawn = " ".join(f"{x:.5f} {y:.5f} {'l' if index else 'm'}" for index, (x, y) in enumerate(points))
    return f"{drawn} {'s' if close else 'S'}"


def open_arrow(tip: tuple[float, float], towards: tuple[float, float], *, side: float = 3.55,
               angle: float = 20.0) -> str:
    """An arrowhead as its two sides, each a stroke of its own from the tip, and no fill."""
    back = math.atan2(-towards[1], -towards[0])
    return " ".join(f"{tip[0]} {tip[1]} m {tip[0] + side * math.cos(back + turn):.5f} "
                    f"{tip[1] + side * math.sin(back + turn):.5f} l S"
                    for turn in (math.radians(angle / 2), -math.radians(angle / 2)))


def dimension(start: tuple[float, float], end: tuple[float, float]) -> str:
    """A dimension line from ``start`` to ``end`` with an arrowhead at each end, pointing outward."""
    length = math.dist(start, end)
    d = ((end[0] - start[0]) / length, (end[1] - start[1]) / length)
    return (f"0.13 w {start[0]} {start[1]} m {end[0]} {end[1]} l S "
            f"{arrow(start, (-d[0], -d[1]))} {arrow(end, d)}")


def text(x: float, y: float, string: str, *, angle: float = 0.0, height: float = 3.5) -> str:
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return f"BT /F1 {height} Tf {c:.6f} {s:.6f} {-s:.6f} {c:.6f} {x} {y} Tm ({string}) Tj ET"


class ReadTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def read(self, content: str, *, page: int = 1, region: str = "", **made: object) -> drawing.Read:
        path = self.folder / "sheet.pdf"
        path.write_bytes(pdf(content, **made))  # type: ignore[arg-type]
        return drawing.read(path, page=page, region=region)


class Geometry(ReadTest):
    def test_four_beziers_are_a_circle_again_with_the_fits_residual_and_its_weight(self) -> None:
        read = self.read(f"0.25 w {circle(100, 150, 20)} S")
        self.assertEqual((210.0, 297.0, 1, 1), (read.width, read.height, read.page, read.pages))
        self.assertEqual(((), (), ()), (read.lines, read.arcs, read.curves))
        [found] = read.circles
        self.assertEqual(([100.0, 150.0], 40.0, 0.25, False),
                         (found["center"], round(found["diameter"], 2), found["width"], found["dashed"]))
        # Four cubics miss a circle by 0.027% of its radius: the residual says so, and stays under the tolerance.
        self.assertLess(0.0, found["residual"])
        self.assertLess(found["residual"], 0.01)
        self.assertEqual(({"width": 0.25, "count": 1},), read.weights)

    def test_a_quarter_is_an_arc_counter_clockwise_whichever_way_it_was_drawn(self) -> None:
        k = 30 * KAPPA
        forward = f"130 100 m 130 {100 + k} {100 + k} 130 100 130 c S"
        backward = f"100 130 m {100 + k} 130 130 {100 + k} 130 100 c S"
        for drawn in (forward, backward):
            with self.subTest(drawn=drawn):
                [arc] = self.read(drawn).arcs
                self.assertEqual(([100.0, 100.0], 30.0, 0.0, 90.0),
                                 (arc["center"], round(arc["radius"], 1), round(arc["start_angle"], 1),
                                  round(arc["end_angle"], 1)))

    def test_an_ellipse_is_no_circle_and_stays_its_control_points(self) -> None:
        read = self.read(f"{circle(100, 150, 20, squash=0.5)} S")
        self.assertEqual(((), ()), (read.circles, read.arcs))
        self.assertEqual(4, len(read.curves))
        self.assertEqual([[120.0, 150.0], [120.0, 155.523], [111.046, 160.0], [100.0, 160.0]],
                         [[round(x, 3), round(y, 3)] for x, y in read.curves[0]["points"]])

    def test_two_circles_drawn_as_one_run_of_beziers_are_two(self) -> None:
        # Arcs of different circles that follow each other in one subpath are not joined into one.
        k, small = 30 * KAPPA, 10 * KAPPA
        read = self.read(f"130 100 m 130 {100 + k} {100 + k} 130 100 130 c "
                         f"100 {130 + small} {90 + small} 140 90 140 c S")
        self.assertEqual([30.0, 10.0], [round(arc["radius"], 1) for arc in read.arcs])

    def test_lines_say_their_weight_and_their_dashes(self) -> None:
        read = self.read("0.7 w 20 20 60 30 re S 0.35 w [2 1] 0 d 20 60 m 80 60 l S")
        self.assertEqual([([20.0, 20.0], [80.0, 20.0]), ([80.0, 20.0], [80.0, 50.0]), ([80.0, 50.0], [20.0, 50.0]),
                          ([20.0, 50.0], [20.0, 20.0]), ([20.0, 60.0], [80.0, 60.0])],
                         [(line["start"], line["end"]) for line in read.lines])
        self.assertEqual([(0.7, False)] * 4 + [(0.35, True)], [(line["width"], line["dashed"]) for line in read.lines])
        self.assertEqual(({"width": 0.7, "count": 4}, {"width": 0.35, "count": 1}), read.weights)

    def test_a_line_drawn_as_its_dashes_is_one_dashed_line(self) -> None:
        # Ten dashes along a slant, each a path of its own, and a solid edge: two lines, and the weights count two.
        read = self.read(f"0.25 w {dashes((20, 20), (0.6, 0.8), 10)} 0.5 w 20 60 m 80 60 l S")
        self.assertEqual([([20.0, 20.0], [24.62, 26.16], 0.25, True, 10), ([20.0, 60.0], [80.0, 60.0], 0.5, False, None)],
                         [(line["start"], line["end"], line["width"], line["dashed"], line.get("dashes"))
                          for line in read.lines])
        self.assertEqual(({"width": 0.25, "count": 1}, {"width": 0.5, "count": 1}), read.weights)

    def test_dashed_lines_that_lie_over_each_other_are_each_their_own(self) -> None:
        # Two hidden edges on one line, as a view seen from the side draws them: one to the right, its dashes
        # three paths each, and one to the left over it, their dashes out of step.
        read = self.read(f"{dashes((20, 20), (1, 0), 6, pieces=3)} {dashes((30.05, 20), (-1, 0), 8, dash=0.7)}")
        self.assertEqual([([20.0, 20.0], [24.5, 20.0], 6), ([30.05, 20.0], [22.35, 20.0], 8)],
                         [(line["start"], line["end"], line["dashes"]) for line in read.lines])

    def test_an_edge_that_goes_on_from_a_dashed_line_is_none_of_its_dashes(self) -> None:
        # A hidden edge of eight dashes that runs into a visible edge of its width, on its line: touching its
        # last dash, and a gap away.
        # The dash it touches is the edge's own start: touching fragments on one line are one line.
        for said, edge_from, dashed_to, count in (("touching", 15.6, 15.3, 7), ("a gap away", 16.4, 16.1, 8)):
            with self.subTest(said=said):
                edge = 16.1 if said == "touching" else edge_from
                lines = self.read(f"0.25 w {dashes((10, 10), (1, 0), 8)} {edge} 10 m 40 10 l S").lines
                self.assertEqual(([10.0, 10.0], [dashed_to, 10.0], True, count),
                                 (lines[0]["start"], lines[0]["end"], lines[0]["dashed"], lines[0]["dashes"]))
                self.assertEqual(([edge_from, 10.0], [40.0, 10.0], False),
                                 (lines[-1]["start"], lines[-1]["end"], lines[-1]["dashed"]))

    def test_a_dashed_line_broken_by_a_longer_gap_is_two(self) -> None:
        read = self.read(f"{dashes((10, 10), (1, 0), 8)} {dashes((18.1, 10), (1, 0), 8)}")
        self.assertEqual([([10.0, 10.0], [16.1, 10.0], 8), ([18.1, 10.0], [24.2, 10.0], 8)],
                         [(line["start"], line["end"], line["dashes"]) for line in read.lines])

    def test_fragments_on_one_line_that_are_no_dashes_stay_as_they_are(self) -> None:
        for said, content, count in (
                ("two fragments are no run", dashes((20, 20), (1, 0), 2), 2),
                ("dashes not drawn one after the other",
                 " ".join(dashes((20 + 0.8 * place, 20), (1, 0), 1) for place in (0, 2, 1, 3)), 4),
                ("a gap far longer than its dashes", dashes((20, 20), (1, 0), 4, dash=0.5, gap=2.0), 4),
                ("a gap longer than any dash's", dashes((20, 20), (1, 0), 4, dash=10, gap=4), 4),
                ("edges far longer than the gaps between them", dashes((20, 20), (1, 0), 3, dash=20, gap=2), 3),
                ("two that start at one point and overlap", "20 20 m 21 20 l S 21.3 20 m 20 20 l S", 2),
                ("another weight", f"0.25 w {dashes((20, 20), (1, 0), 2)} 0.5 w {dashes((21.6, 20), (1, 0), 2)}", 4),
                # A comb's teeth: three edges on one line, but each ends at a corner, where a wall ends too.
                ("edges that end at corners", "20 20 m 20 25 l 24 25 l 24 20 l 26 20 l 26 25 l 30 25 l 30 20 l "
                                              "32 20 l 32 25 l 36 25 l 36 20 l S", 11)):
            with self.subTest(said=said):
                lines = self.read(content).lines
                self.assertEqual((count, []), (len(lines), [line for line in lines if line["dashed"]]))

    def test_an_edge_drawn_in_pieces_is_one_line(self) -> None:
        many = [(10 + 0.127 * step, 10 + 0.05 * step) for step in range(803)]
        for said, content, start, end in (
                ("a path of 802 fragments", polyline(many), [10.0, 10.0], [111.854, 50.1]),
                ("five paths end to end", dashes((20, 20), (1, 0), 1, pieces=5), [20.0, 20.0], [20.5, 20.0]),
                ("a closed path that starts in the middle of a side", polyline([(30, 10), (50, 10), (50, 30), (10, 30),
                                                                              (10, 10)], close=True), None, None)):
            with self.subTest(said=said):
                lines = self.read(f"0.25 w {content}").lines
                if start is None:
                    self.assertEqual([([50.0, 10.0], [50.0, 30.0]), ([50.0, 30.0], [10.0, 30.0]),
                                      ([10.0, 30.0], [10.0, 10.0]), ([10.0, 10.0], [50.0, 10.0])],
                                     [(line["start"], line["end"]) for line in lines])
                else:
                    [line] = lines
                    self.assertEqual((start, end, 0.25, False),
                                     (line["start"], line["end"], line["width"], line["dashed"]))
        # A wall that ends on an edge's corner keeps the two edges apart: what the comb's teeth say, drawn as
        # paths of their own.
        lines = self.read("20 20 m 30 20 l S 30 20 m 40 20 l S 30 20 m 30 30 l S").lines
        self.assertEqual(3, len(lines))

    def test_a_circle_drawn_as_a_polyline_is_a_circle_again(self) -> None:
        read = self.read(f"0.25 w {polyline(around(100, 150, 3.3, 0, 360, 48)[:-1], close=True)}")
        self.assertEqual(((), ()), (read.lines, read.arcs))
        [found] = read.circles
        self.assertEqual(([100.0, 150.0], 6.6, 0.25), (found["center"], found["diameter"], found["width"]))
        self.assertLess(found["residual"], 0.001)
        # A hexagon's corners lie on a circle too, and its sides are no chords of one.
        read = self.read(polyline(around(100, 150, 5, 0, 360, 6)[:-1], close=True))
        self.assertEqual((6, ()), (len(read.lines), read.circles))

    def test_a_slot_drawn_as_a_polyline_is_two_lines_and_two_arcs(self) -> None:
        # Drawn as NX draws it: straight runs with corners of their own, arcs as chords, one closed path that
        # starts in the middle of a side.
        def run(start: tuple[float, float], end: tuple[float, float], pieces: int) -> list[tuple[float, float]]:
            return [(start[0] + (end[0] - start[0]) * step / pieces, start[1] + (end[1] - start[1]) * step / pieces)
                    for step in range(pieces)]

        for chords in (32, 124):
            with self.subTest(chords=chords):
                corners = (run((30, 15), (40, 15), 40) + around(40, 20, 5, -90, 90, chords)[:-1]
                           + run((40, 25), (20, 25), 80) + around(20, 20, 5, 90, 270, chords)[:-1]
                           + run((20, 15), (30, 15), 40))
                read = self.read(polyline(corners, close=True))
                self.assertEqual([([40.0, 25.0], [20.0, 25.0]), ([20.0, 15.0], [40.0, 15.0])],
                                 [(line["start"], line["end"]) for line in read.lines])
                self.assertEqual([([40.0, 20.0], 5.0, 270.0, 90.0), ([20.0, 20.0], 5.0, 90.0, 270.0)],
                                 [(arc["center"], arc["radius"], arc["start_angle"], arc["end_angle"])
                                  for arc in read.arcs])
                self.assertEqual((), read.circles)

    def test_a_curve_drawn_as_a_polyline_that_no_one_circle_fits_stays_its_fragments(self) -> None:
        ellipse = [(100 + 10 * math.cos(math.radians(step)), 150 + 5.77 * math.sin(math.radians(step)))
                   for step in range(360)]
        # A quarter of one, as an isometric view's hole is drawn: a circle fits its flat end, and it goes on.
        quarter = ellipse[:91]
        # An arc that goes on into a tighter one is not told from an ellipse's pieces.
        tighter = around(50, 50, 10, 180, 90, 40) + around(50, 55, 5, 90, 0, 20)[1:]
        # Two that bend opposite ways, and two that meet at a corner, are each an arc.
        ogee = around(50, 50, 10, 180, 90, 40) + around(50, 70, 10, 270, 360, 40)[1:]
        lens = around(50, 50, 10, 60, 120, 40) + around(50, 50 + 10 * math.sqrt(3), 10, 240, 300, 40)[1:]
        for said, content, lines, radii in (("an ellipse", polyline(ellipse, close=True), 360, []),
                                            ("a quarter of one", polyline(quarter), 90, []),
                                            ("an arc into a tighter one", polyline(tighter), 60, []),
                                            ("an ogee", polyline(ogee), 0, [10.0, 10.0]),
                                            ("a lens", polyline(lens), 0, [10.0, 10.0])):
            with self.subTest(said=said):
                read = self.read(content)
                self.assertEqual((lines, radii, ()),
                                 (len(read.lines), [arc["radius"] for arc in read.arcs], read.circles))

    def test_a_bezier_along_its_chord_is_a_line(self) -> None:
        [line] = self.read("10 10 m 20 10 30 10 40 10 c S").lines
        self.assertEqual(([10.0, 10.0], [40.0, 10.0]), (line["start"], line["end"]))

    def test_a_form_is_read_where_the_page_places_it(self) -> None:
        stream = f"0.5 w {circle(0, 0, 5)} S"
        form = (f"<< /Type /XObject /Subtype /Form /BBox [-10 -10 10 10] /Matrix [2 0 0 2 0 0] "
                f"/Length {len(stream)} >>\nstream\n{stream}\nendstream")
        read = self.read("q 1 0 0 1 100 150 cm /Fm1 Do Q", xobjects={"Fm1": form})
        [found] = read.circles
        # The form's matrix doubles it and the page's moves it: both reach the centre, the size and the weight.
        self.assertEqual(([100.0, 150.0], 20.0, 1.0), (found["center"], round(found["diameter"], 2), found["width"]))

    def test_what_the_page_paints_after_a_form_is_the_pages_again(self) -> None:
        stream = "0 0 m 10 0 l S"
        form = (f"<< /Type /XObject /Subtype /Form /BBox [0 0 10 10] /Matrix [1 0 0 1 100 100] "
                f"/Length {len(stream)} >>\nstream\n{stream}\nendstream")
        read = self.read(f"/Fm1 Do 0 50 m 20 50 l S {text(10, 20, 'A')}", xobjects={"Fm1": form})
        self.assertEqual([([100.0, 100.0], [110.0, 100.0]), ([0.0, 50.0], [20.0, 50.0])],
                         [(line["start"], line["end"]) for line in read.lines])
        self.assertEqual([[10.0, 20.0]], [found["at"] for found in read.texts])

    def test_a_stroke_is_as_wide_as_the_matrix_it_is_painted_under_makes_it(self) -> None:
        # A width set before the matrix changes, one a form takes from where it is invoked, one a graphics state
        # dictionary sets, and the width a PDF starts at, 1: each as wide as it is drawn.
        stream = "0 0 m 10 0 l S"
        form = f"<< /Type /XObject /Subtype /Form /BBox [0 0 10 10] /Length {len(stream)} >>\nstream\n{stream}\nendstream"
        content = ("0 10 m 10 10 l S "
                   "0.5 w q 0.5 0 0 0.5 0 0 cm 0 40 m 20 40 l S Q "
                   "q 0.3 w 1 0 0 1 0 30 cm /Fm1 Do Q "
                   "/Thin gs [3 1] 0 d 0 40 m 10 40 l S /Dashed gs 0 50 m 10 50 l S")
        read = self.read(content, xobjects={"Fm1": form}, states="/Thin << /LW 0.13 >> /Dashed << /D [[2 1] 0] /LW 0.2 >>")
        self.assertEqual([(10.0, 1.0, False), (20.0, 0.25, False), (30.0, 0.3, False), (40.0, 0.13, True), (50.0, 0.2, True)],
                         [(line["start"][1], line["width"], line["dashed"]) for line in read.lines])

    def test_a_clip_and_an_unpainted_path_draw_nothing(self) -> None:
        read = self.read("10 10 50 50 re W n 20 20 m 30 30 l n")
        self.assertEqual(((), 0, ("this page draws nothing",)), (read.lines, read.fills, read.warnings))

    def test_a_rotated_page_is_read_as_it_is_shown(self) -> None:
        read = self.read("10 20 m 10 60 l S", rotate=90)
        self.assertEqual((297.0, 210.0), (read.width, read.height))
        [line] = read.lines
        self.assertEqual(([20.0, 200.0], [60.0, 200.0]), (line["start"], line["end"]))

    def test_a_region_keeps_only_what_lies_inside_it(self) -> None:
        content = f"{circle(50, 50, 10)} S {circle(150, 50, 10)} S 30 30 m 70 30 l S {text(40, 80, 'IN')} {text(140, 80, 'OUT')}"
        read = self.read(content, region="20,20,90,100")
        self.assertEqual(([[50.0, 50.0]], 1, ["IN"]),
                         ([found["center"] for found in read.circles], len(read.lines), [t["text"] for t in read.texts]))

    def test_points_on_a_line_fit_no_circle(self) -> None:
        self.assertIsNone(_geometry.fit_circle([(0.0, 0.0), (1.0, 1.0), (2.0, 2.0), (3.0, 3.0)]))


    def test_two_arcs_whose_shared_end_changes_hands_are_read(self) -> None:
        # Cut from an NX export: once the second arc takes a fragment from the first, what is left of the first
        # lies along no circle.
        points = [
            (497.116806, 689.419500), (497.116806, 689.437139), (497.120333, 689.465361), (497.130917, 689.490056),
            (497.141500, 689.514750), (497.159139, 689.539444), (497.169722, 689.553556), (497.180306, 689.567667),
            (497.190889, 689.578250), (497.205000, 689.592361), (497.233222, 689.617056), (497.264972, 689.638222),
            (497.300250, 689.662917), (497.339056, 689.684083), (497.349639, 689.691139), (497.360222, 689.698194),
            (497.370806, 689.701722), (497.381389, 689.708778), (497.406083, 689.719361), (497.430778, 689.729944),
            (497.480167, 689.747583), (497.533083, 689.768750), (497.589528, 689.786389), (497.645972, 689.804028),
            (497.677722, 689.811083), (497.709472, 689.821667), (497.723583, 689.825194), (497.741222, 689.828722),
            (497.755333, 689.832250), (497.772972, 689.835778), (497.840000, 689.849889), (497.907028, 689.860472)]
        pieces = _geometry._pieces(points)
        self.assertEqual(0, pieces[0][0])
        self.assertEqual(len(points) - 1, pieces[-1][1])
        self.assertEqual([piece[1] for piece in pieces[:-1]], [piece[0] for piece in pieces[1:]])


class Texts(ReadTest):
    def test_a_string_says_where_it_is_set_its_height_and_its_angle(self) -> None:
        read = self.read(f"{text(50, 60, 'PLATE')} {text(120, 60, '56.57', angle=45)}")
        self.assertEqual([("PLATE", [50.0, 60.0], 3.5, 0.0), ("56.57", [120.0, 60.0], 3.5, 45.0)],
                         [(t["text"], t["at"], t["height"], t["rotation"]) for t in read.texts])
        # Helvetica sets PLATE 3.168 em wide: the width is the string's own, along its baseline.
        self.assertAlmostEqual(3.5 * 3.168, read.texts[0]["width"], places=3)

    def test_characters_shown_one_by_one_are_one_string_and_a_gap_is_a_space(self) -> None:
        one_by_one = "BT /F1 3.5 Tf 1 0 0 1 50 60 Tm (1) Tj (0) Tj (0) Tj ET"
        kerned = "BT /F1 3.5 Tf 1 0 0 1 50 80 Tm [(349.3) -600 (H7)] TJ ET"
        apart = f"{text(50, 100, 'A')} {text(90, 100, 'B')}"
        read = self.read(f"{one_by_one} {kerned} {apart}")
        self.assertEqual(["100", "349.3 H7", "A", "B"], [t["text"] for t in read.texts])

    def test_a_page_of_outlines_says_it_has_no_text_layer(self) -> None:
        read = self.read("20 20 m 30 20 l 25 30 l h f 40 40 m 80 40 l S")
        self.assertEqual(((), (), 1), (read.texts, read.dims, read.fills))
        self.assertEqual(("this page has no text layer: its 1 filled paths may be its text as outlines, and its "
                          "dimensions need OCR; no dimension is measured: no two arrowheads point apart at the ends "
                          "of one stroked line",), read.warnings)
        self.assertEqual(["warning: " + read.warnings[0]], read.warning_lines())

    def test_a_scan_says_it_is_one(self) -> None:
        image = ("<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 "
                 "/Length 1 >>\nstream\n0\nendstream")
        read = self.read("q 200 0 0 280 5 5 cm /Im1 Do Q", xobjects={"Im1": image})
        self.assertEqual((1, ("this page holds 1 picture and no vector geometry: it is a scan, and nothing of it is "
                              "read",)), (read.images, read.warnings))
        # A scan with a text layer over it (an OCR'd one): the text is read, and the warning says so.
        read = self.read(f"q 200 0 0 280 5 5 cm /Im1 Do Q {text(20, 20, '349.3')}", xobjects={"Im1": image})
        self.assertEqual(([349.3], ("this page holds 1 picture and no vector geometry: it is a scan, and only its "
                                    "text layer is read",)), ([dim["value"] for dim in read.dims], read.warnings))


class Dimensions(ReadTest):
    def test_a_value_between_two_arrowheads_names_them_and_their_distance(self) -> None:
        value = text(92, 41.5, "200 \\2610.5")  # 200 ±0.5, the sign as its octal code in WinAnsi
        read = self.read(f"{dimension((50, 40), (150, 40))} {value}")
        [dim] = read.dims
        self.assertEqual({"text": "200 ±0.5", "value": 200.0, "kind": "linear", "at": [92.0, 41.5],
                          "between": [[50.0, 40.0], [150.0, 40.0]], "measured": 100.0}, dim)

    def test_a_chain_on_one_line_gives_each_value_its_own_span(self) -> None:
        content = (f"{dimension((50, 30), (90, 30))} {dimension((90, 30), (150, 30))} "
                   f"{text(67, 31.5, '40')} {text(117, 31.5, '60')}")
        self.assertEqual([("40", [[50.0, 30.0], [90.0, 30.0]]), ("60", [[90.0, 30.0], [150.0, 30.0]])],
                         [(dim["text"], dim["between"]) for dim in self.read(content).dims])

    def test_a_value_set_along_a_slanted_line_is_paired_with_it(self) -> None:
        read = self.read(f"{dimension((100, 40), (140, 80))} {text(116, 58, '56.57', angle=45)}")
        [dim] = read.dims
        self.assertEqual(([[100.0, 40.0], [140.0, 80.0]], 56.5685), (dim["between"], dim["measured"]))

    def test_a_value_as_near_two_lines_names_neither(self) -> None:
        # The text sits midway between two dimension lines: either could be its own, so neither is said.
        content = f"{dimension((50, 40), (150, 40))} {dimension((50, 46), (150, 46))} {text(95, 41.8, '100')}"
        value, *lines = self.read(content).dims
        self.assertEqual((100.0, None, None), (value["value"], value["between"], value["measured"]))
        # Each line is a dimension still, with what it measures and no value.
        self.assertEqual([(None, [[50.0, 40.0], [150.0, 40.0]]), (None, [[50.0, 46.0], [150.0, 46.0]])],
                         [(line["value"], line["between"]) for line in lines])

    def test_a_thread_on_a_dimension_line_names_its_points_as_any_value_does(self) -> None:
        [dim] = self.read(f"{dimension((50, 40), (58, 40))} {text(51, 41.5, 'M8')}").dims
        self.assertEqual(("thread", [[50.0, 40.0], [58.0, 40.0]], 8.0), (dim["kind"], dim["between"], dim["measured"]))

    def test_a_number_with_no_arrowheads_is_a_value_and_names_no_points(self) -> None:
        read = self.read(f"0.13 w 50 40 m 150 40 l S {text(95, 41.5, '100')}")
        [dim] = read.dims
        self.assertEqual((100.0, None), (dim["value"], dim["between"]))

    def test_a_page_with_no_text_layer_still_says_what_each_dimension_measures(self) -> None:
        # Two dimensions set on one line, 80 and 12 long, their values outlines (a filled path each): each is its
        # own span, and the stretch between the two, where no dimension line runs, is none.
        outline = "88 42 m 92 42 l 92 45 l 88 45 l h f 174 42 m 178 42 l 178 45 l 174 45 l h f"
        read = self.read(f"{dimension((50, 40), (130, 40))} {dimension((170, 40), (182, 40))} {outline}")
        self.assertEqual([{"text": None, "value": None, "kind": None, "at": None,
                           "between": [[50.0, 40.0], [130.0, 40.0]], "measured": 80.0},
                          {"text": None, "value": None, "kind": None, "at": None,
                           "between": [[170.0, 40.0], [182.0, 40.0]], "measured": 12.0}], list(read.dims))
        self.assertEqual(("this page has no text layer: its 6 filled paths may be its text as outlines, and its "
                          "dimensions need OCR; dims holds the 2 that two arrowheads measure, each with no value",),
                         read.warnings)
        self.assertEqual([[[170.0, 40.0], [182.0, 40.0]]],
                         [dim["between"] for dim in self.read(f"{dimension((50, 40), (130, 40))} "
                                                              f"{dimension((170, 40), (182, 40))}",
                                                              region="160,30,200,50").dims])

    def test_arrowheads_with_no_line_between_them_or_pointing_at_each_other_are_no_dimension(self) -> None:
        apart = f"{arrow((50, 40), (-1, 0))} {arrow((150, 40), (1, 0))}"
        facing = f"0.13 w 50 40 m 150 40 l S {arrow((50, 40), (1, 0))} {arrow((150, 40), (-1, 0))}"
        for content in (apart, facing):
            with self.subTest(content=content):
                self.assertEqual((), self.read(content).dims)

    def test_two_arrowheads_are_a_dimension_whichever_is_drawn_first(self) -> None:
        # The head at 60 points 5 degrees off the line, as one whose sides a page's rounding turned does.
        line, value = "0.13 w 50 40 m 60 40 l S", text(53, 41.5, "20")
        square = arrow((50, 40), (-1, 0))
        turned = arrow((60, 40), (math.cos(math.radians(5)), -math.sin(math.radians(5))))
        for heads in (f"{square} {turned}", f"{turned} {square}"):
            for named, content in ((None, f"{line} {heads}"), ("20", f"{line} {heads} {value}")):
                with self.subTest(heads=heads, named=named):
                    [dim] = self.read(content).dims
                    self.assertEqual((named, [[50.0, 40.0], [60.0, 40.0]], 10.0),
                                     (dim["text"], sorted(dim["between"]), dim["measured"]))

    def test_a_dimension_line_is_found_at_any_angle_and_longer_than_its_dimension(self) -> None:
        for degrees in (0, 37, 90, 143, 180, 270):
            x, y = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
            start, end = (100 - 40 * x, 150 - 40 * y), (100 + 40 * x, 150 + 40 * y)
            content = (f"0.13 w {100 - 70 * x:.5f} {150 - 70 * y:.5f} m {100 + 70 * x:.5f} {150 + 70 * y:.5f} l S "
                       f"{arrow(start, (-x, -y))} {arrow(end, (x, y))}")
            with self.subTest(degrees=degrees):
                self.assertEqual([80.0], [round(dim["measured"], 2) for dim in self.read(content).dims])

    def test_a_line_far_longer_than_any_sheet_is_read_as_any_other(self) -> None:
        # A file may state any coordinate: what reading one costs does not grow with it.
        content = (f"{dimension((50, 40), (80, 40))} -900000000 60 m 900000000 60 l S "
                   f"{arrow((50, 60), (-1, 0))} {arrow((90, 60), (1, 0))}")
        self.assertEqual([30.0, 40.0], sorted(dim["measured"] for dim in self.read(content).dims))

    def test_a_points_mark_is_no_arrowhead(self) -> None:
        # A filled triangle 0.18 long, as one marks a feature's centre, shaped as an arrowhead is and a
        # seventeenth of its size, opposite a real one on a stroked line.
        content = f"0.13 w 50 40 m 150 40 l S {arrow((50, 40), (-1, 0), size=0.06)} {arrow((150, 40), (1, 0))}"
        [dim] = self.read(f"{content} {text(95, 41.5, '100')}").dims
        self.assertEqual((100.0, None), (dim["value"], dim["between"]))

    def test_what_reads_as_a_value_and_what_does_not(self) -> None:
        strings = ["\\33040 H7", "R5", "4x M8", "45\\260", "\\(12,5\\)", "10 +0.1/-0.2", "1:2", "SCALE", "A3", "P-1",
                   "2x45\\260", "10 x 20", "2024-05-01", "12-3", "10 -0.1"]
        content = " ".join(text(20, 20 + 10 * row, string) for row, string in enumerate(strings))
        dims = self.read(content).dims
        self.assertEqual([("Ø40 H7", 40.0, "diameter"), ("R5", 5.0, "radius"), ("4x M8", 8.0, "thread"),
                          ("45°", 45.0, "angle"), ("(12,5)", 12.5, "linear"), ("10 +0.1/-0.2", 10.0, "linear"),
                          ("10 -0.1", 10.0, "linear")],
                         [(dim["text"], dim["value"], dim["kind"]) for dim in dims])
        self.assertEqual([4], [dim["count"] for dim in dims if "count" in dim])

    def test_a_triangle_that_is_no_arrowhead_ends_no_dimension(self) -> None:
        # Two blunt, equal-sided triangles on one line, facing apart: marks, not arrowheads.
        blunt = "50 40 m 53 42 l 53 38 l h f 150 40 m 147 42 l 147 38 l h f"
        [dim] = self.read(f"{blunt} {text(95, 41.5, '100')}").dims
        self.assertIsNone(dim["between"])


class StrokedArrowheads(ReadTest):
    def test_arrowheads_drawn_as_their_two_sides_measure_a_dimension(self) -> None:
        # NX fills no arrowhead: its two sides are strokes, and so is what fills it.
        fill = " ".join(f"{20 + 0.5 * step} 50 m {20 + 0.5 * step} {50 + 0.08 * step} l S" for step in range(1, 6))
        content = (f"0.13 w 20 50 m 80 50 l S {open_arrow((20, 50), (-1, 0))} {open_arrow((80, 50), (1, 0))} {fill} "
                   "0.25 w 10 10 m 200 10 l S")
        read = self.read(content)
        self.assertEqual([{"text": None, "value": None, "kind": None, "at": None,
                           "between": [[20.0, 50.0], [80.0, 50.0]], "measured": 60.0}], list(read.dims))
        self.assertEqual(("this page has no text layer; dims holds the 1 that two arrowheads measure, with no "
                          "value",), read.warnings)
        # With a text layer, the value between them names them.
        [dim] = self.read(f"{content} {text(46, 51, '120')}").dims
        self.assertEqual((120.0, [[20.0, 50.0], [80.0, 50.0]], 60.0), (dim["value"], dim["between"], dim["measured"]))

    def test_two_strokes_from_one_point_that_are_no_arrowhead_measure_nothing(self) -> None:
        line = "0.13 w 20 50 m 80 50 l S"
        for said, one, other in (
                ("a corner wider than an arrowhead's tip", open_arrow((20, 50), (-1, 0), angle=60),
                 open_arrow((80, 50), (1, 0), angle=60)),
                ("sides shorter than an arrowhead's", open_arrow((20, 50), (-1, 0), side=0.3),
                 open_arrow((80, 50), (1, 0), side=0.3)),
                ("sides of two lengths", "20 50 m 23.5 50.6 l S 20 50 m 22 49.65 l S", open_arrow((80, 50), (1, 0))),
                ("heads that point at each other", open_arrow((20, 50), (1, 0)), open_arrow((80, 50), (-1, 0)))):
            with self.subTest(said=said):
                read = self.read(f"{line} {one} {other}")
                self.assertEqual((), read.dims)
                self.assertEqual(("this page has no text layer; no dimension is measured: no two arrowheads point "
                                  "apart at the ends of one stroked line",), read.warnings)

    def test_an_arrowhead_filled_and_stroked_is_one(self) -> None:
        heads = f"{arrow((20, 50), (-1, 0))} {arrow((80, 50), (1, 0))}".replace("h f", "b")
        read = self.read(f"0.13 w 20 50 m 80 50 l S {heads}")
        self.assertEqual([([[20.0, 50.0], [80.0, 50.0]], 60.0)],
                         [(dim["between"], dim["measured"]) for dim in read.dims])

    def test_an_arrowhead_whose_sides_are_drawn_more_than_once_is_one(self) -> None:
        heads = f"{open_arrow((20, 50), (-1, 0))} {open_arrow((80, 50), (1, 0))}"
        read = self.read(f"0.13 w 20 50 m 80 50 l S 20 50 m 80 50 l S {heads} {heads} {heads}")
        self.assertEqual([([[20.0, 50.0], [80.0, 50.0]], 60.0)],
                         [(dim["between"], dim["measured"]) for dim in read.dims])


class Refusals(ReadTest):
    def test_each_is_said_by_name_before_anything_is_read(self) -> None:
        sheet = self.folder / "sheet.pdf"
        sheet.write_bytes(pdf("10 10 m 20 20 l S", pages=2))
        self.assertEqual((2, 2), (drawing.read(sheet, page=2).page, drawing.read(sheet, page=2).pages))
        notes = self.folder / "notes.pdf"
        notes.write_text("not a drawing", encoding="utf-8")
        for call, said in ((lambda: drawing.read(sheet, page=3), "--page 3: sheet.pdf has 2 pages"),
                           (lambda: drawing.read(sheet, page=0), "--page 0: pages are counted from 1"),
                           (lambda: drawing.read(sheet, region="1,2,3"), "--region '1,2,3': give X0,Y0,X1,Y1"),
                           (lambda: drawing.read(sheet, region="5,5,1,9"), "X0 must be less than X1"),
                           (lambda: drawing.read(self.folder / "none.pdf"), "no such file: "),
                           (lambda: drawing.read(notes), "notes.pdf is not a PDF pdfminer can read")):
            with self.subTest(said=said), self.assertRaises(ArgumentRefused) as refused:
                call()
            self.assertIn(said, str(refused.exception))

    def test_the_summary_says_what_was_read_and_where_the_rest_is(self) -> None:
        read = self.read(f"{dimension((50, 40), (150, 40))} {text(95, 41.5, '100')} 0.25 w {circle(100, 150, 20)} S")
        self.assertEqual([f"{read.path}: page 1 of 1, 210 x 297 mm",
                          "  lines 1 · circles 1 · arcs 0 · curves 0 · fills 2 · images 0",
                          "  texts 1 · dims 1 (1 between two arrowheads)",
                          "  weights 0.13 mm x1, 0.25 mm x1",
                          "  --json gives every one of them"], read.human_lines())


if __name__ == "__main__":
    unittest.main()
