"""Reaching the server: connect through its door (on Windows, its loopback port). Nothing here starts one but
``start`` (``cad server start``, ``cad mcp``): a client that finds none is told so in one line (``NotRunning``), and a
``cad`` command that finds one of another release is too (``OtherRelease``, ``RELEASE``) -- unless cad's own update is
switching releases just then (``SWITCHING``): the server it starts is waited for. A start never replaces a server of
its own release or a newer one, whenever it finds it: it joins it (forward only), and while cad's own update switches
away from its release it launches none of its own (``LEAVING``): the next server is the update's to start. cad's own
update stops the server at once, as ``cad server stop`` does (``sweep``), and a request it cuts short in a ``cad``
command meets the next release's server as one of another release (``_cut_short``)."""

from __future__ import annotations

import errno
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Callable

from cad._state import places
from cad._engine.door import Connection, answering, dial, dial_port
from cad._engine.previous import version
from cad._engine.said import COMMAND

__all__ = ["make_way", "request", "start", "sweep"]

# The module the server runs as: the daemon with its application host installed. Named, never imported: the
# library's engine imports nothing of the server's (``start`` runs it in this process's own environment).
DAEMON_MODULE = "cad_server._internal.engine_daemon"
# The words a worker's failure carries its stderr's tail under (``supervisor.Process``): local detail, which
# no observer's facts carry (``api._error``), even when a startup failure or a broken pipe has no exit
# status to tell it from a Python traceback.
WORKER_STDERR = "\nWorker stderr (last 16384 characters):\n"
# The command that starts the server, and the one line a client says where none answers.
START = f"{COMMAND} viewer"
NOT_RUNNING = f"the {COMMAND} viewer is not running: run `{START}`"
SANDBOXED = (f"the {COMMAND} viewer is not running, and this shell's sandbox cannot start it: run `{START}` outside "
             "the sandbox, and every later command finds it running")
# How long a start waits for a server of another release to go once told to stop: an agent app gives the server
# line that starts one 30 seconds in all, and one that ends its workers and pools has been seen to take more than
# ten. And how long it waits for its own server's door.
STOP_SECONDS = 20.0
# What a start says where the server it told to stop is still going after that: it is on its way, and the start
# after it finds room.
STOPPING = (f"the {COMMAND} viewer of an earlier release was told to stop and is still stopping: run `{START}` again "
            "in a few seconds")
START_SECONDS = 60.0
# The release a ``cad`` command holds the server it reaches to: its own, which the command line sets
# (``cad._cli``). None, every other process's -- a person's own Python, a model ``cad run`` runs, a worker --
# reaches a server of any release, which builds nothing: a build is its script's own worker's (``workers``).
RELEASE: str | None = None
# The release a process reaches a server of, or of a newer one (``cad mcp``, which joins a newer server).
AT_LEAST: str | None = None
# Whether cad's own update is switching releases now: its server stopped, or about to be, and the next starting
# (``cad._update.auto.switching``, which the ``cad`` command sets beside ``RELEASE``). A command that
# then finds no server, or one older than its own release, waits for the next ``SWITCH_SECONDS`` at most. None: never.
SWITCHING: Callable[[], bool] | None = None
SWITCH_SECONDS = 30.0
# Whether cad's own update is switching away from this process's release right now
# (``cad._update.auto.leaving``, which the ``cad`` command sets): the next server is the update's to
# start, so ``start`` launches none meanwhile and waits for the one that answers. None: never.
LEAVING: Callable[[], bool] | None = None


def newer(theirs: str | None, mine: str) -> bool:
    """Whether release ``theirs`` is later than ``mine``, each a plain ``X.Y.Z``; False for anything else."""
    import re

    found = [re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", value or "") for value in (theirs, mine)]
    return all(found) and tuple(map(int, found[0].groups())) > tuple(map(int, found[1].groups()))


class NotRunning(ConnectionError):
    """No server answers: ``NOT_RUNNING``, which every command says as its failure (``not_running``)."""


class StillThere(ConnectionError):
    """A server told to stop that had not gone within the wait (``sweep``): it may be on its way still."""


class OtherRelease(ConnectionError):
    """A ``cad`` command's server is of another release (``RELEASE``): both said, and the two ways on (``met``).
    ``theirs`` and ``mine``: the server's release (None: one that names none) and the command's."""

    def __init__(self, words: str, *, theirs: str | None = None, mine: str | None = None) -> None:
        super().__init__(words)
        self.theirs, self.mine = theirs, mine

    @classmethod
    def met(cls, theirs: str | None, mine: str) -> OtherRelease:
        return cls(_other(theirs, mine), theirs=theirs, mine=mine)


def _other(theirs: str | None, mine: str) -> str:
    """``OtherRelease``'s line: this release, the server's -- one of 0.11.11 or earlier names none -- and the ways on."""
    if theirs is None:
        return f"{COMMAND} here is {mine}; the running viewer is an earlier release's: run `{START}` to run {mine}'s"
    if newer(theirs, mine):  # a start joins a newer server: installing is the one way on
        return f"{COMMAND} here is {mine}; the running viewer is {theirs}: install {COMMAND} {theirs}"
    return (f"{COMMAND} here is {mine}; the running viewer is {theirs}: install {COMMAND} {theirs}, or run `{START}` "
            f"to run {mine}'s")


def _joined(release: str | None) -> str:
    """What a start says that found a server running and left it: this release's, or a newer one's."""
    if release == version():
        return f"the {COMMAND} server ({COMMAND} {version()}) is already running"
    return f"the {COMMAND} server ({COMMAND} {release}, newer than this {COMMAND} {version()}) is already running"


def _updated(release: str | None) -> str:
    """What a start says that stood by while cad's own update switched releases (``LEAVING``), and whose server is
    the next release's, which the update started."""
    return (f"started the {COMMAND} server ({COMMAND} {release}): {COMMAND} updated itself from {version()} as the "
            "server started")


def _connect(address: Path | None = None, *, stopping: bool = False) -> Connection | None:
    """A connection to the daemon at ``address`` (its door, on Windows its port file; by default
    the engine's), or None when none answers there or it greets in a protocol this side does not
    speak. ``ConnectionError`` when the system refuses this process the runtime folder (a sandbox
    that forbids writing there); None instead for a daemon told to stop (``stopping``: ``wait_gone``),
    whose stop a sandbox would have refused already: Windows refuses every open of a file being removed
    until the last handle on it closes, however long that takes, so its port file refused then is
    going with it."""
    try:
        if places.WINDOWS:  # the door's hello and greeting on the port: the token where a pair's id goes
            return dial_port(address or places.port_path())
        door = address or places.door_path()
        if places.folder_refusal(door.parent) is not None or not door.exists():
            return None
        return dial(door)
    except PermissionError as error:
        if stopping:
            return None
        raise _denied(f"opening a pipe in the runtime folder {places.engine_dir()}: {error.strerror or error}") from None
    except (OSError, ValueError):
        return None


def _answering(address: Path, *, stopping: bool = False) -> bool:
    """Whether a daemon answers at ``address``, asked without a request: its door takes a writer
    (on Windows, its port takes a connection). ``stopping``: ``_connect``'s."""
    if not places.WINDOWS:
        return answering(address)
    connection = _connect(address, stopping=stopping)
    if connection is None:
        return False
    connection.close()
    return True


def _sandboxed() -> bool:
    """Whether this process may not listen on a loopback port, as the server it would start must: an agent app's
    shell sandbox with its network off refuses it (macOS Seatbelt the bind, Linux's seccomp the socket), and a server
    started there could never serve a build. Asked of the system, never read from a variable: an app that runs a
    command outside its sandbox, approved, may still hand it the sandbox's variables (one that says its network is
    off). A sandbox that forbids writing the runtime folder is found as its door or
    folder is (``_denied``). The port is bound and let go, as the viewer service's own check does
    (``cad._viewer.service._can_listen``)."""
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        return True
    try:
        probe.bind(("127.0.0.1", 0))
    except OSError:
        return True
    finally:
        probe.close()
    return False


def _denied(cause: str) -> ConnectionError:
    """The viewer service refused by the system (a sandbox that forbids writing in the runtime folder),
    said to the agent or person who runs the command."""
    return ConnectionError(f"the system denies the {COMMAND} viewer ({cause}); a sandbox that forbids "
                           "it does: run this command outside it, or with the sandbox's permission")


def _refused(error: OSError) -> bool:
    """Whether ``error`` is the system refusing a write in the runtime folder (``_denied``): permission denied, or
    the folder on a file system mounted read-only (EROFS), as a sandbox that binds it so says it."""
    return isinstance(error, PermissionError) or error.errno == errno.EROFS


def _lock(path: Path | None = None) -> Any:
    """``places.lock`` taken by a client (to see a daemon gone, or its files dead): a folder refused
    (``places.folder_refusal``) or denied by the system said in one line, as ``connect`` says it."""
    try:
        return places.lock(path)
    except OSError as error:
        if isinstance(error, PermissionError) and error.errno is None:  # ``folder_refusal``'s words
            raise ConnectionError(str(error)) from None
        if not _refused(error):
            raise
        raise _denied(f"taking the lock in the runtime folder {places.engine_dir()}: "
                      f"{error.strerror or error}") from None


def _not_started(code: int) -> ConnectionError:
    """A daemon that exited at once, failing (``daemon.main``): the reason its note gives."""
    try:
        note = json.loads(places.failure_path().read_text(encoding="utf-8"))
        reason, denied = str(note["reason"]), bool(note.get("denied"))
    except (OSError, ValueError, KeyError, TypeError):
        reason, denied = f"it exited with code {code}", False
    if denied:
        return ConnectionError(f"{SANDBOXED} ({reason})")
    return ConnectionError(f"the {COMMAND} viewer did not start: {reason}")


# Switches that govern only the process they are set in -- ``DO_NOT_TRACK`` and
# ``CAD_TELEMETRY`` (the distribution's ``cad._telemetry.recorder.ENVIRONMENT``). The daemon serves
# every later client, so it is one of the "processes started for others" that go by the
# person's saved choice, never by the switch of whichever client happened to start it. The
# engine imports nothing of cad (law 3), so it carries the names here rather than importing them.
_PER_PROCESS_TELEMETRY = ("DO_NOT_TRACK", "CAD_TELEMETRY")


def environment(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """This process's environment as the engine is handed it: ``os.environ`` (or ``environ``), every relative
    ``PYTHONPATH`` entry made absolute against this process's working folder, as Python resolves it
    for ``python SCRIPT`` (``site`` makes ``sys.path`` absolute at startup), and every folder of cad's
    named by a relative path made absolute as this process names it (``places.absolute``). The engine's processes
    stand in folders of their own (a script's, the engine's), where ``PYTHONPATH=src`` or
    ``CAD_RUNTIME_DIR=.cad`` would name another folder, or none."""
    places.absolute()
    env = dict(os.environ if environ is None else environ)
    places.absolute(env)
    path = env.get("PYTHONPATH")
    if path:
        cwd = os.getcwd()
        env["PYTHONPATH"] = os.pathsep.join(item if not item or os.path.isabs(item) else os.path.join(cwd, item)
                                            for item in path.split(os.pathsep))
    return env


def _spawn(port: int | None, host: str | None = None) -> subprocess.Popen:
    """A server started, detached, by this process's own Python (``sys.executable``: the environment's
    interpreter, never the ``cad`` launcher), its standard streams the null device and a session of its own --
    on Windows a process group and a console of its own, with no window, out of the starter's job where it allows
    it (``places.detached``) -- so it holds
    nothing of the command that started it, and that command, and on Windows its ``cad.exe``, exits as soon as
    the server answers. ``port``: the HTTP port it must take; ``host``: the address it must bind. The engine's folder is first on its ``PYTHONPATH``
    only where this environment would not find it -- a source tree --, so no process the daemon starts in the
    base inherits it. On Windows, from inside an app package, it starts outside it (``places.outside_package``)."""
    env = {name: value for name, value in environment().items() if name not in _PER_PROCESS_TELEMETRY}
    root, path = places.engine_root(), env.get("PYTHONPATH", "")
    inside = os.path.normcase(os.path.realpath(sys.prefix)).rstrip(os.sep) + os.sep
    if not os.path.normcase(os.path.realpath(root)).startswith(inside) and root not in path.split(os.pathsep):
        env["PYTHONPATH"] = os.pathsep.join(item for item in (root, path) if item)
    places.bytecode(env)
    return places.outside_package([sys.executable, "-P", "-m", DAEMON_MODULE,
                                   *(["--port", str(port)] if port is not None else []),
                                   *(["--host", host] if host else [])],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env=env, cwd=_working_folder(), **places.detached(breakaway=True))


def _working_folder() -> str | None:
    """Where the daemon (and every child it starts) stands. On POSIX the engine's own folder, which
    is this user's alone (``places.folder_refusal``): never the shared temporary folder above it,
    where another user could leave a file a name-resolved helper would find. On Windows the
    per-user temporary folder above it, so the runtime folder holds no process's working folder."""
    folder = places.engine_dir()
    if not places.WINDOWS:
        return str(folder) if folder.is_dir() else None
    return str(folder.parent) if folder.parent.exists() else None


def _at_least(theirs: str | None, mine: str) -> bool:
    """Whether release ``theirs`` is ``mine`` or a newer one: a server a start of ``mine`` joins, never replaces."""
    return theirs == mine or newer(theirs, mine)


def make_way() -> str | None:
    """Room made for this release's server, as ``start`` makes it, and ``cad server start --foreground`` before it
    runs one in its own process: a server of an older release -- or one whose greeting names none, of 0.11.11 or
    earlier -- told to stop at once, its work cut short, and waited for, ``STOP_SECONDS`` at most (``sweep``). Where a
    server of this release or a newer one answers, nothing is done, and that is said in one line (returned); else None.
    So it is too where one answers by the time of the stop or while the older one goes -- a start at the same moment
    started it --: the stop is asked of the server it reaches only once that server's own greeting names an older
    release (``sweep``'s ``leave``), so no start stops a server of this release or a newer one, however the moments
    fall. ``ConnectionError`` in one line where room cannot be made: in a shell whose sandbox refuses the loopback port
    a server needs (``SANDBOXED``), before anything is stopped, and where the server told to stop still answers at its
    door (``wait_gone``; ``STOPPING``: what to do, never the door's path)."""
    found = _connect()
    if found is not None:
        found.close()
        if _at_least(found.release, version()):
            return _joined(found.release)
    if _sandboxed():
        raise ConnectionError(SANDBOXED)
    if found is not None:
        try:
            sweep(stop=True, seconds=STOP_SECONDS, leave=version())
        except StillThere:
            raise ConnectionError(STOPPING) from None
        found = _connect()
        if found is not None:
            found.close()
            if _at_least(found.release, version()):
                return _joined(found.release)
    return None


def start(port: int | None = None, host: str | None = None) -> str:
    """This release's server running: the one function that starts a server (``cad server start``, ``cad mcp``),
    once room is made for it (``make_way``) -- started (``_spawn``; ``port``, the HTTP port it must take, ``host`` the
    address it must bind: ``cad viewer --port``, ``--host``) and waited
    for until its door answers, a stop meanwhile waiting for it to stop the server it started (``_underway``). Starts
    at the same moment end with one server, by the daemon's lock, and none of them
    stops the server another of them started (``make_way``): each says it ran or joined it. While cad's own update
    switches away from this release (``LEAVING``: the daemon launched stood aside for it, or this start became the
    update) it launches nothing and takes no exit of what it launched for a failure: a daemon launched then would run
    from files uv is replacing, and one that fails would fail this start a moment before the update starts its own.
    It waits for the server the update starts, the next release's or, where its repair went back, this one's, as long
    as the update switches (``START_SECONDS`` at a time, its build included while the daemon launched begins it). What
    was done, in one line. ``ConnectionError`` in one line
    where it could not be: room not made (``make_way``), a server that did not start (its note,
    ``places.failure_path``), and one of an older release that a start at the same moment started
    (``OtherRelease``)."""
    running = make_way()
    if running is not None:
        return running
    try:
        places.make_engine_dir()
    except OSError as error:
        if not _refused(error):
            raise
        raise _denied(f"making the runtime folder: {error.strerror or error}") from None
    refusal = places.folder_refusal(places.engine_dir())
    if refusal is not None:  # said now, not after waiting out a daemon that cannot start there
        raise ConnectionError(refusal)
    try:  # the note is the one this start leaves
        places.failure_path().unlink(missing_ok=True)
    except OSError as error:
        if not _refused(error):
            raise
        raise _denied(f"writing in the runtime folder: {error.strerror or error}") from None
    held = _underway()
    try:
        return _launched(port, host, held)
    finally:
        _let_go(held)


def _start_path() -> Path:
    """The lock a start holds while the server it launches comes up (``_underway``), beside the server's own."""
    return places.engine_dir() / f"{places.NAME}.starting"


def _underway() -> Any:
    """A start's lock (``_start_path``), taken as it launches its server and held until the start ends: a stop
    meanwhile, which finds no door open yet nor, in the server's first moments, its lock taken, waits for the start
    and then stops the server it started (``_coming``), never missing one about to run. None where another start holds
    it: that start's server is the one this start ends with too. A stop looking takes it for a moment, which a few
    tries outlast."""
    for _ in range(5):
        held = _lock(_start_path())
        if held is not None:
            return held
        time.sleep(0.01)
    return None


def _let_go(held: Any) -> None:
    """A start's lock (``_underway``) let go and its file removed -- on POSIX while still held, so the name never names
    another start's; on Windows, which removes no open file, after. Nothing where it is None or let go already."""
    if held is None or held.closed:
        return
    path = _start_path()
    if not places.WINDOWS and places.names(held, path):
        path.unlink(missing_ok=True)
    held.close()
    if places.WINDOWS:
        try:
            path.unlink()
        except OSError:
            pass  # open in another process now, a start's or a stop's: a later start removes it


def _launched(port: int | None, host: str | None, held: Any) -> str:
    """``start``'s server launched and waited for until its door answers: what was done, in one line. ``held``, the
    start's lock (``_underway``), is let go once the start stands by for cad's own update (``LEAVING``): the server
    that comes next is the update's to start, and a stop meanwhile, the update's own among them, does not wait for
    this start."""
    process = _spawn(port, host)
    began = time.monotonic()
    deadline = began + START_SECONDS
    stood_by = waited = False  # ever stood by for the update's switch; the daemon launched last left during one
    while (answered := _connect()) is None:
        if time.monotonic() > deadline:
            if not _leaving():
                raise ConnectionError(f"the {COMMAND} viewer did not start")
            # cad's own update is switching away from this release, its worker beating: uv's build of the next
            # release, its upgrade and its server's start may outlast a start's wait on a slow computer. Waited for
            # while it beats (``LEAVING``), a start's wait at a time.
            stood_by, deadline = True, time.monotonic() + START_SECONDS
            _let_go(held)
        time.sleep(0.02)
        code = process.poll()
        if code is not None and _leaving():
            # The next server is the update's to start: nothing is launched, how the daemon launched before left
            # says nothing of now (it stood aside, or ran from files being replaced), and the
            # second a daemon is given before another is launched begins once the switch has ended.
            stood_by = waited = True
            began = time.monotonic()
            _let_go(held)
            continue
        if code and not waited:  # it could not take its lock or listen: said now, not after the timeout
            raise _not_started(code)
        if code is not None and time.monotonic() - began > 1.0:
            # A daemon that is stopping still holds the lock, and the one just started left at once; or the update's
            # switch has ended and left no server: started again once the lock is free.
            process, began, waited = _spawn(port, host), time.monotonic(), False
    answered.close()
    if newer(answered.release, version()):
        return _updated(answered.release) if stood_by else _joined(answered.release)
    if answered.release != version():
        raise OtherRelease.met(answered.release, version())
    if _another_s(process):
        return _joined(version())
    return f"started the {COMMAND} server ({COMMAND} {version()})"


def _another_s(process: subprocess.Popen) -> bool:
    """Whether the server that answered a start is another start's, not the one ``process`` is: that process has
    exited (a daemon that finds the lock taken exits 0), or, on POSIX, where the process started is the server, the
    server answers with another process id. On Windows the process started may be an environment's launcher whose
    child serves, so its id says nothing."""
    if process.poll() is not None:
        return True
    if places.WINDOWS:
        return False
    try:
        answer = request({"op": "pid"}, start=False)
    except ConnectionError:
        return False
    return isinstance(answer, dict) and answer.get("pid") not in (None, process.pid)


def connect(*, start: bool = True) -> Connection | None:
    """A connection to the server, which a connection never starts (the module's ``start()`` alone does): with none
    answering, ``NotRunning`` in its one line -- or None, with ``start`` false, for a client that needs none and
    asks whether one runs. In a ``cad`` command (``RELEASE``) a server of another release is refused too, in the one
    line that says both releases (``OtherRelease``). Where none answers, or one older than the command's release, while
    cad's own update switches releases (``SWITCHING``), the server it starts is waited for first (``_switched``)."""
    found = _connect()
    if (found is None or RELEASE is not None and newer(RELEASE, found.release)) and _switching():
        if found is not None:
            found.close()
        found = _switched()
    if found is None:
        if not start:
            return None
        raise NotRunning(NOT_RUNNING)
    if RELEASE is not None and found.release != RELEASE:
        found.close()
        raise OtherRelease.met(found.release, RELEASE)
    if AT_LEAST is not None and found.release != AT_LEAST and not newer(found.release, AT_LEAST):
        found.close()
        raise OtherRelease.met(found.release, AT_LEAST)
    return found


def _switching() -> bool:
    """Whether cad's own update is switching releases now (``SWITCHING``); False where nothing says, or it cannot."""
    try:
        return SWITCHING is not None and SWITCHING() is True
    except Exception:  # noqa: BLE001 - a hook that fails is no switch
        return False


def _leaving() -> bool:
    """Whether cad's own update is switching away from this release now (``LEAVING``); False where nothing says, or
    it cannot."""
    try:
        return LEAVING is not None and LEAVING() is True
    except Exception:  # noqa: BLE001 - a hook that fails is no switch
        return False


def _switched() -> Connection | None:
    """The server that answers once cad's own update has switched releases: polled until one of the command's release
    or a newer one answers (any, with no ``RELEASE``), the switch has ended either way (``SWITCHING``), or
    ``SWITCH_SECONDS`` have passed; then what answers, or None."""
    deadline = time.monotonic() + SWITCH_SECONDS
    while True:
        found = _connect()
        if found is not None and (RELEASE is None or _at_least(found.release, RELEASE)):
            return found
        if time.monotonic() >= deadline or not _switching():
            return found
        if found is not None:
            found.close()
        time.sleep(0.1)


def wait_gone(timeout: float = 60.0, endpoint: places.Endpoint | None = None, *, leave: str | None = None) -> bool:
    """Wait until the daemon, told to stop, is gone: its door no longer answers -- its port file,
    refused as it is removed, does not (``_connect``) -- and its lock, held until its workers have
    stopped, is free. With ``leave`` (``sweep``'s, a start's), a server of that release or a newer one answering in its
    place -- a start at the same moment started it, once the one told to stop had gone -- says it is gone too, and so
    does a door that answers no more by ``timeout``, whoever holds the lock: the lock cannot tell the last moments of
    the server told to stop from the first of one a start at the same moment began, which takes it before its door
    opens (``daemon.main``), and a start waits for whichever holds it as it waits for its own (``start``)."""
    deadline = time.monotonic() + timeout
    lock = endpoint.lock if endpoint else places.lock_path()
    address = endpoint.address if endpoint else places.address()
    while True:
        answering = _answering(address, stopping=True)
        if not answering:
            if not lock.exists():
                return True  # it removed its lock as it let it go (``daemon.let_go``)
            held = _lock(lock)
            if held is not None:
                held.close()
                return True
        elif leave is not None and (found := _connect(address, stopping=True)) is not None:
            found.close()
            if _at_least(found.release, leave):
                return True
        if time.monotonic() >= deadline:
            return leave is not None and not answering
        time.sleep(0.05)


def request(message: dict[str, Any], on_log: Callable[[dict[str, Any]], None] = lambda _m: None, *,
            start: bool = True, on_progress: Callable[[dict[str, Any]], None] | None = None,
            timeout: float | None = None) -> dict[str, Any] | None:
    """Send one request; every log line to ``on_log`` and every progress frame of its build to
    ``on_progress`` (``progress.py``); the final answer returned. With no server running, ``NotRunning`` -- or
    None, with ``start`` false (``connect``). ``timeout``: the seconds the whole request, its connection and its
    answer, may take, past which ``Unanswered`` says so (the request is left to end by itself, on a thread of its
    own); None, as long as it takes."""
    if timeout is not None:
        return _within(timeout, lambda: request(message, on_log, start=start, on_progress=on_progress))
    connection = connect(start=start)
    if connection is None:
        return None
    return _exchange(connection, message, on_log, on_progress)


class Unanswered(ConnectionError):
    """A request the server did not answer within its time limit (``request``'s ``timeout``)."""


def _within(seconds: float, work: Callable[[], Any]) -> Any:
    """What ``work`` returns or raises, run on a thread of its own and waited for ``seconds`` at most: past them,
    ``Unanswered``."""
    import threading

    done: list[tuple[bool, Any]] = []

    def run() -> None:
        try:
            done.append((True, work()))
        except BaseException as error:  # noqa: BLE001 - raised again in the caller's thread
            done.append((False, error))

    thread = threading.Thread(target=run, name="cad-request", daemon=True)
    thread.start()
    thread.join(seconds)
    if not done:
        raise Unanswered(f"the {COMMAND} viewer did not answer within {seconds:g} s")
    answered, value = done[0]
    if answered:
        return value
    raise value


def _exchange(connection: Connection, message: dict[str, Any], on_log: Callable[[dict[str, Any]], None] = lambda _m: None,
              on_progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    if places.WINDOWS:  # the token in the request too, which the daemon checks as it did the hello's: the hello's own,
        # never the port file read again, which a server stopping meanwhile has removed and one starting rewritten
        message = {"token": connection.token, **message}
    with connection:
        try:
            connection.writer.write((json.dumps(message) + "\n").encode())
            connection.writer.flush()
            for line in connection.reader:
                answer = json.loads(line)
                if answer.get("stream") == "making":  # an environment the request waits on, made meanwhile: said here
                    print(f"cad: {answer.get('log', '')}", file=sys.stderr, flush=True)
                    continue
                if "log" in answer:
                    on_log(answer)
                    continue
                if set(answer) == {"progress"}:
                    if on_progress is not None:
                        on_progress(answer["progress"])
                    continue
                _notice(answer.pop("notice", None))
                return answer
        except ConnectionError:
            _cut_short()
            raise
    _cut_short()
    raise ConnectionError(f"the {COMMAND} viewer closed the connection")


def _cut_short() -> None:
    """A request its server closed unanswered, in a command held to its release (``RELEASE``), while cad's own update
    switches releases (``SWITCHING``): the switch stopped that server at once, its work cut short. The next server is
    waited for, ``SWITCH_SECONDS`` at most, as a command that finds none then waits (``_switched``), and where one
    newer than the command answers, the command meets it as it would any server of another release
    (``OtherRelease``): cad updated itself while it ran. Else nothing, and the closed connection is said as it is."""
    if RELEASE is None or not _switching():
        return
    deadline = time.monotonic() + SWITCH_SECONDS
    while True:
        switching = _switching()
        found = _connect()
        theirs = found.release if found is not None else None
        if found is not None:
            found.close()
        if theirs is not None and newer(theirs, RELEASE):
            raise OtherRelease.met(theirs, RELEASE)
        if not switching or time.monotonic() >= deadline:
            return
        time.sleep(0.1)


def _notice(notice: str | None) -> None:
    """The request that bound the engine's port, when that start moved the port (``daemon.bind``): a line each on
    stderr, after whatever the command has printed on stdout so far (flushed first) and before anything it prints
    next, so that a terminal reading both, or a pipe of ``2>&1``, never has the note inside a command's output."""
    lines = (notice or "").splitlines()
    if not lines:
        return
    if sys.stdout is not None:  # None: a command started with it closed
        sys.stdout.flush()
    for said in lines:
        print(f"cad: {said}", file=sys.stderr)
    sys.stderr.flush()


def _note_pages(address: Path) -> None:
    """Where the server at ``address`` serves pages, noted before it is told to stop (``places.pages_path``), for the
    server that comes next to serve them there at once (``daemon.resumed``): a page open in a browser then reconnects
    by itself, whichever way its server was replaced -- cad's own update and the bridge's hand-over (``sweep``, then
    ``cad server start``), a start that replaces an older server (``make_way``). Asked as no command
    (``internal``), of a server of any release (0.11.10's ``status`` says it too), ``PAGES_SECONDS`` at most; nothing
    noted where it serves no pages or does not say, and nothing here ever fails the stop."""
    try:
        connection = _connect(address)
        if connection is None:
            return
        answer = _within(PAGES_SECONDS, lambda: _exchange(connection, {"op": "status", "internal": True}))
        serving = answer.get("serving") if isinstance(answer, dict) else None
        port = serving.get("port") if isinstance(serving, dict) else None
        if type(port) is not int or not 0 < port < 65536:
            return
        from cad._engine.atomic_replace import replace_atomic

        path = places.pages_path()
        temporary = path.with_suffix(".pages-tmp")
        temporary.write_text(json.dumps({"port": port}), encoding="utf-8")
        replace_atomic(temporary, path)
    except (ConnectionError, OSError, ValueError):
        pass


# How long a stop waits to hear where the server serves pages (``_note_pages``).
PAGES_SECONDS = 5.0


def sweep(*, stop: bool, seconds: float = 60.0, leave: str | None = None) -> dict[str, list[str]]:
    """The engine of this engine folder (``places.endpoints``): with ``stop``, stopped if it lives and
    waited for until gone, ``seconds`` at most (``stopped``, its door or port file), the port it served pages on
    noted first for the next server (``_note_pages``); a live one left running listed in ``running``. The door and
    lock files of a dead one -- nothing answers there and nobody holds its lock -- are removed (``removed``). A
    daemon starting or stopping holds its lock before it listens and until it has left, so its files are never
    taken. With ``stop``, a server that does not answer yet is waited for first, ``seconds`` at most (``_coming``): a
    start's, until that start has ended, and one that holds its lock with its door closed, until it answers or has
    gone; so a stop stops a server that was starting, rather than find nothing and leave it to run. ``leave``: a
    release whose servers, and a newer one's, are left running, never told to stop (``make_way``,
    this release): read from the greeting of the very connection the stop would go by, and a server of it answering
    while the one told to stop goes is that one gone, as is a door that answers no more by ``seconds``
    (``wait_gone``)."""
    found: dict[str, list[str]] = {"stopped": [], "running": [], "removed": []}
    for endpoint in places.endpoints():
        if stop:
            _coming(endpoint, time.monotonic() + seconds)
        if _answering(endpoint.address):
            if not stop:
                found["running"].append(str(endpoint.address))
                continue
            _note_pages(endpoint.address)
            connection = _connect(endpoint.address)
            if connection is None:
                continue  # it went meanwhile: gone, as asked
            if leave is not None and _at_least(connection.release, leave):
                connection.close()  # one to join, not the one to replace: a start at the same moment started it
                found["running"].append(str(endpoint.address))
                continue
            try:
                _exchange(connection, {"op": "stop"})
            except ConnectionError:
                pass  # it closed the connection unanswered: stopping already (another start told it), as asked
            if not wait_gone(seconds, endpoint=endpoint, leave=leave):
                raise StillThere(f"the {COMMAND} viewer at {endpoint.address} did not exit")
            found["stopped"].append(str(endpoint.address))
            _remove_dead(endpoint)  # what it left, should it have died before removing its files
            continue
        found["removed"] += _remove_dead(endpoint)
    return found


def _coming(endpoint: places.Endpoint, deadline: float) -> None:
    """Waited for, until ``deadline`` at most: a start under way (its lock held, ``_underway``), which launched a server
    that holds no lock in its first moments, until the start has ended -- its server answering, or the start failed
    --; then, while nothing answers at ``endpoint``, a server that holds its lock there (``endpoint.lock``): one
    starting, which takes it before its door opens, until it answers, and one stopping, which closes its door first,
    until it has gone."""
    while time.monotonic() < deadline:
        if not _held(_start_path()) and (_answering(endpoint.address) or not _held(endpoint.lock)):
            return
        time.sleep(0.05)


def _held(path: Path) -> bool:
    """Whether another holds the lock at ``path``: taken here, and let go at once, where it is free; never made where
    its file is not, nor taken in a folder another can change (``places.folder_refusal``)."""
    if not path.exists() or places.folder_refusal(path.parent) is not None:
        return False
    held = _lock(path)
    if held is None:
        return True
    held.close()
    return False


def _remove_dead(endpoint: places.Endpoint) -> list[str]:
    """The files of ``endpoint`` removed when its daemon is dead: its lock free (taken here while
    they go, so no daemon starts between) and nothing answering at its address."""
    present = [path for path in (endpoint.address, endpoint.lock) if path.exists() or path.is_symlink()]
    if not present or places.folder_refusal(endpoint.lock.parent) is not None:
        return []  # nothing, or a folder another can change: none of it this user's daemon's to remove
    held = _lock(endpoint.lock)
    if held is None:
        return []  # a daemon holds it: starting, stopping or running
    removed: list[str] = []
    try:
        if _answering(endpoint.address):
            return []
        for path in present:
            if places.WINDOWS and path == endpoint.lock:
                continue  # an open file is not removed on Windows: after the lock is let go
            try:
                path.unlink()
                removed.append(str(path))
            except FileNotFoundError:
                pass
    finally:
        held.close()
    if places.WINDOWS and endpoint.lock in present:
        try:
            endpoint.lock.unlink()
            removed.append(str(endpoint.lock))
        except OSError:
            pass
    return removed
