"""The options `export` and `snapshot` take, pinned where one would be added.

`export` takes a document and one destination, the kind it is (`--as`, agreeing with the destination's suffix), an
STL's, a 3MF's or a GLB's mesh tolerance and angle, and a robot description's zero state: the parser `cad export` runs of a document and the Python signatures (`cad.export`,
the engine's `cad._engine.api.export`, `Document.export`). `snapshot` takes the picture's options, the same on the verb and on a document's handle.
The verbs moved from the decorated function (`Model`) to the handle deliberately: the function is the
declaration and its id; the document a call returns is what a verb reads. Nothing here needs the CAD kernel.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import inspect
import unittest

from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

import cad  # noqa: E402
import cad._engine.api  # noqa: E402
from cad_server.cli.document_types import build_parser as _build_parser  # noqa: E402


def build_parser():
    """``cad export``'s parser of a model's ``.xbf``: the engine's export verb, which every document's export takes."""
    return _build_parser("xbf", "export")
from cad._engine.api import Document  # noqa: E402
from cad._engine.model import Model  # noqa: E402


class ExportTakesADocumentAndDestinations(unittest.TestCase):
    def test_the_command_takes_src_dst_its_tolerance_its_angle_its_zero_and_json(self) -> None:
        parser = build_parser()
        found = {(action.dest, tuple(action.option_strings), action.nargs) for action in parser._actions
                 if not isinstance(action, argparse._HelpAction)}
        self.assertEqual(found, {("source", (), None), ("destinations", (), "+"), ("as_", ("--as",), None),
                                 ("tolerance", ("--tolerance",), None), ("angle", ("--angle",), None),
                                 ("zero", ("--zero",), None), ("json", ("--json",), 0)},
                         "`cad export` takes SRC DST [--as KIND] [--tolerance MM] [--angle DEG] [--zero STATE] [--json]")
        # One DST, like cp: a second is the command line's mistake, said by name (nargs="+" so it can be named).
        with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit) as refused:
            parser.parse_args(["a.xbf", "a.step", "a.glb"])
        self.assertEqual(refused.exception.code, 2)
        self.assertIn("cad export writes one file, DST", said.getvalue())

    def test_the_verb_takes_a_source_one_destination_and_its_format_s_options(self) -> None:
        parameters = inspect.signature(cad.export).parameters.values()
        self.assertEqual([(p.name, p.kind) for p in parameters], [
            ("source", inspect.Parameter.POSITIONAL_OR_KEYWORD), ("dst", inspect.Parameter.POSITIONAL_OR_KEYWORD),
            ("as_", inspect.Parameter.POSITIONAL_OR_KEYWORD), ("tolerance", inspect.Parameter.KEYWORD_ONLY),
            ("angle", inspect.Parameter.KEYWORD_ONLY), ("zero", inspect.Parameter.KEYWORD_ONLY),
            ("options", inspect.Parameter.VAR_KEYWORD)])
        with self.assertRaisesRegex(TypeError, "give where to write it"):
            cad.export("a.xbf")
        with self.assertRaisesRegex(TypeError, "writes to one destination"):
            cad.export("a.xbf", ["a.step", "a.glb"])

    def test_the_engine_s_function_takes_a_source_destinations_and_its_seams(self) -> None:
        parameters = inspect.signature(cad._engine.api.export).parameters.values()
        self.assertEqual([(p.name, p.kind, p.default) for p in parameters], [
            ("source", inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.empty),
            ("destinations", inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.empty),
            ("tolerance", inspect.Parameter.KEYWORD_ONLY, None),
            ("angle", inspect.Parameter.KEYWORD_ONLY, None),
            ("zero", inspect.Parameter.KEYWORD_ONLY, None),
            ("log", inspect.Parameter.KEYWORD_ONLY, None),
            ("daemon", inspect.Parameter.KEYWORD_ONLY, True),
            ("progress", inspect.Parameter.KEYWORD_ONLY, None),
        ], "cad._engine.api.export is (source, *destinations, tolerance=None, angle=None, zero=None, log=None, "
           "daemon=True, progress=None)")

    def test_a_handle_exports_its_document_to_destinations(self) -> None:
        parameters = inspect.signature(Document.export).parameters.values()
        self.assertEqual([(p.name, p.kind) for p in parameters], [
            ("self", inspect.Parameter.POSITIONAL_OR_KEYWORD),
            ("destinations", inspect.Parameter.VAR_POSITIONAL),
            ("tolerance", inspect.Parameter.KEYWORD_ONLY),
            ("angle", inspect.Parameter.KEYWORD_ONLY),
            ("zero", inspect.Parameter.KEYWORD_ONLY),
        ], "Document.export is (*destinations, tolerance=None, angle=None, zero=None)")
        self.assertFalse(hasattr(Model, "export") or hasattr(Model, "snapshot"),
                         "the decorated function declares; the handle a call returns is what a verb reads")


class SnapshotTakesThePicture(unittest.TestCase):
    PICTURE = ("display", "camera", "grid", "preview", "pose", "width", "height", "size_profile", "daemon",
               "annotation", "measurements")

    def test_snapshot_refuses_browser_options_before_opening_a_source(self) -> None:
        from cad_server.engine.cli import parser_for
        from cad._engine.snapshot import SnapshotRefused, job_pictures

        for option, value in (("animation", "swing"), ("fps", 30)):
            with self.subTest(option=option):
                with self.assertRaisesRegex(TypeError, "unexpected keyword argument"):
                    cad._engine.api.snapshot("missing.xbf", "picture.png", **{option: value})
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as refused:
                    parser_for("snapshot").parse_args(["missing.xbf", "picture.png", f"--{option}"])
                self.assertEqual(refused.exception.code, 2)
                with self.assertRaisesRegex(SnapshotRefused, f"has no {option}"):
                    job_pictures({"input": "missing.xbf", option: value, "outputs": ["picture.png"]})

    def test_a_handle_s_snapshot_takes_the_verb_s_picture_options_by_name(self) -> None:
        verb = inspect.signature(cad._engine.api.snapshot).parameters
        parameters = list(inspect.signature(Document.snapshot).parameters.values())
        self.assertEqual([(p.name, p.kind) for p in parameters[:2]], [
            ("self", inspect.Parameter.POSITIONAL_OR_KEYWORD), ("out", inspect.Parameter.POSITIONAL_OR_KEYWORD)])
        self.assertEqual([(p.name, p.kind, p.default) for p in parameters[2:]],
                         [(name, inspect.Parameter.KEYWORD_ONLY, verb[name].default) for name in self.PICTURE],
                         "Document.snapshot(out, ...) spells out the snapshot verb's options")
        self.assertEqual(set(verb) - {"source", "out", "job", "folder", "progress"}, set(self.PICTURE),
                         "the verb takes no option Document.snapshot leaves out but its job, the job's pictures' "
                         "folder and its progress seam")
        self.assertEqual(inspect.signature(cad._engine.api.inspect).parameters["progress"].default, None,
                         "inspect's progress is a seam about where the measurement is")


if __name__ == "__main__":
    unittest.main()
