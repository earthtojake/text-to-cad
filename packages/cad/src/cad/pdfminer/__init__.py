"""``cad.pdfminer``: the pdfminer integration -- an engineering drawing's PDF read back as what it says.

A drawing arrives as a PDF, from NX, SolidWorks, Creo, AutoCAD or ``@eng_drawing``. pdfminer.six parses the file
and interprets a page: it hands over every painted path and every character. What is missing without us, and all
this integration adds, is what those say as a drawing:

- ``read(path, page=...)`` reads one page: ``cad pdfminer read``. Its **lines**, its **circles** and **arcs**,
  fitted back from the Beziers a PDF draws them as, or from the chords a program that flattens its curves
  draws, each with the fit's residual; the **curves** no circle fits,
  as their control points; each with its stroke width, since a drawing's line weight says what a line is
  (visible, hidden, thin), and the **weights** in use counted; a dashed line drawn as its dashes, each a path
  of its own, is one line again, and so is an edge drawn in pieces. Its **texts**, from the text layer, each where it
  is set, at any angle. Its **dims**: the texts that read as a value, each with the two points it measures
  between where two arrowheads bracket it, and the dimension lines no value names, each with what it measures
  and its value null. And **warnings** naming what the page does not hold: no text layer
  (its values are outlines, and need OCR), or no vectors at all (a scan).

Everything is in millimetres on the page, origin at its bottom left corner, y up, angles counter-clockwise in
degrees. Nothing is guessed: no view is found, no scale assumed, no text recognised from its outlines, and no
part is rebuilt -- a dimension's ``value`` over its ``measured`` length is the scale a reader works out.

pdfminer.six is imported when ``read`` runs: ``import cad.pdfminer`` imports nothing of it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = ["Read", "read"]


@dataclass(frozen=True)
class Read:
    """One page of a drawing, read: the file, the page and how many the file has, the page's size, and what it
    says (``cad.pdfminer``): every length in mm on the page, origin bottom left, y up.

    - ``lines``: ``start``, ``end``, ``width`` (the stroke's), ``dashed``: the PDF strokes it with a dash
      pattern, or it was joined from the ``dashes`` it says, three or more of one width drawn one after the
      other along one line, with short gaps and nothing else ending at them. Fragments that touch end to end
      on one line are one line; the chords of a curve no circle fits are each a line.
    - ``circles``: ``center``, ``diameter``, ``residual`` (the farthest a point of its Beziers, or a corner of
      the polyline it is drawn as, lies from the fitted circle), ``width``, ``dashed``.
    - ``arcs``: ``center``, ``radius``, ``start_angle`` and ``end_angle`` (counter-clockwise from start to end),
      ``residual``, ``width``, ``dashed``.
    - ``curves``: ``points``, a cubic Bezier's four control points no circle fits, ``width``, ``dashed``.
    - ``texts``: ``text``, ``at`` (where its baseline starts), ``height`` (its font size), ``width`` (its
      length along the baseline), ``rotation``.
    - ``dims``: ``text``, ``value``, ``kind`` (linear, diameter, radius, angle or thread), ``count`` where it
      says one (``4x``), ``at``, and ``between`` with ``measured`` -- the two arrowhead tips it sits between and
      their distance -- or null where no two arrowheads bracket it alone. Two arrowheads that point apart at the
      ends of one stroked line, and that no value names, are one too: ``between`` and ``measured`` said,
      ``text``, ``value``, ``kind`` and ``at`` null (on a page with no text layer, every one is).
    - ``weights``: each stroke ``width`` in use and the ``count`` of what is drawn in it, most first.
    - ``fills``: how many closed shapes are filled; ``images``: how many pictures the page places. Both count
      the whole page, whatever the region.
    - ``warnings``: what the page does not hold, in words: on a page with no text layer, how many dimensions
      two arrowheads measure, or that none is.
    """

    path: Path
    page: int
    pages: int
    width: float
    height: float
    lines: tuple[dict[str, Any], ...]
    circles: tuple[dict[str, Any], ...]
    arcs: tuple[dict[str, Any], ...]
    curves: tuple[dict[str, Any], ...]
    texts: tuple[dict[str, Any], ...]
    dims: tuple[dict[str, Any], ...]
    weights: tuple[dict[str, Any], ...]
    fills: int
    images: int
    warnings: tuple[str, ...]

    def human_lines(self) -> list[str]:
        paired = sum(1 for dim in self.dims if dim["between"])
        weights = ", ".join(f"{weight['width']:g} mm x{weight['count']}" for weight in self.weights)
        return [f"{self.path}: page {self.page} of {self.pages}, {self.width:g} x {self.height:g} mm",
                f"  lines {len(self.lines)} · circles {len(self.circles)} · arcs {len(self.arcs)} · "
                f"curves {len(self.curves)} · fills {self.fills} · images {self.images}",
                f"  texts {len(self.texts)} · dims {len(self.dims)} ({paired} between two arrowheads)",
                *([f"  weights {weights}"] if weights else []),
                "  --json gives every one of them"]

    def warning_lines(self) -> list[str]:
        return [f"warning: {warning}" for warning in self.warnings]


def _region(region: str) -> tuple[float, float, float, float] | None:
    from cad._internal.refused import ArgumentRefused

    if not region.strip():
        return None
    try:
        x0, y0, x1, y1 = (float(part) for part in region.split(","))
    except ValueError:
        raise ArgumentRefused(f"--region {region!r}: give X0,Y0,X1,Y1 in mm on the page, origin bottom left") from None
    if not (x0 < x1 and y0 < y1):
        raise ArgumentRefused(f"--region {region!r}: X0 must be less than X1 and Y0 less than Y1")
    return (x0, y0, x1, y1)


def read(path: Path, *, page: int = 1, region: str = "") -> Read:
    """Read one page of a drawing's PDF: its geometry from the vectors, its values from the text layer.

    A circle is fitted back from the Beziers or the chords the PDF draws it as, and says the fit's residual. An
    edge drawn in pieces is one line. Each line, circle
    and arc says its stroke width, which tells a visible edge from a hidden or a thin line. A text that reads as
    a value is a dimension, with the two points it measures between where two arrowheads bracket it; a dimension
    line no value names is one with its value null. A line drawn as its dashes is one dashed line. Lengths are
    mm on the page, origin bottom left, y up; nothing is scaled to the part, and no view is guessed. A page with
    no text layer, or with pictures and no vectors, is said in a warning: nothing is recognised from outlines or
    pixels.

    path: the drawing, a .pdf file.
    page: the page to read, from 1.
    region: only what lies inside X0,Y0,X1,Y1, mm on the page (a view's box): a text by where it starts.
    """
    from cad._internal.refused import ArgumentRefused
    from cad.pdfminer import _geometry, _page

    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise ArgumentRefused(f"no such file: {path}")
    box = _region(region)
    if page < 1:
        raise ArgumentRefused(f"--page {page}: pages are counted from 1")
    held, pages = _page.read_page(source, page)
    said = _geometry.describe(held.paths, held.chars, box)
    warnings: list[str] = []
    if held.paths and not held.chars:
        outlines = (f": its {said['fills']} filled paths may be its text as outlines, and its dimensions need OCR"
                    if said["fills"] else "")
        measured = len(said["dims"])
        spans = (f"; dims holds the {measured} that two arrowheads measure, {'each ' if measured > 1 else ''}with "
                 "no value" if measured else
                 "; no dimension is measured: no two arrowheads point apart at the ends of one stroked line")
        warnings.append(f"this page has no text layer{outlines}{spans}")
    if not held.paths and held.images:
        read = "only its text layer is read" if held.chars else "nothing of it is read"
        warnings.append(f"this page holds {held.images} picture{'' if held.images == 1 else 's'} and no vector "
                        f"geometry: it is a scan, and {read}")
    elif not held.paths and not held.chars:
        warnings.append("this page draws nothing")
    if held.unmapped:
        warnings.append(f"{held.unmapped} characters have no Unicode in their font and read as (cid:N)")
    if held.vertical:
        warnings.append(f"{held.vertical} characters are set top to bottom and are not read")
    return Read(source, page, pages, round(held.size[0], _geometry.DECIMALS), round(held.size[1], _geometry.DECIMALS),
                tuple(said["lines"]), tuple(said["circles"]), tuple(said["arcs"]), tuple(said["curves"]),
                tuple(said["texts"]), tuple(said["dims"]), tuple(said["weights"]), said["fills"], held.images,
                tuple(warnings))
