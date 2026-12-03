"""What the DXF engine writes is what the Viewer and the CLI can draw.

Two halves of one product: the engine's DXF export (``cad._engine.export.dxf``)
writes drawings through build123d's ``ExportDXF``, and the view core (libcad's
``cad_open_dxf`` and ``cad_drawing``, the module's drawing the native library's byte for byte)
is what the Viewer's DXF pane draws them by, in the page, from the file's bytes. An entity
the engine emits and the drawing does not carry simply vanishes from the picture: a
hole that is cut but not shown, which is the worst kind of silence in a cut file.

The engine's set is not restated here as a constant; it is MEASURED, by building
a drawing that exercises every converter ``ExportDXF`` has (line, circle, arc,
ellipse, spline) and reading back what came out. So an upstream change that
starts emitting something new fails this test rather than the user's part.

This once compared that set against a JavaScript DXF parser's entity dispatch, then
held it to the server's ezdxf flattening; flattening is the view core's now, so the
question is answered where it is decided: every layer the drawing declares must reach
the drawing with primitives on it, and nothing it emits is left undrawn (``skipped``).
"""

from __future__ import annotations

import collections
import json
import tempfile
import unittest
from pathlib import Path

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

# One layer per converter family, so a layer missing from the payload names the
# geometry that vanished rather than "something".
EXPECTED_LAYERS = ("CUT", "CUT_HOLES", "ENGRAVE")


def _emitted_document():
    import build123d as bd

    from cad._engine.export.dxf import _emit

    with bd.BuildSketch() as blank:
        bd.Rectangle(60, 40)
    # Side by side, not one cut out of the other: subtracting an ellipse from a
    # circle splits the circle into arcs and the rig stops covering CIRCLE.
    holes = [bd.Circle(6).face(), (bd.Pos(20, 0) * bd.Ellipse(8, 4).face())]
    with bd.BuildSketch() as mark:
        bd.Text("R", font_size=8)                             # SPLINE (glyph outlines)
    drawing = [
        # A kerf offset rounds the blank's corners: LINEs joined by true ARCs.
        # It has to be a layer of its own, because offsetting the holes too would
        # turn the CIRCLE into arcs and leave the rig covering less than it claims.
        ("CUT", list(bd.offset(blank.sketch, amount=0.2).edges())),
        ("CUT_HOLES", [edge for hole in holes for edge in hole.edges()]),
        ("ENGRAVE", list(mark.sketch.edges())),
    ]
    _, document = _emit(drawing, "viewer-coverage")
    return document


def _emitted_entity_types() -> collections.Counter:
    return collections.Counter(entity.dxftype() for entity in _emitted_document().modelspace())


def _payload_for_emitted_drawing() -> dict:
    import cad._libcad

    document = _emitted_document()
    # A fresh temp directory of its own: the drawing is made of the file's bytes, as
    # the page reads them.
    with tempfile.TemporaryDirectory(prefix="cadgen-emitted-dxf-") as tmp:
        path = Path(tmp) / "coverage.dxf"
        document.saveas(path)
        with cad._libcad.open(path.read_bytes(), format="dxf") as drawing:
            return json.loads(drawing.drawing())


class ViewerRendersEmittedDxfTest(unittest.TestCase):
    def test_the_rig_exercises_every_exporter_converter(self) -> None:
        """A coverage test that covers nothing passes for the wrong reason."""
        emitted = _emitted_entity_types()
        for kind in ("LINE", "CIRCLE", "ARC", "ELLIPSE", "SPLINE"):
            self.assertIn(kind, emitted, f"the rig no longer produces a {kind}")

    def test_the_drawing_payload_carries_every_emitted_layer(self) -> None:
        payload = _payload_for_emitted_drawing()
        self.assertTrue(payload["primitives"], "the emitted drawing flattened to nothing at all")
        self.assertEqual(payload["skipped"], {}, "the view core leaves something the engine emits undrawn")
        self.assertIsNotNone(payload["bounds"], "a drawing with geometry must have bounds to fit")
        drawn = {str(layer["name"]): int(layer["entities"]) for layer in payload["layers"]}
        for layer in EXPECTED_LAYERS:
            with self.subTest(layer=layer):
                self.assertIn(
                    layer,
                    drawn,
                    f"nothing on layer {layer!r} reached the drawing payload, so the Viewer "
                    "would draw that geometry as nothing. "
                    f"Layers drawn on: {sorted(drawn)}",
                )
                self.assertGreater(drawn[layer], 0)

    def test_every_primitive_is_a_shape_the_shared_drawing_code_knows(self) -> None:
        # The page's half (packages/core/src/lib/drawing2d) THROWS on a primitive
        # type it does not know rather than dropping it, so a new shape here is a
        # drawing that refuses to open. Pinned against the same six names.
        known = {"point", "lines", "path", "filled-paths", "filled-polygon", "text"}
        payload = _payload_for_emitted_drawing()
        unknown = sorted({str(primitive["type"]) for primitive in payload["primitives"]} - known)
        self.assertEqual(
            [],
            unknown,
            f"the emitted drawing produced primitive type(s) {unknown}; teach "
            "packages/core/src/lib/drawing2d/drawing.js about them, or the viewer refuses "
            "the drawing.",
        )


if __name__ == "__main__":
    unittest.main()
