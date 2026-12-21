"""One page of a PDF as pdfminer.six interprets it: every painted path and every character, in page millimetres.

pdfminer's interpreter walks the page's content streams and the forms they nest, keeping the transformation
matrix, the line width and the text state (``Interpreter``: the width as the PDF states it); this device is told of each painted path and each character and keeps
them as they are (``_geometry.Path``, ``_geometry.Char``): a path's own segments, its Beziers still Beziers, and a
character's own matrix, so text set at any angle is read. The origin is the page's bottom left corner as it is
shown (its rotation applied), y up.
"""

from __future__ import annotations

import math
from pathlib import Path as FilePath
from typing import Any

from pdfminer.casting import safe_float
from pdfminer.pdfdevice import PDFTextDevice
from pdfminer.pdfdocument import PDFDocument, PDFPasswordIncorrect
from pdfminer.pdffont import PDFUnicodeNotDefined
from pdfminer.pdfinterp import PDFGraphicState, PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser, PDFSyntaxError
from pdfminer.pdftypes import resolve1
from pdfminer.psexceptions import PSException
from pdfminer.psparser import literal_name
from pdfminer.utils import apply_matrix_pt

from cad._internal.refused import ArgumentRefused
from cad.pdfminer._geometry import Char, Path

__all__ = ["Interpreter", "Page", "read_page"]

MM_PER_POINT = 25.4 / 72


class Interpreter(PDFPageInterpreter):
    """pdfminer's interpreter, with a stroke's width kept as the PDF states it, so the device can scale it by the
    matrix a path is painted under. pdfminer scales a width by the matrix its ``w`` was read under, which is
    another where a ``cm`` or a form comes between; it starts a page at width 0 where a PDF starts at 1; it starts
    a form from that default where a form starts from the state it is invoked in; and it leaves a graphics state
    dictionary (``gs``) unread, which may set the width and the dashes. And it leaves the device at a form's
    matrix after the form: what the page paints next is the page's again."""

    inherited: PDFGraphicState | None = None

    def init_state(self, ctm: Any) -> None:
        super().init_state(ctm)
        if self.inherited is not None:
            self.graphicstate = self.inherited.copy()
        else:
            self.graphicstate.linewidth = 1.0

    def subinterp(self) -> PDFPageInterpreter:
        nested = super().subinterp()
        nested.inherited = self.graphicstate  # type: ignore[attr-defined]
        return nested

    def do_Do(self, xobjid_arg: Any) -> None:
        super().do_Do(xobjid_arg)
        self.device.set_ctm(self.ctm)

    def do_w(self, linewidth: Any) -> None:
        width = safe_float(linewidth)
        if width is not None:
            self.graphicstate.linewidth = width

    def do_gs(self, name: Any) -> None:
        states = resolve1((self.resources or {}).get("ExtGState"))
        state = resolve1(states.get(literal_name(name))) if isinstance(states, dict) else None
        if not isinstance(state, dict):
            return
        width = safe_float(resolve1(state.get("LW")))
        if width is not None:
            self.graphicstate.linewidth = width
        dash = resolve1(state.get("D"))
        if isinstance(dash, list) and len(dash) == 2:
            self.graphicstate.dash = (resolve1(dash[0]), resolve1(dash[1]))


class Page(PDFTextDevice):
    """What one page paints, gathered as pdfminer interprets it."""

    def __init__(self, resources: PDFResourceManager, unit: float) -> None:
        super().__init__(resources)
        self.unit = unit  # mm to a unit of the page's space
        self.size = (0.0, 0.0)
        self.paths: list[Path] = []
        self.chars: list[Char] = []
        self.images = 0
        self.unmapped = 0  # characters whose font names no Unicode for them
        self.vertical = 0  # characters of a font written top to bottom, which are not read

    def _mm(self, x: Any, y: Any) -> tuple[float, float]:
        px, py = apply_matrix_pt(self.ctm, (float(x), float(y)))
        return (px * self.unit, py * self.unit)

    def begin_page(self, page: PDFPage, ctm: Any) -> None:
        x0, y0, x1, y1 = page.mediabox
        corners = [apply_matrix_pt(ctm, corner) for corner in ((x0, y0), (x1, y1))]
        self.size = (abs(corners[1][0] - corners[0][0]) * self.unit, abs(corners[1][1] - corners[0][1]) * self.unit)

    def render_image(self, name: str, stream: Any) -> None:
        self.images += 1

    def paint_path(self, gstate: Any, stroke: bool, fill: bool, evenodd: bool, path: Any) -> None:
        a, b, c, d, _e, _f = self.ctm
        width = float(gstate.linewidth or 0.0) * math.sqrt(abs(a * d - b * c)) * self.unit
        dash = gstate.dash[0] if gstate.dash else None
        dashed = isinstance(dash, list) and any((safe_float(length) or 0.0) > 0 for length in dash)
        start: tuple[float, float] | None = None
        at: tuple[float, float] | None = None
        segments: list[tuple[Any, ...]] = []
        closed = False

        def flush() -> None:
            if start is not None and segments:
                self.paths.append(Path(start, tuple(segments), closed, width, dashed, stroke, fill))

        for operation in path:
            name = operation[0]
            try:
                numbers = [float(value) for value in operation[1:]]
            except (TypeError, ValueError):
                continue  # an operand that is no number: pdfminer has said so, and the segment draws nothing
            if name == "m" and len(numbers) == 2:
                flush()
                start = at = self._mm(*numbers)
                segments, closed = [], False
            elif start is None or at is None:
                continue
            elif name == "l" and len(numbers) == 2:
                at = self._mm(*numbers)
                segments.append(("l", at))
            elif name == "c" and len(numbers) == 6:
                one, other, at = self._mm(*numbers[0:2]), self._mm(*numbers[2:4]), self._mm(*numbers[4:6])
                segments.append(("c", one, other, at))
            elif name == "v" and len(numbers) == 4:  # the first control point is the current point
                one, other, at = at, self._mm(*numbers[0:2]), self._mm(*numbers[2:4])
                segments.append(("c", one, other, at))
            elif name == "y" and len(numbers) == 4:  # the second control point is the end point
                one, at = self._mm(*numbers[0:2]), self._mm(*numbers[2:4])
                segments.append(("c", one, at, at))
            elif name == "h":
                closed = True
                flush()
                at, segments, closed = start, [], False
        flush()

    def render_char(self, matrix: Any, font: Any, fontsize: float, scaling: float, rise: float, cid: int,
                    ncs: Any, graphicstate: Any) -> float:
        advance = font.char_width(cid) * fontsize * scaling
        if font.is_vertical():
            self.vertical += 1
            return advance
        try:
            text = font.to_unichr(cid)
        except PDFUnicodeNotDefined:
            self.unmapped += 1
            text = f"(cid:{cid})"
        a, b, c, d, e, f = matrix
        along, up = math.hypot(a, b), math.hypot(c, d)
        if along > 0 and up > 0 and isinstance(text, str):
            self.chars.append(Char(text, (e * self.unit, f * self.unit), (a / along, b / along),
                                   abs(fontsize) * up * self.unit, abs(advance) * along * self.unit))
        return advance


def read_page(path: FilePath, number: int) -> tuple[Page, int]:
    """Page ``number`` (from 1) of the PDF at ``path`` as its ``Page``, and how many pages the PDF has."""
    try:
        with open(path, "rb") as file:
            document = PDFDocument(PDFParser(file), password="")
            pages = list(PDFPage.create_pages(document))
            if not 1 <= number <= len(pages):
                raise ArgumentRefused(f"--page {number}: {path.name} has {len(pages)} page"
                                      f"{'' if len(pages) == 1 else 's'}")
            page = pages[number - 1]
            try:
                user_unit = float(resolve1(page.attrs.get("UserUnit", 1.0)))
            except (TypeError, ValueError):
                user_unit = 1.0
            resources = PDFResourceManager()
            device = Page(resources, MM_PER_POINT * user_unit)
            Interpreter(resources, device).process_page(page)
            return device, len(pages)
    except PDFPasswordIncorrect:
        raise ArgumentRefused(f"{path.name} is encrypted with a password: save a copy without one") from None
    except (PDFSyntaxError, PSException) as error:
        raise ArgumentRefused(f"{path.name} is not a PDF pdfminer can read: {error}") from None
