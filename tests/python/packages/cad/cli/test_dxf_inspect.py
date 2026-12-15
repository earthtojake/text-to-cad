"""``cad inspect PLATE.dxf``: a DXF's drawing checks, the ones an export runs on the DXF it writes, on any DXF on
disk, whoever wrote it -- answered as every check answers (``cad.results.CheckResult``), its exit status the
check's, here and in the environment that holds the reader (ezdxf, the build123d integration's)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ezdxf

from tests.python.support.paths import add_sources

add_sources()

from cad._cli.verbs import dispatch  # noqa: E402
from cad._engine.export.dxf import validate_drawing_document  # noqa: E402
from cad._envs import integration_env  # noqa: E402


def _run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = dispatch("inspect", list(argv))
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else 1
    return code, out.getvalue(), err.getvalue()


class Inspect(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.plate, self.torn = self.folder / "plate.dxf", self.folder / "torn.dxf"
        drawing = ezdxf.new()
        drawing.units = ezdxf.units.MM
        drawing.modelspace().add_lwpolyline([(0, 0), (40, 0), (40, 20), (0, 20)], close=True)
        drawing.saveas(self.plate)
        drawing = ezdxf.new()
        drawing.units = ezdxf.units.MM
        drawing.modelspace().add_lwpolyline([(0, 0), (40, 0), (40, 20), (0, 20)])
        drawing.modelspace().add_line((5, 5), (5, 5))
        drawing.saveas(self.torn)

    def test_it_is_the_export_s_checks_on_a_file_whoever_wrote_it(self) -> None:
        code, out, _ = _run(str(self.plate), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["ok"], found["status"], found["findings"]), (0, True, "ok", []))
        self.assertEqual(found["path"], str(self.plate.resolve()))
        self.assertIn("1 entity on 1 layer", found["summary"])
        code, out, _ = _run(str(self.torn), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["ok"], found["status"]), (1, False, "failed"))
        self.assertEqual([(each["severity"], each["code"], each["message"]) for each in found["findings"]],
                         [(each.severity, each.code, each.message) for each in validate_drawing_document(ezdxf.readfile(str(self.torn)))])
        self.assertEqual({each["code"] for each in found["findings"]}, {"open_cut_profile", "zero_length_entity"})

    def test_its_lines_are_a_check_s_and_a_file_that_is_no_dxf_fails_in_the_reader_s_words(self) -> None:
        code, out, _ = _run(str(self.plate))
        self.assertEqual(code, 0)
        self.assertTrue(out.splitlines()[-1].startswith(f"OK {self.plate.resolve().as_posix()}:"), out)  # a check's line: /
        code, out, _ = _run(str(self.torn))
        self.assertEqual(code, 1)
        self.assertIn("error: zero_length_entity: zero-length LINE on layer '0'", out)
        junk = self.folder / "junk.dxf"
        junk.write_text("not a drawing\n", encoding="utf-8")
        code, out, _ = _run(str(junk), "--json")
        found = json.loads(out)
        self.assertEqual((code, found["ok"], [each["code"] for each in found["findings"]]), (1, False, ["unreadable"]))

    def test_a_file_that_is_not_there_and_a_mode_a_drawing_has_none_of_are_the_command_line_s(self) -> None:
        code, out, _ = _run(str(self.folder / "gone.dxf"), "--json")
        self.assertEqual((code, json.loads(out)["reason"]), (2, "not_found"))
        code, _, err = _run(str(self.plate), "--ranges")
        self.assertEqual(code, 2)
        self.assertIn("which has no inspect --ranges", err)

    def test_without_the_reader_here_it_runs_in_the_environment_that_holds_it(self) -> None:
        """The command's environment lacks the build123d integration, whose ezdxf reads the file: the check runs in
        the one that holds it (this interpreter stands in for it), answering exactly as it does here."""
        for path in (self.plate, self.torn):
            with self.subTest(path=path.name):
                here = _run(str(path), "--json")
                with mock.patch.object(integration_env, "carries", return_value=False), \
                        mock.patch.object(integration_env, "environment", return_value=sys.executable) as made:
                    there = _run(str(path), "--json")
                    refused, _, _ = _run(str(self.folder / "gone.dxf"), "--json")
                self.assertEqual((there[0], json.loads(there[1])), (here[0], json.loads(here[1])))
                self.assertEqual((refused, made.call_count), (2, 1), "a refusal makes no environment")


if __name__ == "__main__":
    unittest.main()
