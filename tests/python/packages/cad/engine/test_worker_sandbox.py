"""A script's worker under a sandbox's refusals: a door whose bind is refused, a world of FIFOs with no socket, and a
cache folder the worker may not write. Each still builds: in the caller's own process, which says why once, or in
the worker, which says where its cache went."""

from __future__ import annotations

import io
import os
import textwrap
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from tests.python.packages.cad.engine.test_worker_channel import WorkerCase

# Loaded by every Python a test starts with its folder on ``PYTHONPATH``: the refusal a sandbox makes, at the
# boundary it makes it.
REFUSED_BIND = """\
    from cad._engine import door


    def refused(*_args, **_kwargs):
        raise PermissionError(1, "Operation not permitted (the sandbox refuses the bind)")


    door.open_at = refused
"""

NO_SOCKET = """\
    import socket


    class Refused(socket.socket):
        def __init__(self, *_args, **_kwargs):
            raise PermissionError(1, "Operation not permitted (the sandbox refuses sockets)")


    socket.socket = Refused
"""


class SandboxTest(WorkerCase):
    def world(self, text: str) -> dict[str, str]:
        """The environment of a Python whose start loads ``text`` (``sitecustomize``)."""
        folder = self.root / "site"
        folder.mkdir()
        (folder / "sitecustomize.py").write_text(textwrap.dedent(text), encoding="utf-8")
        return {"PYTHONPATH": os.pathsep.join(filter(None, [str(folder), os.environ.get("PYTHONPATH", "")]))}

    def built(self, script: Path, **env: str):
        from cad._engine import api

        said = io.StringIO()
        with mock.patch.dict(os.environ, env), redirect_stderr(said):
            report = api.build_script(script, progress=False)
        self.assertTrue(report.ok, report.models)
        return report, said.getvalue()

    def test_a_refused_bind_builds_in_the_caller_and_says_why_once(self) -> None:
        script = self.script("bind")
        report, said = self.built(script, **self.world(REFUSED_BIND))
        self.assertIsNone(report.fresh)
        [line] = [line for line in said.splitlines() if line.startswith("cad:")]
        self.assertTrue(line.startswith("cad: built in this process, with no worker (the worker exited (1) as it "
                                        "started: cad: the worker's door could not open:"), line)
        self.assertIn("refuses the bind", line)
        self.assertNotIn("server", said)
        self.assertTrue((script.parent / "bind.xbf").is_file())

    @unittest.skipIf(os.name == "nt", "a worker's door is a FIFO on POSIX alone: Windows' is a loopback port")
    def test_a_world_of_fifos_with_no_socket_builds_in_the_worker(self) -> None:
        script = self.script("fifo")
        report, said = self.built(script, **self.world(NO_SOCKET))
        self.assertIs(report.fresh, True, said)
        self.assertNotIn("cad: built in this process", said)

    def test_a_cache_folder_the_worker_may_not_write_moves_its_cache_into_the_record_and_says_so(self) -> None:
        from cad._engine import record

        blocked = self.root / "not-a-folder"
        blocked.write_text("", encoding="utf-8")
        script = self.script("cache")
        report, said = self.built(script, CAD_CACHE_DIR=str(blocked / "cache"))
        self.assertIs(report.fresh, True, said)
        moved = [line for line in said.splitlines() if "refuses this worker" in line]
        self.assertEqual(len(moved), 1, said)
        self.assertIn(str(self.record / "cache"), moved[0])
        self.assertTrue((self.record / "cache").is_dir())
        [item] = record.entries()
        self.assertIn("refuses this worker", (item.folder / "stderr.log").read_text(encoding="utf-8"))
        again, said = self.built(script, CAD_CACHE_DIR=str(blocked / "cache"))
        self.assertIs(again.fresh, False)
        self.assertNotIn("refuses this worker", said, "said once, to the first build")


if __name__ == "__main__":
    unittest.main()
