"""The engine's door (``cad._engine.door``): a hello's and a greeting's framing and protocol number, a
connection over a pair of named pipes, the owner and type check on a pair, and the sweep of a killed
client's pair."""

from __future__ import annotations

import os
import secrets
import selectors
import shutil
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock


@unittest.skipIf(os.name == "nt", "the door is POSIX's: Windows keeps its loopback port")
class DoorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="door-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.clients = self.folder / "clients"
        self.clients.mkdir(mode=0o700)

    def open_door(self, serve) -> Path:
        from cad._engine import door

        path = self.folder / "x.door"
        opened = door.Door(path, lambda ident, protocol: door.answer(self.clients, ident, serve, protocol))
        self.addCleanup(opened.close)
        return path

    def test_a_hello_is_one_short_line_naming_an_id_and_its_protocol_and_0_8_s_bare_id_is_none(self) -> None:
        from cad._engine import door

        ident = "0123456789abcdef" * 2
        line = door.hello(ident)
        self.assertEqual(line, ident.encode() + b" 1\n")
        self.assertEqual(door.DOOR_PROTOCOL, 1)
        self.assertLess(len(line), 512, "below PIPE_BUF: hellos written at once never interleave")
        for said, protocol in ((line, 1), (ident.encode() + b" 7 later fields\n", 7)):
            self.assertEqual(door.hello_id(said.rstrip(b"\n")), ident)
            self.assertEqual(door.hello_protocol(said.rstrip(b"\n")), protocol)
        for other in (b"", ident.encode(), ident.encode() + b" 0", ident[:-1].encode(), ident.upper().encode(),
                      ident.encode() + b"0", b"../" + ident[3:].encode(), ident.encode()[:-1] + b"\x00",
                      ident.encode() + b" ", ident.encode() + b" one", ident.encode() + b" -1",
                      ident.encode() + b"  1"):
            self.assertIsNone(door.hello_id(other), other)
            self.assertIsNone(door.hello_protocol(other), other)

    def test_a_greeting_names_the_protocol_the_connection_speaks_and_0_8_s_bare_ok_is_none(self) -> None:
        from cad._engine import door

        self.assertEqual(door.greeting(1), b"ok 1\n")
        self.assertEqual(door.greeting(), b"ok 1\n")
        for line, protocol in ((b"ok 1\n", 1), (b"ok 1", 1), (b"ok 2 later fields\n", 2)):
            self.assertEqual(door.greeted(line), protocol, line)
        for other in (b"", b"\n", b"ok\n", b"ok", b"ok 0\n", b"ok \n", b"ok one\n", b"no 1\n", b"okay\n",
                      b"ok\n\n"):
            self.assertIsNone(door.greeted(other), other)
        # The server's release, an addition to protocol 1: every client since 0.10.0 reads this very rule
        # (``greeted``), skipping it, and this release's reads it (``released``); the servers of 0.11.11 and earlier
        # greet without.
        said = door.greeting(1, "0.11.12")
        self.assertEqual((said, door.greeted(said), door.released(said)), (b"ok 1 0.11.12\n", 1, "0.11.12"))
        for line in (b"ok 1\n", b"ok 1 \n", b"ok 1 two words\n", b"ok\n", b"no 1 0.11.12\n"):
            self.assertIsNone(door.released(line), line)

    def test_the_daemon_greets_each_hello_in_the_protocol_it_spoke(self) -> None:
        from cad._engine import door

        path = self.open_door(lambda reader, writer: reader.readline())
        for protocol, greeting in ((1, b"ok 1\n"), (9, b"ok 1\n")):
            ident = secrets.token_hex(16)
            up, down = door.pair(self.clients, ident)
            os.mkfifo(up, 0o600)
            os.mkfifo(down, 0o600)
            hold = os.open(down, os.O_RDWR)
            self.addCleanup(os.close, hold)
            self.addCleanup(os.close, os.open(up, os.O_RDWR))
            knock = os.open(path, os.O_WRONLY)
            self.addCleanup(os.close, knock)
            os.write(knock, door.hello(ident, protocol))
            with selectors.DefaultSelector() as selector:
                selector.register(hold, selectors.EVENT_READ)
                self.assertTrue(selector.select(10), "the pair was greeted")
                self.assertEqual(os.read(hold, 64), greeting, f"a protocol {protocol} hello")

    def test_a_client_refuses_a_greeting_it_does_not_speak_0_8_s_bare_ok_among_them(self) -> None:
        from cad._engine import door

        for greeting, protocol in ((b"ok 1\n", 1), (b"ok\n", None), (b"ok 2\n", None), (b"no\n", None)):
            def answer(ident: str, _protocol: int, greeting: bytes = greeting) -> None:
                up, down = door.pair(self.clients, ident)
                writer = os.open(down, os.O_WRONLY | os.O_NONBLOCK)
                reader = os.open(up, os.O_RDONLY | os.O_NONBLOCK)
                os.write(writer, greeting)  # an engine that greets so, and goes: the client holds its pair
                os.close(writer)
                os.close(reader)

            path = self.folder / "other.door"
            opened = door.Door(path, answer)
            self.addCleanup(opened.close)
            connection = door.dial(path, timeout=5)
            if protocol is None:
                self.assertIsNone(connection, greeting)
            else:
                self.assertIsNotNone(connection, greeting)
                self.assertEqual(connection.protocol, protocol)
                connection.close()
            opened.close()

    def test_a_request_and_its_answers_cross_the_pair_and_either_side_leaving_is_the_other_s_end(self) -> None:
        from cad._engine import door

        served = threading.Event()
        seen: list[bytes] = []

        def serve(reader, writer) -> None:
            seen.append(reader.readline())
            writer.write(b"one\ntwo\n")
            writer.flush()
            seen.append(reader.read())  # the client gone: end of file
            served.set()

        path = self.open_door(serve)
        connection = door.dial(path)
        self.assertIsNotNone(connection)
        with connection:
            connection.writer.write(b'{"op": "status"}\n')
            connection.writer.flush()
            self.assertEqual([connection.reader.readline(), connection.reader.readline()], [b"one\n", b"two\n"])
        self.assertTrue(served.wait(10))
        self.assertEqual(seen, [b'{"op": "status"}\n', b""])
        self.assertEqual(list(self.clients.iterdir()), [], "the pair's names went once it was connected")

        def leaves(reader, writer) -> None:
            reader.readline()  # and goes, without a word

        path = self.open_door(leaves)  # the same path: the first door is replaced, as a restart's is
        with door.dial(path) as connection:
            connection.writer.write(b"{}\n")
            connection.writer.flush()
            self.assertEqual(connection.reader.read(), b"", "the daemon's side gone: end of file")

    def test_a_door_nobody_reads_answers_nothing_at_once(self) -> None:
        from cad._engine import door

        path = self.folder / "dead.door"
        os.mkfifo(path, 0o600)
        started = time.monotonic()
        self.assertFalse(door.answering(path))
        self.assertIsNone(door.dial(path))
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(list(self.clients.iterdir()), [])
        self.assertFalse(door.answering(self.folder / "missing.door"))

    def test_a_daemon_that_dies_after_reading_the_hello_ends_the_client_s_wait(self) -> None:
        from cad._engine import door

        path = self.folder / "dying.door"
        os.mkfifo(path, 0o600)
        reading = os.open(path, os.O_RDONLY | os.O_NONBLOCK)  # the daemon: it reads one hello, and dies

        def die() -> None:
            while True:
                try:
                    if os.read(reading, 64):
                        break
                except BlockingIOError:
                    time.sleep(0.01)
            os.close(reading)

        dying = threading.Thread(target=die, daemon=True)
        dying.start()
        started = time.monotonic()
        self.assertIsNone(door.dial(path, timeout=60))
        self.assertLess(time.monotonic() - started, 30, "not the whole greeting wait: nobody reads the door")
        dying.join(5)
        self.assertEqual(list(self.clients.iterdir()), [])

    def test_a_client_says_its_own_hello_at_any_door_never_0_8_s_bare_one(self) -> None:
        from cad._engine import client, door
        from cad._state import places

        heard: list[int] = []

        def engine(ident: str, protocol: int) -> None:
            heard.append(protocol)
            door.answer(self.clients, ident, lambda reader, writer: reader.readline(), protocol)

        for name in ("0123456789ab", places.NAME):  # 0.8's doors were named for their installation
            opened = door.Door(self.folder / f"{name}.door", engine)
            self.addCleanup(opened.close)
            connection = client._connect(opened.path)
            self.assertIsNotNone(connection, name)
            self.assertEqual(connection.protocol, door.DOOR_PROTOCOL, name)
            connection.close()
            opened.close()
        self.assertEqual(heard, [door.DOOR_PROTOCOL] * 2)

    def test_a_clients_folder_opened_to_others_is_closed_again_and_connects(self) -> None:
        from cad._engine import door

        def serve(reader, writer) -> None:
            reader.readline()
            writer.write(b"ok\n")
            writer.flush()

        path = self.open_door(serve)
        os.chmod(self.clients, 0o755)
        connection = door.dial(path)
        self.assertIsNotNone(connection, "a folder of this user's, in the engine's own: closed, not a dead end")
        with connection:
            connection.writer.write(b"{}\n")
            connection.writer.flush()
            self.assertEqual(connection.reader.readline(), b"ok\n")
        self.assertEqual(self.clients.stat().st_mode & 0o777, 0o700)

    def test_a_pair_that_is_not_this_user_s_fifo_is_refused_and_never_served(self) -> None:
        from cad._engine import door

        served: list[int] = []
        ident = "ab" * 16
        up, down = door.pair(self.clients, ident)
        target = self.folder / "elsewhere"
        os.mkfifo(target, 0o600)
        held = os.open(target, os.O_RDWR)  # a reader there: a followed link would open
        self.addCleanup(os.close, held)

        def pair(make_down) -> None:
            for path in (up, down):
                path.unlink(missing_ok=True)
            os.mkfifo(up, 0o600)
            make_down()

        real = os.fstat

        def foreign(fd):
            found = real(fd)
            return os.stat_result((found.st_mode, found.st_ino, found.st_dev, found.st_nlink, os.getuid() + 1,
                                   found.st_gid, found.st_size, 0, 0, 0))

        def other_users() -> None:
            os.mkfifo(down, 0o600)
            self.addCleanup(os.close, os.open(down, os.O_RDWR))  # a client's reader: the open succeeds

        for make_down, as_another in ((lambda: down.write_bytes(b""), False),  # a plain file
                                      (lambda: down.symlink_to(target), False),  # a link, never followed
                                      (other_users, True)):  # a pipe of another user's
            pair(make_down)
            with mock.patch.object(door.os, "fstat", side_effect=foreign) if as_another else mock.MagicMock():
                door.answer(self.clients, ident, lambda reader, writer: served.append(1))
            self.assertEqual(served, [])
            self.assertFalse(up.exists() or down.is_symlink() or down.exists(), "the refused pair's names went")
        os.set_blocking(held, False)
        with self.assertRaises(BlockingIOError, msg="nothing was written through the link"):
            os.read(held, 16)


    def test_a_pair_named_twice_is_answered_once(self) -> None:
        from cad._engine import door

        release = threading.Event()
        answered: list[int] = []

        def serve(reader, writer) -> None:
            answered.append(1)
            release.wait(10)

        path = self.open_door(serve)
        self.addCleanup(release.set)
        ident = "d" * 32
        up, down = door.pair(self.clients, ident)
        os.mkfifo(up, 0o600)
        os.mkfifo(down, 0o600)
        hold = os.open(down, os.O_RDWR)
        self.addCleanup(os.close, hold)
        self.addCleanup(os.close, os.open(up, os.O_RDWR))
        knock = os.open(path, os.O_WRONLY)
        self.addCleanup(os.close, knock)
        os.write(knock, door.hello(ident) * 2)  # one write: the reader takes both lines in one read
        greeting = b""
        with selectors.DefaultSelector() as selector:
            selector.register(hold, selectors.EVENT_READ)
            self.assertTrue(selector.select(10), "the pair was greeted")
            greeting += os.read(hold, 64)
            if selector.select(0.5):  # a second answer, were there one, greets well within this
                greeting += os.read(hold, 64)
        self.assertEqual(greeting, door.greeting(), "one greeting: the second hello was not answered")
        self.assertEqual(answered, [1])

    def test_the_sweep_takes_a_killed_client_s_old_pair_without_opening_it(self) -> None:
        from cad._engine import door

        old, young, held = "a" * 32, "b" * 32, "c" * 32
        for ident in (old, young, held):
            for path in door.pair(self.clients, ident):
                os.mkfifo(path, 0o600)
        (self.clients / "notes.txt").write_text("not a pair", encoding="utf-8")
        past = time.time() - door.STALE_SECONDS - 1
        for ident in (old, held):
            for path in door.pair(self.clients, ident):
                os.utime(path, (past, past))
        with mock.patch.object(door.os, "open", side_effect=AssertionError("a pair was opened")):
            removed = door.sweep(self.clients, {held})
        self.assertEqual(sorted(removed), [f"{old}.down", f"{old}.up"])
        self.assertEqual(sorted(p.name for p in self.clients.iterdir()),
                         sorted([f"{young}.down", f"{young}.up", f"{held}.down", f"{held}.up", "notes.txt"]))


    def test_a_read_that_waits_ends_once_the_other_side_is_said_gone_though_its_pipe_is_held_open(self) -> None:
        from cad._engine import door

        reading, writing = os.pipe()
        self.addCleanup(os.close, writing)  # another process's copy of the writing end, never let go
        patient = door.Patient(reading)
        self.addCleanup(patient.close)
        gone = threading.Event()
        patient.gone = gone.is_set
        os.write(writing, b"one\ntw")
        self.assertEqual(patient.readline(), b"one\n")
        later = threading.Timer(0.2, gone.set)
        later.start()
        self.addCleanup(later.join)
        # What the other side wrote before it went is read first; then the stream has ended, for every read.
        self.assertEqual(patient.readline(), b"tw")
        self.assertEqual((patient.readline(), patient.read(4), patient.read()), (b"", b"", b""))

    def test_a_read_is_a_stream_s_lines_and_bytes_whatever_pieces_the_pipe_gives_them_in(self) -> None:
        from cad._engine import door, frames

        reading, writing = os.pipe()
        patient = door.Patient(reading)
        self.addCleanup(patient.close)

        def write() -> None:
            for piece in (b'{"lo', b'g":1}\n{"done":2,"bytes":5}\nab', b"cde", b"last"):
                os.write(writing, piece)
                time.sleep(0.01)
            os.close(writing)

        writer = threading.Thread(target=write)
        writer.start()
        self.addCleanup(writer.join)
        self.assertEqual(frames.read(patient), ({"log": 1}, b""))
        self.assertEqual(frames.read(patient), ({"done": 2, "bytes": 5}, b"abcde"))
        self.assertEqual(patient.readline(2), b"la")
        self.assertEqual(list(patient), [b"st"])
        self.assertIsNone(frames.read(patient))


# A process that holds an entry as a worker does -- its lock, its door, a connection it serves -- and, once the
# connection asks, forks a child that lingers: the child's process id is its answer.
HOLDER = """\
    import os
    import sys
    import threading
    import time
    import warnings
    from pathlib import Path

    from cad._engine import door, frames, record

    warnings.simplefilter("ignore")  # a fork of a process with threads: what a model's own fork is
    held = record.claim(sys.argv[1])
    held.write(record.RECORD, {"pid": os.getpid()})


    def serve(reader, writer):
        while (got := frames.read(reader)) is not None:
            child = os.fork()
            if child == 0:
                time.sleep(600)
                os._exit(0)
            frames.write(writer, {"done": child})


    opened = door.open_at(held.entry.folder, serve)
    print("open", flush=True)
    threading.Event().wait()
"""


@unittest.skipUnless(hasattr(os, "fork"), "a process is copied by fork on POSIX alone")
class ForkedTest(unittest.TestCase):
    """What a member holds for itself -- its entry's lock, its door, a connection's pipes -- is not a forked child's
    (``cad._engine.forked``): the member gone, its entry is dead and its callers read the end of the stream, while
    the child lives on."""

    def setUp(self) -> None:
        import subprocess
        import sys

        from tests.python.support.paths import SOURCE_PATH

        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="forked-", dir="/tmp")))
        self.addCleanup(shutil.rmtree, self.root, True)
        patched = mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.root / "record"),
                                               "CAD_STATE_DIR": str(self.root / "state"),
                                               "CAD_CACHE_DIR": str(self.root / "cache")})
        patched.start()
        self.addCleanup(patched.stop)
        script = self.root / "holder.py"
        script.write_text(textwrap.dedent(HOLDER), encoding="utf-8")
        self.holder = subprocess.Popen([sys.executable, str(script), "f" * 16], stdout=subprocess.PIPE, text=True,
                                       env={**os.environ, "PYTHONPATH": SOURCE_PATH})
        self.addCleanup(self.holder.stdout.close)
        self.addCleanup(self.holder.wait)
        self.addCleanup(self.holder.kill)
        self.assertEqual(self.holder.stdout.readline(), "open\n")

    def test_a_child_a_member_forks_holds_neither_its_lock_its_door_nor_a_connection_s_pipes(self) -> None:
        import signal

        from cad._engine import door, frames, record

        item = record.entry("f" * 16)
        self.assertTrue(record.lives(item))
        connection = door.dial_at(item.folder)
        self.addCleanup(connection.close)
        frames.write(connection.writer, {"op": "fork"})
        child = frames.read(connection.reader)[0]["done"]
        self.addCleanup(os.kill, child, signal.SIGKILL)
        self.holder.kill()
        self.holder.wait()
        # The pipe itself ends, since the child holds no copy of its writing end: no look at the process ends the read
        # (the watch here only bounds the test).
        deadline, late = time.monotonic() + 60, []
        connection.watch(lambda: time.monotonic() > deadline and (late.append(True) or True))
        self.assertEqual(connection.reader.readline(), b"")
        self.assertEqual(late, [], "the pipe ended by itself")
        self.assertFalse(record.lives(item), "its lock was the member's alone")
        self.assertFalse(door.answering(item.folder / "door"), "no one reads its door")
        os.kill(child, 0)  # the child lives on, holding none of them

    def test_a_number_closed_without_a_word_and_given_to_another_file_is_left_to_a_forked_child(self) -> None:
        from cad._engine import forked

        reading, writing = os.pipe()
        forked.alone(reading)
        os.close(reading)
        other = os.open(self.root / "holder.py", os.O_RDONLY)  # the lowest free number: the one just closed
        self.addCleanup(os.close, other)
        self.addCleanup(os.close, writing)
        self.assertEqual(other, reading)
        with mock.patch.object(forked.os, "dup2") as replaced:
            forked._let_go()
        replaced.assert_not_called()


class EntryDoor:
    """An entry's door (``door.open_at``, ``door.dial_at``): the one pair a worker is answered
    and dialled by, whatever the system. Run once per transport: the FIFOs (POSIX) and the loopback port with its
    token (Windows', which runs on every system)."""

    loopback = False

    def setUp(self) -> None:
        from cad._engine import door

        self.folder = Path(tempfile.mkdtemp(prefix="entry-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        patched = mock.patch.object(door, "LOOPBACK", self.loopback)
        patched.start()
        self.addCleanup(patched.stop)

    def echo(self, reader, writer) -> None:
        """Each frame answered by a log frame and the frame back, its bytes included."""
        from cad._engine import frames

        while (got := frames.read(reader)) is not None:
            message, payload = got
            frames.write(writer, {"log": "seen"})
            frames.write(writer, {"done": message}, payload)

    def opened(self, release: str | None = "0.12.0"):
        from cad._engine import door

        opening = door.open_at(self.folder, self.echo, release=release)
        self.addCleanup(opening.close)
        return opening

    def test_frames_cross_a_connection_and_the_greeting_names_the_release(self) -> None:
        from cad._engine import door, frames

        opening = self.opened()
        self.assertEqual(opening.path, self.folder / ("port" if self.loopback else "door"))
        with door.dial_at(self.folder) as connection:
            self.assertEqual((connection.protocol, connection.release), (1, "0.12.0"))
            frames.write(connection.writer, {"op": "state"}, b"\x00bytes\n")
            self.assertEqual(frames.read(connection.reader), ({"log": "seen"}, b""))
            self.assertEqual(frames.read(connection.reader), ({"done": {"op": "state", "bytes": 7}, "bytes": 7},
                                                              b"\x00bytes\n"))

    def test_connections_at_once_are_each_served(self) -> None:
        from cad._engine import door, frames

        self.opened()
        connections = [door.dial_at(self.folder) for _ in range(3)]
        for each in connections:
            self.addCleanup(each.close)
        for number, each in enumerate(connections):
            frames.write(each.writer, {"n": number})
        for number, each in enumerate(connections):
            frames.read(each.reader)
            self.assertEqual(frames.read(each.reader)[0], {"done": {"n": number}})

    def test_a_folder_with_no_door_or_one_closed_answers_nothing_at_once(self) -> None:
        from cad._engine import door

        self.assertIsNone(door.dial_at(self.folder, timeout=1))
        opening = self.opened()
        opening.close()
        self.assertFalse(opening.path.exists(), "its file goes with it")
        self.assertIsNone(door.dial_at(self.folder, timeout=1))

    def test_a_door_counts_the_connections_it_holds_and_a_closed_one_holds_what_it_had_and_takes_none(self) -> None:
        from cad._engine import door

        opening = self.opened()
        self.assertEqual(opening.held(), 0)
        connections = [door.dial_at(self.folder) for _ in range(2)]
        self.assertEqual(opening.held(), 2)
        closers = [threading.Thread(target=opening.close) for _ in range(4)]  # once, whoever asks it, and at once
        for each in closers:
            each.start()
        for each in closers:
            each.join(30)
        self.assertEqual(opening.held(), 2, "a closed door serves the connections it took")
        self.assertIsNone(door.dial_at(self.folder, timeout=1))
        self.assertEqual(opening.held(), 2)
        for each in connections:
            each.close()
        deadline = time.monotonic() + 30
        while opening.held() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(opening.held(), 0, "each connection's end is counted")


@unittest.skipIf(os.name == "nt", "FIFOs are POSIX's: Windows' entries take the loopback port")
class EntryDoorFifoTest(EntryDoor, unittest.TestCase):
    loopback = False


class EntryDoorLoopbackTest(EntryDoor, unittest.TestCase):
    loopback = True

    def test_a_connection_without_the_port_file_s_token_is_closed_before_it_is_served(self) -> None:
        import socket

        from cad._engine import door

        served: list[bytes] = []
        opening = door.open_at(self.folder, lambda reader, _writer: served.append(reader.read()), release="0.12.0")
        self.addCleanup(opening.close)
        port, token = (self.folder / "port").read_text(encoding="utf-8").split()
        self.assertEqual(len(token), 32)
        other = token[:-1] + ("1" if token[-1] == "0" else "0")
        for line in (door.hello(other), b'{"op": "state"}\n', token.encode() + b"\n"):
            with socket.create_connection(("127.0.0.1", int(port)), timeout=10) as raw:
                raw.sendall(line)
                try:
                    said = raw.recv(64)
                except ConnectionResetError:  # closed with nothing more to say: Windows may reset it
                    said = b""
                self.assertEqual(said, b"", line)
        self.assertEqual(served, [])

    def test_a_bind_the_system_refuses_is_raised_so_the_caller_does_the_work_itself(self) -> None:
        from cad._engine import door

        with mock.patch.object(door.socket.socket, "bind", side_effect=PermissionError(1, "Operation not permitted")):
            with self.assertRaises(PermissionError):
                door.open_at(self.folder, self.echo)
        self.assertEqual(list(self.folder.iterdir()), [], "no port file names a port nobody listens on")

    def test_a_read_that_waits_on_the_connection_comes_back_to_python_every_look(self) -> None:
        # Windows hands a console's Ctrl-C to a process between its calls alone, never inside a blocking ``recv``: a
        # read that waited inside one until the worker next wrote would keep the interrupt from a command for as long
        # as a build says nothing. Each wait is a look of ``LOOK_SECONDS`` at most, between which Python raises it.
        from cad._engine import door, frames

        def slow(reader, writer) -> None:
            asked = frames.read(reader)
            if asked is not None:
                time.sleep(0.6)
                frames.write(writer, {"done": asked[0]})

        opening = door.open_at(self.folder, slow, release="0.12.0")
        self.addCleanup(opening.close)
        with mock.patch.object(door.Patient, "LOOK_SECONDS", 0.05), door.dial_at(self.folder) as connection:
            looks = mock.Mock(wraps=connection.reader.selector.select)
            connection.reader.selector.select = looks
            frames.write(connection.writer, {"op": "slow"})
            self.assertEqual(frames.read(connection.reader), ({"done": {"op": "slow"}}, b""))
        waited = [call.args[0] for call in looks.call_args_list]
        self.assertGreaterEqual(len(waited), 2, waited)
        self.assertEqual(set(waited), {0.05}, "no wait without its bound")

    def test_a_port_that_takes_the_connection_and_never_greets_is_none_once_the_greeting_s_time_is_out(self) -> None:
        import socket

        from cad._engine import door

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            (self.folder / "port").write_text(f"{listener.getsockname()[1]} {'0' * 32}\n", encoding="utf-8")
            self.assertIsNone(door.dial_at(self.folder, timeout=0.2))


if __name__ == "__main__":
    unittest.main()
