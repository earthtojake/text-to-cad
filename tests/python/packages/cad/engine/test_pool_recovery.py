"""A reader or mesh child that dies must not disable the shared engine daemon until restart: the
next read or mesh rebuilds the pool, as the STEP path already does. Covers serve.Server._readers
and serve.Mesher.processes self-healing a broken ProcessPoolExecutor, one whose processes die as it
warms them replaced once and then said in words, a pool on Windows held to the standard library's
limit, and where a STEP read goes when reads come at once (``Server._reading``: the reader, else one
of its helpers)."""

from __future__ import annotations

import concurrent.futures.process
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support.paths import add_sources

SRC = add_sources()  # the three packages' sources, as PYTHONPATH names them

from cad._engine import serve  # noqa: E402


class FakePool:
    """A stand-in ProcessPoolExecutor: no child processes, records shutdown, can be marked broken."""

    instances: list["FakePool"] = []

    def __init__(self, *args, **kwargs):
        self._broken = False
        self.shut = False
        FakePool.instances.append(self)

    def submit(self, *args, **kwargs):
        future: "object" = __import__("concurrent.futures", fromlist=["Future"]).Future()
        future.set_result(True)
        return future

    def shutdown(self, *args, **kwargs):
        self.shut = True


class DyingPool(FakePool):
    """A pool whose processes die as it starts them: a job handed to it finds it broken, as
    ``ProcessPoolExecutor.submit`` does once its manager thread has heard a process go."""

    def submit(self, *args, **kwargs):
        self._broken = "A child process terminated abruptly, the process pool is not usable anymore"
        raise concurrent.futures.process.BrokenProcessPool(self._broken)


class PoolRecoveryTest(unittest.TestCase):
    def setUp(self):
        FakePool.instances = []
        self._real = serve.concurrent.futures.ProcessPoolExecutor
        serve.concurrent.futures.ProcessPoolExecutor = FakePool

    def tearDown(self):
        serve.concurrent.futures.ProcessPoolExecutor = self._real

    def test_a_broken_reader_pool_is_rebuilt_on_the_next_read(self):
        server = serve.Server.__new__(serve.Server)
        server.foreign_lock = threading.Lock()
        server.reader = None
        first = server._readers()
        self.assertIs(server.reader, first)
        again = server._readers()
        self.assertIs(again, first)  # a healthy pool is reused, not replaced
        first._broken = "a child died"
        rebuilt = server._readers()
        self.assertIsNot(rebuilt, first)  # the dead pool is replaced
        self.assertTrue(first.shut)  # and shut down
        self.assertFalse(getattr(rebuilt, "_broken"))

    def test_a_broken_mesh_pool_is_rebuilt_on_the_next_job(self):
        mesher = serve.Mesher(mode="processes", workers=1)
        first = mesher.processes()
        self.assertIs(mesher.processes(), first)  # reused while healthy
        first._broken = "a child died"
        rebuilt = mesher.processes()
        self.assertIsNot(rebuilt, first)
        self.assertTrue(first.shut)

    def pools(self, *kinds):
        """``ProcessPoolExecutor`` making each of ``kinds`` in turn."""
        made = iter(kinds)
        serve.concurrent.futures.ProcessPoolExecutor = lambda *args, **kwargs: next(made)(*args, **kwargs)

    def test_a_mesh_pool_whose_processes_die_as_it_warms_is_replaced_once(self):
        # Seen on Windows (0.11.21): a page's warm (``Server.warm``) handed the new pool its first jobs, its processes
        # had died, and ``submit``'s BrokenProcessPool failed the CAD tool's call as an internal error.
        self.pools(DyingPool, FakePool)
        mesher = serve.Mesher(mode="processes", workers=3)
        pool = mesher.processes()
        dead, live = FakePool.instances
        self.assertIs(pool, live)
        self.assertTrue(dead.shut, "the broken pool is shut down, never kept")
        self.assertTrue(mesher.warm)
        self.assertIs(mesher.processes(), live)

    def test_a_pool_that_breaks_again_is_said_in_words_and_the_next_use_tries_anew(self):
        self.pools(DyingPool, DyingPool, FakePool)
        mesher = serve.Mesher(mode="processes", workers=3)
        with self.assertRaises(serve.KernelProcessesUnavailable) as raised:
            mesher.processes()
        error = raised.exception
        self.assertEqual(error.cause, "broken")
        self.assertIn("exited as they started, in a new pool too", str(error))
        self.assertIn("cad doctor", str(error))
        self.assertIsInstance(error.__cause__, concurrent.futures.process.BrokenProcessPool)
        self.assertTrue(all(pool.shut for pool in FakePool.instances))
        self.assertFalse(mesher.warm)
        self.assertIs(mesher.processes(), FakePool.instances[-1], "the next use builds a new pool")
        # Reported as each refused pool is, each time, by its cause; the receiver reads the word.
        from cad_server import analytics
        from cad_server._internal import engine_telemetry

        self.assertTrue(engine_telemetry.first_report(error))
        try:
            raise error
        except serve.KernelProcessesUnavailable as caught:
            sent = analytics.signature(caught, "tool", tool="cad_open")
        self.assertEqual(sent["cause"], "broken")
        self.assertTrue(analytics.valid_signature(sent))

    def test_a_pool_python_refuses_says_which_refusal(self):
        for refusal, cause in ((ImportError("DLL load failed while importing _multiprocessing"), "import"),
                               (OSError(24, "Too many open files"), "pool")):
            with self.subTest(cause=cause):
                def refused(*_args, refusal=refusal, **_kwargs):
                    raise refusal

                serve.concurrent.futures.ProcessPoolExecutor = refused
                with self.assertRaises(serve.KernelProcessesUnavailable) as raised:
                    serve.Mesher(mode="processes", workers=1).processes()
                self.assertEqual(raised.exception.cause, cause)
                self.assertIn(type(refusal).__name__, str(raised.exception))

    def test_on_windows_a_mesh_pool_holds_no_more_processes_than_python_allows(self):
        # Seen on Windows (0.11.21): every warm of a machine of 64 logical processors or more failed with no kernel
        # process (``pool``), as ProcessPoolExecutor refuses more than 61 there (a ValueError).
        limit = concurrent.futures.process._MAX_WINDOWS_WORKERS
        sizes = []
        serve.concurrent.futures.ProcessPoolExecutor = lambda workers, **kwargs: sizes.append(workers) or FakePool()
        with mock.patch.object(serve.os, "cpu_count", return_value=128):
            with mock.patch.object(serve.sys, "platform", "win32"):
                mesher, given = serve.Mesher(mode="processes"), serve.Mesher(mode="processes", workers=64)
            with mock.patch.object(serve.sys, "platform", "linux"):
                elsewhere = serve.Mesher(mode="processes")
        self.assertEqual((mesher.workers, given.workers, elsewhere.workers), (limit, limit, 128))
        mesher.processes()
        self.assertEqual(sizes, [limit])
        self.assertEqual(serve.WINDOWS_POOL, limit, "the standard library's own limit, which serve does not import")


class ReaderLanesTest(unittest.TestCase):
    """A board's part models come at once: small files are read beside the one reader, by helpers
    that go once no read is under way; a large file, or any under memory pressure, waits for it."""

    def setUp(self):
        FakePool.instances = []
        saved = {name: getattr(serve, name) for name in ("READERS", "HELPERS_LINGER")}
        self.addCleanup(lambda: [setattr(serve, name, value) for name, value in saved.items()])
        real = serve.concurrent.futures.ProcessPoolExecutor
        self.addCleanup(setattr, serve.concurrent.futures, "ProcessPoolExecutor", real)
        serve.concurrent.futures.ProcessPoolExecutor = FakePool
        serve.READERS, serve.HELPERS_LINGER = 4, 0.01
        server = self.server = serve.Server.__new__(serve.Server)
        server.foreign_lock = threading.Lock()
        server.reader = server.helpers = server.helpers_idle = None
        server.reading = {"reader": 0, "all": 0}
        server.pressure = serve.Pressure()
        server.pressure.simulate(False)
        server.stopping = threading.Event()

    def test_small_reads_at_once_go_beside_the_reader_and_its_helpers_go_once_none_is_under_way(self):
        server = self.server
        self.assertEqual(server._reading(40_000), "reader", "the reader, warm, takes a read when it is free")
        self.assertEqual([server._reading(40_000) for _ in range(3)], ["helpers"] * 3)
        self.assertEqual(server._reading(serve.HELPER_BYTES + 1), "reader", "a large file waits for the one reader")
        server.pressure.simulate(True)
        self.assertEqual(server._reading(40_000), "reader", "under memory pressure nothing is read beside it")
        helpers = server._helpers()
        for lane in ("reader", "helpers", "helpers", "helpers", "reader", "reader"):
            server._read_done(lane)
        self.assertEqual(server.reading, {"reader": 0, "all": 0})
        idle = server.helpers_idle  # None if its HELPERS_LINGER has run out already
        if idle is not None:
            idle.join()
        self.assertIsNone(server.helpers)
        self.assertTrue(helpers.shut, "the helpers went once no read was under way")

    def test_a_read_that_comes_before_the_helpers_go_keeps_them(self):
        serve.HELPERS_LINGER = 60.0  # the next read comes first, however slow the machine is to it
        server = self.server
        server.reading["reader"] = server.reading["all"] = 1
        self.assertEqual(server._reading(40_000), "helpers")
        helpers = server._helpers()
        server._read_done("helpers")
        server._read_done("reader")
        waiting = server.helpers_idle
        self.assertEqual(server._reading(40_000), "reader")
        waiting.join()  # cancelled by that read: at once
        self.assertIs(server.helpers, helpers)
        self.assertFalse(helpers.shut)


if __name__ == "__main__":
    unittest.main()
