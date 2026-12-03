"""The real writer path exports a viewed revision without executing its source."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cad._engine import build as building
from cad._engine.export import Source, ExportRefused
from cad._engine.worker import _export


class ViewerExportsTest(unittest.TestCase):
    def test_version_pinning_original_bytes_and_live_model_never_rebuilds(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            script = root / "part.py"
            script.write_text('from cad import xbf\nimport build123d as bd\n@xbf("part.xbf")\ndef part():\n    return bd.Box(2, 3, 4)\n', encoding="utf-8")
            reports = building.build(script, ["part"], cwd=root)
            self.assertTrue(reports[0]["ok"], reports)
            source = Source.read(root / "part.xbf")
            expected = {"version": source.structure["version"]}
            output = root / "export.stl"
            request = {"source": {"path": str(source.path)}, "expected": expected, "destinations": [str(output)]}
            self.assertGreater(_export(request, lambda _: None)["files"][0]["bytes"], 84)
            with self.assertRaisesRegex(ExportRefused, "source changed"):
                _export({**request, "expected": {"version": "old"}}, lambda _: None)
            original = root / "original.xbf"
            _export({**request, "destinations": [str(original)], "original": True}, lambda _: None)
            self.assertEqual(original.read_bytes(), source.path.read_bytes())
            # A model's page exports its .xbf, the file: its script is never run for it.
            script.write_text('raise RuntimeError("must not execute")', encoding="utf-8")
            with patch.object(building, "build", side_effect=AssertionError("viewer rebuilt source")):
                self.assertGreater(_export(request, lambda _: None)["files"][0]["bytes"], 84)

    def test_a_planar_document_writes_its_dxf_and_an_xbf_a_copy_of_it(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            script = root / "plate.py"
            script.write_text('from cad import xbf\nimport build123d as bd\n@xbf("plate.xbf")\ndef plate():\n    return bd.Rectangle(4, 3)\n', encoding="utf-8")
            reports = building.build(script, ["plate"], cwd=root)
            self.assertTrue(reports[0]["ok"], reports)
            source = Source.read(root / "plate.xbf")
            request = {"source": {"path": str(source.path)}, "expected": {"version": source.structure["version"]},
                       "destinations": [str(root / "plate.dxf")]}
            self.assertGreater(_export(request, lambda _: None)["files"][0]["bytes"], 0)
            # An xbf of an xbf is a copy of its document (`cad export a.xbf b.xbf`), read back as the same one.
            _export({**request, "destinations": [str(root / "again.xbf")]}, lambda _: None)
            self.assertEqual(Source.read(root / "again.xbf").structure["prototypes"], source.structure["prototypes"])
            from cad._engine import document

            closure = document.Loaded(root / "plate.xbf").closure
            self.assertTrue(closure)
            self.assertEqual(document.Loaded(root / "again.xbf").closure, closure, "its build closure with it")


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``viewer_service.isolate``); each test still names its own engine folder.
    from tests.python.support import viewer_service

    viewer_service.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
