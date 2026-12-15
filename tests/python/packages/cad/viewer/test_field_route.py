"""A GSL model's field, the pieces its page draws it from (``GET /api/derived``: ``field``, and each ``texture`` it
reads), against a real served router, and the rules of its making (``cad._documents.gsl``, ``cad._documents.field``).

A model is opened by its absolute path, as every file is (``GET /api/documents?path=``). Its field is what the page
draws it from: a shader library omega's ``gsl`` writes of it (stood in for here, except in ``Shades``, which runs a
``gsl`` that has the question), made by the one job of the document's version as every piece a page reads is, and
kept by the model's bytes and the bytes of what it imports, so an edit is another version's other field and the same
bytes are answered without asking ``gsl`` again. Every model is written fresh into a temporary folder; the cache is
the test's own (``CAD_CACHE_DIR``).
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
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from cad._documents import Made, Refused, Source, field, of
from cad._viewer import derived, making
from cad._viewer import handler as handler_module
from tests.python.packages.cad.viewer.test_derived_route import pieces
from tests.python.support.router import router

#: The ``gsl`` a field is written by, as ``field.version`` says it, stood in for.
GSL = lambda: "gsl 0.2.0 /stand-in/gsl"  # noqa: E731
BALL = "@scene(40)\n@range(2.0, 15.0)\nr = 8.0;\nball = length(p) - r;\nreturn ball;\n"
NOISE = bytes(range(256)) * 16


REAL_VERSION = field.version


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



class _Gsl(unittest.TestCase):
    """A model in a folder of its own, a cache of the test's own, and omega's gsl stood in for (``self.shader``)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(os.path.realpath(self._tmp.name))
        self.model = self.folder / "ball.gsl"
        self.model.write_text(BALL, encoding="utf-8", newline="\n")
        self.shader = Shader()
        for patch in (mock.patch.dict("os.environ", {"CAD_CACHE_DIR": str(self.folder / "cache"),
                                                     "CAD_STATE_DIR": str(self.folder / "state")}),
                      mock.patch.object(field, "version", GSL), mock.patch.object(field, "_gsl", None),
                      mock.patch.object(field, "shader", lambda model, out: self.shader(model, out))):
            patch.start()
            self.addCleanup(patch.stop)
        self.gsl = of("gsl")

    def source(self, model: Path | None = None) -> Source:
        model = model or self.model
        return Source(model, self.gsl.files(str(model)).version)

    def make(self, source: Source | None = None) -> Made:
        def no_reader(*_asked):  # pragma: no cover - never asked
            raise AssertionError("a field asks no reader")

        return self.gsl.make(source or self.source(), "draw", no_reader, print)


class FieldRules(_Gsl):
    def test_the_field_is_what_gsl_wrote_of_the_model_and_is_kept_by_its_bytes(self) -> None:
        source = self.source()
        made = self.make(source)
        key = made.claimed[source.version]
        self.assertRegex(key, r"^[0-9a-f]{64}$")
        self.assertEqual(made, Made(frozenset({"noiseTex.bin"}), {source.version: key}))
        found = json.loads(self.gsl.kept("field", source.version, made, None))
        self.assertEqual((found["schema"], found["key"], found["target"]), (1, key, "glsl-es300"))
        self.assertEqual(found["entry"], {"field": "gsl_field", "march": "gsl_march"})
        self.assertEqual(found["sliders"][0]["name"], "r")
        # A texture is named, never a path on this computer: the page reads it as a piece of its own.
        self.assertEqual(found["textures"], [{"uniform": "_group_0_binding_1_fs", "kind": "noise3d",
                                              "format": "rgba8unorm", "filter": "nearest", "size": [16, 16, 4],
                                              "name": "noiseTex.bin"}])
        # The same bytes are the same field, gsl not asked again: by this job, and by the next process's.
        self.assertEqual(self.make(source), made)
        self.assertEqual(self.shader.calls, 1)
        # An edit is another version, whose job writes another field; the version before is no longer the file's.
        self.model.write_text(BALL.replace("8.0", "9.0"), encoding="utf-8")
        self.assertTrue(self.make(source).stale)
        edited = self.source()
        self.assertNotEqual(edited.version, source.version)
        self.assertNotEqual(self.make(edited).claimed[edited.version], key)
        self.assertEqual(self.shader.calls, 2)

    def test_which_names_are_its_pieces_and_where_each_is_kept(self) -> None:
        source = self.source()
        self.assertEqual(self.gsl.pieces_made(), ("field", "texture"))
        self.assertTrue(self.gsl.whole())
        self.assertTrue(self.gsl.later(source, None, "field", source.version))
        self.assertFalse(self.gsl.later(source, None, "field", "another"))
        self.assertTrue(self.gsl.later(source, None, "texture", f"{source.version}/noiseTex.bin"))
        made = self.make(source)
        self.assertTrue(self.gsl.later(source, made, "texture", f"{source.version}/noiseTex.bin"))
        for name in (f"{source.version}/other.bin", "another/noiseTex.bin", "noiseTex.bin", f"{source.version}/"):
            self.assertFalse(self.gsl.later(source, made, "texture", name), name)
        self.assertFalse(self.gsl.later(source, made, "mesh", source.version))
        # Kept by what the job says the version's field is kept by; a texture only by a name the field gives.
        self.assertEqual(self.gsl.kept("texture", f"{source.version}/noiseTex.bin", made, None), NOISE)
        for name in ("payload.json", "../payload.json", "nope.bin", ""):
            self.assertIsNone(self.gsl.kept("texture", f"{source.version}/{name}", made, None), name)
        self.assertIsNone(self.gsl.kept("field", source.version, None, None))
        self.assertIsNone(self.gsl.kept("field", "another", made, None))
        # What a backend that packs them lists: the field, then each texture, by the names a page asks by.
        store = derived.Store()
        self.assertEqual([(kind, name, None if data is None else len(data))
                          for kind, name, data in self.gsl.pieces(source, "sha", made, "draw", store)],
                         [("field", "sha", len(self.gsl.kept("field", source.version, made, None))),
                          ("texture", "sha/noiseTex.bin", len(NOISE))])

    def test_a_file_the_model_reads_and_the_gsl_that_writes_it_are_parts_of_its_version_and_its_key(self) -> None:
        self.model.write_text('@scene(40)\nimportWarp(0, "solved.json");\nimportMesh 0 "scan.stl";\n'
                              'return bvhSdf(0);\n', encoding="utf-8")
        seen = [self.source()]
        keys = [self.make(seen[-1]).claimed[seen[-1].version]]
        for name, data in (("scan.stl", b"one"), ("solved.json", b"{}")):
            (self.folder / name).write_bytes(data)
            seen.append(self.source())
            keys.append(self.make(seen[-1]).claimed[seen[-1].version])
        self.assertEqual(len({source.version for source in seen}), 3)
        with mock.patch.object(field, "_gsl", "gsl 0.2.1 /stand-in/gsl"):
            keys.append(self.make(seen[-1]).claimed[seen[-1].version])
        self.assertEqual(len(set(keys)), 4)
        self.assertEqual(self.shader.calls, 4)

    def test_a_model_saved_while_gsl_writes_its_field_is_a_version_the_file_is_no_longer_in(self) -> None:
        inner = self.shader

        def saved_meanwhile(model: Path, out_dir: Path) -> dict:
            if inner.calls == 0:
                model.write_text(BALL.replace("8.0", "11.0"), encoding="utf-8")
            return inner(model, out_dir)

        source = self.source()
        with mock.patch.object(field, "shader", saved_meanwhile):
            self.assertTrue(self.make(source).stale)
            self.assertEqual(inner.calls, 1)
            self.assertFalse(any(field.folder("x").parent.glob("*")), "what gsl wrote of the bytes before is not kept")
            saved = self.source()
            made = self.make(saved)
        self.assertEqual(made.claimed[saved.version], field.key(self.model, GSL())[0])
        self.assertEqual(inner.calls, 2)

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

        sources = [self.source(), self.source(other)]
        with mock.patch.object(field, "shader", together), ThreadPoolExecutor(2) as workers:
            first, second = workers.map(self.make, sources)
        keys = [first.claimed[sources[0].version], second.claimed[sources[1].version]]
        self.assertEqual(keys[0], keys[1])
        texture = self.gsl.kept("texture", f"{sources[1].version}/noiseTex.bin", second, None)
        self.assertEqual(json.loads(field.kept(keys[0]))["code"], texture.decode("utf-8"))

    def test_a_model_gsl_refuses_is_refused_in_gsl_s_words_and_a_shader_it_cannot_write_is_its_own_fault(self) -> None:
        self.shader.refuses = "3:9: undefined identifier: q"
        with self.assertRaises(Refused) as refused:
            self.make()
        self.assertEqual((refused.exception.error, refused.exception.code, refused.exception.again),
                         ("3:9: undefined identifier: q", None, None))
        self.assertIn("cad run gsl compile", refused.exception.hint)
        self.shader.refuses = "gsl compiled the model but its WGSL to GLSL step failed: unsupported"
        with self.assertRaises(Refused) as refused:
            self.make()
        self.assertIn("a fault in gsl, not in the model", refused.exception.hint)
        self.assertNotIn("fix the model", refused.exception.hint)

    def test_a_gsl_that_cannot_run_here_is_said_as_such_to_be_asked_again_in_a_while(self) -> None:
        from cad._envs import integration_env

        words = "omega-core has no wheel for Windows: cad[omega] installs on macOS and Linux alone"
        with mock.patch.object(field, "version", REAL_VERSION), \
                mock.patch.object(integration_env, "environment", side_effect=integration_env.Failed(words)):
            with self.assertRaises(Refused) as refused:
                self.make()
        self.assertEqual((refused.exception.error, refused.exception.code, refused.exception.again,
                          refused.exception.integration),
                         (words, "gsl_unavailable", field.UNAVAILABLE_SECONDS, "omega"))
        # Why it cannot be made on this install is the integration its artifact names, and how that is installed.
        self.assertEqual(refused.exception.hint,
                         "this is not the file's fault: its field is made by cad's omega integration (cad[omega]), "
                         "which cannot run on this install, as the error says")
        self.assertEqual({each.kind: each.integration for each in self.gsl.artifacts()},
                         {"field": "omega", "texture": "omega"})
        self.assertFalse(any(field.folder("x").parent.glob("*")), "nothing is kept of it")

    def test_the_cache_keeps_the_fields_used_last_and_removes_the_rest(self) -> None:
        made = []
        with mock.patch.object(field, "FIELDS_KEPT", 2):
            for at, radius in enumerate(("5.0", "6.0")):
                model = self.folder / f"ball{radius}.gsl"
                model.write_text(BALL.replace("8.0", radius), encoding="utf-8")
                inputs = field.key(model, GSL())
                key = inputs[0]
                field.keep(model, inputs, GSL(), Shader())
                os.utime(field.folder(key), ns=(at * 10**9, at * 10**9))
                made.append(key)
            self.assertIsNotNone(field.kept(made[0]), "read, the first is the one used last")
            model = self.folder / "ball7.gsl"
            model.write_text(BALL.replace("8.0", "7.0"), encoding="utf-8")
            inputs = field.key(model, GSL())
            key = inputs[0]
            field.keep(model, inputs, GSL(), Shader())
        self.assertEqual(sorted(entry.name for entry in field.folder(key).parent.iterdir()), sorted([made[0], key]))


class FieldRoute(_Gsl):
    """The field read as a page reads it: ``GET /api/derived`` of the document and the version its read says."""

    def setUp(self) -> None:
        super().setUp()
        wait = mock.patch.object(making, "WAIT_SECONDS", 30.0)
        wait.start()
        self.addCleanup(wait.stop)
        app = router()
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
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            conn.request(method, target, body=None if body is None else json.dumps(body).encode(),
                         headers={**({"x-cad-viewer": "1"} if method == "POST" else {}), **(headers or {})})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def opened(self, model: Path | None = None, kind: str = "gsl") -> dict:
        status, _, body = self.request("GET", f"/api/documents?path={quote(str(model or self.model), safe='')}")
        self.assertEqual(status, 200, body[:400])
        reply = json.loads(body)
        self.assertEqual(reply["kind"], kind)
        return reply

    def read(self, document: dict, kind: str, *idents: str, version: str | None = None):
        named = "".join(f"&id={quote(ident, safe='')}" for ident in idents)
        return self.request("GET", f"/api/derived?kind={kind}{named}&doc={document['id']}"
                                   f"&version={quote(version or document['version'], safe='')}")

    def test_a_gsl_model_opens_as_a_document_whose_field_and_file_are_read(self) -> None:
        document = self.opened()
        self.assertEqual([each["name"] for each in document["files"]], ["ball.gsl"])
        self.assertEqual(document["local"]["path"], str(self.model).replace("\\", "/"))
        status, headers, body = self.read(document, "field", document["version"])
        self.assertEqual(status, 200, body[:400])
        (found,) = pieces(body, 1)
        payload = json.loads(found)
        self.assertEqual((payload["schema"], payload["target"], payload["textures"][0]["name"]),
                         (1, "glsl-es300", "noiseTex.bin"))
        self.assertEqual(payload["key"], field.key(self.model, GSL())[0])
        # Asked again it is the same bytes, gsl asked once.
        self.assertEqual(pieces(self.read(document, "field", document["version"])[2], 1), [found])
        self.assertEqual(self.shader.calls, 1)
        status, _, source = self.request("GET", f"/api/documents/{document['id']}/file?name=ball.gsl")
        self.assertEqual((status, source.decode("utf-8")), (200, BALL))

    def test_a_texture_is_a_piece_by_the_name_the_field_gives_it_and_another_name_is_none(self) -> None:
        document = self.opened()
        version = document["version"]
        self.assertEqual(pieces(self.read(document, "field", version)[2], 1)[0][:1], b"{")
        status, _, body = self.read(document, "texture", f"{version}/noiseTex.bin", f"{version}/payload.json",
                                    f"{version}/nope.bin", "another/noiseTex.bin")
        self.assertEqual(status, 200, body[:400])
        self.assertEqual(pieces(body, 4), [NOISE, None, None, None])

    def test_an_edit_is_another_version_whose_field_is_made_and_the_one_before_is_none(self) -> None:
        before = self.opened()
        self.assertEqual(len(pieces(self.read(before, "field", before["version"])[2], 1)[0]) > 0, True)
        self.model.write_text(BALL.replace("8.0", "9.0"), encoding="utf-8")
        after = self.opened()
        self.assertNotEqual(after["version"], before["version"])
        # A page that still holds the version before reads none of it: nothing is made of a version the file left.
        self.assertEqual(pieces(self.read(before, "field", before["version"])[2], 1), [None])
        self.assertEqual(self.shader.calls, 1)
        found = json.loads(pieces(self.read(after, "field", after["version"])[2], 1)[0])
        self.assertEqual(found["key"], field.key(self.model, GSL())[0])
        self.assertEqual(self.shader.calls, 2)

    def test_a_field_still_being_made_is_left_for_later_and_then_answered(self) -> None:
        release = threading.Event()
        inner = self.shader

        def slow(model: Path, out_dir: Path) -> dict:
            release.wait(30)
            return inner(model, out_dir)

        document = self.opened()
        with mock.patch.object(field, "shader", slow), mock.patch.object(making, "WAIT_SECONDS", 0.05):
            for _ in range(2):  # every read of it joins the one job
                status, _, body = self.read(document, "field", document["version"])
                self.assertEqual((status, pieces(body, 1)), (200, [derived.LATER]))
            release.set()
            deadline = time.monotonic() + 30
            while pieces(self.read(document, "field", document["version"])[2], 1) == [derived.LATER]:
                self.assertLess(time.monotonic(), deadline, "the field was never made")
                time.sleep(0.02)
        self.assertEqual(json.loads(pieces(self.read(document, "field", document["version"])[2], 1)[0])["schema"], 1)
        self.assertEqual(inner.calls, 1)

    def test_a_refused_model_is_a_422_that_says_why_and_how_until_it_changes(self) -> None:
        self.shader.refuses = "3:9: undefined identifier: q"
        document = self.opened()
        for _ in range(2):
            status, _, body = self.read(document, "field", document["version"])
            self.assertEqual(status, 422, body[:400])
            reply = json.loads(body)
            self.assertEqual(reply["error"], "3:9: undefined identifier: q")
            self.assertIn("cad run gsl compile", reply["hint"])
            self.assertNotIn("code", reply)
            self.assertNotIn("integration", reply)
        self.assertEqual(self.shader.calls, 1, "kept until the model changes")

    def test_a_gsl_that_cannot_run_here_is_said_as_such_held_a_while_and_asked_again_after(self) -> None:
        words = "omega-core has no wheel for Windows: cad[omega] installs on macOS and Linux alone"
        looked = []

        def unavailable() -> str:
            looked.append(1)
            raise field.Unavailable(words)

        document = self.opened()
        with mock.patch.object(field, "version", unavailable):
            for _ in range(2):
                status, _, body = self.read(document, "field", document["version"])
                self.assertEqual(status, 422, body[:400])
                reply = json.loads(body)
                self.assertEqual((reply["error"], reply["code"], reply["integration"]),
                                 (words, "gsl_unavailable", "omega"))
                self.assertIn("cad's omega integration (cad[omega])", reply["hint"])
                self.assertNotIn("fix the model", reply["hint"])
            self.assertEqual(len(looked), 1, "held: gsl is not looked for again on the next read")
            with mock.patch.object(field, "UNAVAILABLE_SECONDS", 0.0):
                self.model.write_text(BALL.replace("8.0", "9.5"), encoding="utf-8")
                again = self.opened()
                for _ in range(2):
                    self.assertEqual(self.read(again, "field", again["version"])[0], 422)
            self.assertEqual(len(looked), 3, "a refusal that is not the model's is asked again once its time is up")

    def test_another_document_has_no_field_and_the_field_routes_are_gone(self) -> None:
        other = self.folder / "notes.dxf"
        other.write_text("0\nEOF\n", encoding="utf-8")
        document = self.opened(other, kind="dxf")
        status, _, body = self.read(document, "field", document["version"])
        self.assertEqual((status, pieces(body, 1)), (200, [None]))
        gsl = self.opened()
        for route in ("field", "field/textures/noiseTex.bin"):
            status, _, body = self.request("GET", f"/api/documents/{gsl['id']}/{route}")
            self.assertEqual(status, 404, body[:300])
        status, _, body = self.read(gsl, "structure", "x")
        self.assertEqual((status, pieces(body, 1)), (200, [None]))


@unittest.skipIf(os.name == "nt", "a session of its own is POSIX's; Windows stops the tree with taskkill")
class Stopped(unittest.TestCase):
    def test_a_program_that_outlives_its_time_is_stopped_with_what_it_started(self) -> None:
        import subprocess
        import sys

        run = field.run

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
        self.assertIn("gsl_march(", field.shader(model, out)["code"])
        self.assertRegex(field.version(), r"^gsl \d+\.\d+\.\d+ ")
        broken = self.folder / "broken.gsl"
        broken.write_text("@scene(40)\nreturn nothing_named_this(p);\n", encoding="utf-8")
        with self.assertRaisesRegex(ShaderRefused, r"\d+:\d+: undefined identifier: nothing_named_this"):
            field.shader(broken, out)

    def test_the_process_that_asks_imports_neither_omega_core_nor_a_kernel_for_a_field(self) -> None:
        model = self.folder / "ball.gsl"
        model.write_text(BALL, encoding="utf-8")
        script = ("import json, sys\n"
                  "from pathlib import Path\n"
                  "from cad._documents import Made, Source, of\n"
                  "gsl = of('gsl')\n"
                  "version = gsl.files(sys.argv[1]).version\n"
                  "made = gsl.make(Source(Path(sys.argv[1]), version), 'draw', None, print)\n"
                  "body = gsl.kept('field', version, made, None)\n"
                  "loaded = sorted(name for name in ('omega_core', 'nanocct', 'build123d') if name in sys.modules)\n"
                  "print(json.dumps({'key': json.loads(body)['key'], 'claimed': made.claimed[version], "
                  "'loaded': loaded}))\n")
        done = subprocess.run([sys.executable, "-c", script, str(model)], capture_output=True, text=True, timeout=300,
                              env={**os.environ, "CAD_CACHE_DIR": str(self.folder / "cache")}, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        found = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(found["loaded"], [], found)
        self.assertRegex(found["key"], r"^[0-9a-f]{64}$")
        self.assertEqual(found["claimed"], found["key"])


if __name__ == "__main__":
    unittest.main()
