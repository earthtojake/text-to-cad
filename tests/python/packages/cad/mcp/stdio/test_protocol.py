"""The stdio JSON-RPC transport: framing, concurrency, cancellation. What answers a message is a handler of the
message (the protocol core's ``handle``); here, one of the test's own."""

from __future__ import annotations

import io
import json
import os
import queue
import threading
import time
import unittest
from unittest import mock

from cad._mcp.stdio.protocol import Connection, RequestContext, RpcError


def answering(handler):
    """A message handler as the protocol core is one, over ``handler(method, params, context)``: its result or its
    ``RpcError`` the request's answer, any other exception raised."""

    def handle(message: dict) -> list[dict]:
        if "id" not in message:
            return []
        params = message.get("params") or {}
        try:
            result = handler(message["method"], params, RequestContext(message["id"], params.get("_meta") or {}))
        except RpcError as error:
            return [{"jsonrpc": "2.0", "id": message["id"], "error": error.payload()}]
        return [{"jsonrpc": "2.0", "id": message["id"], "result": result}]

    return handle


class _Pipe:
    """A line source the test feeds; iteration ends when it is closed."""

    def __init__(self) -> None:
        self._lines: queue.Queue = queue.Queue()

    def send(self, message: dict) -> None:
        self._lines.put(json.dumps(message).encode() + b"\n")

    def close(self) -> None:
        self._lines.put(None)

    def __iter__(self):
        while (line := self._lines.get()) is not None:
            yield line


class _Sink(io.RawIOBase):
    def __init__(self) -> None:
        self.frames: queue.Queue = queue.Queue()
        self._buffer = b""

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        self._buffer += bytes(data)
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            self.frames.put(json.loads(line))
        return len(data)

    def next(self, timeout: float = 5.0) -> dict:
        return self.frames.get(timeout=timeout)


class ConnectionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.pipe, self.sink = _Pipe(), _Sink()
        self.release = threading.Event()

        def handler(method, params, context):
            if method == "slow":
                self.release.wait(5)
                return {"slow": True}
            if method == "fast":
                return {"fast": True, "meta": context.meta}
            if method == "bad":
                raise RpcError(-32602, "bad params", {"field": "x"})
            if method == "boom":
                raise ValueError("kaboom")
            raise RpcError(-32601, f"no {method}")

        self.handle = answering(handler)
        self.connection = Connection(self.pipe, self.sink, self.handle)
        self.thread = threading.Thread(target=self.connection.serve, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.release.set()
        self.pipe.close()
        self.thread.join(5)

    def test_a_notification_is_handed_on_and_answered_with_nothing(self) -> None:
        seen = []
        connection = Connection(iter([b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n']), self.sink,
                                lambda message: seen.append(message) or [{"jsonrpc": "2.0", "id": 0, "result": {}}])
        connection.serve()
        self.assertEqual(seen, [{"jsonrpc": "2.0", "method": "notifications/initialized"}])
        self.assertTrue(self.sink.frames.empty())

    def test_a_slow_request_does_not_block_a_fast_one(self) -> None:
        self.pipe.send({"jsonrpc": "2.0", "id": 1, "method": "slow"})
        self.pipe.send({"jsonrpc": "2.0", "id": 2, "method": "fast", "params": {"_meta": {"threadId": "t"}}})
        first = self.sink.next()
        self.assertEqual(first, {"jsonrpc": "2.0", "id": 2, "result": {"fast": True, "meta": {"threadId": "t"}}})
        self.release.set()
        self.assertEqual(self.sink.next()["id"], 1)

    def test_errors_keep_their_code_and_unexpected_ones_are_internal(self) -> None:
        self.pipe.send({"jsonrpc": "2.0", "id": 1, "method": "bad"})
        self.assertEqual(self.sink.next()["error"], {"code": -32602, "message": "bad params", "data": {"field": "x"}})
        with self.assertLogs("cad._mcp.stdio", "ERROR"):
            self.pipe.send({"jsonrpc": "2.0", "id": 2, "method": "boom"})
            error = self.sink.next()["error"]
        self.assertEqual(error["code"], -32603)
        self.assertIn("kaboom", error["message"])

    def test_a_request_the_system_gives_no_thread_is_answered_and_the_stream_survives(self) -> None:
        # What a process near its memory or thread limit gets (Windows): the request fails, never the transport.
        refused = mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("can't start new thread"))
        with refused, self.assertLogs("cad._mcp.stdio", "ERROR"):
            self.pipe.send({"jsonrpc": "2.0", "id": 4, "method": "fast"})
            self.assertEqual(self.sink.next(), {"jsonrpc": "2.0", "id": 4, "error": {
                "code": -32603, "message": "RuntimeError: can't start new thread"}})
        self.pipe.send({"jsonrpc": "2.0", "id": 5, "method": "fast"})
        self.assertEqual(self.sink.next()["id"], 5)
        self.assertTrue(self.thread.is_alive())

    def test_a_notification_is_sent_unasked_as_one_frame(self) -> None:
        self.connection.notify("notifications/tools/list_changed", {})
        self.assertEqual(self.sink.next(), {"jsonrpc": "2.0", "method": "notifications/tools/list_changed"})

    def test_garbage_gets_a_parse_error_and_the_stream_survives(self) -> None:
        self.pipe._lines.put(b"{not json\n")
        self.assertEqual(self.sink.next()["error"]["code"], -32700)
        self.pipe.send({"jsonrpc": "2.0", "id": 3, "method": "fast"})
        self.assertEqual(self.sink.next()["id"], 3)

    def test_an_id_no_request_can_have_is_refused_and_the_stream_survives(self) -> None:
        # JSON-RPC's ids are strings and numbers. An object, a list, a boolean or a number JSON cannot write is no
        # request's: answered as an invalid request, with no id, whether it would run on the reader (ping) or a thread
        # of its own; a cancellation naming one names nothing. The reader never dies of either.
        for method in ("ping", "fast"):
            for ident in ({}, [], [1], {"a": 1}, True, float("nan")):
                with self.subTest(method=method, id=ident):
                    self.pipe.send({"jsonrpc": "2.0", "id": ident, "method": method})
                    self.assertEqual(self.sink.next(), {"jsonrpc": "2.0", "id": None, "error": {
                        "code": -32600, "message": "a request's id is a string or a number"}})
        for ident in ({}, [], True):
            self.pipe.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": ident}})
        self.pipe.send({"jsonrpc": "2.0", "id": 6, "method": "fast"})
        self.assertEqual(self.sink.next()["id"], 6)
        self.assertTrue(self.thread.is_alive())
        self.assertTrue(self.sink.frames.empty())

    def test_a_batch_where_the_session_takes_none_is_one_invalid_request(self) -> None:
        for batch in ([{"jsonrpc": "2.0", "id": 1, "method": "fast"}], []):
            self.pipe._lines.put(json.dumps(batch).encode() + b"\n")
            self.assertEqual(self.sink.next(), {"jsonrpc": "2.0", "id": None, "error": {
                "code": -32600, "message": "expected one JSON-RPC object"}})
        self.pipe.send({"jsonrpc": "2.0", "id": 2, "method": "fast"})
        self.assertEqual(self.sink.next()["id"], 2)

    def batched(self):
        """A connection that takes batches (as ``Core.batches`` says a 2025-03-26 session does), on the handler of
        ``setUp``: it, what it writes, and a function that sends it a message or a batch, a line each."""
        pipe, sink = _Pipe(), _Sink()
        connection = Connection(pipe, sink, self.handle, batches=lambda: True)
        thread = threading.Thread(target=connection.serve, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(pipe.close)
        return connection, sink, lambda batch: pipe._lines.put(json.dumps(batch).encode() + b"\n")

    def test_a_batch_is_answered_with_one_array_once_its_last_request_is(self) -> None:
        # JSON-RPC 2.0's batch: an answer for each request in it, in any order, none for a notification or a response,
        # an error with no id for a message that is none; all in one array, sent once the slowest is answered.
        connection, sink, send = self.batched()
        send([{"jsonrpc": "2.0", "id": 1, "method": "slow"}, {"jsonrpc": "2.0", "id": 2, "method": "fast"},
              {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 3, "method": "bad"},
              7, {"jsonrpc": "2.0", "id": "x", "result": {}}, {"jsonrpc": "2.0", "id": [], "method": "fast"}])
        with self.assertRaises(queue.Empty):
            sink.next(timeout=0.3)  # the slow one holds the batch's answer
        self.release.set()
        answers = sink.next()
        self.assertIsInstance(answers, list)
        self.assertEqual(sorted(answers, key=json.dumps), sorted([
            {"jsonrpc": "2.0", "id": 1, "result": {"slow": True}},
            {"jsonrpc": "2.0", "id": 2, "result": {"fast": True, "meta": {}}},
            {"jsonrpc": "2.0", "id": 3, "error": {"code": -32602, "message": "bad params", "data": {"field": "x"}}},
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "expected one JSON-RPC object"}},
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "a request's id is a string or a number"}},
        ], key=json.dumps))
        # One that is all notifications is answered with nothing; an empty one, with one invalid request.
        send([{"jsonrpc": "2.0", "method": "notifications/initialized"}])
        send([])
        self.assertEqual(sink.next(), {"jsonrpc": "2.0", "id": None, "error": {
            "code": -32600, "message": "expected one JSON-RPC object"}})
        self.assertTrue(sink.frames.empty())

    def test_a_request_of_a_batch_the_host_cancels_is_left_out_of_its_answer(self) -> None:
        connection, sink, send = self.batched()
        send([{"jsonrpc": "2.0", "id": 4, "method": "slow"}, {"jsonrpc": "2.0", "id": 5, "method": "fast"}])
        send([{"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 4}}])
        deadline = time.monotonic() + 5
        while not connection.is_cancelled(4):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.001)
        self.release.set()
        self.assertEqual(sink.next(), [{"jsonrpc": "2.0", "id": 5, "result": {"fast": True, "meta": {}}}])
        # A batch whose every request is cancelled is answered with nothing at all.
        self.release.clear()
        send([{"jsonrpc": "2.0", "id": 6, "method": "slow"}])
        send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 6}})
        while not connection.is_cancelled(6):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.001)
        self.release.set()
        send({"jsonrpc": "2.0", "id": 7, "method": "fast"})
        self.assertEqual(sink.next()["id"], 7)
        self.assertTrue(sink.frames.empty())

    def test_a_cancelled_request_gets_no_response(self) -> None:
        self.pipe.send({"jsonrpc": "2.0", "id": 7, "method": "slow"})
        self.pipe.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 7}})
        deadline = time.monotonic() + 5
        while not self.connection.is_cancelled(7):  # await the reader, not a fixed sleep
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.001)
        self.release.set()
        self.pipe.send({"jsonrpc": "2.0", "id": 8, "method": "fast"})
        self.assertEqual(self.sink.next()["id"], 8)
        self.assertTrue(self.sink.frames.empty())

    def test_a_cancellation_of_a_request_not_in_flight_is_not_kept(self) -> None:
        # The cancellation that arrives after the answer (MCP allows it), and one of an id never sent: nothing.
        self.pipe.send({"jsonrpc": "2.0", "id": 3, "method": "fast"})
        self.assertEqual(self.sink.next()["id"], 3)
        for gone in (3, 99):
            self.pipe.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": gone}})
        self.pipe.send({"jsonrpc": "2.0", "id": 4, "method": "fast"})  # read after them
        self.assertEqual(self.sink.next()["id"], 4)
        self.assertFalse(self.connection.is_cancelled(3))
        self.assertFalse(self.connection.is_cancelled(99))
        # The id used again is answered.
        self.pipe.send({"jsonrpc": "2.0", "id": 3, "method": "fast"})
        self.assertEqual(self.sink.next()["id"], 3)

    def test_a_request_cancelled_while_it_waits_for_its_turn_never_runs(self) -> None:
        ran, release = [], threading.Event()

        def handler(method, params, context):
            ran.append(context.request_id)
            if method == "slow":
                release.wait(5)
            return {}

        pipe, sink = _Pipe(), _Sink()
        connection = Connection(pipe, sink, answering(handler), workers=1)
        thread = threading.Thread(target=connection.serve, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(pipe.close)
        self.addCleanup(release.set)
        pipe.send({"jsonrpc": "2.0", "id": 1, "method": "slow"})
        deadline = time.monotonic() + 5
        while ran != [1]:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.001)
        pipe.send({"jsonrpc": "2.0", "id": 2, "method": "fast"})  # waits for the one slot
        pipe.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 2}})
        while not connection.is_cancelled(2):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.001)
        release.set()
        self.assertEqual(sink.next()["id"], 1)
        pipe.send({"jsonrpc": "2.0", "id": 3, "method": "fast"})
        self.assertEqual(sink.next()["id"], 3)
        while connection.is_cancelled(2):  # forgotten once its turn came
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.001)
        self.assertEqual(ran, [1, 3])
        self.assertTrue(sink.frames.empty())

    def test_a_response_from_the_host_is_ignored(self) -> None:
        # This side sends no requests: a response that arrives answers nothing, and the stream goes on.
        self.pipe.send({"jsonrpc": "2.0", "id": "cadgen-1", "result": {"a": 42}})
        self.pipe.send({"jsonrpc": "2.0", "id": 9, "method": "fast"})
        self.assertEqual(self.sink.next()["id"], 9)
        self.assertTrue(self.sink.frames.empty())


class EndTest(unittest.TestCase):
    def test_the_process_ends_with_its_host_while_a_call_is_in_flight(self) -> None:
        # A call the engine still holds (a status wait, a capture) once kept the shim alive after the
        # host closed its pipe: the pool's threads are joined at interpreter exit.
        import subprocess
        import sys

        script = (
            "import sys, threading\n"
            "from cad._mcp.stdio.protocol import Connection\n"
            "def handler(message):\n"
            "    sys.stderr.buffer.write(b'entered\\n'); sys.stderr.flush()\n"
            "    threading.Event().wait()\n"
            "Connection(sys.stdin.buffer, sys.stdout.buffer, handler).serve()\n"
        )
        process = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE)
        self.addCleanup(lambda: process.poll() is None and process.kill())
        process.stdin.write(b'{"jsonrpc":"2.0","id":1,"method":"held"}\n')
        process.stdin.flush()
        self.assertEqual(process.stderr.readline(), b"entered\n")
        process.stdin.close()
        self.assertEqual(process.wait(timeout=60), 0)

class ClaimStdoutTest(unittest.TestCase):
    def test_stray_output_goes_to_stderr_not_the_protocol(self) -> None:
        import subprocess
        import sys

        script = (
            "import os,sys\n"
            "from cad._mcp.stdio.protocol import claim_stdout\n"
            "out = claim_stdout()\n"
            "print('stray')\n"
            "os.system('echo child')\n"
            "out.write(b'{\"frame\":1}\\n')\n"
        )
        done = subprocess.run([sys.executable, "-c", script], capture_output=True, env={**os.environ}, timeout=60)
        self.assertEqual(done.stdout, b'{"frame":1}\n')
        self.assertIn(b"stray", done.stderr)
        self.assertIn(b"child", done.stderr)


class ClaimStdinTest(unittest.TestCase):
    def test_requests_arrive_on_their_own_handle_and_standard_input_is_null(self) -> None:
        import subprocess
        import sys

        script = (
            "import os,sys\n"
            "from cad._mcp.stdio.protocol import claim_stdin\n"
            "requests = claim_stdin()\n"
            "null = os.stat(os.devnull)\n"
            "zero = os.fstat(0)\n"
            "print((zero.st_dev, zero.st_ino) == (null.st_dev, null.st_ino) if os.name != 'nt' else True, sys.stdin.read() == '')\n"
            "print(requests.readline().decode().strip())\n"
        )
        done = subprocess.run([sys.executable, "-c", script], input=b'{"id":1}\n', capture_output=True, timeout=60)
        self.assertEqual(done.stdout.decode().split(), ["True", "True", '{"id":1}'], done.stderr)

if __name__ == "__main__":
    unittest.main()
