"""Telemetry's crash reports (``cad_server/analytics.py``: ``signature``, ``report``, ``Recorder.crashed``): what a
crash says -- its type and its frames in code that may be named -- and what it never says: its message, a
value, a path outside cadgen, the standard library or cadgen's own dependencies, or anything of the
person's own code. And that crashes go where their process sends from, counted rather than repeated."""

from __future__ import annotations

import errno
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

from cad_server import analytics


def _user_calls(target, filename: str = "/home/someone/secret_bracket.py"):
    """A function the person wrote, in a file of theirs, that calls ``target``."""
    namespace = {"target": target}
    exec(compile("def make_secret_bracket():\n    return target()\n", filename, "exec"), namespace)  # noqa: S102
    return namespace["make_secret_bracket"]


def _raises(error: BaseException):
    """The person's model, raising ``error`` in their own code."""
    def model() -> None:
        raise error
    return _user_calls(model)


def _caught(call) -> BaseException:
    try:
        call()
    except BaseException as error:  # noqa: BLE001 - the error is what the test reads
        return error
    raise AssertionError("it did not fail")


class _Output(io.RawIOBase):
    """A process's own stream whose every write fails as ``gone`` makes the error -- a reader that left, as Windows
    says it (EINVAL), a write that timed out -- until ``gone`` is None, buffered and decoded as Python's own are."""

    def __init__(self, gone) -> None:
        super().__init__()
        self.gone = gone

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        if self.gone is not None:
            raise self.gone()
        return len(data)


def _output(test: unittest.TestCase, gone, *, buffered: bool = True) -> io.TextIOWrapper:
    """``_Output`` as Python wraps a standard stream (line-buffered text over a buffer, or, unbuffered as ``-u`` and
    ``PYTHONUNBUFFERED`` make it, text written straight through to the descriptor), freed of its failure as the test
    ends so that nothing it still holds is complained about."""
    raw = _Output(gone)
    stream = (io.TextIOWrapper(io.BufferedWriter(raw), encoding="utf-8", line_buffering=True) if buffered
              else io.TextIOWrapper(raw, encoding="utf-8", write_through=True))

    def free() -> None:
        raw.gone = None
        stream.close()

    test.addCleanup(free)
    return stream


def _einval() -> OSError:
    return OSError(errno.EINVAL, "Invalid argument")  # what Windows says of a write to a pipe its reader closed


def _cadgen_bug() -> None:
    """A mistake in cadgen's own code, as a crash would find one: a KeyError raised inside cadgen."""
    analytics._Tally().note("no such event", ("secret_part",), {})


class SignatureTest(unittest.TestCase):
    def test_a_bug_in_cadgen_names_its_frames_and_nothing_the_person_made(self) -> None:
        error = _caught(_user_calls(_cadgen_bug))
        found = analytics.signature(error, "build", bugs_only=True)
        self.assertEqual((found["where"], found["type"], found["handled"]), ("build", "KeyError", True))
        files = [frame["file"] for frame in found["frames"]]
        self.assertIn("<user>", files)
        self.assertEqual(files[-1], "cad_server/analytics.py", "the innermost frame is where it failed")
        self.assertEqual(found["frames"][-1]["function"], "_Tally.note")
        self.assertTrue(analytics.valid_signature(found))
        said = json.dumps(found)
        for secret in ("secret", "/home/someone", "no such event", os.path.expanduser("~")):
            self.assertNotIn(secret, said)

    def test_the_persons_own_errors_are_theirs_and_never_a_crash_of_cadgens(self) -> None:
        def mistake() -> None:
            raise KeyError("the part they named")

        error = _caught(_user_calls(lambda: exec(compile("raise KeyError('x')", "/work/model.py", "exec"))))  # noqa: S102
        self.assertIsNone(analytics.signature(error, "build", bugs_only=True), "raised in their code")
        self.assertIsNone(analytics.signature(_caught(_user_calls(mistake)), "command", bugs_only=True))
        # An error cadgen raises on purpose, for what it was given, is not a bug either.
        self.assertIsNone(analytics.signature(_caught(lambda: int("not a number")), "command", bugs_only=True))
        # At a boundary that must never fail (a tool's call, a route), any error is a crash; one the
        # person's code defined is named only as theirs.
        defined: dict = {}
        exec(compile("class BracketError(Exception):\n    pass\n", "/work/errors.py", "exec"), defined)  # noqa: S102
        defined["BracketError"].__module__ = "errors_of_theirs"
        theirs = analytics.signature(defined["BracketError"]("secret"), "tool", tool="cad_show")
        self.assertEqual((theirs["type"], theirs["tool"]), ("<user>", "cad_show"))
        for stop in (KeyboardInterrupt(), SystemExit(1)):
            self.assertIsNone(analytics.signature(stop, "command"))
        self.assertIsNone(analytics.signature(KeyError("x"), "somewhere"))

    def test_an_error_cadgen_raises_on_purpose_is_never_its_bug_whatever_its_type(self) -> None:
        # cadgen tells a person their mistake in Python's own words ("@step must return a build123d Shape" is a TypeError):
        # a crash is only an error Python raised in cadgen's code, never one at a raise.
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        source = folder / "generation.py"
        source.write_text("def told():\n    raise TypeError(\n        '@step must return a build123d Shape')\n\n"
                          "def told_too(x):\n    if not x: raise KeyError('no such joint')\n\n"
                          "def broke():\n    return {}['tree']\n", encoding="utf-8")
        namespace: dict = {}
        exec(compile(source.read_text(encoding="utf-8"), str(source), "exec"), namespace)  # noqa: S102
        file_of = analytics._file_of
        ours = os.path.realpath(source)
        with mock.patch.object(analytics, "_file_of", lambda path: "cad/_internal/generation.py"
                               if os.path.realpath(path) == ours else file_of(path)):
            self.assertIsNone(analytics.signature(_caught(namespace["told"]), "build", bugs_only=True))
            self.assertIsNone(analytics.signature(_caught(lambda: namespace["told_too"](0)), "build", bugs_only=True))
            found = analytics.signature(_caught(_user_calls(namespace["broke"])), "build", bugs_only=True)
        self.assertEqual(found["frames"][-1], {"file": "cad/_internal/generation.py", "function": "broke", "line": 9})

    def test_what_a_model_asks_wrongly_of_cadgens_helpers_is_its_own_mistake(self) -> None:
        # A name build123d does not have, asked of the module cadgen's finder bound lazily (still with Python's
        # suggestion), and a colour that is none: the person's mistakes, never cadgen's crash.
        import traceback

        import build123d as bd

        from cad.engine.colors import linear

        missing = _caught(_user_calls(lambda: bd.Boxx))
        self.assertIsInstance(missing, AttributeError)
        if sys.version_info >= (3, 12):  # Python's own hint: 3.11 gives none for a module's attribute
            self.assertIn("Did you mean: 'Box'?", "".join(traceback.format_exception_only(missing)))
        not_a_colour = _caught(_user_calls(lambda: linear(0x2E3742, "a shape's color")))
        self.assertIsInstance(not_a_colour, ValueError)
        self.assertIn("not 3028802", str(not_a_colour))
        for error in (missing, not_a_colour):
            with self.subTest(error=type(error).__name__):
                self.assertIsNone(analytics.signature(error, "build", bugs_only=True))
        self.assertIs(bd.Box, __import__("build123d").Box, "a name it has is build123d's own")

    def test_the_other_end_leaving_or_the_persons_own_recursion_is_never_a_crash(self) -> None:
        def write() -> None:
            raise BrokenPipeError(32, "Broken pipe")

        # A reader that closed the command's own output (`| head`): its stdout is the pipe that broke.
        with mock.patch.object(analytics, "failed_output", return_value=sys.stdout):
            self.assertIsNone(analytics.signature(_caught(write), "command", handled=False))
        # Another pipe the command wrote to (a child's stdin), and a route's own connection out, are cadgen's: a
        # page leaving a route is the response writer's to swallow, and never reaches here.
        with mock.patch.object(analytics, "failed_output", return_value=None):
            self.assertEqual(analytics.signature(_caught(write), "command", handled=False)["type"], "BrokenPipeError")
        for error in (ConnectionAbortedError(10053, "aborted"), ConnectionRefusedError()):
            self.assertEqual(analytics.signature(error, "route", handled=False)["type"], type(error).__name__)
        # Anywhere else it may be cadgen's: a tool's call, a request, a command's own connection.
        self.assertEqual(analytics.signature(ConnectionAbortedError(), "tool")["type"], "ConnectionAbortedError")
        self.assertEqual(analytics.signature(ConnectionResetError(), "command")["type"], "ConnectionResetError")

        # A RecursionError: whose cycle it is. This file stands in for cadgen's code.
        def ours() -> None:
            ours()

        def model() -> None:  # cadgen's wrapper, calling a model that calls itself through it
            _user_calls(model, "/work/model.py")()

        file_of, here = analytics._file_of, os.path.realpath(__file__)
        self.addCleanup(sys.setrecursionlimit, sys.getrecursionlimit())
        sys.setrecursionlimit(200)  # a short stack: each frame's file is looked up on disk
        with mock.patch.object(analytics, "_file_of", lambda path: "cad/engine/model.py"
                               if os.path.realpath(path) == here else file_of(path)):
            theirs, mine = _caught(model), _caught(_user_calls(ours, "/work/model.py"))
            sys.setrecursionlimit(1000)
            for where, bugs_only in (("build", True), ("tool", False)):
                with self.subTest(where=where):
                    self.assertIsNone(analytics.signature(theirs, where, bugs_only=bugs_only), "theirs is in the cycle")
                    found = analytics.signature(mine, where, bugs_only=bugs_only)
                    self.assertEqual((found["type"], {frame["file"] for frame in found["frames"]}),
                                     ("RecursionError", {"cad/engine/model.py"}), "the person's call is far outside it")

    def test_a_write_to_the_commands_own_output_that_failed_is_never_a_crash_and_any_other_oserror_is(self) -> None:
        # Windows says a pipe its reader closed, or a console gone, is EINVAL, a plain OSError: on stdout (a result)
        # and on stderr (a usage error, a notice), as on Linux and macOS a write that timed out or a terminal hung up.
        for name, gone in (("stdout", _einval), ("stderr", _einval),
                           ("stdout", lambda: TimeoutError(errno.ETIMEDOUT, "Operation timed out"))):
            with self.subTest(stream=name, error=gone.__name__):
                stream = _output(self, gone)
                with mock.patch.object(sys, name, stream):
                    error = _caught(lambda: print('{"ok":true}', file=getattr(sys, name), flush=True))
                    self.assertIs(analytics.failed_output(error), stream)
                    self.assertIsNone(analytics.signature(error, "command", handled=False))
        # Both streams taking what is written, an OSError of the same errno is no stream's: a file of cadgen's, a
        # child's pipe. Nor is a stream that would block: it is still there.
        for error in (_einval(), PermissionError(errno.EACCES, "Permission denied"), BlockingIOError(errno.EAGAIN, "")):
            with self.subTest(error=type(error).__name__):
                self.assertIsNone(analytics.failed_output(error))
                self.assertEqual(analytics.signature(error, "command", handled=False)["type"], type(error).__name__)

    def test_cadgens_own_module_gone_is_its_installation_removed_and_never_a_crash(self) -> None:
        import importlib

        # uv replacing the environment under a running command: a module of cadgen's is not there, nor is cadgen.
        import cad_server

        for missing in ("cadgen._gone_under_this_test", "cad._internal._gone_under_this_test"):
            with self.subTest(missing=missing):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", FutureWarning)  # cadgen's deprecation, not this test's subject
                    gone = _caught(lambda: importlib.import_module(missing))
                self.assertIsInstance(gone, ModuleNotFoundError)
                with mock.patch.object(cad_server, "__file__", str(Path(tempfile.gettempdir()) / "removed" / "__init__.py")):
                    self.assertIsNone(analytics.signature(gone, "command", handled=False))
                # The same import with cadgen still installed is a stale import: cadgen's bug, reported.
                self.assertEqual(analytics.signature(gone, "command", handled=False)["type"], "ModuleNotFoundError")
        # A module cadgen imports from another package that is not installed is cadgen's to fix; so is a name a
        # module of cadgen's does not have (the module is there).
        missing_dependency = _caught(lambda: importlib.import_module("cadgen_test_absent_dependency"))
        self.assertEqual(analytics.signature(missing_dependency, "command", handled=False)["type"], "ModuleNotFoundError")
        no_such_name = _caught(lambda: exec("from cad_server.analytics import no_such_name_here", {}))  # noqa: S102
        self.assertEqual(analytics.signature(no_such_name, "command", handled=False)["type"], "ImportError")

    def test_an_installed_package_that_is_not_cadgens_is_never_named(self) -> None:
        site = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, site, ignore_errors=True)
        (site / "acme_private").mkdir()
        (site / "acme_private" / "__init__.py").write_text("def fail():\n    return {}['x']\n", encoding="utf-8")
        sys.path.insert(0, str(site))
        self.addCleanup(sys.path.remove, str(site))
        self.addCleanup(sys.modules.pop, "acme_private", None)
        import acme_private  # noqa: PLC0415

        places, ours = analytics._places()
        with mock.patch.object(analytics, "_places", return_value=(((os.path.realpath(site), "site"), *places), ours)):
            found = analytics.signature(_caught(acme_private.fail), "route")
        self.assertEqual([frame["file"] for frame in found["frames"]], ["<user>"])
        self.assertNotIn("acme", json.dumps(found))
        self.assertIn("build123d", ours, "cadgen's own dependencies are named")

    def test_a_crash_from_elsewhere_is_taken_only_if_this_module_would_have_made_it(self) -> None:
        good = {"where": "page", "type": "TypeError", "handled": False,
                "frames": [{"file": "assets/index-Bx3k2.js", "function": "Kt", "line": 1, "column": 48213,
                            "chunk_id": "0de4d024-c159-4f6d-b15a-cc4ef7a6856d"}]}
        self.assertTrue(analytics.valid_signature(good))
        self.assertTrue(analytics.valid_signature(analytics.died(-11)))
        # Windows ends a faulted process with its exception code (STATUS_ACCESS_VIOLATION): that is its exit
        # status, and the crash says it as a signal's would.
        self.assertEqual(analytics.died(0xC0000005)["status"], 0xC0000005)
        self.assertTrue(analytics.valid_signature(analytics.died(0xC0000005)))
        # The engine's crash of no kernel process says which failure it was, a word of ours; no other crash does.
        unavailable = {"where": "tool", "type": analytics.KERNEL_UNAVAILABLE, "handled": True, "frames": [],
                       "cause": "network"}
        self.assertTrue(analytics.valid_signature(unavailable))
        for bad in ({**unavailable, "cause": "dns error: failed to lookup address"}, {**good, "cause": "network"}):
            with self.subTest(bad=bad):
                self.assertFalse(analytics.valid_signature(bad))
        for status in (70000, -0xC0000005, 0x100000000):
            with self.subTest(status=status):
                self.assertNotIn("status", analytics.died(status))
                self.assertFalse(analytics.valid_signature({**analytics.died(-11), "status": status}))
        for bad in (
            {**good, "message": "Cannot read properties of undefined (reading 'secret')"},
            {**good, "frames": [{"file": "/Users/someone/secret.js", "function": "f", "line": 1}]},
            {**good, "frames": [{"file": "C:\\Users\\someone\\secret.js", "function": "f", "line": 1}]},
            {**good, "frames": [{"file": "../secret.js", "function": "f", "line": 1}]},
            {**good, "frames": [{"file": "a.js", "function": "make secret bracket", "line": 1}]},
            {**good, "frames": [{"file": "a.js", "function": "f", "line": -1}]},
            {**good, "frames": [{"file": "a.js", "function": "f", "line": 1, "source": "secret"}]},
            {**good, "frames": [{"file": "a.js", "function": "f", "line": 1, "chunk_id": "secret"}]},
            {**good, "where": "build"},  # only a page's frames name a chunk
            {**good, "frames": good["frames"] * (analytics.MAX_FRAMES + 1)},
            {**good, "type": "TypeError: secret"},
            {**good, "where": "elsewhere"},
            {**good, "handled": "no"},
            {**good, "tool": "rm -rf"},
            {**good, "status": True},
            "a crash",
        ):
            with self.subTest(bad=bad):
                self.assertFalse(analytics.valid_signature(bad))


class FailureReasonTest(unittest.TestCase):
    """Why a build or a snapshot failed (``build_failure``, ``snapshot_failure``): a word of a closed vocabulary,
    from what the error is and whose code raised it, never from what it says."""

    def setUp(self) -> None:
        # A module of cadgen's, as the frames place it: one that calls into a dependency, one that refuses what it
        # was given at a raise, and one with a mistake in it.
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        source = folder / "export.py"
        source.write_text("def export(write):\n    return write()\n\n"
                          "def refuse():\n    raise TypeError(\n        '@step must return a build123d Shape')\n\n"
                          "def broke():\n    return {}['tree']\n", encoding="utf-8")
        self.cadgen: dict = {}
        exec(compile(source.read_text(encoding="utf-8"), str(source), "exec"), self.cadgen)  # noqa: S102
        located, ours = analytics._located, os.path.realpath(source)
        placed = mock.patch.object(analytics, "_located", lambda path: ("ours", "cad/_internal/export.py")
                                   if os.path.realpath(path) == ours else located(path))
        placed.start()
        self.addCleanup(placed.stop)

    def test_a_builds_failure_is_named_by_what_failed_and_whose_code_raised_it(self) -> None:
        import functools
        import importlib

        from PIL import Image

        kernel = functools.partial(Image.new, "NOT A MODE", (1, 1))  # a library refusing what it was asked
        raises = _raises
        cases = {
            "model_error": raises(ValueError("No module named secret: a message is never read")),
            "kernel_error": _user_calls(kernel),
            "refused": _user_calls(self.cadgen["refuse"]),
            "export_error": lambda: self.cadgen["export"](kernel),
            "bug": _user_calls(self.cadgen["broke"]),
            "script_error": lambda: compile("def (", "/work/secret_model.py", "exec"),
            "missing_module": _user_calls(lambda: importlib.import_module("secret_missing_module")),
            "missing_file": _user_calls(lambda: open("/nonexistent/secret.step", encoding="utf-8")),
            "io_error": raises(PermissionError("locked")),
            "timeout": raises(TimeoutError()),
            "memory": raises(MemoryError()),
        }
        for reason, call in cases.items():
            with self.subTest(reason=reason):
                error = _caught(call)
                self.assertEqual(analytics.build_failure(error), reason)
                # The same as a crash report finds: a bug, and only a bug, is cadgen's own mistake.
                self.assertEqual(analytics.signature(error, "build", bugs_only=True) is not None, reason == "bug")
        self.assertLessEqual(set(cases), analytics.BUILD_FAILURES)
        # A name a module does not have is the model's mistake, not a module missing from the machine.
        misspelled = _caught(_user_calls(lambda: exec("from os import secret_name_os_does_not_have")))
        self.assertNotIsInstance(misspelled, ModuleNotFoundError)
        self.assertEqual(analytics.build_failure(misspelled), "model_error")

    def test_a_reason_cadgen_names_where_it_raises_stands_but_never_over_a_bug(self) -> None:
        named = _caught(_raises(analytics.because(ValueError(), "export_error")))  # the person's frames say model_error
        self.assertEqual(analytics.build_failure(named), "export_error")
        error = _caught(_user_calls(self.cadgen["broke"]))
        analytics.because(error, "missing_file")
        self.assertEqual(analytics.build_failure(error), "bug")
        # The innermost name stands; one outside the vocabulary names nothing.
        twice = analytics.because(analytics.because(ValueError(), "timeout"), "memory")
        self.assertEqual(analytics.build_failure(twice), "timeout")
        self.assertEqual(analytics.build_failure(analytics.because(ValueError(), "Secret words")), "other")
        self.assertEqual(analytics.build_failure(ValueError()), "other", "no frames: whose code is unknown")


class _Recording(unittest.TestCase):
    """A recorder that shares, sending into ``self.sent``."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        environment = mock.patch.dict(os.environ, {"CAD_STATE_DIR": str(self.tmp), "DO_NOT_TRACK": "",
                                                   "CAD_TELEMETRY": ""})
        environment.start()
        self.addCleanup(environment.stop)
        analytics.choose(True, by="cli", path=self.tmp / "settings.json")
        self.sent: list[dict] = []
        self.recorder = analytics.Recorder(path=self.tmp / "settings.json", send=lambda payload: self.sent.append(payload) or True)

    def crashes(self) -> list[dict]:
        self.assertTrue(self.recorder.flush())
        return [event for event in self.sent[-1]["events"] if event["name"] == "exception"]


class RecorderCrashTest(_Recording):
    def test_the_same_crash_is_sent_once_with_how_many_times_it_happened(self) -> None:
        for _ in range(3):
            self.recorder.crashed(_caught(_cadgen_bug), "tool", tool="cad_show")
        self.recorder.crashed(analytics.died(-9))
        self.recorder.crashed({"where": "page", "type": "TypeError", "handled": False, "frames": [], "message": "secret"})
        crashes = self.crashes()
        self.assertEqual([(crash["type"], crash["count"]) for crash in crashes], [("KeyError", 3), ("WorkerDied", 1)])
        self.assertEqual(crashes[1]["status"], -9)
        # Past a batch's room, crashes wait for the next; past a window's, a new one is not counted.
        with mock.patch.object(analytics, "CRASHES_PER_BATCH", 1), mock.patch.object(analytics, "CRASHES_PENDING", 2):
            for status in (1, 2, 3):
                self.recorder.crashed(analytics.died(status))
            self.assertEqual([crash["status"] for crash in self.crashes()], [1])
            self.assertEqual([crash["status"] for crash in self.crashes()], [2])
            self.assertFalse(self.recorder.flush())

    def test_a_process_sends_its_crashes_and_a_command_hands_its_own_over(self) -> None:
        noted: list[dict] = []
        analytics.collect_crashes(noted.append)
        self.addCleanup(analytics.collect_crashes, None)
        analytics.report(_caught(_cadgen_bug), "route")
        analytics.report(_caught(lambda: int("x")), "command", bugs_only=True)  # raised on purpose: none
        self.assertEqual([crash["where"] for crash in noted], ["route"])
        analytics.collect_crashes(None)
        with mock.patch.object(analytics, "hand_over") as handed:
            analytics.report(_caught(_cadgen_bug), "command", handled=False)
        [counts] = [call.args[0] for call in handed.call_args_list]
        self.assertEqual([(crash["where"], crash["handled"]) for crash in counts["crashes"]], [("command", False)])
        # Reporting never fails what failed.
        with mock.patch.object(analytics, "hand_over", side_effect=RuntimeError("broken")):
            analytics.report(_caught(_cadgen_bug), "command")


class ServerCrashTest(_Recording):
    """The CAD app: a request that fails for no reason its client gave is a crash; a tool's own failure is not."""

    def serve(self):
        from cad_server.mcp.server import Server
        from cad_server.mcp.ui import AppPage
        from cad_server.viewer.recents import RecentStore

        (self.tmp / "app").mkdir(exist_ok=True)
        server = Server(page=AppPage(self.tmp / "app"), recents=RecentStore(self.tmp / "state"), analytics=self.recorder)
        server.handle("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "codex-mcp-client", "version": "0.159.0"}}, None)
        return server

    def call(self, server, name: str, arguments: dict | None = None):
        from cad_server.mcp.protocol import RequestContext

        return server.handle("tools/call", {"name": name, "arguments": arguments or {}}, RequestContext(1, {"threadId": "t"}))

    def test_a_tool_that_breaks_is_answered_as_ever_and_counted_as_a_crash(self) -> None:
        from cad_server.mcp.protocol import RpcError
        from cad_server.mcp.server import Server

        server = self.serve()
        self.assertTrue(self.call(server, "cad_show", {"source": str(self.tmp / "missing.step")}).get("isError"))  # its own failure
        with self.assertRaises(RpcError):
            self.call(server, "cad_no_such_tool")  # the client's mistake
        with mock.patch.object(Server, "_tool_cad_show", side_effect=KeyError("secret part")):
            with self.assertRaises(KeyError):  # the protocol answers it as an internal error (protocol.Connection)
                self.call(server, "cad_show", {"source": "a.step"})
        [crash] = self.crashes()
        self.assertEqual((crash["where"], crash["tool"], crash["type"], crash["count"]), ("tool", "cad_show", "KeyError", 1))
        self.assertNotIn("secret", json.dumps(self.sent))

    def test_a_kernel_environment_that_cannot_be_made_is_one_crash_with_its_cause_however_many_calls_it_fails(self) -> None:
        # 0.11.9: 93 crashes from 12 installs, each call making the base again and failing, and nothing said why.
        # Now the failure is remembered, every call is counted as failed for it, and its crash is sent once per
        # making that failed, with a word for which failure it was.
        import contextlib
        import io
        import subprocess

        from cad.engine import places
        from cad_server._internal import base

        core = self.tmp / "core"
        installation = base.Installation(release="9.9.9", python="3.14.2",
                                         executable=str(base.interpreter(core)), prefix=str(core),
                                         root=str(core / "site-packages"), source=None, arch="arm64", kernel=False)
        making = base.Making(clock=lambda: 0.0)
        asked: list[str] = []

        def uv(step, folder, settings=None):
            asked.append(step[1])
            return subprocess.CompletedProcess(step, 2, "", "error: Failed to inspect Python interpreter at secret_path")

        server = self.serve()
        server.warm = places.kernel  # as the engine's pool asks it
        step = self.tmp / "arm.step"
        step.write_bytes(b"\0")
        with mock.patch.dict(os.environ, {"CAD_CACHE_DIR": str(self.tmp / "cache")}), \
                mock.patch.object(places, "KERNEL", base.kernel), mock.patch.object(base, "MAKING", making), \
                mock.patch.object(base, "_uv", uv), mock.patch.object(base, "find_uv", return_value="uv"), \
                mock.patch.object(base.Installation, "here", return_value=installation), \
                contextlib.redirect_stderr(io.StringIO()):
            answers = [self.call(server, "cad_open", {"source": str(step)}) for _ in range(3)]
            self.assertEqual(asked, ["venv"], "made once: the later calls are told the failure")
            [crash] = self.crashes()
            failed = [event for event in self.sent[-1]["events"] if event["name"] == "tool_failure"]
            making.follow(lambda _line: None)  # `cad run` makes it again, and it fails again: one crash more
            self.call(server, "cad_open", {"source": str(step)})
            [again] = self.crashes()
        self.assertTrue(all(answer["isError"] for answer in answers))
        self.assertIn('`cad run -c "import build123d"` tries again', answers[0]["content"][0]["text"])
        self.assertIn("nothing made since", answers[2]["content"][0]["text"])
        self.assertEqual((crash["type"], crash["cause"], crash["count"]),
                         ("cad.engine.serve.KernelProcessesUnavailable", "python", 1))
        self.assertEqual(failed, [{"name": "tool_failure", "tool": "cad_open", "reason": "no_kernel", "count": 3}])
        self.assertEqual((again["cause"], again["count"]), ("python", 1))
        self.assertNotIn("secret", json.dumps(self.sent))


class CommandCrashTest(unittest.TestCase):
    """A command sends nothing itself: its crash is kept with its counts (``analytics.hand_over``)."""

    def setUp(self) -> None:
        analytics.collect_crashes(None)
        handed = mock.patch.object(analytics, "hand_over")
        self.handed = handed.start()
        self.addCleanup(handed.stop)

    def crashes(self) -> list[dict]:
        return [crash for call in self.handed.call_args_list for crash in call.args[0].get("crashes", ())]

    def test_a_command_that_fails_past_its_own_report_is_a_crash_and_still_fails(self) -> None:
        from cad_server import cli

        with mock.patch("cad_server.cli.telemetry.main", side_effect=_caught(_cadgen_bug).__class__("secret")), \
                mock.patch.object(cli, "_tell"), self.assertRaises(KeyError):
            cli.main(["telemetry", "status"])
        self.assertEqual([(crash["where"], crash["handled"]) for crash in self.crashes()], [("command", False)])

    @unittest.skipIf(sys.platform == "win32", "Windows has no SIGPIPE, and says a closed pipe is EINVAL")
    def test_a_command_whose_output_is_closed_stops_quietly_and_reports_nothing(self) -> None:
        import subprocess

        # `cad ... | head`, its reader gone before it writes: no traceback, the exit a shell gives
        # `yes | head`, and nothing handed over, which a command would do through `report`.
        read, write = os.pipe()
        os.close(read)
        code = ("import sys\nfrom cad_server import analytics, cli\n"
                "analytics.report = lambda *a, **k: sys.stderr.write('reported\\n')\n"
                "cli._run = lambda *a: sys.stdout.write('x' * 1_000_000) and 0\n"
                "sys.exit(cli.main(['telemetry', 'status']))\n")
        try:
            done = subprocess.run([sys.executable, "-c", code], stdout=write, stderr=subprocess.PIPE,
                                  env={**os.environ, "CAD_TELEMETRY": "0"}, timeout=60)
        finally:
            os.close(write)
        self.assertEqual((done.returncode, done.stderr), (141, b""))
        # Another pipe it wrote to (a child that died before reading its stdin) is a failure like any other: said,
        # and the command fails, its own output still open.
        code = ("import sys\nfrom cad_server import cli\n"
                "def run(*a):\n    raise BrokenPipeError(32, 'Broken pipe')\n"
                "cli._run = run\nsys.exit(cli.main(['telemetry', 'status']))\n")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, env={**os.environ, "CAD_TELEMETRY": "0"},
                              timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertIn(b"BrokenPipeError", done.stderr)

    @unittest.skipIf(sys.platform == "win32", "a socket is no child's stdout on Windows")
    def test_a_command_whose_output_is_a_socket_its_reader_reset_stops_quietly_and_reports_nothing(self) -> None:
        import socket
        import struct
        import subprocess

        # A host reading the command's output on a socket that it reset (or whose connection timed out): the
        # write says why once (ECONNRESET, ETIMEDOUT) and the flush after it EPIPE; a write larger than the buffer
        # leaves nothing to flush where Python is older than 3.14. Either way the output is gone: no traceback.
        with socket.create_server(("127.0.0.1", 0)) as listener:
            output = socket.create_connection(listener.getsockname())
            self.addCleanup(output.close)
            reader, _ = listener.accept()
        reader.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        reader.close()  # a reset, not a close
        code = ("import sys\nfrom cad_server import analytics, cli\n"
                "analytics.report = lambda *a, **k: sys.stderr.write('reported\\n')\n"
                "cli._run = lambda *a: print('x' * 1_000_000) or 0\n"
                "sys.exit(cli.main(['telemetry', 'status']))\n")
        done = subprocess.run([sys.executable, "-c", code], stdout=output.fileno(), stderr=subprocess.PIPE,
                              env={**os.environ, "CAD_TELEMETRY": "0"}, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (141, b""))

    def test_a_command_whose_output_fails_as_windows_says_it_stops_quietly_and_reports_nothing(self) -> None:
        import signal

        from cad_server import cli

        closed = 128 + signal.SIGPIPE if hasattr(signal, "SIGPIPE") else 1
        # A usage error said on a stderr whose reader left (EINVAL), past the command's own run (`_main`); and a
        # JSON answer on such a stdout, before any command runs (`main`): no traceback, nothing reported.
        for argv, name in ((["server", "--no-such-option"], "stderr"), (["no-such-command", "--json"], "stdout")):
            with self.subTest(argv=argv):
                streams = {"stdout": io.StringIO(), "stderr": io.StringIO(), name: _output(self, _einval)}
                with mock.patch.object(sys, "stdout", streams["stdout"]), \
                        mock.patch.object(sys, "stderr", streams["stderr"]), mock.patch.object(cli, "_tell"):
                    self.assertEqual(cli.main(argv), closed)
                self.assertEqual(self.crashes(), [])
        # A stdout that is there but did not take the answer (a write that timed out): no crash either, and said in
        # its one line on stderr, which still takes it.
        stdout, stderr = _output(self, lambda: TimeoutError(errno.ETIMEDOUT, "Operation timed out")), io.StringIO()
        with mock.patch.object(sys, "stdout", stdout), mock.patch.object(sys, "stderr", stderr):
            self.assertEqual(cli.main(["no-such-command", "--json"]), 1)
        self.assertEqual(stderr.getvalue(), "cad: could not write its output: Operation timed out\n")
        self.assertEqual(self.crashes(), [])

    def test_an_answer_whose_write_leaves_nothing_to_flush_on_a_closed_output_stops_quietly_and_reports_nothing(
            self) -> None:
        import signal
        from types import SimpleNamespace

        from cad.engine import api, client
        from cad.results import CheckResult
        from cad_server import cli
        from cad_server._internal.cli_from_function import emit
        from cad_server.cli.document_types import _verdict
        from cad_server.engine import cli as engine_cli

        closed = 128 + signal.SIGPIPE if hasattr(signal, "SIGPIPE") else 1
        # A check's answer (`cad step dfm --json`: `_verdict`), a study's (`cad step solve`: `emit`) and the engine
        # verbs' (`cad server status`, `cad step inspect`, `cad step export`, with `--json` and without) on a stdout
        # whose reader left, as Windows says it (EINVAL or EPIPE), where there is no `poll` to ask: written unbuffered
        # (`-u`, PYTHONUNBUFFERED), or in one write larger than the stream's buffer, it leaves nothing in the buffer
        # for a flush to fail on. No traceback, nothing reported, and the status of a reader gone.
        answer = CheckResult(ok=True, path=Path("part.step"), summary="x" * 300_000)
        files = [SimpleNamespace(path=Path(f"part-{index}.stl"), kind="stl", bytes=1024, seconds=0.5, written=True,
                                 robot=None) for index in range(10_000)]
        for module, name, value in ((client, "sweep", lambda **_: {"removed": [], "stopped": []}),
                                    (client, "request", lambda *_, **__: {"workers": ["x" * 300_000]}),
                                    (api, "inspect", lambda *_, **__: {"summary": "x" * 300_000}),
                                    (api, "export", lambda *_, **__: files)):
            self.enterContext(mock.patch.object(module, name, value))
        renderers = {"_verdict": lambda: _verdict(lambda: answer, prog="cad step dfm", as_json=True,
                                                  source="part.step"),
                     "emit": lambda: emit(lambda: answer, prog="cad step solve", as_json=False),
                     "status --json": lambda: engine_cli.run("status", ["--json"], "cad server status"),
                     "inspect --json": lambda: engine_cli.run("inspect", ["part.step", "--json"], "cad step inspect"),
                     "export --json": lambda: engine_cli.run("export", ["part.step", "part.stl", "--json"],
                                                             "cad step export"),
                     "export": lambda: engine_cli.run("export", ["part.step", "part.stl"], "cad step export")}
        for renderer, run in renderers.items():
            for gone in (_einval, lambda: BrokenPipeError(errno.EPIPE, "Broken pipe")):
                for buffered in (False, True):
                    with self.subTest(renderer=renderer, error=gone().__class__.__name__, buffered=buffered):
                        self.handed.reset_mock()
                        stderr = io.StringIO()
                        with mock.patch.object(sys, "stdout", _output(self, gone, buffered=buffered)), \
                                mock.patch.object(sys, "stderr", stderr), mock.patch.object(cli, "_tell"), \
                                mock.patch.object(cli, "_run", lambda *_: run()):
                            self.assertEqual(cli.main(["step", "dfm", "--json"]), closed)
                        self.assertEqual((stderr.getvalue(), self.crashes()), ("", []))

    def test_a_commands_reported_failure_is_a_crash_only_when_it_is_a_mistake_in_cadgens_code(self) -> None:
        import io

        from cad_server._internal.cli_from_function import emit

        def told() -> None:
            raise ValueError("no such file: /home/someone/secret.step")

        for invoke in (told, _cadgen_bug):
            emit(invoke, prog="cad urdf validate", as_json=True, stdout=io.StringIO())
        [crash] = self.crashes()
        self.assertEqual((crash["where"], crash["type"], crash["frames"][-1]["file"]), ("command", "KeyError", "cad_server/analytics.py"))


if __name__ == "__main__":
    unittest.main()
