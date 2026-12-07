"""The machine's runner (apps/hosted/builder/runner.py), on this checkout's `cad`, in a temporary folder: no container.

The runner runs as the machine runs it, a process of its own on a port, its builds and reads in a working folder of
the test's, with an engine, a state and a cache folder of the test's own. Every request is the tar the service sends,
and every answer the tar it reads.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tarfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from tests.python.support.paths import REPO_ROOT, SOURCE_PATH
from tests.python.support.tmp_root import temporary_directory

RUNNER = REPO_ROOT / "apps" / "hosted" / "builder" / "runner.py"
# What names the meshes the image's library makes, as the image carries it (`regenerate.py` makes it).
PIECES_FILE = REPO_ROOT / "apps" / "hosted" / "builder" / "pieces.generated.json"

BRACKET = """\
import build123d as bd
from cad import step, xbf


@xbf
@step
def bracket():
    body = bd.Box(40, 20, 6) - bd.Cylinder(4, 6)
    body.label = "bracket"
    return body


if __name__ == "__main__":
    bracket()
    with open("notes.txt", "w") as notes:
        notes.write("not a document")
"""

HOLDER = """\
import build123d as bd
from cad import step, xbf


@xbf
def holder():
    motor = step.read("parts/motor.step")
    return bd.Compound([motor, bd.Pos(0, 0, 10) * bd.Box(10, 10, 2)])


if __name__ == "__main__":
    holder()
"""

BAD = """\
import build123d as bd
from cad import xbf


@xbf
def bad():
    return bd.Box(0, 60, 5)


if __name__ == "__main__":
    bad()
"""

AWAY = """\
import build123d as bd
from cad import step, xbf


@xbf("../../climbs.xbf")
def climbs():
    return bd.Box(10, 10, 10)


@xbf("FAR")
def far():
    return bd.Box(20, 10, 10)


@xbf
def near():
    return bd.Box(30, 10, 10)


@xbf
@step("../../spare.step")
def spare():
    return bd.Box(40, 10, 10)


if __name__ == "__main__":
    climbs()
    far()
    near()
    spare()
"""

# A model that fails, its .xbf declared outside the project: it writes nothing, there or anywhere.
FAILS_AWAY = BAD.replace("@xbf\n", '@xbf("../../bad.xbf")\n')

# A plate and its two pegs: one document, its parts' meshes for a page.
PEGS = """\
import build123d as bd
from cad import xbf


@xbf
def pegs():
    block = bd.Box(40, 20, 6)
    block.label = "block"
    peg = bd.Pos(0, 0, 8) * bd.Cylinder(3, 10)
    peg.label = "peg"
    wide = bd.Pos(12, 0, 8) * bd.Cylinder(5, 10)
    wide.label = "wide"
    return bd.Compound(children=[block, peg, wide], label="pegs")


if __name__ == "__main__":
    pegs()
"""

# The module a page that reads the machine's pieces runs, as the image's manifest names it.
PRODUCER = "5e" * 32

SLOW = """\
import time

from cad import xbf


@xbf
def slow():
    time.sleep(120)


if __name__ == "__main__":
    slow()
"""


def tar(request: dict, files: dict[str, bytes] | None = None) -> bytes:
    """A request as the service sends one: `request.json`, then each file at `in/<name>`."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name, data in [("request.json", json.dumps(request).encode())] + [
                (f"in/{name}", data) for name, data in (files or {}).items()]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def untar(body: bytes) -> tuple[dict, dict[str, bytes]]:
    """An answer: its report, and each file at its name."""
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:") as archive:
        members = archive.getmembers()
        assert members[0].name == "report.json", members[0].name
        report = json.loads(archive.extractfile(members[0]).read())
        files = {member.name.removeprefix("out/"): archive.extractfile(member).read() for member in members[1:]}
    return report, files


def processes(runtime: Path, command: bytes = b"") -> list[int]:
    """The processes started with `runtime` as their engine's folder (whose command holds `command`) that still run."""
    marker = f"CAD_RUNTIME_DIR={runtime}".encode()
    found = []
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            if marker in (entry / "environ").read_bytes().split(b"\0") and command in (entry / "cmdline").read_bytes():
                status = (entry / "stat").read_text(encoding="utf-8")
                if status[status.rfind(")") + 2:][:1] != "Z":
                    found.append(int(entry.name))
        except OSError:
            continue
    return found


def start_runner(root: Path) -> tuple[subprocess.Popen[str], dict[str, str], str]:
    """The runner started as the machine starts it, on a free port, its folders under `root`: the process, its
    environment and its address."""
    env = {**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_RUNTIME_DIR": str(root / "engine"),
           "CAD_STATE_DIR": str(root / "state"), "CAD_CACHE_DIR": str(root / "cache"),
           "CAD_UPDATE_CHECK": "0", "CAD_TELEMETRY": "0"}
    manifest = root / "libcad-manifest.json"
    manifest.write_text(json.dumps({"module": {"wasm": "libcad.wasm", "sha256": PRODUCER, "bytes": 1}}), encoding="utf-8")
    # An image names its wheel's meshes and structures; this checkout's library names its own
    # (`cad._internal.pieces.makers`), which the runner here is given as its image's.
    from cad._internal.pieces import makers

    named = root / "pieces.json"
    named.write_text(json.dumps(makers()), encoding="utf-8")
    runner = subprocess.Popen(
        [sys.executable, str(RUNNER), "--host", "127.0.0.1", "--port", "0", "--work", str(root / "work"),
         "--scratch", str(root / "runner"), "--producer", str(manifest), "--pieces", str(named)], env=env,
        stdout=subprocess.PIPE, text=True)
    line = runner.stdout.readline()
    return runner, env, f"http://127.0.0.1:{int(line.split()[-1])}"


class RunnerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = temporary_directory(prefix="runner-")
        root = Path(cls.folder.name)
        cls.work = root / "work"
        cls.runtime = root / "engine"
        cls.runner, cls.env, cls.base = start_runner(root)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.runner.terminate()
        cls.runner.wait(timeout=30)
        cls.runner.stdout.close()
        subprocess.run([sys.executable, "-m", "cad._cli", "stop"], env=cls.env, capture_output=True, timeout=120,
                       check=False)
        cls.folder.cleanup()

    def post(self, path: str, body: bytes) -> tuple[int, bytes]:
        request = urllib.request.Request(f"{self.base}{path}", data=body, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=300) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def build(self, module: str, files: dict[str, bytes], **request) -> tuple[dict, dict[str, bytes]]:
        status, body = self.post("/run", tar({"module": module, "seconds": 120, "max_bytes": 1 << 28, **request},
                                             files))
        self.assertEqual(status, 200, body[:500])
        return untar(body)

    def engine_processes(self) -> list[int]:
        """The engine's processes of this test's runtime folder that still run."""
        return processes(self.runtime, b"cad._engine")

    def test_health(self) -> None:
        with urllib.request.urlopen(f"{self.base}/health", timeout=30) as answer:
            self.assertEqual(json.loads(answer.read()), {"ok": True, "busy": False})

    def test_a_build_answers_its_models_and_the_documents_it_wrote(self) -> None:
        report, files = self.build("parts/bracket.py", {"parts/bracket.py": BRACKET.encode()})
        self.assertIsNone(report["error"], report["stderr"])
        self.assertEqual(report["exit"], 0)
        [model] = report["models"]
        self.assertEqual(model["model"], "parts/bracket.py::bracket")
        self.assertEqual((model["ok"], model["state"], model["xbf"], model["error"]),
                         (True, "built", "parts/bracket.xbf", None))
        self.assertRegex(model["line"], r"^built parts/bracket\.py::bracket (cold|warm) in ")
        self.assertEqual(model["summary"], {"parts": 1, "bounds_mm": [40.0, 20.0, 6.0], "joints": 0, "sequences": 0,
                                            "warnings": 0})
        self.assertEqual(model["files"], ["parts/bracket.xbf", "parts/bracket.step"])
        self.assertEqual(model["sources"], ["parts/bracket.py"])
        # The documents it wrote, each in the answer; anything else by name alone.
        self.assertEqual(sorted(files), ["parts/bracket.step", "parts/bracket.xbf"])
        self.assertEqual({(output["name"], output["kind"], output["bytes"], output["sha256"]) for output in report["outputs"]},
                         {(name, name.rsplit(".", 1)[1], len(data), hashlib.sha256(data).hexdigest())
                          for name, data in files.items()})
        self.assertEqual(report["left_out"], [{"name": "notes.txt", "reason": "kind"}])
        self.assertNotIn(str(self.work), report["stdout"] + report["stderr"] + model["line"])

        # Run again with what it wrote placed: the model's key holds, so it takes its .xbf, and writes nothing new.
        again, written = self.build("parts/bracket.py", {"parts/bracket.py": BRACKET.encode(), **files})
        self.assertEqual(again["models"][0]["state"], "cached")
        self.assertTrue(again["warm"])
        self.assertEqual(written, {})

        # An input is read where it is placed, and is named among the model's sources.
        holder, written = self.build("parts/holder.py", {"parts/holder.py": HOLDER.encode(),
                                                         "parts/motor.step": files["parts/bracket.step"]})
        self.assertIsNone(holder["error"], holder["stderr"])
        self.assertEqual(holder["models"][0]["sources"], ["parts/holder.py", "parts/motor.step"])
        self.assertEqual(sorted(written), ["parts/holder.xbf"])

        # The reads: the command's JSON, and the files it wrote.
        status, body = self.post("/verb", tar({"argv": ["export", "parts/bracket.xbf", ".out/bracket.stl", "--json"],
                                               "seconds": 120}, {"parts/bracket.xbf": files["parts/bracket.xbf"]}))
        self.assertEqual(status, 200)
        read, out = untar(body)
        self.assertEqual((read["exit"], read["json"]["ok"], read["error"]), (0, True, None))
        self.assertEqual(read["json"]["files"][0]["path"], ".out/bracket.stl")
        self.assertEqual(list(out), [".out/bracket.stl"])
        self.assertTrue(out[".out/bracket.stl"].startswith(b"solid") or len(out[".out/bracket.stl"]) > 84)
        status, body = self.post("/verb", tar({"argv": ["inspect", "parts/bracket.xbf", "--json"]},
                                              {"parts/bracket.xbf": files["parts/bracket.xbf"]}))
        read, out = untar(body)
        self.assertEqual((read["exit"], read["json"]["summary"]["bounds"]["size"], out), (0, [40.0, 20.0, 6.0], {}))
        # A refusal of the command's own is its JSON and its exit.
        status, body = self.post("/verb", tar({"argv": ["inspect", "nothere.xbf", "--json"]}))
        read, _ = untar(body)
        self.assertEqual((read["exit"], read["json"]["reason"]), (2, "not_found"))

    def test_a_failed_model_says_its_error_and_its_frames(self) -> None:
        report, files = self.build("parts/bad.py", {"parts/bad.py": BAD.encode()})
        self.assertEqual((report["exit"], report["error"]["reason"], files), (1, "failed", {}))
        [model] = report["models"]
        self.assertEqual((model["ok"], model["state"], model["summary"]), (False, "failed", None))
        self.assertEqual(model["error"]["kernel_call"], "Solid.make_box(0, 60, 5)")
        self.assertEqual(model["error"]["type"], "Standard_DomainError")
        self.assertIn({"file": "parts/bad.py", "line": 7, "function": "bad"}, model["error"]["frames"])

    def test_a_file_the_build_reads_and_was_not_given_is_named(self) -> None:
        report, _ = self.build("parts/holder.py", {"parts/holder.py": HOLDER.encode()})
        self.assertEqual(report["error"]["reason"], "failed")
        self.assertEqual(report["missing"], ["parts/motor.step"])

    def test_a_header_that_asks_for_packages_is_refused_before_anything_runs(self) -> None:
        module = '# /// script\n# dependencies = ["cad[build123d]", "numpy-stl>=3"]\n# ///\n' + BRACKET
        report, files = self.build("bracket.py", {"bracket.py": module.encode()})
        self.assertEqual((report["exit"], report["models"], files), (None, [], {}))
        self.assertEqual(report["error"]["reason"], "failed")
        self.assertIn("numpy-stl>=3", report["error"]["message"])
        self.assertNotIn("cad[build123d]", report["error"]["message"])

    def test_a_model_whose_file_is_written_outside_the_project_says_it_is_not_kept(self) -> None:
        far = Path(self.folder.name) / "elsewhere" / "far.xbf"
        report, files = self.build("parts/away.py", {"parts/away.py": AWAY.replace("FAR", str(far)).encode()})
        self.assertIsNone(report["error"], report["stderr"])
        self.assertTrue(far.exists())
        self.assertEqual(sorted(files), ["parts/near.xbf", "parts/spare.xbf"])
        said = {model["model"]: model for model in report["models"]}
        for name in ("climbs", "far"):
            model = said[f"parts/away.py::{name}"]
            self.assertEqual((model["ok"], model["xbf"]), (True, None))
            self.assertEqual(model["notice"], f"parts/away.py::{name}'s file was written outside the project and is "
                                              "not kept: give it a path inside the project, or none")
        self.assertEqual((said["parts/away.py::near"]["xbf"], said["parts/away.py::near"]["notice"]),
                         ("parts/near.xbf", None))
        # Its .xbf kept, a file derived from it written outside: the model's own document is kept, and nothing is said.
        spare = said["parts/away.py::spare"]
        self.assertEqual((spare["ok"], spare["xbf"], spare["files"], spare["notice"]),
                         (True, "parts/spare.xbf", ["parts/spare.xbf"], None))

    def test_a_failed_model_whose_file_was_declared_outside_says_nothing_of_it(self) -> None:
        report, files = self.build("parts/bad.py", {"parts/bad.py": FAILS_AWAY.encode()})
        self.assertEqual((report["error"]["reason"], files), ("failed", {}))
        [model] = report["models"]
        self.assertEqual((model["ok"], model["xbf"], model["notice"]), (False, None, None))

    def test_a_build_asked_for_its_pieces_answers_what_a_page_reads_of_each_xbf_it_kept(self) -> None:
        import gzip

        from cad._engine.giving import page_pieces

        files = {"parts/pegs.py": PEGS.encode()}
        report, sent = self.build("parts/pegs.py", files, pieces={"held": [], "max_bytes": 1 << 26})
        self.assertIsNone(report["error"], report["stderr"])
        xbf = sent["parts/pegs.xbf"]
        made = Path(self.folder.name) / "pegs.xbf"
        made.write_bytes(xbf)
        version = hashlib.sha256(xbf).hexdigest()
        expected = [(kind, ident, data) for kind, ident, data in page_pieces(made, version)]
        self.assertEqual([kind for kind, _ident, _data in expected], ["structure", "mesh", "mesh", "mesh"])
        self.assertEqual(expected[0][1], f"xbf:{version}:pegs", "named as a page names the file's structure")
        [document] = report["pieces"]["documents"]
        self.assertEqual(report["pieces"]["producer"], PRODUCER)
        from cad._internal.pieces import makers

        self.assertEqual({key: report["pieces"][key] for key in ("mesher", "structurer")}, makers())
        self.assertEqual((document["name"], document["sha256"], document["complete"]), ("parts/pegs.xbf", version, True))
        self.assertEqual([(piece["kind"], piece["id"]) for piece in document["pieces"]],
                         [(kind, ident) for kind, ident, _data in expected])
        for piece, (_kind, _ident, data) in zip(document["pieces"], expected):
            member = sent[piece["entry"]]
            self.assertEqual(gzip.decompress(member), data)
            self.assertEqual((piece["bytes"], piece["sha256"], piece["stored"]),
                             (len(data), hashlib.sha256(data).hexdigest(), len(member)))
        self.assertEqual(sorted(sent), sorted(["parts/pegs.xbf"] + [piece["entry"] for piece in document["pieces"]]))
        # An image that names its meshes or its structures otherwise than the process that makes them sends none of a
        # document's: a checkout's process names its own library's, never the wheel's the image names.
        from cad._engine.render.kept import mesher_folder, structurer_folder
        from cad._engine.render.stills import _wheel

        own = makers()
        if not _wheel():
            self.assertNotEqual(own, {"mesher": mesher_folder("native"), "structurer": structurer_folder()})
        output = {"name": "parts/pegs.xbf", "sha256": version}
        (self.work / "parts").mkdir(exist_ok=True)
        (self.work / "parts" / "pegs.xbf").write_bytes(xbf)
        for named in ({**own, "mesher": "0" * 20}, {**own, "structurer": "0" * 20},
                      {"mesher": mesher_folder("native"), "structurer": structurer_folder()} if not _wheel() else {}):
            runner = runner_module().Runner(self.work, sys.executable, Path(self.folder.name) / "other", PRODUCER, named)
            runner.spool = io.BytesIO()
            self.assertIsNone(runner.collect(output, [], 0, 120.0))
        # Nor of a file not the one the report says, or one reached through a symbolic link.
        runner = runner_module().Runner(self.work, sys.executable, Path(self.folder.name) / "other", PRODUCER, own)
        runner.spool = io.BytesIO()
        self.assertIsNone(runner.collect({**output, "sha256": "0" * 64}, [], 0, 120.0))
        (self.work / "parts" / "link.xbf").symlink_to(self.work / "parts" / "pegs.xbf")
        self.assertIsNone(runner.collect({**output, "name": "parts/link.xbf"}, [], 0, 120.0))
        lines, complete = runner.collect(output, [], 0, 120.0)
        self.assertEqual(([(line["kind"], line["id"]) for line in lines], complete),
                         ([(kind, ident) for kind, ident, _data in expected], True))

        # Built again, warm: the meshes the service holds are named, not sent; a document whose members would pass
        # what is left of the bytes has none; a build that asks for none, as an earlier service's, gets none.
        files["parts/pegs.py"] = PEGS.replace("Cylinder(5, 10)", "Cylinder(6, 10)").encode()
        held = [ident for kind, ident, _data in expected[1:]]
        report, sent = self.build("parts/pegs.py", files, pieces={"held": held, "max_bytes": 1 << 26})
        [document] = report["pieces"]["documents"]
        said = {piece["id"]: piece for piece in document["pieces"]}
        self.assertEqual(sum(1 for piece in said.values() if piece.get("held")), 2, "the block and the narrow peg")
        self.assertEqual([piece["kind"] for piece in said.values() if "entry" in piece], ["structure", "mesh"])
        self.assertTrue(all(piece["entry"] in sent for piece in said.values() if "entry" in piece))
        report, sent = self.build("parts/pegs.py", files, pieces={"held": [], "max_bytes": 1000})
        self.assertEqual((report["error"], report["pieces"]["documents"]), (None, []))
        self.assertEqual(sorted(sent), ["parts/pegs.xbf"])
        report, sent = self.build("parts/pegs.py", files)
        self.assertNotIn("pieces", report)
        self.assertEqual(sorted(sent), ["parts/pegs.xbf"])
        # Kept whole for its size, a build sends none.
        report, sent = self.build("parts/pegs.py", files, max_bytes=100, pieces={"held": [], "max_bytes": 1 << 26})
        self.assertEqual((report["error"]["reason"], sent), ("too_large", {}))
        self.assertNotIn("pieces", report)

    def test_documents_past_the_build_bytes_are_refused_whole(self) -> None:
        report, files = self.build("parts/bracket.py", {"parts/bracket.py": BRACKET.encode()}, max_bytes=1000)
        self.assertEqual((report["error"]["reason"], report["outputs"], files), ("too_large", [], {}))

    def test_a_run_past_its_cap_is_stopped_and_so_is_every_process_it_started(self) -> None:
        started = time.monotonic()
        report, files = self.build("slow.py", {"slow.py": SLOW.encode()}, seconds=8)
        self.assertLess(time.monotonic() - started, 8 + 5 + 10)
        self.assertEqual((report["exit"], report["error"]["reason"], files), (None, "timeout", {}))
        self.assertEqual(self.engine_processes(), [])

    def test_a_run_is_stopped_when_asked_and_one_runs_at_a_time(self) -> None:
        answers: list[tuple[int, bytes]] = []
        thread = threading.Thread(target=lambda: answers.append(
            self.post("/run", tar({"module": "slow.py", "seconds": 120}, {"slow.py": SLOW.encode()}))))
        thread.start()
        try:
            for _ in range(600):
                with urllib.request.urlopen(f"{self.base}/health", timeout=30) as answer:
                    if json.loads(answer.read())["busy"]:
                        break
                time.sleep(0.05)
            status, body = self.post("/run", tar({"module": "slow.py"}, {"slow.py": SLOW.encode()}))
            self.assertEqual((status, json.loads(body)["error"]), (409, "busy"))
            # The engine's worker is under way before the stop, so the stop reaches past the program's own process.
            for _ in range(600):
                if self.engine_processes():
                    break
                time.sleep(0.05)
            status, body = self.post("/stop", b"")
            self.assertEqual((status, json.loads(body)), (200, {"stopped": True}))
        finally:
            thread.join(timeout=60)
        report, _ = untar(answers[0][1])
        self.assertEqual((report["exit"], report["error"]["reason"]), (None, "cancelled"))
        self.assertEqual(self.engine_processes(), [])

    def test_a_request_not_of_its_shape_is_refused(self) -> None:
        for body in (b"not a tar", tar({"module": "absent.py"}), tar({"argv": ["run", "x.py"]}),
                     tar({"module": "x.py"}, {"../x.py": b""})):
            path = "/verb" if b'"argv"' in body else "/run"
            status, answer = self.post(path, body)
            self.assertEqual((status, json.loads(answer)["error"]), (400, "bad_request"), body[:120])


class RunnerAnswerTest(unittest.TestCase):
    """A run is over before its answer is written: the runner is let go first, so a caller that has read its answer
    and sends the next request (as the account's object does, one at a time) is never answered `409 busy`. Held in
    this process, where the handler's write is watched: the runner's own module, served on a free port."""

    def test_the_runner_is_idle_when_its_answer_is_written(self) -> None:
        import importlib.util
        from http.server import ThreadingHTTPServer

        spec = importlib.util.spec_from_file_location("hosted_runner", RUNNER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        folder = temporary_directory(prefix="runner-answer-")
        self.addCleanup(folder.cleanup)
        runner = module.Runner(Path(folder.name) / "work", sys.executable, Path(folder.name) / "runner")
        held: list[bool] = []

        class Watched(module.handler(runner)):
            def send(self, status: int, body: bytes, kind: str = "application/json") -> None:
                held.append(runner.lock.locked())
                super().send(status, body, kind)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Watched)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/run", data=b"not a tar",
                                         method="POST")
        with self.assertRaises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(request, timeout=30)
        with refused.exception:
            self.assertEqual((refused.exception.code, json.loads(refused.exception.read())["error"]),
                             (400, "bad_request"))
        self.assertEqual(held, [False])


def runner_module():
    """The runner, as a module of this process."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("hosted_runner", RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RunnerProducerTest(unittest.TestCase):
    """The module of the page a build's pieces are made where the image serves one is the one the image's manifest
    names, and their meshes and structures are named as the image's `pieces.generated.json` names them; an image
    without either makes none."""

    def test_the_pieces_file_is_what_names_the_library_s_meshes_and_structures(self) -> None:
        from cad._engine.render.kept import mesher_folder, pieces_json, structurer_folder

        self.assertEqual(PIECES_FILE.read_text(encoding="utf-8"), pieces_json(), "run scripts/generated/regenerate.py")
        module = runner_module()
        self.assertEqual(module.makers_of(PIECES_FILE), {"mesher": mesher_folder("native"),
                                                         "structurer": structurer_folder()})
        self.assertIsNone(module.makers_of(PIECES_FILE.with_name("none.json")))
        self.assertEqual(module.PIECES, Path("/opt/cad/pieces.generated.json"))

    def test_the_producer_is_the_manifest_s_module(self) -> None:
        module = runner_module()
        folder = temporary_directory(prefix="runner-producer-")
        self.addCleanup(folder.cleanup)
        manifest = Path(folder.name) / "manifest.json"
        self.assertIsNone(module.producer_of(manifest))
        for written, named in ((json.dumps({"module": {"sha256": PRODUCER}}), PRODUCER),
                               (json.dumps({"module": {"sha256": "not a digest"}}), None), ("{", None),
                               (json.dumps({"module": None}), None)):
            manifest.write_text(written, encoding="utf-8")
            self.assertEqual(module.producer_of(manifest), named, written)
        self.assertEqual(module.PRODUCER, Path("/opt/cad/libcad-manifest.json"))


class RunnerPiecesTest(unittest.TestCase):
    """A build's pieces never cost it its result: they take what is left of its seconds since its request began, past
    a reserve for its answer; anything that goes wrong making them, or writing them in the answer, drops them. Their
    process starts isolated: what a script could leave in its user's home runs in none of it."""

    def runner(self):
        module = runner_module()
        folder = temporary_directory(prefix="runner-pieces-")
        self.addCleanup(folder.cleanup)
        runner = module.Runner(Path(folder.name) / "work", sys.executable, Path(folder.name) / "runner", PRODUCER,
                               {"mesher": "0" * 20, "structurer": "1" * 20})
        runner.work.mkdir(parents=True)
        (runner.work / "a.xbf").write_bytes(b"xbf")
        return module, runner, lambda *_: ({"error": None, "outputs": []},
                                           [{"name": "a.xbf", "kind": "xbf", "bytes": 3, "sha256": "0" * 64}])

    def test_anything_wrong_making_them_drops_them_and_keeps_the_build(self) -> None:
        from unittest import mock

        module, runner, built = self.runner()
        request = {"seconds": 120, "pieces": {"held": [], "max_bytes": 1 << 20}}
        for fault in (KeyError("bytes"), OSError(28, "No space left on device"), AttributeError("get")):
            with self.subTest(fault=type(fault).__name__), mock.patch.object(runner, "build", side_effect=built), \
                    mock.patch.object(runner, "pieces", side_effect=fault):
                report, outputs = runner.run(request)
            self.assertEqual((report["error"], "pieces" in report, outputs, runner.piece_files), (None, False, built()[1], []))
            self.assertIsNone(runner.spool)

    def test_they_take_what_is_left_of_the_build_s_seconds_since_its_request_began_less_the_answer_s(self) -> None:
        from unittest import mock

        module, runner, built = self.runner()
        request = {"seconds": 30, "pieces": {"held": [], "max_bytes": 1 << 20}}
        given = []
        with mock.patch.object(runner, "build", side_effect=built), \
                mock.patch.object(runner, "pieces", side_effect=lambda outputs, asked, seconds: given.append(seconds) or
                                  {"producer": PRODUCER, "mesher": "0" * 20, "structurer": "1" * 20, "documents": []}):
            # Placed for 15 s of its 30: 5 s are left past the answer's 10.
            report, _ = runner.run(request, time.monotonic() - 15)
            self.assertIn("pieces", report)
            # Placed for 25 s: nothing is left, and the build is answered as it is, with none.
            report, _ = runner.run(request, time.monotonic() - 25)
            self.assertNotIn("pieces", report)
        self.assertEqual(len(given), 1)
        self.assertTrue(4 < given[0] <= 30 - 15 - module.PIECE_RESERVE_SECONDS, given)

    def test_an_answer_the_disk_cannot_hold_is_sent_from_memory_without_its_pieces(self) -> None:
        from unittest import mock

        module, runner, built = self.runner()
        runner.spool = io.BytesIO(b"member")
        runner.piece_files = [("pieces/0", 0, 6)]
        report = {"error": None, "pieces": {"documents": []}}
        outputs = [{"name": "a.xbf", "kind": "xbf", "bytes": 3, "sha256": "0" * 64}]
        with mock.patch.object(module.tempfile, "TemporaryFile", side_effect=OSError(28, "No space left on device")):
            answer = runner.answer(report, outputs)
        self.assertIsInstance(answer, bytes)
        with tarfile.open(fileobj=io.BytesIO(answer)) as archive:
            self.assertEqual(archive.getnames(), ["report.json", "out/a.xbf"])
            self.assertNotIn("pieces", json.loads(archive.extractfile("report.json").read()))
        self.assertEqual((runner.piece_files, runner.spool), ([], None))

    def test_a_process_the_script_left_holding_their_pipe_holds_them_no_longer_than_their_seconds(self) -> None:
        # A process the script left may hold the write end of the pipe the pieces' process says them on (opened through
        # /proc in the moment before that process makes itself undumpable): the pipe never ends while it lives. Here
        # the pieces' process leaves such a holder itself, in a session of its own, and ends without a last line.
        from unittest import mock

        module, runner, _ = self.runner()
        runner.spool = io.BytesIO()
        (runner.work / "a.xbf").write_bytes(b"xbf")
        output = {"name": "a.xbf", "kind": "xbf", "bytes": 3, "sha256": hashlib.sha256(b"xbf").hexdigest()}
        holder = Path(runner.scratch) / "holder"
        member = b"member bytes"
        boot = (
            "import json, os, sys, time\n"
            "say = sys.stdout.buffer\n"
            "say.write(json.dumps({'mesher': '0' * 20, 'structurer': '1' * 20}).encode() + b'\\n')\n"
            f"say.write(json.dumps({{'kind': 'mesh', 'id': 'k@T', 'bytes': 1, 'sha256': '0' * 64, 'stored': {len(member)}}}).encode() + b'\\n')\n"
            f"say.write({member!r}); say.flush()\n"
            "if os.fork() == 0:\n"
            "    os.setsid()\n"
            f"    open({str(holder)!r}, 'w').write(str(os.getpid()))\n"
            "    time.sleep(60)\n"
            "    os._exit(0)\n"
            "time.sleep(0.5)\n"
        )

        def gone() -> None:
            try:
                os.kill(int(holder.read_text(encoding="utf-8")), signal.SIGKILL)
            except (OSError, ValueError):
                pass
        self.addCleanup(gone)
        started = time.monotonic()
        with mock.patch.object(module, "BOOT", boot):
            made = runner.collect(output, [], 0, 3.0)
        took = time.monotonic() - started
        self.assertTrue(holder.exists(), "the holder was left")
        os.kill(int(holder.read_text(encoding="utf-8")), 0)  # and still holds the pipe
        self.assertLess(took, 3.0 + 2.0, "ended within its seconds, the pipe still held")
        self.assertGreaterEqual(took, 2.5, "read until its seconds were over, the pipe never ending")
        self.assertIsNotNone(made)
        pieces, complete = made
        self.assertFalse(complete)
        self.assertEqual([(piece["id"], piece["at"]) for piece in pieces], [("k@T", (0, len(member)))])
        self.assertEqual(runner.spool.getvalue(), member)

    def test_what_they_say_is_heard_however_it_comes_in_parts(self) -> None:
        module = runner_module()
        member = bytes(range(256)) * 3
        said = (json.dumps({"mesher": "m"}).encode() + b"\n"
                + json.dumps({"kind": "mesh", "id": "a", "stored": len(member)}).encode() + b"\n" + member
                + json.dumps({"complete": True}).encode() + b"\n" + b"after")
        for size in (1, 7, 100, len(said)):
            with self.subTest(size=size):
                spool, lines = io.BytesIO(b"before"), []
                hearing = module.Hearing(spool, lines, 0)
                wanted = [hearing.feed(said[at:at + size]) for at in range(0, len(said), size)]
                self.assertFalse(wanted[-1])
                self.assertEqual([line.get("id") for line in lines], [None, "a", None])
                self.assertEqual(lines[1]["at"], (6, len(member)))
                self.assertEqual(spool.getvalue(), b"before" + member)
        # Cut in a member: let go. Past `most`, or a line too long: no more is heard.
        spool, lines = io.BytesIO(), []
        hearing = module.Hearing(spool, lines, 0)
        self.assertTrue(hearing.feed(said[:len(said) // 2]))
        hearing.end()
        self.assertEqual(spool.getvalue(), b"")
        self.assertFalse(module.Hearing(io.BytesIO(), [], 10).feed(said))
        self.assertFalse(module.Hearing(io.BytesIO(), [], 0).feed(b"x" * module.PIECE_LINE_BYTES))

    def test_what_a_script_leaves_in_its_user_s_home_runs_in_no_process_that_makes_pieces(self) -> None:
        # A script can write its user's site (`~/.local/lib/pythonX.Y/site-packages`): a `.pth` there runs in every
        # Python its user starts with that home and its user site on (`-P` keeps it on). The pieces' process starts
        # `-I`, its home an empty folder of its own. Held with an interpreter that is no virtual environment (where
        # the user site is off whatever the flags), so the plant is seen to run where the old flags let it.
        base = getattr(sys, "_base_executable", sys.executable)
        folder = temporary_directory(prefix="runner-home-")
        self.addCleanup(folder.cleanup)
        home = Path(folder.name) / "home"
        marker = Path(folder.name) / "ran"
        env = {**os.environ, "HOME": str(home)}
        env.pop("PYTHONPATH", None)
        site = subprocess.run([base, "-c", "import site; print(site.getusersitepackages(), site.ENABLE_USER_SITE)"],
                              env=env, capture_output=True, text=True, check=True).stdout.split()
        if site[1] != "True":
            self.skipTest(f"{base} has no user site")
        Path(site[0]).mkdir(parents=True)
        (Path(site[0]) / "planted.pth").write_text(f"import pathlib; pathlib.Path({str(marker)!r}).write_text('ran')\n",
                                                   encoding="utf-8")
        subprocess.run([base, "-P", "-c", "pass"], env=env, check=True, timeout=60)
        self.assertTrue(marker.exists(), "as the collector was started before (-P): the plant runs")
        marker.unlink()
        module = runner_module()
        empty = Path(folder.name) / "empty"
        empty.mkdir(mode=0o500)
        # The runner's command, its home its own empty folder (and with the home the script wrote, -I alone).
        for given in (empty, home):
            subprocess.run([base, "-I", "-B", "-c", module.BOOT, "--help"], env={**env, "HOME": str(given)},
                           capture_output=True, timeout=60, check=False)
            self.assertFalse(marker.exists(), given)


class RunnerStopTest(unittest.TestCase):
    """The machine's stop: at its sleep the platform sends the runner, the container's PID 1, SIGTERM. PID 1 dies of
    no signal it does not handle, so the runner handles it: every process the runs started ended, the run going
    answered `503 stopping`, the port closed, and an exit of 0, within its runs' grace. Here the runner is no PID 1
    and would die of the signal untouched, so what is held is what only a handled stop does: SIGTERM caught (as PID
    1 it is delivered only so), an exit of 0, no process left and the port closed."""

    def setUp(self) -> None:
        self.folder = temporary_directory(prefix="runner-stop-")
        self.root = Path(self.folder.name)
        self.runner, self.env, self.base = start_runner(self.root)

    def tearDown(self) -> None:
        if self.runner.poll() is None:
            self.runner.kill()
            self.runner.wait(timeout=30)
        self.runner.stdout.close()
        subprocess.run([sys.executable, "-m", "cad._cli", "stop"], env=self.env, capture_output=True, timeout=120,
                       check=False)
        for pid in processes(self.root / "engine"):  # what a failed stop left
            os.kill(pid, signal.SIGKILL)
        self.folder.cleanup()

    def assert_stops(self, within: float) -> None:
        caught = next(line for line in Path(f"/proc/{self.runner.pid}/status").read_text(encoding="utf-8").splitlines()
                      if line.startswith("SigCgt:"))
        self.assertTrue(int(caught.split()[1], 16) >> (signal.SIGTERM - 1) & 1, "SIGTERM is not handled")
        self.runner.send_signal(signal.SIGTERM)
        self.assertEqual(self.runner.wait(timeout=within), 0)
        self.assertEqual(processes(self.root / "engine"), [])
        port = int(self.base.rsplit(":", 1)[1])
        with self.assertRaises(ConnectionRefusedError):
            socket.create_connection(("127.0.0.1", port), timeout=5).close()

    def test_sigterm_stops_an_idle_runner_at_once(self) -> None:
        with urllib.request.urlopen(f"{self.base}/health", timeout=30) as answer:
            self.assertEqual(json.loads(answer.read())["busy"], False)
        self.assert_stops(within=5)

    def test_sigterm_ends_the_run_going_and_every_process_it_started(self) -> None:
        answers: list[tuple[int, bytes]] = []

        def build() -> None:
            request = urllib.request.Request(f"{self.base}/run", method="POST",
                                             data=tar({"module": "slow.py", "seconds": 120}, {"slow.py": SLOW.encode()}))
            try:
                with urllib.request.urlopen(request, timeout=120) as answer:
                    answers.append((answer.status, answer.read()))
            except urllib.error.HTTPError as error:
                answers.append((error.code, error.read()))

        thread = threading.Thread(target=build)
        thread.start()
        try:
            # The engine's worker under way, so the stop reaches past the program's own process.
            for _ in range(600):
                if processes(self.root / "engine", b"cad._engine"):
                    break
                time.sleep(0.05)
            self.assertNotEqual(processes(self.root / "engine", b"cad._engine"), [])
            self.assert_stops(within=15)
        finally:
            if self.runner.poll() is None:
                self.runner.kill()
            thread.join(timeout=60)
        # The run's caller is told the machine stopped, never that its run was cancelled: it sends the run again.
        status, body = answers[0]
        self.assertEqual((status, json.loads(body)["error"]), (503, "stopping"))


if __name__ == "__main__":
    unittest.main()
