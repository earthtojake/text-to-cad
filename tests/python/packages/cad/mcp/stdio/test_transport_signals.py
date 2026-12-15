"""``cad mcp``'s own process (``cad._mcp.stdio.transport``): it ends quietly on Ctrl+C, an interrupt landing as SIGTERM does,
through ``_Leaving``, never as a ``KeyboardInterrupt`` traceback in the host's terminal; signals while it leaves never
cut its app's close short; its arguments are those of releases before; and what the app declared at initialize, and
the tools it was offered, go to the app's log."""

from __future__ import annotations

import contextlib
import io
import signal
import sys
import threading
import unittest
from unittest import mock

from cad._mcp.stdio import transport as serve


class Stubbed:
    """``serve.serve`` with every collaborator a stand-in: no base made, no router made, no host read."""

    def stubbed(self, app):
        from cad._update import launch

        patches = [mock.patch.object(launch, "APP", False), mock.patch.object(serve, "start_base"), mock.patch.object(serve, "App", return_value=app),
                   mock.patch("cad._mcp.core.Core"),
                   mock.patch.object(serve, "claim_stdin", return_value=io.BytesIO(b"")),
                   mock.patch.object(serve, "claim_stdout", return_value=io.BytesIO()),
                   mock.patch.object(serve, "launcher", return_value=None)]
        connection = mock.patch.object(serve, "Connection")
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        found = connection.start()
        self.addCleanup(connection.stop)
        return found


class InterruptTest(Stubbed, unittest.TestCase):
    """SIGINT during ``serve`` raises ``SystemExit`` with the signal's code (128 + 2), exactly as SIGTERM does
    (128 + 15) -- never a ``KeyboardInterrupt`` traceback."""

    def setUp(self) -> None:
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            if hasattr(signal, name):
                number = getattr(signal, name)
                self.addCleanup(signal.signal, number, signal.getsignal(number))

    def _serve_with(self, number, interrupt_in):
        """``serve`` run, the signal ``number`` delivered in ``serve`` or ``close`` by invoking the handler ``serve``
        installed (``os.kill`` would kill this interpreter on Windows, where SIGINT is not delivered through Python's
        signal machinery and SIGTERM ends the process outright; ``_Leaving`` ignores the frame). The ``SystemExit``
        ``serve`` raises."""
        app = mock.Mock()
        connection = self.stubbed(app)

        def interrupt():
            signal.getsignal(number)(number, None)

        if interrupt_in == "serve":
            connection.return_value.serve.side_effect = interrupt
        else:
            app.close.side_effect = interrupt
        try:
            with self.assertRaises(SystemExit) as caught:
                serve.serve()
        except KeyboardInterrupt:
            # unittest re-raises KeyboardInterrupt instead of recording it, which would end this file's whole run.
            self.fail("SIGINT raised KeyboardInterrupt instead of leaving through _Leaving")
        return caught.exception

    def test_sigint_during_serve_leaves_like_sigterm(self) -> None:
        self.assertEqual(self._serve_with(signal.SIGINT, "serve").code, 128 + signal.SIGINT)

    def test_sigint_during_close_leaves_without_a_traceback(self) -> None:
        self.assertEqual(self._serve_with(signal.SIGINT, "close").code, 128 + signal.SIGINT)

    def test_sigterm_during_serve_still_leaves_with_its_own_code(self) -> None:
        self.assertEqual(self._serve_with(signal.SIGTERM, "serve").code, 128 + signal.SIGTERM)


class SignalsWhileLeavingTest(Stubbed, unittest.TestCase):
    """A host's stop often sends more than one signal (a stop of the process group reaches ``cad mcp`` directly and
    again through the ``uvx`` it runs under; SIGINT then SIGTERM). Signals that come while it leaves never cut its
    app's close short, and never raise inside ``threading``'s waits, where a ``SystemExit`` raised as a lock is
    re-acquired turns into ``RuntimeError: release unlocked lock``."""

    def setUp(self) -> None:
        self.numbers = [getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, name)]
        for number in self.numbers:
            self.addCleanup(signal.signal, number, signal.getsignal(number))

    def _serve(self, first_signal):
        """``serve`` whose app's close takes until more signals have come, raised on a thread of their own as a
        signal the system hands to any thread but the main one is, while the main thread waits in the close: Python
        runs their handler on the main thread as that wait returns. ``first_signal``: the signal that ends the
        serving, or None for the input's end. The ``SystemExit`` ``serve`` raises, and whether the close ended."""
        ended = []

        def close():
            waiting, answered = threading.Event(), threading.Event()

            def host():
                waiting.wait()
                for number in self.numbers * 3:  # more than one, several of each
                    signal.raise_signal(number)
                answered.set()

            raising = threading.Thread(target=host, daemon=True)
            raising.start()
            waiting.set()
            answered.wait()
            raising.join()
            ended.append(True)

        app = mock.Mock()
        app.close.side_effect = close
        connection = self.stubbed(app)

        def stop():
            if first_signal is not None:
                signal.raise_signal(first_signal)

        connection.return_value.serve.side_effect = stop
        with self.assertRaises(SystemExit) as caught:
            serve.serve()
        return caught.exception, ended

    def test_signals_after_the_first_leave_the_app_closed_and_the_first_signals_exit(self) -> None:
        error, ended = self._serve(signal.SIGTERM)
        self.assertEqual(ended, [True])
        self.assertEqual(error.code, 128 + signal.SIGTERM)

    def test_signals_after_the_input_ended_leave_the_app_closed_and_exit_as_the_first(self) -> None:
        error, ended = self._serve(None)
        self.assertEqual(ended, [True])
        self.assertIn(error.code, [128 + number for number in self.numbers])


class CallsInFlightTest(Stubbed, unittest.TestCase):
    """However ``serve`` ends, the input's end or a signal, the session's calls still in flight are stopped
    (``Core.close``: a verb tool's command ended, nobody being left to read its answer) before its app closes."""

    def setUp(self) -> None:
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            if hasattr(signal, name):
                number = getattr(signal, name)
                self.addCleanup(signal.signal, number, signal.getsignal(number))

    def test_leaving_stops_the_calls_in_flight_then_closes_the_app(self) -> None:
        from cad._mcp import core

        for first_signal in (None, signal.SIGTERM):
            with self.subTest(signal=first_signal):
                order: list[str] = []
                app = mock.Mock()
                app.close.side_effect = lambda: order.append("app")
                connection = self.stubbed(app)
                core.Core.return_value.close.side_effect = lambda: order.append("calls")
                if first_signal is not None:
                    connection.return_value.serve.side_effect = lambda: signal.getsignal(first_signal)(first_signal, None)
                with contextlib.suppress(SystemExit):
                    serve.serve()
                self.assertEqual(order, ["calls", "app"])

    def test_leaving_stops_the_making_of_the_base_last(self) -> None:
        # The base made as it started, by a uv of this process's (``start_base``): however it leaves, that uv is
        # stopped (``base.halt``), never left writing the base with nobody to finish it, after its app has closed.
        for first_signal in (None, signal.SIGTERM):
            with self.subTest(signal=first_signal):
                order: list[str] = []
                app = mock.Mock()
                app.close.side_effect = lambda: order.append("app")
                connection = self.stubbed(app)
                if first_signal is not None:
                    connection.return_value.serve.side_effect = lambda: signal.getsignal(first_signal)(first_signal, None)
                with mock.patch("cad._envs.base.halt", side_effect=lambda: order.append("halt")), \
                        contextlib.suppress(SystemExit):
                    serve.serve()
                self.assertEqual(order, ["app", "halt"])

    def test_the_connection_reads_a_batch_when_the_core_says_its_session_takes_one(self) -> None:
        from cad._mcp import core

        connection = self.stubbed(mock.Mock())
        serve.serve()
        self.assertIs(connection.call_args.kwargs["batches"], core.Core.return_value.batches)


class ArgumentsTest(unittest.TestCase):
    def test_an_old_startup_timeout_is_taken_and_ignored_and_nothing_else_is(self) -> None:
        with mock.patch.object(serve, "serve", return_value=0) as served:
            for args in ([], ["--startup-timeout", "300"], ["--startup-timeout=12.5"]):
                with self.subTest(args=args):
                    self.assertEqual(serve.main(args), 0)
        self.assertEqual(served.call_count, 3)
        for args in (["--startup-timeout"], ["--channel", "codex"], ["--other"]):
            with self.subTest(args=args), mock.patch.object(sys, "stderr", io.StringIO()) as err, \
                    mock.patch.object(serve, "serve", side_effect=AssertionError("never serves")):
                self.assertEqual(serve.main(args), 2)
            self.assertIn("unrecognized arguments", err.getvalue())

    def test_the_earlier_command_is_the_same_entry_point(self) -> None:
        from cad._mcp.stdio import transport as shim

        self.assertIs(shim.main, serve.main)


class DeclaredLogTest(unittest.TestCase):
    def test_what_the_app_declared_and_what_it_was_offered_go_to_the_app_s_log(self) -> None:
        # The line to read where an app shows no views: what it said at initialize, and the tools it was offered.
        core = mock.Mock()
        core.handle.side_effect = lambda message: [{"jsonrpc": "2.0", "id": message["id"], "result": (
            {"protocolVersion": "2025-06-18"} if message["method"] == "initialize" else {"tools": []})}]
        transport = serve.Transport(core, lambda: {"host": "gemini", "renders": None})
        ui = {"io.modelcontextprotocol/ui": {"mimeTypes": ["text/html;profile=mcp-app"]}}
        with self.assertLogs("cad._mcp.stdio", "INFO") as logged:
            transport.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "clientInfo": {"name": "some-app", "version": "1.2"}, "capabilities": {"extensions": ui}}})
            transport.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(logged.output, [
            'INFO:cad._mcp.stdio:some-app 1.2 declares io.modelcontextprotocol/ui {"mimeTypes": ["text/html;profile=mcp-app"]}; '
            "launched by gemini",
            "INFO:cad._mcp.stdio:this app is offered no tools"])
        initialize = core.handle.call_args_list[0].args[0]
        told = initialize["params"]["_meta"]["dev.texttocad/transport"]
        self.assertEqual(told["launcher"], {"host": "gemini", "renders": None})


if __name__ == "__main__":
    unittest.main()
