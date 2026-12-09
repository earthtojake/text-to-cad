"""A GSL model's ``field`` (``GET /api/documents/<id>/field`` and ``.../field/textures/<name>``) against a real
served router, and the route's rules (``cad._viewer.fields``).

A model is opened by its absolute path, as every file is (``GET /api/documents?path=``). Its field is what the page draws it from: a shader
library omega's ``gsl`` writes of it (stood in for here, except in ``Shades``, which runs a ``gsl`` that has the
question), kept by the model's bytes and the bytes of what it imports, so an edit saved under the same path is
the next answer's new key and the same bytes are answered without asking ``gsl`` again. Every model is written
fresh into a temporary folder; the cache is the test's own (``CAD_CACHE_DIR``).
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from cad._viewer import fields
from cad._viewer import handler as handler_module
from cad._viewer.fields import FieldAnswers
from tests.python.support.router import router

#: The ``gsl`` a field is written by, as ``fields.version`` says it, stood in for.
GSL = lambda: "gsl 0.2.0 /stand-in/gsl"  # noqa: E731
BALL = "@scene(40)\n@range(2.0, 15.0)\nr = 8.0;\nball = length(p) - r;\nreturn ball;\n"
NOISE = bytes(range(256)) * 16


class Shader:
    """omega's ``gsl`` stood in for: an answer in the shape ``gsl eval``'s ``shader`` gives, with a texture written
    beside it, or a refusal in gsl's words."""

    def __init__(self, refuses: str = "") -> None:
        self.calls, self.refuses = 0, refuses

    def __call__(self, model: Path, out_dir: Path) -> dict:
        from cad.omega._shader import ShaderRefused

        self.calls += 1
        if self.refuses:
            raise ShaderRefused(self.refuses)
        (out_dir / "noiseTex.bin").write_bytes(NOISE)
        text = model.read_text(encoding="utf-8")
        return {"target": "glsl-es300", "code": f"// {len(text)} bytes of GSL\nfloat gsl_field_stub;\n",
                "entry": {"field": "gsl_field", "march": "gsl_march"}, "uniformBlock": "gsl_Host_block_0Fragment",
                "blockBytes": 16, "uniforms": [{"name": "time", "type": "f32", "offset": 0, "value": [0]}],
                "sliders": [{"name": "r", "uniform": "gsl_param_2_5", "type": "f32", "offset": 4, "value": 8,
                             "min": 2, "max": 15}],
                "textures": [{"uniform": "_group_0_binding_1_fs", "kind": "noise3d", "format": "rgba8unorm",
                              "filter": "nearest", "size": [16, 16, 4], "file": "noiseTex.bin"}],
                "bodies": [{"name": "ball", "index": 1}], "region": [-20, -20, -20, 20, 20, 20]}


class FieldRules(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name)
        self.model = self.folder / "ball.gsl"
        self.model.write_text(BALL, encoding="utf-8")
        cache = mock.patch.dict("os.environ", {"CAD_CACHE_DIR": str(self.folder / "cache")})
        cache.start()
        self.addCleanup(cache.stop)

    def answered(self, answers: FieldAnswers, **options):
        status, body, key = answers.response(str(self.model), **options)
        return status, json.loads(body) if isinstance(body, bytes) and body else body, key

    def test_the_field_is_what_gsl_wrote_of_the_model_and_is_kept_by_its_bytes(self) -> None:
        shader = Shader()
        answers = FieldAnswers(version=GSL, shader=shader, hold_seconds=30)
        status, field, key = self.answered(answers)
        self.assertEqual(status, 200, field)
        self.assertRegex(key, r"^[0-9a-f]{64}$")
        self.assertEqual((field["schema"], field["key"], field["target"]), (1, key, "glsl-es300"))
        self.assertEqual(field["entry"], {"field": "gsl_field", "march": "gsl_march"})
        self.assertEqual(field["sliders"][0]["name"], "r")
        # A texture is named, never a path on this computer: the page reads it from the route beside this one.
        self.assertEqual(field["textures"], [{"uniform": "_group_0_binding_1_fs", "kind": "noise3d",
                                              "format": "rgba8unorm", "filter": "nearest", "size": [16, 16, 4],
                                              "name": "noiseTex.bin"}])
        # The same bytes are the same answer, gsl not asked again: in this engine, and in the next one.
        self.assertEqual(self.answered(answers)[2], key)
        self.assertEqual(self.answered(FieldAnswers(version=GSL, shader=shader, hold_seconds=30))[1], field)
        self.assertEqual(shader.calls, 1)
        # An edit is another key and another answer.
        self.model.write_text(BALL.replace("8.0", "9.0"), encoding="utf-8")
        status, edited, other = self.answered(answers)
        self.assertEqual(status, 200)
        self.assertNotEqual(other, key)
        self.assertEqual(shader.calls, 2)

    def test_an_edit_at_the_same_size_within_one_tick_of_the_clock_is_another_key(self) -> None:
        # A file written twice within one tick of its clock, at the same size, keeps its whole stat: a stat seen
        # that young stands for nothing, and the bytes are read again.
        shader = Shader()
        answers = FieldAnswers(version=GSL, shader=shader, hold_seconds=30)
        keys = []
        for value in ("1.0", "2.0", "3.0", "4.0", "5.0"):
            self.model.write_text(BALL.replace("8.0", value), encoding="utf-8")
            status, _field, key = self.answered(answers)
            self.assertEqual(status, 200)
            keys.append(key)
        self.assertEqual(len(set(keys)), 5)
        self.assertEqual(shader.calls, 5)

    def test_a_settled_model_is_answered_by_its_stat_and_read_again_once_it_changes(self) -> None:
        answers = FieldAnswers(version=GSL, shader=Shader(), hold_seconds=30)
        with mock.patch.object(fields, "SETTLED", 0.0), mock.patch.object(fields, "key", wraps=fields.key) as keyed:
            _, _, key = self.answered(answers)
            reads = keyed.call_count
            self.assertEqual(self.answered(answers)[2], key)
            self.assertEqual(keyed.call_count, reads, "a settled stat is not read again")
            self.model.write_text(BALL.replace("8.0", "12.0"), encoding="utf-8")
            self.assertNotEqual(self.answered(answers)[2], key)
            self.assertGreater(keyed.call_count, reads)

    def test_a_file_the_model_reads_and_the_gsl_that_writes_it_are_parts_of_its_key(self) -> None:
        shader = Shader()
        self.model.write_text('@scene(40)\nimportWarp(0, "solved.json");\nimportMesh 0 "scan.stl";\n'
                              'return bvhSdf(0);\n', encoding="utf-8")
        answers = FieldAnswers(version=GSL, shader=shader, hold_seconds=30)
        keys = [self.answered(answers)[2]]
        (self.folder / "scan.stl").write_bytes(b"one")
        keys.append(self.answered(answers)[2])
        (self.folder / "solved.json").write_bytes(b"{}")
        keys.append(self.answered(answers)[2])
        keys.append(self.answered(FieldAnswers(version=lambda: "gsl 0.2.1 /stand-in/gsl", shader=shader,
                                               hold_seconds=30))[2])
        self.assertEqual(len(set(keys)), 4)
        self.assertEqual(shader.calls, 4)

    def test_a_model_saved_while_gsl_writes_its_field_is_written_again_as_it_is_then(self) -> None:
        inner = Shader()

        def saved_meanwhile(model: Path, out_dir: Path) -> dict:
            if inner.calls == 0:
                model.write_text(BALL.replace("8.0", "11.0"), encoding="utf-8")
            return inner(model, out_dir)

        answers = FieldAnswers(version=GSL, shader=saved_meanwhile, hold_seconds=30)
        status, field, key = self.answered(answers)
        self.assertEqual(status, 200)
        self.assertEqual(inner.calls, 2)
        self.assertEqual(key, fields.key(self.model, GSL())[0])
        self.assertEqual(field["key"], key)

        # Undoing the save must compile the original bytes, even in a new engine reading the disk cache.
        self.model.write_text(BALL, encoding="utf-8")
        status, original, _ = self.answered(FieldAnswers(version=GSL, shader=inner, hold_seconds=30))
        self.assertEqual(status, 200)
        self.assertNotEqual(original["code"], field["code"])
        self.assertEqual(inner.calls, 3)

    def test_two_paths_with_identical_inputs_publish_one_complete_field(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        other = self.folder / "copy.gsl"
        other.write_bytes(self.model.read_bytes())
        writing = threading.Barrier(2)

        def together(model: Path, out_dir: Path) -> dict:
            found = Shader()(model, out_dir)
            # Distinguish the compilations: the published texture must be the one belonging to the returned field.
            found["code"] = model.name
            (out_dir / "noiseTex.bin").write_text(model.name, encoding="utf-8")
            writing.wait(30)
            return found

        answers = FieldAnswers(version=GSL, shader=together, hold_seconds=30)
        with ThreadPoolExecutor(2) as workers:
            first, second = workers.map(answers.response, (str(self.model), str(other)))
        self.assertEqual((first[0], second[0]), (200, 200))
        self.assertEqual(first[2], second[2])
        self.assertEqual(first[1], second[1])
        texture = Path(answers.texture(str(other), "noiseTex.bin"))
        self.assertEqual(json.loads(first[1])["code"], texture.read_text(encoding="utf-8"))

    def test_gsl_writes_two_fields_at_once_and_a_model_saved_while_it_waits_is_written_as_it_is_then(self) -> None:
        route = fields
        turn = threading.Condition()
        writing: list[str] = []
        written: list[str] = []
        release = threading.Event()

        def held_up(model: Path, out_dir: Path) -> dict:
            with turn:
                writing.append(model.read_text(encoding="utf-8"))
                turn.notify_all()
            release.wait(30)
            written.append(model.name)
            return Shader()(model, out_dir)

        answers = FieldAnswers(version=GSL, shader=held_up, hold_seconds=0)
        models = []
        for name in ("a", "b", "c"):
            models.append(self.folder / f"{name}.gsl")
            models[-1].write_text(BALL.replace("ball", f"body_{name}"), encoding="utf-8")
        for model in models:
            self.assertEqual(answers.response(str(model))[0], 202)
        with turn:
            self.assertTrue(turn.wait_for(lambda: len(writing) == route.COMPILES, 30))
        # The third waits for a turn; saved meanwhile, it is written once, as it is when its turn comes.
        waiting = next(model for model in models if all(f"body_{model.stem}" not in text for text in writing))
        waiting.write_text(BALL.replace("ball", f"body_{waiting.stem}").replace("8.0", "6.0"), encoding="utf-8")
        self.assertEqual(len(writing), route.COMPILES)
        release.set()
        answers.hold_seconds = 30
        for model in models:
            self.assertEqual(answers.response(str(model))[0], 200)
        self.assertEqual(sorted(written), ["a.gsl", "b.gsl", "c.gsl"])
        self.assertIn("6.0", writing[-1])

    def test_a_request_naming_the_key_it_has_is_answered_304(self) -> None:
        answers = FieldAnswers(version=GSL, shader=Shader(), hold_seconds=30)
        _, _, key = self.answered(answers)
        self.assertEqual(self.answered(answers, if_none_match=f'"{key}"')[0], 304)
        self.assertEqual(self.answered(answers, if_none_match='"another"')[0], 200)

    def test_a_field_that_takes_longer_than_the_hold_is_answered_202_and_then_as_made(self) -> None:
        release = threading.Event()
        inner = Shader()

        def slow(model: Path, out_dir: Path) -> dict:
            release.wait(30)
            return inner(model, out_dir)

        answers = FieldAnswers(version=GSL, shader=slow, hold_seconds=0.05, retry_ms=250)
        status, body, _key = self.answered(answers)
        self.assertEqual((status, body), (202, {"state": "compiling", "retryMs": 250}))
        self.assertEqual(self.answered(answers)[0], 202)  # the same work, joined
        release.set()
        answers.hold_seconds = 30
        status, field, key = self.answered(answers)
        self.assertEqual((status, field["key"]), (200, key))
        self.assertEqual(inner.calls, 1)

    def test_a_model_gsl_refuses_is_a_400_in_gsl_s_words_kept_until_the_model_changes(self) -> None:
        shader = Shader(refuses="3:8: undefined identifier: nothing_named_this")
        answers = FieldAnswers(version=GSL, shader=shader, hold_seconds=30)
        status, body, key = self.answered(answers)
        self.assertEqual(status, 400)
        self.assertIn("nothing_named_this", body["error"])
        self.assertEqual(self.answered(answers)[0], 400)
        self.assertEqual(shader.calls, 1)

    def test_a_bug_is_a_400_that_is_not_kept_and_is_reported(self) -> None:
        crashes: list[BaseException] = []

        def broken(model: Path, out_dir: Path) -> dict:
            raise KeyError("region")

        answers = FieldAnswers(version=GSL, shader=broken, hold_seconds=30, on_crash=crashes.append)
        self.assertEqual(self.answered(answers)[0], 400)
        self.assertEqual(self.answered(answers)[0], 400)
        self.assertEqual(len(crashes), 2)

    def test_a_texture_is_the_file_gsl_wrote_for_this_key_and_no_other_name_is_read(self) -> None:
        answers = FieldAnswers(version=GSL, shader=Shader(), hold_seconds=30)
        self.assertIsNone(answers.texture(str(self.model), "noiseTex.bin"), "nothing before the field is made")
        self.answered(answers)
        found = answers.texture(str(self.model), "noiseTex.bin")
        self.assertIsNotNone(found)
        self.assertEqual(Path(found).read_bytes(), NOISE)
        for name in ("other.bin", "../payload.json", "payload.json", "", "noiseTex.bin/..", "/etc/hosts"):
            self.assertIsNone(answers.texture(str(self.model), name), name)

    def test_the_cache_keeps_the_fields_used_last_and_removes_the_rest(self) -> None:
        made = []
        with mock.patch.object(fields, "FIELDS_KEPT", 2):
            for at, radius in enumerate(("5.0", "6.0")):
                model = self.folder / f"ball{radius}.gsl"
                model.write_text(BALL.replace("8.0", radius), encoding="utf-8")
                inputs = fields.key(model, GSL())
                key = inputs[0]
                fields.keep(model, inputs, GSL(), Shader())
                os.utime(fields.folder(key), ns=(at * 10**9, at * 10**9))
                made.append(key)
            self.assertIsNotNone(fields.kept(made[0]), "read, the first is the one used last")
            model = self.folder / "ball7.gsl"
            model.write_text(BALL.replace("8.0", "7.0"), encoding="utf-8")
            inputs = fields.key(model, GSL())
            key = inputs[0]
            fields.keep(model, inputs, GSL(), Shader())
        self.assertEqual(sorted(entry.name for entry in fields.folder(key).parent.iterdir()), sorted([made[0], key]))

    def test_a_file_that_is_no_gsl_and_one_that_is_gone_are_refused(self) -> None:
        answers = FieldAnswers(version=GSL, shader=Shader(), hold_seconds=30)
        other = self.folder / "part.stl"
        other.write_bytes(b"solid")
        with self.assertRaisesRegex(ValueError, "a .gsl's"):
            answers.response(str(other))
        self.assertEqual(answers.response(str(self.folder / "gone.gsl"))[0], 404)


class FieldRoute(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name)
        self.model = self.folder / "ball.gsl"
        self.model.write_text(BALL, encoding="utf-8", newline="\n")
        places = mock.patch.dict("os.environ", {"CAD_CACHE_DIR": str(self.folder / "cache"),
                                                "CAD_STATE_DIR": str(self.folder / "state")})
        places.start()
        self.addCleanup(places.stop)
        app = router()
        self.shader = Shader()
        app.fields = FieldAnswers(version=GSL, shader=self.shader, hold_seconds=30)
        self.app = app
        server = handler_module.serve(app, "127.0.0.1", 0)
        self.port = server.server_address[1]
        app.port = self.port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, method: str, target: str, body: dict | None = None, headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, target, body=None if body is None else json.dumps(body).encode(),
                         headers={**({"x-cad-viewer": "1"} if method == "POST" else {}), **(headers or {})})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def opened(self, model: Path | None = None, kind: str = "gsl") -> str:
        status, _, body = self.request("GET", f"/api/documents?path={quote(str(model or self.model), safe='')}")
        self.assertEqual(status, 200, body[:400])
        reply = json.loads(body)
        self.assertEqual(reply["kind"], kind)
        return f"/api/documents/{reply['id']}"

    def test_a_gsl_model_opens_as_a_document_whose_field_and_file_are_read(self) -> None:
        api = self.opened()
        status, headers, body = self.request("GET", f"{api}/field")
        self.assertEqual(status, 200, body[:400])
        self.assertEqual(headers.get("content-type"), "application/json; charset=utf-8")
        field = json.loads(body)
        self.assertEqual(headers.get("etag"), f'"{field["key"]}"')
        self.assertIn("gsl_field_stub", field["code"])
        status, headers_304, body_304 = self.request("GET", f"{api}/field", headers={"if-none-match": headers["etag"]})
        self.assertEqual((status, headers_304.get("etag"), body_304), (304, headers["etag"], b""))
        status, _, source = self.request("GET", f"{api}/file?name=ball.gsl")
        self.assertEqual((status, source.decode()), (200, BALL))

    def test_a_texture_is_read_as_bytes_beside_the_field_and_another_name_is_a_404(self) -> None:
        api = self.opened()
        field = json.loads(self.request("GET", f"{api}/field")[2])
        name = field["textures"][0]["name"]
        status, headers, body = self.request("GET", f"{api}/field/textures/{name}")
        self.assertEqual((status, body), (200, NOISE))
        self.assertEqual(headers.get("content-type"), "application/octet-stream")
        self.assertEqual(self.request("GET", f"{api}/field/textures/payload.json")[0], 404)
        self.assertEqual(self.request("GET", f"{api}/field/textures/..%2Fpayload.json")[0], 404)

    def test_a_refused_model_is_a_400_that_says_why_and_how(self) -> None:
        self.shader.refuses = "3:8: undefined identifier: nothing_named_this"
        status, _, body = self.request("GET", f"{self.opened()}/field")
        self.assertEqual(status, 400)
        reply = json.loads(body)
        self.assertIn("nothing_named_this", reply["error"])
        self.assertTrue(reply.get("hint"))

    def test_a_shader_gsl_cannot_write_is_said_to_be_gsl_s_fault_not_the_model_s(self) -> None:
        self.shader.refuses = ("shader: WGSL to GLSL ES 3.00 (-61): error: invalid type for constructor component "
                               "at index [0]")
        status, _, body = self.request("GET", f"{self.opened()}/field")
        self.assertEqual(status, 400)
        reply = json.loads(body)
        self.assertIn("WGSL to GLSL", reply["error"])
        self.assertNotIn("fix the model", reply["hint"])
        self.assertIn("`cad inspect FILE`", reply["hint"])
        self.assertIn("`cad snapshot FILE OUT.png`", reply["hint"])

    def test_a_field_still_being_made_is_a_202_that_says_when_to_ask_again(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)

        def slow(model: Path, out_dir: Path) -> dict:
            release.wait(30)
            return Shader()(model, out_dir)

        self.app.fields = FieldAnswers(version=GSL, shader=slow, hold_seconds=0.05, retry_ms=250)
        status, _, body = self.request("GET", f"{self.opened()}/field")
        self.assertEqual((status, json.loads(body)), (202, {"state": "compiling", "retryMs": 250}))

    def test_a_gsl_model_reads_as_a_local_document_of_its_kind_and_a_gone_one_has_no_field(self) -> None:
        api = self.opened()
        status, _, body = self.request("GET", api)
        self.assertEqual(status, 200, body[:400])
        read = json.loads(body)
        self.assertEqual((read["kind"], read["files"][0]["name"]), ("gsl", "ball.gsl"))
        self.assertTrue(read["local"]["path"].endswith("/ball.gsl"), read["local"])  # a file of this computer's
        self.model.unlink()
        for route in ("field", "field/textures/noiseTex.bin"):
            status, _, body = self.request("GET", f"{api}/{route}")
            self.assertEqual(status, 404, route)
            self.assertTrue(json.loads(body)["hint"])

    def test_another_document_has_no_field(self) -> None:
        part = self.folder / "part.stl"
        part.write_bytes(b"solid p\nendsolid p\n")
        api = self.opened(part, "stl")
        for route in ("field", "field/textures/noiseTex.bin"):
            status, _, body = self.request("GET", f"{api}/{route}")
            self.assertEqual(status, 404, route)
            self.assertIn("has no field", json.loads(body)["hint"])
        self.assertEqual(self.shader.calls, 0)

    def test_a_gsl_that_cannot_run_here_is_said_as_such_held_and_never_a_crash(self) -> None:
        from cad._envs import integration_env

        crashes = []
        words = "omega-core has no wheel for Windows: cad[omega] installs on macOS and Linux alone"
        self.app.fields = FieldAnswers(hold_seconds=30, on_crash=crashes.append)
        with mock.patch.object(integration_env, "environment", side_effect=integration_env.Failed(words)) as made:
            api = self.opened()
            for _ in range(2):
                status, _, body = self.request("GET", f"{api}/field")
                self.assertEqual(status, 503, body[:400])
                reply = json.loads(body)
                self.assertEqual((reply["error"], reply["code"]), (words, "gsl_unavailable"))
                self.assertNotIn("fix the model", reply["hint"])
        self.assertEqual(made.call_count, 1, "held: gsl is not looked for again on the next request")
        self.assertEqual(crashes, [])
        self.assertFalse(any((fields.folder("x").parent).glob("*")), "nothing is kept of it")

    def test_the_kind_says_what_it_answers_and_another_route_names_them(self) -> None:
        status, _, body = self.request("GET", f"{self.opened()}/plot")
        self.assertEqual(status, 404)
        self.assertIn("field", json.loads(body).get("hint", "") + json.loads(body).get("error", ""))


@unittest.skipIf(os.name == "nt", "a session of its own is POSIX's; Windows stops the tree with taskkill")
class Stopped(unittest.TestCase):
    def test_a_program_that_outlives_its_time_is_stopped_with_what_it_started(self) -> None:
        import subprocess
        import sys

        run = fields.run

        with tempfile.TemporaryDirectory() as folder:
            told = Path(folder) / "grandchild.pid"
            # A child that starts a grandchild, as cad.omega._shader starts gsl, and neither ever ends.
            script = ("import subprocess, sys, time; "
                      "g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']); "
                      f"open({str(told)!r}, 'w').write(str(g.pid)); time.sleep(600)")
            with self.assertRaises(subprocess.TimeoutExpired):
                run([sys.executable, "-c", script], 5.0)
            grandchild = int(told.read_text(encoding="utf-8"))

            def gone() -> bool:
                try:
                    state = Path(f"/proc/{grandchild}/stat").read_text(encoding="utf-8").split(")")[-1].split()[0]
                    return state in ("Z", "X")
                except OSError:
                    try:
                        os.kill(grandchild, 0)
                    except ProcessLookupError:
                        return True
                    return False

            stopped = threading.Event()
            for _ in range(300):
                if gone():
                    stopped.set()
                    break
                stopped.wait(0.1)
            self.assertTrue(stopped.is_set(), "gsl's stand-in outlived its parent's timeout")


HAS_OMEGA = importlib.util.find_spec("omega_core") is not None


def _gsl_shades() -> bool:
    """Whether the ``gsl`` cad would run answers ``eval``'s ``shader``: asked once, of a request it must refuse."""
    if not HAS_OMEGA:
        return False
    try:
        import omega_core

        from cad.omega._program import find_gsl

        with omega_core.Session(program=str(find_gsl())) as session:
            try:
                session.request({"op": "shader", "code": "return 1.0;"})
            except omega_core.EvalError as error:
                return "target" in str(error)
    except Exception:  # noqa: BLE001 - no gsl to ask is no gsl that shades
        return False
    return False


@unittest.skipUnless(_gsl_shades(), "needs omega-core's gsl (cad[omega]: macOS and Linux)")
class Shades(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name)

    def test_gsl_writes_a_glsl_library_its_block_and_its_sliders_of_a_model(self) -> None:
        from cad.omega._shader import payload

        model = self.folder / "ball.gsl"
        model.write_text(BALL, encoding="utf-8")
        out = self.folder / "out"
        out.mkdir()
        found = payload(model, out)
        self.assertEqual(found["target"], "glsl-es300")
        self.assertIn("gsl_march(", found["code"])
        self.assertNotIn("#version", found["code"])
        self.assertEqual([(s["name"], s["value"], s["min"], s["max"], s["offset"]) for s in found["sliders"]],
                         [("r", 8, 2, 15, 4)])
        self.assertEqual(found["region"], [-20, -20, -20, 20, 20, 20])
        self.assertEqual(found["textures"], [])
        # What the page frames is the ball, not its @scene box; a radius is no count.
        self.assertEqual(found["boundsFrom"], "box")
        for low, high in zip(found["bounds"][:3], found["bounds"][3:]):
            self.assertAlmostEqual(low, -8, delta=0.1)
            self.assertAlmostEqual(high, 8, delta=0.1)
        self.assertFalse(found["sliders"][0]["integer"])

    def test_a_model_is_framed_by_its_own_box_else_by_its_scene(self) -> None:
        from cad.omega._shader import payload

        def framed(text: str) -> tuple[str, list | None]:
            model = self.folder / "framed.gsl"
            model.write_text(text, encoding="utf-8")
            out = self.folder / "out"
            out.mkdir(exist_ok=True)
            found = payload(model, out)
            return found["boundsFrom"], None if found["bounds"] is None else [round(v) for v in found["bounds"]]

        # A box declared on a shape that was moved: gsl's own, as declared.
        self.assertEqual(("box", [-4, -9, -9, 14, 9, 9]), framed(
            "@scene(40)\nball = sphere(8);\nmoved = transform.translate(ball, [5, 0, 0]);\n"
            "moved.box = [[-4, -9, -9], [14, 9, 9]];\nreturn moved;\n"))
        # One gsl infers from the primitives, far inside a large @scene.
        self.assertEqual(("box", [12, -8, -8, 28, 8, 8]),
                         framed("@scene(200)\nreturn transform.translate(sphere(8), [20, 0, 0]);\n"))
        # A field whose box gsl cannot bound: its @scene box, never what an evaluation of the field finds.
        self.assertEqual(("scene", None), framed("@scene(40)\nreturn min(length(p) - 8.0, sin(p.x) + 2.5);\n"))
        # A bare expression of a slider's value, whose box gsl infers as a point: that frames nothing, so its @scene box.
        self.assertEqual(("scene", None), framed("@scene(40)\n@range(2.0, 15.0)\nr = 8.0;\nreturn length(p) - r;\n"))
        # One that fills all space: its @scene box.
        self.assertEqual(("scene", None), framed("@scene(40)\nreturn sin(p.x) + sin(p.y) + sin(p.z);\n"))

    def test_each_body_is_named_short_and_a_slider_written_whole_is_a_count(self) -> None:
        from cad.omega._shader import payload

        model = self.folder / "two.gsl"
        model.write_text("@scene(60)\n@range(1, 6)\ncount = 3;\nhousing = length(p - [-12.0, 0.0, 0.0]) - 6.0;\n"
                         "pin = length(p - [12.0, 0.0, 0.0]) - count;\n"
                         "return housing, transform.translate(pin, [0.0, 0.0, 3.0]);\n", encoding="utf-8")
        out = self.folder / "out"
        out.mkdir()
        found = payload(model, out)
        self.assertEqual([body["name"] for body in found["bodies"]], ["housing", "pin"])
        self.assertEqual([(slider["name"], slider["integer"]) for slider in found["sliders"]], [("count", True)])

    def test_a_body_s_own_colour_and_material_are_functions_of_a_point_and_the_body_the_library_gains(self) -> None:
        from cad.omega._shader import payload

        model = self.folder / "tinted.gsl"
        model.write_text("@scene(40)\n@range(2.0, 8.0)\nr = 6.0;\nwarm = length(p - [-9.0, 0.0, 0.0]) - r;\n"
                         "warm.color = [r / 8.0, 0.25, 0.1];\nwarm.material = material.shinyPlastic;\n"
                         "cool = box([3.0, -6.0, -6.0], [15.0, 6.0, 6.0]);\ncool.color = color.teal;\n"
                         "return warm, cool;\n", encoding="utf-8")
        out = self.folder / "out"
        out.mkdir()
        found = payload(model, out)
        self.assertEqual(found["entry"], {"field": "gsl_field", "march": "gsl_march", "color": "cad_bodyColor",
                                          "material": "cad_bodyMaterial"})
        code = found["code"]
        # Each reads the slider the colour follows from the block, as gsl_field does, and hands gsl's function the body.
        color = code[code.index("vec4 cad_bodyColor(vec3 "):]
        self.assertRegex(color[:color.index("\n}")], r"return gsl_colorField\(\w+, _e\d+, cad_body, _e\d+\);")
        self.assertIn("_group_0_binding_0_fs.time", color[:color.index("\n}")])
        self.assertIn("gsl_material cad_bodyMaterial(vec3 ", code)

        # A model that gives no look gains nothing: the page wears its own colours.
        model.write_text(BALL, encoding="utf-8")
        plain = payload(model, out)
        self.assertEqual(plain["entry"], {"field": "gsl_field", "march": "gsl_march"})
        self.assertNotIn("cad_body", plain["code"])

    def test_the_look_is_asked_with_what_gsl_field_hands_its_shape_or_not_at_all(self) -> None:
        from cad.omega._shader import _looks

        library = ("vec4 gsl_colorField(vec3 p_2, float time_1, uint gsl_colorIdx, float a_1, highp sampler3D t_1) {\n"
                   "    return vec4(0.0);\n}\n\ngsl_shape gsl_field(vec3 p_4) {\n"
                   "    float _e3 = _group_0_binding_0_fs.time;\n    float _e6 = _group_0_binding_0_fs.a_;\n"
                   "    gsl_shape _e8 = sdShape(p_4, _e3, _e6, _group_0_binding_1_fs);\n    return _e8;\n}\n")
        added, named = _looks(library)
        self.assertEqual(named, {"color": "cad_bodyColor"})
        self.assertIn("return gsl_colorField(p_4, _e3, cad_body, _e6, _group_0_binding_1_fs);", added)
        # One whose colour takes other than what the field is handed is left to the page's colours, not guessed at.
        self.assertEqual(_looks(library.replace("float a_1, ", "")), ("", {}))
        self.assertEqual(_looks(library.replace("sdShape(", "otherShape(")), ("", {}))

    def test_a_model_gsl_refuses_is_refused_in_its_words(self) -> None:
        from cad.omega._shader import ShaderRefused, payload

        model = self.folder / "broken.gsl"
        model.write_text("@scene(40)\nreturn nothing_named_this(p);\n", encoding="utf-8")
        with self.assertRaisesRegex(ShaderRefused, "nothing_named_this"):
            payload(model, self.folder)


    def test_the_viewer_asks_gsl_in_a_process_of_its_own_and_keeps_its_whole_words(self) -> None:
        from cad.omega._shader import ShaderRefused

        model = self.folder / "ball.gsl"
        model.write_text(BALL, encoding="utf-8")
        out = self.folder / "out"
        out.mkdir()
        self.assertIn("gsl_march(", fields.shader(model, out)["code"])
        self.assertRegex(fields.version(), r"^gsl \d+\.\d+\.\d+ ")
        broken = self.folder / "broken.gsl"
        broken.write_text("@scene(40)\nreturn nothing_named_this(p);\n", encoding="utf-8")
        with self.assertRaisesRegex(ShaderRefused, r"\d+:\d+: undefined identifier: nothing_named_this"):
            fields.shader(broken, out)

    def test_the_viewers_process_imports_neither_omega_core_nor_a_kernel_for_a_field(self) -> None:
        model = self.folder / "ball.gsl"
        model.write_text(BALL, encoding="utf-8")
        script = ("import json, sys\n"
                  "from cad._viewer.fields import FieldAnswers\n"
                  "status, body, key = FieldAnswers(hold_seconds=240).response(sys.argv[1])\n"
                  "print(json.dumps({'status': status, 'key': key, 'code': json.loads(body)['code'][:0] if status == 200 "
                  "else body, 'loaded': sorted(name for name in ('omega_core', 'OCP', 'build123d') if name in sys.modules)}))\n")
        done = subprocess.run([sys.executable, "-c", script, str(model)], capture_output=True, text=True, timeout=300,
                              env={**os.environ, "CAD_CACHE_DIR": str(self.folder / "cache")}, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        found = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual((found["status"], found["loaded"]), (200, []), found)
        self.assertRegex(found["key"], r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
