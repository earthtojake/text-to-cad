"""A document reader's kernel process (`engine/kernel_child.py`, `reading._kernel`): a document's kernel work -- a
manufacturing check, an interference check, the joint stops, an export by the kernel's writers -- asked of its reader,
which starts one process in the kernel's environment on the first such request and keeps it: a second check of the same
version starts none and reads nothing, a new version is read once. It is kept past the stills' release and goes at its
own idle and when its reader is killed, and its memory is given back before any reader is retired. An export is held to
no memory limit, as it was in a process of its own. Its answers are the asking process's own."""

from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.render_stills import build

RIG = """
import build123d as bd
from cad._engine import model


@model("XBF/rig.xbf")
def rig():
    base = bd.Box(100, 60, 20)
    base.label = "base"
    wall = bd.Pos(-40, 0, 40) * bd.Box(10, 60, 60)
    wall.label = "wall"
    arm = bd.Box(LENGTH, 20, 10, align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN))
    arm.label = "arm"
    bd.RevoluteJoint("elbow", base, axis=bd.Axis((0, 0, 30), (0, 1, 0)), angular_range=(-170, 170))
    bd.RigidJoint("mount", arm, bd.Location())
    base.joints["elbow"].connect_to(arm.joints["mount"], angle=0)
    return bd.Compound(children=[base, wall, arm], label="rig")
"""

CNC = {"type": "xbf", "process": "cnc", "resolved": {"material": None, "units": "mm", "axes": 3, "turning": False,
                                                      "tools": None, "stock": None}, "candidates": False}


def alive(pid: int) -> bool:
    """Whether process ``pid`` runs (an exited one its parent has not waited for, a zombie, does not)."""
    if os.name == "nt":
        import _winapi

        try:
            handle = _winapi.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
        except OSError:
            return False
        try:
            return _winapi.WaitForSingleObject(handle, 0) != _winapi.WAIT_OBJECT_0
        finally:
            _winapi.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        return Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return True  # no /proc: os.kill said it is there


def gone(pid: int, seconds: float = 60) -> bool:
    deadline = time.monotonic() + seconds
    while alive(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


class KernelChildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = Path(tempfile.mkdtemp(prefix="kernel-child-")).resolve()
        cls.versions = []
        for length in (120, 110):
            (cls.folder / f"l{length}").mkdir()
            cls.versions.append(build(cls.folder / f"l{length}", RIG.replace("LENGTH", str(length)), "rig"))

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.folder, ignore_errors=True)

    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="work-", dir=self.folder))
        engine = Path(tempfile.mkdtemp(prefix="kc-", dir="/tmp" if os.name != "nt" else None))
        self.environment = {"CAD_CACHE_DIR": str(self.work / "cache"), "CAD_ENGINE_DIR": str(engine),
                            "CAD_STATE_DIR": str(self.work / "state"), "CAD_READER": "", "CAD_ENGINE_READERS": ""}
        patch = mock.patch.dict(os.environ, self.environment)
        patch.start()
        self.addCleanup(shutil.rmtree, engine, True)
        self.addCleanup(patch.stop)
        self.addCleanup(self.stop)
        self.document = self.work / "rig.xbf"
        self.put(0)

    def stop(self) -> None:
        from cad._engine import readers, record

        readers.retire_all()
        deadline = time.monotonic() + 20
        while record.alive(kind=record.READERS) and time.monotonic() < deadline:
            time.sleep(0.05)

    def put(self, version: int) -> None:
        staged = self.document.with_name("staged.xbf")
        shutil.copyfile(self.versions[version], staged)
        os.replace(staged, self.document)

    def check(self) -> dict:
        from cad._engine import api, readers

        found = readers.kernel(self.document, {"job": "check", "path": str(self.document), "check": CNC},
                               sys.executable, api.kernel_limits())
        self.assertIsNotNone(found, readers.last_reason)
        self.assertIn("done", found, found)
        return found

    def test_one_process_is_started_kept_for_a_version_and_reads_a_new_version_once(self) -> None:
        first = self.check()
        second = self.check()
        self.put(1)
        third = self.check()
        self.assertEqual([(each["started"], each["loaded"]) for each in (first, second, third)],
                         [(1, 1), (0, 0), (0, 1)])
        self.assertEqual({first["pid"], second["pid"], third["pid"]}, {first["pid"]})
        self.assertEqual(second["done"], first["done"])
        self.assertNotEqual(third["done"]["digest"], first["done"]["digest"])

    def test_the_process_is_kept_past_the_stills_release_goes_when_idle_and_when_its_reader_is_killed(self) -> None:
        from cad._engine import readers, record

        # The reader's own idle shorter than the kernel process's (``KERNEL_IDLE_SECONDS``), and a lease that keeps the
        # reader past it: the process goes at that idle, the reader stays.
        with mock.patch.dict(os.environ, {"CAD_READER_IDLE_SECONDS": "15"}):
            pid = self.check()["pid"]
        [seen] = record.alive(kind=record.READERS)
        record.Lease(seen.entry.folder, "kernel-child-test").renew()
        deadline = time.monotonic() + 60
        while not (seen.entry.state() or {}).get("released") and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertTrue((seen.entry.state() or {}).get("released"), "the stills' memory was given back")
        self.assertTrue(alive(pid), "the kernel process stays past the stills' release")
        self.assertTrue(gone(pid), "the kernel process goes at its idle")
        [reader] = readers.listed()
        self.assertIsNone(reader.get("kernelMb"))
        again = self.check()
        self.assertEqual(again["started"], 1)
        [reader] = readers.listed()
        os.kill(int(reader["pid"]), signal.SIGKILL if os.name != "nt" else signal.SIGTERM)
        self.assertTrue(gone(again["pid"]), "a killed reader's kernel process exited with it")

    def test_an_export_is_held_to_no_memory_limit(self) -> None:
        import cad
        from cad._engine import readers

        out = self.work / "fine.stl"
        with mock.patch.dict(os.environ, {"CAD_ENGINE_CHECK_RSS_MB": "1"}):
            cad.export(self.document, out, tolerance=0.05)
        self.assertGreater(out.stat().st_size, 0)
        self.assertEqual([each["requests"] for each in readers.listed()], [1], "written by the reader's process")

    def test_the_joint_stops_refuse_an_option_before_any_reader_starts(self) -> None:
        import subprocess

        from cad._engine import readers

        done = subprocess.run([sys.executable, "-m", "cad_server.cli", "inspect", str(self.document), "--ranges",
                               "--step", "-1"], env={**os.environ, "CAD_UPDATE_CHECK": "0"}, capture_output=True,
                              text=True, timeout=300)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("--step", done.stdout + done.stderr)
        self.assertEqual(readers.listed(), [])

    def test_a_check_past_its_limit_is_stopped_in_the_caller_s_words_and_the_next_starts_a_process(self) -> None:
        from cad._engine import api

        # Past its time before it answers -- a fresh process loads the kernel for longer than the watch's first look.
        with mock.patch.dict(os.environ, {"CAD_ENGINE_CHECK_SECONDS": "0.5"}):
            stopped = api._kernel_check(self.document, CNC)
        self.assertEqual(stopped["unmeasured"]["code"], "over_time")
        self.assertRegex(stopped["unmeasured"]["message"],
                         r"^the manufacturing check was stopped after \d+ s, over a check's time limit of 0.5 s: "
                         r"nothing was measured")
        after = self.check()
        self.assertEqual((after["started"], after["loaded"]), (1, 1))

    def test_a_reader_s_kernel_process_is_given_back_before_any_reader_retires(self) -> None:
        from cad._engine import record

        def seen(key: str, rss: float, kernel: float | None, used: float) -> record.Seen:
            return record.Seen(entry=record.Entry(key, Path(key)), state={"state": "idle", "rssMb": rss,
                                                                          "kernelMb": kernel, "lastUsed": used},
                               watched=False)

        readers = [seen("a", 100, 500, 1.0), seen("b", 100, None, 2.0), seen("c", 100, None, 3.0)]
        self.assertTrue(record.over(readers, 600, False))
        self.assertEqual(record.shed_order(readers, 600, False), [], "the kernel process goes, no reader")
        self.assertEqual([entry.key for entry in record.shed_order(readers, 250, False)], ["a"])
        self.assertFalse(record.over(readers, 800, False))

    def test_each_kernel_answer_is_the_asking_process_s_own(self) -> None:
        import cad
        from cad._engine import api, readers

        asked = {}
        for reader in ("", "0"):
            with self.subTest(reader=reader), mock.patch.dict(os.environ, {"CAD_READER": reader,
                                                                          "CAD_CACHE_DIR": str(self.work / f"c{reader}")}):
                out = self.work / f"out{reader}.stl"
                cad.export(self.document, out, tolerance=0.05)
                asked[reader] = {
                    "dfm": json.dumps(dataclasses.asdict(cad.dfm(self.document, process="cnc")), default=str),
                    "interference": json.dumps(dataclasses.asdict(cad.inspect(self.document, interference=True)),
                                               default=str),
                    "export": out.read_bytes()}
                # With its reader each one asked of it, the export, the check, the other; with ``CAD_READER=0`` none.
                self.assertEqual([each["requests"] for each in readers.listed()], [3])
        # Alike but for the time each took, which an interference check's answer says.
        untimed = lambda text: re.sub(r'in [0-9.]+ s\)', "in - s)", re.sub(r'"seconds": [0-9.e-]+', '"seconds": -', text))
        self.assertEqual({key: untimed(value) if isinstance(value, str) else value for key, value in asked[""].items()},
                         {key: untimed(value) if isinstance(value, str) else value for key, value in asked["0"].items()})
        ranges = api.kernel_operation(self.document, "xbf", "ranges", [str(self.document)], {"step": 15.0})
        self.assertIsNotNone(ranges)
        here = json.loads(json.dumps(dataclasses.asdict(cad.inspect(self.document, ranges=True, step=15.0)),
                                     default=str))
        timed = ("seconds", "summary")
        strip = lambda found: {**found, "measurements": {key: value for key, value in found["measurements"].items()
                                                         if key not in timed}, "summary": None}
        self.assertEqual(strip(ranges["result"]), strip(here))


if __name__ == "__main__":
    unittest.main()
