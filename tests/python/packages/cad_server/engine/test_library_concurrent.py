"""The library and the settings are written by several processes at once (the viewer, each CAD app's server, a
command, a worker), of this release and of others: a change is a read and a write under the state folder's one lock, so
none of them undoes another's, and what a release does not know stays in the file as it was read. The processes here
are real ones."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tests.python.support.paths import REPO_ROOT, SOURCE_PATH, add_sources

add_sources()

from cad._engine.ids import file_id  # noqa: E402
from cad_server._internal import file_lock  # noqa: E402
from cad_server.engine.library import Library  # noqa: E402
from cad_server.settings import read_section, update_section  # noqa: E402

PER_PROCESS = 25


def _writer(kind: str, state: str, files: list[str]) -> None:
    """What each process of the test does: says it is ready, then changes the state folder's file once for each of
    ``files`` (the library: adds it; the settings: counts one more). Each change takes a moment between its read and
    its write, as a change of a big library does, so a change that did not hold the lock would meet another's."""
    print("ready", flush=True)
    if kind == "library":
        library = Library(state)
        for path in files:
            library.update(lambda data: (time.sleep(0.002), data["files"].setdefault(file_id(path), {
                "path": path, "created": 1764000000.0})))
    else:
        for _ in files:
            update_section("counter", lambda kept: (time.sleep(0.002), {**kept, "n": kept.get("n", 0) + 1})[1],
                           path=Path(state) / "settings.json")
    print("done", flush=True)


class WritersAtOnceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="library-processes-")))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state, self.work = self.tmp / "state", self.tmp / "work"
        self.state.mkdir()
        self.work.mkdir()

    def file(self, name: str) -> Path:
        path = self.work / name
        path.write_bytes(b"solid t\nendsolid t\n")
        return path

    def processes(self, kind: str, groups: list[list[Path]]) -> None:
        """One process for each of ``groups``, each starting its changes at the same moment: the test holds the
        state folder's lock until every one has said it is ready, so each meets the others' changes."""
        env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(REPO_ROOT), SOURCE_PATH])}
        children = [subprocess.Popen([sys.executable, __file__, kind, str(self.state), *map(str, group)], env=env,
                                     stdout=subprocess.PIPE, text=True, cwd=REPO_ROOT) for group in groups]
        try:
            with file_lock.state(self.state):
                for child in children:
                    self.assertEqual(child.stdout.readline().strip(), "ready")
            for child in children:
                self.assertEqual(child.stdout.readline().strip(), "done")
                self.assertEqual(child.wait(60), 0)
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill()
                child.stdout.close()
                child.wait()

    def test_two_processes_adding_to_the_library_at_once_lose_nothing(self) -> None:
        first = [self.file(f"first_{index}.stl") for index in range(PER_PROCESS)]
        second = [self.file(f"second_{index}.stl") for index in range(PER_PROCESS)]
        # What a release that knows more wrote: a top-level field, an entry's field, a share's, and a row this release
        # does not list.
        future = {"schema": 1, "projects": {}, "files": {file_id(first[0]): {
            "path": str(first[0]), "created": 1764000000.0, "opened": 1764000001.0, "tags": ["rev-a"],
            "shares": {"https://cad.fun": {"link": "https://cad.fun/x", "expires": "2999-01-01T00:00:00Z",
                                           "region": "eu"}}}},
                  "folders": {"recent": ["/work"]}, "workspace": 3, "rows": 0}
        (self.state / "library.json").write_text(json.dumps(future), encoding="utf-8")
        self.processes("library", [first, second])
        found = json.loads((self.state / "library.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(found["files"]), sorted(file_id(path) for path in first + second))
        self.assertEqual({key: found[key] for key in ("folders", "workspace", "rows")}, {
            "folders": {"recent": ["/work"]}, "workspace": 3, "rows": 0})
        entry = found["files"][file_id(first[0])]
        self.assertEqual((entry["tags"], entry["shares"]["https://cad.fun"]["region"]), (["rev-a"], "eu"))
        self.assertEqual(entry["created"], 1764000000.0)

    def test_two_processes_changing_the_settings_at_once_lose_no_change(self) -> None:
        (self.state / "settings.json").write_text(json.dumps({"counter": {"n": 0, "later": True}, "future": {"on": 1}}),
                                                  encoding="utf-8")
        counts = [[self.work / f"{who}_{index}"] for who in ("a", "b") for index in range(PER_PROCESS)]
        self.processes("settings", [counts[:PER_PROCESS], counts[PER_PROCESS:]])
        path = self.state / "settings.json"
        self.assertEqual(read_section("counter", path=path), {"n": 2 * PER_PROCESS, "later": True})
        self.assertEqual(read_section("future", path=path), {"on": 1})

    def test_a_change_that_runs_another_joins_the_lock_it_holds(self) -> None:
        library = Library(self.state)
        arm = self.file("arm.stl")
        ran: list[str] = []

        def nested() -> None:
            with file_lock.state(self.state):  # the settings' writer inside a library change, and the reverse
                update_section("x", lambda kept: {**kept, "n": 1}, path=self.state / "settings.json")
                library.opened(arm)
                library.update(lambda data: data.update(more=1))
            ran.append("done")

        thread = threading.Thread(target=nested, daemon=True)
        thread.start()
        thread.join(30)
        self.assertEqual(ran, ["done"], "a thread holding the lock takes it again without waiting for itself")
        self.assertEqual(json.loads((self.state / "library.json").read_text(encoding="utf-8"))["more"], 1)


if __name__ == "__main__":
    if sys.argv[1:2] in (["library"], ["settings"]):
        _writer(sys.argv[1], sys.argv[2], sys.argv[3:])
    else:
        unittest.main()
