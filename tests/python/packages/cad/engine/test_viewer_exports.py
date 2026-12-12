"""An export of a model's file reads the file: its source is never run for it."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cad._engine import build as building
from cad._engine.export import Source
from cad._engine.worker import _export


class ViewerExportsTest(unittest.TestCase):
    def test_an_export_of_a_model_s_file_never_runs_its_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            script = root / "part.py"
            script.write_text('from cad import xbf\nimport build123d as bd\n@xbf("part.xbf")\ndef part():\n    return bd.Box(2, 3, 4)\n', encoding="utf-8")
            reports = building.build(script, ["part"], cwd=root)
            self.assertTrue(reports[0]["ok"], reports)
            output = root / "export.stl"
            request = {"source": {"path": str(root / "part.xbf")}, "destinations": [str(output)]}
            self.assertGreater(_export(request, lambda _: None)["files"][0]["bytes"], 84)
            # A model's .xbf is exported as the file it is: its script is never run for it.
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
            request = {"source": {"path": str(source.path)}, "destinations": [str(root / "plate.dxf")]}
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
