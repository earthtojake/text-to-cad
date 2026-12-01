"""A KiCad document's project files as its page reads them, against a live server (``cad_server.viewer.kicad_project``):
``GET <api>/project`` lists them, ``GET <api>/source?name=`` sends one, and the document's version route answers the
version they are together, so a page that plots a board or a schematic itself re-plots when a sibling changes.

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
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from tests.python.support.kicad_board import write_board
from tests.python.support.kicad_schematic import write_schematic

from cad_server.viewer import handler as handler_module
from cad_server.viewer.http_app import create_cad_app
from cad.engine.ids import stamp

SECRET = "TOP-SECRET-BYTES"


class Server:
    """A server of this test's own over ``base/project``, and no engine."""

    def __init__(self):
        self.base = tempfile.mkdtemp()
        self.root = os.path.join(self.base, "project")
        os.makedirs(self.root)
        # This test's own engine folder, state and cache: nothing of another's is read or written.
        self._saved = {name: os.environ.get(name) for name in ("CAD_ENGINE_DIR", "CAD_STATE_DIR", "CAD_CACHE_DIR")}
        for name, folder in (("CAD_ENGINE_DIR", "engine"), ("CAD_STATE_DIR", "state"), ("CAD_CACHE_DIR", "cache")):
            os.environ[name] = os.path.join(self.base, folder)
        self.app = create_cad_app(host="127.0.0.1", port=0, start=self.root)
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
        """The document at ``path`` opened as its page opens it: its id and its API."""
        status, _, body = self.request("POST", "/api/v1/documents", json.dumps({"path": str(path)}).encode())
        assert status == 201, body
        answer = json.loads(body)
        return answer["id"], answer["api"]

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
    def test_a_board_lists_itself_and_its_project_file_and_their_version_moves_with_either(self):
        board = write_board(self.root)
        ident, api = self.server.opened(board)
        alone = self.server.json(f"{api}/project")
        self.assertEqual((alone["document"], [entry["name"] for entry in alone["files"]]), ("blinky.kicad_pcb", ["blinky.kicad_pcb"]))
        self.assertNotIn("root", alone)
        project = self.root / "blinky.kicad_pro"
        project.write_text('{"net_settings": {}}', encoding="utf-8")
        listed = self.server.json(f"{api}/project")
        self.assertEqual([entry["name"] for entry in listed["files"]], ["blinky.kicad_pcb", "blinky.kicad_pro"])
        self.assertNotEqual(listed["version"], alone["version"], "a project file added is a new version")
        entry = listed["files"][1]
        self.assertEqual(entry["bytes"], project.stat().st_size)
        status, headers, body = self.server.request("GET", f"{api}/source?name={quote(entry['name'])}")
        self.assertEqual((status, body, headers.get("x-cad-version")), (200, project.read_bytes(), entry["version"]))
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        # The document's own file is still its source, as every file document's is.
        status, _, body = self.server.request("GET", f"{api}/source")
        self.assertEqual((status, body), (200, board.read_bytes()))
        # The version route answers the version they are together, at once when it is not the one named.
        answer = self.server.json(f"/api/v1/documents/{ident}/version?after=&wait=0")
        self.assertEqual(answer, {"version": listed["version"], "building": None, "failed": None, "progress": None, "parameters": None})

    def test_a_wait_is_answered_when_a_sibling_changes_and_after_its_time_with_the_same_version(self):
        board = write_board(self.root)
        project = self.root / "blinky.kicad_pro"
        project.write_text("{}", encoding="utf-8")
        ident, api = self.server.opened(board)
        before = self.server.json(f"{api}/project")["version"]
        started = time.monotonic()
        self.assertEqual(self.server.json(f"/api/v1/documents/{ident}/version?after={before}&wait=1")["version"], before)
        self.assertGreaterEqual(time.monotonic() - started, 0.9)

        def edit():
            time.sleep(0.3)
            project.write_text('{"text_variables": {"REV": "B"}}', encoding="utf-8")

        threading.Thread(target=edit).start()
        heard = self.server.json(f"/api/v1/documents/{ident}/version?after={before}&wait=20")["version"]
        self.assertNotEqual(heard, before)
        self.assertEqual(heard, self.server.json(f"{api}/project")["version"])
        project.unlink()
        board.unlink()
        status, _, _ = self.server.request("GET", f"/api/v1/documents/{ident}/version?after=&wait=0")
        self.assertEqual(status, 404)

    def test_a_boards_models_are_answered_by_document_ids_as_the_files_are_now(self):
        board = write_board(self.root)
        library = Path(self.server.base) / "library"
        (library / "Resistor_SMD.3dshapes").mkdir(parents=True)
        # Bytes, with both line endings: the source route serves the file as it is, on every platform.
        (library / "Resistor_SMD.3dshapes" / "R_0603_1608Metric.step").write_bytes(b"ISO-10303-21;\r\nresistor\n")
        env = mock.patch.dict("os.environ", {"CAD_KICAD_3DMODELS": str(library)})
        env.start()
        self.addCleanup(env.stop)
        _, api = self.server.opened(board)
        status, _, body = self.server.request("GET", f"{api}/models")
        self.assertEqual(status, 200, body[:400])
        table = json.loads(body)["models"]
        resistor = table["${KICAD9_3DMODEL_DIR}/Resistor_SMD.3dshapes/R_0603_1608Metric.wrl"]
        self.assertEqual((resistor["file"], resistor["api"]), ("R_0603_1608Metric.step", f"/api/v1/documents/step/{resistor['document']}"))
        # D1's model is the project's own, not there yet: missing, and no path in the answer.
        self.assertEqual(table["${KIPRJMOD}/models/led.step"], {"file": "led.step", "missing": "not-found"})
        self.assertNotIn(json.dumps(str(self.root))[1:-1].encode(), body)
        # The engine's STEP routes know the resolved file by its id from now on: the page reads each one's bytes
        # (``source``), named by the file's version, and nothing is read for it.
        status, headers, step = self.server.request("GET", f"{resistor['api']}/source")
        found = (library / "Resistor_SMD.3dshapes" / "R_0603_1608Metric.step").stat()
        self.assertEqual((status, step, headers["x-cad-version"]),
                         (200, b"ISO-10303-21;\r\nresistor\n", stamp(found)))
        status, _, envelope = self.server.request("GET", f"/api/v1/documents/{resistor['document']}")
        envelope = json.loads(envelope)
        self.assertEqual((status, envelope["kind"], envelope["api"], envelope["source"]["path"]),
                         (200, "step", resistor["api"],
                          Path(os.path.realpath(library / "Resistor_SMD.3dshapes" / "R_0603_1608Metric.step")).as_posix()))
        # The table is the files as they are now: the model added is the next answer's.
        (self.root / "models").mkdir()
        (self.root / "models" / "led.step").write_bytes(b"ISO-10303-21; led\n")
        led = self.server.json(f"{api}/models")["models"]["${KIPRJMOD}/models/led.step"]
        self.assertEqual((led["file"], led["api"].startswith("/api/v1/documents/step/")), ("led.step", True))
        # Its routes are its project's, its source and its 3D models: the plot that 0.12 no longer makes and the
        # DRC that 0.11 answered here (``cad kicad drc`` now) are a 404 naming them.
        for route in ("plot", "drc", "drawing"):
            with self.subTest(route):
                status, _, body = self.server.request("GET", f"{api}/{route}")
                self.assertEqual((status, json.loads(body)["hint"]), (404, "a kicad_pcb's routes are project, source, models"))


class ASchematicsProject(ProjectTestCase):
    def test_a_schematic_lists_its_hierarchy_from_its_root_whichever_sheet_is_opened(self):
        root = write_schematic(self.root)
        _, api = self.server.opened(root)
        listed = self.server.json(f"{api}/project")
        self.assertEqual((listed["document"], listed["root"]), ("divider.kicad_sch", "divider.kicad_sch"))
        self.assertEqual([entry["name"] for entry in listed["files"]], ["divider.kicad_sch", "divider.kicad_pro", "load.kicad_sch"])
        _, sheet_api = self.server.opened(self.root / "load.kicad_sch")
        from_sheet = self.server.json(f"{sheet_api}/project")
        self.assertEqual((from_sheet["document"], from_sheet["root"]), ("load.kicad_sch", "divider.kicad_sch"))
        self.assertEqual([entry["name"] for entry in from_sheet["files"]], ["load.kicad_sch", "divider.kicad_pro", "divider.kicad_sch"])
        self.assertEqual(from_sheet["version"], listed["version"], "the same files, the same version")
        # A sheet's edit is the project's new version.
        sheet = self.root / "load.kicad_sch"
        sheet.write_text(sheet.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.assertNotEqual(self.server.json(f"{api}/project")["version"], listed["version"])

    def test_a_sheet_outside_the_folder_that_the_hierarchy_names_is_listed_by_its_path_from_there(self):
        root = write_schematic(self.root)
        common = Path(self.server.base) / "common"
        common.mkdir()
        (self.root / "load.kicad_sch").rename(common / "load.kicad_sch")
        root.write_text(root.read_text(encoding="utf-8").replace('"Sheetfile" "load.kicad_sch"', '"Sheetfile" "../common/load.kicad_sch"'),
                        encoding="utf-8")
        ident, api = self.server.opened(root)
        listed = self.server.json(f"{api}/project")
        self.assertEqual([entry["name"] for entry in listed["files"]], ["divider.kicad_sch", "../common/load.kicad_sch", "divider.kicad_pro"])
        status, headers, body = self.server.request("GET", f"{api}/source?name={quote('../common/load.kicad_sch', safe='')}")
        self.assertEqual((status, body, headers.get("x-cad-version")), (200, (common / "load.kicad_sch").read_bytes(),
                                                                         listed["files"][1]["version"]))
        # Its edit is the project's new version, as a sheet's inside the folder is.
        sheet = common / "load.kicad_sch"
        sheet.write_text(sheet.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.assertNotEqual(self.server.json(f"/api/v1/documents/{ident}/version?after=&wait=0")["version"], listed["version"])
        # Opened at the sheet itself, the hierarchy is its own: the sheet alone, by its name in its folder.
        _, sheet_api = self.server.opened(sheet)
        self.assertEqual([entry["name"] for entry in self.server.json(f"{sheet_api}/project")["files"]], ["load.kicad_sch"])
        # Only the listed spelling is sent: another path to the same file, or to a file beside it, is a 404.
        (common / "notes.kicad_sch").write_text(f"(kicad_sch (version 20231120) (title_block (title \"{SECRET}\")))", encoding="utf-8")
        for name in ("../common/./load.kicad_sch", "../project/../common/load.kicad_sch", str(sheet), "../common/notes.kicad_sch",
                     "../common/", "..", "../common/load.kicad_sch/", "..\\common\\load.kicad_sch"):
            with self.subTest(name=name):
                status, _, body = self.server.request("GET", f"{api}/source?name={quote(name, safe='')}")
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
        self.assertEqual([entry["name"] for entry in self.server.json(f"{api}/project")["files"]], ["hostile.kicad_sch"])
        # A sheet that names a file of another kind, or a link to one: the hierarchy does not read, and its own file
        # alone is listed.
        for named in (["../id_key"], ["secrets.json"], *([name] for name in links)):
            with self.subTest(named=named):
                hostile(names + named)
                self.assertEqual([entry["name"] for entry in self.server.json(f"{api}/project")["files"]], ["hostile.kicad_sch"])
        for name in [*names, "../id_key", "secrets.json", *links, "../unnamed.kicad_sch", "../project/secrets.json", "/etc/passwd",
                     str(key), "hostile.kicad_sch/../secrets.json", "../../../../../../../../etc/passwd", ""]:
            with self.subTest(name=name):
                status, _, body = self.server.request("GET", f"{api}/source?name={quote(name, safe='')}")
                self.assertEqual(status, 404, body[:200])
                self.assertNotIn(SECRET.encode(), body)
        # Nor is any of it a route of a board's.
        board = write_board(self.root)
        _, board_api = self.server.opened(board)
        status, _, body = self.server.request("GET", f"{board_api}/source?name={quote('secrets.json')}")
        self.assertEqual(status, 404)
        self.assertNotIn(SECRET.encode(), body)

if __name__ == "__main__":
    unittest.main()
