"""The viewer service: the computer's one server of pages, behind the record folder's one door, lock and port
file (``places.engine_dir``), which ``cad viewer``, ``cad mcp`` and the kept ``cad server start``
start (``client.start``), and ``cad run`` does not; its greeting names its release (``door.greeting``). It builds nothing and loads no
kernel: a script's models are built by the script's own worker (``cad._engine.workers``), and a command reads a
document's file in its own process. What it knows of a model a live worker holds it reads from the record
(``cad._viewer.live``), and what it asks of one (its parameters, a preview at other values, what made an
element) it asks of that worker at its door.

It serves pages over HTTP (``serve``: the viewer's page and the CAD app's ``/mcp``), which read each document's
files themselves: it reads, meshes and holds no document. It is never stopped by a
timer: it stops on ``cad stop`` (or a terminate), on cad's own update, when its door is gone and no one can reach
it (``tend``), and with the machine. Every ``TEND_SECONDS`` it looks after cad's hourly check for a newer release and
what follows an update (``tend``). Its ``status`` says how many pages it serves are in view (``visible``), which cad's
own update waits on before it restarts it.

Its only files are the operating system's coordination, in the record folder: a lock, and on POSIX its door, a
named pipe (``door_path``), and the pipes of the connections being opened (``door``: no socket, so a sandbox that
refuses sockets still reaches it); on Windows a localhost TCP port and a token, in a port file there. It removes
them as it stops (``let_go``). Requests are one JSON object per line on a connection; answers are JSON lines, the
last of which carries ``done``, ``failed`` or ``ok``. A request an earlier release's library sends to have a model
built, exported or read here is answered in one line that says to update the cad that asked (``EARLIER``).
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from cad._engine.atomic_replace import replace_atomic
from cad._engine.previous import version
from cad._state import places as _places
from cad._engine.door import DOOR_PROTOCOL
from cad._engine.frames import failed_type
from cad._engine.ids import is_id
from cad._state.places import (
    NAME,
    WINDOWS,
    bytecode,
    door_path,
    engine_dir,
    failure_path,
    installation,
    lock,
    lock_path,
    names,
    pages_path,
    port_path,
)

__all__ = ["DEFAULT_PORT", "EARLIER", "PortHeld", "Service", "let_go", "main", "port_holder"]


def _application(server: Any, host: str, port: int) -> Any:
    """The HTTP application on the viewer's listener: the viewer's and the CAD app's
    (``cad._viewer.host.http_factory``, the one module that imports either)."""
    from cad._viewer.host import http_factory

    return http_factory(server, host, port)


def _kernel(make: bool) -> dict[str, Any] | None:
    """The environment the library's kernel processes run in: the installation's base
    (``cad._viewer.host.kernel``). The service itself loads no kernel."""
    from cad._viewer.host import kernel as made

    return made(make)


def _making() -> Any:
    """The making of the installation's base when it is absent (``cad._viewer.host.making``)."""
    from cad._viewer.host import making

    return making()


def _listen_also(server: Any, host: str, port: int) -> Any:
    """Another listener of the one HTTP application, on ``port``, serving already
    (``cad._viewer.host.listen_also``): the same application, page token and sessions."""
    from cad._viewer.host import listen_also

    return listen_also(server, host, port)


def _halt() -> None:
    """The uv commands the viewer runs now stopped (``cad._viewer.host.halt``)."""
    from cad._viewer.host import halt

    halt()


# The viewer's one listener and the application it serves (``serve.Server`` binds none of its own).
HTTP_FACTORY: Callable[[Any, str, int], Any] = _application
# Another listener of that application, on a port asked for while it serves on another (``Service.serve``).
ALSO_FACTORY: Callable[[Any, str, int], Any] = _listen_also

# The library's kernel processes run in the installation's base, which its modules that start them are told here
# (``places.kernel``): the library knows no installation.
_places.KERNEL = _kernel

# The ops an earlier release's library sent to have a model built, exported, drawn or read in the server, and
# the one line each is answered with now: a build runs in the script's own worker, and a command reads the file.
OLD_OPS = frozenset({"build", "export", "result", "shape", "read", "document", "model_info", "state", "models",
                     "draw"})


def EARLIER(op: Any) -> dict[str, Any]:
    """The answer to an op of ``OLD_OPS``: one line naming this release and what to do: update the script's cad to a
    release that builds in the script's own process, 0.12 or later, any of which builds there whatever release this
    cad is (**Running a model**, *A Python of its own*); ``cad requirement`` prints this one's."""
    return {"failed": f"this cad ({version()}) builds in the script's own process, and reads a document in the "
                      f"command that asks; the cad that asked ({op!r}) is an earlier release, which builds in the "
                      "viewer: update its cad to 0.12 or later (`cad requirement` prints this cad's requirement), then "
                      "run it again", "earlier": True}


TEND_SECONDS = 30.0
# What sets it instead, in seconds, one at the least (``tend_seconds``): a test's computers, whose servers
# would otherwise wait half a minute for each step the tending takes.
TEND_ENV = "CAD_ENGINE_TEND_SECONDS"
# The engine's HTTP port when nothing names one (0xCAD): ``--port`` on ``cad server start`` (or a
# request's own), then ``CAD_VIEWER_PORT``, then the installation's remembered port, then this
# (``bind``). Held by another program, the engine rolls to the next free port and remembers it.
DEFAULT_PORT = 3245
# A test suite's own "default" (``default_port``), so no test binds or rolls from the machine's 3245.
DEFAULT_PORT_ENV = "CAD_VIEWER_DEFAULT_PORT"
# How many ports past a held default (or remembered) one the engine tries before any free one.
PORTS_TRIED = 64


def _note_failure(reason: str, error: OSError) -> None:
    _note(f"{reason}: {error.strerror or error}", denied=isinstance(error, PermissionError))


def _note(said: str, denied: bool = False) -> None:
    """Why this service exits failing: on its stderr and in its note beside its lock."""
    print(f"cad: {said}", file=sys.stderr)  # a foreground server's terminal; nowhere when started detached
    try:
        failure_path().write_text(json.dumps({"reason": said, "denied": denied}), encoding="utf-8")
    except OSError:
        pass  # a folder it cannot write either: the client says the service exited, and its code





def environment_port() -> int | None:
    """``CAD_VIEWER_PORT`` as a port (0: any free one), or None when it names none."""
    from cad._compat import env

    given = (env.get("CAD_VIEWER_PORT") or "").strip()
    if not given:
        return None
    try:
        port = int(given)
    except ValueError:
        raise ValueError(f"{env.named('CAD_VIEWER_PORT')}={given!r} is not a port") from None
    if not 0 <= port <= 65535:
        raise ValueError(f"{env.named('CAD_VIEWER_PORT')}={given!r} is not a port")
    return port


def default_port() -> int:
    """``DEFAULT_PORT``, or the port ``CAD_VIEWER_DEFAULT_PORT`` names (1-65535): a test's seam,
    the default it holds or frees without touching the machine's 3245."""
    from cad._compat import env

    given = (env.get(DEFAULT_PORT_ENV) or "").strip()
    return int(given) if given.isdigit() and 0 < int(given) <= 65535 else DEFAULT_PORT


def tend_seconds() -> float:
    """How often the service tends itself: ``TEND_SECONDS``, or what ``CAD_ENGINE_TEND_SECONDS`` names, one second at
    the least (a test's computers)."""
    try:
        return max(1.0, float(os.environ[TEND_ENV]))
    except (KeyError, ValueError):
        return TEND_SECONDS


def catch_up_seconds() -> float:
    """How long the server waits after its start before the plugin first catches up (``plugin_catch_up.START_SECONDS``,
    two tendings), in step with its tending where a test's computer sets that (``CAD_ENGINE_TEND_SECONDS``): as many of
    its own tendings."""
    from cad._update.plugin_catch_up import START_SECONDS

    return START_SECONDS * tend_seconds() / TEND_SECONDS


def _held(error: OSError) -> bool:
    """Whether a bind failed because the port is someone else's (in use, or reserved on Windows)."""
    import errno

    return error.errno in (errno.EADDRINUSE, errno.EACCES) or getattr(error, "winerror", None) in (10048, 10013)


def _answers(host: str, port: int) -> bool:
    """Whether something already listens at ``port`` where a client of ``host`` reaches it: a
    listener on every interface lets a loopback bind through on macOS, and would take its traffic."""
    from cad._engine.serve import reachable_host

    try:
        socket.create_connection((reachable_host(host).strip("[]"), port), timeout=0.5).close()
    except OSError:
        return False
    return True


def _bind_host(host: str | None) -> str | None:
    """``host`` (``--host``) as a socket binds it: an IPv6 address bare, as ``[::1]`` writes it in a URL's brackets."""
    return host[1:-1] if host and host.startswith("[") and host.endswith("]") else host


def _binds_as(host: str, server: Any) -> bool:
    """Whether a listener asked for on ``host`` (``--host``) is ``server``'s, by the address its socket took: the
    same address however it is named -- ``localhost`` binds as ``127.0.0.1``, ``[::1]`` as ``::1`` --, of the family
    the listener takes for it (``handler.CadHTTPServer``: IPv6 for an address with a ``:``)."""
    host, bound = _bind_host(host) or "", server.http.server_address[0]
    if host == bound:
        return True
    try:
        found = socket.getaddrinfo(host, None, socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
        return ipaddress.ip_address(found[0][4][0]) == ipaddress.ip_address(bound)
    except (OSError, ValueError, IndexError):
        return False  # a name with no address here, or none to compare: another bind


class PortHeld(ValueError):
    """The engine's port is another process's (``bind``): ``who`` holds it, in words. A port named
    (``--port``, ``CAD_VIEWER_PORT``) is refused in one line that names the holder; the default
    or remembered one is rolled from."""

    def __init__(self, said: str, who: str) -> None:
        super().__init__(said)
        self.who = who


def bind(host: str, asked: int | None, listen: Callable[[int, str], Any]) -> tuple[Any, dict[str, Any]]:
    """The engine's HTTP server, listening, and where its port came from. ``listen(port, token)``
    makes it. A port named -- ``asked`` (``--port``, or the switch's: the port the engine before it
    served), else ``CAD_VIEWER_PORT`` -- is taken or refused by name (``PortHeld``). Else the
    device's port: 3245 (``DEFAULT_PORT``) when it is free, else the port it remembers, else the one it
    rolls to (``_installation_port``). Another process on it -- another engine, 0.8's among them,
    whatever it is -- is asked nothing: a port named is refused, naming it, and the device's port is
    rolled from (``_listen``). The page token is the user's (``state.TOKEN``), one for every engine,
    made by the first to start (``_new_token``); one there that cannot be read is refused by name, and
    nothing is served.

    ``where``: ``source`` (``--port``, ``CAD_VIEWER_PORT``, ``default`` or ``rolled``), for a
    rolled port ``because`` (who holds 3245), and ``notice``, the line this start says once: a move of
    its port (a roll, or the return to 3245)."""
    from cad._state import folder as state

    held = state.current()
    record = held.engine(NAME)
    token = held.token() or _new_token(held)
    remembered = record.get("port")
    if asked is not None:
        server, where = _listen(host, asked, "--port", token, listen), {"source": "--port"}
    elif (named := environment_port()) is not None:
        # Where the port came from, by the word every release's command knows (the answer's ``portSource``).
        server, where = _listen(host, named, "CAD_ENGINE_PORT", token, listen), {"source": "CAD_ENGINE_PORT"}
    else:
        server, where = _installation_port(host, remembered, token, listen)
        remembered = server.port if where["source"] == "rolled" else None
    kept = {"port": remembered} if remembered else {}
    if kept != record:
        try:
            held.put_engine(NAME, kept)
        except OSError:
            pass  # a state folder it cannot write: this start's links work, the next start's are new
    return server, where


def _new_token(held: Any) -> str:
    """A new page token, made the user's (``state.TOKEN``): made only where there is none
    (``State.make_token``), so of two engines starting at once one makes it and the other serves the one it
    reads. One that is there but cannot be read is refused by name (``State.token``), never replaced."""
    token = secrets.token_urlsafe(32)
    for _attempt in range(3):
        try:
            if held.make_token(token):
                return token
        except OSError:
            return token  # a state folder it cannot write: this start's links work, the next start's are new
        found = held.token()  # another engine's, made first
        if found is not None:
            return found
    return token  # made and removed again, each time it was read: this start's links work


def _installation_port(host: str, remembered: int | None, token: str,
                       listen: Callable[[int, str], Any]) -> tuple[Any, dict[str, Any]]:
    """The server on the device's own port, and where it came from (``bind``): 3245 when it is free (a
    remembered other port forgotten: the one time a link changes), else the remembered port, else --
    that one held too -- the next free port, ``PORTS_TRIED`` above it and then any (``_roll``),
    remembered from then on."""
    default = default_port()
    first = remembered or default
    if first != default:
        server = _free(host, default, token, listen)
        if server is not None:
            return server, {"source": "default",
                            "notice": f"back on the default port {default}: links made on {first} no longer work"}
    try:
        server = _listen(host, first, "default", token, listen)
    except PortHeld as refusal:
        server = _roll(host, first, token, listen)
        return server, {"source": "rolled", "because": refusal.who if first == default else _who(default),
                        "notice": f"the viewer serves on port {server.port} and keeps it for its links: {first} "
                                  f"is in use by {refusal.who}"}
    if first == default:
        return server, {"source": "default"}
    return server, {"source": "rolled", "because": _who(default)}


def _free(host: str, port: int, token: str, listen: Callable[[int, str], Any]) -> Any:
    """``listen(port, token)`` when nothing holds ``port``, else None."""
    if _answers(host, port):  # a listener on every interface lets a loopback bind through
        return None
    try:
        return listen(port, token)
    except OSError as error:
        if not _held(error):
            raise ValueError(f"cannot listen on {host}:{port}: {error.strerror or error}") from None
    return None


def _roll(host: str, held: int, token: str, listen: Callable[[int, str], Any]) -> Any:
    """The server on the first free port past ``held``, ``PORTS_TRIED`` at most, else on any."""
    for port in range(held + 1, min(held + 1 + PORTS_TRIED, 65536)):
        server = _free(host, port, token, listen)
        if server is not None:
            return server
    try:
        return listen(0, token)
    except OSError as error:
        raise ValueError(f"cannot listen on {host}: {error.strerror or error}") from None


def _listen(host: str, port: int, source: str, token: str, listen: Callable[[int, str], Any]) -> Any:
    """``listen(port, token)``, or ``PortHeld`` naming the process that holds ``port`` (``_holder``): no
    other process is asked anything, another engine -- 0.8's among them -- no more than any program."""
    import errno

    try:
        if port and _answers(host, port):  # a listener on every interface lets a loopback bind through
            raise OSError(errno.EADDRINUSE, os.strerror(errno.EADDRINUSE))
        return listen(port, token)
    except OSError as error:
        if not port or not _held(error):
            raise ValueError(f"cannot listen on {host}:{port}: {error.strerror or error}") from None
    raise _holder(port, source)


def _holder(port: int, source: str) -> PortHeld:
    """``port`` refused, naming who holds it as the system names it (``_who``) and what to do about it.
    ``source``: where the port came from (``bind``), which says how to name another."""
    other = "pass another --port" if source == "--port" else "start the viewer with another CAD_VIEWER_PORT"
    who = _who(port)
    return PortHeld(f"port {port} is held by {who}: stop it, or {other}", who)


def _who(port: int) -> str:
    """Who holds ``port``, in words, as the system names it (``port_holder``): another cad viewer, of any release, by
    its command line (``_CADGEN``), else its name and pid, else another process."""
    from cad._update.launch import COMMAND

    pid, name, command = port_holder(port)
    if pid is None:
        return "another process"
    return f"another {COMMAND} viewer ({name}, pid {pid})" if _CADGEN.search(command or "") else f"{name or 'a process'} (pid {pid})"


# A command line that runs a server's engine or viewer, this release's or an earlier one's: ``-m cad._cli…`` or
# ``-m cad._viewer…``, an earlier release's ``-m cad_server.…`` or ``-m cadgen.…``, or the command's -- ``cad``, an earlier release's ``cadgen`` -- ``viewer``, ``server`` or
# ``mcp``.
_CADGEN = re.compile(r"(-m\s+(cad_server|cadgen|cad\._cli|cad\._viewer)(\.\w+)*|[/\\](cad|cadgen)(\.exe)?\s+(viewer|server|mcp))(\s|$)")


def port_holder(port: int) -> tuple[int | None, str | None, str | None]:
    """The process listening on TCP ``port`` here, as the system names it: its pid, its name and
    its command line, each None where the system does not say (another user's process, a tool
    missing). macOS and the BSDs ask ``lsof``; Linux reads ``/proc``; Windows asks ``netstat``."""
    try:
        if sys.platform.startswith("linux"):
            return _proc_holder(port)
        if WINDOWS:
            return _netstat_holder(port)
        return _lsof_holder(port)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, None, None


def _lsof_holder(port: int) -> tuple[int | None, str | None, str | None]:
    import shutil

    lsof = shutil.which("lsof") or ("/usr/sbin/lsof" if os.path.exists("/usr/sbin/lsof") else None)
    if lsof is None:
        return None, None, None
    said = subprocess.run([lsof, "-nP", "+c", "0", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpc"], capture_output=True,
                          text=True, timeout=5).stdout
    pid = name = None
    for line in said.splitlines():
        if line.startswith("p") and pid is None:
            pid = int(line[1:])
        elif line.startswith("c") and name is None:
            name = line[1:]
    if pid is None:
        return None, None, None
    command = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True,
                             timeout=5).stdout.strip()
    return pid, name, command or None


def _proc_holder(port: int) -> tuple[int | None, str | None, str | None]:
    inodes = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            rows = Path(table).read_text().splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            fields = row.split()
            if len(fields) > 9 and fields[3] == "0A" and int(fields[1].rsplit(":", 1)[1], 16) == port:
                inodes.add(f"socket:[{fields[9]}]")
    if not inodes:
        return None, None, None
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if not any(os.readlink(fd) in inodes for fd in (entry / "fd").iterdir()):
                continue
            name = (entry / "comm").read_text().strip() or None
            command = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
        except OSError:
            continue
        return int(entry.name), name, command or None
    return None, None, None


def _console(argv: list[str]) -> str:
    """What a Windows console tool printed. Such tools write in the console's OEM code page, not
    the one ``text=True`` assumes (UTF-8 under ``PYTHONUTF8=1``), and a localized header in it
    must not end the read: ``netstat`` on a zh-TW Windows writes cp950."""
    return subprocess.run(argv, capture_output=True, encoding="oem", errors="replace", timeout=10).stdout or ""


def _netstat_holder(port: int) -> tuple[int | None, str | None, str | None]:
    said = _console(["netstat", "-ano"])  # IPv6's listeners too: one on every interface (``[::]``) holds IPv4's port
    pid = None
    for line in said.splitlines():
        fields = line.split()
        # A listener's row, in any language: TCP, its address, no peer, its state in the system's words (``LISTENING``,
        # a German Windows's ``ABHÖREN``, a state of two words), its pid.
        if len(fields) >= 5 and fields[0] == "TCP" and fields[2] in ("0.0.0.0:0", "[::]:0") \
                and fields[1].rsplit(":", 1)[-1] == str(port) and re.fullmatch(r"[0-9]+", fields[-1]):
            pid = int(fields[-1])
            break
    if pid is None:
        return None, None, None
    listed = _console(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"]).strip()
    name = listed.split('","', 1)[0].strip('"') if listed.startswith('"') else None
    return pid, name, None


def rotate_token(told: Callable[[str], None] = lambda _line: None) -> str:
    """Replace the user's page token (``cad server --rotate-token``): every link and browser session made before
    stops working, at once. The new token is written into the state folder (an ``OSError`` there is the command's
    failure), and the server running is told to take it now (``{"op": "token"}``, ``Service.retoken``); one that
    cannot be told -- a server of 0.11.11 or earlier, which reads its token only as it starts -- is said through
    ``told``. The new token."""
    from cad._engine.client import request
    from cad._state import folder as state

    token = secrets.token_urlsafe(32)
    state.current().put_token(token)
    answer = request({"op": "token"}, start=False)
    if answer is not None and not answer.get("ok"):
        told("the viewer that runs still admits the token before until it stops (`cad stop`); it reads the "
             "new one as it starts again")
    return token


def switch_auto_update(request: dict[str, Any]) -> dict[str, Any]:
    """cad's own update switched by the server (``{"op": "auto_update", "on"}``: ``cad update auto on|off`` where a
    server runs), which keeps the switch in the state folder as the command would (``auto_update.change``), so a shell
    whose sandbox may not write that folder (an agent app's) needs no permission: ``{"ok": true, "switches"}``, or
    ``{"failed"}`` in one line. Whether the cad that asked may turn it on (a global install) is that command's to
    judge, for the cad it runs from. What else an earlier release's command sends is not read."""
    from cad._update import auto as auto_update

    on = request.get("on")
    if type(on) is not bool:
        return {"failed": "not a switch of cad's own update: on is true or false"}
    try:
        return {"ok": True, "switches": auto_update.change(on)}
    except OSError as error:
        return {"failed": str(error)}


def switch_plugin(request: dict[str, Any]) -> dict[str, Any]:
    """Whether the server runs ``cad plugin install`` once where cad is newer than the release it is up to date for
    (``plugin_catch_up``), switched by the server (``{"op": "plugin_auto_update", "on", "release", "note"}``: ``cad
    plugin update auto on|off`` where a server runs; ``release``, the asking cad's, which turning it on takes the plugin
    as up to date for; this server's where it names none; ``"note": false``, nothing taken as up to date: the install
    command that turns it on is ending its run badly, or the cad that asks is no global install), as ``switch_auto_update`` keeps
    its own: ``{"ok": true, "on"}``, or ``{"failed"}`` in one line."""
    from cad._update import auto as auto_update

    on = request.get("on")
    if type(on) is not bool:
        return {"failed": "not a switch: on is true or false"}
    asking = request.get("release")
    try:
        return {"ok": True, "on": auto_update.change_plugin(on, asking if isinstance(asking, str) else None,
                                                            note=request.get("note") is not False)}
    except OSError as error:
        return {"failed": str(error)}



# The requests that serve (``Service.serve``: the HTTP server bound on the first), each counted busy
# while it is underway (``Service.handle``).
SERVING = frozenset({"serve", "viewer", "http", "warm"})
# The requests that are no command's, which the last command's time (``Service.worked``) never counts
# (``Service.ended``): who answers, a page token read again, an app's hold, cad's own update or the plugin's switched,
# cad's update asked for (``cad update``, and its looks while it waits), what sharing keeps written for ``cad push``,
# a file deleted or a project un-listed for ``cad delete``, or whether a page shows a document (``cad mcp``'s ask). Besides
# these, any request marked ``internal`` (what one server asks another) and an ``http`` that names a port (an updater
# handing the pages' port on, 0.11.10's among them) are not counted either.
UNCOUNTED = frozenset({"pid", "token", "hold", "auto_update", "plugin_auto_update", "update", "share", "delete",
                       "page"})


# --- the viewer service ----------------------------------------------------------------------------------------


class Service:
    def __init__(self, port: int | None = None) -> None:
        self.port = port  # ``cad viewer --port``/``cad server start --port``: the HTTP port it must take, or None
        self.port_source = ""  # where the HTTP port it took came from (``bind``)
        self.port_because = ""  # a rolled port: who holds the default one
        self.port_notice = ""  # a start that moved the port: the line it says, once (``bind``)
        self.unsaid = ""  # what the bind says (that, and one off loopback: ``_exposure``) where no request bound it
        self.refusal: PortHeld | None = None  # its named port held by another process: it stops (``serve``)
        self.born = time.time()
        # What the library's first read carried of an earlier release's records (``library.Library.migrate``).
        self.carried: dict[str, Any] | None = None
        self.last = time.monotonic()
        self.busy = 0
        self.busy_lock = threading.Lock()
        # When the last command ended (monotonic): any request through a door but the service's own asks
        # (``ended``), an agent's tool call (``stamp``). BRIDGE-ONLY: the bridge's part of the tending waits for a
        # quiet moment by it (``tend``).
        self.worked = self.began = self.last
        self.stopping = threading.Event()
        # The connections that hold it (``hold``: an agent host's MCP server, while the host runs).
        self.holders = 0
        # Draining for the update of 0.11.11 and earlier (``drain``): it stops once nothing is in flight.
        self.draining = False
        self.listener: socket.socket | None = None  # on Windows, the port clients reach it by
        self.hosts: dict[str, int] = {}  # the holders per agent host they serve (``hold``)
        self.door = None  # on POSIX, the door clients reach it by (``door.Door``)
        # Where clients reach it (its door; on Windows its port file) and that file's identity (``reached_by``).
        self.address: Path | None = None
        self.address_id: tuple[int, int] | None = None
        self.server = None
        # The listeners of the HTTP application beside the server's own (``serve``): a port asked for while it served
        # on another -- the one an updater hands on, which pages were on --, and the one it served on before.
        self.listeners: list[Any] = []
        self.token = secrets.token_hex(16) if WINDOWS else ""
        self.serving = threading.Lock()
        from cad._viewer.live import LIVE

        # The models live workers hold, read from the record (``engine.live``), and a page's previews of them.
        self.live = LIVE
        self.previews: Any = None
        # BRIDGE-ONLY: the install command's one run this server may owe (``install_script.Carrier``), and the bridge's
        # part of the tending (``cli.setup.Tending``).
        from cad._compat.bridge.install_script import Carrier
        from cad._compat.bridge.setup import Tending

        self.handover = Carrier(time.monotonic())
        self.bridge = Tending()
        # The install command's one run where cad is newer than the release it is up to date for
        # (``plugin_catch_up``), held while it runs; none asked for until a short while after this start.
        from cad._update.plugin_catch_up import Catcher

        self.catching = Catcher(self.began, wait=catch_up_seconds())
        self.tidied = False  # whether it has tidied what cad's update leaves: once, as it starts (``caught_up``)

    def touch(self) -> None:
        self.last = time.monotonic()

    def stamp(self) -> None:
        """A command just ended (``worked``): every request through a door but the service's own asks (``ended``),
        and every agent's tool call (the CAD app's ``mcp.http.Sessions``)."""
        with self.busy_lock:
            self.worked = time.monotonic()

    def ended(self, request: dict[str, Any]) -> None:
        """A request through a door answered: stamped (``stamp``) unless it is no command's -- one of ``UNCOUNTED``,
        one marked ``internal``, or an ``http`` naming a port (an updater handing the pages' port on)."""
        op = request.get("op")
        if op in UNCOUNTED or request.get("internal") is True or (op == "http" and request.get("port")):
            return
        self.stamp()

    def hold(self, reader: Any, send: Callable[[dict[str, Any]], None], host: Any = None, holder: Any = None) -> None:
        """A hold on the service (``{"op": "hold", "host": ..., "holder": ...}``): answered, then kept until its
        client goes (its end of file), and counted in ``status`` (``holders``). ``host``, the agent host the holder
        serves, is counted in ``status`` (``hosts``). ``holder``, the name an MCP server holds with and opens its
        sessions under: once its client is gone, those sessions end (``serve.Server.on_hold_end``)."""
        host = host if isinstance(host, str) and 0 < len(host) <= 64 else None
        holder = holder if isinstance(holder, str) and 0 < len(holder) <= 64 else None
        with self.busy_lock:
            self.holders += 1
            if host:
                self.hosts[host] = self.hosts.get(host, 0) + 1
        try:
            send({"ok": True})
            while reader.read(4096):
                pass  # a holder says nothing more: whatever it sends is read and dropped
        finally:
            with self.busy_lock:
                self.holders -= 1
                if host:
                    self.hosts[host] -= 1
                    if not self.hosts[host]:
                        del self.hosts[host]
            server = self.server
            if holder and server is not None:
                try:
                    server.on_hold_end(holder)
                except Exception:  # noqa: BLE001 - what the sessions could not end, their idle hour ends
                    pass
            self.touch()

    def _made(self, port: int, token: str, host: str) -> Any:
        from cad._engine.serve import Server

        # The pages read their documents themselves: the server reads, meshes and holds none.
        return Server(port=port, touch=self.touch, host=host, http_factory=HTTP_FACTORY, token=token)

    def serve(self, request: dict[str, Any]) -> Any:
        """The service's server of pages, started on the first request that needs one."""
        with self.serving:
            if self.refusal is not None:
                raise self.refusal  # stopping: its port is another's
            if self.server is None:
                host = _bind_host(request.get("host")) or "127.0.0.1"
                try:
                    self.server, where = bind(host, int(request["port"]) if request.get("port") else self.port,
                                              lambda port, token: self._made(port, token, host))
                except PortHeld as refusal:
                    if request.get("port") and request.get("op") == "http":
                        # An updater handing the pages' port on (``{"op": "http", "port"}``: 0.11.10's helper) to a
                        # service that serves none yet, the port still held: bound as if no port were asked, and
                        # answered with that address, never ``failed``, which 0.11.10's helper answers by stopping it.
                        self.server, where = bind(host, self.port, lambda port, token: self._made(port, token, host))
                    elif request.get("port"):
                        raise  # the request's own port (``cad viewer --port``): that request is refused
                    else:
                        # A service whose own port is held (``--port``, ``CAD_VIEWER_PORT``) can never serve: it says
                        # why and stops, once the request that found it has its answer (``_serve``).
                        self.refusal = refusal
                        _note(str(refusal))
                        raise
                self.port_source, self.port_because = where["source"], where.get("because", "")
                self.port_notice = where.get("notice", "")
                said = "\n".join(line for line in (self.port_notice, _exposure(self.server)) if line)
                if said and request.get("op"):
                    request["_notice"] = said  # said by the client whose request bound it (``_serve``)
                elif said:
                    self.unsaid = said  # bound as it started: said by the next launch or build
                from cad._viewer.live import served

                # A model's parameters as its live worker recorded them, a page's look at other values of them, and a
                # document a page watches keeping its live worker (``engine.live.served``).
                self.previews = served(self.server, self.live)
                # The viewer's update button: ``cad update``, asked from the page (``update``).
                self.server.update = lambda begin=True: self.update({"op": "update", **({} if begin else {"begin": False})})
                application = getattr(self.server.http, "app", None)
                if application is not None:
                    application.worked = self.stamp  # an agent's tool call is a command too (``mcp.http.Sessions``)
                self.server.start()
            elif request.get("port") and int(request["port"]) != self.server.port and request.get("op") == "http" \
                    and not (request.get("host") and not _binds_as(request["host"], self.server)):
                self._take_port(int(request["port"]))  # an updater handing the pages' port on
            elif ((request.get("port") and int(request["port"]) != self.server.port)
                  or (request.get("host") and not _binds_as(request["host"], self.server))):
                raise ValueError("the viewer already serves another host/port; stop it (`cad stop`) before changing "
                                 "its bind")
            server = self.server
        return server

    def resume(self, port: int) -> bool:
        """Pages served at once on ``port``, where the server this one replaced served them (``resumed``), with the
        user's page token, so a page open in a browser reconnects by itself. Where ``port`` cannot be taken (another
        process took it), nothing is bound -- the engine binds on the first request that serves, as any start does --
        and its log says why. Whether it was."""
        try:
            self.serve({"port": port})
        except Exception as error:  # noqa: BLE001 - a start never fails for it: it runs as one with no pages before
            print(f"cad: pages were on port {port} before this viewer started, and are not served there again: {error}",
                  file=sys.stderr, flush=True)
            return False
        self.port_source = "handed"
        return True

    def _take_port(self, port: int) -> None:
        """Under ``serving``, the server serving pages on another port already: ``port`` taken too, a second listener
        of the same application with the same page token, and made the server's own from now on -- what ``status``
        says, the port the next start comes back to (the engine's record) and the one a later update hands on --,
        the port it served on before kept as well, so a page open on either works. That is what an updater asks
        (``{"op": "http", "port"}``: 0.11.10's switch helper through the flat door, the bridge taking a server of
        0.11.10's place): the port pages were on before the update, which they reload into. Where ``port`` cannot be taken (another process holds it, 0.11.10's own server still among
        them), the ask is answered with the address the server serves (never ``failed``: 0.11.10's helper would stop
        the server for it). Any other request naming another port (``cad viewer --port``) is refused as before."""
        server = self.server
        host = server.http.server_address[0]
        listener = next((each for each in self.listeners if each.server_address[1] == port), None)
        if listener is None:
            try:
                if _answers(host, port):  # a listener on every interface lets a loopback bind through
                    import errno

                    raise OSError(errno.EADDRINUSE, os.strerror(errno.EADDRINUSE))
                listener = ALSO_FACTORY(server, host, port)
            except OSError as error:
                print(f"cad: pages stay on port {server.port}: port {port} cannot be taken too "
                      f"({error.strerror or error})", file=sys.stderr, flush=True)
                return
        else:
            self.listeners.remove(listener)
        from cad._engine.serve import reachable_host

        self.listeners.append(server.http)
        server.http, server.port = listener, port
        server.url = f"http://{reachable_host(host)}:{port}"
        default = getattr(getattr(listener, "app", None), "_default", None)
        if default is not None:
            default.port = port
        self.port_source, self.port_because, self.port_notice = "handed", "", ""
        from cad._state import folder as state

        try:  # the port pages were on, which the next start comes back to: none kept for the default
            state.current().put_engine(NAME, {} if port == default_port() else {"port": port})
        except OSError:
            pass

    def handle(self, request: dict[str, Any], send: Callable[[dict[str, Any]], None]) -> None:
        """One request, answered through ``send``. One that serves -- binding the HTTP server, a launch -- counts in
        ``status``'s ``busy`` until it is answered: a drain waits for it (``drain``)."""
        if request.get("op") not in SERVING:
            return self._handle(request, send)
        with self.busy_lock:
            self.busy += 1
        try:
            self._handle(request, send)
        finally:
            with self.busy_lock:
                self.busy -= 1
                self.worked = time.monotonic()
            self.touch()

    def _located(self, named: str) -> Path:
        """The file a ``serve`` request names: a path, or a document id the viewer finds a file for (``locate``:
        a live worker's ``.xbf``, a build's, the library's, a project's). ``serve.NotHeld`` for an id that names
        none."""
        from cad._engine.serve import NotHeld

        if not is_id(named):
            return Path(named)
        server = self.server
        found = server.locate(named) if server is not None else None
        if found is None:
            raise NotHeld(f"no document {named} is held")
        return Path(found)

    def _handle(self, request: dict[str, Any], send: Callable[[dict[str, Any]], None]) -> None:
        self.touch()
        op = request.get("op")
        if op in OLD_OPS:
            send(EARLIER(op))
        elif op == "serve":
            server = self.serve(request)
            named = str(request["path"])
            try:
                ident = server.add(self._located(named))
            except Exception as error:  # noqa: BLE001
                from cad._engine.serve import NotHeld

                send({"failed": str(error), **failed_type(error)} if isinstance(error, NotHeld) else
                     {"failed": f"cannot serve {named}: {error}"})
                return
            app = getattr(server.http, "app", None)
            token = app.token if app is not None else ""
            link = f"?token={app.link()}" if app is not None else ""
            from .pages import document_page

            send({"ok": True, "url": f"{server.url}{document_page(ident)}{link}", "doc": ident, "token": token,
                  "port": server.port})
        elif op in ("viewer", "http"):
            server = self.serve(request)
            application = getattr(server.http, "app", None)
            if application is None:
                send({"failed": "this viewer has no application host"})
            else:
                send(application.launch(request) if op == "viewer" else application.endpoint())
        elif op == "warm":
            # An earlier release's `cad viewer` asks it at its launch: the server of pages started, nothing more.
            self.serve(request)
            send({"ok": True})
        elif op == "status":
            send(self.status())
        elif op == "page":
            # Whether a browser page of this viewer shows a document (``serve.Server.in_page``), asked by a process that
            # serves the CAD app (``cad mcp``) before it opens one, and, with ``opening``, that it opened a browser on
            # one (``page_opening``): ``{"ok": true, "shown"}``. The viewer's pages are this service's alone.
            server, document = self.server, request.get("document")
            if server is None or not isinstance(document, str):
                send({"ok": True, "shown": False})
            else:
                if request.get("opening") is True:
                    server.page_opening(document)
                send({"ok": True, "shown": server.in_page(document)})
        elif op == "pid":
            send({"ok": True, "pid": os.getpid()})  # who answers
        elif op == "token":
            # ``cad viewer --rotate-token`` (``rotate_token``): the page token read again, taken at once.
            send(self.retoken())
        elif op == "auto_update":
            send(switch_auto_update(request))
        elif op == "plugin_auto_update":
            send(switch_plugin(request))
        elif op == "share":
            # What ``cad push`` and ``cad clone`` keep -- the agreement, the setting, a push or a clone in its file's
            # entry of the library -- written for them, as a switch is (``switch_auto_update``): a sandboxed shell may
            # not write the state folder.
            from cad._share import sharing

            send(sharing.answer(request))
        elif op == "delete":
            # What ``cad delete`` deletes -- a file the home lists, with its entry of the library and what the cache
            # keeps of it -- or un-lists, a project, done for it, as a push is kept for ``cad push``, and said to
            # every page at once.
            from .home import answer as deleted

            send(deleted(request, getattr(self.server, "watcher", None)))
        elif op == "update":
            send(self.update(request))
        elif op == "stop":
            # ``drain``: the switch of 0.11.11 and earlier, which waits for what is in flight; else at once (``cad
            # stop``, and cad's own update as it switches releases).
            send({"ok": True, "draining": True} if request.get("drain") else {"ok": True})
            if request.get("drain"):
                self.drain()
            else:
                self.stopping.set()
        else:
            send({"failed": f"unknown request {op!r}"})

    def update(self, request: dict[str, Any]) -> dict[str, Any]:
        """``cad update`` (``{"op": "update"}``):
        judged (``auto_update.asked``: PyPI asked now, this request's thread waiting), then, where a newer release is out
        or PyPI could not say, the attempt underway joined, or the update begun
        at once (``auto_update.begin``), whatever the switch says: it stops this server at once, whatever is in
        flight, and upgrades cad in place. ``pid``: the ``cad update`` that asks,
        which the switch leaves running (``auto_update.spared``). ``{"ok": true, "updating", "from", "since"}``
        (``updating``: the release it is for, or null; ``since``: when the attempt that serves it began), else what
        ``asked`` answers, or
        ``{"failed"}`` where it could not begin. ``{"op": "update", "begin": false}`` begins nothing: ``{"ok": true,
        "version", "last", "waiting": null}``, this release and the last attempt (``auto_update.last``), which ``cad
        update`` asks while it waits (``waiting``: what the releases before this one say of an update not begun yet;
        none waits here)."""
        from cad._update import auto as auto_update

        if request.get("begin") is False:
            return {"ok": True, "version": auto_update._version(), "last": auto_update.last(), "waiting": None}
        judged = auto_update.asked()
        if "updating" not in judged:
            return judged
        pid = request.get("pid")
        found = auto_update.begin(judged["updating"], waiting=pid if type(pid) is int and pid > 0 else None)
        if found is None:
            return {"failed": f"the update could not begin, so cad {judged['from']} stays as it is"}
        named = "the newest release" if found["release"] == auto_update.LATEST else f"cad {found['release']}"
        if found.get("outcome") == "underway":  # else uv could not build it, and the attempt has ended
            print(f"cad: updating cad to {named}, as `cad update` asked: this viewer stops, what is in flight with "
                  "it, and the next starts", file=sys.stderr, flush=True)
        return {**judged, "updating": found["release"], "since": found["at"]}

    def retoken(self) -> dict[str, Any]:
        """The user's page token read again from this server's data (``{"op": "token"}``, which ``cad server
        --rotate-token`` asks every running server once it has written the new one: ``rotate_token``) and taken at
        once by its HTTP application, every listener of it: a link or a browser session signed with the one before
        is refused from now on. A server serving nothing yet takes it as it binds (``bind``). ``ValueError`` for a
        token there that cannot be read (``State.token``)."""
        from cad._state import folder as state

        token = state.current().token()
        if not token:
            return {"failed": "this viewer keeps no page token to read again"}
        with self.serving:
            server = self.server
            if server is not None:
                server.token = token
                application = getattr(server.http, "app", None)
                if application is not None:
                    application.retoken(token)
        return {"ok": True}

    def status(self) -> dict[str, Any]:
        """The service (its pid, release, how long it has run and been idle, its holds, what it serves and its
        sessions, and how many of its pages are in view, ``visible``) and the live workers as the record lists them
        (``engine.live.LiveModels.models``)."""
        now = time.monotonic()
        server = self.server
        return {"ok": True, "pid": os.getpid(), "version": version(), "installation": installation(),
                "up": round(time.time() - self.born, 1), "idle": round(now - self.last, 1),
                "holders": self.holders, "hosts": dict(self.hosts), "busy": self.busy, "prefix": sys.prefix,
                "watched": 0 if server is None else len(server.watched()),
                "visible": _visible(server),
                "active": server is not None and bool(server.clients_active()),
                "serving": None if server is None else {"url": server.url, "port": server.port,
                                                        "bind": server.http.server_address[0],
                                                        "portSource": self.port_source,
                                                        "portBecause": self.port_because,
                                                        "portNotice": "\n".join(line for line in (
                                                            self.port_notice, _exposure(server)) if line),
                                                        "defaultPort": default_port(),
                                                        "also": [each.server_address[1] for each in self.listeners],
                                                        "documents": server.listing(every=True),
                                                        "memory": server.memory()},
                "workers": self.live.models(),
                "library": self.carried if self.carried and any(self.carried.values()) else None,
                "base": _making().status(),
                "sessions": (server.http.app.sessions() if server is not None and hasattr(server.http, "app")
                             else [])}

    def watch(self) -> None:
        seconds = tend_seconds()
        _check()
        self.caught_up(starting=True)  # nothing has run
        while not self.stopping.wait(seconds):
            self.tend()

    def caught_up(self, *, starting: bool = False) -> None:
        """What follows cad's own update, at the server's start and at every tending (``tend``), whatever is in flight
        -- each part minds only its own: at the start, an attempt whose worker ended before it said so though the
        release it was for, this one, is installed, kept as ``installed`` (``auto_update.settle``); where no attempt is
        underway, on Windows each ``cad.exe`` an update moved
        aside and could not remove then (``auto_update.tidy``), the cache's environments made for another release
        and the release folders of 0.11.11 and earlier, as ``cad cache prune`` removes them, quietly (``base.tidy``,
        ``releases.tidy``: never one a process runs from, never this release's), once for each server: as it starts,
        or, where the update that started it is still underway then, at the first tending after it has ended (what is
        in use at that moment waits for the next start); at the start, what a
        start outside a Windows app package that crashed left in the state folder (``places.tidy_handoff``); the
        install command run once where cad is newer than the release it is up to date for and the person's switch
        says so (``plugin_catch_up``: never in the first ``catch_up_seconds`` of the server, nor while a run holds its
        lock), then the last update attempt counted once, where it ended and nothing it waits for is underway
        (``auto_update.report``). Never on a server that stops; never fails the server."""
        if self.draining or self.stopping.is_set():
            return
        told = lambda line: print(f"cad: {line}", file=sys.stderr, flush=True)  # noqa: E731
        try:
            from cad._update import auto as auto_update
            from cad._envs import base
            from cad._compat.bridge import releases

            if starting:
                auto_update.settle()
            if not self.tidied and auto_update.underway() is None:
                self.tidied = True
                auto_update.tidy()
                base.tidy()
                releases.tidy()
            if starting:
                _places.tidy_handoff()
            self.catching.tend(told)
            auto_update.report()
        except Exception as error:  # noqa: BLE001 - the engine's tending never fails for what follows an update
            told(f"what follows cad's update could not be looked after: {type(error).__name__}: {error}")

    def reached_by(self, address: Path) -> None:
        """Clients reach this engine at ``address`` from now on (``tend`` watches it)."""
        self.address, self.address_id = address, _identity(address)


    def tend(self) -> None:
        """What the service looks after, each ``TEND_SECONDS``: never the process, and nothing by how long anything
        has been idle. A killed client's pipes are swept, and the record's dead workers (``record.sweep``); a page's
        previews nobody read for a while dropped (``engine.live.Previews``); telemetry's spool handed to a sender once
        it has waited a window (``_send_counts``); the hourly check for a newer release started where it is due
        (``update_check.begin``: detached, and where an update is due it begins it, which waits for no page to be in
        view before it restarts this service); then, BRIDGE-ONLY, the install command run once where it is
        owed for a computer a shipped updater brought (``install_script.Carrier``), and the bridge's part
        (``cli.setup.Tending``, where nothing is in flight and no command has run for ``setup.QUIET_SECONDS``); then
        what follows cad's update (``caught_up``). The service stops on ``stop``, a terminate, another installation's
        retiring it (``bind``), and here when its door is gone (its folder removed, a temporary folder cleaned up)
        or another's: no one can reach it, so it stops as ``stop`` does."""
        if self.address is not None and _identity(self.address) != self.address_id:
            self.stopping.set()
            return
        if self.door is not None:
            self.door.sweep()
        try:
            from cad._engine import record

            record.sweep()
        except OSError:
            pass
        if self.previews is not None:
            self.previews.expire()
        _send_counts()
        if self.draining or self.stopping.is_set():
            return
        from cad._compat.bridge import setup

        _check()
        told = lambda line: print(f"cad: {line}", file=sys.stderr, flush=True)  # noqa: E731
        # BRIDGE-ONLY: the bridge's moment, by what is in flight and the last command (``worked``).
        quiet = not self.working() and (self.worked == self.began
                                        or time.monotonic() - self.worked >= setup.QUIET_SECONDS)
        try:
            self.handover.tend(version(), told)
            self.bridge.tend(version(), told, quiet=quiet)
        except Exception as error:  # noqa: BLE001 - the tending never fails for the install command
            told(f"the install command's run could not be looked after: {type(error).__name__}: {error}")
        self.caught_up()

    def working(self) -> bool:
        """Whether anything a drain waits for is in flight (and the bridge's quiet moment): a request that serves
        (``busy``), and agents' MCP calls (``serve.Server.clients_working``). Open
        pages and held sessions are not: a page reconnects, and a session is opened again on its next request."""
        with self.busy_lock:
            if self.busy:
                return True
        server = self.server
        return server is not None and bool(server.clients_working())

    def drain(self, then: Callable[[], None] | None = None) -> None:
        """Stop once nothing is in flight (``working``), for the update of 0.11.11 and earlier (``{"op": "stop",
        "drain": true}``; cad's own update now stops it at once): in the background, so the request that asked for it
        is answered first. Its door (on Windows its port) closes once it is idle, so no new connection reaches it,
        and what came in before that is waited for too; then ``then`` and the stop. A second drain joins the first."""
        with self.busy_lock:
            if self.draining:
                return
            self.draining = True

        def wait() -> None:
            while self.working() and not self.stopping.is_set():
                time.sleep(0.05)
            if self.door is not None:
                self.door.close()
            if self.listener is not None:
                try:
                    self.listener.close()
                except OSError:
                    pass
            while self.working() and not self.stopping.is_set():
                time.sleep(0.05)
            if then is not None:
                try:
                    then()
                except Exception as error:  # noqa: BLE001 - the stop goes on: the next start is current's
                    print(f"cad: the update's switch could not start: {type(error).__name__}: {error}",
                          file=sys.stderr, flush=True)
            self.stopping.set()

        threading.Thread(target=wait, name="cad-drain", daemon=True).start()

    def shutdown(self) -> None:
        _halt()  # a making of the base under way: its uv goes with the service
        from cad._viewer import making

        making.halt()  # what a page's read had a process of the viewer's own make: it goes with the service
        self.live.stop()  # the leases its pages held: their workers go idle in their time
        for listener in self.listeners:  # the ports it serves pages on beside its own (``_take_port``)
            try:
                listener.shutdown()
                listener.server_close()
            except OSError:
                pass
        self.listeners = []
        if self.server is not None:
            self.server.stop()


def _exposure(server: Any) -> str:
    """The line a viewer service bound off loopback says (``--host``): once, to the command whose request bound it
    (``Service.serve``), and in every ``cad status`` after (``Service.status``): where it listens, and that whoever
    can reach that port there with a link or the session reads any file on this computer. Nothing on loopback."""
    address, port = server.http.server_address[:2]
    try:
        named = ipaddress.ip_address(address)
    except ValueError:
        named = None  # not an address: never loopback alone
    if named is not None and named.is_loopback:
        return ""
    where = "every network interface" if named is not None and named.is_unspecified else "not loopback alone"
    shown = f"[{address}]" if ":" in address else address
    return (f"the viewer listens on {shown}:{port}, {where}: anyone who can reach that port with a link or the "
            "session reads any file on this computer")


def _visible(server: Any) -> int:
    """How many pages the service serves are in view now: the browser pages' event sockets open on it
    (``watcher.Watcher.pages``). A page holds its socket while it is shown alone, and closes it as it is hidden
    (``@cad/core``'s ``createEventSocket``), so an open socket is a page that says it is in view; one closed, hidden
    or dropped -- a tab closed, a browser gone, a computer asleep -- is seen by the service itself, as its socket ends.
    What cad's own update waits on before it restarts the service (``auto_update_helper.quiet``)."""
    watcher = getattr(server, "watcher", None) if server is not None else None
    return int(getattr(watcher, "pages", 0) or 0)


def _check() -> None:
    """The hourly check for a newer release started where it is due (``update_check.begin``): as the service starts,
    and as it tends itself."""
    from cad._update import check as update_check

    update_check.begin()


def _send_counts() -> None:
    """The facts the workers kept counted (``engine_telemetry.drain_facts``); what they and every command counted
    sent once the spool has waited a window and no sender has started within one, as a command starts it (``telemetry_send.start_if_due``: one read of the spool's first
    line, a sender started detached, never waited on)."""
    from cad._telemetry import observers as engine_telemetry, send as telemetry_send

    engine_telemetry.drain_facts()
    telemetry_send.start_if_due()


# How long a connection to the Windows loopback port has to show its token: anyone on the machine can
# connect there, so nothing more is read, or waited for, until it has.
AUTH_SECONDS = 10.0


def _admitted(service: Service, connection: socket.socket, stream: Any) -> int | None:
    """On Windows, a connection's token shown, and the door protocol it speaks: the door's hello with
    the token where a pair's id goes (``<token> <protocol>``, ``door.hello``), greeted on the
    connection as the door greets (``door.greeting``, with this server's release). A peer without it -- a line
    that is no such hello, 0.8's client's request among them -- is refused after a line of ``door.HELLO_LIMIT`` bytes
    and ``AUTH_SECONDS`` at most, before a request is read or parsed. The protocol; None: refused."""
    import hmac

    from cad._engine import door

    if not service.token:
        return None
    token = service.token.encode("ascii")
    connection.settimeout(AUTH_SECONDS)
    line = stream.readline(door.HELLO_LIMIT)
    said = line.removesuffix(b"\n") if line.endswith(b"\n") else b""
    ident, protocol = door.hello_id(said), door.hello_protocol(said)
    if ident is None or protocol is None or not hmac.compare_digest(ident.encode("ascii"), token):
        return None
    stream.write(door.greeting(min(protocol, door.DOOR_PROTOCOL), version()))
    stream.flush()
    connection.settimeout(None)
    return protocol


def _serve(service: Service, reader: Any, writer: Any, protocol: int = DOOR_PROTOCOL,
           connection: socket.socket | None = None) -> None:
    """One connection: its request line, and every answer line the request sends. A hold keeps the
    connection until its client goes. ``protocol``: the door protocol the client's hello spoke,
    carried for the request's handling once a later protocol number changes what it may say."""
    line = reader.readline()
    if not line:
        return
    request = json.loads(line)
    if WINDOWS and request.get("token") != service.token:
        return
    lock = threading.Lock()

    def send(message: dict[str, Any]) -> None:
        if "log" not in message and set(message) != {"progress"}:
            if "_notice" in request:
                message = {**message, "notice": request.pop("_notice")}  # its answer carries it: said once
            elif service.unsaid and request.get("op") in ("build", "viewer"):
                notice, service.unsaid = service.unsaid, ""
                message = {**message, "notice": notice}
        with lock:
            writer.write((json.dumps(message, separators=(",", ":")) + "\n").encode())
            writer.flush()

    if request.get("op") == "hold":
        service.hold(reader, send, request.get("host"), request.get("holder"))
        return
    from cad._envs.base import TOLD

    # An environment this request's kernel process waits on, made meanwhile: each line of its making said to the
    # client, which says it as it comes (``base.kernel``, ``client._exchange``).
    making = TOLD.set(lambda line: send({"log": line, "stream": "making"}))
    try:
        service.handle(request, send)
    except ValueError as error:  # a request refused, in its words
        send({"failed": str(error)})
    except OSError as error:  # a failure: its words, and its type
        send({"failed": str(error), **failed_type(error)})
    finally:
        TOLD.reset(making)
        service.ended(request)  # a command's end; the server's own asks are none
        if service.refusal is not None:
            service.stopping.set()  # its answer sent: the engine whose port is another's stops


def _serve_door(service: Service, ident: str, protocol: int) -> None:
    """A connection through the door (POSIX): the hello's pair answered (``door.answer``) in the
    protocol the hello spoke, the greeting naming this server's release."""
    from cad._engine import door

    def serve(reader: Any, writer: Any) -> None:
        try:
            _serve(service, reader, writer, protocol=protocol)
        except (OSError, ValueError):
            pass  # the client went, or sent no request

    door.answer(engine_dir() / door.CLIENTS, ident, serve, protocol, version())


def _serve_connection(service: Service, connection: socket.socket) -> None:
    """A connection to the Windows loopback port: its token shown first, in its hello (``_admitted``),
    then served."""
    with connection:
        stream = connection.makefile("rwb")
        try:
            protocol = _admitted(service, connection, stream)
            if protocol is None:
                return
            _serve(service, stream, stream, protocol, connection)
        except (OSError, ValueError):
            pass
        finally:
            try:
                stream.close()
            except OSError:
                pass


def _accept(service: Service, listener: socket.socket) -> None:
    """Windows' main loop: each connection its port takes, served, until the service stops."""
    while not service.stopping.is_set():
        try:
            connection, _address = listener.accept()
        except socket.timeout:
            continue
        except OSError:
            # A drain (the update of 0.11.11 and earlier) closed the port: it starts the switch helper
            # next, on a background thread this process's exit would end, so the loop waits for the drain to stop it.
            if service.draining:
                service.stopping.wait()
            break
        connection.settimeout(None)
        threading.Thread(target=_serve_connection, args=(service, connection), daemon=True).start()


def _bind() -> socket.socket:
    """Windows' listener: a loopback port (its port file names it, and the token a client shows)."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    return server


def _can_listen() -> None:
    """Raise when this process may not listen on a loopback port, as the engine's HTTP server
    must: a sandbox that refuses sockets (macOS Seatbelt answers EPERM) would let a service make
    its door and then fail every build, so none starts there. The port is bound and let go."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", 0))  # refused where listening would be: Seatbelt refuses the bind
    finally:
        probe.close()


def let_go(held: Any, *, failed: bool = False) -> None:
    """This service's files gone as it lets go of its lock: its port file and, unless it ``failed``
    (its client reads why there), its failure note, then the lock file itself -- on POSIX removed
    while it is still held, so no service starting meanwhile can take a lock on a file that is gone
    (``lock`` takes the one the name names); on Windows, where a file open is never removed,
    once it is let go. The door is gone already (``Door.close``)."""
    _unmirror()
    for path in (port_path(), *(() if failed else (failure_path(),))):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    _drop_lock(held, lock_path())


def _mirrored() -> Path | None:
    """The port file 0.10.0's clients read on Windows (``places.appdata_engine_dir``), else None."""
    from cad._state.places import appdata_engine_dir

    folder = appdata_engine_dir()
    return folder / f"{NAME}.port" if folder is not None else None


def _mirror(port: int, token: str) -> None:
    """For one release, this engine's port file written where 0.10.0's clients look for it too, on
    Windows: a CAD app's server of 0.10.0 still running in an app not restarted since the update finds
    this engine there, and starts none of its own beside it. Never over a 0.10.0 engine's own that
    answers. Quiet: a client of this release never reads it."""
    path = _mirrored()
    if path is None:
        return
    try:
        held = int(path.read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        held = None
    if held is not None and held != port and _answers("127.0.0.1", held):
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(f"{port} {token}\n", encoding="utf-8")
        replace_atomic(temporary, path)
    except OSError:
        pass


def _unmirror() -> None:
    """The mirrored port file removed before this engine's own (``_mirror``), when it is a copy of it."""
    _unmirror_of(port_path())


def _unmirror_of(source: Path) -> None:
    """The mirrored port file removed when it is a copy of the port file ``source``."""
    path = _mirrored()
    if path is None:
        return
    try:
        if path.read_text(encoding="utf-8") == source.read_text(encoding="utf-8"):
            path.unlink()
    except OSError:
        pass


def _drop_lock(held: Any, path: Path) -> None:
    """The lock ``held`` (on ``path``) let go, and its file removed (see ``let_go``)."""
    if not WINDOWS and names(held, path):
        try:
            path.unlink()
        except OSError:
            pass
    held.close()
    if WINDOWS:
        try:
            path.unlink()
        except OSError:
            pass  # another opened it meanwhile: its file now


def _identity(path: Path) -> tuple[int, int] | None:
    """The file at ``path`` (not a link it names): its device and inode, or None when there is none."""
    try:
        found = os.lstat(path)
    except OSError:
        return None
    return found.st_dev, found.st_ino


def resumed() -> int | None:
    """The port the server before this one served pages on, as the client that stopped it noted it
    (``places.pages_path``, ``client.sweep``): read and removed by the service that holds the lock now. None where none
    was noted."""
    path = pages_path()
    try:
        port = json.loads(path.read_text(encoding="utf-8")).get("port")
    except (OSError, ValueError, AttributeError):
        port = None
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    return port if type(port) is int and 0 < port < 65536 else None


def _leaving() -> bool:
    """Whether cad's own update is switching away from this release right now (``auto_update.leaving``). Never raises:
    what cannot be told is no reason for a server not to start."""
    try:
        from cad._update import auto as auto_update

        return auto_update.leaving()
    except Exception:  # noqa: BLE001 - see above
        return False


def _say_no_native_reader() -> None:
    """An install with no native reader of kernel files said once, on the server's start (``serve.no_native_reader``,
    its library loaded in a fresh interpreter): nothing where it has one."""
    from cad._engine.serve import no_native_reader

    try:
        lacking = no_native_reader(load=True)
    except Exception:  # noqa: BLE001 - what cannot be asked is said by the reads themselves
        return
    if lacking is not None:
        print(f"cad: {lacking}", file=sys.stderr, flush=True)


def main(argv: list[str] | None = None, *, port: int | None = None, foreground: bool = False,
         rotated: bool = False) -> int:
    """Run the viewer service here. ``port``: the HTTP port it must take (``cad server start --port``, which hands a server
    it starts ``--port N`` in ``argv``, with ``--starter PID``, the command that started it, which earlier releases'
    clients pass too and nothing reads now); ``foreground`` (``cad server start --foreground``): its HTTP server bound
    before anything else, so a port another process holds fails the command at once (``bind``), and so is one started
    detached with a ``port`` (``cad server start --port``, and the one ``cad viewer --port`` starts): it exits failing,
    its note naming the holder for its starter to say. One started detached with none binds on the first request
    that serves, which may name its own port (``cad viewer --port``) -- but where
    the server it replaced served pages (``resumed``), it serves them there at once, as one in the foreground does,
    unless a port, or another address than loopback (``--host``, which ``cad viewer --host`` hands it), is named
    (``Service.resume``). The release it starts as is recorded (``started``). It starts none
    while cad's own update switches away from this release (``_leaving``): the next server is the update's to start.
    Its start never becomes an update: cad's own update begins from the hourly check (``update_check``), which this
    service starts as it starts and tends, and restarts it once no page is in view."""
    from cad._engine.serve import Pressure

    host = None
    if argv:
        from cad._cli.parser import parser

        named = parser("cad server start")
        named.add_argument("--port", type=int)
        named.add_argument("--host")  # the address ``cad viewer --host`` binds: no resumed pages on another
        named.add_argument("--starter", type=int)  # an earlier release's client names its starter: read no more
        given = named.parse_args(argv)
        port, host = given.port, given.host
    try:
        Pressure.override(os.environ)
    except ValueError as error:  # refused at the start, in its one line, before anything is held
        _note(str(error))
        return 1
    bytecode(os.environ)  # its own (``client.start`` set it), or made here: a service run in the foreground
    sys.pycache_prefix = os.environ.get("PYTHONPYCACHEPREFIX") or None
    sys.dont_write_bytecode = sys.pycache_prefix is None
    if _leaving():
        # cad's own update is between the server it stopped and the next release's: this one starts none in its
        # place, as where another service is up, and its starter waits for the server that answers (``client.start``).
        if foreground:
            print("cad: cad is updating itself, and its update starts the next release's viewer in a moment: "
                  "`cad status` says when it runs", file=sys.stderr)
        return 0
    try:
        held = lock()
    except OSError as error:
        _note_failure(f"the viewer cannot take its lock in {engine_dir()}", error)
        return 1
    if held is None:
        if foreground and rotated:  # ``cad server --rotate-token``: the server running took the new token, as asked
            print("cad: the viewer is already running, and took the new token: `cad status` says where it serves",
                  file=sys.stderr)
            return 0
        if foreground:  # said, never a silent success that serves nothing it asked
            print("cad: the viewer is already running: `cad status` says where it serves, `cad stop` stops it" + (f" (to serve on {port})" if port is not None else ""),
                  file=sys.stderr)
            return 1 if port is not None else 0
        return 0  # another service is up
    from cad._update import started

    started.note(version())
    try:
        listener = _bind() if WINDOWS else None
        if listener is not None:
            listener.listen(64)
        else:
            _can_listen()
    except OSError as error:
        _note_failure("the viewer cannot listen on a local port", error)
        let_go(held, failed=True)
        return 1
    service = Service(port=port)

    # The library read once before the engine is reachable: an earlier release's records are carried into it
    # here (``library.Library.migrate``). It never keeps the engine from starting.
    try:
        from cad._state.library import Library

        library = Library()
        library.read()
        service.carried = library.carried
    except Exception as error:  # noqa: BLE001
        print(f"cad: the library could not be read: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
    # An install with no native reader of kernel files is said once, here, as well as in each read it refuses: its
    # library loaded in a fresh interpreter (``no_native_reader``'s ``load``), beside the start, never delaying it.
    threading.Thread(target=_say_no_native_reader, name="cad-native-reader", daemon=True).start()
    pages = resumed()  # taken whatever this start does with it: the next start's is the next stop's
    try:  # a port named comes first (``--port``, else ``CAD_VIEWER_PORT``): the pages' port where it is that one
        named = port if port is not None else environment_port()
    except ValueError:
        named = -1  # a CAD_VIEWER_PORT that names no port: refused as it binds, as before
    served = (pages is not None and named in (None, pages) and host in (None, "127.0.0.1")
              and service.resume(pages))
    if (foreground or port is not None) and not served:
        # Bound now, in the foreground and wherever a port is named that it must take: one another process holds
        # fails the start, whose starter says the line, and no service is left that can never serve.
        try:
            service.serve({"host": host} if host else {})
        except ValueError as error:  # a port held (``PortHeld``, noted by ``serve``) or refused
            if not isinstance(error, PortHeld):
                _note(str(error))
            service.shutdown()
            if listener is not None:
                listener.close()
            let_go(held, failed=True)
            return 1
        if foreground:
            for said in service.unsaid.splitlines():
                print(f"cad: {said}", file=sys.stderr)  # the foreground server's terminal
                service.unsaid = ""
    if not WINDOWS:
        import signal

        # A terminate (a logout, ``kill``) stops the service as ``cad stop`` does: its
        # door and listener go with it. A client gone mid-answer is a write's BrokenPipeError.
        signal.signal(signal.SIGTERM, lambda _signum, _frame: service.stopping.set())
        signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    threading.Thread(target=service.watch, daemon=True).start()
    failed = False  # its door could not be made: its note says why, and stays
    service.listener = listener
    try:
        if listener is not None:
            port = listener.getsockname()[1]
            temporary = port_path().with_suffix(".tmp")
            temporary.write_text(f"{port} {service.token}\n", encoding="utf-8")
            replace_atomic(temporary, port_path())
            _mirror(port, service.token)
            service.reached_by(port_path())
            listener.settimeout(0.5)
            _accept(service, listener)
        else:
            from cad._engine.door import Door

            try:
                service.door = Door(door_path(), lambda ident, protocol: _serve_door(service, ident, protocol))
                service.reached_by(door_path())
            except OSError as error:
                _note_failure(f"the viewer cannot make its door {door_path()}", error)
                failed = True
                return 1
            service.stopping.wait()
    finally:
        if listener is not None:
            listener.close()
        if service.door is not None:
            service.door.close()  # first: no hello is taken while the rest stops
        service.shutdown()
        # Its port file, its failure note but a failure's, and its lock: nothing of it stays behind.
        let_go(held, failed=failed or service.refusal is not None)
    return 1 if service.refusal is not None else 0


if __name__ == "__main__":
    sys.exit(main())