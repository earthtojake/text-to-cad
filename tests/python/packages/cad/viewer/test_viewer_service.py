"""The viewer service: its folder holds its door and lock, and one others could take is refused; it is
started by ``cad viewer`` (``client.start``), where one can be, a command finding none saying so in one line, and
it never stops on a timer, only when told or its door is gone, removing its own files."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.python.support import viewer_service
from tests.python.support.paths import add_sources

SRC = add_sources()


class ConnectTest(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "a door is a POSIX daemon's")
    def test_a_door_nobody_reads_is_no_engine_and_leaves_no_pipe_or_file_open(self) -> None:
        import gc
        import warnings
        from unittest import mock

        from cad._engine import client
        from cad._state import places

        engine = tempfile.mkdtemp(prefix="eng-")
        self.addCleanup(shutil.rmtree, engine, True)
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": engine}):
            door = places.door_path()
            os.mkfifo(door, 0o600)  # a dead daemon's: the file stays, and nothing reads it
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", ResourceWarning)
                self.assertIsNone(client._connect())
                gc.collect()
            self.assertEqual(list((Path(engine) / "clients").iterdir()), [], "its pair went with it")
        self.assertEqual([w for w in caught if issubclass(w.category, ResourceWarning)], [])

    def test_a_client_starts_none_and_a_cad_command_reaches_its_own_release_alone(self) -> None:
        """A client starts no server: none answering is ``NotRunning`` in one line (or None, asked with ``start``
        false). A ``cad`` command (``RELEASE``) is refused a server of another release, in one line naming both and
        the ways on; every other process -- a person's own Python, a client of 0.10.0 to 0.11.11 -- reaches
        whichever runs, its builds held to the worker contract alone."""
        from cad._engine import client

        def answering(release: str | None) -> tuple:
            connection = mock.Mock(release=release)
            return mock.patch.object(client, "_connect", return_value=connection), connection

        with mock.patch.object(client, "_connect", return_value=None), \
                mock.patch.object(client, "_spawn", side_effect=AssertionError("a server was started")):
            with self.assertRaises(client.NotRunning) as said:
                client.request({"op": "status"})
            self.assertEqual(str(said.exception), "the cad viewer is not running: run `cad viewer`")
            self.assertIsNone(client.request({"op": "status"}, start=False))
        for release, words in (("0.11.11", "the running viewer is 0.11.11: install cad 0.11.11, or run `cad viewer` "
                                            "to run 0.11.12's"),
                               ("0.11.13", "the running viewer is 0.11.13: install cad 0.11.13"),
                               (None, "the running viewer is an earlier release's: run `cad viewer` to run 0.11.12's")):
            patch, connection = answering(release)
            with patch, mock.patch.object(client, "RELEASE", "0.11.12"), self.assertRaises(client.OtherRelease) as said:
                client.connect()
            self.assertEqual(str(said.exception), f"cad here is 0.11.12; {words}")
            connection.close.assert_called_once_with()
            patch, connection = answering(release)
            with patch, mock.patch.object(client, "RELEASE", None):
                self.assertIs(client.connect(), connection, "a process that is no cad command reaches it")
        patch, connection = answering("0.11.12")
        with patch, mock.patch.object(client, "RELEASE", "0.11.12"):
            self.assertIs(client.connect(), connection)


class SandboxTest(unittest.TestCase):
    """In a shell whose sandbox refuses the loopback port the engine's HTTP server needs, no engine
    is started: the start says so at once, and so does one whose daemon could not listen. Whether it may is asked
    of the system (a loopback port bound and let go), never read from the sandbox's variables, which an app hands a
    command it runs outside its sandbox too (Codex's, approved)."""

    SANDBOX = {"CODEX_SANDBOX": "seatbelt", "CODEX_SANDBOX_NETWORK_DISABLED": "1"}

    def setUp(self) -> None:
        from unittest import mock

        self.engine = tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)
        self.addCleanup(shutil.rmtree, self.engine, True)
        cleared = {key: value for key, value in os.environ.items() if not key.startswith("CODEX_SANDBOX")}
        patched = mock.patch.dict(os.environ, {**cleared, "CAD_RUNTIME_DIR": self.engine}, clear=True)
        patched.start()
        self.addCleanup(patched.stop)

    def test_no_engine_where_the_loopback_port_is_refused_is_said_in_one_line_and_starts_none(self) -> None:
        import errno
        import socket
        from unittest import mock

        from cad._engine import client

        class Refused(socket.socket):  # the sandbox: Seatbelt refuses the bind
            def bind(self, address):
                raise PermissionError(errno.EPERM, "Operation not permitted")

        for variables in (self.SANDBOX, {}):  # the system says so, whatever the variables say
            with self.subTest(variables=variables), mock.patch.dict(os.environ, variables), \
                    mock.patch.object(client.socket, "socket", Refused), \
                    mock.patch.object(client, "_spawn", side_effect=AssertionError("a daemon was started")):
                with self.assertRaises(client.NotRunning) as said:
                    client.request({"op": "status"})
                self.assertEqual(str(said.exception), client.NOT_RUNNING)
                with self.assertRaises(ConnectionError) as said:
                    client.start()
                self.assertEqual(str(said.exception), client.SANDBOXED)
        self.assertNotIn("\n", client.SANDBOXED)

    def test_a_command_run_outside_the_sandbox_with_its_variables_still_set_starts_the_server(self) -> None:
        """Codex hands a command it approved to run outside its sandbox the sandbox's variables still: ``cad server
        start`` there starts the server, and every later command finds it."""
        from unittest import mock

        from cad._engine import api, client

        self.addCleanup(api.stop)  # before the folder goes: this test's engine, where ``setUp`` names it
        with mock.patch.dict(os.environ, self.SANDBOX):
            self.assertFalse(client._sandboxed())
            said = client.start()
            self.assertEqual(said, f"started the cad server (cad {client.version()})")
            self.assertEqual(client.request({"op": "pid"})["ok"], True)

    def test_a_daemon_that_cannot_listen_leaves_its_reason_and_the_client_says_it_at_once(self) -> None:
        import errno
        from unittest import mock

        from cad._engine import client
        from cad._state import places
        from cad._viewer import service

        bytecode = sys.dont_write_bytecode
        self.addCleanup(setattr, sys, "dont_write_bytecode", bytecode)
        with mock.patch.object(service, "_can_listen", side_effect=PermissionError(errno.EPERM, "Operation not permitted")), \
                mock.patch.object(service, "_bind", side_effect=PermissionError(errno.EPERM, "Operation not permitted")), \
                mock.patch("sys.stderr"):
            self.assertEqual(service.main(), 1)
        note = json.loads(places.failure_path().read_text(encoding="utf-8"))
        self.assertTrue(note["denied"])
        held = places.lock()
        self.assertIsNotNone(held, "its lock was let go")
        held.close()

        class Exited:  # the daemon as the client sees it: gone, failing, its note left
            returncode = 1

            def __init__(self, written: dict) -> None:
                places.failure_path().write_text(json.dumps(written), encoding="utf-8")

            def poll(self) -> int:
                return 1

        with mock.patch.object(client, "_spawn", lambda _port, _host=None: Exited(note)):
            with self.assertRaisesRegex(ConnectionError, "^" + re.escape(client.SANDBOXED)
                                        + r" \(the viewer cannot listen on a local port: Operation not permitted\)$"):
                client.start()
        with mock.patch.object(client, "_spawn", lambda _port, _host=None: Exited({"reason": "it broke", "denied": False})):
            with self.assertRaisesRegex(ConnectionError, r"^the cad viewer did not start: it broke$"):
                client.start()


class EngineFolderTest(unittest.TestCase):
    """The engine's folder holds its door, lock and port file. One another user owns, or that
    others can write to, would let them take the door's place: client and daemon refuse it."""

    def setUp(self) -> None:
        self.engine = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None))
        self.addCleanup(shutil.rmtree, self.engine, True)

    @unittest.skipIf(os.name == "nt", "a folder's owner and mode are POSIX's")
    def test_a_folder_others_can_write_or_another_user_owns_is_refused_by_client_and_daemon(self) -> None:
        from unittest import mock

        from cad._engine import client
        from cad._state import places

        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.engine)}):
            self.assertIsNone(places.folder_refusal(places.engine_dir()))
            os.chmod(self.engine, 0o777)
            refusal = places.folder_refusal(places.engine_dir())
            self.assertIn("can be written by others", refusal)
            with mock.patch.object(client, "_spawn", side_effect=AssertionError("a daemon was started")):
                with self.assertRaisesRegex(ConnectionError, "can be written by others"):
                    client.start()
            with self.assertRaisesRegex(PermissionError, "can be written by others"):
                places.lock()
            self.assertEqual(sorted(self.engine.iterdir()), [], "nothing was made in the refused folder")
            os.chmod(self.engine, 0o700)
            real, folder = os.lstat, os.fspath(places.engine_dir())

            def foreign(path, *args, **kwargs):
                found = real(path, *args, **kwargs)
                if os.fspath(path) == folder:
                    return os.stat_result((found.st_mode, found.st_ino, found.st_dev, found.st_nlink,
                                           os.getuid() + 1, found.st_gid, found.st_size, 0, 0, 0))
                return found

            with mock.patch.object(os, "lstat", side_effect=foreign):
                self.assertIn("belongs to another user", places.folder_refusal(places.engine_dir()))
                with self.assertRaisesRegex(PermissionError, "belongs to another user"):
                    places.lock()

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "a folder's mode binds a POSIX user who is not root")
    def test_a_folder_the_system_denies_is_one_line_from_status_and_stop(self) -> None:
        import io
        from unittest import mock

        from cad._cli import engine_verbs as cli
        from cad._state import places

        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.engine)}):
            os.mkfifo(places.door_path(), 0o600)  # a dead daemon's door: status sweeps it, taking the lock
            os.chmod(self.engine, 0o500)
            self.addCleanup(os.chmod, self.engine, 0o700)
            for verb in ("status", "stop"):
                with mock.patch("sys.stderr", new_callable=io.StringIO) as said, mock.patch("sys.stdout"):
                    self.assertEqual(cli.run(verb, []), 1)
                self.assertRegex(said.getvalue(), rf"^cad {verb}: the system denies the cad viewer "
                                 r"\(taking the lock in the runtime folder .+: Permission denied\); .+ "
                                 r"run this command outside it, or with the sandbox's permission\n$")

    @unittest.skipIf(os.name == "nt", "a dead daemon's door is a POSIX FIFO")
    def test_a_folder_on_a_read_only_file_system_is_denied_in_one_line_by_start_status_and_stop(self) -> None:
        import errno
        import io
        from unittest import mock

        from cad._engine import client
        from cad._state import places
        from cad._cli import engine_verbs as cli

        # A sandbox that binds the engine's folder read-only (Codex's on Linux) says EROFS, not EACCES: the system's
        # refusal all the same, whether the folder is still to be made or there, its note or its lock to write.
        inside = str(self.engine)

        def read_only(call):
            def refused(path, *args, **kwargs):
                if os.fspath(path).startswith(inside):
                    raise OSError(errno.EROFS, "Read-only file system", os.fspath(path))
                return call(path, *args, **kwargs)
            return refused

        denied = r"the system denies the cad viewer \({}: Read-only file system\); .+ sandbox's permission$"
        with mock.patch.object(client, "_spawn", side_effect=AssertionError("a daemon was started")):
            with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.engine / "engine")}), \
                    mock.patch.object(os, "mkdir", side_effect=read_only(os.mkdir)):
                with self.assertRaisesRegex(ConnectionError, "^" + denied.format("making the runtime folder")):
                    client.start()
            with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": inside}), \
                    mock.patch.object(os, "unlink", side_effect=read_only(os.unlink)):
                with self.assertRaisesRegex(ConnectionError, "^" + denied.format("writing in the runtime folder")):
                    client.start()
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": inside}):
            os.mkfifo(places.door_path(), 0o600)  # a dead daemon's door: status sweeps it, taking the lock
            with mock.patch.object(places, "_opened", side_effect=read_only(places._opened)):
                for verb in ("status", "stop"):
                    with mock.patch("sys.stderr", new_callable=io.StringIO) as said, mock.patch("sys.stdout"):
                        self.assertEqual(cli.run(verb, []), 1)
                    self.assertRegex(said.getvalue(), rf"^cad {verb}: " + denied.format(
                        "taking the lock in the runtime folder .+").removesuffix("$") + "\n$")


@unittest.skipIf(os.name == "nt", "the per-user folders are POSIX's")
class DefaultEngineFolderTest(unittest.TestCase):
    """With no ``CAD_RUNTIME_DIR``, the engine's folder is one no other user can make first."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.system: str | None = None  # what macOS names when TMPDIR is unset: nothing, here

    def folder(self, **env: str) -> Path:
        from unittest import mock

        from cad._state import places

        cleared = {key: value for key, value in os.environ.items()
                   if key not in ("CAD_RUNTIME_DIR", "XDG_RUNTIME_DIR", "TMPDIR")}
        with mock.patch.dict(os.environ, {**cleared, **env}, clear=True), \
                mock.patch.object(places, "_darwin_temp", return_value=self.system):
            return places.engine_dir()

    def private(self, name: str, mode: int = 0o700) -> Path:
        folder = self.base / name
        folder.mkdir()
        os.chmod(folder, mode)
        return folder

    def test_the_runtime_folder_then_a_private_temporary_folder_then_tmp_by_uid(self) -> None:
        runtime, own = self.private("run"), self.private("T")
        self.assertEqual(self.folder(XDG_RUNTIME_DIR=str(runtime), TMPDIR=str(own)), runtime / "cad-engine")
        self.assertEqual(self.folder(TMPDIR=f"{own}/"), own / "cad-engine")
        fallback = Path(os.path.realpath(f"/tmp/cad-{os.getuid()}"))
        self.assertEqual(self.folder(), fallback)
        shared = self.private("shared", 0o1777)
        self.assertEqual(self.folder(TMPDIR=str(shared), XDG_RUNTIME_DIR=str(self.base / "missing")), fallback)
        self.assertEqual(self.folder(TMPDIR="relative"), fallback)

    @unittest.skipUnless(sys.platform == "darwin", "macOS names its per-user temporary folder")
    def test_macos_without_tmpdir_finds_the_folder_a_login_session_names(self) -> None:
        from cad._state import places

        system = places._darwin_temp()
        self.assertTrue(system and system.startswith("/var/folders/"), system)
        self.system = system
        self.assertEqual(self.folder(), Path(os.path.realpath(os.path.join(system, "cad-engine"))))

    @unittest.skipUnless(sys.platform == "darwin", "macOS names its per-user temporary folder")
    def test_macos_keeps_the_system_folder_when_a_sandbox_sets_its_own_tmpdir(self) -> None:
        from cad._state import places

        self.system = places._darwin_temp()
        self.assertEqual(self.folder(TMPDIR=str(self.private("sandbox"))),
                         Path(os.path.realpath(os.path.join(self.system, "cad-engine"))))

    def test_a_temporary_folder_another_user_owns_is_passed_over(self) -> None:
        from unittest import mock

        own = self.private("T")
        real = os.stat

        def foreign(path, *args, **kwargs):
            found = real(path, *args, **kwargs)
            if os.fspath(path) == str(own):
                return os.stat_result((found.st_mode, found.st_ino, found.st_dev, found.st_nlink,
                                       os.getuid() + 1, found.st_gid, found.st_size, 0, 0, 0))
            return found

        with mock.patch.object(os, "stat", side_effect=foreign):
            self.assertEqual(self.folder(TMPDIR=str(own)), Path(os.path.realpath(f"/tmp/cad-{os.getuid()}")))

class WindowsTokenFirstTest(unittest.TestCase):
    """On Windows the daemon listens on loopback TCP, which any local user can reach: a connection
    shows its token first, in the door's hello, the token where a pair's id goes, and one that does
    not -- 0.8's client, whose request line came first, among them -- is refused before the rest of
    its line is read or parsed."""

    def serve(self, payload: bytes, said: list | None = None):
        import socket
        import threading
        import types
        from unittest import mock

        from cad._viewer import service

        handled = []
        engine = types.SimpleNamespace(token="ab" * 16, refusal=None, unsaid="", ended=lambda request: None,
                                       handle=lambda request, send: handled.append(request) or send({"ok": True}))
        server_side, client_side = socket.socketpair()
        self.addCleanup(client_side.close)
        with mock.patch.object(service, "WINDOWS", True):
            done = threading.Thread(target=service._serve_connection, args=(engine, server_side))
            done.start()
            try:
                client_side.sendall(payload)
            except OSError:
                pass  # refused after the first bytes, the rest never read (macOS may say ENOTCONN)
            done.join(timeout=30)
        self.assertFalse(done.is_alive(), "the connection was answered or refused, not held")
        if said is not None:
            client_side.settimeout(5)
            stream = client_side.makefile("rb")
            said.extend(iter(stream.readline, b""))
        return handled, engine.token

    def test_a_hello_with_the_token_is_greeted_in_its_protocol_and_served_and_one_without_is_refused(self) -> None:
        from cad._engine import door

        token = "ab" * 16
        request = b'{"token": "' + token.encode() + b'", "op": "status"}\n'
        from cad._engine.previous import version

        greeting = door.greeting(1, version())  # the server's release, which a reader of 0.11.11 and earlier skips
        for hello in (door.hello(token), token.encode() + b" 9 later\n"):
            said: list[bytes] = []
            handled, _token = self.serve(hello + request, said)
            self.assertEqual(handled, [{"token": token, "op": "status"}], hello)
            self.assertEqual(said, [greeting, b'{"ok":true}\n'], hello)
        for hello in (door.hello("0" * 32), token.encode() + b"\n", token.encode() + b" 0\n", b"ab" * 300 + b"\n",
                      b"not a hello\n"):
            said = []
            handled, _token = self.serve(hello + request, said)
            self.assertEqual((handled, said), ([], []), hello)

    def test_a_request_with_no_hello_first_is_refused_before_its_line_is_read(self) -> None:
        for token in ("0" * 32, "ab" * 16):  # 0.8's client's line, the token first: refused, right or wrong
            handled, _token = self.serve(b'{"token": "' + token.encode() + b'", "op": "status", "pad": "' + b"x" * 200_000)
            self.assertEqual(handled, [])

    def test_a_port_file_being_renamed_into_place_is_read_once_it_is_there(self) -> None:
        # Windows refuses a reader while the starting engine renames its port file into place; a
        # client polling for it then is not refused by the system, and one refused throughout is.
        from unittest import mock

        from cad._engine import client, door
        from cad._state import places

        port_file = Path(tempfile.mkdtemp(prefix="eng-port-")) / "x.port"
        self.addCleanup(shutil.rmtree, port_file.parent, True)
        refused = PermissionError(13, "Permission denied")
        with mock.patch.object(client.time, "sleep"), \
                mock.patch.object(Path, "read_text", side_effect=[refused, refused, "1234 ab\n"]):
            self.assertEqual(door.port_text(port_file), "1234 ab\n")
        with mock.patch.object(client.time, "sleep"), mock.patch.object(Path, "read_text", side_effect=refused), \
                mock.patch.object(places, "WINDOWS", True), self.assertRaisesRegex(ConnectionError, "denies"):
            client._connect(port_file)

    def test_a_stopping_engine_s_port_file_refused_as_it_is_removed_is_gone_not_denied(self) -> None:
        # Windows refuses every open of a file pending deletion until its last handle closes: the
        # port file of an engine told to stop, refused past the ladder, is going (CI run 42841031724,
        # ``api.stop``'s wait said the system denied the engine). A living engine's is still denied.
        from unittest import mock

        from cad._engine import client
        from cad._state import places

        folder = Path(tempfile.mkdtemp(prefix="eng-port-"))
        self.addCleanup(shutil.rmtree, folder, True)
        port_file = folder / "x.port"
        port_file.write_text("1234 ab\n", encoding="utf-8")
        gone = places.Endpoint(port_file, folder / "x.lock")  # its lock let go and removed
        with mock.patch.object(client.time, "sleep"), mock.patch.object(places, "WINDOWS", True), \
                mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "Permission denied")):
            self.assertTrue(client.wait_gone(endpoint=gone))
            with self.assertRaisesRegex(ConnectionError, "denies"):
                client._answering(port_file)

    def test_the_client_s_request_carries_its_token_and_is_served_after_its_hello(self) -> None:
        import socket
        import threading
        from unittest import mock

        from cad._engine import client, door
        from cad._state import places

        token = "ab" * 16
        port_file = Path(tempfile.mkdtemp(prefix="eng-port-")) / "x.port"
        self.addCleanup(shutil.rmtree, port_file.parent, True)
        port_file.write_text(f"1234 {token}\n", encoding="utf-8")
        ours, theirs = socket.socketpair()
        sent = []

        def engine() -> None:
            with theirs:
                stream = theirs.makefile("rwb")
                sent.append(stream.readline())
                stream.write(b'{"ok": true}\n')
                stream.flush()

        answering = threading.Thread(target=engine)
        answering.start()
        with mock.patch.object(places, "WINDOWS", True):
            stream = ours.makefile("rwb")
            connection = client.Connection(stream, stream, stream, ours, token=token)
            self.assertEqual(client._exchange(connection, {"op": "status"}), {"ok": True})
        answering.join(timeout=30)
        self.assertTrue(sent[0].startswith(b'{"token": "' + token.encode() + b'", "op": "status"'))
        handled, _token = self.serve(door.hello(token) + sent[0])
        self.assertEqual(handled, [{"token": token, "op": "status"}])

    def test_the_client_says_its_hello_at_any_port_and_the_daemon_carries_its_protocol(self) -> None:
        import socket
        import threading
        import types
        from unittest import mock

        from cad._engine import client, door
        from cad._state import places
        from cad._viewer import service

        token = "ab" * 16
        folder = Path(tempfile.mkdtemp(prefix="eng-port-"))
        self.addCleanup(shutil.rmtree, folder, True)
        listener = socket.create_server(("127.0.0.1", 0))  # any free port, never the engine's
        self.addCleanup(listener.close)
        engine = types.SimpleNamespace(token=token, refusal=None, unsaid="", ended=lambda request: None,
                                       handle=lambda request, send: send({"ok": True}))
        spoken: list[int] = []
        serving = service._serve

        def serve(*args, **kwargs) -> None:
            spoken.append(args[3] if len(args) > 3 else kwargs.get("protocol"))
            serving(*args, **kwargs)

        def accept() -> None:
            connection, _address = listener.accept()
            service._serve_connection(engine, connection)

        for name in (places.NAME, "0123456789ab"):  # 0.8's port files were named for their installation
            port_file = folder / f"{name}.port"
            port_file.write_text(f"{listener.getsockname()[1]} {token}\n", encoding="utf-8")
            accepting = threading.Thread(target=accept)
            accepting.start()
            with mock.patch.object(places, "WINDOWS", True), mock.patch.object(service, "WINDOWS", True), \
                    mock.patch.object(service, "_serve", serve):
                connection = client._connect(port_file)
                self.assertIsNotNone(connection, name)
                self.assertEqual(connection.protocol, door.DOOR_PROTOCOL, name)
                self.assertEqual(client._exchange(connection, {"op": "status"}), {"ok": True})
            accepting.join(timeout=30)
            self.assertEqual(spoken.pop(), door.DOOR_PROTOCOL, f"the daemon carries the hello's protocol: {name}")

    def test_a_request_is_answered_whose_port_file_went_after_the_hello(self) -> None:
        """Two starts at once, each replacing an older server: one connects to it, then the other's stop removes
        its port file before the request is sent. The request carries its hello's token and is answered, never
        failing on a port file read again."""
        import socket
        import threading
        import types
        from unittest import mock

        from cad._engine import client
        from cad._state import places
        from cad._viewer import service

        token = "ab" * 16
        folder = Path(tempfile.mkdtemp(prefix="eng-port-"))
        self.addCleanup(shutil.rmtree, folder, True)
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)
        engine = types.SimpleNamespace(token=token, refusal=None, unsaid="", ended=lambda request: None,
                                       handle=lambda request, send: send({"ok": True}))
        port_file = folder / f"{places.NAME}.port"
        port_file.write_text(f"{listener.getsockname()[1]} {token}\n", encoding="utf-8")
        accepting = threading.Thread(target=lambda: service._serve_connection(engine, listener.accept()[0]))
        accepting.start()
        with mock.patch.object(places, "WINDOWS", True), mock.patch.object(service, "WINDOWS", True), \
                mock.patch.object(places, "port_path", return_value=port_file):
            connection = client._connect()
            self.assertIsNotNone(connection)
            port_file.unlink()  # the other start's stop: the server it told removes its port file as it goes
            self.assertEqual(client._exchange(connection, {"op": "stop"}), {"ok": True})
        accepting.join(timeout=30)


class NoTimerTest(unittest.TestCase):
    """The viewer never stops on a timer: only ``stop`` stops it, or its door gone."""

    def test_a_day_idle_unheld_stays_and_only_stop_stops_it(self) -> None:
        from unittest import mock

        from cad._viewer import service

        engine = service.Service()
        self.addCleanup(engine.live.stop)
        with mock.patch("time.monotonic", return_value=time.monotonic() + 24 * 3600):
            engine.tend()  # no holder, no page, nothing to do, a day on
        self.assertFalse(engine.stopping.is_set(), "the viewer stays")
        sent: list[dict] = []
        engine.handle({"op": "stop"}, sent.append)
        self.assertEqual(sent, [{"ok": True}])
        self.assertTrue(engine.stopping.is_set())

    def test_an_engine_whose_door_is_gone_stops_and_one_whose_door_stands_stays(self) -> None:
        from cad._viewer import service

        folder = Path(tempfile.mkdtemp(prefix="door-"))
        self.addCleanup(shutil.rmtree, folder, True)
        door = folder / "engine.door"
        door.write_bytes(b"")
        engine = service.Service()
        engine.reached_by(door)
        with mock.patch("time.monotonic", return_value=time.monotonic() + 24 * 3600):
            engine.tend()
        self.assertFalse(engine.stopping.is_set(), "its door stands: it stays, however long idle")
        door.unlink()  # its folder cleaned up: no one can reach it
        engine.tend()
        self.assertTrue(engine.stopping.is_set())

    def test_it_tends_every_half_minute_unless_a_test_s_computer_says_otherwise(self) -> None:
        from cad._viewer import service

        with mock.patch.dict(os.environ):
            os.environ.pop(service.TEND_ENV, None)
            self.assertEqual(service.tend_seconds(), service.TEND_SECONDS)
            self.assertEqual(service.TEND_SECONDS, 30.0)
            for given, seconds in (("2", 2.0), ("0", 1.0), ("soon", 30.0)):
                os.environ[service.TEND_ENV] = given
                self.assertEqual(service.tend_seconds(), seconds, given)

    def test_the_plugin_first_catches_up_a_minute_after_the_start_or_two_tendings_on_a_test_s_computer(self) -> None:
        """The install command that updated cad restarted the server and goes on to the plugin in that minute
        (``plugin_catch_up.START_SECONDS``); a test's computer, tending faster, waits as many of its tendings."""
        from cad._update import plugin_catch_up
        from cad._viewer import service

        with mock.patch.dict(os.environ):
            os.environ.pop(service.TEND_ENV, None)
            self.assertEqual(service.catch_up_seconds(), plugin_catch_up.START_SECONDS)
            self.assertEqual(plugin_catch_up.START_SECONDS, 60.0)
            engine = service.Service()
            self.assertEqual((engine.catching.started, engine.catching.wait), (engine.began, 60.0))
            os.environ[service.TEND_ENV] = "2"
            self.assertEqual(service.catch_up_seconds(), 4.0)


class BusyTest(unittest.TestCase):
    """What ``status`` says is in use, and an update's drain waits for: a request that serves, binding
    the HTTP server, is in use until it is answered."""

    def test_a_launch_binding_its_server_is_busy_until_it_is_answered(self) -> None:
        import threading

        from cad._viewer import service

        engine = service.Service()
        binding, release = threading.Event(), threading.Event()

        def bind(*_args, **_kwargs):
            binding.set()
            release.wait(30)
            raise ValueError("cannot listen on 127.0.0.1:0")

        answered: list = []

        def launch() -> None:
            try:
                engine.handle({"op": "viewer"}, answered.append)
            except ValueError as error:  # the connection says it (``_serve``)
                answered.append(str(error))

        with mock.patch.object(service, "bind", bind):
            asking = threading.Thread(target=launch)
            asking.start()
            self.assertTrue(binding.wait(30))
            self.assertEqual(engine.status()["busy"], 1, "binding: in use, so never retired under the launch")
            release.set()
            asking.join(30)
        self.assertEqual(answered, ["cannot listen on 127.0.0.1:0"])
        self.assertEqual(engine.status()["busy"], 0)


class UnknownRequestTest(unittest.TestCase):
    def test_a_request_to_make_an_environment_is_refused_as_any_unknown_request_is(self) -> None:
        """The viewer makes no environment for anyone: ``base`` and ``integration``, an earlier release's, are
        answered as any request it does not know, and nothing is made."""
        from cad._envs import extras, integration_env
        from cad._viewer import service

        engine = service.Service()
        self.addCleanup(engine.shutdown)
        refused = mock.Mock(side_effect=AssertionError("nothing is made"))
        with mock.patch.object(extras, "making", refused), mock.patch.object(integration_env, "made", refused), \
                mock.patch.object(service, "_making", refused):
            for request in ({"op": "base", "key": "k", "with": ["pandas"]},
                            {"op": "base", "key": "k", "spec": {"requirements": ["pandas"]}},
                            {"op": "integration", "integration": "coacd"},
                            {"op": "nonsense"}):
                answered: list = []
                engine.handle(request, answered.append)
                self.assertEqual(answered, [{"failed": f"unknown request {request['op']!r}"}], request)
        refused.assert_not_called()


class ServiceEnvironmentTest(unittest.TestCase):
    """The daemon serves every later client, so the start that starts it does not hand it a
    per-process telemetry switch: those are the person's saved choice's to decide."""

    def test_an_interpreter_with_no_console_script_registers_with_one_beside_its_record(self) -> None:
        # A test's interpreter that reads the packages from PYTHONPATH: never left unregistered.
        from cad._state import places

        state, bare = (Path(tempfile.mkdtemp(prefix=prefix)) for prefix in ("state-", "bare-env-"))
        for folder in (state, bare):
            self.addCleanup(shutil.rmtree, folder, True)
        self.assertTrue(viewer_service.register(state, sys.executable, str(bare)))
        current = places.current(state)
        self.assertEqual((current["python"], current["prefix"]), (sys.executable, str(bare)))
        self.assertEqual(Path(current["cad"]).parent, state / "installations", "its console script, beside it")
        self.assertIn("-m cad._cli", Path(current["cad"]).read_text(encoding="utf-8"))

    def test_the_started_daemon_does_not_inherit_the_telemetry_switches(self) -> None:
        from unittest import mock

        from cad._telemetry import recorder as analytics
        from cad._engine import client

        self.assertEqual(set(client._PER_PROCESS_TELEMETRY), set(analytics.ENVIRONMENT),
                         "the engine's copy of the per-process switches must match cad._telemetry.recorder")
        captured = {}

        class FakePopen:
            pid = 0

            def __init__(self, _argv, **kwargs):
                captured.update(kwargs.get("env") or {})

        with mock.patch.dict(os.environ, {"DO_NOT_TRACK": "1", "CAD_TELEMETRY": "1", "PATH": os.environ.get("PATH", "")}), \
                mock.patch.object(client.subprocess, "Popen", FakePopen):
            client._spawn(None)
        self.assertNotIn("DO_NOT_TRACK", captured)
        self.assertNotIn("CAD_TELEMETRY", captured)


class SweepTest(unittest.TestCase):
    """``cad server stop`` stops the engine of its engine folder, and ``stop`` and ``status`` take away the
    files of a dead one."""

    def setUp(self) -> None:
        self.state = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        self.addCleanup(shutil.rmtree, self.state, True)
        self.env = viewer_service.watched({**os.environ, "PYTHONPATH": str(SRC), "CAD_RUNTIME_DIR": str(self.state)},
                                         self.addCleanup, started=False)

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return viewer_service.run([sys.executable, "-m", "cad._cli.engine_verbs", *args], env=self.env)

    @unittest.skipIf(os.name == "nt", "a door is a POSIX daemon's")
    def test_a_dead_server_s_door_and_lock_are_removed_and_said(self) -> None:
        from unittest import mock

        from cad._state import places

        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.state)}):
            path, lock = places.door_path(), places.lock_path()
        os.mkfifo(path, 0o600)  # the file stays, and nothing reads it
        lock.write_text("", encoding="utf-8")
        done = self.cli("status")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "viewer    not running (`cad viewer` starts it)\nworkers   0 of "
                         + done.stdout.strip().rpartition(" of ")[2])
        self.assertIn(f"removed stale runtime file {path}", done.stderr)
        self.assertIn(f"removed stale runtime file {lock}", done.stderr)
        self.assertEqual(list(self.state.iterdir()), [])
        os.mkfifo(path, 0o600)
        done = self.cli("stop")
        self.assertEqual((done.returncode, done.stdout), (0, "nothing was running\n"), done.stderr)
        self.assertEqual(done.stderr, f"removed stale runtime file {path}\n", "a swept file a line on stderr")

    def test_a_command_finds_no_viewer_until_one_starts_it_and_the_earlier_spellings_still_run(self) -> None:
        """A command that needs the viewer says so in one line (exit 1; ``not_running``, and the command that starts
        it, under ``--json``); ``cad status`` that none runs (exit 0), ``cad stop`` that nothing ran (exit 0). ``cad
        server start``, kept for earlier releases, starts it and exits 0; ``cad server stop`` and ``cad server
        status``, kept too, run ``cad stop`` and ``cad status`` and name them on stderr."""
        from cad._engine.client import NOT_RUNNING

        own = Path(tempfile.mkdtemp(prefix="own-"))
        self.addCleanup(shutil.rmtree, own, True)
        self.env.update(CAD_STATE_DIR=str(own / "state"), CAD_CACHE_DIR=str(own / "cache"), DO_NOT_TRACK="1")

        def cad(*args: str) -> tuple[int, str, str]:
            done = viewer_service.run([sys.executable, "-m", "cad._cli", *args], env=self.env)
            return done.returncode, done.stdout, done.stderr

        code, out, _err = cad("status")
        self.assertEqual((code, out.splitlines()[0]), (0, "viewer    not running (`cad viewer` starts it)"))
        self.assertEqual(json.loads(cad("status", "--json")[1])["viewer"], None)
        for form in ("stop", "status"):
            code, out, err = cad("server", form)
            self.assertEqual((code, out, err), (0, cad(form)[1], f"cad: 'cad server {form}' is 'cad {form}' now; this ran it\n"))
        self.assertEqual(json.loads(cad("server", "status", "--json")[1]), json.loads(cad("status", "--json")[1]))
        self.assertEqual(NOT_RUNNING, "the cad viewer is not running: run `cad viewer`")
        from cad._update import in_use

        self.assertEqual([path.name for path in self.state.iterdir()], [in_use.FILE],
                         "nothing started a viewer: the lock every command holds alone is there")
        code, out, err = cad("server", "start")
        self.assertEqual(code, 0, err)
        self.assertIn("cad: builds no longer need a server; this started the viewer", err)
        self.assertEqual(cad("server", "start")[0], 0)
        self.assertEqual(cad("stop")[0], 0)
        self.assertEqual(cad("stop"), (0, "nothing was running\n", ""))
        cad("server", "start")
        code, out, err = cad("server", "stop")
        self.assertEqual((code, err), (0, "cad: 'cad server stop' is 'cad stop' now; this ran it\n"))
        self.assertEqual(cad("status")[1].splitlines()[0], "viewer    not running (`cad viewer` starts it)")

    def test_a_start_s_wait_takes_a_door_gone_for_the_server_gone_whoever_holds_the_lock(self) -> None:
        """What a start waits for once it told an older server to stop (``client.wait_gone`` with ``leave``): its door
        gone is it gone, by the wait's end, though the lock is held still -- by its last moments, or by a server
        another start began, which takes the lock before its door opens. A stop's wait, which leaves nothing running,
        waits for the lock too."""
        from cad._engine import client
        from cad._state import places

        gone = places.Endpoint(self.state / "x.door", self.state / "x.lock")  # no door: nothing answers there
        held = places.lock(gone.lock)  # as a server holds it while it starts, its door not open yet
        self.addCleanup(held.close)
        self.assertTrue(client.wait_gone(0.2, endpoint=gone, leave="0.0.1"))
        self.assertFalse(client.wait_gone(0.2, endpoint=gone))
        held.close()
        self.assertTrue(client.wait_gone(0.2, endpoint=gone), "nothing answers and nobody holds the lock: gone")

    def test_a_stop_as_a_start_launches_the_server_waits_for_it_and_stops_it(self) -> None:
        """A stop that lands as a start launches the server -- its door not open yet and, in its first moments, its
        lock not taken either -- waits for that start and stops the server it started, rather than finding nothing
        and leaving it to run until the next stop (``client.sweep``)."""
        import threading

        from cad._engine import client
        from cad._state import places

        self.addCleanup(viewer_service._stop_engine, str(self.state))  # one a stop missed
        launch, launched, said = client._spawn, threading.Event(), []

        def spawn(*args: object) -> subprocess.Popen:
            process = launch(*args)
            launched.set()  # the stop lands now, the server only just launched
            return process

        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(client, "_spawn", spawn):
            starting = threading.Thread(target=lambda: said.append(client.start()), daemon=True)
            starting.start()
            self.assertTrue(launched.wait(60), "the start launched no server")
            swept = client.sweep(stop=True)
            starting.join(60)
            address = places.address()
            answering = client._answering(address)
        self.assertEqual(swept["stopped"], [str(address)], "the server starting was stopped")
        self.assertFalse(answering, "nothing runs after the stop")
        self.assertEqual(said, [f"started the cad server (cad {client.version()})"])

    def test_a_stop_waits_for_a_server_whose_door_is_closed_until_it_answers_or_has_gone(self) -> None:
        """A server holding its lock with its door closed -- starting, which takes its lock before its door opens, or
        stopping, which closes its door first -- is waited for by a stop until it answers or has gone, ``seconds`` at
        most; what it left is removed then, as a dead one's is."""
        import threading

        from cad._engine import client
        from cad._state import places

        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.state)}):
            lock = places.lock_path()
            held = places.lock(lock)  # as a server holds it, its door closed
            self.addCleanup(held.close)
            began = time.monotonic()
            self.assertEqual(client.sweep(stop=True, seconds=0.3), {"stopped": [], "running": [], "removed": []})
            self.assertGreaterEqual(time.monotonic() - began, 0.3, "waited for it, as long as the stop was given")
            going = threading.Timer(0.5, held.close)  # it has gone
            self.addCleanup(going.cancel)
            going.start()
            began = time.monotonic()
            swept = client.sweep(stop=True)
            waited = time.monotonic() - began
        self.assertGreaterEqual(waited, 0.4, "waited until it had gone")
        self.assertEqual(swept, {"stopped": [], "running": [], "removed": [str(lock)]})

    def test_a_start_replaces_a_server_of_another_release_and_starts_at_once_end_with_one(self) -> None:
        """A server of another release refuses a ``cad`` command in one line, never a person's own Python;
        ``cad server start`` stops it at once and starts its own, which keeps the release it started as and the one
        before (``started``). Starts at the same moment end with one server."""
        from cad._engine import client
        from cad._engine.previous import version
        from cad._update import started

        own = Path(tempfile.mkdtemp(prefix="own-"))
        self.addCleanup(shutil.rmtree, own, True)
        self.env.update(CAD_STATE_DIR=str(own / "state"), CAD_CACHE_DIR=str(own / "cache"), DO_NOT_TRACK="1")
        older = subprocess.Popen([sys.executable, "-c", "from cad._viewer import service; service.version = lambda: "
                                  "'0.0.1'; raise SystemExit(service.main([]))"], env=self.env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(viewer_service.reap, older)
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.state)}):
            deadline = time.monotonic() + 60
            while (found := client._connect()) is None:
                self.assertLess(time.monotonic(), deadline, "the older server's door answered")
                time.sleep(0.05)
            found.close()
        theirs = viewer_service.run([sys.executable, "-c", "from cad._engine.client import request; "
                                    "print(request({'op': 'pid'})['pid'])"], env=self.env)
        self.assertEqual(theirs.stdout.split(), [str(older.pid)], "a person's own Python reaches it")
        starts = [subprocess.Popen([sys.executable, "-m", "cad._cli", "server", "start"], env=self.env,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(3)]
        outputs = [starting.communicate(timeout=120) for starting in starts]
        said = {out for out, _err in outputs}
        self.assertEqual([starting.returncode for starting in starts], [0, 0, 0], [err for _out, err in outputs])
        self.assertLessEqual(said, {f"started the cad server (cad {version()})\n",
                                    f"the cad server (cad {version()}) is already running\n"})
        self.assertEqual(older.wait(timeout=60), 0, "the older server stopped")
        answer = viewer_service.run([sys.executable, "-c", "from cad._engine.client import request; "
                                    "print(request({'op': 'pid'})['pid'])"], env=self.env)
        deadline = time.monotonic() + 30
        while (alive := [pid for role, pid in viewer_service._processes(self.env)
                         if role == "viewer" and viewer_service._alive(pid)]) != [int(answer.stdout)]:
            self.assertLess(time.monotonic(), deadline, f"one server alone, {answer.stdout.strip()}: {alive}")
            time.sleep(0.05)
        with mock.patch.dict(os.environ, {"CAD_STATE_DIR": self.env["CAD_STATE_DIR"]}):
            self.assertEqual(started.read(), {"release": version(), "before": "0.0.1"})
        viewer_service.run([sys.executable, "-m", "cad._cli", "stop"], env=self.env)


class TendTest(unittest.TestCase):
    def test_every_server_reads_the_version_feed_and_looks_after_the_hand_over_as_it_tends_itself(self) -> None:
        # The hourly check is started from each tending (``update_check.begin``, which starts it only where it is
        # due), in a process of its own: the tending itself begins no update.
        from cad._engine.previous import version
        from cad._update import auto as auto_update, check as update_check
        from cad._viewer import service

        engine = mock.Mock(address=None, door=None, draining=False, worked=5.0, began=5.0, last=5.0)
        engine.stopping.is_set.return_value = False
        engine.working.return_value = False
        with mock.patch.object(update_check, "begin") as begin, mock.patch.object(service, "_send_counts"), \
                mock.patch.object(auto_update, "trigger") as trigger:
            service.Service.tend(engine)
        begin.assert_called_once_with()
        trigger.assert_not_called()
        self.assertEqual(engine.handover.tend.call_args.args[0], version(), "the bridge's, named by this release")
        self.assertIs(engine.bridge.tend.call_args.kwargs["quiet"], True, "nothing has run since the server started")
        engine.caught_up.assert_called_once_with()

    def test_a_busy_server_looks_after_what_follows_an_update_and_the_bridge_waits(self) -> None:
        """Work in flight and a command a moment ago, as an agent at work keeps a server: the feed is read and what
        follows an update is looked after (``caught_up``) all the same; only the bridge's part waits for a quiet
        moment (``setup.QUIET_SECONDS``)."""
        from cad._update import check as update_check
        from cad._compat.bridge import setup
        from cad._viewer import service

        now = time.monotonic()
        for working, worked in ((True, now - 3600.0), (False, now - 1.0), (True, now)):
            with self.subTest(working=working, since=now - worked):
                engine = mock.Mock(address=None, door=None, draining=False, worked=worked, began=now - 7200.0,
                                   last=now)
                engine.stopping.is_set.return_value = False
                engine.working.return_value = working
                with mock.patch.object(update_check, "begin") as begin, mock.patch.object(service, "_send_counts"):
                    service.Service.tend(engine)
                begin.assert_called_once_with()
                engine.caught_up.assert_called_once_with()
                engine.handover.tend.assert_called_once()
                self.assertIs(engine.bridge.tend.call_args.kwargs["quiet"], False, "the bridge waits")
        engine = mock.Mock(address=None, door=None, draining=False, worked=now - setup.QUIET_SECONDS - 1,
                           began=now - 7200.0, last=now)
        engine.stopping.is_set.return_value = False
        engine.working.return_value = False
        with mock.patch.object(update_check, "begin"), mock.patch.object(service, "_send_counts"):
            service.Service.tend(engine)
        self.assertIs(engine.bridge.tend.call_args.kwargs["quiet"], True, "a page's asking since is no command")

    def test_a_server_that_stops_looks_after_nothing_of_the_update(self) -> None:
        from cad._update import check as update_check
        from cad._viewer import service

        engine = mock.Mock(address=None, door=None, draining=True)
        engine.stopping.is_set.return_value = False
        with mock.patch.object(update_check, "begin") as begin, mock.patch.object(service, "_send_counts"):
            service.Service.tend(engine)
        self.assertEqual((begin.call_count, engine.caught_up.call_count), (0, 0))


class DrainTest(unittest.TestCase):
    def test_the_switch_s_drain_waits_for_what_is_in_flight_then_stops(self) -> None:
        """The drain the switch of 0.11.11 and earlier asks for (``Daemon.drain``, ``{"op": "stop", "drain": true}``):
        what is in flight gets to finish -- the door closed once it is idle --, then the switch's ``then`` and the stop.
        cad's own update now stops a server at once."""
        import threading
        import types

        from cad._viewer.service import Service

        busy, looked, asked = threading.Event(), threading.Event(), [0]
        busy.set()
        done: list[str] = []

        def working() -> bool:
            asked[0] += 1
            if asked[0] >= 5:
                looked.set()
            return busy.is_set()

        engine = types.SimpleNamespace(busy_lock=threading.Lock(), draining=False, stopping=threading.Event(),
                                       working=working, door=mock.Mock(), listener=None, checks=mock.Mock())
        engine.door.close.side_effect = lambda: done.append("door")
        Service.drain(engine, then=lambda: done.append("then"))
        self.assertTrue(engine.draining)
        self.assertTrue(looked.wait(10), "it looks again and again while a build is in flight")
        self.assertEqual((engine.stopping.is_set(), done), (False, []), "a build in flight: not stopped")
        busy.clear()
        self.assertTrue(engine.stopping.wait(10), "stopped once it ended")
        self.assertEqual(done, ["door", "then"])


class OwnFilesTest(unittest.TestCase):
    """A stopping engine removes its own files from the engine folder, and nothing in it that is not its
    own."""

    def setUp(self) -> None:
        self.state = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        self.addCleanup(shutil.rmtree, self.state, True)
        own = Path(tempfile.mkdtemp(prefix="own-"))
        self.addCleanup(shutil.rmtree, own, True)
        self.env = viewer_service.watched({**os.environ, "PYTHONPATH": str(SRC), "CAD_RUNTIME_DIR": str(self.state),
                                          "CAD_STATE_DIR": str(own / "state"), "CAD_CACHE_DIR": str(own / "cache"),
                                          "CAD_ENGINE_STANDBY": "0"}, self.addCleanup, started=False)
        patch = mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": str(self.state)})
        patch.start()
        self.addCleanup(patch.stop)

    def started(self) -> subprocess.Popen:
        from cad._engine import client

        server = subprocess.Popen([sys.executable, "-m", "cad._viewer.service"], env=self.env,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: server.poll() is None and server.kill())
        deadline = time.monotonic() + 60
        while (found := client._connect()) is None:
            self.assertIsNone(server.poll(), "the engine exited before it listened")
            self.assertLess(time.monotonic(), deadline, "the engine listened")
            time.sleep(0.05)
        found.close()
        return server

    def left(self) -> list[str]:
        return sorted(path.name for path in self.state.iterdir() if path.name != "clients")

    def test_an_engine_removes_its_files_as_it_stops_and_leaves_what_is_not_its_own(self) -> None:
        from cad._engine import client
        from cad._state import places

        ours = places.NAME
        places.failure_path().write_text('{"reason": "an earlier start"}', encoding="utf-8")
        (self.state / "notes.txt").write_text("", encoding="utf-8")  # no engine's
        server = self.started()
        self.assertIn(f"{ours}.failed", self.left(), "its starting leaves the note an earlier start left its client")
        self.assertEqual(client.request({"op": "stop"}, start=False), {"ok": True})
        self.assertEqual(server.wait(timeout=60), 0)
        self.assertEqual(self.left(), ["notes.txt"], "its lock, door and failure note went with it")
        if os.name != "nt":  # a terminate stops it as ``stop`` does; Windows' terminate is a kill
            server = self.started()
            server.terminate()
            self.assertEqual(server.wait(timeout=60), 0)
            self.assertEqual(self.left(), ["notes.txt"])

    @unittest.skipIf(os.name == "nt", "an open file is never removed on Windows")
    def test_a_lock_whose_file_is_removed_as_it_is_taken_takes_the_file_its_name_names(self) -> None:
        import builtins

        from cad._state import places

        path = self.state / "aaaaaaaaaaaa.lock"
        path.write_text("", encoding="utf-8")
        real = builtins.open
        opened: list[str] = []

        def opener(file, *args, **kwargs):
            handle = real(file, *args, **kwargs)
            if not opened:
                opened.append(str(file))
                os.unlink(file)  # its last holder removed it as this one opened it
            return handle

        with mock.patch("builtins.open", opener):
            held = places.lock(path)
        self.addCleanup(held.close)
        self.assertEqual(opened, [str(path)])
        self.assertTrue(places.names(held, path), "the lock is on the file the name names")
        self.assertIsNone(places.lock(path), "and it is held: no second daemon takes it")

    def test_a_lock_file_being_removed_is_opened_once_it_is_gone(self) -> None:
        # Windows refuses to open a lock file while its last holder removes it; a start at that moment is
        # not refused by the system, one refused throughout is, and elsewhere a refusal is the system's at once.
        import builtins

        from cad._state import places
        from cad._engine.atomic_replace import RETRY_DELAYS_SECONDS

        path = Path(tempfile.mkdtemp(prefix="eng-lock-")) / "x.lock"
        self.addCleanup(shutil.rmtree, path.parent, True)
        real = builtins.open
        refused = PermissionError(13, "Permission denied")

        def refusing(times: int):
            left = [times]

            def opener(file, *args, **kwargs):
                if str(file) == str(path) and left[0]:
                    left[0] -= 1
                    raise refused
                return real(file, *args, **kwargs)

            return opener

        with mock.patch.object(places, "WINDOWS", True), mock.patch.object(places.time, "sleep") as slept:
            with mock.patch("builtins.open", refusing(2)):
                places._opened(path).close()
            self.assertEqual([call.args[0] for call in slept.call_args_list], list(RETRY_DELAYS_SECONDS[:2]))
            with mock.patch("builtins.open", refusing(len(RETRY_DELAYS_SECONDS) + 1)), \
                    self.assertRaises(PermissionError):
                places._opened(path)
        with mock.patch.object(places, "WINDOWS", False), mock.patch.object(places.time, "sleep") as slept, \
                mock.patch("builtins.open", refusing(1)), self.assertRaises(PermissionError):
            places._opened(path)
        slept.assert_not_called()


class StateDirSpellingTest(unittest.TestCase):
    def test_a_server_started_under_a_dotted_spelling_is_found_and_stopped_under_the_plain_one(self) -> None:
        from unittest import mock

        from cad._engine import client
        from cad._state import places

        state = Path(tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)).resolve()
        self.addCleanup(shutil.rmtree, state, True)
        (state / "sub").mkdir()
        engine = "engine-" * 14  # a long folder: a pipe's path has no socket's length limit
        dotted = f"{state / 'sub'}{os.sep}..{os.sep}{engine}{os.sep}"  # a `..` and a trailing separator
        plain = str(state / engine)
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        dotted_env = viewer_service.watched({**env, "CAD_RUNTIME_DIR": dotted}, self.addCleanup)
        plain_env = viewer_service.watched({**env, "CAD_RUNTIME_DIR": plain}, self.addCleanup)
        self.addCleanup(viewer_service.run, [sys.executable, "-m", "cad._cli.engine_verbs", "stop"], env=plain_env)
        probe = "from cad._engine.client import request; print(request({'op': 'status'})['pid'])"
        started = viewer_service.run([sys.executable, "-c", probe], env=dotted_env)
        self.assertEqual(started.returncode, 0, started.stderr)
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": plain}):
            found = client.request({"op": "status"}, start=False)
            address = places.address()
        self.assertIsNotNone(found, "the plain spelling reaches the server the dotted one started")
        self.assertEqual(str(found["pid"]), started.stdout.split()[-1])
        done = viewer_service.run([sys.executable, "-m", "cad._cli.engine_verbs", "stop"], env=plain_env)
        self.assertEqual((done.returncode, done.stdout), (0, f"stopped the viewer at {address}\n"), done.stderr)
        with mock.patch.dict(os.environ, {"CAD_RUNTIME_DIR": dotted}):
            self.assertIsNone(client.request({"op": "status"}, start=False), "stopped under either spelling")


class InstallationTest(unittest.TestCase):
    def test_every_name_of_the_installation_s_interpreter_reaches_one_engine(self) -> None:
        from unittest import mock

        from cad._state import places

        folder = os.path.dirname(sys.executable)
        names = [os.path.join(folder, name) for name in ("python", "python3", f"python3.{sys.version_info[1]}")]
        tags = set()
        for name in names:
            with mock.patch.object(sys, "executable", name):
                tags.add(places.address())
        self.assertEqual(len(tags), 1, "`python3 model.py` and `cad viewer` share one engine")

    def test_a_relative_and_an_absolute_launch_reach_one_engine(self) -> None:
        # `../../.venv/bin/python model.py` from a model folder, and the absolute path.
        probe = "from cad._state import places; print(places.address())"
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        with tempfile.TemporaryDirectory() as folder:
            folder = os.path.realpath(folder)
            relative = os.path.relpath(sys.executable, folder) if os.path.splitdrive(sys.executable)[0].lower() \
                == os.path.splitdrive(folder)[0].lower() else sys.executable
            # A shell finds a relative command from its own folder; Windows' CreateProcess would look
            # from this process's, so there the test finds it as cmd.exe does (a full path).
            found = {subprocess.run([command, "-c", probe], cwd=folder, env=env, capture_output=True, text=True,
                                    executable=os.path.normpath(os.path.join(folder, command)) if os.name == "nt"
                                    else None,
                                    timeout=60).stdout.strip() for command in (relative, sys.executable)}
        self.assertEqual(len(found), 1, found)
        self.assertNotIn("", found, "the probe said no door")


class ListenTest(unittest.TestCase):
    def test_a_taken_port_is_refused_by_name_and_leaves_no_recorder_behind(self) -> None:
        import socket
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from unittest import mock

        from cad._viewer import host as engine_host
        from cad._viewer import service

        def listener(_server, host: str, port: int) -> ThreadingHTTPServer:  # a plain listener, which the bind fails
            return ThreadingHTTPServer((host, port), BaseHTTPRequestHandler)

        taken = socket.socket()
        self.addCleanup(taken.close)
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        for engine, request in ((service.Service(), {"port": port}), (service.Service(port=port), {})):
            with mock.patch.object(service, "HTTP_FACTORY", listener), \
                    mock.patch.object(service, "_answers", return_value=False), mock.patch.object(service, "_note"):
                # The listen tried (no probe answered first): the server it made fails its bind.
                with self.assertRaisesRegex(service.PortHeld,
                                            f"^port {port} is held by .+: stop it, or pass another --port$"):
                    engine.serve(request)
            self.assertIsNone(engine.server)
            if request:  # a request's own port: that request refused, the engine running on for the others
                self.assertIsNone(engine.refusal)
            else:
                self.assertIsNotNone(engine.refusal, "an engine whose own port is held can never serve: it stops")
        with mock.patch("cad._viewer.app.EngineApp") as app, self.assertRaises(OSError):
            engine_host.http_factory(mock.Mock(), "127.0.0.1", port)
        app.return_value.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
