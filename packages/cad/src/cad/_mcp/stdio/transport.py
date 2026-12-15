"""``cad mcp``: the CAD app served to the agent app that started this process, over MCP on its standard input and
output, by this process itself, from its own environment alone.

Every message the app sends is answered here by the protocol core (``cad._mcp.core.Core``), the one the
viewer's ``/mcp`` route answers earlier releases' relays with, over a router of this process's own
(``http_app.CadApp``, ``App``): the CAD app's page reads through it, by its card's call, the documents' bytes, the view
core's files of the viewer's build beside the page and the library, and it reads the models live workers hold from
the record they keep (``cad._viewer.live``), with nothing else running. Two of these processes at once (an app
starts one per conversation) share what must be shared through files: the record, the library.

It starts no viewer service, installs nothing and runs no other ``cad``: the viewer is the person's own, started by
``cad viewer``, and nothing here asks it anything, so whether one runs, and of which release, changes nothing here. As
it starts, and never waited for, it makes the base, the environment the CAD kernel runs in, where it is not
(``make_base``), and a making cut short as it leaves stops its uv (``halt``).

What only this process can see is said to its sessions with the app's ``initialize`` (``initialize_params``): which
program launched it (``host.launcher``), the folder its agent works in and the development switch
``CAD_MCP_PRESENTATION``.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import signal
import sys
import threading
from typing import Any

from cad._mcp.stdio.host import launcher
from cad._mcp.stdio.protocol import Connection, claim_stdin, claim_stdout

LOG = logging.getLogger("cad._mcp.stdio")

# The presentations the development switch forces on any client (``CAD_MCP_PRESENTATION``; the server's
# ``host.presentation``).
PRESENTATIONS = ("tabs", "text")
# How often previews no page reads any more are let go (``live.Previews.expire``).
TEND_SECONDS = 30.0


def initialize_params(params: Any, launcher: Any = None, holder: str | None = None, app: str | None = None) -> Any:
    """The app's initialize as this process's sessions are handed it: with what only this process can say of itself
    (``core.TRANSPORT``) -- ``launcher``, the program that started it (``host.launcher``), which the session weighs
    (``host.presentation``); ``cwd``, the folder its agent works in; ``appDir``, a development app's copy of the CAD app's
    page (``CAD_MCP_APP_DIR``); and ``presentation``, the development switch ``CAD_MCP_PRESENTATION`` (``tabs`` or ``text``),
    where it is set. ``holder`` and ``app`` are what an earlier release's relay added for the viewer's ``/mcp``: the
    name of its hold, and the capability its views carry."""
    params = copy.deepcopy(params)
    if not isinstance(params.setdefault("_meta", {}), dict):
        return params  # no object to say it in: the core refuses that initialize, in its words (``Core._answer``)
    told = str(os.environ.get("CAD_MCP_PRESENTATION") or "").strip()
    params["_meta"]["dev.texttocad/transport"] = {
        "appDir": os.environ.get("CAD_MCP_APP_DIR", ""), "cwd": os.getcwd(), "launcher": launcher,
        **({"presentation": told} if told in PRESENTATIONS else {}),
        **({"holder": holder} if holder else {}), **({"app": app} if app else {}),
    }
    return params


# --- the base, as this process starts ------------------------------------------------------------------------------


def make_base() -> None:
    """The base made where it is not (``base.kernel``: the one making every process of this installation shares), so
    the first kernel work (a build, a check, an export by the kernel's writers) does not wait for it. Where it
    cannot be made, its next need says why."""
    from cad._envs import base

    try:
        base.kernel(make=True)
    except Exception as error:  # noqa: BLE001 - said again by the read that needs it
        LOG.info("the environment the CAD kernel runs in could not be made now: %s", error)


def start_base() -> threading.Thread:
    """The base made on a thread of its own (``make_base``), never waited for: the first answer is never late for it."""
    thread = threading.Thread(target=make_base, name="cad-mcp-base", daemon=True)
    thread.start()
    return thread


def halt() -> None:
    """The uv commands this process runs to make the base stopped (``base.halt``), as it leaves: its making is cut short
    and made again by the next that needs it, and no uv goes on writing the base with nobody to finish it."""
    from cad._envs import base

    base.halt()


# --- the router this process serves the CAD app with ---------------------------------------------------------------


class App:
    """This process's router (``http_app.CadApp``) over a record of the documents its pages show (``serve.Server``, no
    port: nothing listens; it reads no document), and what its sessions share: the app's usage recorder, the leases
    its views hold on live workers (under ``mcp-<pid>``). It serves no page's link (``GET /api/local/link``, a card's Copy
    link): the page's link is the viewer service's, and nothing here reaches it."""

    def __init__(self) -> None:
        from cad._state import places
        from cad._engine.serve import Server
        from cad._viewer.host import kernel
        from cad._telemetry.recorder import Recorder
        from cad._viewer.live import LiveModels, served
        from cad._viewer.http_app import CadApp
        from cad._viewer.main import resolve_dist_dir
        from cad._viewer.projects import locate

        # The reads and meshing of a document run in the installation's base, as the viewer's do.
        places.KERNEL = kernel
        self.live = LiveModels(holder=f"mcp-{os.getpid()}")
        # The app's pages read their documents themselves, as the viewer's do: its server reads and holds none.
        self.server = server = Server()
        self.previews = served(server, self.live)
        self.analytics = Recorder(process="app")
        self.analytics.start()
        router = CadApp(server, host="127.0.0.1", port=0, dist_dir=resolve_dist_dir(""))
        router.analytics = self.analytics
        router.updates = False  # the CAD app's release is the plugin's: no update button
        router.draws_pictures = True  # its home's cards show what its pages showed, as the viewer's do
        server.locate = lambda ident: locate(ident, server, router.library, router.projects)
        self.router = router
        self.stopping = threading.Event()
        server.start()
        threading.Thread(target=self._tend, name="cad-mcp-tend", daemon=True).start()

    def _tend(self) -> None:
        while not self.stopping.wait(TEND_SECONDS):
            try:
                self.previews.expire()
            except Exception:  # noqa: BLE001 - tried again at the next tending
                LOG.debug("could not let previews go", exc_info=True)

    def default_app(self) -> Any:
        return self.router

    def opened(self, params: dict[str, Any]) -> Any:
        """The session an ``initialize`` opens (``core.session``) over this process's router."""
        from cad._mcp.core import session

        return session(params, router=self.default_app, analytics=self.analytics)

    def close(self) -> None:
        self.stopping.set()
        self.live.stop()
        self.server.stop()
        self.analytics.close()


# --- standard input and output -------------------------------------------------------------------------------------


class _Leaving:
    """What ``serve`` gives SIGTERM, SIGHUP and SIGINT, the signals a host ends this process with, often two at once
    (a stop of the process group reaches ``cad mcp`` both directly and through the ``uvx`` it runs under, which passes
    each signal on; SIGINT then SIGTERM). The first signal while the host is served raises ``SystemExit`` (128 + its
    number), which ends the serving as the input's end does. Every later one, and any while this process leaves
    (``leaving``: its app closed), is noted and returns: raised there it would cut the leaving short, and raised
    while ``threading`` re-acquires a lock it leaves the lock unheld, so the lock's release raises ``RuntimeError`` in
    the exit's place."""

    def __init__(self) -> None:
        self.number: int | None = None  # the first signal taken
        self.leaving = False

    def __call__(self, number: int, _frame: Any) -> None:
        if self.number is not None:
            return
        self.number = number
        if not self.leaving:
            raise SystemExit(128 + number)


class Transport:
    """One host on standard input and output: each message handed to the core, the app's initialize first given what
    this process says of itself (``initialize_params``)."""

    def __init__(self, core: Any, launched=lambda: None) -> None:
        self.core = core
        self.launched = launched  # the host that started this process, read once (``serve``)

    def handle(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        if message.get("method") == "initialize" and isinstance(message.get("params"), dict):
            found = self.launched()
            _declared(message["params"], found)
            message = {**message, "params": initialize_params(message["params"], found)}
        answers = self.core.handle(message)
        if message.get("method") == "tools/list":
            for answer in answers:
                tools = (answer.get("result") or {}).get("tools")
                if isinstance(tools, list):
                    names = [tool.get("name") for tool in tools if isinstance(tool, dict)]
                    LOG.info("this app is offered %s", ", ".join(map(str, names)) if names else "no tools")
        return answers


def _declared(params: Any, launched: Any) -> None:
    """What the app said of itself at ``initialize``, logged to this process's stderr (the app's log of its MCP
    servers): its client's name and version, the extensions it declares and the program that launched this process
    (which, for a Codex, decides whether it is offered tools)."""
    params = params if isinstance(params, dict) else {}
    client_info = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
    offered = params.get("capabilities") if isinstance(params.get("capabilities"), dict) else {}
    extensions = offered.get("extensions") if isinstance(offered.get("extensions"), dict) else {}
    said = [f"{name} {json.dumps(value, sort_keys=True)}" for name, value in sorted(extensions.items())]
    LOG.info("%s %s declares %s; launched by %s", client_info.get("name", "an app"), client_info.get("version", ""),
             "; ".join(said) or "no extensions",
             (launched or {}).get("host") if isinstance(launched, dict) else "an unknown program")


def serve() -> int:
    """Serve the host on standard input and output until it closes them, or ends this process: the base made first, on a
    thread of its own and never waited for (``start_base``), and its making stopped as this process leaves (``halt``).
    What it says to do next names no `cad` command (``launch.APP``)."""
    from cad._mcp.core import Core
    from cad._update import launch

    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="cad mcp: %(message)s")
    launch.APP = True  # what it says to do next names no `cad` command, which need not be installed
    output = claim_stdout()
    requests = claim_stdin()
    # Which host started this process, read from its parents while the host starts to greet it.
    found: dict[str, Any] = {}
    reading = threading.Thread(target=lambda: found.update(host=launcher()), name="cad-mcp-host", daemon=True)
    reading.start()

    def launched() -> Any:
        reading.join(5)
        return found.get("host")

    start_base()
    app = App()
    core = Core(app.opened)
    connection = Connection(requests, output, Transport(core, launched).handle, workers=64, batches=core.batches)
    # A host that ends this process with a signal rather than by closing its input (or both, at once): it leaves as at
    # the input's end, its app closed (its views' leases on live workers let go, its unsent usage kept) before it exits,
    # whatever signals follow.
    leave = _Leaving()
    for name in ("SIGTERM", "SIGHUP", "SIGINT"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), leave)
    try:
        connection.serve()
    finally:
        leave.leaving = True
        try:
            core.close()  # a verb tool's command still running stopped: nobody is left to read its answer
        finally:
            try:
                app.close()
            finally:
                halt()  # a making of the base cut short: its uv stopped, never left running alone
    if leave.number is not None:
        raise SystemExit(128 + leave.number)  # the input ended, and a signal came while it left
    return 0


USAGE = ("usage: {prog}\n\nServe the CAD app to the agent app that started this process, over MCP on standard input "
         "and output. The app starts it; there is nothing to configure.\n")


def main(argv: list[str] | None = None, prog: str = "cad mcp") -> int:
    """``cad mcp`` (and ``cad-mcp``, its name in releases before): serve the CAD app to the app that started this
    process. ``--startup-timeout SECONDS``, which configs of releases before give, is taken and ignored."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] in (["-h"], ["--help"]):
        sys.stdout.write(USAGE.format(prog=prog))
        return 0
    while args:
        word = args.pop(0)
        if word == "--startup-timeout" and args:
            args.pop(0)
        elif not word.startswith("--startup-timeout="):
            sys.stderr.write(f"{prog}: unrecognized arguments: {word}\n")
            return 2
    return serve()
