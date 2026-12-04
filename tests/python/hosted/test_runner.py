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


class RunnerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = temporary_directory(prefix="runner-")
        root = Path(cls.folder.name)
        cls.work = root / "work"
        cls.runtime = root / "engine"
        cls.env = {**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_RUNTIME_DIR": str(cls.runtime),
                   "CAD_STATE_DIR": str(root / "state"), "CAD_CACHE_DIR": str(root / "cache"),
                   "CAD_UPDATE_CHECK": "0", "CAD_TELEMETRY": "0"}
        cls.runner = subprocess.Popen(
            [sys.executable, str(RUNNER), "--host", "127.0.0.1", "--port", "0", "--work", str(cls.work),
             "--scratch", str(root / "runner")], env=cls.env, stdout=subprocess.PIPE, text=True)
        line = cls.runner.stdout.readline()
        cls.base = f"http://127.0.0.1:{int(line.split()[-1])}"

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
        marker = f"CAD_RUNTIME_DIR={self.runtime}".encode()
        found = []
        for entry in Path("/proc").glob("[0-9]*"):
            try:
                if marker in (entry / "environ").read_bytes().split(b"\0") and b"cad._engine" in (entry / "cmdline").read_bytes():
                    status = (entry / "stat").read_text(encoding="utf-8")
                    if status[status.rfind(")") + 2:][:1] != "Z":
                        found.append(int(entry.name))
            except OSError:
                continue
        return found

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


if __name__ == "__main__":
    unittest.main()
