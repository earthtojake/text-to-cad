"""A KiCad document's project files as its page reads them, against a live server (``cad_server.viewer.kicad_project``):
the document's read (``GET /api/documents/<id>``) lists them, with the version they are together, so a page that plots a
board or a schematic itself re-plots when a sibling changes, and ``GET /api/documents/<id>/file?name=`` sends one.

What it may read is the document's project and nothing else: a sheet outside its folder only where the hierarchy names
it and it is a KiCad sheet (named by its path from the document's folder, ``../common/load.kicad_sch``); a file of
another kind a hostile schematic names, a link to one, a hidden file and any name the listing does not give are never
listed or sent, each denial asserting both the status and that the secret bytes are absent.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import quote

from tests.python.support.kicad_board import write_board
from tests.python.support.kicad_schematic import write_schematic

from cad_server.viewer import handler as handler_module
from tests.python.support.router import router

SECRET = "TOP-SECRET-BYTES"


class Server:
    """A server of this test's own over ``base/project``."""

    def __init__(self):
        self.base = tempfile.mkdtemp()
        self.root = os.path.join(self.base, "project")
        os.makedirs(self.root)
        # This test's own engine folder, state and cache: nothing of another's is read or written.
        self._saved = {name: os.environ.get(name) for name in ("CAD_ENGINE_DIR", "CAD_STATE_DIR", "CAD_CACHE_DIR")}
        for name, folder in (("CAD_ENGINE_DIR", "engine"), ("CAD_STATE_DIR", "state"), ("CAD_CACHE_DIR", "cache")):
            os.environ[name] = os.path.join(self.base, folder)
        self.app = router(start=self.root)
        self.server = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.app.port = self.port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(self.base, ignore_errors=True)

    def request(self, method, target, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            headers = {"Host": f"127.0.0.1:{self.port}"}
            if body is not None:
                headers.update({"x-cad-viewer": "1", "content-type": "application/json", "content-length": str(len(body))})
            conn.request(method, target, body=body, headers=headers)
            response = conn.getresponse()
            return response.status, {key.lower(): value for key, value in response.getheaders()}, response.read()
        finally:
            conn.close()

    def opened(self, path) -> tuple[str, str]:
        """The document at ``path`` read as its page reads it first: its id and its address."""
        answer = self.json(f"/api/documents?path={quote(str(path), safe='')}")
        return answer["id"], f"/api/documents/{answer['id']}"

    def json(self, target):
        status, _, body = self.request("GET", target)
        assert status == 200, (target, status, body[:400])
        return json.loads(body)


class ProjectTestCase(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        self.addCleanup(self.server.close)
        self.root = Path(self.server.root)


class ABoardsProject(ProjectTestCase):
    def test_a_board_lists_itself_and_its_project_file_and_their_version_moves_with_either_until_they_are_gone(self):
        board = write_board(self.root)
        _ident, api = self.server.opened(board)
        alone = self.server.json(api)
        self.assertEqual((alone["name"], [entry["name"] for entry in alone["files"]]), ("blinky.kicad_pcb", ["blinky.kicad_pcb"]))
        self.assertNotIn("facts", alone)
        project = self.root / "blinky.kicad_pro"
        project.write_text('{"net_settings": {}}', encoding="utf-8")
        listed = self.server.json(api)
        self.assertEqual([entry["name"] for entry in listed["files"]], ["blinky.kicad_pcb", "blinky.kicad_pro"])
        self.assertNotEqual(listed["version"], alone["version"], "a project file added is a new version")
        entry = listed["files"][1]
        self.assertEqual(entry["size"], project.stat().st_size)
        status, headers, body = self.server.request("GET", f"{api}/file?name={quote(entry['name'])}")
        self.assertEqual((status, body, headers.get("x-cad-version")), (200, project.read_bytes(), entry["version"]))
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        # The document's own file is its first, as every document's is.
        status, _, body = self.server.request("GET", f"{api}/file?name=blinky.kicad_pcb")
        self.assertEqual((status, body), (200, board.read_bytes()))
        # A sibling's edit is a new version; and with its files gone, the document is.
        project.write_text('{"text_variables": {"REV": "B"}}', encoding="utf-8")
        self.assertNotEqual(self.server.json(api)["version"], listed["version"])
        project.unlink()
        board.unlink()
        self.assertEqual(self.server.request("GET", api)[0], 404)

    def test_a_boards_routes_are_every_documents(self):
        board = write_board(self.root)
        _, api = self.server.opened(board)
        # A plot, a DRC (``cad kicad drc``) and a 3D models table are no route: a 404 naming the routes a document has.
        for route in ("plot", "drc", "drawing", "models", "project", "source"):
            with self.subTest(route):
                status, _, body = self.server.request("GET", f"{api}/{route}")
                self.assertEqual(status, 404)
                self.assertIn("a document's routes are", json.loads(body)["hint"])


class ASchematicsProject(ProjectTestCase):
    def test_a_schematic_lists_its_hierarchy_from_its_root_whichever_sheet_is_opened(self):
        root = write_schematic(self.root)
        _, api = self.server.opened(root)
        listed = self.server.json(api)
        self.assertEqual(listed["name"], "divider.kicad_sch")
        self.assertEqual([entry["name"] for entry in listed["files"]], ["divider.kicad_sch", "divider.kicad_pro", "load.kicad_sch"])
        _, sheet_api = self.server.opened(self.root / "load.kicad_sch")
        from_sheet = self.server.json(sheet_api)
        self.assertEqual(from_sheet["name"], "load.kicad_sch")
        self.assertEqual([entry["name"] for entry in from_sheet["files"]], ["load.kicad_sch", "divider.kicad_pro", "divider.kicad_sch"])
        # A sheet's edit is the project's new version.
        sheet = self.root / "load.kicad_sch"
        sheet.write_text(sheet.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.assertNotEqual(self.server.json(api)["version"], listed["version"])

    def test_a_sheet_outside_the_folder_that_the_hierarchy_names_is_listed_by_its_path_from_there(self):
        root = write_schematic(self.root)
        common = Path(self.server.base) / "common"
        common.mkdir()
        (self.root / "load.kicad_sch").rename(common / "load.kicad_sch")
        root.write_text(root.read_text(encoding="utf-8").replace('"Sheetfile" "load.kicad_sch"', '"Sheetfile" "../common/load.kicad_sch"'),
                        encoding="utf-8")
        _ident, api = self.server.opened(root)
        listed = self.server.json(api)
        self.assertEqual([entry["name"] for entry in listed["files"]], ["divider.kicad_sch", "../common/load.kicad_sch", "divider.kicad_pro"])
        status, headers, body = self.server.request("GET", f"{api}/file?name={quote('../common/load.kicad_sch', safe='')}")
        self.assertEqual((status, body, headers.get("x-cad-version")), (200, (common / "load.kicad_sch").read_bytes(),
                                                                         listed["files"][1]["version"]))
        # Its edit is the project's new version, as a sheet's inside the folder is.
        sheet = common / "load.kicad_sch"
        sheet.write_text(sheet.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.assertNotEqual(self.server.json(api)["version"], listed["version"])
        # Opened at the sheet itself, the hierarchy is its own: the sheet alone, by its name in its folder.
        _, sheet_api = self.server.opened(sheet)
        self.assertEqual([entry["name"] for entry in self.server.json(sheet_api)["files"]], ["load.kicad_sch"])
        # Only the listed spelling is sent: another path to the same file, or to a file beside it, is a 404.
        (common / "notes.kicad_sch").write_text(f"(kicad_sch (version 20231120) (title_block (title \"{SECRET}\")))", encoding="utf-8")
        for name in ("../common/./load.kicad_sch", "../project/../common/load.kicad_sch", str(sheet), "../common/notes.kicad_sch",
                     "../common/", "..", "../common/load.kicad_sch/", "..\\common\\load.kicad_sch"):
            with self.subTest(name=name):
                status, _, body = self.server.request("GET", f"{api}/file?name={quote(name, safe='')}")
                self.assertEqual(status, 404, body[:200])
                self.assertNotIn(SECRET.encode(), body)

    def test_a_hostile_schematic_reads_nothing_but_kicad_sheets_its_hierarchy_names(self):
        base = Path(self.server.base)
        secret = self.root / "secrets.json"
        secret.write_text(f'{{"token": "{SECRET}"}}', encoding="utf-8")
        key = base / "id_key"
        key.write_text(SECRET, encoding="utf-8")
        hidden = base / ".config" / "x.kicad_sch"
        hidden.parent.mkdir()
        secret_sheet = f"(kicad_sch (version 20231120) (title_block (title \"{SECRET}\")))"
        hidden.write_text(secret_sheet, encoding="utf-8")
        (base / ".dot.kicad_sch").write_text(secret_sheet, encoding="utf-8")
        (self.root / ".hidden.kicad_sch").write_text(secret_sheet, encoding="utf-8")
        (base / "unnamed.kicad_sch").write_text(secret_sheet, encoding="utf-8")  # a sheet no sheet names
        links = {"link.kicad_sch": key, "aimed.kicad_sch": secret}
        try:
            for name, target in links.items():
                os.symlink(target, self.root / name)
        except (OSError, NotImplementedError):
            links = {}
        root = self.root / "hostile.kicad_sch"

        def hostile(named):
            sheets = " ".join(f'(sheet (at 0 0) (size 10 10) (property "Sheetname" "s{index}") (property "Sheetfile" {json.dumps(name)}))'
                              for index, name in enumerate(named))
            root.write_text(f"(kicad_sch (version 20231120) {sheets})", encoding="utf-8")

        # Sheets whose names are hidden, inside the folder or past it: none is listed, nor any other file beside them.
        names = ["../.config/x.kicad_sch", "../.dot.kicad_sch", ".hidden.kicad_sch", "../../../../../../../../no/such.kicad_sch"]
        hostile(names)
        _, api = self.server.opened(root)
        self.assertEqual([entry["name"] for entry in self.server.json(api)["files"]], ["hostile.kicad_sch"])
        # A sheet that names a file of another kind, or a link to one: the hierarchy does not read, and its own file
        # alone is listed.
        for named in (["../id_key"], ["secrets.json"], *([name] for name in links)):
            with self.subTest(named=named):
                hostile(names + named)
                self.assertEqual([entry["name"] for entry in self.server.json(api)["files"]], ["hostile.kicad_sch"])
        for name in [*names, "../id_key", "secrets.json", *links, "../unnamed.kicad_sch", "../project/secrets.json", "/etc/passwd",
                     str(key), "hostile.kicad_sch/../secrets.json", "../../../../../../../../etc/passwd"]:
            with self.subTest(name=name):
                status, _, body = self.server.request("GET", f"{api}/file?name={quote(name, safe='')}")
                self.assertEqual(status, 404, body[:200])
                self.assertNotIn(SECRET.encode(), body)
        status, _, body = self.server.request("GET", f"{api}/file?name=")
        self.assertEqual(status, 400, "a file is named by the name its read lists")
        # Nor is any of it a route of a board's.
        board = write_board(self.root)
        _, board_api = self.server.opened(board)
        status, _, body = self.server.request("GET", f"{board_api}/file?name={quote('secrets.json')}")
        self.assertEqual(status, 404)
        self.assertNotIn(SECRET.encode(), body)

if __name__ == "__main__":
    unittest.main()
