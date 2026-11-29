"""A DXF document's ``drawing`` (``GET /api/v1/documents/dxf/<id>/drawing``) against a real launched
server, and the answers it holds.

The fixture writes its own drawings with ezdxf into a fresh temporary folder and
points the store at a temporary directory, which the route never writes: it holds
its answers in memory, by the bytes it read. Nothing here reads the sample
corpus. A drawing is opened by its absolute path, as every file is; every refusal
asserts both the status and that the secret bytes never appear in the body.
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
from urllib.parse import quote

from unittest import mock

import ezdxf

from cad.engine import places
from cad.engine.drawing_payload import DRAWING_PAYLOAD_SCHEMA_VERSION, drawn
from cad.engine.serve import Server
from cad_server.viewer.documents import EngineDocuments
from cad_server.viewer import handler as handler_module
from cad_server.viewer.drawings import HELD, DrawingRenders
from cad_server.viewer.http_app import create_cad_app

SECRET = "TOP-SECRET-BYTES"


def write_drawing(path: Path, build) -> Path:
    document = ezdxf.new("R2010", setup=True)
    document.header["$INSUNITS"] = 4
    build(document, document.modelspace())
    path.parent.mkdir(parents=True, exist_ok=True)
    document.saveas(str(path))
    return path


def plate(document, modelspace) -> None:
    document.layers.add("CUT", color=1)
    modelspace.add_lwpolyline(
        [(0, 0), (40, 0), (40, 20), (0, 20)], close=True, dxfattribs={"layer": "CUT"}
    )
    modelspace.add_circle((20, 10), 4, dxfattribs={"layer": "CUT"})
    modelspace.add_text("PLATE", height=3).set_placement((2, 22))


class DrawingRouteFixture:
    """``base/project`` behind a live server."""

    def __init__(self) -> None:
        self.base = tempfile.mkdtemp()
        self.root = os.path.join(self.base, "project")
        os.makedirs(self.root)

        write_drawing(Path(self.root, "plate.dxf"), plate)
        write_drawing(Path(self.root, "nested", "bracket.dxf"), plate)
        write_drawing(Path(self.root, ".worktree", "private.dxf"), plate)
        # Deliberately secret-free: ezdxf names the offending LINE in its
        # parse error, and that line rides out in the 400's message.
        Path(self.root, "notes.dxf").write_text("this is not a drawing\n", encoding="utf-8")
        Path(self.root, "part.step").write_text(f"ISO-10303-21; {SECRET}\n", encoding="utf-8")
        Path(self.root, "passwd").write_text(SECRET, encoding="utf-8")

        self.app = create_cad_app(host="127.0.0.1", port=0, dist_dir="")
        self.server = handler_module.serve(self.app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.app.port = self.port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def path(self, rel: str) -> str:
        return os.path.join(self.root, rel)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.app.drawings.close()
        self.thread.join(timeout=5)
        shutil.rmtree(self.base, ignore_errors=True)

    def request(self, target: str):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request("GET", target)
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def open(self, payload):
        """``POST /api/v1/documents``: ``(status, headers, body)``."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request("POST", "/api/v1/documents", body=json.dumps(payload).encode(), headers={"x-cad-viewer": "1"})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def drawing(self, file_param):
        """The drawing opened, then its answer, asked again while the drawing renders (202), as the
        client asks; the open's refusal where it is refused."""
        status, headers, body = self.open({"path": str(file_param)})
        if status != 201:
            return status, headers, body
        api = json.loads(body)["api"]
        while True:
            status, headers, body = self.request(f"{api}/drawing")
            if status != 202:
                return status, headers, body


class DrawingRouteTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = DrawingRouteFixture()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.fixture.close()

    def assertDenied(self, status, body, expected) -> None:
        self.assertIn(status, expected, body[:400])
        self.assertNotIn(SECRET.encode("ascii"), body)


class ItServesTheDrawing(DrawingRouteTestCase):
    def test_a_drawing_named_by_its_absolute_path_serves_the_payload(self) -> None:
        status, headers, body = self.fixture.drawing(self.fixture.path("plate.dxf"))
        self.assertEqual(status, 200, body[:400])
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assertEqual(headers["cache-control"], "no-store")
        # The viewer serves bytes to render, never a save-as.
        self.assertNotIn("content-disposition", {name.lower() for name in headers})
        payload = json.loads(body)
        self.assertEqual(payload["schemaVersion"], DRAWING_PAYLOAD_SCHEMA_VERSION)
        self.assertEqual(payload["units"]["insunits"], 4)
        self.assertEqual(len(payload["bounds"]), 4)
        self.assertTrue(payload["primitives"])
        self.assertIn("CUT", {layer["name"] for layer in payload["layers"]})
        # The body is the compact encoding, and the same bytes every time.
        self.assertEqual(int(headers["content-length"]), len(body))
        self.assertNotIn(b", ", body)
        self.assertNotIn("content-encoding", {name.lower() for name in headers})
        self.assertEqual(self.fixture.drawing(self.fixture.path("plate.dxf"))[2], body)

    def test_a_drawing_anywhere_serves(self) -> None:
        # Nested, or under a hidden folder: a file that is named is never refused for where it is.
        for rel in ("nested/bracket.dxf", ".worktree/private.dxf"):
            with self.subTest(rel=rel):
                status, _, body = self.fixture.drawing(self.fixture.path(rel))
                self.assertEqual(status, 200, body[:400])
                self.assertTrue(json.loads(body)["primitives"])


class ItRefusesWhatItShould(DrawingRouteTestCase):
    def test_a_ref_that_is_not_an_absolute_path_is_a_400(self) -> None:
        for ref in ("plate.dxf", "../project/plate.dxf"):
            with self.subTest(ref=ref):
                status, _, body = self.fixture.drawing(ref)
                self.assertEqual(status, 400, body[:400])
                self.assertIn(b"absolute path", body)

    def test_another_extension_is_refused_saying_what_it_is(self) -> None:
        # A file no page reads: the open names the files it opens.
        status, _, body = self.fixture.drawing(self.fixture.path("passwd"))
        self.assertDenied(status, body, {400})
        self.assertIn(b".dxf", body)
        # A STEP is no drawing: its id under the drawing's kind is a 404 naming its own.
        from cad.engine.ids import file_id

        step = self.fixture.path("part.step")
        self.assertEqual(self.fixture.request(f"/api/v1/documents?path={quote(step, safe='')}")[0], 200)
        status, _, body = self.fixture.request(f"/api/v1/documents/dxf/{file_id(step)}/drawing")
        self.assertDenied(status, body, {404})
        self.assertEqual(json.loads(body)["error"], f"{file_id(step)} is a step")

    def test_no_file_parameter_says_what_to_send(self) -> None:
        status, _, body = self.fixture.open({})
        self.assertEqual(status, 400, body[:400])
        self.assertIn(b'\\"path\\"', body)

    def test_a_missing_drawing_is_a_404(self) -> None:
        status, _, body = self.fixture.drawing(self.fixture.path("absent.dxf"))
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"], f"no CAD file at {self.fixture.path('absent.dxf')}")

    def test_a_dxf_that_is_not_a_dxf_is_a_400_carrying_the_reason(self) -> None:
        status, _, body = self.fixture.drawing(self.fixture.path("notes.dxf"))
        self.assertDenied(status, body, {400})
        message = json.loads(body)["error"]
        self.assertIn("notes.dxf", message)
        self.assertIn("audit", message, "the error must say what to do about it")

    def test_a_null_byte_in_the_ref_is_refused(self) -> None:
        status, _, body = self.fixture.drawing(self.fixture.path("plate\x00.dxf"))
        self.assertDenied(status, body, {400})

    def test_the_route_is_get_only(self) -> None:
        api = json.loads(self.fixture.open({"path": self.fixture.path("plate.dxf")})[2])["api"]
        conn = http.client.HTTPConnection("127.0.0.1", self.fixture.port, timeout=10)
        try:
            conn.request("POST", f"{api}/drawing", headers={"x-cad-viewer": "1"})
            response = conn.getresponse()
            body = response.read()
        finally:
            conn.close()
        self.assertEqual(response.status, 405)
        self.assertNotIn(b'"primitives"', body)


class OneRenderPerDrawing(unittest.TestCase):
    """A render runs off the request, once per drawing's bytes, and every request joins it.

    The render is held on an event, so "still rendering" is a state the test sets rather than a
    race it hopes to win; the answer comes from the render itself, then from memory.
    """

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.drawing = write_drawing(self.base / "plate.dxf", plate)
        self.release = threading.Event()
        self.calls = []

    def render(self, outcome):
        def rendered(_renders, path, data):
            self.calls.append((path, data))
            self.release.wait(30)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return mock.patch.object(DrawingRenders, "_drawn", autospec=True, side_effect=rendered)

    def test_requests_while_it_renders_join_it_and_the_next_has_its_payload(self) -> None:
        renders = DrawingRenders(hold_seconds=0, retry_ms=750)
        with self.render(b'{"payload":1}'):
            self.assertEqual(renders.response(str(self.drawing)), (202, {"state": "drawing", "retryMs": 750}))
            self.assertEqual(renders.response(str(self.drawing))[0], 202)
            self.release.set()
            renders.hold_seconds = 30
            self.assertEqual(renders.response(str(self.drawing)), (200, b'{"payload":1}'))
        # Rendered once, from the bytes the request read.
        self.assertEqual(self.calls, [(str(self.drawing), self.drawing.read_bytes())])

    def test_a_drawing_that_will_not_render_is_reported_to_the_request_that_follows(self) -> None:
        crashes = []
        renders = DrawingRenders(hold_seconds=0, on_crash=crashes.append)
        with self.render(RuntimeError("ezdxf tripped")):
            self.assertEqual(renders.response(str(self.drawing))[0], 202)
            self.release.set()
            renders.hold_seconds = 30
            self.assertEqual(renders.response(str(self.drawing)), (400, {"error": "ezdxf tripped"}))
            self.assertEqual(renders.response(str(self.drawing)), (400, {"error": "ezdxf tripped"}))
        self.assertEqual([str(error) for error in crashes], ["ezdxf tripped"], "a bug is counted once, by the render")


class HeldByItsBytes(unittest.TestCase):
    """An answer is held in memory by the bytes it was rendered from: the last ``HELD``, the one
    asked for least recently going first; nothing is written anywhere."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.renders = DrawingRenders(hold_seconds=30)
        self.addCleanup(self.renders.close)
        self.rendered = []
        real = DrawingRenders._drawn

        def counted(renders, path, data):
            self.rendered.append(Path(path).name)
            return real(renders, path, data)

        patcher = mock.patch.object(DrawingRenders, "_drawn", autospec=True, side_effect=counted)
        patcher.start()
        self.addCleanup(patcher.stop)

    def drawing(self, name: str, radius: float) -> Path:
        def build(document, modelspace) -> None:
            plate(document, modelspace)
            modelspace.add_circle((5, 5), radius, dxfattribs={"layer": "CUT"})

        return write_drawing(self.base / name, build)

    def answer(self, path: Path) -> bytes:
        status, body = self.renders.response(str(path))
        self.assertEqual(status, 200, body)
        return body

    def test_the_same_bytes_anywhere_are_answered_from_memory_and_new_bytes_are_drawn(self) -> None:
        first = self.drawing("plate.dxf", 1)
        body = self.answer(first)
        self.assertEqual(json.loads(body)["schemaVersion"], DRAWING_PAYLOAD_SCHEMA_VERSION)
        os.utime(first, ns=(time.time_ns(), time.time_ns()))  # touched: the same bytes
        copy = self.base / "copy.dxf"
        copy.write_bytes(first.read_bytes())
        self.assertEqual((self.answer(first), self.answer(copy)), (body, body))
        self.assertEqual(self.rendered, ["plate.dxf"])
        self.drawing("plate.dxf", 2)  # rewritten: other bytes, drawn again
        self.assertNotEqual(self.answer(first), body)
        self.assertEqual(self.rendered, ["plate.dxf", "plate.dxf"])
        self.assertEqual(sorted(path.name for path in self.base.iterdir()), ["copy.dxf", "plate.dxf"],
                         "the route writes nothing beside the drawings")

    def test_it_holds_the_last_answers_asked_for(self) -> None:
        paths = [self.drawing(f"d{index}.dxf", 1 + index) for index in range(HELD + 1)]
        for path in paths[:HELD]:
            self.answer(path)
        self.answer(paths[0])  # asked for again: the most recent now
        self.answer(paths[HELD])  # one more: the least recently asked for, d1, goes
        self.rendered.clear()
        self.answer(paths[0])
        self.answer(paths[HELD])
        self.assertEqual(self.rendered, [])
        self.answer(paths[1])
        self.assertEqual(self.rendered, ["d1.dxf"])


class ItStaysOffTheKernel(DrawingRouteTestCase):
    def test_serving_a_drawing_does_not_load_the_cad_kernel(self) -> None:
        import sys

        self.fixture.drawing(self.fixture.path("plate.dxf"))
        self.assertEqual(
            [name for name in ("OCP", "build123d", "cadquery") if name in sys.modules],
            [],
            "the drawing route must not wake the kernel",
        )


# The repository's DXF fixtures: the viewer's own drawings, the payloads its renderer is tested on.
FIXTURES = Path(__file__).resolve().parents[5] / "packages" / "ui" / "src" / "renderers" / "dxf" / "__fixtures__"


class ItDrawsInAKernelProcess(unittest.TestCase):
    """The payload is drawn in the drawing process, a kernel process: the same bytes the library makes of the
    drawing in this process, and ezdxf never loaded in the server's."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.drawings = []
        for name in ("sample.dxf", "layered.dxf"):
            shutil.copyfile(FIXTURES / name, self.base / name)
            self.drawings.append(self.base / name)
        self.drawings.append(write_drawing(self.base / "plate.dxf", plate))

    def test_the_route_answers_the_payload_the_library_makes_of_the_same_bytes(self) -> None:
        renders = DrawingRenders(hold_seconds=60)
        self.addCleanup(renders.close)
        for path in self.drawings:
            with self.subTest(drawing=path.name):
                status, body = renders.response(str(path))
                self.assertEqual(status, 200, body)
                self.assertEqual(body, drawn(str(path), path.read_bytes()))

    def test_a_drawing_ezdxf_cannot_draw_is_answered_in_its_one_line_and_is_no_crash(self) -> None:
        def flattened(document, modelspace) -> None:  # a block placed at x scale 0: ezdxf divides by zero
            document.blocks.new("PART").add_circle((0, 0), 1)
            modelspace.add_blockref("PART", (10, 10)).dxf.unprotected_set("xscale", 0)

        crashes = []
        renders = DrawingRenders(hold_seconds=60, on_crash=crashes.append)
        self.addCleanup(renders.close)
        status, body = renders.response(str(write_drawing(self.base / "flattened.dxf", flattened)))
        self.assertEqual(status, 400, body)
        self.assertRegex(body["error"], r"INSERT #\w+ .*program that made it")
        self.assertEqual(crashes, [], "the drawing's to fix, not a bug of ours")

    def test_the_servers_process_never_imports_ezdxf(self) -> None:
        import subprocess
        import sys

        from tests.python.support.paths import REPO_ROOT, SOURCE_PATH

        code = ("import json, sys\n"
                "from cad_server.viewer.drawings import DrawingRenders\n"
                "renders = DrawingRenders(hold_seconds=60)\n"
                f"status, body = renders.response({str(self.drawings[0])!r})\n"
                "renders.close()\n"
                "print(json.dumps([status, json.loads(body)['schemaVersion'], 'ezdxf' in sys.modules]))\n")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=REPO_ROOT, timeout=120,
                              env={**os.environ, "PYTHONPATH": SOURCE_PATH})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout.strip().splitlines()[-1]), [200, DRAWING_PAYLOAD_SCHEMA_VERSION, False])

    def test_a_drawing_process_that_died_is_replaced_by_the_next_render(self) -> None:
        renders = DrawingRenders(hold_seconds=60)
        self.addCleanup(renders.close)
        self.assertEqual(renders.response(str(self.drawings[2]))[0], 200)
        pool = renders._processes
        for process in list(pool._processes.values()):
            process.kill()
        deadline = time.monotonic() + 30
        while not pool._broken and time.monotonic() < deadline:  # the pool hears its process go
            time.sleep(0.05)
        self.assertTrue(pool._broken)
        other = write_drawing(self.base / "other.dxf", lambda document, modelspace: modelspace.add_line((0, 0), (9, 9)))
        status, body = renders.response(str(other))
        self.assertEqual(status, 200, body)
        self.assertIsNot(renders._processes, pool)


class NoKernelProcess(unittest.TestCase):
    """Where no kernel process can start, the DXF pane says so and holds no answer; a STEP's open needs none (its page
    reads the file itself)."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.drawing = write_drawing(self.base / "plate.dxf", plate)
        self.step = self.base / "part.step"
        self.step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")

    def test_the_drawing_says_so_a_step_opens_and_the_next_request_tries_again(self) -> None:
        class Refused(Exception):
            cause = "uv"

        def refused(make):
            raise Refused("uv could not install the kernel's packages")

        crashes = []
        renders = DrawingRenders(hold_seconds=30, on_crash=crashes.append)
        self.addCleanup(renders.close)
        with mock.patch.object(places, "KERNEL", refused):
            step = EngineDocuments(server=Server(), hold_seconds=30).response(str(self.step))
            drawing = renders.response(str(self.drawing))
        said = "the server has no CAD kernel environment: uv could not install the kernel's packages"
        self.assertEqual(drawing, (400, {"error": said}))
        self.assertEqual(step[0], 200, "a STEP's open starts no kernel process")
        self.assertEqual([type(error).__name__ for error in crashes], ["KernelProcessesUnavailable"])
        self.assertEqual(renders.response(str(self.drawing))[0], 200, "a refused kernel is tried again, never held")


if __name__ == "__main__":
    unittest.main()
