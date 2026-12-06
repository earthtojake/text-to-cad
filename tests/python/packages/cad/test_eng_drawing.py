"""``@eng_drawing``: a PDF sheet derived from a part.

The part is built with build123d so every expected number is known from the
construction: a 40 x 30 x 10 box with one 6 mm hole dimensioned overall reads
40 and 30 because it was built that way, and its hole gets a centre mark
because the projected outline contains a full circle.

``_render_sheet`` returns the in-memory ezdxf document the PDF is rendered
from, so the sheet's content is asserted there; the decorator's own tests
cover the document that reaches disk.
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path
from tests.python.support.tmp_root import temporary_directory


def _part():
    from build123d import Align, Box, Cylinder, Pos

    align = (Align.CENTER, Align.CENTER, Align.MIN)
    return Box(40, 30, 10, align=align) - Pos(10, 5, 0) * Cylinder(3, 10, align=align)


def _sheet(part):
    from cad.eng_drawing import Sheet

    sheet = Sheet("A4", title="TEST BLOCK", part_number="T-1", revision="B", notes=["ONE", "TWO"])
    top = sheet.view(part, "top", at=(100, 120))
    front = sheet.view(part, "front", at=(100, 50))
    top.overall()
    top.diameter((10, 5, 10), 3, text="%%c6 THRU")
    front.dim((20, -15, 0), (20, -15, 10), offset=12)
    return sheet


def _dim_texts(doc):
    texts = []
    for dim in doc.modelspace().query("DIMENSION"):
        block = doc.blocks.get(dim.dxf.geometry)
        texts.extend(e.text for e in block if e.dxftype() == "MTEXT")
    return texts


# A sheet with every kind of edge on it -- the walls of a hole are lines, the hole
# from above a circle, from the isometric view an ellipse -- as source, so a child
# process can run it.
_KINDS_SHEET = """
from build123d import Box, Cylinder
from cad.eng_drawing import Sheet


def kinds():
    part = Box(60, 40, 20) - Cylinder(6, 40)
    sheet = Sheet("A3", title="KINDS")
    sheet.view(part, "front", at=(100, 200))
    sheet.view(part, "top", at=(300, 200))
    sheet.view(part, "iso", at=(200, 90))
    return sheet
"""


class DrawingSheetTests(unittest.TestCase):
    def test_a_sheet_writes_views_dimensions_marks_frame_and_title(self) -> None:
        from cad.eng_drawing import _render_sheet

        doc = _render_sheet(_sheet(_part()), index=1, count=2, label="t")
        msp = doc.modelspace()
        kinds = {}
        for entity in msp:
            kinds[entity.dxftype()] = kinds.get(entity.dxftype(), 0) + 1
        self.assertEqual(kinds.get("DIMENSION"), 3, "overall width + height, the front height")
        self.assertEqual(kinds.get("LEADER"), 1, "the hole callout is a leader to text outside the view")
        self.assertGreaterEqual(kinds.get("TEXT", 0), 6, "title block, notes and two view labels")
        by_layer = {}
        for entity in msp:
            by_layer.setdefault(entity.dxf.layer, 0)
            by_layer[entity.dxf.layer] += 1
        self.assertGreater(by_layer.get("VISIBLE", 0), 0)
        self.assertGreater(by_layer.get("HIDDEN", 0), 0, "the hole is hidden in the front view")
        self.assertEqual(by_layer.get("CENTER", 0), 2, "one centre mark: two lines")
        # Measured, not typed: the overall dimensions read the box.
        texts = _dim_texts(doc)
        self.assertIn("40", texts)
        self.assertIn("30", texts)
        self.assertIn("10", texts)
        callouts = [e.dxf.text for e in msp.query("TEXT") if e.dxf.layer == "DIM"]
        self.assertEqual(callouts, ["%%c6 THRU"])
        # The callout text sits outside the view's extent, not across the part.
        callout = next(e for e in msp.query("TEXT") if e.dxf.layer == "DIM")
        outline_x = [p[0] for e in msp.query("LWPOLYLINE LINE") if e.dxf.layer == "VISIBLE" for p in _points(e)]
        self.assertTrue(callout.dxf.insert.x > max(outline_x) or callout.dxf.insert.x < min(outline_x))
        # A4 landscape frame at the margin.
        frame = [e for e in msp if e.dxftype() == "LWPOLYLINE" and e.dxf.layer == "SHEET"]
        self.assertEqual(len(frame), 1)
        xs = [p[0] for p in frame[0].get_points("xy")]
        self.assertAlmostEqual(max(xs) - min(xs), 297 - 20, places=6)
        title_text = [e.dxf.text for e in msp.query("TEXT")]
        self.assertIn("TEST BLOCK", title_text)
        self.assertTrue(any("SHEET 1 OF 2" in t and "REV B" in t for t in title_text))

    def test_every_layer_linetype_exists_in_the_table(self) -> None:
        """A layer naming a linetype the document does not define draws continuous.

        ezdxf's `setup=True` table has DASHED and CENTER and no HIDDEN, and it
        substitutes silently (the audit reports "Replaced undefined linetype"),
        so hidden edges printed solid. Asserting the NAME on the layer cannot
        catch that; asserting the table can.
        """
        from cad.eng_drawing import _LAYERS, _render_sheet

        doc = _render_sheet(_sheet(_part()), index=1, count=1, label="t")
        defined = {lt.dxf.name.upper() for lt in doc.linetypes}
        for name, (_color, linetype, _weight) in _LAYERS.items():
            self.assertIn(linetype.upper(), defined, f"layer {name} names an undefined linetype")
        auditor = doc.audit()
        self.assertEqual(list(auditor.errors), [])
        self.assertEqual([str(fix) for fix in auditor.fixes], [])

    def test_the_hidden_line_pass_writes_each_edge_once(self) -> None:
        """The kernel returns a hidden edge once per face that hides it."""
        from cad.eng_drawing import Sheet, _render_sheet

        part = _part()
        sheet = Sheet("A4")
        sheet.view(part, "front", at=(150, 105))
        doc = _render_sheet(sheet, index=1, count=1, label="dupes")
        drawn: dict[str, list] = {}
        for entity in doc.modelspace().query("LINE LWPOLYLINE CIRCLE ARC"):
            if entity.dxf.layer not in ("VISIBLE", "HIDDEN"):
                continue
            key = (entity.dxftype(), tuple(sorted(tuple(round(v, 6) for v in p) for p in _points(entity))))
            drawn.setdefault(entity.dxf.layer, []).append(key)
        for layer, keys in drawn.items():
            self.assertEqual(len(keys), len(set(keys)), f"{layer} holds duplicate geometry")
        self.assertGreater(len(drawn.get("HIDDEN", [])), 0, "the bore is hidden in the front view")

    def test_dimension_points_land_on_the_projected_geometry(self) -> None:
        """A dimension between the box's top corners spans exactly the drawn outline."""
        from cad.eng_drawing import Sheet, _render_sheet

        part = _part()
        sheet = Sheet("A4")
        top = sheet.view(part, "top", at=(100, 100))
        top.dim((-20, 15, 10), (20, 15, 10), offset=10)
        doc = _render_sheet(sheet, index=1, count=1, label="t")
        msp = doc.modelspace()
        dim = list(msp.query("DIMENSION"))[0]
        p1, p2 = dim.dxf.defpoint2, dim.dxf.defpoint3
        self.assertAlmostEqual(abs(p2.x - p1.x), 40.0, places=5)
        xs = [p[0] for e in msp.query("LWPOLYLINE LINE") if e.dxf.layer == "VISIBLE" for p in _points(e)]
        self.assertAlmostEqual(min(p1.x, p2.x), min(xs), places=4)
        self.assertAlmostEqual(max(p1.x, p2.x), max(xs), places=4)

    def test_a_scaled_sheet_prints_true_size_values(self) -> None:
        """At 1:2 an 80 x 50 x 10 plate still reads 80, 50 and 10.

        The dimension measures SHEET millimetres, which are the model's only at
        1:1, so each view sets dimlfac to the inverse of its own scale.
        """
        from build123d import Align, Box
        from cad.eng_drawing import Sheet, _render_sheet

        part = Box(80, 50, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
        for scale in (1.0, 0.5, 0.25):
            with self.subTest(scale=scale):
                sheet = Sheet("A3", scale=scale, title="PLATE")
                top, front, _right = sheet.three_views(part)
                top.overall()
                front.dim((-40, -25, 0), (-40, -25, 10), offset=-14)
                doc = _render_sheet(sheet, index=1, count=1, label="s")
                texts = _dim_texts(doc)
                self.assertIn("80", texts)
                self.assertIn("50", texts)
                self.assertIn("10", texts)
        # A view drawn at its own scale reads true size too.
        sheet = Sheet("A3", scale=1.0)
        sheet.view(part, "top", at=(210, 150), scale=0.5).overall()
        self.assertEqual(sorted(_dim_texts(_render_sheet(sheet, index=1, count=1, label="s"))), ["50", "80"])

    def test_a_tolerance_prints_the_authors_deviation_at_any_scale(self) -> None:
        from build123d import Align, Box
        from cad.eng_drawing import Sheet, _render_sheet

        part = Box(80, 50, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
        sheet = Sheet("A3", scale=0.5)
        front = sheet.view(part, "front", at=(210, 150))
        front.dim((-40, -25, 0), (40, -25, 0), offset=-14, tol=0.1)
        texts = _dim_texts(_render_sheet(sheet, index=1, count=1, label="tol"))
        self.assertTrue(any("80" in t and "±0.10" in t for t in texts), texts)

    def test_an_unplaced_dimension_takes_the_next_free_row(self) -> None:
        """`dim()` used to default to the row `overall()` writes into."""
        from cad.eng_drawing import Sheet, _render_sheet

        part = _part()
        sheet = Sheet("A4")
        top = sheet.view(part, "top", at=(150, 105))
        top.overall()
        top.dim((-20, 15, 10), (20, 15, 10))
        top.dim((-20, -15, 10), (20, -15, 10))
        doc = _render_sheet(sheet, index=1, count=1, label="rows")
        # The three horizontal dimensions: the overall width and the two unplaced ones.
        rows = sorted(round(d.dxf.defpoint.y, 3) for d in doc.modelspace().query("DIMENSION")
                      if abs(float(d.dxf.angle)) < 1e-9)
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(set(rows)), 3, f"two dimensions share a row: {rows}")
        self.assertEqual([round(b - a, 3) for a, b in zip(rows, rows[1:])], [12.0, 12.0],
                         "one clear row apart")

    def test_views_that_run_off_the_frame_are_refused_with_a_scale_that_fits(self) -> None:
        from build123d import Align, Box
        from cad.eng_drawing import Sheet, _render_sheet

        part = Box(3000, 1200, 200, align=(Align.CENTER, Align.CENTER, Align.MIN))
        sheet = Sheet("A3")
        sheet.three_views(part)
        with self.assertRaises(ValueError) as caught:
            _render_sheet(sheet, index=1, count=1, label="big")
        message = str(caught.exception)
        self.assertIn("off the frame", message)
        suggested = float(message.split("Sheet(scale=")[1].split(")")[0])
        self.assertLess(suggested, 1.0)
        # The suggestion has to be one that actually works.
        fits = Sheet("A3", scale=suggested)
        fits.three_views(part)
        _render_sheet(fits, index=1, count=1, label="big")

    def test_a_title_longer_than_its_cell_is_cut_not_overrun(self) -> None:
        """Measured the way it is drawn, whatever font this machine resolves.

        A character is not a fixed fraction of the cap height, and which
        fraction it is depends on the font the renderer finds: proportional
        here, near-monospace on a runner with no system fonts. Whether a given
        title has to be cut or merely shrunk is that font's business. That it
        ends up inside its cell is not.
        """
        from cad.eng_drawing import _MIN_TEXT_MM, Sheet, _render_sheet, _text_width

        cell = min(180.0, 297 - 20) * 0.6 - 6
        for title in ("ENCLOSURE",
                      "ELECTRONICS ENCLOSURE BASE",
                      "ELECTRONICS ENCLOSURE BASE, LOWER HALF, REVISION C, MACHINED FROM 6061-T6 BILLET",
                      "M" * 400):
            with self.subTest(title=title):
                sheet = Sheet("A4", title=title)
                sheet.view(_part(), "top", at=(150, 120))
                doc = _render_sheet(sheet, index=1, count=1, label="long")
                drawn = next(e for e in doc.modelspace().query("TEXT[layer=='TITLE']")
                             if e.dxf.text and title.startswith(e.dxf.text.rstrip("…")[:4]))
                self.assertGreaterEqual(drawn.dxf.height, _MIN_TEXT_MM, "still legible")
                self.assertLessEqual(_text_width(drawn.dxf.text, drawn.dxf.height), cell + 1e-6,
                                     f"{drawn.dxf.text!r} at {drawn.dxf.height} runs into the SCALE cell")
                if drawn.dxf.text != title:
                    self.assertTrue(drawn.dxf.text.endswith("…"),
                                    f"{drawn.dxf.text!r} was shortened without saying so")

    def test_first_angle_lays_the_views_out_first_angle(self) -> None:
        """The label and the arrangement are the same decision."""
        from cad.eng_drawing import Sheet

        part = _part()
        third = Sheet("A3")
        t_top, t_front, t_right = third.three_views(part)
        self.assertGreater(t_top.at[1], t_front.at[1], "third angle: the plan sits above the front")
        self.assertGreater(t_right.at[0], t_front.at[0], "third angle: the view from the right sits right")
        first = Sheet("A3", projection="FIRST ANGLE")
        f_top, f_front, f_right = first.three_views(part)
        self.assertLess(f_top.at[1], f_front.at[1], "first angle: the plan sits below the front")
        self.assertLess(f_right.at[0], f_front.at[0], "first angle: the view from the right sits left")

    def test_the_bottom_view_lines_up_under_the_front_view(self) -> None:
        """Third angle draws the bottom view as the top view mirrored, not rotated."""
        from cad.eng_drawing import _Projection

        part = _part()
        top, bottom = _Projection(part, "top"), _Projection(part, "bottom")

        def axes(proj):
            origin = proj.point((0, 0, 0))
            return [tuple(round(a - b, 6) for a, b in zip(proj.point(p), origin))
                    for p in ((1, 0, 0), (0, 1, 0))]

        self.assertEqual(axes(top), [(1.0, 0.0), (0.0, 1.0)])
        self.assertEqual(axes(bottom), [(1.0, 0.0), (0.0, -1.0)], "+X must stay right; +Y flips")

    def test_every_side_view_maps_up_to_up(self) -> None:
        """A model point higher in Z lands higher on the sheet in every view that
        looks along a horizontal direction; the right and left views once mirrored."""
        from cad.eng_drawing import Sheet, _render_sheet

        part = _part()
        for name in ("front", "back", "right", "left"):
            with self.subTest(view=name):
                sheet = Sheet("A3")
                view = sheet.view(part, name, at=(210, 150))
                view.dim((0, 0, 0), (0, 0, 10), offset=12)
                doc = _render_sheet(sheet, index=1, count=1, label="sides")
                dim = doc.modelspace().query("DIMENSION")[0]
                self.assertGreater(dim.dxf.defpoint3.y, dim.dxf.defpoint2.y, "z=10 should sit above z=0")
                self.assertGreater(dim.dxf.defpoint3.y, view.at[1], "the top of the part is above the centre")

    def test_view_label_sits_below_bottom_dimensions(self) -> None:
        from cad.eng_drawing import Sheet, _render_sheet

        part = _part()
        sheet = Sheet("A4")
        front = sheet.view(part, "front", at=(100, 100))
        front.dim((-20, -15, 0), (20, -15, 0), offset=-12)
        doc = _render_sheet(sheet, index=1, count=1, label="label")
        label = next(e for e in doc.modelspace().query("TEXT[layer=='NOTES']") if e.dxf.text == "FRONT")
        dim = doc.modelspace().query("DIMENSION")[0]
        self.assertLess(label.dxf.insert.y, dim.dxf.defpoint.y - 3, "the label hangs under the dimension line")

    def test_round_edges_are_written_as_circles_and_arcs(self) -> None:
        from cad.eng_drawing import Sheet, _render_sheet

        sheet = Sheet("A4")
        sheet.view(_part(), "top", at=(100, 120))
        doc = _render_sheet(sheet, index=1, count=1, label="round")
        circles = [c for c in doc.modelspace().query("CIRCLE") if c.dxf.layer == "VISIBLE"]
        self.assertEqual(len(circles), 1, "the hole seen from above is one CIRCLE")
        self.assertAlmostEqual(circles[0].dxf.radius, 3.0, places=3)

    def test_shop_annotations_are_written(self) -> None:
        from cad.eng_drawing import Sheet, _render_sheet, hole_callout_text

        part = _part()
        sheet = Sheet("A4", title="TAGGED", general_tolerance="ISO 2768-m",
                      revisions=[("A", "2026-09-01", "INITIAL RELEASE"), ("B", "2026-09-17", "HOLE MOVED")])
        top = sheet.view(part, "top", at=(100, 120))
        front = sheet.view(part, "front", at=(100, 50))
        front.dim((20, -15, 0), (20, -15, 10), offset=12, tol=0.1)
        front.dim((-20, -15, 0), (20, -15, 0), offset=-12, tol=(0.05, 0.02), fit="h6")
        top.hole((10, 5, 10), 6, thru=True, count=1)
        top.hole((10, 5, 10), 6.6, depth=12, cbore=(11, 6.5), thread="M6x1 - 6H")
        doc = _render_sheet(sheet, index=1, count=1, label="tagged")
        msp = doc.modelspace()
        texts = _dim_texts(doc)
        self.assertTrue(any("±0.10" in t for t in texts), texts)
        self.assertTrue(any("+0.05" in t and "0.02" in t and "h6" in t for t in texts), texts)
        notes = [e.dxf.text for e in msp.query("TEXT[layer=='NOTES']")]
        self.assertTrue(any("ISO 2768-m" in n for n in notes), notes)
        title_texts = [e.dxf.text for e in msp.query("TEXT[layer=='TITLE']")]
        self.assertIn("DESCRIPTION", title_texts)
        self.assertIn("HOLE MOVED", title_texts)
        callouts = [e.dxf.text for e in msp.query("TEXT[layer=='DIM']")]
        self.assertIn("1× %%c6 THRU", callouts)
        self.assertEqual(hole_callout_text({"diameter": 6.6, "depth": 12, "thru": False, "cbore": (11, 6.5), "csk": None,
                                            "thread": "M6x1 - 6H", "count": None}), "M6x1 - 6H ↧12   ⌴ %%c11 ↧6.5")

    def test_an_angular_dimension_is_written(self) -> None:
        from cad.eng_drawing import Sheet, _render_sheet

        sheet = Sheet("A4")
        front = sheet.view(_part(), "front", at=(100, 100))
        front.angle((-20, -15, 0), (20, -15, 0), (-20, -15, 10), offset=14)
        doc = _render_sheet(sheet, index=1, count=1, label="angle")
        dims = doc.modelspace().query("DIMENSION")
        self.assertTrue(any(d.dimtype == 5 for d in dims), "an angular dimension on the DIM layer")


class SheetWarningTests(unittest.TestCase):
    """What the sheet draws but a reader should look at. Found by running the
    skill on parts it was not written against."""

    def test_a_dimension_whose_points_miss_the_geometry_says_so(self) -> None:
        """A part built from a corner, dimensioned as if it were centred.

        The dimension renders perfectly and measures blank paper, which is the
        one error a shop cannot catch from the print.
        """
        from build123d import Align, Box
        from cad.eng_drawing import Sheet, _render_sheet

        part = Box(120, 30, 30, align=(Align.MIN, Align.CENTER, Align.CENTER))  # X runs 0..120
        sheet = Sheet("A3")
        front = sheet.view(part, "front", at=(210, 150))
        front.dim((0, 0, 15), (30, 0, 15))          # on the part
        front.dim((-60, 0, 15), (-30, 0, 15))       # as if it were centred: off in space
        front.note("BORE", (-55, 0, 0))
        notices: list[str] = []
        _render_sheet(sheet, index=1, count=1, label="off", warnings=notices)

        self.assertEqual(len(notices), 2, notices)
        self.assertTrue(any("dim 1" in n for n in notices), notices)
        self.assertTrue(any("note 2" in n for n in notices), notices)
        self.assertTrue(all("measures blank paper" in n for n in notices), notices)

    def test_a_clean_sheet_warns_about_nothing(self) -> None:
        from cad.eng_drawing import _render_sheet

        notices: list[str] = []
        _render_sheet(_sheet(_part()), index=1, count=1, label="clean", warnings=notices)
        self.assertEqual(notices, [])

    def test_annotation_printed_over_annotation_says_so(self) -> None:
        """Two views are laid out knowing only where the views are, so one view's
        outermost dimension can land on the view label of the view above it."""
        from cad.eng_drawing import Sheet, _render_sheet

        def build(gap):
            # The default gap reserves two dimension rows. Asking the front view
            # for three puts its outermost row where the top view's label hangs.
            sheet = Sheet("A3")
            _top, front, _right = sheet.three_views(_part(), gap=gap)
            front.overall()
            front.dim((-20, -15, 0), (20, -15, 0))
            front.dim((-20, -15, 10), (20, -15, 10))
            notices: list[str] = []
            _render_sheet(sheet, index=1, count=1, label="rows", warnings=notices)
            return [n for n in notices if "annotation overlaps" in n]

        crowded = build(None)
        self.assertTrue(crowded, "three rows into a two-row gap should be reported")
        self.assertIn("three_views(gap=", crowded[0])
        self.assertEqual(build(70), [], "given the room, the same sheet is quiet")

        # The other way round: the top view's own rows below it push its label down onto the front
        # view's overall width. Clear of that dimension's value, the label is printed across its line.
        def label_on_line(offset):
            sheet = Sheet("A3")
            top, front, _right = sheet.three_views(_part())
            front.overall()
            top.dim((-20, -15, 0), (10, -10, 0), orientation="h", offset=offset)
            notices: list[str] = []
            _render_sheet(sheet, index=1, count=1, label="label", warnings=notices)
            return [n for n in notices if "annotation overlaps" in n]

        across = label_on_line(-23)
        self.assertEqual(len(across), 1, across)
        self.assertIn("'TOP' is printed over the line of '40'", across[0])
        self.assertEqual(label_on_line(-12), [], "a row above it, the label is clear of the line")

    def test_a_vertical_dimension_value_is_boxed_as_it_is_turned(self) -> None:
        """A vertical dimension's value is drawn turned 90 degrees, so it is judged by the turned text's
        box: clear of the next row's line it is quiet; across that line it is still reported."""
        from cad.eng_drawing import Sheet, _render_sheet

        def stacked(inner, outer):
            sheet = Sheet("A3")
            front = sheet.view(_part(), "front", at=(200, 150))
            front.dim((20, -15, 0), (20, -15, 10), orientation="v", offset=inner, tol=0.1, fit="H7")
            front.dim((20, -15, 0), (20, -15, 10), orientation="v", offset=outer, text="60")
            notices: list[str] = []
            _render_sheet(sheet, index=1, count=1, label="rows", warnings=notices)
            return [n for n in notices if "the line of '60'" in n]

        for inner, outer in ((12, 18), (12, 20)):
            with self.subTest(inner=inner, outer=outer):
                self.assertEqual(stacked(inner, outer), [], "the turned value is clear of the outer line")
        # On the other side the value sits beyond its own line, so the outer line runs through it.
        self.assertEqual(len(stacked(-12, -18)), 1)


class DrawingVocabularyTests(unittest.TestCase):
    """Every argument is checked where it is written, not at render time."""

    def setUp(self) -> None:
        from cad.eng_drawing import Sheet

        self.view = Sheet("A4").view(_part(), "top", at=(100, 100))

    def test_unknown_view_sheet_and_projection_are_refused(self) -> None:
        from cad.eng_drawing import Sheet

        with self.assertRaises(ValueError):
            Sheet("Letter")
        with self.assertRaises(ValueError):
            Sheet("A4").view(_part(), "diagonal", at=(0, 0))
        with self.assertRaisesRegex(ValueError, "projection"):
            Sheet("A4", projection="THIRD-ANGLE")

    def test_an_unknown_orientation_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "orientation"):
            self.view.dim((0, 0, 0), (1, 0, 0), orientation="x")

    def test_a_hole_that_cannot_be_made_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "diameter"):
            self.view.hole((0, 0, 0), -5)
        with self.assertRaisesRegex(ValueError, "diameter"):
            self.view.hole((0, 0, 0), 0)
        with self.assertRaisesRegex((TypeError, ValueError), "cbore"):
            self.view.hole((0, 0, 0), 6, cbore=5)
        with self.assertRaisesRegex(ValueError, "cbore"):
            self.view.hole((0, 0, 0), 6, cbore=(11, -2))
        with self.assertRaisesRegex(ValueError, "THRU"):
            self.view.hole((0, 0, 0), 6, thru=True, depth=12)
        with self.assertRaisesRegex(ValueError, "radius"):
            self.view.diameter((0, 0, 0), 0)

    def test_a_tolerance_that_is_not_a_tolerance_is_refused(self) -> None:
        with self.assertRaises(TypeError):
            self.view.dim((0, 0, 0), (1, 0, 0), tol="abc")
        with self.assertRaises(TypeError):
            self.view.dim((0, 0, 0), (1, 0, 0), tol=(1, 2, 3))

    def test_an_offset_that_is_not_a_number_is_refused(self) -> None:
        with self.assertRaises(TypeError):
            self.view.dim((0, 0, 0), (1, 0, 0), offset="far")


class DrawingDocumentTests(unittest.TestCase):
    """What reaches disk: one PDF, at the path the caller named, byte-stable."""

    def test_running_the_decorated_function_writes_one_deterministic_pdf(self) -> None:
        from cad.eng_drawing import eng_drawing

        with temporary_directory(prefix="tmp-cad-eng-drawing-") as td:
            out = Path(td) / "PDF" / "block.pdf"

            @eng_drawing(out=str(out))
            def block_drawing():
                return _sheet(_part())

            written = block_drawing()
            self.assertEqual(written, [out])
            self.assertEqual(sorted(p.name for p in out.parent.iterdir()), ["block.pdf"],
                             "no DXF, and no half-written file left behind")
            payload = out.read_bytes()
            self.assertTrue(payload.startswith(b"%PDF"))
            self.assertNotIn(b"CreationDate", payload, "a clock stamp would make the bytes differ per run")
            block_drawing()
            self.assertEqual(out.read_bytes(), payload, "an unchanged drawing rebuilds to identical bytes")

    def test_two_fresh_processes_write_the_same_pdf(self) -> None:
        """The bytes are a function of the part, not of the process: each child
        has its own hash seed, and the sheet draws lines, circles and ellipses,
        each fitted from the kernel's splines and each line of the drawing kept
        once out of the copies the kernel returns."""
        import os
        import subprocess

        from cad.eng_drawing import _render_sheet
        from tests.python.support.paths import SOURCE_PATH

        scope: dict = {}
        exec(_KINDS_SHEET, scope)
        doc = _render_sheet(scope["kinds"](), index=1, count=1, label="kinds")
        drawn = {e.dxftype() for e in doc.modelspace() if e.dxf.layer in ("VISIBLE", "HIDDEN")}
        self.assertTrue({"LINE", "CIRCLE", "ELLIPSE"} <= drawn, drawn)

        script = _KINDS_SHEET + (
            "import sys\n"
            "from cad.eng_drawing import eng_drawing\n"
            "eng_drawing(out=sys.argv[1])(kinds)()\n")
        with temporary_directory(prefix="tmp-cad-eng-drawing-") as td:
            payloads = []
            for seed in ("1", "2"):
                out = Path(td) / f"kinds-{seed}.pdf"
                done = subprocess.run([sys.executable, "-B", "-c", script, str(out)], capture_output=True, text=True,
                                      env={**os.environ, "PYTHONPATH": SOURCE_PATH, "PYTHONHASHSEED": seed},
                                      timeout=300)
                self.assertEqual(done.returncode, 0, done.stderr)
                payloads.append(out.read_bytes())
            self.assertEqual(payloads[0], payloads[1], "two processes drew the same sheet to different bytes")

    def test_a_sheet_per_page(self) -> None:
        from cad.eng_drawing import Sheet, eng_drawing

        with temporary_directory(prefix="tmp-cad-eng-drawing-") as td:
            out = Path(td) / "pair.pdf"
            part = _part()

            @eng_drawing(out=str(out))
            def pair():
                a = Sheet("A4", title="ONE"); a.view(part, "top", at=(150, 105))
                b = Sheet("A4", title="TWO"); b.view(part, "front", at=(150, 105))
                return [a, b]

            self.assertEqual(pair(), [out])
            # matplotlib writes the page tree uncompressed: the tree's /Count is the page count.
            self.assertIn(b"/Count 2", out.read_bytes())

    def test_the_output_path_is_required_and_names_a_pdf(self) -> None:
        from cad.eng_drawing import eng_drawing

        with self.assertRaisesRegex(ValueError, "out="):
            @eng_drawing
            def no_path():
                return _sheet(_part())

        with self.assertRaisesRegex(ValueError, r"\.pdf"):
            @eng_drawing(out="../DXF/wrong.dxf")
            def wrong_suffix():
                return _sheet(_part())

    def test_a_missing_renderer_fails_loudly_and_writes_nothing(self) -> None:
        """The PDF is the drawing: no renderer is a failure, not a skipped half."""
        from cad.eng_drawing import eng_drawing

        with temporary_directory(prefix="tmp-cad-eng-drawing-") as td:
            out = Path(td) / "PDF" / "block.pdf"

            @eng_drawing(out=str(out))
            def block_drawing():
                return _sheet(_part())

            # Only this key is swapped and restored: `patch.dict` on sys.modules
            # rebuilds the whole mapping on exit and would drop every submodule
            # imported inside the block, the CAD kernel's included.
            missing = object()
            previous = sys.modules.get("matplotlib", missing)
            sys.modules["matplotlib"] = None  # `import matplotlib` now raises ImportError
            try:
                with self.assertRaisesRegex(RuntimeError, "PDF"):
                    block_drawing()
            finally:
                if previous is missing:
                    sys.modules.pop("matplotlib", None)
                else:
                    sys.modules["matplotlib"] = previous
            self.assertFalse(out.exists())

    def test_a_function_that_returns_no_sheet_is_refused(self) -> None:
        from cad.eng_drawing import eng_drawing

        with temporary_directory(prefix="tmp-cad-eng-drawing-") as td:
            @eng_drawing(out=str(Path(td) / "x.pdf"))
            def not_a_sheet():
                return 42

            with self.assertRaises(TypeError):
                not_a_sheet()


class UndimensionedSheetTests(unittest.TestCase):
    """A sheet is a drawing before its author has written a dimension."""

    def test_views_alone_with_curved_geometry_still_write_a_pdf(self) -> None:
        """The cut-profile checks graded it as a broken laser-cut file.

        `document_is_drawing` needs a DIMENSION or a LEADER before it will
        believe a document is a document, which is right for a DXF that arrived
        from elsewhere and wrong for one @eng_drawing just built. A projected
        outline with a fillet in it does not close, so every part that was not a
        plain box failed the first time it was drawn -- which is step 3 of the
        skill's own workflow, before step 4 says to dimension anything.
        """
        from build123d import Axis, Box, Cylinder, fillet
        from cad.eng_drawing import Sheet, eng_drawing

        parts = {
            "filleted": fillet(Box(80, 50, 10).edges().filter_by(Axis.Z), 8),
            "cylinder": Cylinder(20, 40),
        }
        with temporary_directory(prefix="tmp-cad-eng-drawing-") as tmp:
            for name, part in parts.items():
                target = Path(tmp) / f"{name}.pdf"

                @eng_drawing(out=str(target))
                def undimensioned(part=part):
                    sheet = Sheet("A3", title=name.upper())
                    sheet.three_views(part)
                    return sheet

                undimensioned()
                self.assertTrue(target.exists(), f"{name} wrote no PDF")
                self.assertGreater(target.stat().st_size, 1000)

    def test_the_duplicate_and_empty_checks_still_run(self) -> None:
        """Exempting the cut-profile checks must not exempt the rest."""
        from cad._engine.export.dxf import validate_drawing_document

        import ezdxf

        doc = ezdxf.new("R2010", setup=True)
        doc.units = ezdxf.units.MM
        msp = doc.modelspace()
        square = [(0, 0), (10, 0), (10, 10), (0, 10)]
        msp.add_lwpolyline(square, close=True, dxfattribs={"layer": "VISIBLE"})
        msp.add_lwpolyline(square, close=True, dxfattribs={"layer": "VISIBLE"})
        msp.add_lwpolyline([(0, 0), (10, 0), (10, 10)], dxfattribs={"layer": "VISIBLE"})
        codes = {f.code for f in validate_drawing_document(doc, drawing=True)}
        self.assertIn("duplicate_entity", codes, "the check that caught the doubled hidden lines")
        self.assertNotIn("open_cut_profile", codes)
        # And the open polyline IS still a finding when nobody vouches for the file.
        self.assertIn("open_cut_profile", {f.code for f in validate_drawing_document(doc)})

        empty = ezdxf.new("R2010", setup=True)
        self.assertIn("empty_drawing", {f.code for f in validate_drawing_document(empty, drawing=True)})


class TextMeasurementTests(unittest.TestCase):
    """The markup is not the text.

    Everything here is asserted against the font this machine resolves, never
    against a millimetre figure. The frontend turns text into glyph paths
    through the same font machinery the measurement asks, so the two agree by
    construction -- on a workstation full of typefaces and on a runner with
    none. Baking in one font's numbers tests the runner, not the code.
    """

    def test_mtext_is_measured_by_the_glyphs_it_draws(self) -> None:
        r"""A toleranced 30 is `\A0;30{\H0.70x;±0.10}`: 15 characters, 7 of
        which draw nothing and 5 of which draw at 0.7 of the height. Counted raw
        at full height that was 37.8 mm of ink where about 14 mm exists."""
        from cad.eng_drawing import _mtext_extent, _text_width

        plain, _ = _mtext_extent("\\A0;30", 3.5)
        toleranced, _ = _mtext_extent("\\A0;30{\\H0.70x;\u00b10.10}", 3.5)
        stacked, _ = _mtext_extent("\\A0;30{\\H0.70x;\\S+0.05^-0.02;}", 3.5)

        # The control codes draw nothing, so the plain value is exactly its digits.
        self.assertAlmostEqual(plain, _text_width("30", 3.5), delta=0.01)
        # And the deviation is charged at 0.7 of the height, as it is drawn.
        self.assertAlmostEqual(toleranced, plain + _text_width("\u00b10.10", 3.5 * 0.7), delta=0.01)
        # Far short of the raw count that produced the false positives: fifteen
        # characters at full height, braces and \H0.70x; included.
        self.assertLess(toleranced, _text_width("30\\H0.70x;\u00b10.10", 3.5) * 0.6)
        # A stacked deviation prints its halves one above the other, so it is as
        # wide as the wider half and not as wide as both.
        self.assertLess(stacked, plain + 2 * _text_width("+0.05", 3.5))

    def test_the_measurement_is_the_font_the_renderer_will_use(self) -> None:
        """No fixed fraction of the cap height serves every string: the ratio
        that fits "ELECTRONICS ENCLOSURE BASE" runs "+0.10" 25% over in a
        proportional font, and a machine with no system fonts resolves a
        different one again. Ask the font, do not assume it."""
        from cad.eng_drawing import _font, _text_width

        font = _font(5.0)
        if font is None:
            self.skipTest("no font machinery here; the conservative ratio applies")
        for value in ("ELECTRONICS ENCLOSURE BASE", "+0.10", "\u00d86 THRU", "R18"):
            with self.subTest(value=value):
                self.assertAlmostEqual(_text_width(value, 5.0), float(font.text_width(value)),
                                       delta=1e-6)

    def test_width_grows_with_the_string_and_the_height(self) -> None:
        from cad.eng_drawing import _text_width

        self.assertEqual(0.0, _text_width("", 3.5))
        self.assertLess(_text_width("12", 3.5), _text_width("1234", 3.5))
        self.assertAlmostEqual(_text_width("1234", 7.0), 2 * _text_width("1234", 3.5), delta=1e-6)

class ChainDimensionTests(unittest.TestCase):
    """The overlap warning has to survive the commonest idiom in drafting."""

    def _warnings(self, pitch: float, tol) -> list:
        from build123d import Box
        from cad.eng_drawing import Sheet, _render_sheet

        span = 160.0
        sheet = Sheet("A3", title="CHAIN")
        top, _front, _right = sheet.three_views(Box(span, 60, 10))
        for i in range(int(span // pitch)):
            top.dim((-span / 2 + pitch * i, 30, 0), (-span / 2 + pitch * (i + 1), 30, 0),
                    tol=tol, offset=14.0)
        notices: list = []
        _render_sheet(sheet, index=1, count=1, label="chain", warnings=notices)
        return [n for n in notices if "overlaps" in n]

    def test_a_toleranced_chain_with_clear_paper_does_not_warn(self) -> None:
        """Five values about 14 mm wide at 30 mm pitch: 16 mm of clear paper.

        The same chain without `tol=` warned about nothing, which is what gave
        the false positive away: the tolerance changed the measurement, not the
        drawing. A warning that cries on a correct sheet is one an agent learns
        to ignore, and that costs the cases where it is right.
        """
        for pitch in (25.0, 30.0, 36.0, 40.0):
            with self.subTest(pitch=pitch):
                self.assertEqual([], self._warnings(pitch, 0.1))
                self.assertEqual([], self._warnings(pitch, None))

    def test_values_that_really_do_collide_still_warn(self) -> None:
        """The pitch comes from the measurement, so this is a collision on any
        font: values packed at half the width of the value itself."""
        from cad.eng_drawing import _mtext_extent

        width, _ = _mtext_extent("\\A0;30{\\H0.70x;±0.10}", 3.5)
        self.assertNotEqual([], self._warnings(round(width / 2, 1), 0.1))


class InkTests(unittest.TestCase):
    def test_no_edge_is_drawn_on_both_visible_and_hidden(self) -> None:
        """HIDDEN was written second, so it drew over every visible line.

        HLR returns an edge from each face that bounds it, so a silhouette edge
        comes back in both passes. One `seen` set per pass caught the repeats
        inside each pass and none across them: a 600 dpi crop of one view in
        colour was 34,842 grey pixels against 2,635 black -- the outline
        printing grey-dashed, the visible/hidden distinction gone. In mono it is
        black over black, which is why it went unnoticed.
        """
        from build123d import Box, Cylinder, Pos
        from cad.eng_drawing import Sheet, _render_sheet

        part = Box(60, 40, 20) - Cylinder(6, 40) - Pos(0, 0, 6) * Cylinder(9, 8)
        sheet = Sheet("A3", title="INK")
        sheet.three_views(part)
        doc = _render_sheet(sheet, index=1, count=1, label="ink")

        drawn: dict[str, set] = {"VISIBLE": set(), "HIDDEN": set()}
        for entity in doc.modelspace():
            layer = entity.dxf.layer
            if layer not in drawn:
                continue
            points = tuple((round(x, 6), round(y, 6)) for x, y in _points(entity))
            drawn[layer].add(min(points, points[::-1]))

        self.assertTrue(drawn["VISIBLE"] and drawn["HIDDEN"], "both passes drew something")
        self.assertEqual(set(), drawn["VISIBLE"] & drawn["HIDDEN"])

    def test_a_tangent_transition_is_not_drawn_as_a_hidden_edge(self) -> None:
        """A drawing has no tangent transition line, and one behind material
        marks nothing a shop can look at.

        build123d's `drawing_view` bundles OCCT's smooth edges into the hidden
        half along with sharp edges and silhouettes. A cylindrical face carries
        a SEAM where it closes on itself, the seam is smooth, and it lands in
        that bundle -- so wherever the seam happens to face the camera it printed
        as an extra dashed line the length of the feature. On this disc the
        right view drew two, the full width of the part, inside its real edges;
        on a bore the same line runs down the hole's own axis.

        Which view shows it is an accident of where the kernel put the seam, so
        every view is checked. Since build123d 0.14 `drawing_view` also drops a
        hidden edge lying under a visible one, and here the tangent line in
        front covers the one behind, so this disc alone no longer tells; the
        next test is the case nothing in front covers.
        """
        from build123d import Cylinder, GeomType, Pos, fillet
        from cad.eng_drawing import Sheet, _render_sheet

        radius, height, blend = 40.0, 10.0, 1.5
        blank = Pos(0, 0, height / 2) * Cylinder(radius, height)
        part = fillet(blank.edges().filter_by(GeomType.CIRCLE), blend)
        tangent = round(height / 2 - blend, 3)

        def spans(name: str) -> list:
            sheet = Sheet("A3", title="FLANGE")
            view = sheet.view(part, name, at=(200, 150))
            doc = _render_sheet(sheet, index=1, count=1, label="flange")
            found = []
            for entity in doc.modelspace():
                if entity.dxf.layer != "HIDDEN":
                    continue
                points = _points(entity)
                ys = {round(y - view.at[1], 2) for _x, y in points}
                xs = [x for x, _y in points]
                if len(ys) == 1 and max(xs) - min(xs) > radius:
                    found.append(ys.pop())
            return found

        for name in ("front", "right"):
            with self.subTest(view=name):
                drawn = spans(name)
                self.assertNotIn(tangent, drawn, f"{name}: a seam is drawn as a hidden edge")
                self.assertNotIn(-tangent, drawn, f"{name}: a seam is drawn as a hidden edge")

    def test_a_tangent_transition_behind_material_is_not_drawn(self) -> None:
        """A fillet on the underside, seen from above: where it runs into the
        bottom face is a tangent transition behind the part, and nothing visible
        lies over it. Plain `drawing_view` draws it as a hidden line the full
        depth of the part, which reads as a step under the plate that is not
        there."""
        from build123d import Axis, Box, fillet
        from cad.eng_drawing import Sheet, _render_sheet

        length, depth, height, blend = 60.0, 40.0, 10.0, 4.0
        blank = Box(length, depth, height)
        corner = blank.edges().filter_by(Axis.Y).sort_by(Axis.Z)[0:2].sort_by(Axis.X)[0]
        part = fillet(corner, blend)
        sheet = Sheet("A3", title="UNDERSIDE")
        top = sheet.view(part, "top", at=(200, 150))
        doc = _render_sheet(sheet, index=1, count=1, label="underside")

        # The bounding box is centred on `at`; the tangent runs along Y at x = blend
        # in from the filleted side.
        tangent = round((-length / 2 + blend) * sheet.scale, 2)
        hidden = [_points(e) for e in doc.modelspace().query("LINE LWPOLYLINE[layer=='HIDDEN']")]
        at_tangent = [p for p in hidden if {round(x - top.at[0], 2) for x, _y in p} == {tangent}]
        self.assertEqual(at_tangent, [], "the fillet's tangent transition is drawn as a hidden edge")

    def test_a_hidden_edge_lying_under_a_visible_one_is_not_drawn(self) -> None:
        """A pocket cut up from the underside, seen from the front: its front
        edge lies on the bottom outline, over a third of its length. Drawn, its
        dashes print over the solid line -- not the same line, so no exact match
        catches it -- and the outline reads broken there."""
        from build123d import Box, Pos
        from cad.eng_drawing import Sheet, _render_sheet

        part = Box(60, 40, 20) - Pos(0, 0, -5) * Box(20, 20, 10)
        sheet = Sheet("A3", title="POCKET")
        sheet.view(part, "front", at=(200, 150))
        doc = _render_sheet(sheet, index=1, count=1, label="pocket")

        visible = [_points(e) for e in doc.modelspace().query("LINE[layer=='VISIBLE']")]
        hidden = [_points(e) for e in doc.modelspace().query("LINE[layer=='HIDDEN']")]
        self.assertTrue(hidden, "the pocket's walls are hidden in the front view")

        def on(point, line) -> bool:
            (ax, ay), (bx, by) = line
            cross = (bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax)
            dot = (point[0] - ax) * (bx - ax) + (point[1] - ay) * (by - ay)
            return abs(cross) < 1e-6 and -1e-6 <= dot <= (bx - ax) ** 2 + (by - ay) ** 2 + 1e-6

        under = [h for h in hidden if any(on(h[0], v) and on(h[1], v) for v in visible)]
        self.assertEqual(under, [], "a hidden edge is drawn over a visible one")

    def test_a_hidden_edge_partly_under_a_visible_one_is_drawn_only_beyond_it(self) -> None:
        """Covered whole, a hidden edge is dropped; covered in part, it was drawn
        whole, its dashes over the solid line along the stretch they share.

        In the front view the void's top edge runs 10 mm under the notch's floor
        and 20 mm beyond it. From above, the bore under the boss is the boss's
        own circle, and a block covers the half of the boss's top to the right:
        the left half of the bore is under the boss's visible arc, the right half
        is hidden behind the block."""
        import math

        from build123d import Box, Cylinder, Pos
        from cad.eng_drawing import Sheet, _render_sheet

        notched = Box(60, 40, 20) - Pos(-15, -15, 5) * Box(30, 10, 10) - Pos(5, 0, -2.5) * Box(30, 10, 5)
        bossed = (Box(60, 60, 10) + Pos(0, 0, 15) * Cylinder(10, 20) + Pos(10, 0, 20) * Box(20, 40, 30)
                  - Pos(0, 0, -2.5) * Cylinder(10, 5))
        # What must still be drawn hidden, in sheet millimetres from the view's centre.
        beyond = {"front": [(x / 4, 0.0) for x in range(1, 80)],
                  "top": [(10 * math.cos(math.radians(a)), 10 * math.sin(math.radians(a))) for a in range(-85, 90, 5)]}
        for name, part in (("front", notched), ("top", bossed)):
            with self.subTest(view=name):
                sheet = Sheet("A3", title="PARTLY")
                view = sheet.view(part, name, at=(200, 150))
                doc = _render_sheet(sheet, index=1, count=1, label="partly")
                visible = [_ink(e) for e in doc.modelspace() if e.dxf.layer == "VISIBLE"]
                hidden = [_ink(e) for e in doc.modelspace() if e.dxf.layer == "HIDDEN"]
                for ink in hidden:
                    on = [any(_near(p, v) for v in visible) for p in ink]
                    shared = [(round(float(ink[i][0]), 3), round(float(ink[i][1]), 3))
                              for i in range(len(ink) - 1) if on[i] and on[i + 1]]
                    self.assertEqual([], shared[:3], "hidden ink is drawn over visible ink")
                for x, y in beyond[name]:
                    point = (view.at[0] + x, view.at[1] + y)
                    self.assertTrue(any(_near(point, h) for h in hidden), f"no hidden ink at {point}")

    def test_hidden_edges_of_every_kind_are_cut_where_a_visible_edge_covers_them(self) -> None:
        """Lines, circular arcs, a circle covered across its seam, elliptical arcs
        and a closed ellipse: what lies under the visible edge goes, the rest of
        the hidden edge stays, and nothing is added."""
        import math

        from build123d import Axis, Edge
        from cad.eng_drawing import _beyond

        def ellipse(start, end):
            return Edge.make_ellipse(10, 10 / math.sqrt(3), start_angle=start, end_angle=end).rotate(Axis.Z, 30)

        def arc(start, end):
            return Edge.make_circle(10, start_angle=start, end_angle=end)

        line = Edge.make_line
        cases = {
            "line, covered at one end": (line((190, 150), (220, 150)), [line((170, 150), (200, 150))]),
            "line, covered at both ends": (line((0, 0), (30, 0)), [line((-5, 0), (5, 0)), line((40, 0), (25, 0))]),
            "line, covered in the middle": (line((30, 0), (0, 0)), [line((10, 0), (20, 0))]),
            "arc": (arc(0, 180), [arc(120, 250)]),
            "circle": (Edge.make_circle(10), [arc(30, 100)]),
            "circle, across its seam": (Edge.make_circle(10), [arc(-30, 30)]),
            "elliptical arc": (ellipse(10, 200), [ellipse(150, 300)]),
            "ellipse": (ellipse(0, 360), [ellipse(150, 300), ellipse(-20, 40)]),
        }
        for name, (hidden, visible) in cases.items():
            with self.subTest(name):
                drawn = _beyond([hidden], visible)
                self.assertTrue(drawn)

                def on(point, edges) -> bool:
                    return any(edge.distance_to(point) < 1e-6 for edge in edges)

                for edge in drawn:
                    ink = [edge @ (i / 200) for i in range(201)]
                    self.assertTrue(all(on(p, [hidden]) for p in ink), "ink off the hidden edge")
                    covered = [on(p, visible) for p in ink]
                    self.assertFalse(any(a and b for a, b in zip(covered, covered[1:])),
                                     "a stretch under a visible edge is still drawn")
                for p in (hidden @ (i / 400) for i in range(401)):
                    if not on(p, visible):
                        self.assertTrue(on(p, drawn), f"hidden ink lost at {p}")

    def test_edges_are_drawn_as_lines_circles_and_ellipses(self) -> None:
        """The kernel returns a straight silhouette as a spline; drawn as one it
        was a 24-point polyline. Each edge is the entity it is: the walls of a
        hole a LINE, the hole from above a CIRCLE, and from the isometric view
        an ELLIPSE whose major radius is the hole's and whose minor is that
        times cos 54.7 degrees, the tilt of the top face to the line of sight."""
        import math

        from cad.eng_drawing import _render_sheet

        scope: dict = {}
        exec(_KINDS_SHEET, scope)
        sheet = scope["kinds"]()
        doc = _render_sheet(sheet, index=1, count=1, label="kinds")

        drawn = [e for e in doc.modelspace() if e.dxf.layer in ("VISIBLE", "HIDDEN")]
        self.assertEqual({e.dxftype() for e in drawn}, {"LINE", "CIRCLE", "ELLIPSE"})
        circles = [e for e in drawn if e.dxftype() == "CIRCLE"]
        self.assertEqual({round(e.dxf.radius, 6) for e in circles}, {round(6 * sheet.scale, 6)})
        ellipses = [e for e in drawn if e.dxftype() == "ELLIPSE"]
        self.assertTrue(ellipses, "the hole in the isometric view")
        for ellipse in ellipses:
            major = ellipse.dxf.major_axis
            self.assertAlmostEqual(math.hypot(major.x, major.y), 6 * sheet.scale, places=6)
            self.assertAlmostEqual(ellipse.dxf.ratio, 1 / math.sqrt(3), places=6)

    def test_each_ellipse_runs_along_its_projected_circle_from_end_to_end(self) -> None:
        """An ELLIPSE's radii say which ellipse; only its start and end
        parameters say which stretch of it, and which way round. Wrong there, an
        arc runs the other way round its ellipse, millimetres off the part.

        A plate with rounded corners and a boss, seen from the isometric corner,
        hidden lines drawn. Every circle of it is an ellipse on the sheet: the
        boss's top and the plate's top corners seen whole, the boss's foot and
        the plate's bottom corners seen where the wall below them faces the eye
        and hidden where it does not, split where the silhouette touches them,
        at 45 and -135 degrees round their centre from +X. Every point the sheet
        draws along each ELLIPSE is taken back, through the view's own
        projection of model points, to the circle it belongs to and the angle
        round it: it must lie on the circle, on the stretch of it its layer
        says, each stretch one entity from one end to the other. Some of these
        arcs run clockwise in the sheet's frame and some counter-clockwise.

        The front view beside it holds the boss's walls, which the kernel
        returns as splines: each is a LINE, as every edge on the sheet is the
        entity it is.
        """
        import numpy as np
        from build123d import Align, Axis, Box, Cylinder, Pos, fillet
        from cad.eng_drawing import Sheet, _Projection, _edges_bounds, _render_sheet

        align = (Align.CENTER, Align.CENTER, Align.MIN)
        length, width, foot, top, corner = 80.0, 50.0, 12.0, 18.0, 5.0
        boss, (bx, by) = 8.0, (-20.0, -10.0)
        plate = fillet(Box(length, width, foot, align=align).edges().filter_by(Axis.Z), corner)
        part = plate + Pos(bx, by, foot) * Cylinder(boss, top - foot, align=align)
        sheet = Sheet("A3", title="BOSS")
        view = sheet.view(part, "iso", at=(150, 160))
        sheet.view(part, "front", at=(320, 160))
        doc = _render_sheet(sheet, index=1, count=1, label="boss")
        drawn = [e for e in doc.modelspace() if e.dxf.layer in ("VISIBLE", "HIDDEN")]
        self.assertEqual(set(), {e.dxftype() for e in drawn} - {"LINE", "ARC", "CIRCLE", "ELLIPSE"})

        # The circles: (centre, radius, the degrees it spans, whether it is seen
        # whole). A circle at the bottom of a wall is seen where the wall's
        # outward normal, (cos a, sin a, 0), faces the eye at (1, -1, 1).
        circles = [((bx, by, top), boss, (0.0, 360.0), True), ((bx, by, foot), boss, (0.0, 360.0), False)]
        for sx, sy, start in ((1, 1, 0.0), (-1, 1, 90.0), (-1, -1, 180.0), (1, -1, 270.0)):
            centre = (sx * (length / 2 - corner), sy * (width / 2 - corner))
            circles += [((*centre, foot), corner, (start, start + 90.0), True),
                        ((*centre, 0.0), corner, (start, start + 90.0), False)]

        projection = _Projection(part, "iso")
        x0, x1, y0, y1 = _edges_bounds(list(projection.visible) + list(projection.hidden))

        def on_sheet(point):
            x, y = projection.point(point)
            return np.array([view.at[0] + (x - (x0 + x1) / 2) * sheet.scale,
                             view.at[1] + (y - (y0 + y1) / 2) * sheet.scale])

        def angles(points, circle):
            """Each sheet point's angle round the circle in degrees, unwrapped
            along the points, and how far off the circle it is in millimetres."""
            (cx, cy, cz), radius, _span, _whole = circle
            centre = on_sheet((cx, cy, cz))
            axes = np.column_stack([on_sheet((cx + radius, cy, cz)) - centre,
                                    on_sheet((cx, cy + radius, cz)) - centre])
            cos_sin = np.linalg.solve(axes, (np.asarray(points) - centre).T)
            return (np.degrees(np.unwrap(np.arctan2(cos_sin[1], cos_sin[0]))),
                    np.abs(np.hypot(*cos_sin) - 1) * radius)

        def seen(circle, degrees):
            return circle[3] or math.cos(math.radians(degrees)) - math.sin(math.radians(degrees)) > 0

        written: dict[tuple[int, str], list] = {}
        for entity in doc.modelspace().query("ELLIPSE"):
            tool = entity.construction_tool()
            points = [(v.x, v.y) for v in tool.vertices(tool.start_param + tool.param_span * k / 360
                                                        for k in range(361))]
            index = min(range(len(circles)), key=lambda i: angles(points, circles[i])[1].max())
            theta, off = angles(points, circles[index])
            self.assertLess(off.max(), 1e-6, f"{entity.dxf.layer} ELLIPSE off the circle {circles[index]}")
            written.setdefault((index, entity.dxf.layer), []).append(theta)

        for index, circle in enumerate(circles):
            low, high = circle[2]
            splits = {low % 360, high % 360} | ({45.0, 225.0} if not circle[3] else set())
            for layer in ("VISIBLE", "HIDDEN"):
                expected = [d for d in np.arange(low + 0.5, high, 1.0) if seen(circle, d) == (layer == "VISIBLE")]
                arcs = written.get((index, layer), [])
                with self.subTest(circle=circle[:2], layer=layer):
                    # One entity for the stretch, as long as the stretch.
                    self.assertEqual(len(arcs), 1 if expected else 0)
                    if not arcs:
                        continue
                    [theta] = arcs
                    self.assertAlmostEqual(abs(theta[-1] - theta[0]), len(expected), places=4)
                    if high - low < 360 or not circle[3]:  # a circle seen whole has no ends
                        for end in (theta[0], theta[-1]):
                            self.assertTrue(any(abs((end - split + 180) % 360 - 180) < 1e-4 for split in splits),
                                            f"an end at {end:.4f} degrees, not at one of {sorted(splits)}")
                    # Every point between the ends on its own stretch: an arc swept
                    # the wrong way round leaves it.
                    inside = [((d - low) % 360 <= high - low + 1e-6) and seen(circle, d) == (layer == "VISIBLE")
                              for d in theta[1:-1]]
                    self.assertTrue(all(inside), f"the {layer} arc runs off its stretch of {circle[:2]}")

    def test_real_hidden_edges_and_silhouettes_survive(self) -> None:
        """Dropping tangents must not drop a bore's walls or a sharp edge."""
        from build123d import Box, Cylinder, Pos
        from cad.eng_drawing import Sheet, _render_sheet

        part = Box(60, 40, 20) - Cylinder(6, 40) - Pos(0, 0, 6) * Cylinder(9, 8)
        sheet = Sheet("A3", title="BORES")
        front = sheet.view(part, "front", at=(200, 150))
        doc = _render_sheet(sheet, index=1, count=1, label="bores")

        walls = set()
        for entity in doc.modelspace().query("LINE[layer=='HIDDEN']"):
            a, b = entity.dxf.start, entity.dxf.end
            if abs(a.x - b.x) < 1e-6:
                walls.add(round(a.x - front.at[0], 2))
        # Both bores, both walls each: the silhouettes a hole is read from.
        for x in (-9.0, -6.0, 6.0, 9.0):
            self.assertIn(x, walls, f"the bore wall at {x} is missing: {sorted(walls)}")

    def test_the_layer_weights_reach_the_pdf(self) -> None:
        """The backend clamps every width to 72/dpi unless given a floor.

        The sample PDF carried one non-zero width operator: 0.72, 180 times.
        Thick against thin is most of what makes a print readable at a glance.
        """
        import re
        import zlib

        from cad.eng_drawing import Sheet, eng_drawing

        with temporary_directory(prefix="tmp-cad-eng-drawing-") as tmp:
            target = Path(tmp) / "weights.pdf"

            @eng_drawing(out=str(target))
            def weights():
                sheet = Sheet("A3", title="WEIGHTS")
                top, _f, _r = sheet.three_views(_part())
                top.overall()
                return sheet

            weights()
            raw = target.read_bytes()

        widths = set()
        for match in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
            data = match.group(1)
            try:
                data = zlib.decompress(data)
            except zlib.error:
                continue
            widths.update(float(w.group(1)) for w in re.finditer(rb"([\d.]+) w\b", data))
        widths.discard(0.0)

        self.assertGreaterEqual(len(widths), 4, f"one width per layer, not one for all: {sorted(widths)}")
        self.assertIn(0.5, widths, "VISIBLE, the heavy outline")
        self.assertIn(0.18, widths, "CENTER and DIM, the thin ones")
        self.assertNotEqual({0.72}, widths, "0.72 is 72/dpi, the clamp")

    def test_a_counterbore_gets_one_centre_mark(self) -> None:
        """Two crosses drawn over each other fill the CENTER gaps in.

        The centre line then prints solid, which is the one thing its dashes are
        there to say it is not.
        """
        from build123d import Box, Cylinder, Pos
        from cad.eng_drawing import Sheet, _render_sheet

        part = Box(60, 40, 20) - Cylinder(4, 40) - Pos(0, 0, 6) * Cylinder(8, 8)
        sheet = Sheet("A3", title="CBORE")
        sheet.view(part, "top", at=(150, 150))
        doc = _render_sheet(sheet, index=1, count=1, label="cbore")

        marks = [e for e in doc.modelspace().query("LINE") if e.dxf.layer == "CENTER"]
        self.assertEqual(2, len(marks), "one horizontal and one vertical arm, not two of each")

    def test_the_drawing_uses_only_build123d_s_public_names(self) -> None:
        """A private name of build123d can be renamed or changed by any patch
        release, and the pin allows every 0.14.x. Imported inside a function, a
        rename passes every import and fails the first drawing a person makes."""
        import ast

        import cad.eng_drawing

        tree = ast.parse(Path(cad.eng_drawing.__file__).read_text(encoding="utf-8"))
        private = sorted(f"{node.module}.{alias.name}" for node in ast.walk(tree)
                         if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "build123d"
                         for alias in node.names if alias.name.startswith("_"))
        self.assertEqual([], private)


class ScaleSuggestionTests(unittest.TestCase):
    def test_the_scale_the_refusal_names_actually_fits(self) -> None:
        """Dividing the overflow out treats the whole sheet as if it scaled.

        The 47 mm between views and the 27 mm of annotation reach do not, so the
        ratio overstated what a smaller scale buys: three of four ordinary sizes
        needed two refusals, each naming another scale that did not fit either.
        """
        import re

        from build123d import Box
        from cad.eng_drawing import Sheet, _render_sheet

        def attempt(dims, scale, iso):
            sheet = Sheet("A3", title="BIG", scale=scale)
            sheet.three_views(Box(*dims), iso=iso)
            try:
                _render_sheet(sheet, index=1, count=1, label="big")
            except ValueError as exc:
                return str(exc)
            return None

        for dims in ((450, 270, 112), (600, 400, 200), (320, 260, 90)):
            for iso in (False, True):
                with self.subTest(dims=dims, iso=iso):
                    message = attempt(dims, 1.0, iso)
                    self.assertIsNotNone(message, "this part does not fit at 1:1")
                    named = re.search(r"Sheet\(scale=([0-9.eE+-]+)\)", message)
                    self.assertIsNotNone(named, message)
                    self.assertIsNone(attempt(dims, float(named.group(1)), iso),
                                      f"{message}\n...and the scale it named did not fit either")

    def test_a_part_no_standard_scale_fits_says_so(self) -> None:
        from build123d import Box
        from cad.eng_drawing import Sheet, _render_sheet

        sheet = Sheet("A4", title="ENORMOUS")
        sheet.three_views(Box(4_000_000, 3_000_000, 1_000_000))
        with self.assertRaisesRegex(ValueError, "No standard scale"):
            _render_sheet(sheet, index=1, count=1, label="enormous")

    def test_the_isometric_label_states_the_scale_it_drew_at(self) -> None:
        """It stated its RATIO to the sheet, not the scale it drew at.

        On a 2:1 sheet an isometric that fitted itself to 1.96 is very nearly
        full size, and the label read "ISOMETRIC (1:1.02)" -- a reduction from
        full size that never happened. A view's scale is the shop's number.
        """
        from build123d import Box
        from cad.eng_drawing import Sheet

        sheet = Sheet("A3", title="ISO", scale=2.0)
        iso = sheet.three_views(Box(90, 60, 40), iso=True)[3]
        self.assertIsNotNone(iso.scale)
        self.assertGreater(iso.scale, 1.0, "drawn larger than full size")
        self.assertTrue(iso.label.endswith(":1"), f"{iso.label} reads as a reduction")

        full = Sheet("A3", title="ISO", scale=2.0).three_views(Box(30, 20, 10), iso=True)[3]
        self.assertIsNone(full.scale, "it fitted at the sheet's own scale")
        self.assertEqual("ISOMETRIC", full.label)


class MoreVocabularyTests(unittest.TestCase):
    """The holes left in the class the vocabulary checks closed."""

    def setUp(self) -> None:
        from cad.eng_drawing import Sheet

        self.view = Sheet("A4").view(_part(), "top", at=(100, 100))

    def test_a_bare_string_of_notes_is_refused(self) -> None:
        """notes="BREAK EDGES" printed eleven notes reading B, R, E, A, K...

        A str is a Sequence[str] of its own characters, and the wrong spelling
        cannot be told from the right one after the fact.
        """
        from cad.eng_drawing import Sheet

        with self.assertRaisesRegex(TypeError, "notes"):
            Sheet("A4", notes="BREAK EDGES")
        with self.assertRaisesRegex(TypeError, "revisions"):
            Sheet("A4", revisions="A")
        Sheet("A4", notes=["BREAK EDGES"])  # the right spelling still works

    def test_a_note_wider_than_the_sheet_is_refused(self) -> None:
        from cad.eng_drawing import Sheet

        with self.assertRaisesRegex(ValueError, "wider than"):
            Sheet("A4", notes=["BREAK ALL SHARP EDGES AND REMOVE BURRS " * 4])

    def test_an_ordinary_shop_note_is_accepted(self) -> None:
        """The inverse of the guard above, and the case it used to refuse.

        The guard measured `8. {note}` at `text_height` while the sheet drew
        `NOTES:  1. {note}` at 2.5 mm against the full width of the paper, so
        it refused a 44-character note with 130 mm of room to spare.
        """
        from cad.eng_drawing import Sheet

        for note in (
            "BREAK ALL SHARP EDGES 0.3 MAX AND DEBURR THOROUGHLY",
            "REMOVE ALL BURRS AND SHARP EDGES BEFORE FINISHING",
            "ANODISE CLEAR PER MIL-A-8625 TYPE II CLASS 1",
        ):
            with self.subTest(note=note):
                Sheet("A4", notes=[note])

    def test_the_general_tolerance_is_measured_as_it_is_spelled_out(self) -> None:
        """It reaches the paper as a whole sentence, so that is what is measured."""
        from cad.eng_drawing import Sheet

        sheet = Sheet("A4", general_tolerance="ISO 2768-m")
        self.assertEqual(
            sheet.drawn_notes()[0],
            "TOLERANCES PER ISO 2768-m UNLESS OTHERWISE SPECIFIED.",
        )
        with self.assertRaisesRegex(ValueError, "wider than"):
            Sheet("A4", general_tolerance="ISO 2768-m AND " + "ASME Y14.5 " * 12)

    def test_every_accepted_note_fits_between_the_frame_edges(self) -> None:
        """The guard and the ink agree: what it passes, the paper holds."""
        from cad.eng_drawing import _MARGIN, _NOTE_HEIGHT, Sheet, _text_width

        sheet = Sheet(
            "A4",
            general_tolerance="ISO 2768-fH AND ASME Y14.5-2018 WHERE APPLICABLE",
            notes=["BREAK ALL SHARP EDGES 0.3 MAX AND DEBURR THOROUGHLY"],
        )
        room = sheet.width - 2 * _MARGIN
        for line in sheet.note_lines():
            self.assertLessEqual(_text_width(line, _NOTE_HEIGHT), room)

    def test_notes_given_as_a_generator_still_reach_the_sheet(self) -> None:
        """They are read twice, by the guard and by the draw."""
        from cad.eng_drawing import Sheet

        sheet = Sheet("A4", notes=iter(["FIRST NOTE", "SECOND NOTE"]))
        self.assertEqual(sheet.drawn_notes(), ["FIRST NOTE", "SECOND NOTE"])
        self.assertEqual(len(sheet.note_lines()), 2)

    def test_angle_checks_its_arguments_like_every_other_verb(self) -> None:
        """It was the one verb whose arguments went unread."""
        with self.assertRaisesRegex(ValueError, "collinear"):
            self.view.angle((0, 0, 0), (1, 0, 0), (2, 0, 0))
        with self.assertRaisesRegex(ValueError, "collinear"):
            self.view.angle((0, 0, 0), (1, 0, 0), (-3, 0, 0))
        with self.assertRaisesRegex(ValueError, "non-zero length"):
            self.view.angle((0, 0, 0), (0, 0, 0), (1, 0, 0))
        with self.assertRaises(ValueError):
            self.view.angle((0, 0, 0), (1, 0, 0), (0, 1, 0), offset=float("nan"))
        with self.assertRaises(ValueError):
            self.view.angle((0, 0, 0), (1, 0, 0), (0, 1, 0), offset=0)
        self.view.angle((0, 0, 0), (1, 0, 0), (0, 1, 0))  # a real angle still works

    def test_a_note_offset_that_is_not_a_pair_is_refused(self) -> None:
        with self.assertRaises(TypeError):
            self.view.note("HI", (0, 0, 0), offset="over there")
        with self.assertRaises(ValueError):
            self.view.note("HI", (0, 0, 0), offset=(float("inf"), 10))

    def test_a_non_finite_view_position_is_refused(self) -> None:
        """It compared False against every frame edge, so the off-frame guard
        passed it and the sheet rendered blank at exit 0."""
        from cad.eng_drawing import Sheet

        with self.assertRaisesRegex(ValueError, "finite"):
            Sheet("A4").view(_part(), "top", at=(float("nan"), 100))
        with self.assertRaises(TypeError):
            Sheet("A4").view(_part(), "top", at="middle")


class OverallRowTests(unittest.TestCase):
    def test_overall_clears_an_explicitly_placed_dimension(self) -> None:
        """Counting only the UNPLACED dimensions put them on the same row.

        overall() is the outermost row on its side, and an offset= the author
        wrote occupies a row just as surely as one the sheet handed out.
        """
        from build123d import Box
        from cad.eng_drawing import Sheet, _render_sheet

        sheet = Sheet("A3", title="ROWS")
        top, _front, _right = sheet.three_views(Box(60, 40, 10))
        top.dim((-30, 20, 0), (0, 20, 0), offset=24.0)   # the author places this one
        top.dim((0, 20, 0), (30, 20, 0))                 # and lets the sheet place this one
        top.overall()
        doc = _render_sheet(sheet, index=1, count=1, label="rows")

        # Every horizontal dimension line above the top view, by the height it
        # was drawn at. Three dimensions, three rows: the overall pair is the
        # outermost, and no two share.
        rows = [round(d.dxf.defpoint.y, 2) for d in doc.modelspace().query("DIMENSION")
                if d.dxf.defpoint.y > top.at[1] and abs(d.dxf.angle) < 1e-6]
        self.assertGreaterEqual(len(rows), 3)
        self.assertEqual(len(rows), len(set(rows)), f"two dimension lines share a row: {sorted(rows)}")
        self.assertGreater(max(rows) - sorted(rows)[-2], 1.0,
                           "overall() is outermost, and clear of the row below it")


def _points(entity):
    kind = entity.dxftype()
    if kind == "LINE":
        return [(entity.dxf.start.x, entity.dxf.start.y), (entity.dxf.end.x, entity.dxf.end.y)]
    if kind == "CIRCLE":
        return [(entity.dxf.center.x, entity.dxf.center.y), (entity.dxf.radius, entity.dxf.radius)]
    if kind == "ARC":
        return [(entity.dxf.center.x, entity.dxf.center.y), (entity.dxf.radius, entity.dxf.radius),
                (entity.dxf.start_angle, entity.dxf.end_angle)]
    return list(entity.get_points("xy"))


def _ink(entity, spacing: float = 0.1):
    """Points along what an entity draws, on the curve itself and at most
    ``spacing`` apart, the chords between them within a tenth of a micrometre
    of it. (A path of the entity would be a Bezier approximation, which strays
    from an arc by micrometres.)"""
    import numpy as np

    if entity.dxftype() == "LINE":
        vertices = [entity.dxf.start, entity.dxf.end]
    else:
        vertices = list(entity.flattening(1e-4))
    points = np.array([(v.x, v.y) for v in vertices])
    dense = [points[:1]]
    for a, b in zip(points, points[1:]):
        steps = max(1, int(math.ceil(math.hypot(*(b - a)) / spacing)))
        dense.append(a + (b - a) * (np.arange(1, steps + 1)[:, None] / steps))
    return np.concatenate(dense)


def _near(point, ink, tolerance: float = 1e-3) -> bool:
    """Whether ``point`` lies on the polyline ``ink`` (an array of points)."""
    import numpy as np

    a, b = ink[:-1], ink[1:]
    if not len(a):
        return bool(np.hypot(*(ink[0] - point)) <= tolerance)
    d = b - a
    length = np.maximum((d * d).sum(axis=1), 1e-300)
    t = np.clip(((point - a) * d).sum(axis=1) / length, 0.0, 1.0)
    return bool((np.hypot(*(a + t[:, None] * d - point).T) <= tolerance).any())


if __name__ == "__main__":
    unittest.main()
