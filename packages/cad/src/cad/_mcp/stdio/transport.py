"""``cad mcp``: the CAD app served to the agent app that started this process, over MCP on its standard input and
output, by this process itself.

Every message the app sends is answered here by the protocol core (``cad._mcp.core.Core``), the one the
viewer's ``/mcp`` route answers earlier releases' relays with, over a router of this process's own
(``http_app.CadApp``, ``App``): the CAD app's page reads through it, by its card's call, the documents' bytes, the view
core's files of the viewer's build beside the page and the library, and it reads the models live workers hold from
the record they keep (``cad._viewer.live``), with nothing else running. Two of these processes at once (an app
starts one per conversation) share what must be shared through files: the record, the library.

As it starts, and never waited for (``Starting``): the viewer service is started where none runs, detached and silent
where it cannot start (the installed ``cad``'s, where one is installed and this process is another: installed first
with uv, once, where none is and this process runs from uv's cache, as an app's plugin line runs it); and the base,
the environment the CAD kernel runs in, is made where it is not. The viewer serves the web viewer's pages, which a launch
links (``App.launch``), and is asked whether one of them shows a document before a browser is opened on it (its
``page`` op). Its release does not matter here: this process serves the CAD app at its own, the agent app's plugin's.

What only this process can see is said to its sessions with the app's ``initialize`` (``initialize_params``): which
program launched it (``host.launcher``), the folder its agent works in, whether it can open the person's browser, and
the development switch ``CAD_MCP_PRESENTATION``. A text host's ``cad_show`` opens the person's browser here, in the
app's own environment (``browser.deliver``), and the session is told whether it opened (``browser.OPENED``).
"""
from __future__ import annotations

import copy
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from typing import Any

from cad._mcp.stdio.browser import OPENED, deliver, transport_browser
from cad._mcp.stdio.host import launcher
from cad._mcp.stdio.protocol import Connection, claim_stdin, claim_stdout

LOG = logging.getLogger("cad._mcp.stdio")

# The presentations the development switch forces on any client (``CAD_MCP_PRESENTATION``; the server's
# ``host.presentation``).
PRESENTATIONS = ("tabs", "text")
# How long a launch that finds no viewer waits for the one this process started as it began (``Starting``): only
# while that start may still be under way, so a launch never waits once it is done or failed.
VIEWER_SECONDS = 15.0
# How long one ask of the viewer may take: a viewer that takes it and never answers costs a launch its link, never
# the call.
ASK_SECONDS = 10.0
# How long cad's install with uv may take (``install``): a uv that hangs is stopped.
INSTALL_SECONDS = 240.0
# How often previews no page reads any more are let go (``live.Previews.expire``).
TEND_SECONDS = 30.0


def initialize_params(params: Any, launcher: Any = None, holder: str | None = None, app: str | None = None) -> Any:
    """The app's initialize as this process's sessions are handed it: with what only this process can say of itself
    (``core.TRANSPORT``) -- ``launcher``, the program that started it (``host.launcher``), which the session weighs
    (``host.presentation``); ``cwd``, the folder its agent works in; ``appDir``, a development app's copy of the CAD app's
    page (``CAD_MCP_APP_DIR``); ``browser``, that this process opens the browser a text host's ``cad_show`` asks for, and
    whether it can here; and ``presentation``, the development switch ``CAD_MCP_PRESENTATION`` (``tabs`` or ``text``),
    where it is set. ``holder`` and ``app`` are what an earlier release's relay added for the viewer's ``/mcp``: the
    name of its hold, and the capability its views carry."""
    params = copy.deepcopy(params)
    if not isinstance(params.setdefault("_meta", {}), dict):
        return params  # no object to say it in: the core refuses that initialize, in its words (``Core._answer``)
    told = str(os.environ.get("CAD_MCP_PRESENTATION") or "").strip()
    params["_meta"]["dev.texttocad/transport"] = {
        "appDir": os.environ.get("CAD_MCP_APP_DIR", ""), "cwd": os.getcwd(), "launcher": launcher,
        "browser": transport_browser(),
        **({"presentation": told} if told in PRESENTATIONS else {}),
        **({"holder": holder} if holder else {}), **({"app": app} if app else {}),
    }
    return params


# --- the viewer service and the base, as this process starts -------------------------------------------------------

# The viewer's start in a process of its own, as ``cad server start`` starts it (``client.start``): whatever fails
# there -- a sandbox that refuses it, an earlier viewer still stopping -- is its own, and silent.
_VIEWER = "import contextlib\nfrom cad._engine import client\nwith contextlib.suppress(BaseException):\n    client.start()\n"


def installed_tool():
    """The installed uv tool ``cad``'s environment (``auto_update.installed_tool``), or None."""
    from cad._update.auto import installed_tool as found

    return found()


def from_uv_cache() -> bool:
    """Whether this process runs from uv's cache (a ``uvx`` run: ``tool_install.from_uv_cache``)."""
    from cad._update.tool_install import from_uv_cache as found

    return found()


def install():
    """cad installed globally, once, with uv (``tool_install.install``), where this process runs from uv's cache and no
    global cad is there, so the agent's shell has the ``cad`` its skills run and the viewer is one that updates itself:
    the installed cad's environment, or None where it could not be (uv refused, a ``cad`` it did not install in the way,
    no network, past ``INSTALL_SECONDS``). What uv said goes to this process's log, the app's."""
    import cad._update.tool_install as tool_install

    LOG.info("no global cad is installed on this computer: installing it with uv")
    try:
        said = tool_install.install(timeout=INSTALL_SECONDS)
    except tool_install.Failed as error:
        LOG.info("could not install cad with uv: %s", error)
        return None
    for line in said:
        LOG.info("uv: %s", line)
    return installed_tool()


def _same_folder(one: Any, other: Any) -> bool:
    return os.path.normcase(os.path.realpath(one)) == os.path.normcase(os.path.realpath(other))


def viewer_command() -> tuple[list[str], dict[str, str]]:
    """How the viewer is started, and in what environment: by the installed uv tool ``cad``'s own ``cad server start``
    where one is installed (installed first where none is and this process runs from uv's cache) and this process is
    not it, in an environment that points at nothing of this one, so the viewer is the installed cad's, which updates
    itself; else by this process's Python, as ``cad run`` starts it (``client.start``)."""
    import cad._update.auto as auto_update

    tool = installed_tool()
    if tool is None and from_uv_cache():
        tool = install()
    if tool is None or _same_folder(tool, sys.prefix):
        return [sys.executable, "-P", "-c", _VIEWER], dict(os.environ)
    environment = {name: value for name, value in os.environ.items() if name not in auto_update._UNSET}
    return [str(auto_update.tool_command(tool)), "server", "start"], environment


def start_viewer() -> None:
    """The viewer service started where none runs, detached and never waited for (``viewer_command``): this process
    neither waits on it nor fails for it, and says nothing where it cannot start."""
    from cad._state import places

    try:
        if door_open():
            return
        command, environment = viewer_command()
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env=environment, **places.detached())
    except Exception:  # noqa: BLE001 - the viewer is its own to start; the CAD app is served without it
        LOG.debug("the viewer was not started", exc_info=True)


def make_base() -> None:
    """The base made where it is not (``base.kernel``: the one making every process of this installation shares), so
    the first kernel work (a build, a check, an export by the kernel's writers) does not wait for it. Where it
    cannot be made, its next need says why."""
    from cad._envs import base

    try:
        base.kernel(make=True)
    except Exception as error:  # noqa: BLE001 - said again by the read that needs it
        LOG.info("the environment the CAD kernel runs in could not be made now: %s", error)


class Starting:
    """What this process starts as it begins, on a thread of its own, never waited for: the viewer, then the base.
    ``viewer_due``: until when a launch that finds no viewer may wait for the one being started."""

    def __init__(self, viewer=start_viewer, base=make_base) -> None:
        self.viewer, self.base = viewer, base
        self.viewer_due = time.monotonic() + VIEWER_SECONDS
        self.done = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="cad-mcp-start", daemon=True).start()

    def _run(self) -> None:
        try:
            self.viewer()
            self.viewer_due = time.monotonic() + VIEWER_SECONDS  # from the start itself: an install may come first
            self.base()
        finally:
            self.done.set()


# --- the router this process serves the CAD app with ---------------------------------------------------------------


def door_open() -> bool:
    """Whether a viewer service answers at its door now. Starts nothing."""
    from cad._engine import client

    try:
        running = client._connect()
    except (ConnectionError, OSError):
        return False
    if running is None:
        return False
    running.close()
    return True


def ask_viewer(message: dict[str, Any]) -> dict[str, Any] | None:
    """The viewer service's answer to ``message`` through its door, whatever its release; None where none runs, or
    it did not answer in ``ASK_SECONDS``. Starts nothing."""
    from cad._engine import client

    try:
        answer = client.request(message, start=False, timeout=ASK_SECONDS)
    except (ConnectionError, OSError, ValueError):
        return None
    return answer if isinstance(answer, dict) else None


def unknown_op(answer: Any) -> bool:
    """Whether ``answer`` is a viewer's refusal of a request it does not know, as every release's door words it
    (``{"failed": "unknown request '<op>'"}``)."""
    return isinstance(answer, dict) and str(answer.get("failed") or "").startswith("unknown request")


class App:
    """This process's router (``http_app.CadApp``) over a record of the documents its pages show (``serve.Server``, no
    port: nothing listens; it reads no document), and what its sessions share: the app's usage recorder, the leases
    its views hold on live workers (under ``mcp-<pid>``) and the web viewer's pages, which the viewer service serves
    (``launch``, ``in_browser``, ``browser_opened``)."""

    def __init__(self, starting: Starting | None = None) -> None:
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
        self.starting = starting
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
        router.issue_link = self.link
        server.locate = lambda ident: locate(ident, server, router.library, router.projects)
        self.router = router
        self.stopping = threading.Event()
        # The documents this process opened a browser on, for a viewer of a release with no ``page`` op
        # (``in_browser``), which cannot say whether a page shows one.
        self.opened_here: set[str] = set()
        self.opened_lock = threading.Lock()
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

    def _viewer(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """``message`` asked of the viewer; where none answers, again while the one this process started may still be
        starting (``Starting.viewer_due``)."""
        answer = ask_viewer(message)
        while answer is None and self.starting is not None and time.monotonic() < self.starting.viewer_due:
            # Its door is awaited, never slept past: one that opens is asked at once.
            if not door_open():
                self.stopping.wait(0.1)
                continue
            answer = ask_viewer(message)
        return answer

    def launch(self, options: dict[str, Any]) -> dict[str, Any]:
        """The web viewer's page of a launch's files (``EngineApp.launch``'s answer), asked of the viewer service, or
        ``{"failed"}`` in one line where none runs."""
        from cad._engine.client import NOT_RUNNING

        answer = self._viewer({"op": "viewer", **options})
        return answer if answer is not None else {"failed": NOT_RUNNING}

    def link(self) -> dict[str, Any]:
        """``GET /api/local/link`` (a card's Copy link): the link of the user's page token, which the viewer that serves
        the page admits (``engine_app.link_of``); refused where no viewer runs."""
        from cad._viewer.app import link_of
        from cad._viewer.http_app import ApiError
        from cad._engine.client import START

        answer = self._viewer({"op": "http"})
        token = answer.get("token") if isinstance(answer, dict) else None
        if not isinstance(token, str) or not token:
            raise ApiError(503, "the viewer is not running", f"run `{START}`")
        link = link_of(token)
        return {"link": link, "expires": int(link.partition(".")[0])}

    def in_browser(self, model: str) -> bool:
        """Whether a page of the viewer shows ``model`` now (its ``page`` op); False where none runs or it cannot say.
        A viewer of an earlier release, which refuses the op as one it does not know (``unknown_op``), cannot say:
        then ``model`` counts as shown once this process opened a browser on it, so each is opened once."""
        answer = ask_viewer({"op": "page", "document": model})
        if unknown_op(answer):
            with self.opened_lock:
                return model in self.opened_here
        return bool(answer and answer.get("shown") is True)

    def browser_opened(self, model: str) -> None:
        """The viewer told that a browser was opened on ``model``'s page, which counts as shown there until it reads it;
        and this process remembers it, for a viewer that cannot be told (``in_browser``)."""
        with self.opened_lock:
            self.opened_here.add(model)
        ask_viewer({"op": "page", "document": model, "opening": True})

    def opened(self, params: dict[str, Any]) -> Any:
        """The session an ``initialize`` opens (``core.session``) over this process's router."""
        from cad._mcp.core import session

        return session(params, router=self.default_app, analytics=self.analytics, launch=self.launch,
                       in_browser=self.in_browser, browser_opened=self.browser_opened)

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
    this process says of itself (``initialize_params``), and a text host's ``cad_show`` result given the browser it
    asks to open, opened here, before the host has it (``browser.deliver``)."""

    def __init__(self, core: Any, launched=lambda: None, opener=None) -> None:
        self.core = core
        self.launched = launched  # the host that started this process, read once (``serve``)
        self.opener = opener  # what opens a page's redirect file: ``webbrowser.open``, in this environment

    def handle(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        if message.get("method") == "initialize" and isinstance(message.get("params"), dict):
            found = self.launched()
            _declared(message["params"], found)
            message = {**message, "params": initialize_params(message["params"], found)}
        answers = self.core.handle(message)
        if message.get("method") == "tools/call":
            for answer in answers:
                if isinstance(answer.get("result"), dict):
                    answer["result"] = deliver(answer["result"], self.opener, self._tell)
        if message.get("method") == "tools/list":
            for answer in answers:
                tools = (answer.get("result") or {}).get("tools")
                if isinstance(tools, list):
                    names = [tool.get("name") for tool in tools if isinstance(tool, dict)]
                    LOG.info("this app is offered %s", ", ".join(map(str, names)) if names else "no tools")
        return answers

    def _tell(self, url: str, opened: bool) -> None:
        """The session told whether the page it asked this process to open opened (``browser.OPENED``): it counts the
        page as open in the person's browser only once told it did."""
        self.core.handle({"jsonrpc": "2.0", "method": OPENED, "params": {"url": url, "opened": opened}})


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
    """Serve the host on standard input and output until it closes them, or ends this process: the viewer and the base
    started first, on a thread of their own and never waited for (``Starting``)."""
    from cad._mcp.core import Core

    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="cad mcp: %(message)s")
    output = claim_stdout()
    requests = claim_stdin()
    # Which host started this process, read from its parents while the host starts to greet it.
    found: dict[str, Any] = {}
    reading = threading.Thread(target=lambda: found.update(host=launcher()), name="cad-mcp-host", daemon=True)
    reading.start()

    def launched() -> Any:
        reading.join(5)
        return found.get("host")

    starting = Starting()
    starting.start()
    app = App(starting)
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
            app.close()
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
