"""A model's previous document is its ``.xbf``, while the file is the one the engine wrote, or this worker's own
record: a restart with nothing changed runs no body, and its other declared files are exports of the document taken --
compared, and written only where they differ or are missing; anything else -- an ``.xbf`` edited or replaced since,
or one whose bytes are not those its seal names -- builds, and writes the cold build's bytes. No other declared file
plays a part."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from cad._engine import build as engine_build
from cad._engine import document, previous
from tests.python.support import engine_restart

KIT = """
import json
from pathlib import Path

import build123d as bd
from cad._engine import read_step, model

HERE = Path(__file__).resolve().parent
# A set of strings: its order is another in every process.
NAMES = {{"peg", "pin", "dowel", "stud", "post", "spigot"}}


@model("XBF/peg.xbf")
def peg():
    size = json.loads((HERE / "peg.json").read_text())["size"]
    peg = bd.Box(size, size, {peg})
    peg.label = "peg" if "peg" in NAMES else "part"
    return peg


@model("XBF/cap.xbf")
def cap():
    cap = read_step(HERE / "inputs" / "cap.step")
    cap.label = "cap"
    return cap


@model("XBF/kit.xbf")
def kit():
    left = peg().shape.moved(bd.Location((10, 0, 0)))
    right = peg().shape.moved(bd.Location((-10, 0, 0)))
    plate = bd.Box({plate}, 30, json.loads((HERE / "kit.json").read_text())["thickness"])
    plate.label = "plate"
    return bd.Compound(children=[left, right, cap().shape.moved(bd.Location((0, 0, 8))), plate], label="kit")
"""


class PreviousTest(unittest.TestCase):
    def setUp(self) -> None:
        import build123d as bd

        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-previous-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "kit.py"
        self.xbf = self.folder / "XBF/kit.xbf"
        (self.folder / "inputs").mkdir()
        bd.export_step(bd.Cylinder(3, 4), str(self.folder / "inputs" / "cap.step"))
        (self.folder / "peg.json").write_text(json.dumps({"size": 4}), encoding="utf-8")
        (self.folder / "kit.json").write_text(json.dumps({"thickness": 2}), encoding="utf-8")
        self.restart()
        self.addCleanup(self.restart)
        memo.install()

    def restart(self) -> None:
        """What a new worker holds: nothing but the kit's .xbf."""
        engine_restart.restart()

    def source(self, peg: float = 10, plate: float = 40) -> None:
        self.script.write_text(textwrap.dedent(KIT.format(peg=peg, plate=plate)), encoding="utf-8")
        os.utime(self.script, ns=(time.time_ns(), time.time_ns()))

    def kit(self, said: list | None = None) -> dict:
        """The kit built, what the build logs (the files it wrote or kept) appended to ``said``."""
        (report,) = engine_restart.build(self.script, ["kit"], cwd=self.folder,
                                         log=said.append if said is not None else lambda _line: None)
        self.assertTrue(report["ok"], report)
        return report

    def cold(self, **values) -> bytes:
        """The kit as a process that never built it, with no file, builds it."""
        self.restart()
        self.xbf.unlink(missing_ok=True)
        self.source(**values)
        report = self.kit()
        self.assertEqual(report["cache"]["reason"], "it has no .xbf")
        return self.xbf.read_bytes()

    def test_a_restart_with_nothing_changed_runs_no_body_and_writes_nothing(self) -> None:
        first = self.cold()
        written = self.xbf.stat().st_mtime_ns
        self.restart()
        said: list[str] = []
        report = self.kit(said)
        self.assertEqual(report["cache"], {"used": True, "from": "xbf"})
        self.assertEqual(report["memo"]["bodies_run"], 0)
        self.assertEqual(report["memo"]["bodies_loaded"], 3, "kit, peg and cap")
        self.assertEqual(report["bodies"], {"kit.py::kit": "loaded"})
        self.assertEqual([row["written"] for row in report["files"].values()], [False])
        self.assertEqual(self.xbf.read_bytes(), first)
        self.assertEqual(self.xbf.stat().st_mtime_ns, written)
        # The next build in the same worker: the key it took, in memory, and no read.
        again = self.kit(said)
        self.assertEqual(again["cache"], {"used": True, "from": "memory"})
        self.assertNotIn("read", again["timings"])
        self.assertEqual(self.xbf.stat().st_mtime_ns, written)
        self.assertEqual(said, [], "a take is said by its run line alone: it wrote and logged nothing")
        self.assertFalse((self.folder / "cache").exists(), "nothing is kept but the .xbf")

    def test_another_process_takes_the_file_whatever_its_hash_seed(self) -> None:
        import subprocess
        import sys

        self.source()
        code = ("import json, sys; from pathlib import Path; from tests.python.support import engine_restart; "
                "script = Path(sys.argv[1]); "
                "report = engine_restart.build(script, ['kit'], cwd=script.parent)[0]; print(json.dumps(report))")
        found = []
        for seed in ("1", "2"):
            done = subprocess.run([sys.executable, "-c", code, str(self.script)], capture_output=True,
                                  text=True, env={**os.environ, "PYTHONHASHSEED": seed},
                                  cwd=Path(__file__).resolve().parents[5])
            self.assertEqual(done.returncode, 0, done.stderr)
            found.append(json.loads(done.stdout.strip().splitlines()[-1]))
        self.assertEqual(found[0]["cache"]["reason"], "it has no .xbf")
        self.assertEqual(found[1]["cache"], {"used": True, "from": "xbf"})

    def test_a_worker_holding_an_older_state_takes_the_one_another_worker_built_and_saved(self) -> None:
        # Two workers of one script (a check with another header is another environment's): this one built
        # the kit, the sources changed, and the other built that state and saved it. This one takes it, by
        # its key, in place of building it again in full.
        import subprocess
        import sys

        self.source()
        self.kit()
        self.source(peg=12)
        code = ("import sys; from pathlib import Path; from tests.python.support import engine_restart; "
                "script = Path(sys.argv[1]); "
                "assert engine_restart.build(script, ['kit'], cwd=script.parent)[0]['ok']")
        done = subprocess.run([sys.executable, "-c", code, str(self.script)], capture_output=True,
                              text=True, cwd=Path(__file__).resolve().parents[5])
        self.assertEqual(done.returncode, 0, done.stderr)
        report = self.kit()
        self.assertEqual(report["cache"], {"used": True, "from": "xbf"})
        self.assertEqual(report["bodies"], {"kit.py::kit": "loaded"})
        self.assertEqual(self.kit()["cache"], {"used": True, "from": "memory"})
        # A state neither holds is built, and says what changed since the state it took: the module, as the names the
        # other worker's build reached are that process's alone, never in the record.
        self.source(peg=14)
        self.assertEqual(self.kit()["cache"]["reason"], f"{self.folder / 'kit.py'} changed")

    def test_an_edit_after_a_restart_writes_the_cold_bytes(self) -> None:
        self.cold()
        self.restart()
        self.source(peg=12)
        report = self.kit()
        self.assertEqual(report["cache"]["reason"], f"{self.folder / 'kit.py'}: peg changed")
        self.assertEqual(report["cache"]["changed"], [f"{self.folder / 'kit.py'}: peg changed"])
        self.assertEqual(report["bodies"], {"kit.py::kit": "run", "kit.py::peg": "run", "kit.py::cap": "run"})
        edited = self.xbf.read_bytes()
        self.assertEqual(edited, self.cold(peg=12))
        # Taken, then edited in the same worker: built, the cold bytes again.
        self.restart()
        self.assertTrue(self.kit()["cache"]["used"])
        self.source(peg=12, plate=44)
        report = self.kit()
        self.assertFalse(report["cache"]["used"])
        self.assertEqual(report["memo"]["bodies_run"], 3)
        self.assertEqual(self.xbf.read_bytes(), self.cold(peg=12, plate=44))

    def test_an_unchanged_warm_build_runs_and_replays_nothing_and_leaves_its_file(self) -> None:
        first = self.cold()
        written = self.xbf.stat().st_mtime_ns
        report = self.kit()
        self.assertEqual(report["cache"], {"used": True, "from": "memory"})
        self.assertEqual(report["bodies"], {"kit.py::kit": "loaded"})
        self.assertEqual((report["memo"]["bodies_run"], report["memo"]["bodies_skipped"],
                          report["memo"]["bodies_loaded"]), (0, 0, 3))
        self.assertEqual([row["written"] for row in report["files"].values()], [False])
        self.assertEqual((self.xbf.read_bytes(), self.xbf.stat().st_mtime_ns), (first, written))

    def test_warm_no_ops_keep_the_memo_an_edit_replays(self) -> None:
        from cad._engine.kernel import memo

        self.cold()
        for _ in range(memo.RUNS_KEPT + 2):
            self.assertTrue(self.kit()["cache"]["used"])
        self.source(plate=44)
        report = self.kit()
        self.assertEqual(report["cache"]["reason"], f"{self.folder / 'kit.py'}: kit changed")
        self.assertEqual(report["bodies"], {"kit.py::kit": "run", "kit.py::peg": "replayed", "kit.py::cap": "replayed"})
        self.assertEqual(self.xbf.read_bytes(), self.cold(plate=44))

    def test_a_warm_edit_of_the_source_or_an_input_builds(self) -> None:
        import build123d as bd

        self.cold()
        self.source(peg=12)
        report = self.kit()
        self.assertEqual((report["cache"]["reason"], report["bodies"]["kit.py::peg"]),
                         (f"{self.folder / 'kit.py'}: peg changed", "run"))
        for change, named in (("json", self.folder / "peg.json"), ("root", self.folder / "kit.json"),
                              ("step", self.folder / "inputs" / "cap.step")):
            if change == "json":
                (self.folder / "peg.json").write_text(json.dumps({"size": 5}), encoding="utf-8")
            elif change == "root":
                (self.folder / "kit.json").write_text(json.dumps({"thickness": 3}), encoding="utf-8")
            else:
                bd.export_step(bd.Cylinder(3, 5), str(self.folder / "inputs" / "cap.step"))
            report = self.kit()
            self.assertEqual(report["cache"]["reason"], f"{named} changed", change)
            self.assertTrue(report["files"][str(self.xbf)]["written"], change)

    def test_a_declared_file_touched_or_deleted_is_written_again_from_the_document_and_nothing_runs(self) -> None:
        first = self.cold()
        later = self.xbf.stat().st_mtime_ns + 1_000_000_000
        os.utime(self.xbf, ns=(later, later))
        report = self.kit()
        self.assertEqual((report["cache"], report["bodies"]), ({"used": True, "from": "memory"}, {"kit.py::kit": "loaded"}),
                         "the key alone decides: a declared file plays no part")
        self.assertFalse(report["files"][str(self.xbf)]["written"], "compared: the same bytes, left as they are")
        self.assertEqual((self.xbf.read_bytes(), self.xbf.stat().st_mtime_ns), (first, later))
        self.xbf.unlink()
        report = self.kit()
        self.assertEqual((report["cache"], report["memo"]["bodies_run"]), ({"used": True, "from": "memory"}, 0))
        self.assertTrue(report["files"][str(self.xbf)]["written"])
        self.assertEqual(self.xbf.read_bytes(), first, "written again from the document, the cold bytes")
        # After a restart, an .xbf that holds no document of the engine's: the model builds, and writes the cold bytes.
        self.restart()
        self.xbf.write_bytes(b"edited by hand")
        report = self.kit()
        self.assertEqual(report["cache"]["reason"], "its .xbf was written by another program")
        self.assertGreater(report["memo"]["bodies_run"], 0)
        self.assertTrue(report["files"][str(self.xbf)]["written"])
        self.assertEqual(self.xbf.read_bytes(), first)

    def test_a_child_models_declared_file_is_its_own_models_to_write(self) -> None:
        self.cold()
        peg = self.folder / "XBF/peg.xbf"
        written = peg.read_bytes()
        peg.unlink()
        report = self.kit()
        self.assertEqual(report["cache"], {"used": True, "from": "memory"}, "the parent is taken: no child runs")
        self.assertFalse(peg.exists(), "nothing ran peg: its file is written when its own model is")
        self.source(plate=44)  # an edit that runs the kit runs peg, its child, which writes its file
        self.kit()
        # Its own model's file again: the same key; its record names the script's bytes as they are now.
        again = previous.of(peg)
        self.assertEqual(again["key"], previous._head(written)[1] and json.loads(previous._head(written)[1])["key"])
        self.assertEqual(again["source"]["sha256"], hashlib.sha256(self.script.read_bytes()).hexdigest())

    def test_a_verifying_warm_build_runs_every_body(self) -> None:
        self.cold()
        (report,) = engine_build.build(self.script, ["kit"], cwd=self.folder, verify=True)
        self.assertEqual((report["cache"]["reason"], report["memo"]["bodies_run"]), ("verifying", 3))
        self.assertEqual(set(report["verify"]["checked"].values()), {"same"})

    def test_a_changed_input_file_builds(self) -> None:
        self.cold()
        # A child's own read, the root's own read, a file read through the engine.
        for change in ("json", "root", "step"):
            self.restart()
            if change == "json":
                (self.folder / "peg.json").write_text(json.dumps({"size": 5}), encoding="utf-8")
            elif change == "root":
                (self.folder / "kit.json").write_text(json.dumps({"thickness": 3}), encoding="utf-8")
            else:
                import build123d as bd

                bd.export_step(bd.Cylinder(3, 5), str(self.folder / "inputs" / "cap.step"))
            report = self.kit()
            named = {"json": self.folder / "peg.json", "root": self.folder / "kit.json",
                     "step": self.folder / "inputs" / "cap.step"}[change]
            self.assertEqual(report["cache"]["reason"], f"{named} changed", change)
            self.assertTrue(report["files"][str(self.xbf)]["written"])
        gone = self.folder / "peg.json"
        gone.unlink()
        self.restart()
        engine_build.build(self.script, ["kit"], cwd=self.folder)  # the body raises: no json
        self.assertTrue(self.xbf.exists(), "a failed build leaves the file")

    def test_the_file_names_its_inputs_by_relative_path_and_holds_no_script_path(self) -> None:
        self.cold()
        text = self.xbf.read_bytes()
        writer, found = previous.scan(self.xbf)
        record = json.loads(found)
        # Relative to the document's folder: XBF/ beside the script; digests, never contents.
        self.assertEqual([row[:2] for row in record["inputs"]], [["read", "../peg.json"], ["file", "../inputs/cap.step"],
                                                                 ["read", "../kit.json"]])
        self.assertTrue(all(len(row[2]) == 64 for row in record["inputs"]))
        self.assertEqual(record["source"], {"kind": "script", "path": "../kit.py", "function": "kit",
                                            "sha256": hashlib.sha256(self.script.read_bytes()).hexdigest()})
        # Each input by the SHA-256 of its bytes, whichever way it was read: what a tree is checked against unrun.
        for kind, path, digest in record["inputs"]:
            self.assertEqual(digest, hashlib.sha256((self.xbf.parent / path).read_bytes()).hexdigest(), path)
        self.assertNotIn(str(self.folder).encode(), text)
        self.assertNotIn(b"thickness", text, "no source text")
        self.assertEqual(writer, document._writer())

    def test_an_xbf_another_program_wrote_is_built_again(self) -> None:
        first = self.cold()
        writer = document._writer().encode()
        self.restart()
        # Another program's writer in its place: the run says whose, and builds.
        self.xbf.write_bytes(first.replace(writer, writer.replace(b"(cadgen ", b"(cadgem ")))
        report = self.kit()
        self.assertEqual(report["cache"]["reason"], "its .xbf was written by another program")
        self.assertTrue(report["files"][str(self.xbf)]["written"], "built again, and its .xbf written over")
        self.assertEqual(self.xbf.read_bytes(), first)

    def test_the_writers_release_is_information_and_another_format_builds_once(self) -> None:
        first = self.cold()
        writer = document._writer().encode()
        release = previous.version().encode()
        # Another cad release in the writer's words: information, as in the closure; the file
        # is taken.
        other_release = writer.replace(b"(cadgen " + release, b"(cadgen " + b"9" * len(release))
        self.restart()
        # (Its document's bytes under its own seal, as that release's build writes them.)
        self.xbf.write_bytes(previous.sealed(first[:-previous.SEALED].replace(writer, other_release)))
        self.assertEqual(self.kit()["cache"], {"used": True, "from": "xbf"})
        # A document of the format before (the key made differently): built again, once.
        # (Its release one digit longer, so the record keeps its length in the file.)
        old = other_release.replace(f"cadgen.engine {previous.FORMAT} (cadgen ".encode() + b"9" * len(release),
                                    b"cadgen.engine xbf/9 (cadgen " + b"9" * (len(release) + 1))
        self.assertEqual(len(old), len(other_release))
        self.restart()
        self.xbf.write_bytes(self.xbf.read_bytes().replace(other_release, old))
        report = self.kit()
        self.assertEqual(report["cache"]["reason"], f"its .xbf was written by {old.decode()}")
        self.restart()
        self.assertEqual(self.kit()["cache"], {"used": True, "from": "xbf"}, "built once, then current")

    def test_a_missing_or_broken_xbf_builds(self) -> None:
        first = self.cold()
        self.restart()
        self.xbf.unlink()
        self.assertEqual(self.kit()["cache"]["reason"], "it has no .xbf")
        self.assertEqual(self.xbf.read_bytes(), first)
        # Its head whole, the rest gone: the closure shows, the document does not read. (Cut
        # right after the closure, in the main label's attributes: OCCT's reader aborts the
        # process on some cuts of a shape section rather than failing, an uncaught
        # Standard_NullObject -- measured at a half of this one, and at a third once the
        # closure grew by its symbols.)
        head = first[: first.index(b"\x00", first.index(b'{"schema":' + json.dumps(previous.SCHEMA).encode())) + 1]
        # Cut so, it has lost its seal, and builds before any reader opens it; under a seal of its bytes as cut, the
        # reader opens it, and it does not read.
        for cut, said in ((head, "its .xbf holds no seal of its bytes"), (previous.sealed(head), "its .xbf does not read")):
            self.restart()
            self.xbf.write_bytes(cut)
            report = self.kit()
            self.assertTrue(report["cache"]["reason"].startswith(said), report["cache"])
            self.assertEqual(self.xbf.read_bytes(), first, "built, and written again whole")

    def test_an_xbf_whose_bytes_are_not_those_its_seal_names_builds_says_so_and_is_written_whole(self) -> None:
        from cad._engine import said

        first = self.cold()
        self.assertIsNone(previous.unsealed(first), "a build's .xbf ends in the seal of its bytes")
        # One byte of the document changed (a bad sync, a disk, a merge tool): its head still holds the model's key,
        # and the kernel's reader would read other geometry, or end the process. One byte of the seal. No seal.
        document_byte, seal_byte = bytearray(first), bytearray(first)
        document_byte[len(first) // 2] ^= 0x55
        seal_byte[-2] ^= 0x01
        damaged = f"its .xbf {previous.DAMAGED}"
        for written, reason, changed in ((bytes(document_byte), damaged, [damaged]),
                                         (bytes(seal_byte), damaged, [damaged]),
                                         (first[:-previous.SEALED], "its .xbf holds no seal of its bytes", None)):
            self.restart()
            self.xbf.write_bytes(written)
            report = self.kit()
            self.assertEqual((report["cache"]["reason"], report["cache"].get("changed")), (reason, changed))
            self.assertGreater(report["memo"]["bodies_run"], 0)
            self.assertEqual(self.xbf.read_bytes(), first, "built, and written again whole")
            if changed:
                self.assertIn(f"\n  rebuilt: {damaged}", said.describe(report, 1.0, True))
        self.restart()
        self.assertEqual(self.kit()["cache"], {"used": True, "from": "xbf"}, "whole again, it is taken")

    def export(self, name: str) -> bytes:
        """The kit's STEP as ``cad export`` writes it, in a process of its own, through an engine
        of the test's own -- its folders, no port of its own choosing -- stopped once the test ends:
        never the developer's engine, state or cache, however the file is run."""
        import subprocess
        import sys

        if not hasattr(self, "engine_env"):
            engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
            self.addCleanup(shutil.rmtree, engine, True)
            self.engine_env = {**os.environ, "CAD_RUNTIME_DIR": str(engine), "CAD_STATE_DIR": str(engine / "state"),
                               "CAD_CACHE_DIR": str(engine / "cache"), "CAD_VIEWER_PORT": "0",
                               "CAD_ENGINE_STANDBY": "0"}
            from tests.python.support.viewer_service import register, start

            register(self.engine_env["CAD_STATE_DIR"])
            start(self.engine_env)
            self.addCleanup(subprocess.run, [sys.executable, "-m", "cad._cli.engine_verbs", "stop"], env=self.engine_env,
                            capture_output=True)
        out = self.folder / name
        done = subprocess.run([sys.executable, "-m", "cad._cli.engine_verbs", "export", str(self.xbf), str(out)],
                              cwd=self.folder, capture_output=True, text=True, env=self.engine_env)
        self.assertEqual(done.returncode, 0, done.stderr)
        # The STEP header's time stamp is the second it was written: masked.
        return re.sub(rb"'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d'", b"'T'", out.read_bytes(), count=1)

    def test_a_taken_document_serves_and_exports_as_the_cold_one(self) -> None:
        from cad._engine import provenance

        self.cold()
        structure = document.Loaded(self.xbf).structure()
        built = structure["prototypes"][0]
        made = provenance.made_by(self.xbf, built["key"], built["faceNames"]["1"])
        self.assertIsNotNone(made, "the file names what made its elements")
        step = self.export("cold.step")
        self.restart()
        self.assertTrue(self.kit()["cache"]["used"])
        again = document.Loaded(self.xbf)
        self.assertEqual(json.loads(json.dumps(again.structure())), json.loads(json.dumps(structure)))
        self.assertEqual(self.export("taken.step"), step)
        # What made its elements is the file's: a taken document answers as the cold one did.
        self.assertEqual(provenance.made_by(self.xbf, built["key"], built["faceNames"]["1"]), made)


HELPER = """
# The plate's dimensions{comment}
WIDTH = {width}


def unused():
    return {unused}
"""

PLATE = """
import json
from pathlib import Path

import build123d as bd
from cad._engine import model

import dims

HERE = Path(__file__).resolve().parent


@model("XBF/plate.xbf")
def plate():
    try:
        depth = json.loads((HERE / "depth.json").read_text())["depth"]
    except FileNotFoundError:
        depth = 10
    plate = bd.Box(dims.WIDTH, depth, 2)
    plate.label = "plate"
    return plate
"""


class ClosureTest(unittest.TestCase):
    """The closure an xbf carries: pointers and digests, every field read back; what a restart
    names when it differs; the code it was built from, packaged and built again."""

    def setUp(self) -> None:
        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-closure-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "plate.py"
        self.xbf = self.folder / "XBF/plate.xbf"
        self.script.write_text(textwrap.dedent(PLATE), encoding="utf-8")
        self.helper()
        (self.folder / "depth.json").write_text(json.dumps({"depth": 6}), encoding="utf-8")
        self.restart()
        self.addCleanup(self.restart)
        memo.install()

    def restart(self) -> None:
        """A new worker: nothing held but the plate's .xbf."""
        engine_restart.restart()

    def helper(self, width: float = 20, comment: str = "", unused: int = 1) -> None:
        path = self.folder / "dims.py"
        path.write_text(textwrap.dedent(HELPER.format(width=width, comment=comment, unused=unused)), encoding="utf-8")
        os.utime(path, ns=(time.time_ns(), time.time_ns()))

    def plate(self, restart: bool = True) -> dict:
        if restart:
            self.restart()
        (report,) = engine_restart.build(self.script, ["plate"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        return report

    def test_the_closure_round_trips_every_field(self) -> None:
        from cad._engine import api

        self.plate()
        record = previous.of(self.xbf)
        self.assertEqual(list(record), ["schema", "engine", "libs", "platform", "environment", "source", "modules",
                                        "inputs", "dependencies", "bodies", "key"])
        self.assertIsNone(record["environment"], "the tests' own environment is none cad made")
        self.assertEqual(record["schema"], "cadgen.engine closure/4")
        version = (Path(__file__).resolve().parents[5] / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(record["engine"]["release"], f"cadgen {version}", "the release VERSION stamps")
        self.assertEqual((record["engine"]["format"], len(record["engine"]["digest"])), ("xbf/10", 32))
        self.assertEqual(set(record["libs"]), {"build123d", "nanocct", "bd_materials", "threejs_materials"})
        self.assertEqual(record["platform"], {"python": platform.python_version(), "system": platform.system(),
                                              "arch": platform.machine()}, "the Python and the machine it ran on")
        self.assertEqual(record["source"], {"kind": "script", "path": "../plate.py", "function": "plate",
                                            "sha256": hashlib.sha256(self.script.read_bytes()).hexdigest()})
        # Each module with what the model reaches in it, and its bytes' SHA-256; no name of the code's.
        self.assertEqual([row[0] for row in record["modules"]], ["../dims.py", "../plate.py"])
        for path, _digest, sha256 in record["modules"]:
            self.assertEqual(sha256, hashlib.sha256((self.xbf.parent / path).read_bytes()).hexdigest(), path)
        self.assertNotIn(b"WIDTH", self.xbf.read_bytes(), "no binding's name")
        self.assertEqual([row[:2] for row in record["inputs"]], [["read", "../depth.json"]])
        self.assertEqual(record["bodies"], 1)
        self.assertEqual(record["key"], previous.key(record))
        # The same record, whole, through every door that reads it.
        self.assertEqual(document.Loaded(self.xbf).closure, record)
        self.assertEqual(api.inspect(self.xbf), record)
        self.assertIn(b"cadgen " + version.encode(), self.xbf.read_bytes()[:4096])

    def test_the_dependency_files_are_recorded_unkeyed_and_inspect_says_how_to_build_it_again(self) -> None:
        import subprocess
        import sys

        from tests.python.support.paths import SOURCE_PATH

        (self.folder / "pyproject.toml").write_text('[project]\nname = "plate"\nversion = "1"\n', encoding="utf-8")
        (self.folder / "uv.lock").write_text("version = 1\n", encoding="utf-8")
        self.plate()
        record = previous.of(self.xbf)
        self.assertEqual(record["dependencies"], [
            ["../pyproject.toml", hashlib.sha256((self.folder / "pyproject.toml").read_bytes()).hexdigest()],
            ["../uv.lock", hashlib.sha256((self.folder / "uv.lock").read_bytes()).hexdigest()]])
        # A lock edited builds nothing again: the dependencies are recorded, never keyed.
        (self.folder / "uv.lock").write_text("version = 1\n# edited\n", encoding="utf-8")
        self.assertEqual(self.plate()["cache"], {"used": True, "from": "xbf"})
        # The recipe: the script and its function, each file the record names by its path here, and its build.
        found = previous.recipe(record, self.xbf.parent, self.folder)
        self.assertEqual((found["script"], found["function"]), (str(self.script), "plate"))
        # Judged against the .xbf's own folder alone, the script beside it lies outside: no build of it, and it is said.
        alone = previous.recipe(record, self.xbf.parent)
        self.assertEqual((alone["script"], alone["build"]), (None, None))
        self.assertIn({"recorded": "../plate.py", "path": str(self.script)}, alone["outside"])
        self.assertEqual([entry["path"] for entry in found["files"]],
                         [str(self.folder / name) for name in ("plate.py", "dims.py", "depth.json", "pyproject.toml",
                                                               "uv.lock")])
        self.assertTrue(found["build"].startswith("cad build ") and found["build"].endswith("plate.py::plate"))
        said = subprocess.run([sys.executable, "-m", "cad._cli", "inspect", str(self.xbf)], capture_output=True,
                              text=True, encoding="utf-8", cwd=self.folder,
                              env={**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_TELEMETRY": "0"})
        self.assertEqual(said.returncode, 0, said.stdout + said.stderr)
        lines = said.stdout.splitlines()
        at = next(index for index, line in enumerate(lines) if line.startswith("rebuild "))
        self.assertIn(found["build"], lines[at])
        self.assertEqual([line.split()[0] for line in lines[at + 1:at + 6]], ["as", "as", "as", "as", "changed"])
        self.assertTrue(lines[at + 5].endswith("uv.lock"))

    def test_a_comment_changes_no_module_and_a_code_edit_names_its_module(self) -> None:
        self.plate()
        before = {row[0]: row[1] for row in previous.of(self.xbf)["modules"]}
        # A comment, and an edit to a function the model does not reach: nothing it is made of.
        self.helper(comment=", in millimetres", unused=2)
        self.assertEqual(self.plate()["cache"], {"used": True, "from": "xbf"})
        self.helper(width=24)
        report = self.plate()
        self.assertEqual(report["cache"]["changed"], [f"{self.folder / 'dims.py'}: WIDTH changed"])
        after = {row[0]: row[1] for row in previous.of(self.xbf)["modules"]}
        self.assertEqual({path for path in before if before[path] != after[path]}, {"../dims.py"})

    def test_an_input_edit_names_its_file_and_a_missing_one_builds_cleanly(self) -> None:
        self.plate()
        (self.folder / "depth.json").write_text(json.dumps({"depth": 7}), encoding="utf-8")
        self.assertEqual(self.plate()["cache"]["changed"], [f"{self.folder / 'depth.json'} changed"])
        (self.folder / "depth.json").unlink()
        report = self.plate()
        self.assertEqual(report["cache"]["changed"], [f"{self.folder / 'depth.json'} is missing"])
        self.assertTrue(report["files"][str(self.xbf)]["written"])
        # Found missing is an input too: the next restart takes the file.
        self.assertEqual(previous.of(self.xbf)["inputs"][0][2], None)
        self.assertEqual(self.plate()["cache"], {"used": True, "from": "xbf"})

    def test_a_commit_is_nothing_to_the_engine_and_a_no_op_after_one_writes_nothing(self) -> None:
        import subprocess
        from unittest import mock

        git = ["git", "-C", str(self.folder), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "fixture"]):
            subprocess.run([*git, *args], check=True, capture_output=True)
        asked = []
        run, popen = subprocess.run, subprocess.Popen

        def watched(real):
            def call(args, *rest, **options):
                if isinstance(args, (list, tuple)) and args and Path(str(args[0])).name.startswith("git"):
                    asked.append(args)
                return real(args, *rest, **options)
            return call

        def watching():
            return mock.patch.multiple(subprocess, run=watched(run), Popen=watched(popen))

        with watching():
            self.plate()
        self.assertNotIn("commit", previous.of(self.xbf)["source"])
        written = self.xbf.read_bytes(), self.xbf.stat().st_mtime_ns
        (self.folder / "notes.txt").write_text("x", encoding="utf-8")
        for args in (["add", "-A"], ["commit", "-q", "-m", "notes"]):
            subprocess.run([*git, *args], check=True, capture_output=True)
        with watching():
            report = self.plate()
        self.assertEqual(asked, [], "the engine calls no git")
        # The no-op after a commit: taken from the cache, nothing written, the same bytes.
        self.assertEqual(report["cache"], {"used": True, "from": "xbf"})
        self.assertFalse(report["files"][str(self.xbf)]["written"])
        self.assertEqual((self.xbf.read_bytes(), self.xbf.stat().st_mtime_ns), written)

    def test_the_key_covers_format_libs_system_arch_and_code_but_not_release_or_python(self) -> None:
        self.plate()
        record = previous.of(self.xbf)

        def copy(**fields: dict) -> dict:
            other = json.loads(json.dumps(record))
            for name, values in fields.items():
                other[name] = {**other[name], **values}
            return other

        self.assertEqual(previous.key(copy(engine={"digest": "0" * 32}, libs={"numpy": "0.1"})), record["key"],
                         "the engine's code digest and numpy are information")
        # Two closures that differ in the architecture alone: an x86-64 kernel writes other bytes.
        arm, intel = copy(platform={"arch": "arm64"}), copy(platform={"arch": "x86_64"})
        self.assertNotEqual(previous.key(arm), previous.key(intel))
        for name, values in (("engine", {"release": "cadgen 99.0.0"}), ("platform", {"python": "3.99.0"})):
            self.assertEqual(previous.key(copy(**{name: values})), record["key"], f"{name} {values} is recorded only")
        for name, values in (("engine", {"format": "xbf/1"}), ("libs", {"build123d": "0.0.1"}),
                             ("libs", {"nanocct": "7.0.0"}),
                             ("libs", {"bd_materials": "0.0.1"}), ("libs", {"threejs_materials": "0.0.1"}),
                             ("platform", {"system": "Plan 9"})):
            self.assertNotEqual(previous.key(copy(**{name: values})), record["key"], f"{name} {values} is keyed")
        # The same closure on the same toolchain is the same key, made again anywhere.
        self.assertEqual(previous.key(json.loads(previous.text(record))), record["key"])
        self.assertEqual(previous.key(copy(platform=previous._platform(), engine=previous._engine())), record["key"])

    def test_another_release_or_python_takes_the_document_without_a_rebuild_reason(self) -> None:
        from types import SimpleNamespace
        from unittest import mock

        self.plate()
        record = previous.of(self.xbf)
        for field, value in (("engine", {**previous._engine(), "release": "cadgen 99.0.0"}),
                             ("platform", {**previous._platform(), "python": "3.99.0"})):
            with self.subTest(field=field), mock.patch.object(previous, f"_{field}", lambda: value):
                report = self.plate()
                key, changes = previous.again(record, SimpleNamespace(script=self.script, name="plate"),
                                              self.xbf.parent, {previous.absolute(row[0], self.xbf.parent): row[1]
                                                                for row in record["modules"]})
            self.assertEqual((report["cache"], report["memo"]["bodies_run"]),
                             ({"used": True, "from": "xbf"}, 0))
            self.assertEqual((key, changes), (record["key"], []))
            self.assertEqual(previous.of(self.xbf), record, "the taken document keeps its recorded toolchain")

    def test_another_system_or_architecture_builds_and_says_so(self) -> None:
        from unittest import mock

        self.plate()
        here = previous._platform()
        there = {**here, "python": "3.99.0", "system": "Plan 9",
                 "arch": "x86_64" if here["arch"] != "x86_64" else "arm64"}
        with mock.patch.object(previous, "_platform", lambda: there):
            report = self.plate()
        self.assertEqual(report["cache"]["changed"], [f"{here['system']} became Plan 9",
                                                      f"{here['arch']} became {there['arch']}"])
        self.assertEqual(previous.of(self.xbf)["platform"], there, "the closure names what it was built with")

    def test_a_document_built_on_ocp_is_built_once_again_naming_the_kernel_s_change(self) -> None:
        # build123d 0.14 ran on OCP, and the closures of its builds name it where ours name nanocct: another key,
        # with the same schema and format, so the build runs once and says the binding changed.
        import json
        from types import SimpleNamespace

        self.plate()
        record = previous.of(self.xbf)
        libs = dict(record["libs"])
        libs["OCP"] = "8.0.1.1.0"
        built = libs.pop("nanocct")
        earlier = json.loads(json.dumps({**record, "libs": {**libs, "build123d": "0.14.0"}}))
        key, changes = previous.again(earlier, SimpleNamespace(script=self.script, name="plate"), self.xbf.parent,
                                      {previous.absolute(row[0], self.xbf.parent): row[1] for row in record["modules"]})
        self.assertNotEqual(previous.key(earlier), key)
        self.assertEqual(key, record["key"], "the key of the build made now")
        self.assertEqual(changes, [f"the kernel binding OCP 8.0.1.1.0 became nanocct {built}",
                                   f"build123d 0.14.0 became {record['libs']['build123d']}"])




# Models with no file: each body says it ran in a log it appends to (written, so never one of its
# inputs), and reads a file itself; the plate reads a STEP through the engine and calls the peg.
WARM = """
import json
from pathlib import Path

import build123d as bd
from cad._engine import model, read_step

import dims

HERE = Path(__file__).resolve().parent


def ran(name):
    with open(HERE / "ran.log", "a", encoding="utf-8") as handle:
        handle.write(name + "\\n")


@model
def peg():
    ran("peg")
    peg = bd.Cylinder(dims.RADIUS, json.loads((HERE / "peg.json").read_text())["height"])
    peg.label = "{peg}"
    return peg


@model
def plate():
    ran("plate")
    plate = bd.Box({width}, json.loads((HERE / "plate.json").read_text())["depth"], 2)
    plate.label = "plate"
    cap = read_step(HERE / "cap.step")
    return bd.Compound(children=[plate, peg().shape.moved(bd.Pos(0, 0, 6)), cap.moved(bd.Pos(10, 0, 8))],
                       label="plate")
"""


class WarmModelTest(unittest.TestCase):
    """A model with no file built in this worker: an unchanged warm build takes its document from
    memory by its key and runs no body, as one with an xbf does; a change to anything the key
    covers -- the script, a module it imports, a file a body reads itself or through the engine, a
    child model's code or its reads -- runs what it reaches again."""

    def setUp(self) -> None:
        import build123d as bd

        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-warm-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "plate.py"
        self.source()
        self.write("dims.py", "RADIUS = 2\n")
        self.write("peg.json", json.dumps({"height": 10}))
        self.write("plate.json", json.dumps({"depth": 6}))
        bd.export_step(bd.Cylinder(3, 4), str(self.folder / "cap.step"))
        self.restart()
        self.addCleanup(self.restart)
        memo.install()

    def restart(self) -> None:
        from cad._engine.kernel import memo

        memo.clear()
        engine_build._WRITTEN.clear()
        engine_build._PARTS.clear()

    def write(self, name: str, text: str) -> None:
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        os.utime(path, ns=(time.time_ns(), time.time_ns()))

    def source(self, width: float = 40, peg: str = "peg") -> None:
        self.write("plate.py", textwrap.dedent(WARM.format(width=width, peg=peg)))

    def build(self, name: str = "plate") -> dict:
        (report,) = engine_build.build(self.script, [name], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        return report

    def ran(self) -> list[str]:
        """The bodies that ran since the last call, in order."""
        log = self.folder / "ran.log"
        found = log.read_text(encoding="utf-8").split() if log.exists() else []
        log.unlink(missing_ok=True)
        return found

    def test_an_unchanged_warm_build_takes_its_document_and_runs_no_body(self) -> None:
        self.build()
        self.assertEqual(self.ran(), ["plate", "peg"])
        for _ in range(2):
            report = self.build()
            self.assertEqual((report["cache"], report["bodies"], self.ran()),
                             ({"used": True, "from": "memory"}, {"plate.py::plate": "loaded"}, []))
            self.assertEqual((report["memo"]["bodies_run"], report["memo"]["bodies_skipped"],
                              report["memo"]["bodies_loaded"]), (0, 0, 2))
            # Its .xbf, compared and kept: a take writes nothing.
            self.assertEqual([row["written"] for row in report["files"].values()], [False])
        # The child, built in the plate's run, is taken alike.
        self.assertEqual((self.build("peg")["cache"], self.ran()), ({"used": True, "from": "memory"}, []))

    def test_a_change_to_anything_its_key_covers_runs_what_it_reaches(self) -> None:
        import build123d as bd

        self.build()
        self.ran()
        changes = (
            ("the script", lambda: self.source(width=44), f"{self.folder / 'plate.py'}: plate changed", ["plate"]),
            ("a module it imports", lambda: self.write("dims.py", "RADIUS = 3\n"),
             f"{self.folder / 'dims.py'}: RADIUS changed", ["plate", "peg"]),
            ("a file the body reads", lambda: self.write("plate.json", json.dumps({"depth": 7})),
             f"{self.folder / 'plate.json'} changed", ["plate"]),
            ("a file read through the engine", lambda: bd.export_step(bd.Cylinder(3, 5), str(self.folder / "cap.step")),
             f"{self.folder / 'cap.step'} changed", ["plate"]),
            ("a child model's code", lambda: self.source(width=44, peg="pin"), f"{self.folder / 'plate.py'}: peg changed",
             ["plate", "peg"]),
            ("a file the child reads", lambda: self.write("peg.json", json.dumps({"height": 12})),
             f"{self.folder / 'peg.json'} changed",
             ["plate", "peg"]),
        )
        for what, change, said, ran in changes:
            change()
            report = self.build()
            self.assertEqual((report["cache"]["changed"], self.ran()), ([said], ran), what)
            again = self.build()
            self.assertEqual((again["cache"], self.ran()), ({"used": True, "from": "memory"}, []), what)
        # What the last build made, taken: the cold build of the same code makes it too.
        held = engine_build.held(self.script, "plate").structure
        self.restart()
        self.build()
        self.assertEqual(json.loads(json.dumps(engine_build.held(self.script, "plate").structure)),
                         json.loads(json.dumps(held)))


    def test_a_file_changed_under_the_same_size_and_times_builds_warm_and_after_a_restart(self) -> None:
        # Two saves of one length inside one tick of a coarse filesystem clock, or a copy that keeps its times:
        # the closure and the body's retention both go by the bytes, so the run that says the file changed
        # runs the body that reads it.
        data = self.folder / "plate.json"
        for depth, restart in ((7, False), (8, True)):
            self.build()
            self.ran()
            before = data.stat()
            data.write_text(json.dumps({"depth": depth}), encoding="utf-8")
            os.utime(data, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assertEqual((data.stat().st_size, data.stat().st_mtime_ns), (before.st_size, before.st_mtime_ns))
            if restart:
                self.restart()
            report = self.build()
            if not restart:
                self.assertEqual(report["cache"]["changed"], [f"{self.folder / 'plate.json'} changed"])
            self.assertEqual((report["bodies"]["plate.py::plate"], self.ran()[:1]), ("run", ["plate"]), depth)
            self.assertEqual(report["facts"]["bounds"][1], float(depth))


# A script whose module reads its environment as it is imported.
ENVIRONED = """
import os

import build123d as bd
from cad._engine import model

WIDTH = float(os.environ.get("ENGINE_TEST_WIDTH", "10"))


@model("XBF/strip.xbf")
def strip():
    return bd.Box(WIDTH, 4, 1)
"""


class LoadTest(unittest.TestCase):
    """One run's calls of a script are served from one load of it (``build._Load``) only while
    what the load read stands: its files, and the environment it ran in."""

    def setUp(self) -> None:
        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-load-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "strip.py"
        self.script.write_text(textwrap.dedent(ENVIRONED), encoding="utf-8")
        self.restart()
        self.addCleanup(self.restart)
        memo.install()

    def restart(self) -> None:
        from cad._engine.kernel import memo

        memo.clear()
        engine_build._WRITTEN.clear()
        engine_build._PARTS.clear()
        engine_build._LOAD.clear()

    def strip(self, width: str) -> dict:
        """One call of the run's: ``strip`` built with the environment saying ``width``."""
        from unittest import mock

        with mock.patch.dict(os.environ, {"ENGINE_TEST_WIDTH": width}):
            (report,) = engine_build.build(self.script, ["strip"], cwd=self.folder, run="one run")
        self.assertTrue(report["ok"], report)
        return report

    def test_a_call_in_another_environment_loads_the_script_again(self) -> None:
        self.assertEqual(self.strip("10")["facts"]["bounds"], [10.0, 4.0, 1.0])
        self.assertEqual(self.strip("10")["cache"], {"used": True, "from": "memory"}, "taken: its load is kept")
        # The program changed its environment between two calls: the import reads another width.
        report = self.strip("20")
        self.assertEqual(report["cache"]["changed"], [f"{self.folder / 'strip.py'}: WIDTH changed"])
        self.assertEqual(report["facts"]["bounds"], [20.0, 4.0, 1.0])

    def test_a_file_the_load_read_that_changed_under_the_same_size_and_times_loads_the_script_again(self) -> None:
        data = self.folder / "height.txt"
        data.write_text("4", encoding="utf-8")
        self.script.write_text(textwrap.dedent(ENVIRONED).replace(
            "bd.Box(WIDTH, 4, 1)", "bd.Box(WIDTH, HEIGHT, 1)").replace(
            "WIDTH = ", "HEIGHT = float(open(__file__[:-len('strip.py')] + 'height.txt').read())\nWIDTH = "),
            encoding="utf-8")
        self.assertEqual(self.strip("10")["facts"]["bounds"], [10.0, 4.0, 1.0])
        self.assertEqual(self.strip("10")["cache"], {"used": True, "from": "memory"}, "taken: its load is kept")
        before = data.stat()
        data.write_text("6", encoding="utf-8")
        os.utime(data, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual((data.stat().st_size, data.stat().st_mtime_ns), (before.st_size, before.st_mtime_ns))
        self.assertEqual(self.strip("10")["facts"]["bounds"], [10.0, 6.0, 1.0])

    def test_a_load_that_started_a_program_loads_again_at_the_next_call(self) -> None:
        # What the program said is in no file the load read: a later call asks it again.
        said = self.folder / "said.txt"
        said.write_text("4", encoding="utf-8")
        self.script.write_text(textwrap.dedent(ENVIRONED).replace(
            "bd.Box(WIDTH, 4, 1)", "bd.Box(WIDTH, HEIGHT, 1)").replace(
            "WIDTH = ", "import subprocess, sys\nHEIGHT = float(subprocess.run([sys.executable, '-c', 'import sys; "
            "print(open(sys.argv[1]).read())', __file__[:-len('strip.py')] + 'said.txt'], capture_output=True, "
            "text=True, check=True).stdout)\nWIDTH = "), encoding="utf-8")
        self.assertEqual(self.strip("10")["facts"]["bounds"], [10.0, 4.0, 1.0])
        self.assertEqual(self.strip("10")["cache"], {"used": True, "from": "memory"}, "taken: nothing changed")
        said.write_text("6", encoding="utf-8")
        report = self.strip("10")
        self.assertFalse(report["cache"]["used"], report["cache"])
        self.assertEqual(report["facts"]["bounds"], [10.0, 6.0, 1.0])


# Models that name a file by a path relative to the working folder -- a body's own open, an import through the
# engine, a shape the script's load imported -- and one that names its file by its own folder's path.
RELATIVE = """
from pathlib import Path

import build123d as bd
from cad._engine import model

LOADED = bd.import_step("in.step")


@model("opened.xbf")
def opened():
    with open("width.txt", encoding="utf-8") as handle:
        return bd.Box(float(handle.read()), 1, 1)


@model("imported.xbf")
def imported():
    return bd.import_step("in.step")


@model("loaded.xbf")
def loaded():
    return LOADED


@model("beside.xbf")
def beside():
    with open(Path(__file__).resolve().parent / "width.txt", encoding="utf-8") as handle:
        return bd.Box(float(handle.read()), 2, 2)
"""

# Models that make a name relative to the working folder absolute before they open it -- in a body, and as the
# script loads a value the key cannot take by what it is: what they open names the working folder's file all the same.
ABSOLUTE = """
import os
from pathlib import Path

import build123d as bd
from cad._engine import model

MADE = bd.import_step(os.path.abspath("in.step"))


@model("resolved.xbf")
def resolved():
    return bd.Box(float(Path("width.txt").resolve().read_text(encoding="utf-8")), 1, 1)


@model("joined.xbf")
def joined():
    return bd.Box(float((Path.cwd() / "width.txt").read_text(encoding="utf-8")), 1, 1)


@model("absolute.xbf")
def absolute():
    with open(os.path.abspath("width.txt"), encoding="utf-8") as handle:
        return bd.Box(float(handle.read()), 1, 1)


@model("made.xbf")
def made():
    return MADE
"""

# A model whose code imports a module that reads the working folder as it loads: a library's, first in a body and as
# the script loads, and one of its own.
IMPORTING = """
from pathlib import Path

import build123d as bd
from cad._engine import model

import loadedlib

MADE = bd.Box(float((Path(__file__).parent / "width.txt").read_text(encoding="utf-8")), 1, 1)


@model("loaded.xbf")
def loaded():
    return bd.Compound(children=[MADE])


@model("lazy.xbf")
def lazy():
    import lazylib

    return bd.Box(3, 1, 1)


@model("own.xbf")
def own():
    import ownmod

    return bd.Box(3, 1, 1)
"""
# The module's load reads the working folder, as multiprocessing.process's does.
FOLDER_AT_IMPORT = "import os\n\nORIGINAL_DIR = os.path.abspath(os.getcwd())\n"


class WorkingFolderTest(unittest.TestCase):
    """A path relative to the working folder names that folder's file: a model whose body, or the load it is held to,
    named a file so is held to the folder the path resolved in, and built again from another, warm and after a
    restart, saying why (``memo._relative_named``); one that names its files by their own paths is taken from any."""

    def setUp(self) -> None:
        import build123d as bd

        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-relative-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.other = self.folder / "other"
        self.other.mkdir()
        for folder, width in ((self.folder, 10), (self.other, 30)):
            (folder / "width.txt").write_text(str(width), encoding="utf-8")
            bd.export_step(bd.Box(width, 1, 1), str(folder / "in.step"))
        self.script = self.folder / "relative.py"
        self.script.write_text(textwrap.dedent(RELATIVE), encoding="utf-8")
        self.absolute = self.folder / "absolute.py"
        self.absolute.write_text(textwrap.dedent(ABSOLUTE), encoding="utf-8")
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        self.addCleanup(os.chdir, os.getcwd())
        memo.install()

    def build(self, name: str, folder: Path, script: Path | None = None) -> dict:
        """``name`` built by a run in ``folder``, as its worker runs one: in that working folder."""
        os.chdir(folder)
        (report,) = engine_restart.build(script or self.script, [name], cwd=folder)
        self.assertTrue(report["ok"], report)
        return report

    def held_to_the_folder(self, name: str, script: Path) -> None:
        """``name`` built in the folder, taken there, held to it, and built again from the other, warm and after a
        restart, saying why."""
        said = "the working folder its relative paths resolve in is {}, not {}"
        self.assertEqual(self.build(name, self.folder, script)["facts"]["bounds"][0], 10.0)
        self.assertEqual(self.build(name, self.folder, script)["cache"], {"used": True, "from": "memory"})
        self.assertIn(["folder", "."], previous.of(self.folder / f"{name}.xbf")["inputs"])
        report = self.build(name, self.other, script)
        self.assertEqual((report["facts"]["bounds"][0], report["cache"]["changed"]),
                         (30.0, [said.format(self.other, self.folder)]))
        engine_restart.restart()
        self.assertEqual(self.build(name, self.other, script)["cache"], {"used": True, "from": "xbf"})
        engine_restart.restart()
        report = self.build(name, self.folder, script)
        self.assertEqual((report["facts"]["bounds"][0], report["cache"]["changed"]),
                         (10.0, [said.format(self.folder, self.other)]))

    def test_a_model_that_named_a_file_by_a_relative_path_builds_from_another_folder(self) -> None:
        for name in ("opened", "imported", "loaded"):
            with self.subTest(model=name):
                self.held_to_the_folder(name, self.script)

    def test_a_model_that_made_a_relative_name_absolute_builds_from_another_folder(self) -> None:
        # Reading the working folder to make a name absolute is naming its file: in a body, and as the script loads.
        for name in ("resolved", "joined", "absolute", "made"):
            with self.subTest(model=name):
                self.held_to_the_folder(name, self.absolute)

    def test_a_model_that_names_its_files_by_their_own_paths_is_taken_from_any_folder(self) -> None:
        self.assertEqual(self.build("beside", self.folder)["facts"]["bounds"], [10.0, 2.0, 2.0])
        self.assertEqual(self.build("beside", self.other)["cache"], {"used": True, "from": "memory"})
        engine_restart.restart()
        self.assertEqual(self.build("beside", self.other)["cache"], {"used": True, "from": "xbf"})
        self.assertNotIn("folder", [row[0] for row in previous.of(self.folder / "beside.xbf")["inputs"]])

    def test_a_library_module_that_reads_the_working_folder_as_it_loads_holds_no_model_to_it(self) -> None:
        from cad._engine.kernel import trace

        site = self.folder / "lib" / "site-packages"
        site.mkdir(parents=True)
        for name in ("loadedlib", "lazylib"):
            (site / f"{name}.py").write_text(FOLDER_AT_IMPORT, encoding="utf-8")
            self.addCleanup(sys.modules.pop, name, None)
        (self.folder / "ownmod.py").write_text(FOLDER_AT_IMPORT, encoding="utf-8")
        script = self.folder / "importing.py"
        script.write_text(textwrap.dedent(IMPORTING), encoding="utf-8")
        trace._library_roots.cache_clear()
        self.addCleanup(trace._library_roots.cache_clear)
        with mock.patch.object(sys, "path", [str(site), *sys.path]):
            for name in ("loaded", "lazy"):  # each the first to import its module
                with self.subTest(model=name):
                    self.build(name, self.folder, script)
                    self.assertNotIn("folder", [row[0] for row in previous.of(self.folder / f"{name}.xbf")["inputs"]])
                    self.assertEqual(self.build(name, self.other, script)["cache"], {"used": True, "from": "memory"})
            # The model's own module is loaded again each build, and reads the folder each time.
            self.build("own", self.folder, script)
            self.assertIn(["folder", "."], previous.of(self.folder / "own.xbf")["inputs"])
            self.assertEqual(self.build("own", self.other, script)["cache"]["changed"],
                             [f"the working folder its relative paths resolve in is {self.other}, not {self.folder}"])

    def test_a_path_resolved_where_realpath_asks_the_working_folder_first_reads_it_only_when_relative(self) -> None:
        # Windows' os.path.realpath before Python 3.13 asks os.getcwd() first, whatever the path, and Path.resolve
        # with it: run here as that one does, on every system.
        import ntpath

        names = {"__name__": "ntpath", "os": os, "normpath": os.path.normpath, "_realpath": os.path.realpath}
        exec(compile(textwrap.dedent("""
            def realpath(path, *, strict=False):
                path = normpath(path)
                cwd = os.getcwd()  # first, whatever the path
                return _realpath(path, strict=strict)
        """), ntpath.__file__, "exec"), names)
        with mock.patch.object(os.path, "realpath", names["realpath"]):
            self.test_a_model_that_names_its_files_by_their_own_paths_is_taken_from_any_folder()
            self.held_to_the_folder("resolved", self.absolute)


# Models made of what a folder holds: a body that globs it, one that walks it and its folders, and one made of the
# shapes the script's load made of the files it listed.
LISTING = """
import json
import os
from pathlib import Path

import build123d as bd
from cad._engine import model

HERE = Path(__file__).resolve().parent
MADE = [bd.Pos(0, 3 * i, 0) * bd.Box(json.loads(p.read_text())["w"], 1, 1)
        for i, p in enumerate(sorted((HERE / "parts").glob("*.json")))]


def boxes(paths):
    return bd.Compound(children=[bd.Pos(0, 3 * i, 0) * bd.Box(json.loads(Path(path).read_text())["w"], 1, 1)
                                 for i, path in enumerate(sorted(paths))])


@model("globbed.xbf")
def globbed():
    return boxes((HERE / "parts").glob("*.json"))


@model("walked.xbf")
def walked():
    return boxes(os.path.join(top, name) for top, _, names in os.walk(HERE / "parts") for name in names)


@model("made.xbf")
def made():
    return bd.Compound(children=MADE)
"""


class ListedFolderTest(unittest.TestCase):
    """A folder a body lists, or the script's load lists where the body is held to what the load read, is one of the
    model's inputs by what a listing of it shows (``memo._ListInput``): a file added to it builds the model, warm and
    after a restart, saying which folder changed; with nothing changed it is taken."""

    def setUp(self) -> None:
        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-listed-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        (self.folder / "parts" / "deep").mkdir(parents=True)
        self.script = self.folder / "listing.py"
        self.script.write_text(textwrap.dedent(LISTING), encoding="utf-8")
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        memo.install()

    def put(self, name: str, width: float) -> None:
        (self.folder / name).write_text(json.dumps({"w": width}), encoding="utf-8")

    def build(self, name: str) -> dict:
        (report,) = engine_restart.build(self.script, [name], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        return report

    def test_a_file_added_to_a_folder_a_model_listed_builds_it_warm_and_after_a_restart(self) -> None:
        for name, listed in (("globbed", "parts"), ("walked", "parts/deep"), ("made", "parts")):
            with self.subTest(model=name):
                for file in (self.folder / "parts").rglob("*.json"):
                    file.unlink()
                self.put("parts/a.json", 3)
                self.put("parts/deep/b.json", 2)
                self.assertEqual(self.build(name)["facts"]["bounds"][0], 3.0)
                self.assertEqual(self.build(name)["cache"], {"used": True, "from": "memory"})
                self.assertIn(listed, [row[1] for row in previous.of(self.folder / f"{name}.xbf")["inputs"]
                                       if row[0] == "list"])
                engine_restart.restart()
                self.assertEqual(self.build(name)["cache"], {"used": True, "from": "xbf"})
                self.put(f"{listed}/c.json", 5)
                engine_restart.restart()
                report = self.build(name)
                self.assertEqual((report["facts"]["bounds"][0], report["cache"]["changed"]),
                                 (5.0, [f"the folder {self.folder / listed} changed"]))
                self.assertEqual(self.build(name)["cache"], {"used": True, "from": "memory"})
                (self.folder / listed / "c.json").rename(self.folder / listed / "d.json")
                report = self.build(name)
                self.assertEqual((report["facts"]["bounds"][0], report["cache"]["changed"]),
                                 (5.0, [f"{self.folder / listed / 'c.json'} is missing",
                                        f"the folder {self.folder / listed} changed"]),
                                 "a file renamed, warm")


# A model whose body asks a program what a file holds, and one made of what the script's load asked it.
STARTED = """
import subprocess
import sys
from pathlib import Path

import build123d as bd
from cad._engine import model

HERE = Path(__file__).resolve().parent
ASK = [sys.executable, "-c", "import json, sys; print(json.load(open(sys.argv[1]))['w'])", str(HERE / "cfg.json")]
MADE = bd.Box(float(subprocess.run(ASK, capture_output=True, text=True, check=True).stdout), 1, 1)


@model("ran.xbf")
def ran():
    return bd.Box(float(subprocess.run(ASK, capture_output=True, text=True, check=True).stdout), 1, 1)


@model("made.xbf")
def made():
    return bd.Compound(children=[MADE])
"""


class StartedProgramTest(unittest.TestCase):
    """A model whose body, or the load it is held to, started a program took in what no file of its closure holds
    (``memo._start_heard``): its document holds no key, so it builds on every run, warm and after a restart, and what
    the program read is what it is made of."""

    def setUp(self) -> None:
        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-started-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "started.py"
        self.script.write_text(textwrap.dedent(STARTED), encoding="utf-8")
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        memo.install()

    def build(self, name: str, width: float) -> dict:
        (self.folder / "cfg.json").write_text(json.dumps({"w": width}), encoding="utf-8")
        (report,) = engine_restart.build(self.script, [name], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        return report

    def test_a_model_that_started_a_program_builds_warm_and_after_a_restart(self) -> None:
        for name in ("ran", "made"):
            with self.subTest(model=name):
                self.assertEqual(self.build(name, 3)["facts"]["bounds"][0], 3.0)
                self.assertIsNone(previous.of(self.folder / f"{name}.xbf")["key"])
                report = self.build(name, 4)
                self.assertEqual((report["cache"]["used"], report["cache"]["reason"], report["facts"]["bounds"][0]),
                                 (False, "its last build wrote no key", 4.0))
                engine_restart.restart()
                report = self.build(name, 5)
                self.assertEqual((report["cache"]["used"], report["cache"]["reason"], report["facts"]["bounds"][0]),
                                 (False, "its .xbf holds no key", 5.0))


THREADED = """
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import build123d as bd
from cad._engine import model

HERE = Path(__file__).resolve().parent


def width(name):
    return json.loads((HERE / name).read_text())["w"]


with ThreadPoolExecutor(1) as POOL:
    MADE = bd.Box(POOL.submit(width, "cfg.json").result(), 1, 1)


@model("ran.xbf")
def ran():
    with ThreadPoolExecutor(2) as pool:
        return bd.Box(list(pool.map(width, ["cfg.json"]))[0], 1, 1)


@model("made.xbf")
def made():
    return bd.Compound(children=[MADE])
"""


class ThreadReadTest(unittest.TestCase):
    """A model whose body, or the load it is held to, read a file on a thread it started took in what no key holds
    (``memo._thread_took``): its document holds no key, so it builds on every run, warm and after a restart, and what
    the thread read is what it is made of."""

    def setUp(self) -> None:
        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-threaded-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "threaded.py"
        self.script.write_text(textwrap.dedent(THREADED), encoding="utf-8")
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        memo.install()

    def build(self, name: str, width: float) -> dict:
        (self.folder / "cfg.json").write_text(json.dumps({"w": width}), encoding="utf-8")
        (report,) = engine_restart.build(self.script, [name], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        return report

    def test_a_model_that_read_on_a_thread_builds_warm_and_after_a_restart(self) -> None:
        for name in ("ran", "made"):
            with self.subTest(model=name):
                self.assertEqual(self.build(name, 3)["facts"]["bounds"][0], 3.0)
                self.assertIsNone(previous.of(self.folder / f"{name}.xbf")["key"])
                report = self.build(name, 4)
                self.assertEqual((report["cache"]["used"], report["cache"]["reason"], report["facts"]["bounds"][0]),
                                 (False, "its last build wrote no key", 4.0))
                engine_restart.restart()
                report = self.build(name, 5)
                self.assertEqual((report["cache"]["used"], report["cache"]["reason"], report["facts"]["bounds"][0]),
                                 (False, "its .xbf holds no key", 5.0))


# Models that load code as they run, each another way, and one that names all it loads.
LOADING = """
import importlib
import importlib.util
import json
import runpy
import sys
from importlib import import_module as load
from pathlib import Path

import build123d as bd
from cad._engine import model

import chooser
import registry

HERE = Path(__file__).resolve().parent
# A value with no canonical form, made of a file as the script loads.
TABLE = registry.Table(json.loads((HERE / "table.json").read_text()))


@model("XBF/by_name.xbf")
def by_name():  # a module by a name its run computes
    return bd.Box(importlib.import_module("part_" + "a").SIZE, 1, 1)


@model("XBF/by_dunder.xbf")
def by_dunder():
    return bd.Box(__import__("part_" + "b").SIZE, 1, 1)


@model("XBF/by_helper.xbf")
def by_helper():  # another module does the loading
    return bd.Box(chooser.named("part_c").SIZE, 1, 1)


@model("XBF/by_registry.xbf")
def by_registry():  # a registry its load filled from a package's folder
    return bd.Box(registry.SIZES["d"](), 1, 1)


@model("XBF/by_text.xbf")
def by_text():  # the text of a file, executed
    scope = {{}}
    exec((HERE / "part_e.py").read_text(), scope)
    return bd.Box(scope["SIZE"], 1, 1)


@model("XBF/by_path.xbf")
def by_path():  # a loader driven by hand
    spec = importlib.util.spec_from_file_location("anything", HERE / "part_f.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return bd.Box(module.SIZE, 1, 1)


@model("XBF/by_run.xbf")
def by_run():
    return bd.Box(runpy.run_path(str(HERE / "part_g.py"))["SIZE"], 1, 1)


@model("XBF/by_alias.xbf")
def by_alias():  # the loader under another name, and a module the load left in memory
    return bd.Box(load("plugins." + "h").size(), 1, 1)


@model("XBF/by_folder.xbf")
def by_folder():  # a folder its run puts on the path
    sys.path.insert(0, str(HERE / "vendor"))
    try:
        import vendored
    finally:
        sys.path.remove(str(HERE / "vendor"))
    return bd.Box(vendored.SIZE, 1, 1)


@model("XBF/by_table.xbf")
def by_table():
    return bd.Box(TABLE.rows["size"], 1, 1)


@model("XBF/plain.xbf")
def plain():  # names all it loads: an import statement in its body
    import dims
    return bd.Box(dims.SIZE, {plain}, 1)
"""
LOADED = {
    "chooser.py": "import importlib\n\n\ndef named(name):\n    return importlib.import_module(name)\n",
    "registry.py": "import importlib\nimport pkgutil\nimport threading\n\nimport plugins\n\nSIZES = {}\n"
                   "for found in pkgutil.iter_modules(plugins.__path__):\n"
                   "    SIZES[found.name] = importlib.import_module('plugins.' + found.name).size\n\n\n"
                   "class Table:\n    def __init__(self, rows):\n        self.rows, self.lock = rows, threading.Lock()\n",
    "plugins/__init__.py": "",
    "plugins/d.py": "def size():\n    return 2\n",
    "plugins/h.py": "def size():\n    return 2\n",
    "vendor/vendored.py": "SIZE = 2\n",
    "dims.py": "SIZE = 2\n",
    "table.json": '{"size": 2}',
    **{f"part_{letter}.py": "SIZE = 2\n" for letter in "abcefg"},
}
# Each model that loads code as it runs, with the file its size comes from and that file saying 5.
LOADS = {
    "by_name": ("part_a.py", "SIZE = 5\n"), "by_dunder": ("part_b.py", "SIZE = 5\n"),
    "by_helper": ("part_c.py", "SIZE = 5\n"), "by_registry": ("plugins/d.py", "def size():\n    return 5\n"),
    "by_text": ("part_e.py", "SIZE = 5\n"), "by_path": ("part_f.py", "SIZE = 5\n"),
    "by_run": ("part_g.py", "SIZE = 5\n"), "by_table": ("table.json", '{"size": 5}'),
    "by_alias": ("plugins/h.py", "def size():\n    return 5\n"), "by_folder": ("vendor/vendored.py", "SIZE = 5\n"),
}


class LoadedCodeTest(unittest.TestCase):
    """A model's key covers the code it loads as it runs: a module imported by a computed name -- in its body,
    in a module it calls, by a registry its load filled -- a file's text executed, a loader driven by hand, and
    a file the load read to make a value the key cannot take by what it is. An edit to any of them builds the
    model that loads it, in the worker that built it and in a fresh one; with nothing changed it is taken; and a
    model that names all it loads is none of this."""

    def setUp(self) -> None:
        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-loaded-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "loading.py"
        self.write("loading.py", textwrap.dedent(LOADING.format(plain=1)))
        for name, text in LOADED.items():
            self.write(name, text)
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        memo.install()

    def write(self, name: str, text: str) -> None:
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def build(self, name: str) -> dict:
        (report,) = engine_restart.build(self.script, [name], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        return report

    def test_an_edit_to_code_a_model_loads_as_it_runs_builds_it_warm_and_after_a_restart(self) -> None:
        for restart in (False, True):
            for file, _text in LOADS.values():
                self.write(file, LOADED[file])
            for name in LOADS:
                self.assertEqual(self.build(name)["facts"]["bounds"][0], 2.0, name)
                self.assertEqual(self.build(name)["cache"], {"used": True, "from": "memory"}, name)
            if restart:
                engine_restart.restart()
                for name in LOADS:
                    self.assertEqual(self.build(name)["cache"], {"used": True, "from": "xbf"}, name)
                engine_restart.restart()
            for name, (file, text) in LOADS.items():
                # One file at a time: the model that loads it builds, whatever else stands.
                for other, _text in LOADS.values():
                    self.write(other, text if other == file else LOADED[other])
                report = self.build(name)
                self.assertEqual((report["facts"]["bounds"][0], report["bodies"][f"loading.py::{name}"]),
                                 (5.0, "run"), (name, restart))
                self.assertIn(str(self.folder / file), " ".join(report["cache"]["changed"]), (name, restart))
                self.assertEqual(self.build(name)["cache"], {"used": True, "from": "memory"}, (name, restart))

    def test_the_closure_names_each_file_of_code_a_body_loaded(self) -> None:
        nothing = hashlib.sha256(b"").hexdigest()  # a module the body reaches nothing of
        for name, (file, _text) in LOADS.items():
            closure = self.build(name)["closure"]
            named = {Path(path): kind for kind, path, _digest in closure["inputs"]}
            named.update((Path(path), "module") for path, digest in closure["modules"] if digest != nothing)
            self.assertIn(named.get(self.folder / file), ("read", "module"), (name, named))

    def test_a_model_that_names_all_it_loads_is_keyed_by_what_it_reaches_alone(self) -> None:
        for name in ("by_name", "by_helper", "plain"):
            self.build(name)
        closure = self.build("plain")["closure"]
        self.assertEqual(closure["inputs"], [])
        # Another model's code, a module only they load, a file the load read for another: none of them is its own.
        self.write("part_a.py", "SIZE = 7\n")
        self.write("chooser.py", LOADED["chooser.py"] + "\n\ndef other():\n    return 1\n")
        self.write("table.json", '{"size": 7}')
        self.write("loading.py", textwrap.dedent(LOADING.format(plain=1)).replace('("part_" + "a")', '("part_a")'))
        for _ in range(2):
            self.assertEqual(self.build("plain")["cache"], {"used": True, "from": "memory"})
            engine_restart.restart()
            self.assertEqual(self.build("plain")["cache"], {"used": True, "from": "xbf"})
        # Its own: the module its body imports, and its body.
        self.write("dims.py", "SIZE = 3\n")
        report = self.build("plain")
        self.assertEqual((report["cache"]["changed"], report["facts"]["bounds"][:2]),
                         ([f"{self.folder / 'dims.py'} changed"], [3.0, 1.0]))
        self.write("loading.py", textwrap.dedent(LOADING.format(plain=4)))
        self.assertEqual(self.build("plain")["facts"]["bounds"][:2], [3.0, 4.0])

    def test_code_run_from_bytes_nobody_read_leaves_the_body_unkeyed_and_the_build_says_so(self) -> None:
        # A module's code object made elsewhere (a cached file of another tool, a marshalled one): the body ran
        # code of a first-party file the engine never read the bytes of, so nothing says what it is made of.
        self.write("loading.py", textwrap.dedent(LOADING.format(plain=1)) + textwrap.dedent("""

            @model("XBF/by_code.xbf")
            def by_code():
                scope = {}
                exec(compile("SIZE = 2", str(HERE / "part_h.py"), "exec"), scope)
                return bd.Box(scope["SIZE"], 1, 1)
        """))
        self.write("part_h.py", "SIZE = 9\n")
        for _ in range(2):
            report = self.build("by_code")
            self.assertEqual(report["bodies"]["loading.py::by_code"], "run")
            self.assertIsNone(report["closure"]["key"])
            self.assertIn(f"runs code of {self.folder / 'part_h.py'}, compiled from bytes that were not read as it ran: "
                          "it has no key, and runs on every build", report["retention"]["fallbacks"]["loading.py::by_code"])


# Models made of the run's arguments: read as the script loads, by a parser, and by a body itself.
ARGUED = """
import argparse
import sys

import build123d as bd
from cad._engine import model

WIDTH = float(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 10.0
parser = argparse.ArgumentParser()
parser.add_argument("width", nargs="?")
parser.add_argument("--depth", type=float, default=4.0)
ASKED = parser.parse_args()


@model("XBF/top.xbf")
def top():
    return bd.Box(WIDTH, 4, 1)


@model("XBF/parsed.xbf")
def parsed():
    return bd.Box(10, ASKED.depth, 1)


@model("XBF/body.xbf")
def body():
    return bd.Box(10, 4, float(sys.argv[-1]) if len(sys.argv) > 1 else 1.0)


@model("XBF/plain.xbf")
def plain():
    return bd.Box(10, 4, 1)
"""


class RunContextTest(unittest.TestCase):
    """A build in another process runs as the run that asked for it: the script's load and its bodies read the
    run's arguments (``build.build``'s ``argv``), which are part of what a model that reads them is made of, and its
    files are made under the run's file mode mask."""

    def setUp(self) -> None:
        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-context-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "argued.py"
        self.script.write_text(textwrap.dedent(ARGUED), encoding="utf-8")
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        memo.install()

    def build(self, name: str, *arguments: str, **options: Any) -> dict:
        (report,) = engine_restart.build(self.script, [name], cwd=self.folder, argv=["argued.py", *arguments],
                                         **options)
        self.assertTrue(report["ok"], report)
        return report

    def test_the_load_and_the_bodies_read_the_runs_arguments_and_the_process_keeps_its_own(self) -> None:
        import sys

        mine = list(sys.argv)
        self.assertEqual(self.build("top", "25")["facts"]["bounds"], [25.0, 4.0, 1.0])
        self.assertEqual(self.build("parsed", "25", "--depth", "6")["facts"]["bounds"], [10.0, 6.0, 1.0])
        self.assertEqual(self.build("body", "3")["facts"]["bounds"], [10.0, 4.0, 3.0])
        self.assertEqual(sys.argv, mine, "the builder's own arguments stand again after each build")

    def test_other_arguments_build_a_model_that_reads_them_warm_and_after_a_restart(self) -> None:
        cases = (("top", ("25",), ("30",), 0, 30.0, f"{self.folder / 'argued.py'}: WIDTH changed"),
                 ("parsed", ("--depth", "6"), ("--depth", "7"), 1, 7.0, f"{self.folder / 'argued.py'}: sys.argv"),
                 ("body", ("3",), ("5",), 2, 5.0, f"{self.folder / 'argued.py'}: sys.argv changed"))
        for restart in (False, True):
            for name, first, second, axis, size, said in cases:
                self.build(name, *first)
                self.assertTrue(self.build(name, *first)["cache"]["used"], (name, "the same arguments: taken"))
                if restart:
                    engine_restart.restart()
                    self.assertEqual(self.build(name, *first)["cache"], {"used": True, "from": "xbf"}, name)
                    engine_restart.restart()
                report = self.build(name, *second)
                self.assertEqual((report["facts"]["bounds"][axis], report["bodies"][f"argued.py::{name}"]),
                                 (size, "run"), (name, restart))
                if not restart:
                    self.assertIn(said, report["cache"]["changed"][0], name)

    def test_another_spelling_of_the_program_is_the_same_arguments_and_another_program_is_not(self) -> None:
        # The program is the file it names: absolute, relative, from a folder below, it is one program.
        here = os.getcwd()
        os.chdir(self.folder)
        self.addCleanup(os.chdir, here)
        (self.folder / "sub").mkdir()
        (self.folder / "driver.py").write_text("", encoding="utf-8")
        spellings = (str(self.script), os.path.join(".", "argued.py"), os.path.join("sub", "..", "argued.py"))
        for name, arguments in (("body", ("3",)), ("parsed", ("--depth", "6"))):
            def build(program: str) -> dict:
                (report,) = engine_restart.build(self.script, [name], cwd=self.folder, argv=[program, *arguments])
                self.assertTrue(report["ok"], report)
                return report

            build("argued.py")
            for spelling in spellings:
                self.assertEqual(build(spelling)["cache"], {"used": True, "from": "memory"}, (name, spelling))
            engine_restart.restart()
            self.assertEqual(build(spellings[0])["cache"], {"used": True, "from": "xbf"}, name)
            report = build("driver.py")
            self.assertEqual(report["bodies"][f"argued.py::{name}"], "run", name)
            self.assertIn("sys.argv changed", report["cache"]["changed"][0], name)

    def test_a_model_that_reads_no_argument_is_taken_whatever_they_are(self) -> None:
        self.build("plain")
        for arguments in (("25",), ("--depth", "9"), ()):
            self.assertEqual(self.build("plain", *arguments)["cache"], {"used": True, "from": "memory"}, arguments)
        engine_restart.restart()
        self.assertEqual(self.build("plain", "31")["cache"], {"used": True, "from": "xbf"})

    def test_the_report_says_what_the_load_bound_the_names_a_model_reads_to(self) -> None:
        # What a calling program holds its own module to, to say that it set one after the file's own lines ran.
        self.assertEqual(self.build("top", "25")["bound"], {"WIDTH": "25.0"})
        self.assertEqual(self.build("top", "25")["bound"], {"WIDTH": "25.0"}, "a taken model's too")
        self.assertEqual(self.build("plain")["bound"], {})

    @unittest.skipIf(os.name == "nt", "Windows has no file mode mask to carry")
    def test_a_models_files_are_made_under_the_runs_file_mode_mask(self) -> None:
        mine = os.umask(0o022)
        self.addCleanup(os.umask, mine)
        for mask, mode in ((0o077, 0o600), (0o027, 0o640)):
            shutil.rmtree(self.folder / "XBF", ignore_errors=True)
            engine_restart.restart()
            self.build("plain", umask=mask)
            self.assertEqual((self.folder / "XBF/plain.xbf").stat().st_mode & 0o777, mode)
            current = os.umask(0o022)
            self.assertEqual(current, 0o022, "the builder's own mask stands again after the build")


SEEDED = """
import os
import random
import string

import build123d as bd
from cad._engine import model

random.seed({seed})  # {comment}
string.ENGINE_TEST_SCALE = {scale}
LIMIT = {limit}
assert LIMIT > 0
TABLE = {{}}
TABLE["width"] = {width}


def check():
    assert TABLE["width"] > 0 < LIMIT, LIMIT


check()


@model("XBF/holes.xbf")
def holes():
    return bd.Box(10 + random.randint(0, 1000), 1, 1)


@model("XBF/scaled.xbf")
def scaled():
    return bd.Box(getattr(string, "ENGINE_TEST_SCALE"), 1, 1)


@model("XBF/tabled.xbf")
def tabled():
    return bd.Box(TABLE["width"], 1, 1)


@model("XBF/plain.xbf")
def plain():
    return bd.Box(3, 4, float(os.environ.get("ENGINE_TEST_DEPTH", "5")))


if __name__ == "__main__":
    random.seed({program})
    holes()
"""


class LoadEffectsTest(unittest.TestCase):
    """What a script's load does beyond its own names -- a seed it sets, a value it stores on a library -- is part
    of every body the load serves: an edit to it builds them all, and the worker whose earlier load ran it as it was
    gives way (``build.Unsettled``) -- what it did may remain there --, so the run builds in its own process and the
    next in a fresh worker. What a body already counts by value where it reads it (a binding, an item of a container
    the module made), what changes nothing a build reads (a check, a comment), and the program's block under
    ``__main__``, which no build's load runs, build nothing. A document another builder of the same state wrote is
    taken, never written over."""

    MODELS = ("holes", "scaled", "tabled", "plain")

    def setUp(self) -> None:
        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-effects-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "seeded.py"
        self.values = {"seed": 1, "comment": "", "scale": 4, "limit": 5, "width": 6, "program": 9}
        self.write()
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        memo.install()

    def write(self, **values: Any) -> None:
        self.values.update(values)
        self.script.write_text(textwrap.dedent(SEEDED.format(**self.values)), encoding="utf-8")

    def build(self, here: bool = False) -> dict[str, dict]:
        """The worker's build, or, ``here``, the run's own, as a run whose worker gave way builds (``api._here``)."""
        if here:
            reports = engine_build.build(self.script, list(self.MODELS), cwd=self.folder)
        else:
            reports = engine_restart.build(self.script, list(self.MODELS), cwd=self.folder)
        for report in reports:
            self.assertTrue(report["ok"], report)
        return {report["model"].rpartition("::")[2]: report for report in reports}

    def taken(self, reports: dict[str, dict]) -> dict[str, Any]:
        """Per model, where it was taken from, or the length its body made where it ran."""
        return {name: report["cache"]["from"] if report["cache"]["used"] else report["facts"]["bounds"][0]
                for name, report in reports.items()}

    @staticmethod
    def seeded(seed: int) -> float:
        """The length plain Python makes of the seed."""
        import random

        state = random.getstate()
        try:
            random.seed(seed)
            return 10.0 + random.randint(0, 1000)
        finally:
            random.setstate(state)

    def test_an_edit_to_what_the_load_does_builds_every_body_and_the_worker_that_ran_it_gives_way(self) -> None:
        values = {"holes": self.seeded(1), "scaled": 4.0, "tabled": 6.0, "plain": 3.0}
        self.assertEqual(self.taken(self.build()), values)
        self.assertEqual(set(self.taken(self.build()).values()), {"memory"})
        self.write(seed=2)
        with self.assertRaises(engine_build.Unsettled) as refused:  # seed 1 ran in it: it builds nothing
            self.build()
        self.assertIn("seeded.py", str(refused.exception))
        values["holes"] = self.seeded(2)
        reports = self.build(here=True)
        self.assertEqual(self.taken(reports), values, "the seed is in every body")
        self.assertEqual(reports["holes"]["cache"]["changed"],
                         [f"{self.folder / 'seeded.py'}: its top-level statements changed"])
        engine_restart.restart()  # the next run's fresh worker
        self.assertEqual(set(self.taken(self.build()).values()), {"xbf"})
        self.assertEqual(set(self.taken(self.build()).values()), {"memory"})
        self.write(scale=7)  # a value stored on a library
        with self.assertRaises(engine_build.Unsettled):
            self.build()
        engine_restart.restart()
        self.assertEqual(self.taken(self.build()), {**values, "scaled": 7.0})
        engine_restart.restart()
        self.assertEqual(set(self.taken(self.build()).values()), {"xbf"})

    def test_a_value_a_body_reads_a_check_a_comment_and_the_programs_block_build_only_what_reads_them(self) -> None:
        self.build()
        self.write(width=8)  # an item of a dict the module made: what reads the dict runs
        self.assertEqual(self.taken(self.build()), {"holes": "memory", "scaled": "memory", "tabled": 8.0,
                                                    "plain": "memory"})
        for change in ({"limit": 50}, {"comment": "a note"}, {"program": 12}):  # a check reads the limit
            self.write(**change)
            self.assertEqual(set(self.taken(self.build()).values()), {"memory"}, change)
            engine_restart.restart()
            self.assertEqual(set(self.taken(self.build()).values()), {"xbf"}, change)

    def test_a_module_saved_while_its_build_ran_is_keyed_by_the_bytes_the_load_ran(self) -> None:
        from unittest import mock

        loading = engine_build.load_script

        def saved_during(script: Path) -> Any:
            module = loading(script)
            self.write(seed=4)  # saved after the load compiled seed 2, before the keys are made
            return module

        self.write(seed=2)
        with mock.patch.object(engine_build, "load_script", saved_during):
            reports = self.build()
        self.assertEqual(reports["holes"]["facts"]["bounds"][0], self.seeded(2), "the bytes the load ran")
        with self.assertRaises(engine_build.Unsettled):  # seed 2 ran in this worker, and the file says 4
            self.build()
        engine_restart.restart()
        self.assertEqual(self.taken(self.build())["holes"], self.seeded(4), "seed 2's document is not seed 4's")
        self.assertEqual(self.taken(self.build())["holes"], "memory")

    def test_a_document_another_builder_of_the_same_state_wrote_is_taken_and_left(self) -> None:
        # This process is the warm worker; another builds the same, unchanged script in its own process, as a run
        # with no worker does, to other bytes (its body reads a variable of the environment, the author's to say).
        import subprocess
        import sys

        self.build()
        xbf = self.folder / "XBF/plain.xbf"
        code = ("import sys; from pathlib import Path; from cad._engine import build; "
                "script = Path(sys.argv[1]); "
                "assert build.build(script, ['plain'], cwd=script.parent)[0]['ok']")
        done = subprocess.run([sys.executable, "-c", code, str(self.script)], capture_output=True, text=True,
                              env={**os.environ, "ENGINE_TEST_DEPTH": "7"}, cwd=Path(__file__).resolve().parents[5])
        self.assertEqual(done.returncode, 0, done.stderr)
        written = xbf.read_bytes()
        reports = self.build()
        self.assertEqual(reports["plain"]["cache"], {"used": True, "from": "xbf"})
        self.assertFalse(reports["plain"]["files"][str(xbf)]["written"])
        self.assertEqual(xbf.read_bytes(), written, "the other builder's document, left as it wrote it")
        self.assertEqual(self.build()["plain"]["cache"], {"used": True, "from": "memory"})
        # A file of no document, or of another state, is written again from the document this worker holds.
        xbf.write_bytes(b"edited by hand")
        self.assertEqual(self.build()["plain"]["cache"], {"used": True, "from": "memory"})
        self.assertEqual(xbf.read_bytes(), written)


# A module whose one statement that acts nests deeper than a recursive walk of it reaches: a seed of a long sum.
DEEP_SEEDED = """
import random

random.seed({seed}{terms})
WIDTH = {width}
"""

DEEP = """
import random

import build123d as bd
from cad._engine import model

import deep_seeded


@model("XBF/drawn.xbf")
def drawn():
    return bd.Box(10 + random.randint(0, 1000), 1, 1)


@model("XBF/wide.xbf")
def wide():
    return bd.Box(deep_seeded.WIDTH, 1, 1)
"""


class DeepEffectsTest(unittest.TestCase):
    """A module's statements that act are read whatever they nest: one that nests deeper than a recursive walk
    reaches is taken while its bytes stand, warm and after a restart, and an edit to it builds every body and makes
    the worker that ran it give way. A module whose statements cannot be read at all counts by its bytes: the same
    answer for the same bytes, never a change no key can name."""

    TERMS = " + 0" * 1500

    def setUp(self) -> None:
        import sys

        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-deep-effects-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "deep.py"
        self.script.write_text(textwrap.dedent(DEEP), encoding="utf-8")
        self.write(seed=1, width=6)
        sys.path.insert(0, str(self.folder))
        self.addCleanup(sys.path.remove, str(self.folder))
        sys.modules.pop("deep_seeded", None)
        self.addCleanup(sys.modules.pop, "deep_seeded", None)
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        memo.install()

    def write(self, **values: Any) -> None:
        (self.folder / "deep_seeded.py").write_text(textwrap.dedent(DEEP_SEEDED.format(terms=self.TERMS, **values)),
                                                     encoding="utf-8")

    def build(self, here: bool = False) -> dict[str, Any]:
        run = engine_build.build if here else engine_restart.build
        reports = run(self.script, ["drawn", "wide"], cwd=self.folder)
        for report in reports:
            self.assertTrue(report["ok"], report)
        return {report["model"].rpartition("::")[2]: report["cache"]["from"] if report["cache"]["used"]
                else report["facts"]["bounds"][0] for report in reports}

    def test_a_statement_that_nests_deep_is_taken_while_it_stands(self) -> None:
        drawn = LoadEffectsTest.seeded
        self.assertEqual(self.build(), {"drawn": drawn(1), "wide": 6.0})
        self.assertEqual(self.build(), {"drawn": "memory", "wide": "memory"})
        self.assertEqual(self.build(), {"drawn": "memory", "wide": "memory"})
        engine_restart.restart()
        self.assertEqual(self.build(), {"drawn": "xbf", "wide": "xbf"})
        self.write(seed=2, width=6)
        with self.assertRaises(engine_build.Unsettled):  # seed 1 ran in it: it builds nothing
            self.build()
        self.assertEqual(self.build(here=True), {"drawn": drawn(2), "wide": 6.0}, "the seed is in every body")
        engine_restart.restart()
        self.assertEqual(self.build(), {"drawn": "xbf", "wide": "xbf"})

    def test_a_module_whose_statements_cannot_be_read_counts_by_its_bytes(self) -> None:
        import ast
        import hashlib
        from unittest import mock

        from cad._engine import sources

        file = self.folder / "deep_seeded.py"
        compiled = hashlib.sha256(file.read_bytes()).hexdigest()
        with mock.patch.object(ast, "parse", side_effect=RecursionError):
            found = [sources.effects(file, compiled), sources.effects(file, compiled)]
        self.assertEqual(found, [sources.BYTES, sources.BYTES])
        self.assertIs(sources.effects(file, "0" * 64), sources.CHANGED, "bytes the load did not run")


BOUND = """
import random
from pathlib import Path

import build123d as bd
from cad._engine import model

import bound_helpers

{thrown}
HERE = Path(__file__).parent
PROFILE = bd.Box({profile}, 1, 1)
ROWS = bound_helpers.rows({count})


@model("XBF/holes.xbf")
def holes():
    return bd.Box(10 + random.randint(0, 1000), 1, 1)


@model("XBF/profiled.xbf")
def profiled():
    return PROFILE


@model("XBF/rowed.xbf")
def rowed():
    return bd.Box(len(ROWS) + (HERE / "XBF").name.count("X"), 1, 1)
"""

BOUND_HELPERS = """
import random


def setup():
    random.seed({seed})
    return True


def rows(count):
    found = []
    for index in range(count):
        found.append(index * {step})
    return found


READY = setup()
"""


class BoundEffectsTest(unittest.TestCase):
    """A call whose value a top-level name is bound to acts where what it calls does: ``READY = setup()``, of a
    ``setup`` that seeds the generator, is part of every body the load serves as ``setup()`` alone is, and so is a
    value thrown away (``_ = random.seed(1)``): an edit to either builds every body, and the worker whose earlier
    load ran it gives way. A binding whose call only makes its value -- a path, a shape, a helper's table -- is no
    effect: an edit to it builds only what reads it, in the same worker."""

    MODELS = ("holes", "profiled", "rowed")

    def setUp(self) -> None:
        import sys

        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-bound-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "bound.py"
        self.values = {"thrown": "", "profile": 2, "count": 3, "seed": 1, "step": 1}
        self.write()
        sys.path.insert(0, str(self.folder))
        self.addCleanup(sys.path.remove, str(self.folder))
        self.addCleanup(sys.modules.pop, "bound_helpers", None)
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        memo.install()

    def write(self, **values: Any) -> None:
        self.values.update(values)
        self.script.write_text(textwrap.dedent(BOUND.format(**self.values)), encoding="utf-8")
        (self.folder / "bound_helpers.py").write_text(textwrap.dedent(BOUND_HELPERS.format(**self.values)),
                                                      encoding="utf-8")

    def build(self, here: bool = False) -> dict[str, dict]:
        if here:
            reports = engine_build.build(self.script, list(self.MODELS), cwd=self.folder)
        else:
            reports = engine_restart.build(self.script, list(self.MODELS), cwd=self.folder)
        for report in reports:
            self.assertTrue(report["ok"], report)
        return {report["model"].rpartition("::")[2]: report for report in reports}

    def taken(self, reports: dict[str, dict]) -> dict[str, Any]:
        return {name: report["cache"]["from"] if report["cache"]["used"] else report["facts"]["bounds"][0]
                for name, report in reports.items()}

    def test_a_call_bound_to_a_name_acts_where_what_it_calls_does(self) -> None:
        values = {"holes": LoadEffectsTest.seeded(1), "profiled": 2.0, "rowed": 4.0}
        self.assertEqual(self.taken(self.build()), values)
        self.assertEqual(set(self.taken(self.build()).values()), {"memory"})
        self.write(seed=2)  # in the body of the function whose value READY is bound to
        with self.assertRaises(engine_build.Unsettled) as refused:  # seed 1 ran in it: it builds nothing
            self.build()
        self.assertIn("bound_helpers.py", str(refused.exception))
        values["holes"] = LoadEffectsTest.seeded(2)
        self.assertEqual(self.taken(self.build(here=True)), values, "the seed is in every body")
        engine_restart.restart()  # the next run's fresh worker
        self.assertEqual(set(self.taken(self.build()).values()), {"xbf"})
        self.assertEqual(set(self.taken(self.build()).values()), {"memory"})

    def test_a_value_thrown_away_is_a_call_made_for_what_it_does(self) -> None:
        self.write(thrown="_ = random.seed(5)")
        values = {"holes": LoadEffectsTest.seeded(5), "profiled": 2.0, "rowed": 4.0}
        self.assertEqual(self.taken(self.build()), values)
        self.write(thrown="_ = random.seed(6)")
        with self.assertRaises(engine_build.Unsettled):
            self.build()
        values["holes"] = LoadEffectsTest.seeded(6)
        self.assertEqual(self.taken(self.build(here=True)), values)
        engine_restart.restart()
        self.assertEqual(set(self.taken(self.build()).values()), {"xbf"})

    def test_a_binding_whose_call_only_makes_its_value_builds_only_what_reads_it(self) -> None:
        # In the same worker, each time: no edit here gives it way. A shape has no canonical form, so the body
        # that reads one is held to its module's bytes, and those of the modules that module imports.
        self.build()
        self.write(profile=5)  # a shape made at the top level
        self.assertEqual(self.taken(self.build()), {"holes": "memory", "profiled": 5.0, "rowed": "memory"})
        self.write(count=6)  # a helper's table
        self.assertEqual(self.taken(self.build()), {"holes": "memory", "profiled": 5.0, "rowed": 7.0})
        self.write(step=2)  # the helper's body, which no top-level statement that acts calls
        self.assertEqual(self.taken(self.build()), {"holes": "memory", "profiled": 5.0, "rowed": 7.0})
        engine_restart.restart()
        self.assertEqual(set(self.taken(self.build()).values()), {"xbf"})


BUILT = """
import build123d as bd
from cad._engine import model

import built_brackets
import built_helpers
import built_sheets

BASE = built_helpers.make(2)
BRACKET = built_brackets.Bracket(2)
FOLDED = built_sheets.fold(4)


@model("XBF/based.xbf")
def based():
    return BASE


@model("XBF/bracketed.xbf")
def bracketed():
    return BRACKET


@model("XBF/folded.xbf")
def folded():
    return FOLDED


@model("XBF/plain.xbf")
def plain():
    return bd.Box(1, 1, 1)
"""

BUILT_HELPERS = """
import build123d as bd


def make(size):
    with bd.BuildPart() as part:
        bd.Box(size + {grow}, 1, 1)
    return part.part
"""

BUILT_BRACKETS = """
import build123d as bd


class Bracket(bd.BasePartObject):
    def __init__(self, size, mode=bd.Mode.ADD):
        super().__init__(part=bd.Box(size + {widen}, 1, 1), mode=mode)
"""

# A sheet in builder mode: build123d's sheet operations, made for what they do, add to the sheet they fold.
BUILT_SHEETS = """
import build123d as bd


def fold(height):
    with bd.BuildSheet(thickness=1, bend_radius=1) as sheet:
        with bd.BuildSketch():
            bd.Rectangle(20 + {lengthen}, 10)
        bd.flange(sheet.rims().filter_by(bd.Axis.Y).sort_by(bd.Axis.X)[-1], length=height)
        bd.jog(sheet.rims().filter_by(bd.Axis.Y).sort_by(bd.Axis.X)[0], offset=-4, length=2)
    return bd.thicken(sheet.sheet, sheet_parameters=sheet.sheet_parameters)
"""


class BuilderEffectsTest(unittest.TestCase):
    """What build123d builds is no effect of a module's load: a helper in builder mode whose part a top-level name
    is bound to (``BASE = make(2)``), a sheet one (``FOLDED = fold(4)``), and a build123d object of the model's own,
    made through ``super().__init__``, make that name's value alone. An edit to any of them builds what reads the
    name, takes the rest, and the worker builds on."""

    MODELS = ("based", "bracketed", "folded", "plain")

    def setUp(self) -> None:
        import sys

        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-built-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "built.py"
        self.values = {"grow": 0, "widen": 0, "lengthen": 0}
        self.write()
        sys.path.insert(0, str(self.folder))
        self.addCleanup(sys.path.remove, str(self.folder))
        for name in ("built_helpers", "built_brackets", "built_sheets"):
            self.addCleanup(sys.modules.pop, name, None)
        engine_restart.restart()
        self.addCleanup(engine_restart.restart)
        memo.install()

    def write(self, **values: Any) -> None:
        self.values.update(values)
        self.script.write_text(textwrap.dedent(BUILT), encoding="utf-8")
        (self.folder / "built_helpers.py").write_text(textwrap.dedent(BUILT_HELPERS.format(**self.values)),
                                                      encoding="utf-8")
        (self.folder / "built_brackets.py").write_text(textwrap.dedent(BUILT_BRACKETS.format(**self.values)),
                                                       encoding="utf-8")
        (self.folder / "built_sheets.py").write_text(textwrap.dedent(BUILT_SHEETS.format(**self.values)),
                                                     encoding="utf-8")

    def taken(self) -> dict[str, Any]:
        reports = engine_restart.build(self.script, list(self.MODELS), cwd=self.folder)
        for report in reports:
            self.assertTrue(report["ok"], report)
        return {report["model"].rpartition("::")[2]: report["cache"]["from"] if report["cache"]["used"]
                else report["facts"]["bounds"][0] for report in reports}

    def test_an_edit_to_what_build123d_builds_at_the_load_builds_what_reads_it(self) -> None:
        self.assertEqual(self.taken(), {"based": 2.0, "bracketed": 2.0, "folded": 27.0, "plain": 1.0})
        self.assertEqual(set(self.taken().values()), {"memory"})
        # A shape has no canonical form: a body that reads one is held to the bytes of the script, which holds it,
        # and of the modules it imports.
        self.write(grow=1)  # the helper in builder mode
        self.assertEqual(self.taken(), {"based": 3.0, "bracketed": 2.0, "folded": 27.0, "plain": "memory"})
        self.write(widen=1)  # the object of the model's own
        self.assertEqual(self.taken(), {"based": 3.0, "bracketed": 3.0, "folded": 27.0, "plain": "memory"})
        self.write(lengthen=1)  # the sheet in builder mode
        self.assertEqual(self.taken(), {"based": 3.0, "bracketed": 3.0, "folded": 28.0, "plain": "memory"})
        engine_restart.restart()  # a fresh worker takes what the warm one built
        self.assertEqual(set(self.taken().values()), {"xbf"})


ACTS = """
import contextlib
import dataclasses
import functools
import random

import build123d as bd


def setup():
    random.seed(1)
    return True


def table(count):
    rows = []
    for index in range(count):
        rows.append(index)
    return rows


def labelled(part):
    part.label = "x"
    return part


@functools.cache
def cached():
    random.seed(2)
    return 1


@contextlib.contextmanager
def seeded(seed):
    random.seed(seed)
    yield


def passing(function):
    @functools.wraps(function)
    def inner(*args, **kwargs):
        return function(*args, **kwargs)
    return inner


@passing
def wrapped():
    random.seed(3)


@functools.singledispatch
def dispatched(value):
    return value


@dispatched.register
def _(value: int):
    random.seed(value)
    return value


class Dispatching:
    @functools.singledispatchmethod
    def seeded(self, value):
        return value

    @seeded.register
    def _(self, value: int):
        random.seed(value)
        return value

    @functools.singledispatchmethod
    @classmethod
    def made(cls, value):
        return value

    @made.register
    @classmethod
    def _(cls, value: int):
        random.seed(value)
        return value

    @made.register
    @classmethod
    def _(cls, value: str):
        return value


class Plain:
    def __init__(self, width):
        self.width = width
        self.parts = []
        self.parts.append(width)


class Seeding:
    def __init__(self):
        self.configure()

    def configure(self):
        random.seed(4)


@dataclasses.dataclass
class Spec:
    width: float = 1.0
    items: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class SeededSpec:
    width: float = 1.0

    def __post_init__(self):
        random.seed(5)


REGISTERED = []


def plate(width):
    with bd.BuildPart() as part:
        bd.Box(width, 2, 1)
        bd.fillet(part.edges().group_by(bd.Axis.Z)[-1], 0.1)
    return part.part


def ribs():
    bd.Box(1, 1, 3)


def seeded_plate(width):
    with bd.BuildPart() as part:
        bd.Box(width, 2, 1)
    random.seed(6)
    return part.part


def lettered():
    with bd.BuildSketch() as sketch:
        bd.Text("a", 1)
    return sketch.sketch


class Holder(dict):
    def __init__(self, width):
        super().__init__(width=width)


class Bracket(bd.BasePartObject):
    def __init__(self, width, mode=bd.Mode.ADD):
        super().__init__(part=bd.Box(width, 1, 1), mode=mode)
        REGISTERED.append(self)


class SeededBase:
    def __init__(self):
        random.seed(7)


class SeededChild(SeededBase):
    def __init__(self):
        super().__init__()


class SeededGrandchild(SeededChild):
    pass


class Configured:
    def __init__(self):
        super().configure()


class Configuring:
    def configure(self):
        random.seed(8)


class ConfiguredLater(Configured, Configuring):
    pass


class Generator:
    def reseed(self):
        random.seed(9)


class Counter:
    def count(self):
        self.total = 1
        return self.total


def local_seeded():
    generator = Generator()
    generator.reseed()
    return True


def local_seeded_for_its_value():
    generator = Generator()
    done = generator.reseed()
    return done


def local_quiet():
    counter = Counter()
    counter.count()
    box = bd.Box(1, 1, 1)
    box.move(bd.Location((1, 0, 0)))
    return box
"""


class StatementsThatActTest(unittest.TestCase):
    """Which of a module's top-level statements act beyond its own names (``sources.effects``), a call followed by
    what the module's namespace binds its names to: one whose callee's body acts -- a function of the module's or
    of another first-party module, through an import, a module's attribute, a method, a class's ``__init__`` or
    ``__post_init__``, a decorator's wrapper, a cache, a context manager, a dispatcher's every function, a
    ``functools.partial`` --, wherever the statement makes it (a binding's value, a comprehension, a test, a
    context, a class's body, a default, a decorator); a library's call made for what it does, a value thrown away
    among them; a store on what the module did not make. Not a call that only makes its value: a library's (a
    path, a shape), or one whose callee's body only computes, stores on what it made or checks."""

    def setUp(self) -> None:
        import sys

        self.folder = Path(tempfile.mkdtemp(prefix="engine-acts-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        (self.folder / "acts_helpers.py").write_text(textwrap.dedent(ACTS), encoding="utf-8")
        sys.path.insert(0, str(self.folder))
        self.addCleanup(sys.path.remove, str(self.folder))
        self.names = ["acts_helpers"]
        self.addCleanup(lambda: [sys.modules.pop(name, None) for name in self.names])

    def acts(self, source: str) -> bool:
        import importlib
        import sys

        from cad._engine import sources

        name = f"acts_case_{len(self.names)}"
        self.names.append(name)
        file = self.folder / f"{name}.py"
        file.write_text(textwrap.dedent(source), encoding="utf-8")
        importlib.invalidate_caches()
        module = importlib.import_module(name)
        code = sources.effects(file, None, namespace=vars(module))
        self.assertIsNot(code, sources.CHANGED)
        del sys.modules[name]
        return code is not None

    def test_a_statement_acts_where_a_call_it_makes_acts(self) -> None:
        for source in ("import random\n_ = random.seed(1)\n",
                       "import random\n_, __ = random.seed(1), 2\n",
                       "import random\ndef setup():\n    random.seed(1)\n    return True\nREADY = setup()\n",
                       "from acts_helpers import setup\nREADY = setup()\n",
                       "import acts_helpers\nREADY: bool = acts_helpers.setup()\n",
                       "from acts_helpers import setup\nREADY = [setup() for _ in range(2)]\n",
                       "from acts_helpers import setup\nif setup():\n    pass\n",
                       "from acts_helpers import setup\nassert setup()\n",
                       "from acts_helpers import setup\nclass Holder:\n    READY = setup()\n",
                       "from acts_helpers import setup\ndef function(ready=setup()):\n    return ready\n",
                       "from acts_helpers import labelled\nclass Part:\n    pass\nPART = labelled(Part())\n",
                       "from acts_helpers import cached\nONE = cached()\n",
                       "from acts_helpers import seeded\nwith seeded(2):\n    WIDTH = 1\n",
                       "from acts_helpers import wrapped\nDONE = wrapped()\n",
                       "from acts_helpers import dispatched\nVALUE = dispatched(1)\n",
                       "from acts_helpers import Dispatching\nDISPATCHING = Dispatching()\nVALUE = DISPATCHING.seeded(1)\n",
                       "from acts_helpers import Dispatching\nVALUE = Dispatching.made(1)\n",
                       "from acts_helpers import Seeding\nSEEDING = Seeding()\n",
                       "from acts_helpers import SeededSpec\nSPEC = SeededSpec()\n",
                       "import functools\nfrom acts_helpers import setup\nSETUP = functools.partial(setup)\nREADY = SETUP()\n",
                       "import random\ndef outer():\n    def inner():\n        random.seed(1)\n    inner()\nDONE = outer()\n",
                       "from acts_helpers import setup\nREADY = (lambda: setup())()\n",
                       "import random\n[random.seed(seed) for seed in range(2)]\n",
                       "import sys\nprint(end='', file=sys.stderr)\n",
                       "import string\nstring.ENGINE_TEST_NAME = 'x'\n"):
            with self.subTest(source=source):
                self.assertTrue(self.acts(source))

    def test_a_binding_whose_calls_only_make_its_value_is_none(self) -> None:
        for source in ("from pathlib import Path\nHERE = Path(__file__).parent\n",
                       "import build123d as bd\nPROFILE = bd.Box(1, 2, 3)\n",
                       "import math\nfrom pathlib import Path\nNAME = Path('a').with_suffix('.b')\nROOT = math.sqrt(2)\n",
                       "from acts_helpers import table\nROWS = table(3)\nGRID = [table(n) for n in range(3)]\n",
                       "def helper(count):\n    found = {}\n    found['count'] = count\n    return found\nTABLE = helper(2)\n",
                       "from acts_helpers import Plain, Spec\nPLAIN = Plain(3)\nSPEC = Spec(2.0)\n",
                       "from acts_helpers import setup\nLATER = lambda: setup()\n",
                       "LIMIT = 3\ndef check():\n    assert LIMIT > 0\ncheck()\nprint(end='')\n",
                       "import argparse\nparser = argparse.ArgumentParser()\nparser.add_argument('--width')\n",
                       "ITEMS = []\nITEMS.append(1)\nTABLE = {}\nTABLE['a'] = 2\n",
                       "import random\nif __name__ == '__main__':\n    random.seed(2)\n"):
            with self.subTest(source=source):
                self.assertFalse(self.acts(source))

    def test_a_method_called_on_an_object_a_function_made_acts_where_its_class_has_it_act(self) -> None:
        for source in ("from acts_helpers import local_seeded\nREADY = local_seeded()\n",
                       "from acts_helpers import local_seeded_for_its_value\nREADY = local_seeded_for_its_value()\n"):
            with self.subTest(source=source):
                self.assertTrue(self.acts(source))
        self.assertFalse(self.acts("from acts_helpers import local_quiet\nBOX = local_quiet()\n"))

    def test_what_build123d_builds_and_an_initializer_reached_through_super_are_none(self) -> None:
        # Made for what they do, build123d's objects and operations add what they make to the builder active where
        # they are made, which a ``with`` of the load made: a value a body counts where it reads it.
        for source in ("from acts_helpers import plate\nPLATE = plate(3)\n",
                       "import build123d as bd\nfrom acts_helpers import ribs\nwith bd.BuildPart() as PART:\n    ribs()\n",
                       "import build123d as bd\nbd.Box(1, 2, 3)\n_ = bd.Box(1, 2, 3)\n",
                       "from acts_helpers import Holder\nHOLDER = Holder(3)\n",
                       "from acts_helpers import Bracket\nBRACKET = Bracket(3)\n",
                       "import build123d as bd\nfrom acts_helpers import Bracket\nwith bd.BuildPart() as PART:\n"
                       "    Bracket(2)\n"):
            with self.subTest(source=source):
                self.assertFalse(self.acts(source))

    def test_build123d_beyond_what_it_builds_and_what_super_reaches_act_where_they_act(self) -> None:
        for source in ("from acts_helpers import seeded_plate\nPLATE = seeded_plate(3)\n",
                       "from acts_helpers import lettered\nLETTERED = lettered()\n",
                       "import build123d as bd\nfrom pathlib import Path\nwith bd.BuildPart() as PART:\n"
                       "    bd.Box(1, 1, 1)\nbd.export_brep(PART.part, str(Path(__file__).with_suffix('.brep')))\n",
                       "import build123d as bd\nBOX = bd.Box(1, 1, 1)\nbd.Box.move(BOX, bd.Location((1, 0, 0)))\n",
                       "from nanocct.Interface import Interface_Static\nInterface_Static.IVal_s('write.precision.mode')\n",
                       "import build123d as bd\nfrom acts_helpers import labelled\nPART = labelled(bd.Box(1, 1, 1))\n",
                       "from acts_helpers import SeededChild\nCHILD = SeededChild()\n",
                       "from acts_helpers import SeededGrandchild\nGRANDCHILD = SeededGrandchild()\n",
                       "from acts_helpers import ConfiguredLater\nCONFIGURED = ConfiguredLater()\n",
                       "import build123d as bd\nimport acts_helpers\nclass Listed(bd.BasePartObject):\n"
                       "    def __init__(self):\n        super().__init__(part=bd.Box(1, 1, 1))\n"
                       "        acts_helpers.REGISTERED.append(self)\nLISTED = Listed()\n",
                       "class Holder(dict):\n    def __init__(self):\n        def inner(other):\n"
                       "            super().__init__()\n        inner(self)\nHOLDER = Holder()\n",
                       "class Holder(dict):\n    def __init__(self):\n        super(Holder, self).__init__()\n"
                       "HOLDER = Holder()\n"):
            with self.subTest(source=source):
                self.assertTrue(self.acts(source))


class EnvironmentTest(unittest.TestCase):
    """A model's key holds what its environment adds to the release's own packages, as the environment itself is
    named by it: a local package edited, or another version asked for, is another environment and builds the
    model; the release and the base's own name are no part of it."""

    MARKER = {"schema": "cad env/2", "key": "0123456789abcdef",
              "inputs": {"release": "1.0.0", "python": "3.12", "platform": "linux-x86_64"},
              "spec": {"integrations": ["build123d"], "requirements": ["/work/gears", "fasteners==2"], "editable": [],
                       "files": [], "options": [], "python": None, "lock": None},
              "local": {"/work/gears": "aaaa000011112222"}}

    def setUp(self) -> None:
        from cad._engine.kernel import memo

        self.folder = Path(tempfile.mkdtemp(prefix="engine-environment-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.script = self.folder / "strip.py"
        self.script.write_text(textwrap.dedent(ENVIRONED), encoding="utf-8")
        self.fresh(None)
        self.addCleanup(self.fresh, None)
        memo.install()

    def fresh(self, marker: dict | None, versions: dict | None = None) -> None:
        """A fresh worker in the environment ``marker`` marks, where ``versions`` are installed."""
        from importlib import metadata
        from unittest import mock

        engine_restart.restart()
        for patch in getattr(self, "patches", ()):
            patch.stop()
        installed = versions or {"fasteners": "2"}
        self.patches = [mock.patch.object(previous, "_marker", lambda: marker),
                        mock.patch.object(metadata, "version", lambda name: installed[name])]
        for patch in self.patches:
            patch.start()
        previous._ENVIRONMENT.clear()

    def held(self) -> str | None:
        """The environment the model's file records."""
        return previous.of(self.folder / "XBF/strip.xbf")["environment"]

    def strip(self) -> dict:
        (report,) = engine_restart.build(self.script, ["strip"], cwd=self.folder)
        self.assertTrue(report["ok"], report)
        return report

    def test_the_base_and_an_environment_of_a_persons_own_are_no_part_of_the_key(self) -> None:
        self.strip()
        self.assertIsNone(self.held())
        self.fresh({"schema": "cad env/2", "key": "ffff", "inputs": {"release": "2.0.0"}})  # another release's base
        self.assertEqual(self.strip()["cache"], {"used": True, "from": "xbf"})

    def test_another_environment_builds_the_model_and_the_same_one_takes_it(self) -> None:
        self.strip()
        self.fresh(self.MARKER)
        first = self.strip()
        self.assertEqual(first["cache"]["changed"], ["the packages of its environment changed"])
        held = self.held()
        self.assertRegex(held, "^[0-9a-f]{16}$")
        # The same packages under another release, in an environment of another name: taken.
        self.fresh({**self.MARKER, "key": "fedcba9876543210", "inputs": {**self.MARKER["inputs"], "release": "1.0.1"}})
        self.assertEqual(self.strip()["cache"], {"used": True, "from": "xbf"})
        changes = (("a local package edited", {**self.MARKER, "local": {"/work/gears": "bbbb000011112222"}}, None),
                   ("another version asked for", {**self.MARKER, "spec": {**self.MARKER["spec"], "requirements": [
                       "/work/gears", "fasteners==3"]}}, {"fasteners": "3"}),
                   ("another version installed for the same words", self.MARKER, {"fasteners": "2.1"}),
                   ("the base again", None, None))
        for what, marker, versions in changes:
            self.fresh(marker, versions)
            report = self.strip()
            self.assertEqual(report["cache"].get("changed"), ["the packages of its environment changed"], what)
            self.assertNotEqual(self.held(), held, what)
            self.fresh(marker, versions)
            self.assertEqual(self.strip()["cache"], {"used": True, "from": "xbf"}, what)
            held = self.held()


if __name__ == "__main__":
    unittest.main()
