"""The engine's door: how a client reaches the daemon on POSIX, through named pipes (FIFOs) in the
engine's folder and never a socket, so every command works in a sandbox that refuses sockets but
lets a process make and open files in a folder it may write (macOS Seatbelt, deny by default).

The daemon makes one FIFO, the door (``<tag>.door``, beside its lock), and holds it open for
reading and for writing (its own writer, so the door never reads as closed). A client:

1. makes a pair of FIFOs in ``clients/`` in the runtime folder, named by a random id:
   ``<id>.up`` (client to daemon) and ``<id>.down`` (daemon to client), and opens each for
   reading and writing, which never blocks and keeps either from reading as closed before the
   daemon has opened it;
2. writes one hello into the door, its id, a space, the door protocol it speaks and a newline
   (``<id> <protocol>\n``, ``hello``): far below ``PIPE_BUF`` (512 bytes on macOS), so hellos
   written at once never interleave. A door nobody reads refuses the open (``ENXIO``): no engine;
3. waits for the daemon's greeting on ``down`` (``ok <protocol> <release>\n``, ``greeting``: the release
   the server runs, which a ``cad`` command holds its own to, ``client.RELEASE``), then opens each
   FIFO again for its one direction alone and lets the read-write ends go, so either side's leaving
   is the other's end of file, as a socket's would be; and unlinks the pair's names, which no one
   opens again.

The daemon reads the door in one thread and answers each hello in a thread of its own: it opens
``down`` for writing and ``up`` for reading without blocking or following a link, refuses either
unless it is a FIFO of its own user's, greets, and serves the request and response stream as one
connection. A pair left by a client killed before its greeting is swept, by its age, without being
opened. Nothing here signals or probes a process: liveness is end of file, and a door that refuses
a writer.

Windows has no FIFOs: a client connects to the daemon's loopback port (its port file names it and a
token) and sends the same hello there, the port file's token where a pair's id goes, and the daemon
greets it on the same connection.

A worker is reached the same way, through the folder of its entry in the record
(``cad._engine.record``): ``open_at`` answers there and ``dial_at`` reaches it, the one pair every caller
uses whatever the system. On POSIX the entry's ``door`` FIFO and its ``clients/`` pairs; on Windows
(``LOOPBACK``) a loopback port and a token of the entry's own, in its ``port`` file, the hello carrying the
token as above. Where the system refuses the bind, ``open_at`` raises it, and its caller runs the work itself.

The door protocol (``DOOR_PROTOCOL``) is how the hello and greeting can change without a cutover,
since a client and an engine of different releases meet on every device that has kept an app's copy
of an older plugin, or gone back a release. Within one number, only additions: to the hello, to the
greeting and to the operations a connection carries, each new field at the end of its line, which a
reader of that number skips. A removal or a rename takes a new number. Each side reads the other's
number first: the daemon greets with the number the connection speaks, the lower of its own and the
hello's (one it no longer serves: no greeting, the connection closed), and the client speaks that one
or hangs up. Numbers start at 1: 0.8's door had none (a bare ``<id>\n`` and ``ok\n``), which neither
side reads, and 0.8's engines keep a folder of their own (``places.default_engine_dir``). The greeting's
release is such an addition to protocol 1: the servers of 0.11.11 and earlier greet without it, and
their clients skip it.
"""

from __future__ import annotations

import hmac
import os
import re
import secrets
import select
import selectors
import socket
import stat
import threading
import time
from pathlib import Path
from typing import Any, BinaryIO, Callable

from cad._engine import forked
from cad._engine.atomic_replace import RETRY_DELAYS_SECONDS, replace_atomic

__all__ = ["CLIENTS", "DOOR_PROTOCOL", "LOOPBACK", "Connection", "Door", "Loopback", "answer", "answering", "dial",
           "dial_at", "dial_port", "greeted", "greeting", "hello", "hello_id", "hello_protocol", "open_at", "port_text",
           "released", "sweep"]

CLIENTS = "clients"
# The door protocol this side speaks: the hello's and the greeting's number (the module's docstring).
DOOR_PROTOCOL = 1
ID_CHARACTERS = 32  # a hello's id: 16 random bytes, in lower-case hex
HELLO_LIMIT = 512  # POSIX's PIPE_BUF floor, macOS's own: a write this size or smaller is atomic
# A pair no connection holds, older than this, is a killed client's: past any client's wait.
STALE_SECONDS = 120.0
# How long a client waits for the daemon's greeting: the door's reader starts a thread and opens
# two FIFOs, so only a wedged daemon takes anywhere near it (a stopping one takes its door away).
GREETING_SECONDS = 15.0
# A release as a greeting names it: a version's characters, never a space.
RELEASE = re.compile(rb"[0-9][0-9A-Za-z.+_-]{0,63}")

# Whether an entry's door is a loopback port and a token (``Loopback``) rather than FIFOs: Windows', which has none.
LOOPBACK = os.name == "nt"
# An entry's door and its port file, in its folder (``open_at``).
DOOR = "door"
PORT = "port"
# How long a connection to a loopback port has to show its token: anyone on the computer can connect there, so
# nothing more is read, or waited for, until it has.
AUTH_SECONDS = 10.0
# How long a dial waits for a loopback port to take its connection.
CONNECT_SECONDS = 5.0

_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0)


def hello(ident: str, protocol: int = DOOR_PROTOCOL) -> bytes:
    """A client's hello: its pair's id, a space and the door protocol it speaks, and a newline, one
    atomic write into the door."""
    line = f"{ident} {protocol}\n".encode("ascii")
    assert len(line) < HELLO_LIMIT
    return line


def _number(field: bytes) -> int | None:
    """A protocol number: ASCII digits, a few of them, 1 or more."""
    number = int(field) if 0 < len(field) <= 6 and field.isdigit() else 0
    return number or None


def _hello(line: bytes) -> tuple[str, int] | None:
    """A hello's id and protocol, or None for a line that is no hello (0.8's, the bare id, among them).
    Fields after the protocol are a later release's additions, skipped."""
    ident, spaced, rest = line.partition(b" ")
    if not spaced or len(ident) != ID_CHARACTERS or ident.strip(b"0123456789abcdef"):
        return None
    protocol = _number(rest.split(b" ", 1)[0])
    return None if protocol is None else (ident.decode("ascii"), protocol)


def hello_id(line: bytes) -> str | None:
    """The pair id a hello names (the line without its newline), ``<id> <protocol>``, or None for a
    line that is no hello."""
    found = _hello(line)
    return None if found is None else found[0]


def hello_protocol(line: bytes) -> int | None:
    """The door protocol a hello speaks (the line without its newline), or None for a line that is no
    hello."""
    found = _hello(line)
    return None if found is None else found[1]


def greeting(protocol: int = DOOR_PROTOCOL, release: str | None = None) -> bytes:
    """The daemon's greeting for a connection that speaks ``protocol``: ``ok <protocol>``, the release
    the server runs where it says one (``release``), and a newline."""
    return f"ok {protocol}{f' {release}' if release else ''}\n".encode("ascii")


def greeted(line: bytes) -> int | None:
    """The door protocol a greeting says the connection speaks (with or without its newline), or None
    for a line that is no greeting (0.8's bare ``ok`` among them). Fields after the protocol are
    skipped here: the release (``released``), and a later release's additions."""
    word, spaced, rest = line.removesuffix(b"\n").partition(b" ")
    return _number(rest.split(b" ", 1)[0]) if word == b"ok" and spaced else None


def released(line: bytes) -> str | None:
    """The release a greeting says its server runs (the field after its protocol), or None for a
    greeting that says none -- a server of 0.11.11 or earlier -- and for a line that is no greeting."""
    fields = line.removesuffix(b"\n").split(b" ")
    if greeted(line) is None or len(fields) < 3 or not RELEASE.fullmatch(fields[2]):
        return None
    return fields[2].decode("ascii")


def pair(folder: Path, ident: str) -> tuple[Path, Path]:
    """A connection's two FIFOs in ``folder`` (the engine's ``clients/``): up to the daemon, down
    to the client."""
    return folder / f"{ident}.up", folder / f"{ident}.down"


def _private(folder: Path) -> bool:
    """Whether ``folder`` (made when missing) is a real folder, this user's, closed to everyone else.
    A folder of this user's opened to others is closed again: it is in the runtime folder, which
    is this user's alone (``places.folder_refusal``), so only this user made it so."""
    folder.mkdir(mode=0o700, exist_ok=True)
    found = os.lstat(folder)
    if stat.S_ISDIR(found.st_mode) and found.st_uid == os.getuid() and found.st_mode & 0o077:
        os.chmod(folder, 0o700)  # a real folder (lstat): no link followed
        found = os.lstat(folder)
    return stat.S_ISDIR(found.st_mode) and found.st_uid == os.getuid() and not found.st_mode & 0o077


def _ours(fd: int) -> bool:
    """Whether an open file is a FIFO of this user's: never a file, a device or another's pipe."""
    found = os.fstat(fd)
    return stat.S_ISFIFO(found.st_mode) and found.st_uid == os.getuid()


def _open(path: Path, flags: int) -> int:
    return os.open(path, flags | _NOFOLLOW | _CLOEXEC)


def answering(door: Path) -> bool:
    """Whether a daemon reads ``door``: a FIFO of this user's that takes a writer. Opened and let go
    at once, writing nothing; no process is signalled."""
    try:
        fd = _open(door, os.O_WRONLY | os.O_NONBLOCK)
    except OSError:
        return False  # ENXIO: nobody reads it; ENOENT: no door
    try:
        return _ours(fd)
    finally:
        os.close(fd)


class Connection:
    """One connection to the daemon: the lines it reads (``reader``) and writes (``writer``), the
    door protocol it speaks (``protocol``, the greeting's), the release its server runs (``release``,
    the greeting's: None for a server of 0.11.11 or earlier) and, on Windows, the token its hello said
    (``token``, the port file's as it was read then), which its request carries too."""

    def __init__(self, reader: BinaryIO, writer: BinaryIO, *closing: Any, protocol: int = DOOR_PROTOCOL,
                 release: str | None = None, token: str | None = None) -> None:
        self.reader = reader
        self.writer = writer
        self.closing = closing or (reader, writer)
        self.protocol = protocol
        self.release = release
        self.token = token
        self.silent = False  # whether a wait on the other side ended on its silence (``answers_within``)

    def answers_within(self, seconds: float) -> None:
        """From here a wait on the other side ends once it has neither said nor taken anything for ``seconds``: a
        read as at the stream's end (``silent`` then true), a write with ``TimeoutError``. Asked of a caller that
        must not wait on a side that stops answering (``giving.hand``); every other connection waits as long as
        the other side lives."""
        writer = _Timed(self.writer, seconds)
        self.writer = writer
        for each in self.closing:
            if isinstance(each, socket.socket):  # a loopback connection's: its writes, as its reads, bounded
                each.settimeout(seconds)
        reader = self.reader
        if not isinstance(reader, Patient):
            return
        watched = reader.gone

        def gone() -> bool:
            if watched is not None and watched():
                return True
            if time.monotonic() - max(reader.heard, writer.took) < seconds:
                return False
            self.silent = True
            return True

        reader.gone = gone

    def watch(self, gone: Callable[[], bool]) -> None:
        """While a read of ``reader`` waits, ``gone`` is asked now and then (``Patient``): once it says the other
        side is, the read ends as the end of the stream. Nothing where the stream ends by itself whenever its other
        side goes (a loopback connection, ``PatientSocket``: no other process holds its end)."""
        if isinstance(self.reader, Patient) and not isinstance(self.reader, PatientSocket):
            self.reader.gone = gone

    def close(self) -> None:
        for each in self.closing:
            try:
                each.close()
            except OSError:
                pass

    def __enter__(self) -> "Connection":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()


class Patient:
    """The reading end of a connection's pipe (descriptor ``fd``), read as a stream is (``readline``, ``read``, a
    line at a time), never waiting on the pipe alone: a pipe ends only when every process that holds its writing end
    has let it go, and the process this side speaks to is not always the only one that holds it (a child it forked
    before ``forked`` kept its descriptors, another program's fork). So while nothing comes, every ``LOOK_SECONDS``
    it asks ``gone`` (``Connection.watch``; none: it waits as a stream does), and once that says the other side is
    gone and nothing more is in the pipe, the stream has ended: what the other side wrote before it went is read
    first."""

    LOOK_SECONDS = 0.5
    # Whether every wait lasts ``LOOK_SECONDS`` at most, ``gone`` asked or not (``PatientSocket``).
    BOUNDED = False

    def __init__(self, fd: int) -> None:
        self.fd = forked.alone(fd)
        self.gone: Callable[[], bool] | None = None
        self.pending = bytearray()
        self.heard = time.monotonic()  # when the other side last wrote
        self.ended = False
        self.closed = False
        self.selector = selectors.DefaultSelector()
        self.selector.register(fd, selectors.EVENT_READ)

    def _more(self) -> bool:
        """More of the pipe read into ``pending``; False at its end (the other side's, or ``gone``'s)."""
        if self.ended:
            return False
        while not self.selector.select(self.LOOK_SECONDS if self.BOUNDED or self.gone is not None else None):
            if self.gone is not None and self.gone() and not self.selector.select(0):
                self.ended = True
                return False
        chunk = self._chunk()
        if not chunk:
            self.ended = True
            return False
        self.heard = time.monotonic()
        self.pending += chunk
        return True

    def _chunk(self) -> bytes:
        """What the other side wrote, as much as is there (some is: the selector said so); none at its end."""
        return os.read(self.fd, 1 << 16)

    def readline(self, limit: int = -1) -> bytes:
        while True:
            at = self.pending.find(b"\n")
            if at >= 0 or (0 <= limit <= len(self.pending)) or not self._more():
                break
        size = len(self.pending) if at < 0 else at + 1
        if limit >= 0:
            size = min(size, limit)
        line = bytes(self.pending[:size])
        del self.pending[:size]
        return line

    def read(self, size: int = -1) -> bytes:
        while (size < 0 or len(self.pending) < size) and self._more():
            pass
        size = len(self.pending) if size < 0 else min(size, len(self.pending))
        data = bytes(self.pending[:size])
        del self.pending[:size]
        return data

    def __iter__(self) -> "Patient":
        return self

    def __next__(self) -> bytes:
        line = self.readline()
        if not line:
            raise StopIteration
        return line

    def fileno(self) -> int:
        return self.fd

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.selector.close()
            forked.shared(self.fd)
            os.close(self.fd)

    def __del__(self) -> None:
        try:
            self.close()
        except OSError:
            pass


class PatientSocket(Patient):
    """The reading end of a loopback connection (``connection``: Windows', ``dial_port``), read as ``Patient`` reads a
    pipe, every wait ``LOOK_SECONDS`` at most (``BOUNDED``): Windows hands a console's Ctrl-C to a process between its
    calls alone, never inside a blocking ``recv``, so a read that waited on the socket itself would keep a person's
    interrupt from a command until the other side next wrote -- a build inside one long kernel call writes nothing for
    minutes. Between two waits the interrupt is raised. The socket is its connection's to close."""

    BOUNDED = True

    def __init__(self, connection: socket.socket) -> None:
        self.connection = connection
        super().__init__(connection.fileno())

    def _chunk(self) -> bytes:
        return self.connection.recv(1 << 16)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.selector.close()
            forked.shared(self.fd)


class _Timed:
    """A connection's writing end (``writer``) whose writes end in ``TimeoutError`` once the other side has taken
    nothing for ``seconds`` (``Connection.answers_within``), and that says when it last took some (``took``). A pipe's
    written without blocking, a loopback socket's under its timeout."""

    def __init__(self, writer: Any, seconds: float) -> None:
        self.writer = writer
        self.seconds = seconds
        self.took = time.monotonic()
        self.fd = writer.fd if isinstance(writer, _Writer) else None
        if self.fd is not None:
            writer.flush()
            os.set_blocking(self.fd, False)

    def write(self, data: bytes) -> int:
        self.took = time.monotonic()
        if self.fd is None:
            written = self.writer.write(data)
            self.took = time.monotonic()
            return written
        view, sent = memoryview(data), 0
        while sent < len(view):
            try:
                sent += os.write(self.fd, view[sent:])
                self.took = time.monotonic()
            except BlockingIOError:
                if time.monotonic() - self.took >= self.seconds:
                    raise TimeoutError(f"the other side took nothing for {self.seconds:g} s") from None
                select.select([], [self.fd], [], Patient.LOOK_SECONDS)
        return sent

    def flush(self) -> None:
        if self.fd is None:
            self.writer.flush()
            self.took = time.monotonic()

    def fileno(self) -> int:
        return self.writer.fileno()

    def close(self) -> None:
        self.writer.close()


class _Writer:
    """The writing end of a connection's pipe, a binary stream as ``open(fd, "wb")`` is, and this process's alone
    while it is open (``forked``)."""

    def __init__(self, fd: int) -> None:
        self.fd = forked.alone(fd)
        self.stream = open(fd, "wb")  # noqa: SIM115 - the connection's, closed with it

    def write(self, data: bytes) -> int:
        return self.stream.write(data)

    def flush(self) -> None:
        self.stream.flush()

    def fileno(self) -> int:
        return self.fd

    def close(self) -> None:
        if not self.stream.closed:
            forked.shared(self.fd)
            self.stream.close()


def dial(door: Path, timeout: float = GREETING_SECONDS, protocol: int = DOOR_PROTOCOL) -> Connection | None:
    """A connection to the daemon reading ``door``, or None when none reads it, it never greets, or
    it greets in a protocol this side does not speak. ``protocol``: the one the hello says.
    ``PermissionError`` when this process may not make its pair in the runtime folder (a sandbox
    that forbids writing there)."""
    folder = door.parent / CLIENTS
    ident = secrets.token_hex(ID_CHARACTERS // 2)
    up, down = pair(folder, ident)
    opened: list[int] = []

    def take(path: Path, flags: int) -> int:
        fd = forked.alone(_open(path, flags))  # a child forked meanwhile keeps none of the pair open
        opened.append(fd)
        return fd

    def let_go(fd: int) -> None:
        forked.shared(fd)
        os.close(fd)

    try:
        if not _private(folder):
            return None
        os.mkfifo(up, 0o600)
        os.mkfifo(down, 0o600)
        hold = take(down, os.O_RDWR)  # reads the greeting; never end of file before it
        early = take(up, os.O_RDWR)  # a writer before the daemon reads: its reads wait, never end
        if not _knock(door, hello(ident, protocol), timeout):
            return None
        line = _greeting(hold, door, timeout)
        spoken = greeted(line)
        if spoken is None or spoken > DOOR_PROTOCOL:
            return None
        reader = take(down, os.O_RDONLY | os.O_NONBLOCK)
        writer = take(up, os.O_WRONLY | os.O_NONBLOCK)  # the daemon reads up before it greets
        if not (_ours(reader) and _ours(writer)):
            return None
        os.set_blocking(reader, True)
        os.set_blocking(writer, True)
        for fd in (hold, early):
            opened.remove(fd)
            let_go(fd)
        opened.clear()
        return Connection(Patient(reader), _Writer(writer), protocol=spoken, release=released(line))
    except PermissionError:
        raise
    except OSError:
        return None
    finally:
        for fd in opened:
            let_go(fd)
        for path in (up, down):
            try:
                path.unlink()
            except OSError:
                pass


def _knock(door: Path, line: bytes, timeout: float) -> bool:
    """The hello ``line`` written into ``door``; False when no daemon reads it."""
    try:
        fd = _open(door, os.O_WRONLY | os.O_NONBLOCK)
    except PermissionError:
        raise
    except OSError:
        return False  # ENXIO, ENOENT: no engine
    try:
        if not _ours(fd):
            return False
        deadline = time.monotonic() + timeout
        while True:
            try:
                return os.write(fd, line) == len(line)  # all of it or none: below PIPE_BUF
            except BlockingIOError:  # the door's buffer is full of others' hellos, for an instant
                if time.monotonic() > deadline:
                    return False
                time.sleep(0.001)
    finally:
        os.close(fd)


def _greeting(fd: int, door: Path, timeout: float) -> bytes:
    """The daemon's greeting read from ``fd``, or ``b""`` for none. Read a byte at a time, to its
    newline and never past it: what follows on ``down`` is the connection's. While it waits, a door
    that went (its daemon is stopping, and reads no more hellos) ends the wait at once."""
    try:
        identity = os.stat(door).st_ino
    except OSError:
        return b""
    deadline = time.monotonic() + timeout
    got = b""
    with selectors.DefaultSelector() as selector:
        selector.register(fd, selectors.EVENT_READ)
        while not got.endswith(b"\n"):
            if len(got) >= HELLO_LIMIT:
                return b""  # no greeting is this long
            left = deadline - time.monotonic()
            if left <= 0:
                return b""
            if selector.select(min(left, 0.2)):
                got += os.read(fd, 1)
                continue
            try:
                if os.stat(door).st_ino != identity:
                    return b""
            except OSError:
                return b""
            if not answering(door):
                return b""  # its daemon died after reading the hello: nobody reads the door now
    return got


def answer(folder: Path, ident: str, serve: Callable[[BinaryIO, BinaryIO], None], protocol: int = DOOR_PROTOCOL,
           release: str | None = None) -> None:
    """The daemon's half of a connection whose hello named ``ident`` and spoke ``protocol``: its pair
    in ``folder`` opened without blocking or following a link, each refused unless it is a FIFO of
    this user's, the greeting sent in the protocol the connection speaks (the lower of the hello's and
    ``DOOR_PROTOCOL``) with the server's ``release``, and ``serve(reader, writer)`` run over it. A client
    gone before its pair was opened is no connection. The pair's names go with it."""
    up, down = pair(folder, ident)
    opened: list[int] = []
    try:
        try:
            # The client holds down open to read before it says hello: a writer's open never waits.
            # Each this process's alone (``forked``): a child the daemon forks while it serves the connection holds
            # neither end, so the client reads the end of the stream the moment the daemon goes.
            writer = forked.alone(_open(down, os.O_WRONLY | os.O_NONBLOCK))
            opened.append(writer)
            reader = forked.alone(_open(up, os.O_RDONLY | os.O_NONBLOCK))
            opened.append(reader)
            if not (_ours(writer) and _ours(reader)):
                return
            os.set_blocking(writer, True)
            os.set_blocking(reader, True)
            os.write(writer, greeting(min(protocol, DOOR_PROTOCOL), release))
        except OSError:
            return  # ENXIO, ENOENT: the client is gone; ELOOP: a link where a pair should be
        opened.clear()
        reading, writing = open(reader, "rb"), open(writer, "wb")  # noqa: SIM115 - closed below, each forgotten first
        try:
            serve(reading, writing)
        finally:
            for fd, stream in ((reader, reading), (writer, writing)):
                forked.shared(fd)
                try:
                    stream.close()
                except OSError:
                    pass  # the client went with a frame unsent
    finally:
        for fd in opened:
            forked.shared(fd)
            os.close(fd)
        for path in (up, down):
            try:
                path.unlink()
            except OSError:
                pass


def sweep(folder: Path, holding: set[str], now: float | None = None, age: float = STALE_SECONDS) -> list[str]:
    """The pairs in ``folder`` no connection holds (``holding``: the ids being answered) and older
    than ``age`` seconds, removed: a client killed before its greeting left them. Each is looked at
    and unlinked, never opened, so a sweep never waits on one."""
    now = time.time() if now is None else now
    removed: list[str] = []
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return removed
    for entry in entries:
        ident, _, end = entry.name.partition(".")
        if end not in ("up", "down") or ident in holding:
            continue
        try:
            if now - entry.stat(follow_symlinks=False).st_mtime < age:
                continue
            os.unlink(entry.path)
            removed.append(entry.name)
        except OSError:
            pass
    return removed


class Door:
    """The daemon's door at ``path``: made, read by one thread, each hello answered by
    ``on_hello(ident, protocol)`` in a thread of its own; ``close`` takes it away."""

    def __init__(self, path: Path, on_hello: Callable[[str, int], None]) -> None:
        self.path = path
        self.on_hello = on_hello
        self.clients = path.parent / CLIENTS
        self.holding: set[str] = set()
        self.lock = threading.Lock()
        self.closed = threading.Event()
        path.unlink(missing_ok=True)  # a dead daemon's, whose lock this one holds now
        os.mkfifo(path, 0o600)
        # Both this process's alone (``forked``): a child the daemon forks reads no hello and keeps no door open.
        self.read_fd = forked.alone(_open(path, os.O_RDONLY | os.O_NONBLOCK))
        self.write_fd = forked.alone(_open(path, os.O_WRONLY | os.O_NONBLOCK))  # its own writer: never end of file
        os.set_blocking(self.read_fd, True)
        self.identity = os.fstat(self.read_fd).st_ino
        _private(self.clients)
        self.sweep()
        self.thread = threading.Thread(target=self._read, name="cad-door", daemon=True)
        self.thread.start()

    def _read(self) -> None:
        pending = b""
        while not self.closed.is_set():
            try:
                pending += os.read(self.read_fd, 4096)
            except OSError:
                return
            *lines, pending = pending.split(b"\n")
            if len(pending) > HELLO_LIMIT:
                pending = b""  # no hello is this long: dropped up to the next newline
            for line in lines:
                found = _hello(line)
                if found is None:
                    continue
                ident, protocol = found
                with self.lock:
                    if self.closed.is_set():
                        continue  # read as the door closes: no connection is held from then on (``close``)
                    if ident in self.holding:
                        continue  # one answer a pair: a second would greet twice and split its stream
                    self.holding.add(ident)
                threading.Thread(target=self._answer, args=(ident, protocol), daemon=True).start()

    def _answer(self, ident: str, protocol: int) -> None:
        try:
            self.on_hello(ident, protocol)
        finally:
            with self.lock:
                self.holding.discard(ident)

    def sweep(self) -> list[str]:
        """The pairs killed clients left (``sweep``), none this door is answering."""
        with self.lock:
            holding = set(self.holding)
        return sweep(self.clients, holding)

    def held(self) -> int:
        """How many connections it holds now: each hello it read whose connection has not ended, one not greeted
        yet among them."""
        with self.lock:
            return len(self.holding)

    def close(self) -> None:
        """The door taken away: unlinked while it is still this daemon's, its reader woken and
        gone. A client whose hello it did not read sees the door go and stops waiting. Once: a second
        call, another thread's too, does nothing."""
        with self.lock:
            if self.closed.is_set():
                return
            self.closed.set()
        try:
            if os.stat(self.path).st_ino == self.identity:
                self.path.unlink()
        except OSError:
            pass
        try:
            os.write(self.write_fd, b"\n")  # wakes the reader, which sees ``closed``
        except OSError:
            pass
        self.thread.join(5)
        for fd in (self.read_fd, self.write_fd):
            forked.shared(fd)
            try:
                os.close(fd)
            except OSError:
                pass


def port_text(path: Path) -> str:
    """A port file's text. Windows refuses a reader (EACCES) while the file is renamed into place or removed --
    its process starting, or stopping -- so that refusal waits out the ladder the writer's rename does
    (``atomic_replace``) before it is said to be the system's."""
    for delay in RETRY_DELAYS_SECONDS:
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(delay)
    return path.read_text(encoding="utf-8")


def dial_port(path: Path, timeout: float = GREETING_SECONDS) -> Connection | None:
    """A connection to the process whose port file is ``path`` (``<port> <token>``): the hello on its loopback
    port with the token where a pair's id goes, and its greeting on the same connection. None when nothing
    answers there or it greets in a protocol this side does not speak; ``OSError`` or ``ValueError`` when the
    port file cannot be read (``PermissionError`` among them)."""
    port, token = port_text(path).split()
    connection = socket.create_connection(("127.0.0.1", int(port)), timeout=CONNECT_SECONDS)
    reader, writer = PatientSocket(connection), connection.makefile("wb")
    ends = time.monotonic() + timeout
    reader.gone = lambda: time.monotonic() >= ends  # the greeting waited for ``timeout`` at most
    try:
        connection.settimeout(timeout)
        writer.write(hello(token))
        writer.flush()
        line = reader.readline(HELLO_LIMIT)
        connection.settimeout(None)
    except OSError:
        line = b""
    reader.gone = None
    spoken = greeted(line)
    if spoken is None or spoken > DOOR_PROTOCOL:
        for each in (reader, writer, connection):
            each.close()
        return None
    return Connection(reader, writer, reader, writer, connection, protocol=spoken, release=released(line), token=token)


class Loopback:
    """An entry's door on Windows: a loopback port bound in ``folder``'s name, written with a token of its own
    into its ``port`` file (``path``) once it listens, and each connection that says the door's hello with that
    token greeted and served by ``serve(reader, writer)`` in a thread of its own; one that says no such hello is
    closed before anything else is read. ``OSError`` when the system refuses the bind. ``close`` takes it away."""

    def __init__(self, folder: Path, serve: Callable[[BinaryIO, BinaryIO], None], release: str | None = None) -> None:
        self.path = folder / PORT
        self.serve = serve
        self.release = release
        self.token = secrets.token_hex(ID_CHARACTERS // 2)
        self.closed = threading.Event()
        self.lock = threading.Lock()
        self.holding = 0  # the connections taken that have not ended (``held``)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.listener.bind(("127.0.0.1", 0))
            self.listener.listen()
            self.text = f"{self.listener.getsockname()[1]} {self.token}\n"
            staged = folder / f".{PORT}.{secrets.token_hex(4)}.tmp"
            staged.write_text(self.text, encoding="utf-8")
            replace_atomic(staged, self.path)
        except BaseException:
            self.listener.close()
            raise
        self.thread = threading.Thread(target=self._accept, name="cad-door", daemon=True)
        self.thread.start()

    def _accept(self) -> None:
        while not self.closed.is_set():
            try:
                connection, _address = self.listener.accept()
            except OSError:
                return  # closed
            with self.lock:
                if self.closed.is_set():  # taken as the door closes: no connection is held from then on (``close``)
                    connection.close()
                    return
                self.holding += 1
            threading.Thread(target=self._held, args=(connection,), daemon=True).start()

    def _held(self, connection: socket.socket) -> None:
        try:
            self._answer(connection)
        finally:
            with self.lock:
                self.holding -= 1

    def held(self) -> int:
        """How many connections it holds now: each it took that has not ended, one not greeted yet among them."""
        with self.lock:
            return self.holding

    def _answer(self, connection: socket.socket) -> None:
        reader, writer = connection.makefile("rb"), connection.makefile("wb")
        try:
            try:
                connection.settimeout(AUTH_SECONDS)
                line = reader.readline(HELLO_LIMIT)
                said = line.removesuffix(b"\n") if line.endswith(b"\n") else b""
                found = _hello(said)
                if found is None or not hmac.compare_digest(found[0].encode("ascii"), self.token.encode("ascii")):
                    return
                writer.write(greeting(min(found[1], DOOR_PROTOCOL), self.release))
                writer.flush()
                connection.settimeout(None)
            except OSError:
                return
            self.serve(reader, writer)
        finally:
            for each in (reader, writer, connection):
                try:
                    each.close()
                except OSError:
                    pass

    def close(self) -> None:
        """The port let go and its file removed while it is still this door's: no connection is taken after. Once:
        a second call, another thread's too, does nothing."""
        with self.lock:
            if self.closed.is_set():
                return
            self.closed.set()
        try:
            if self.path.read_text(encoding="utf-8") == self.text:
                self.path.unlink()
        except (OSError, ValueError):  # gone, or no text of this door's: not its own
            pass
        try:
            self.listener.shutdown(socket.SHUT_RDWR)  # wakes the accept on Linux; Windows' close does
        except OSError:
            pass
        self.listener.close()
        self.thread.join(5)


def open_at(folder: Path, serve: Callable[[BinaryIO, BinaryIO], None], *,
            release: str | None = None) -> Door | Loopback:
    """An entry's door, opened in its ``folder`` (the record's, ``cad._engine.record``): each connection greeted
    with ``release`` and served by ``serve(reader, writer)`` in a thread of its own. On POSIX the FIFO ``door``
    and its ``clients/`` pairs (``Door``, ``answer``); on Windows a loopback port and its ``port`` file
    (``Loopback``). Its ``path`` is the file a client finds it by; ``close`` takes it away. ``OSError`` when it
    cannot be made: a bind refused among them, where the caller does the work itself."""
    if LOOPBACK:
        return Loopback(folder, serve, release)
    clients = folder / CLIENTS
    return Door(folder / DOOR, lambda ident, protocol: answer(clients, ident, serve, protocol, release))


def dial_at(folder: Path, timeout: float = GREETING_SECONDS) -> Connection | None:
    """A connection to the entry whose folder is ``folder`` (``open_at``'s), or None when nothing answers there
    or it greets in a protocol this side does not speak. ``PermissionError`` when this process may not make its
    pair there (a sandbox that forbids writing the folder; POSIX's alone)."""
    if LOOPBACK:
        try:
            return dial_port(folder / PORT, timeout)
        except (OSError, ValueError):
            return None  # no port file, one going (Windows refuses its reader then), or nothing listening
    door = folder / DOOR
    if not door.exists():
        return None
    return dial(door, timeout)
