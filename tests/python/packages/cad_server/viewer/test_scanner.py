"""What a file is to the viewer by its path alone (``cad_server.viewer.scanner``): a document a page reads
(``is_document_file``), and a file a robot's page reads beside its description (``is_served_cad_asset``). A rule of
the name, never of the folders on the way to it: a file is named by its absolute path, and a hidden folder on the way
is no reason to refuse it."""

from __future__ import annotations

import unittest

from cad_server.viewer.scanner import is_document_file, is_served_cad_asset


class DocumentFile(unittest.TestCase):
    def test_every_document_types_files_are_documents_and_nothing_else_is(self):
        for name in ("a.step", "b.stp", "c.stl", "d.3mf", "e.glb", "f.dxf", "g.urdf", "h.srdf", "p.xbf",
                     "q.kicad_pcb", "r.kicad_sch", "S.STEP"):
            self.assertTrue(is_document_file(f"/root/{name}"), name)
        for name in ("i.sdf", "j.json", "k.js", "l.txt", "n", "o.stepx", "model.py", "drawing.dxf.py"):
            self.assertFalse(is_document_file(f"/root/{name}"), name)

    def test_a_hidden_name_is_none_and_a_file_under_a_hidden_folder_is_one(self):
        self.assertFalse(is_document_file("/root/.hidden.stl"))
        self.assertTrue(is_document_file("/root/.worktree/part.stl"))


class ServedAssetGate(unittest.TestCase):
    def test_the_gate(self):
        self.assertFalse(is_served_cad_asset("/root/.secret.step"))
        # A sidecar is a .json like any other: nothing reads one, and none leaves.
        self.assertFalse(is_served_cad_asset("/root/part.step.json"))
        self.assertFalse(is_served_cad_asset("/root/PART.STEP.JSON"))
        self.assertFalse(is_served_cad_asset("/root/part.stp.json"))
        self.assertFalse(is_served_cad_asset("/root/random.js"))
        self.assertFalse(is_served_cad_asset("/root/part.anim.js"))
        self.assertFalse(is_served_cad_asset("/root/part.step.js"))
        self.assertFalse(is_served_cad_asset("/root/PART.STP.JS"))
        self.assertFalse(is_served_cad_asset("/root/.hidden.step.js"))
        self.assertFalse(is_served_cad_asset("/root/secrets.json"))
        self.assertTrue(is_served_cad_asset("/root/part.step"))
        self.assertTrue(is_served_cad_asset("/root/part.URDF"))
        self.assertFalse(is_served_cad_asset("/root/part.sdf"))
        self.assertFalse(is_served_cad_asset("/root/notes.txt"))
        # A model's document is its own: no robot names one.
        self.assertFalse(is_served_cad_asset("/root/part.xbf"))

    def test_the_hidden_check_is_on_the_basename_only(self):
        # A hidden folder on the way is no reason to refuse a file that is named.
        self.assertTrue(is_served_cad_asset("/home/u/.models/part.step"))


if __name__ == "__main__":
    unittest.main()
