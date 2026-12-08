"""CAD beside an agent's chat, as an MCP App: one MCP session's server (``Server``), which the protocol core
(``core.Core``) opens at the session's ``initialize`` and hands every request after it.

Nothing heavy happens until a tool needs it: initialize and tools/list read no model file and import no CAD kernel.
What a session's views share -- the open views, what was last shown -- is the session's own memory.

One page serves every surface. The tool that opens a surface returns a *launch* -- a model by its absolute path with
its document's read, or the home with its lists -- and the page renders it; a view browses from its model's folder,
so nothing says where it may browse. Once open, a view makes ONE call each second, ``cad_sync``: it says what it
shows (its model, whether a person just touched it) and what it watches (documents by id, places of the home), and
gets back the agent's shows and the router's events since its cursor.
Everything else -- its model's files, the view core's module, the library and the home's Open, Reveal, the person's
analytics answer and language -- it reaches through ``cad_http``, the one router of the process serving the app,
which every session there shares. No call is held open (``views.py``). Agents name models by absolute path only.
The CAD app is never offered an update: its release is the one the agent app's plugin pins.

Which apps are offered tools is decided at initialize (``host.py``): the Codex app alone, the one app whose
CAD view is verified. Every other app is offered none, and shows a model the way it shows any web page.

- *Tabs* (the Codex app). The host presents CAD as a sidebar page, a tab per thread and a file handler. The
  agent opens a tab once (``cad_open``) and then drives it (``cad_show``). Codex starts one ``cad mcp`` and MCP
  session per thread, so a call that names no view reaches the thread's own tab. Beside them the agent has the verb
  tools (``cad_build``, ``cad_inspect``, ``cad_snapshot``, ``cad_export``, ``cad_dfm``, ``cad_list``, ``cad_delete``,
  ``cad_push``, ``cad_clone``: ``catalog.py``), each its ``cad`` command run with ``--json`` in a process of its own
  (``_verb``), which needs no view.
- *No tools* (``text``): every other app, whatever it declares (Cursor, the Claude apps, Gemini CLI, ...), and
  Codex launched by a program that shows no views (``codex exec``, its terminal UI). Such an app shows a model
  with the link ``cad viewer`` prints.
The server never waits for a view to show a model.

Codex greets the server alike from its app, ``codex exec`` and its terminal UI. ``cad mcp`` reads which program
launched it (``host.presentation``); where that is unknown (Windows, a wrapper), a call whose turn says
``exec`` is served as an app with no views, before anything the host declared: ``cad_open`` and ``cad_show``
open the model's page in the web viewer in the person's browser (``browser.py``) -- unless a browser page reads that
document already -- and answer with its URL. The session never opens it: the stdio transport does, in the agent's own
environment, from the request the answer carries (``browser.OPEN``), and says whether it opened
(``browser.OPENED``), which alone counts the page as open there; a client with no such transport gets the URL alone.
Where nothing says yet, ``cad_open`` claims no tab: it says the tab opens with its answer where the host shows
CAD tabs, and until a view calls back its answers give the model's web page too (``UNPROVEN``).

``CAD_MCP_PRESENTATION=tabs|text`` in ``cad mcp``'s environment forces a presentation on any client: a
development switch, for testing.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Callable
from urllib.parse import unquote, urlparse

from cad.registry import DOCUMENT_TYPES

from cad._viewer.scanner import VIEWER_EXTENSIONS

from . import host
from .catalog import listed
from .protocol import INVALID_PARAMS, METHOD_NOT_FOUND, RequestContext, RpcError
from .ui import MIME, RESOURCE_META, AppPage
from .views import POLL_SECONDS, ViewRegistry

LOG = logging.getLogger("cad._mcp")

NAME = "cad"
TITLE = "CAD"
# The launch/view protocol between this server and its page: a launch names a model by its absolute
# path (`page: viewer`, with its document's read) or the home (`page: home`, with the home's read of Recents), and
# carries what the page needs to start on it alone (the engine's description, `GET /api/server`'s, with what it does
# for the page as data); a view makes one call a second (`cad_sync`: the agent's shows and the engine's events since
# its cursor) and reaches the engine's routes through `cad_http`.
PROTOCOL = 11
# The MCP revisions this server speaks, newest first: an initialize asking one not here is answered with the newest,
# the one MCP's version negotiation has a server offer (``_initialize``).
_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
# The revisions whose sessions take JSON-RPC batches: 2025-03-26 alone, whose servers must receive them (2024-11-05
# says nothing of batches, and 2025-06-18 removed them).
BATCHED = frozenset({"2025-03-26"})
_RESOURCE_NOT_FOUND = -32002
# The formats every surface opens, as the agent is told them and as a host's file handler offers them: a
# cad engine document (XBF) among them, and a KiCad board and schematic.
EXTENSIONS = sorted(set(VIEWER_EXTENSIONS))
# File formats alone, by their own names: a model's file is an XBF.
FORMATS = ", ".join(entry.title for entry in DOCUMENT_TYPES.values())

# How long after cad_open a show that finds no view takes the tab it opened to be still opening: the host loads the
# page, then the page its model. A show never waits for it: the tab shows the model as it first syncs, within as long
# after the show.
_OPENED_WITHIN = 60.0
# How many pages a session asked its stdio peer to open are kept until the peer's word on each
# (``Server.notify``): it answers before its host has the result, so only an ask whose word never
# came (its process gone mid-open) is ever let go, oldest first.
_ASKED_KEPT = 16

# What a session offered no tools runs instead: the `cad` command, which every host's agent runs in its shell.
COMMANDS = ("To export a model, inspect it or snapshot it for yourself, run `cad export model.xbf model.step`, "
            "`cad inspect model.xbf` or `cad snapshot model.xbf out.png` in a shell, with the model's .xbf or any "
            "CAD file's path (`cad inspect part.step`).")
# The verb tools (``catalog.py``), each its command run with --json.
VERBS = ("To build a model, call cad_build with its script's absolute path and ::MODEL (/work/arm.py::arm). "
         "To read a model, draw it into a PNG, write it in another format or check that it can be made, call "
         "cad_inspect, cad_snapshot, cad_export or cad_dfm with the absolute path of its .xbf or of any CAD file: each "
         "runs the `cad` command of its name with --json and answers that command's JSON, so `cad <verb> --help` "
         "says what each takes.")

INSTRUCTIONS = (
    f"CAD shows local CAD models ({FORMATS}) in a viewer tab beside the chat. "
    "To show a model, call cad_show with the absolute path of its .xbf (building it writes it) or of any CAD "
    "file: it switches an open viewer and never opens a tab. "
    "Only when cad_show reports no open viewer, call cad_open, once. "
    "Viewers follow every rebuild of a model and every save of a file, so never reopen after a rebuild. " + VERBS
)

# What a page opened in the person's browser does after it opens, true of a document and of a file alike.
FOLLOWS = ("The page follows the model: rebuilds for a document, saves for a file, so show a model once, "
           "not after every rebuild.")

# A session offered no tools (``text``: see the module): what it is told instead.
NO_TOOLS_INSTRUCTIONS = (
    "This CAD server offers no tools here: this app shows no CAD views. Use the `cad` command. " + COMMANDS
    + " To show a model, give the user the link `cad viewer` prints, which opens in the app's browser pane or their "
    "browser."
)

# What an answer that shows a model adds where nothing says the host shows CAD tabs (a Codex whose launcher is
# unknown), until a view has called back in the session (``_call``).
UNPROVEN = "Until a CAD tab opens in this thread, give the user this link too, to open the model in their browser: {link}"

_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-0.86 -1.2 5.56 5.56" fill="currentColor">'
    '<path d="M0 0H3V1.5H1.5V2.5H3V4H0Z"/>'
    '<path opacity=".55" d="M0 0L.84-.84H3.84L3 0ZM1.5 2.5L2.34 1.66H3.84L3 2.5Z"/>'
    '<path opacity=".3" d="M3 0L3.84-.84V.66L3 1.5ZM3 2.5L3.84 1.66V3.16L3 4ZM1.5 1.5L2.34.66V1.66L1.5 2.5Z"/>'
    "</svg>"
)
ICON = {
    "src": "data:image/svg+xml;base64," + base64.b64encode(_ICON_SVG.encode("utf-8")).decode("ascii"),
    "mimeType": "image/svg+xml",
    "sizes": ["any"],
}


class ToolFailed(Exception):
    """A tool call that fails the way its caller should read: as the tool's result. ``reason`` is why, in
    telemetry's words (``cad._telemetry.recorder.FAILURES``), named where it is raised: never read from the message."""

    def __init__(self, message: str, reason: str, *, refused: str | None = None,
                 structured: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        # A page's call refused for its capability (``_app_only``): ``capability`` where it carried none,
        # ``stale`` where it carried one this server does not take. The page reads it, never the words, and asks
        # for its launch again (``cad_resume``).
        self.refused = refused
        # A verb tool's command's own refusal, its JSON as the command said it (``CommandRefused``).
        self.structured = structured


# A verb tool's command's refusal (``cad._cli.errors.REASONS``) as its call's failure is counted
# (``cad._telemetry.recorder.FAILURES``): the caller's input, a file that is not there or of a type the verb does
# not take, the viewer not reached, cad's own mistake (which the command reported itself); else the work's.
_VERB_FAILURES = {"usage": "bad_request", "invalid_argument": "bad_request", "confirmation_required": "bad_request",
                  "not_found": "no_file", "wrong_type": "not_cad", "not_running": "no_viewer",
                  "other_release": "no_viewer", "engine_unavailable": "no_viewer", "internal_error": "bug"}


class CommandRefused(ToolFailed):
    """A verb tool's command's own refusal (``_verb``): what it printed, and its JSON (``answer``, its failure contract's
    ``{"ok": false, "error", "reason"}``), counted by the reason the command named (``_VERB_FAILURES``)."""

    def __init__(self, said: str, answer: dict[str, Any]) -> None:
        super().__init__(said, _VERB_FAILURES.get(answer["reason"], "other"), structured=answer)


# What a verb tool's process runs (``_verb``) before its command: its words -- their JSON, one line -- read from its
# standard input, never its command line, which holds less than a call may give (one word 128 KiB on Linux, the whole
# line 32,767 characters on Windows: a Quick Edit packet's ink passes both). The input then stays open while the
# command runs, its leash: at its end -- the call stopped, or this process gone, however it went, killed too -- the
# command ends at once, and on macOS and Linux every process of its group with it (``_verb`` gives it a session of its
# own; what it starts for everyone, the viewer, a reader, a worker, starts in a session of its own and is left).
# A command that waits for work on the remote (a build there, a verb on a document's link) first cancels it
# (``cad._share.tasks.abandon``, where that module was loaded): the remote would run on for a call nobody reads, and
# a build would commit its document.
_LEASHED = ("import json, os, signal, sys, threading\n"
            "from cad._state.places import standard_input_aside\n"
            "given, line = standard_input_aside(), b''\n"
            "while b'\\n' not in line:\n"
            "    read = os.read(given, 65536)\n"
            "    if not read:\n"
            "        break\n"
            "    line += read\n"
            "words = json.loads(line)\n"
            "def leash():\n"
            "    try:\n"
            "        while os.read(given, 65536):\n"
            "            pass\n"
            "    except OSError:\n"
            "        pass\n"
            "    try:\n"
            "        remote = sys.modules.get('cad._share.tasks')\n"
            "        if remote is not None:\n"
            "            remote.abandon()\n"
            "    except BaseException:\n"
            "        pass\n"
            "    if os.name != 'nt' and os.getpgrp() == os.getpid():\n"
            "        os.killpg(0, signal.SIGKILL)\n"
            "    os._exit(1)\n"
            "threading.Thread(target=leash, name='cad-leash', daemon=True).start()\n")
_COMMAND = _LEASHED + "from cad._cli import main\nsys.exit(main(words))\n"


class _Call:
    """A tool call in flight (``Server._call``): the request it answers (``context``), whether it was stopped -- its
    client cancelled it, or the session ended (``Server.close``) -- and the verb tool's command it runs, while it
    runs (``_verb``)."""

    __slots__ = ("context", "stopped", "process", "remote")

    def __init__(self, context: Any) -> None:
        self.context = context
        self.stopped = False
        self.process: subprocess.Popen[bytes] | None = None
        self.remote = False  # its command waits for work on the remote, which a stop cancels first (``_release``)


def _spawned(folder: str | None) -> subprocess.Popen[bytes]:
    """A verb tool's command's process (``_COMMAND``), standing in ``folder``: on macOS and Linux in a session of its
    own, so that its group is stopped whole (``_stop``). Raises ``OSError`` where the system starts none."""
    from cad._state.places import windowless

    return subprocess.Popen([sys.executable, "-P", "-c", _COMMAND], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, cwd=folder, **windowless(),
                            **({} if os.name == "nt" else {"start_new_session": True}))


def _stop(process: subprocess.Popen[bytes]) -> None:
    """A verb tool's command ended at once, never reaped here (its caller waits for it, so its id is never another's):
    on macOS and Linux with its group, every process it started but those of a session of their own; on Windows the
    process, and each it keeps on its standard input ends as its input does."""
    try:
        if os.name == "nt":
            process.kill()
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        pass  # it ended already


#: How long a command that waits for work on the remote is given to cancel it, once its call is stopped.
RELEASE_SECONDS = 8.0


def _release(process: subprocess.Popen[bytes]) -> None:
    """A verb tool's command that waits for work on the remote, let go: its standard input closed, which its leash
    reads as the call's end -- it cancels the task it waits for and ends (``_LEASHED``) -- and, where it has not
    ended ``RELEASE_SECONDS`` later, ended as any other is (``_stop``). Never reaped here."""
    try:
        process.stdin.close()  # type: ignore[union-attr]
    except OSError:
        pass

    def end() -> None:
        until = time.monotonic() + RELEASE_SECONDS
        while time.monotonic() < until:
            if process.returncode is not None:
                return
            time.sleep(0.05)
        if process.returncode is None:
            _stop(process)

    threading.Thread(target=end, name="cad-mcp-release", daemon=True).start()


def _answered(process: subprocess.Popen[bytes], line: bytes) -> tuple[bytes, bytes]:
    """What a verb tool's command printed, on its standard output and its standard error: its words written on its
    standard input, which stays open until it has ended (its leash, ``_LEASHED``)."""
    assert process.stdin is not None and process.stdout is not None and process.stderr is not None
    told: list[bytes] = []
    errors = threading.Thread(target=lambda: told.append(process.stderr.read()), name="cad-mcp-stderr", daemon=True)
    errors.start()
    try:
        process.stdin.write(line)
        process.stdin.flush()
    except OSError:
        pass  # it ended before it read them: what it printed says why
    said = process.stdout.read()
    errors.join()
    return said, b"".join(told)


def _object(properties: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties or {}, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


# What names a model, the one argument name every tool that takes one gives it (cad_show, cad_open).
def _source_said() -> str:
    from cad._cli.engine_verbs import _OWN_PAGE

    return f"A CAD file's absolute path: a model's .xbf, which building it writes, or any CAD file{_OWN_PAGE}."


_SOURCE = {"type": "string", "description": _source_said()}
# The tools the agent calls with a model or a view, whose arguments are checked against what they take
# (``_arguments``): the host's own surfaces (``cad_file``, ...) are called with what the host sends.
_AGENT_TOOLS = ("cad_open", "cad_show")
_VIEW = {"type": "string", "description": "A view id from an earlier cad_show; defaults to the most recently used viewer."}
# What a view watches: documents by id, places of the home (``watcher.parse_place``), export jobs by id.
_WATCH = _object({"documents": {"type": "array", "items": {"type": "string"}},
                  "places": {"type": "array", "items": {"type": "string"}},
                  "exports": {"type": "array", "items": {"type": "string"}}})
_READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
# The capability a page's launch delivers it, in UI-only result metadata (``_call``): the user's, the same from
# every ``cad mcp`` of theirs (``capability.py``), so a view a chat app draws again from a result it kept goes on
# after a restart. The page's calls refuse one without it: a host is asked to keep app-only tools from the model,
# and the server does not rely on it. ``cad_http`` takes it as a header, ``cad_sync`` as an argument. Two things a
# page has without it, neither of which reads or changes anything of the person's: the app's own code (``_APP_CODE``),
# and its launch issued again (``cad_resume``), which hands the capability where every launch does.
_APP_TOKEN_META = "dev.texttocad/httpToken"
_APP_TOKEN_HEADER = "x-cad-app"
_APP_TOKEN_ARGUMENT = "app"
_APP_TOKEN_SCHEMA = {"type": "string", "description": "The view's capability, from its launch's metadata."}
# Where a launch hands the page what it reads to start, the result's UI-only metadata, beside the capability, never its
# content or structured content, which a host shows the model: the document's read of a launch that shows one
# (``_read``), the engine's description (``GET /api/server``'s: what it does for the page, as data) and, on the home's,
# the home's read of Recents (``GET /api/home?place=recents``'s: a person's files, which the model is never shown).
_DOCUMENT_META = "dev.texttocad/document"
_SERVER_META = "dev.texttocad/server"
_HOME_META = "dev.texttocad/home"
# The CAD app's code (``GET /app``): the file every install of this release ships, which a view's shell reads before
# anything else. It is answered whatever capability the call carries, so a view whose capability is refused (one an
# earlier release launched) still loads this release's app, which asks for its launch again (``cad_resume``).
_APP_CODE = "/app"
# The surfaces a launch names (``cad_home``, ``cad_tab``, ``cad_open``, ``cad_file``), which ``cad_resume`` issues again.
_SURFACES = ("sidebar", "tab", "agent", "file")
# The card's Browser (its file menu's Open in): this process opens the web viewer's page of the document the card
# shows (``_open_in_browser``), a route of the app's alone -- an agent's request never reaches it.
_BROWSER_OPEN_ROUTE = "/api/local/browser/open"


def _stamped(launch: dict[str, Any]) -> dict[str, Any]:
    """A launch with this server's version, which a page of another protocol names as it says it cannot show it.
    Everything else the page starts on rides in the result's UI-only metadata (``_SERVER_META``, ``_HOME_META``)."""
    from cad import __version__

    launch["version"] = __version__
    return launch


# What this session's agent is told where cad needs attention (``attention``): this line, then a line each.
ATTENTION = "cad needs attention:"


def attention() -> list[str]:
    """What the project's notices say to this cad's agent (``notices.applying``), one line each, in the words the
    ``cad`` command says them; nothing where none applies. Never a line about updating: the CAD app's release is the
    one the agent app's plugin pins, which moves with the plugin, and the installed cad updates itself. Never raises."""
    from cad._update import notices

    try:
        return [notices.said(notice) for notice in notices.applying()]
    except Exception:  # noqa: BLE001 - a line never fails the session it rides on
        LOG.debug("could not read the project's notices", exc_info=True)
        return []


def _attention_block(lines: list[str]) -> str:
    return "\n".join([ATTENTION, *(f"- {line}" for line in lines)])


# The tools a release removed, each answered by name with what does its work now: a session opened before the update
# still lists them, and its agent reads this, not a bare "unknown tool". Never listed (``tools``); counted as any call
# naming no tool of cad's (``_refused``). They go at the next minor release. (0.11.10 removed cad_export,
# cad_snapshot and cad_inspect; 0.12 has them again, each its command run with --json: ``catalog.py``.)
_REMOVED_TOOLS = {
    "cad_view": "The cad_view tool was removed in cad 0.12. What the user means comes with their message: the "
                "references they copy from the viewer or send with Quick Edit. Read one with the cad command: "
                "`cad inspect <file> <ref>`; `cad inspect --help` gives the details.",
    "cad_screenshot": "The cad_screenshot tool was removed in cad 0.12. Draw a PNG with the cad command instead: "
                      "`cad snapshot <file> <out.png>` for a CAD file, a model by its .xbf, or `cad snapshot --job "
                      "<packet>` for a Quick Edit packet; `cad snapshot --help` gives the details.",
}


def _text(text: str, structured: dict[str, Any] | None = None, *, error: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
    if structured is not None:
        result["structuredContent"] = structured
    if error:
        result["isError"] = True
    return result


def file_uri_path(value: Any) -> str | None:
    """The path a ``file:`` URI names (``file:///C:/x`` names ``/C:/x``), else None."""
    if not isinstance(value, str) or not value.startswith("file:"):
        return None
    return unquote(urlparse(value).path) or None


def local_path(value: str, *, windows: bool = os.name == "nt") -> str:
    """A path a caller or host named, as this machine spells it: a ``file:`` URI is the path it names,
    ``~`` is home, and on Windows a drive path loses the slash before its drive. A file URI names
    ``/C:/x``, and Codex on Windows spells the path of a file opened from its file tree the same way
    (``openai/resource``: ``/C:/Users/...``); Windows reads ``/C:/x`` as a folder ``C:`` on the
    current drive, so that slash would name a file that is not there."""
    path = file_uri_path(value) or os.path.expanduser(value.strip())
    if windows and len(path) > 2 and path[0] == "/" and path[1].isalpha() and path[2] == ":":
        path = path[1:]
    return path


def no_drive(value: Any, *, windows: bool = os.name == "nt") -> str:
    """What a refusal of a relative path adds on Windows, for one that starts with a slash and names no drive (a
    POSIX shell's ``/c/Users/...``, a sandbox's ``/mnt/...``): that a path there starts with its drive. An agent told
    only that a path must be absolute, of one it wrote as absolute, sends it again as it was. '' elsewhere. Nothing
    guesses which drive such a path meant."""
    if windows and isinstance(value, str) and value[:1] in ("/", "\\") and value[1:2] not in ("/", "\\"):
        return "; on Windows an absolute path starts with its drive (C:\\Users\\...)"
    return ""


def _refusal(tool: str, missing: list[str], unknown: list[str], takes: str) -> str:
    """A call's arguments refused in words: what is missing, what the tool does not take, and what it takes."""
    said = ([f"missing {', '.join(missing)}"] if missing else []) + ([f"unknown {', '.join(unknown)}"] if unknown else [])
    return f"{tool}: {'; '.join(said)}. {takes}".strip()


def _first_report(error: BaseException) -> bool:
    """Whether a call's ``KernelProcessesUnavailable`` is reported as a crash: a kernel environment that could not
    be made, once per making that failed, whichever met it first (``engine_telemetry.first_report``). A check's
    is told by type (``no_kernel``), never sent as a crash."""
    from cad._telemetry.observers import first_report

    return first_report(error)


def _data(structured: dict[str, Any]) -> dict[str, Any]:
    """A result only the page reads."""
    return {"content": [], "structuredContent": structured}


_PNG = b"\x89PNG\r\n\x1a\n"


def pictures(answer: dict[str, Any], folder: str | None, images: dict[str, Any]) -> list[dict[str, Any]]:
    """The pictures a verb tool's command wrote, as its result carries them beside its JSON (``catalog.IMAGES``):
    each file its answer names (``output``, or each of ``pictures``' ``output``; a relative one in ``folder``, where
    the command ran) as MCP image content, base64. One past the count or the size, one gone, and one that is no PNG
    is left out, and a text item after the images names each by its path and why."""
    named = [answer.get("output")] if "output" in answer else [
        picture.get("output") for picture in answer.get("pictures") or [] if isinstance(picture, dict)]
    content: list[dict[str, Any]] = []
    left: list[str] = []
    for path in (item for item in named if isinstance(item, str) and item):
        found = os.path.join(folder or os.getcwd(), path)
        if len(content) == images["maxCount"]:
            left.append(f"{found} (past {images['maxCount']} pictures)")
            continue
        try:
            with open(found, "rb") as file:
                data = file.read(images["maxBytes"] + 1)
        except OSError:
            left.append(f"{found} (not there)")
            continue
        if len(data) > images["maxBytes"]:
            left.append(f"{found} (over {images['maxBytes']} bytes)")
        elif not data.startswith(_PNG):
            left.append(f"{found} (no PNG)")
        else:
            content.append({"type": "image", "data": base64.b64encode(data).decode("ascii"),
                            "mimeType": images["mimeType"]})
    if left:
        content.append({"type": "text", "text": "Not attached, each still the file it is: " + "; ".join(left)})
    return content


class Server:
    def __init__(self, *, router, caller, page: AppPage | None = None, viewer_url=None, browser_opener=None,
                 in_browser=lambda model: False, browser_opened=lambda model: None,
                 app_token: str | None = None) -> None:
        """One MCP session's server. ``router`` gives the engine's one router (``EngineApp.default_app``), which
        serves this session's views as ``caller`` (``http_app.Caller``: the session's recorder and its agent's
        folder): nothing of the router is this session's own."""
        self.page = page or AppPage()
        self._app: str | None = None  # the connecting app, by the name its MCP client gives
        self.views = ViewRegistry()
        self._router = router
        self.caller = caller
        self._tunnel = None
        self._model: str | None = None  # what this thread last opened or showed
        self._tools: list[dict[str, Any]] | None = None
        self.tabs = False  # decided at initialize: see the module docstring
        self.protocol: str | None = None  # the MCP revision its initialize settled (``_initialize``)
        self.text = False  # offered no tools
        # Whether this host shows CAD views (``host.presentation``): True, False, or None while nothing
        # says; and ``_contacted`` once a view called back, which only a host that draws them does.
        self.renders: bool | None = None
        self._contacted = False
        self._viewer_url = viewer_url
        self._browser_opener = browser_opener  # what opens a page's redirect file: ``webbrowser.open``
        # Whether a browser page reads a document now (the engine's ``Server.in_page``), and telling
        # the engine a browser opened on one (``Server.page_opening``): a host with no app opens each once.
        self._in_browser = in_browser
        self._browser_opened = browser_opened
        # The stdio peer's browser (``browser.transport_browser``): it opens the page a text host's
        # cad_show names, and says whether it can; None for a client with no such peer.
        self._peer_browser: dict[str, Any] | None = None
        # The pages this session asked its peer to open (``browser.OPEN``), each model by its page's
        # URL until the peer says whether it opened (``notify``): only a page it says opened counts as
        # open in the person's browser, so a show after a failed open opens it again.
        self._asked: dict[str, str] = {}
        self._asked_lock = threading.Lock()
        # The capability a page's launch delivers it (``_call``): the one this session is given, the user's
        # (``capability.users``), else one of its own, which ends with it.
        self._app_token = app_token or secrets.token_urlsafe(32)
        # When cad_open last opened a tab, and a model cad_show sent it before it opened (and when), shown once it does.
        self._opened: float | None = None
        self._pending: tuple[str, float] | None = None
        self._attended = False  # whether an agent's call was answered with what cad needs (``attention``), once
        # The tool calls in flight (``_Call``), which a cancellation (``notify``) and the session's end (``close``) stop.
        self._calls: list[_Call] = []
        self._calls_lock = threading.Lock()

    # -- lazily built parts ----------------------------------------------------

    @property
    def analytics(self):
        """Anonymous counts of this session's use, sent by default once the user was told, never after a no
        (``cad/_telemetry/recorder.py``): its caller's recorder."""
        return self.caller.analytics

    @property
    def app(self):
        """The engine's one router, which every view's request and every launch's read reach."""
        return self._router()

    @property
    def tunnel(self):
        """The viewer's routes, served in-process for this session's views (``tunnel.py``)."""
        if self._tunnel is None:
            from .tunnel import ViewerTunnel

            self._tunnel = ViewerTunnel(self._router, self.caller)
        return self._tunnel

    # -- the protocol ----------------------------------------------------------

    def handle(self, method: str, params: dict[str, Any], context: RequestContext) -> Any:
        try:
            return self._dispatch(method, params, context)
        except RpcError:
            raise
        except Exception as error:
            # A request that failed for no reason its client gave: this server's crash, answered as the
            # protocol answers one (an internal error), and counted (``cad/_telemetry/recorder.py``) -- a page's
            # request (``cad_http``) by the viewer's routes, which counted it already (``tunnel.py``).
            calling = method == "tools/call"
            if not (calling and params.get("name") == "cad_http"):
                self.analytics.crashed(error, "tool" if calling else "request", tool=params.get("name") if calling else None)
            raise

    def notify(self, method: str, params: Any) -> None:
        """A notification from this session's client, which answers nothing. Two are read. A cancellation
        (``notifications/cancelled``, ``{"requestId"}``) stops the call in flight it names (``_stop_calls``); one that
        names none (it ended, or never was) is nothing. And the stdio
        peer's word on a page this session asked it to open (``browser.OPENED``, ``{"url",
        "opened"}``): the first word on a page settles its ask, and only an open counts, from then, as
        the page open in the person's browser (``browser_opened``). A word on any page this session
        has no ask for -- never asked, another session's, or settled already -- is ignored, so no
        client can have a page counted as open that its peer was not asked to open."""
        from .browser import OPENED

        if method == "notifications/cancelled":
            cancelled = params.get("requestId") if isinstance(params, dict) else None
            if isinstance(cancelled, (str, int, float)) and not isinstance(cancelled, bool):
                self._stop_calls(lambda call: call.context is not None and call.context.request_id == cancelled
                                 and not isinstance(call.context.request_id, bool))
            return
        url = params.get("url") if method == OPENED and isinstance(params, dict) else None
        if not isinstance(url, str):
            return
        with self._asked_lock:
            model = self._asked.pop(url, None)
        if model is not None and params.get("opened") is True:
            self._browser_opened(model)

    def close(self) -> None:
        """This session ends (its client gone, or this process leaving): every call still in flight stopped, the verb
        tool's command each runs with it (``_stop_calls``)."""
        self._stop_calls(lambda call: True)

    def _stop_calls(self, which: Callable[[_Call], bool]) -> None:
        """The calls in flight ``which`` picks stopped: each answers that it was (``_verb``), and the command it runs
        is ended now (``_stop``); one that has not started its command yet starts none."""
        with self._calls_lock:
            stopping = [call for call in self._calls if which(call)]
            for call in stopping:
                call.stopped = True
            running = [(call.process, call.remote) for call in stopping if call.process is not None]
        for process, remote in running:
            (_release if remote else _stop)(process)

    def _dispatch(self, method: str, params: dict[str, Any], context: RequestContext) -> Any:
        if method == "initialize":
            return self._initialize(params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": self.tools()}
        if method == "tools/call":
            return self._call(params, context)
        if method == "resources/list":
            return {"resources": [{"uri": self.page.uri, "name": "CAD", "title": TITLE, "mimeType": MIME, "_meta": RESOURCE_META}]}
        if method == "resources/templates/list":
            return {"resourceTemplates": []}
        if method == "resources/read":
            uri = params.get("uri")
            if not self.page.owns(uri):
                raise RpcError(_RESOURCE_NOT_FOUND, f"no resource {uri}")
            return {"contents": [{"uri": uri, "mimeType": MIME, "text": self.page.html(), "_meta": RESOURCE_META}]}
        raise RpcError(METHOD_NOT_FOUND, f"{method} is not supported")

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        from cad import __version__

        client = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
        offered = params.get("capabilities") if isinstance(params.get("capabilities"), dict) else {}
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        transport = meta.get("dev.texttocad/transport") if isinstance(meta.get("dev.texttocad/transport"), dict) else {}
        presentation, self.renders, why = host.presentation(client, offered, transport.get("launcher"),
                                                            transport.get("presentation"))
        self._app = client.get("name") if isinstance(client.get("name"), str) else None
        self._peer_browser = transport.get("browser") if isinstance(transport.get("browser"), dict) else None
        self.tabs, self.text = presentation == "tabs", presentation == "text"
        self._tools = None
        extensions = sorted(offered["extensions"]) if isinstance(offered.get("extensions"), dict) else []
        # What the app declared, and so what it is offered: the line to read where an app shows no views.
        LOG.info("client %s %s: %s, %s (extensions: %s; launcher: %s)", client.get("name"), client.get("version"),
                 "no tools" if self.text else "tabs views", why, ", ".join(extensions) or "none",
                 (transport.get("launcher") or {}).get("host") if isinstance(transport.get("launcher"), dict) else "unknown")
        self.analytics.started(client=client, presentation=presentation)
        capabilities: dict[str, Any] = {"tools": {"listChanged": False}, "resources": {"listChanged": False}}
        requested = params.get("protocolVersion")
        self.protocol = requested if requested in _PROTOCOL_VERSIONS else _PROTOCOL_VERSIONS[0]
        instructions = NO_TOOLS_INSTRUCTIONS if self.text else INSTRUCTIONS
        lines = attention()
        return {
            "protocolVersion": self.protocol,
            "capabilities": capabilities,
            "serverInfo": {"name": NAME, "title": TITLE, "version": __version__, "icons": [ICON]},
            "instructions": instructions + ("\n\n" + _attention_block(lines) if lines else ""),
        }

    # -- the catalog -----------------------------------------------------------

    def tools(self) -> list[dict[str, Any]]:
        if self.text:
            return []  # an app that shows no CAD views: it shows a model as a web page (see the module)
        if self._tools is None:
            self._tools = self._tab_catalog()
        return self._tools

    def _tab_catalog(self) -> list[dict[str, Any]]:
        uri = self.page.uri

        def surface(entrypoint: dict[str, Any] | None = None, **ui: Any) -> dict[str, Any]:
            meta: dict[str, Any] = {"ui": {"resourceUri": uri, "visibility": ["app"]}, "openai/iconStyle": "monochrome"}
            if entrypoint is not None:
                meta["openai/ui"] = {"entrypoints": [entrypoint], **ui}
            return meta

        agent_open = {"ui": {"resourceUri": uri}, "openai/iconStyle": "monochrome",
                      "openai/ui": {"preferredModelDisplayMode": "fullscreen"}}
        return [
            {"name": "cad_home", "title": TITLE, "description": "Open CAD: recent models, and open one from disk.",
             "inputSchema": _object(), "icons": [ICON], "annotations": _READ_ONLY,
             "_meta": surface({"type": "global"}, preferredModelDisplayMode="fullscreen")},
            {"name": "cad_tab", "title": TITLE, "description": "Open this thread's CAD viewer.",
             "inputSchema": _object(), "icons": [ICON], "annotations": _READ_ONLY,
             "_meta": surface({"type": "thread"})},
            {"name": "cad_file", "title": TITLE, "description": "Open a CAD file in CAD.",
             "inputSchema": _object({"file": _object({"name": {"type": "string"}, "resourceUri": {"type": "string"}}, ["resourceUri"])}, ["file"]),
             "icons": [ICON], "annotations": _READ_ONLY,
             "_meta": surface({"type": "file", "extensions": EXTENSIONS})},
            {"name": "cad_open", "title": TITLE, "icons": [ICON], "annotations": _READ_ONLY, "_meta": agent_open,
             "description": (f"Open a NEW CAD viewer tab beside the chat showing a local model ({FORMATS}). "
                             "Every call opens another tab, so call it only when cad_show reports that no "
                             "viewer is open, and never again after a rebuild: open viewers refresh by themselves."),
             "inputSchema": _object({"source": _SOURCE}, ["source"])},
            {"name": "cad_show", "title": "Show in CAD", "icons": [ICON], "annotations": _READ_ONLY,
             "description": ("Show a model in the CAD viewer already open in this thread, switching it if another model "
                             "is showing. Never opens a tab. Reports whether a viewer took it; if none is open, call cad_open."),
             "inputSchema": _object({"source": _SOURCE, "view": _VIEW}, ["source"])},
            *listed("local"),
            *self._page_tools(),
        ]

    def _page_tools(self) -> list[dict[str, Any]]:
        """The tools only the page calls: its sync, and its requests of the viewer's routes."""

        def app(name: str, title: str, description: str, schema: dict[str, Any],
                annotations: dict[str, Any] = _READ_ONLY) -> dict[str, Any]:
            return {"name": name, "title": title, "description": description, "inputSchema": schema,
                    "annotations": annotations, "_meta": {"ui": {"visibility": ["app"]}}}

        return [
            app("cad_resume", "CAD resume", "This view's launch, issued again: what it was opened to show, for a "
                "view drawn again from a result its chat kept.",
                _object({"page": {"type": "string", "enum": ["home", "viewer"]}, "model": {"type": ["string", "null"]},
                         "surface": {"type": "string"}}, ["page"])),
            app("cad_sync", "CAD sync", "This view's one call each second: what it shows and watches, and what is "
                "waiting for it and what changed since its cursor.",
                _object({"view": {"type": "string"}, "surface": {"type": "string"}, "model": {"type": ["string", "null"]},
                         "focused": {"type": "boolean"}, "seen": {"type": "boolean"}, "watch": _WATCH,
                         "cursor": {"type": "string"}, _APP_TOKEN_ARGUMENT: _APP_TOKEN_SCHEMA},
                        ["view", "surface", _APP_TOKEN_ARGUMENT])),
            # Its library, settings, Reveal and Open in's Browser among them, and the person's telemetry answer,
            # which reaches the receiver off this machine.
            app("cad_http", "CAD HTTP request", "This view's request of one of the CAD viewer's routes; the reply is its "
                "HTTP status, headers and base64 body.",
                _object({"method": {"type": "string"}, "url": {"type": "string"},
                         "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                         "body": {"type": "string", "description": "Base64-encoded request body."}}, ["method", "url"]),
                {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}),
        ]

    # -- calls -----------------------------------------------------------------

    def _call(self, params: dict[str, Any], context: RequestContext) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            self._refused(name, "bad_request")
            raise RpcError(INVALID_PARAMS, "arguments must be an object")
        # Only a tool this client was listed: text clients have no page tools.
        # Shared HTTP calls enforce their own route and consent authorization.
        listed = any(tool["name"] == name for tool in self.tools())
        handler = getattr(self, f"_tool_{name}", None) if listed else None
        if handler is None and isinstance(name, str) and name in _REMOVED_TOOLS:
            self._refused(name, "bad_request")  # the caller's stale list: as a name cad has no tool by
            return _text(_REMOVED_TOOLS[name], error=True)
        if handler is None:
            self._refused(name, "no_view")  # a tool of cad's this host was not listed: a view it does not show
            raise RpcError(INVALID_PARAMS, f"unknown tool {name!r}")
        started = time.monotonic()
        ok, reason = False, "bug"  # anything a handler raises but ToolFailed is cad's own (``handle`` reports it)
        call = _Call(context)  # in flight until it is answered, for a cancellation to stop (``notify``)
        with self._calls_lock:
            self._calls.append(call)
        try:
            if name in _AGENT_TOOLS:
                self._arguments(name, arguments)
            result = handler(arguments, context)
            launch = result.get("structuredContent", {}).get("launch")
            if not self.text and isinstance(launch, dict):
                # MCP result metadata is delivered to the app, never put in the model's context.
                meta = result.setdefault("_meta", {})
                meta[_APP_TOKEN_META] = self._app_token
                read = self._read(launch["model"]) if launch.get("page") == "viewer" and launch.get("model") else None
                if read is not None:
                    meta[_DOCUMENT_META] = read
                meta.update(self._started(launch))
                self._reach(launch)
                if name in _AGENT_TOOLS and self._cards(context) is None:
                    self._unproven(result, launch)
            if name in _AGENT_TOOLS and not self._attended:
                # Once a session, for hosts that pass a tool's result to the agent and not the instructions.
                self._attended = True
                lines = attention()
                if lines and isinstance(result.get("content"), list):
                    result["content"].append({"type": "text", "text": _attention_block(lines)})
            ok = not (isinstance(result, dict) and result.get("isError"))
            return result
        except ToolFailed as failure:
            reason = failure.reason
            structured = failure.structured if failure.structured is not None else (
                {"refused": failure.refused} if failure.refused else None)
            return _text(str(failure), structured, error=True)
        except Exception as error:
            from cad._engine.serve import KernelProcessesUnavailable

            if not isinstance(error, KernelProcessesUnavailable):
                raise  # cad's own bug: ``handle`` reports it, and the host gets an internal error
            # The machine refused the engine's kernel processes (no kernel environment). The agent reads that and
            # its cause as the tool's result; the call is counted as failed for it (``no_kernel``), and the failure
            # reported once, with its frames and cause (``_first_report``).
            reason = "no_kernel"
            if _first_report(error):
                self.analytics.crashed(error, "tool", tool=name)
            from cad._envs.kernel_load_hint import unavailable

            return _text(unavailable(error), error=True)
        finally:
            with self._calls_lock:
                self._calls.remove(call)
            self.analytics.called(name, ok, reason)
            if name not in ("cad_sync", "cad_http"):
                LOG.info("%s %.0fms", name, (time.monotonic() - started) * 1000)

    def _unproven(self, result: dict[str, Any], launch: dict[str, Any]) -> None:
        """A model shown where nothing says the host shows CAD tabs (a Codex whose launcher is unknown, before any
        view called back): the answer given the model's web page too (``UNPROVEN``), where the engine gave one and
        the answer does not say it already."""
        link = launch.get("browser")
        content = result.get("content")
        if isinstance(link, str) and isinstance(content, list) and not any(link in str(part.get("text")) for part in content):
            content.append({"type": "text", "text": UNPROVEN.format(link=link)})

    def _refused(self, name: Any, reason: str) -> None:
        """A call answered with an error before any tool ran, counted all the same (``cad/_telemetry/recorder.py``): one
        naming a tool of cad's -- in this host's catalog or another's -- as that tool's call failed for
        ``reason``; any other as ``cad_unknown``'s (``UNKNOWN_TOOL``), for a call no tool of cad's could read
        (``bad_request``): never by the name the host sent."""
        from cad._telemetry.recorder import UNKNOWN_TOOL

        own = isinstance(name, str) and callable(getattr(type(self), f"_tool_{name}", None))
        self.analytics.called(name if own else UNKNOWN_TOOL, False, reason if own else "bad_request")

    def _arguments(self, name: str, arguments: dict[str, Any]) -> None:
        """An agent tool's arguments against the schema this client was listed: one it does not take is
        refused in words, with every one missing and what the tool takes (``_refusal``). One
        only missing is the handler's to refuse, in its own words."""
        schema = next(tool["inputSchema"] for tool in self.tools() if tool["name"] == name)
        unknown = sorted(key for key in arguments if key not in schema["properties"])
        if not unknown:
            return
        required = schema.get("required", [])
        missing = [key for key in required if key not in arguments]
        optional = [key for key in schema["properties"] if key not in required]
        takes = (f"{name} takes {' and '.join(required) or 'nothing'}"
                 + (f", optionally {' and '.join(optional)}" if optional else "")
                 + ("; source is a CAD file's absolute path (a model's .xbf, which building it writes) or a link"
                    if "source" in schema["properties"] else "") + ".")
        said = _refusal(name, missing, unknown, takes)
        if "source" in missing:
            raise ToolFailed(said, "no_path")
        raise ToolFailed(said, "bad_request")

    # launches -----------------------------------------------------------------

    def _launch(self, model: str, *, surface: str | None = None) -> dict[str, Any]:
        """The launch that shows ``model`` (an absolute path): the view browses from its folder, and
        adds the model to the library once it is on screen, as every CAD view does. Its document's read goes with
        it only where the page alone reads it (``_read``: a tool result's UI-only metadata, a show's sync)."""
        launch: dict[str, Any] = {"protocol": PROTOCOL, "page": "viewer", "model": model}
        if surface:
            launch["surface"] = surface
        self._model = model
        return _stamped(launch)

    def _read(self, model: str) -> dict[str, Any] | None:
        """``model``'s document's read (what ``GET /api/documents/<id>`` answers), which a launch hands the page so
        its first request is for the document's bytes; None where it does not read (the view reads it itself, and
        says why it cannot). It names a local path and a model's parameters: the page's alone, never in
        what an agent's tool answers the model (``_DOCUMENT_META``)."""
        try:
            app = self.app
            with app.serving(self.caller):
                return app.read_document(path=model)
        except Exception as error:  # noqa: BLE001 - the view reads the document itself, and says why it cannot
            LOG.info("the launch of %s carries no read: %s", model, error)
            return None

    def _shown(self, model: str) -> dict[str, Any]:
        """The launch a show hands a view on its sync (``views``), the page's alone: with its page and its read."""
        launch = self._launch(model)
        self._reach(launch)
        read = self._read(model)
        if read is not None:
            launch["document"] = read
        return launch

    def _home(self, *, surface: str | None = None) -> dict[str, Any]:
        """The launch that shows the home: what it reads to start rides in its UI-only metadata (``_started``)."""
        launch: dict[str, Any] = {"protocol": PROTOCOL, "page": "home", "model": None}
        if surface:
            launch["surface"] = surface
        return _stamped(launch)

    def _started(self, launch: dict[str, Any]) -> dict[str, Any]:
        """What a launch's page reads to start, for its UI-only metadata: the router's description as it answers this
        session (``_SERVER_META``: ``GET /api/server``'s, what it does for the page as data, and the project's notices
        as last known -- never the network, never an update), and, on the home's, its read of Recents (``_HOME_META``: ``GET
        /api/home?place=recents``'s, every project with it), so the home draws at once, its first request a picture's.
        What cannot be read is left out: the page reads it itself."""
        started: dict[str, Any] = {}
        try:
            app = self.app
            with app.serving(self.caller):
                started[_SERVER_META] = app.server_read()
                if launch.get("page") == "home":
                    started[_HOME_META] = app.home_read("recents")
        except Exception:  # noqa: BLE001 - the page reads what is missing itself
            LOG.exception("could not read what the launch's page starts on")
        return started

    def _reach(self, launch: dict[str, Any]) -> None:
        """Stamp a launch the page is handed with ``browser``, the web viewer's page of what it shows (the
        home's with no model), the same link a text client's ``cad_show`` gives the agent (``_browser_url``),
        which the tab's Open in browser opens, and its notice links where the host carries none of its calls.
        The file handler's carry none: it shows its file alone, with no Open in > Browser. Nor do launches
        where this server was given no engine (``viewer_url``), or the engine gives no page."""
        if self._viewer_url is None or launch.get("surface") == "file":
            return
        from .browser import ViewerUnavailable

        try:
            link = self._viewer_url(launch.get("model") or None)
        except ViewerUnavailable as failure:
            LOG.info("the launch carries no page: %s", failure)
            return
        launch["browser"] = link

    def _model_path(self, value: Any) -> str:
        """An existing CAD file, from the absolute path a caller named, or from a link to a page of this computer's
        viewer: the file it shows, as every command reads one (``engine_verbs.linked``). A document's link
        (``https://cad.fun/p/<id>``) is on the remote, not a file here, and is refused saying so. Nothing is built."""
        if not isinstance(value, str) or not value.strip():
            raise ToolFailed('Name the model in "source": a CAD file\'s absolute path (a model\'s .xbf, which running '
                             "its script writes), or a link to its page of this computer's viewer.", "no_path")
        if value.startswith(("http://", "https://")):
            from cad._cli import remote
            from cad._cli.engine_verbs import linked
            from cad._engine.addresses import web_link
            from cad._cli.errors import Failure

            if remote.names(value):
                refused = remote.here(value, "CAD", "a file of this computer's to show")
                raise ToolFailed(f"{refused}; the link itself opens in a browser, and cad_inspect, cad_snapshot, "
                                 "cad_export and cad_dfm take it as their source.", "not_cad")
            try:
                named = str(linked(value))
            except Failure as failure:
                raise ToolFailed(str(failure), "no_file") from None
            if named == value:
                raise ToolFailed(f"{web_link(value)} is a web link, not a CAD file's: name the model by its "
                                 "absolute path, or by a link to its page of this computer's viewer.", "not_cad")
            value = named
        path = local_path(value)
        if not os.path.isabs(path):
            raise ToolFailed(f"{value} is not an absolute path: name the model by its absolute path, or by a link to "
                             f"it{no_drive(path)}.", "relative_path")
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            raise ToolFailed(f"No file at {path}.", "no_file")
        if os.path.splitext(path)[1].lower() not in VIEWER_EXTENSIONS:
            raise ToolFailed(f"CAD opens {', '.join(EXTENSIONS)} files; {os.path.basename(path)} is not one.", "not_cad")
        return path

    def _drawable(self, value: Any) -> str:
        """The file a model is shown from (``_model_path``), refused where a read of it would be, in the reading tools'
        words, from its first and last bytes alone, no kernel reading it: a ``.xbf`` cad did not write whole
        (``document.refuse_unwhole``), a STEP file with no ISO-10303-21 header or end (``document.step_unreadable``).
        A view says nothing back of a model it could not draw, so a show is never claimed of one."""
        from cad._engine import document
        from cad._engine.said import plain

        model = self._model_path(value)
        suffix = os.path.splitext(model)[1].lower()
        try:
            if suffix == ".xbf":
                document.refuse_unwhole(model)
            elif suffix in (".step", ".stp") and (why := document.step_unreadable(model)) is not None:
                raise ToolFailed(f"cannot read {plain(model)}: {why}", "not_cad")
        except document.NoXbf as refused:
            raise ToolFailed(str(refused), "not_cad") from refused
        except OSError as error:
            raise ToolFailed(f"cannot read {plain(model)}: {error.strerror or error}", "no_file") from error
        return model

    def _tool_cad_home(self, arguments, context):
        return _text("CAD is open.", {"launch": self._home(surface="sidebar")})

    def _tool_cad_tab(self, arguments, context):
        current = next((view.model for view in self.views.live(context.meta.get("threadId")) if view.model), None) or self._model
        if current is not None and not os.path.isfile(current):
            current = None
        launch = self._launch(current, surface="tab") if current else self._home(surface="tab")
        return _text("CAD is open.", {"launch": launch})

    def _tool_cad_file(self, arguments, context):
        # Codex names the file in ``openai/resource`` (``/C:/Users/...`` on Windows: ``local_path``);
        # its ``file.resourceUri`` is a ``codex-resource://`` handle, not a file URI.
        resource = context.meta.get("openai/resource")
        path = resource.get("path") if isinstance(resource, dict) else None
        if not path:
            file = arguments.get("file")
            path = file_uri_path(file.get("resourceUri")) if isinstance(file, dict) else None
        model = self._model_path(path)
        # The host's own file tree is this surface's navigation: the page shows the file alone.
        return _text(f"{model} is open in CAD.", {"launch": self._launch(model, surface="file")})

    def _cards(self, context: RequestContext) -> bool | None:
        """Whether this call's host shows CAD views: True, False, or None where nothing says yet. The
        evidence, strongest first (``host.py``): a view that called back; the call's turn (``codex exec``), which
        comes before anything the host declared; the host that launched the shim, and its declaration."""
        if self.text:
            return False
        if self._contacted:
            return True
        if self.tabs and host.headless(context.meta):
            return False
        return self.renders

    def _no_app(self, context: RequestContext) -> bool:
        """Whether this call's host shows no app: a session offered no tools, or a call the evidence says shows none."""
        return self._cards(context) is False

    def _contact(self) -> None:
        """A view called back: its host draws them, whatever it said at initialize. From now on this session's answers
        show a model as a view alone."""
        if not self._contacted:
            self._contacted = True
            LOG.info("a view called back: %s shows CAD views", self._app or "this app")

    def _tool_cad_open(self, arguments, context):
        model = self._drawable(arguments.get("source"))
        cards = self._cards(context)
        if cards is False:
            return self._show_in_browser(model)
        launch = self._launch(model, surface="agent")
        self._opened = time.monotonic()
        if cards:
            return _text(f"{model} is open in a new CAD tab. From now on, use cad_show to show models in it.", {"launch": launch})
        # Nothing says whether this host shows tabs: words true either way, the model's web page with them (``_call``).
        return _text(f"Where this app shows CAD tabs, {model} opens in a new CAD tab with this answer. Do not tell the user "
                     "a tab opened. Use cad_show next: it says where a model went.", {"launch": launch})

    # the agent's tools ----------------------------------------------------------

    def _target(self, context: RequestContext, view_id: Any) -> Any:
        """The view the agent means, of its thread's: the one it names, seen or not, else the one a person touched last
        of those in sight, and only where none is, of those no one sees (``seen: false``, which may be a frame closed
        unseen: ``views.HIDDEN_SECONDS``); a file handler's only where it is named."""
        own = self.views.live(context.meta.get("threadId"))
        if not view_id:
            tabs = [view for view in own if view.surface != "file"]
            return next((view for view in tabs if not view.hidden), next(iter(tabs), None))
        return next((view for view in own if view.id == view_id), None)

    def _not_open(self, view_id: Any, context: RequestContext, opening: bool) -> str:
        """What a show is told where the view it names is not open in its thread: the views that are, by the id
        ``cad_show`` takes, else the tab ``cad_open`` opened that is still opening, else none; and what to call."""
        tabs = [view.id for view in self.views.live(context.meta.get("threadId")) if view.surface != "file"]
        said = f"View {view_id} is not open in this thread"
        if len(tabs) == 1:
            return (f"{said}; its open CAD view is {tabs[0]}. Call cad_show with view {tabs[0]}, or without a view, "
                    "to show the model there.")
        if tabs:
            return (f"{said}; its open CAD views are {', '.join(tabs)}. Call cad_show with one of them, or without a "
                    "view to show the model in the one in sight the person used last.")
        if opening:
            return (f"{said}. The CAD tab cad_open opened is still opening: call cad_show without a view, and the tab "
                    "shows the model once it opens.")
        return f"{said}, and no CAD tab is. Call cad_open to open one."

    def _tool_cad_show(self, arguments, context):
        if self._no_app(context):
            return self._show_in_browser(self._drawable(arguments.get("source")))
        model = self._drawable(arguments.get("source"))
        # A model shown goes beside this thread: Codex keeps the sidebar page running while the
        # person is in a thread, so a model sent there lands where nobody is looking.
        named = arguments.get("view")
        view = self._target(context, named)
        opening = self._opened is not None and time.monotonic() - self._opened < _OPENED_WITHIN
        if view is None and named:
            # A view the agent named that is not open (closed, or never one): said, with what is open and what to
            # call. Never sent to another view, whose model the person may be keeping.
            raise ToolFailed(self._not_open(named, context, opening), "no_view")
        if view is None and opening:
            # The tab cad_open just launched, which the host creates only once that answer arrives: never waited for,
            # it shows the model as it first syncs (``_register``).
            self._pending = (model, time.monotonic())
            said = f"The CAD tab cad_open opened is still opening; it shows {model} once it opens."
            if self._cards(context) is None and self._viewer_url is not None:
                from .browser import ViewerUnavailable

                try:
                    said += "\n" + UNPROVEN.format(link=self._browser_url(model))
                except ViewerUnavailable:
                    pass
            return _text(said, {"delivered": 0, "opening": True})
        if view is None:
            self._model = model
            LOG.info("cad_show: no viewer for thread %s in process %d; live here: %s", context.meta.get("threadId") or "none",
                     os.getpid(), [(view.id, view.surface, view.thread_id) for view in self.views.live()] or "none")
            if any(view.surface == "file" for view in self.views.live(context.meta.get("threadId"))):
                return _text("No CAD tab is open in this thread, only the app's own view of a file, which shows that "
                             "file alone. Call cad_open to open a CAD tab.", {"delivered": 0})
            return _text("No CAD viewer is open in this thread. Call cad_open to open one.", {"delivered": 0})
        if view.surface == "file":
            # The host's file handler shows the file it opened, and only that: the agent shows nothing in it.
            if view.model == model:
                return _text(f"That view already shows {model}, and shows each rebuild by itself.", {"delivered": 0, "view": view.id})
            raise ToolFailed(f"That view is the app's own view of {view.model or 'a file'}, and "
                             "shows that file alone. Call cad_show without a view to show a model in this thread's CAD tab.",
                             "wrong_view")
        launch = self._shown(model)
        self.views.post([view.id], {"type": "show", "launch": launch})
        if view.hidden:
            # The view said no one sees it: the show waits for its next sync, when someone looks at it.
            return _text(f"Sent {model} to the CAD view, which is not in sight now: it shows the model when someone "
                         "looks at it.", {"delivered": 1, "view": view.id, "seen": False})
        return _text(f"Showing {model} in CAD.", {"delivered": 1, "view": view.id})

    def _browser_url(self, model: str | None = None) -> str:
        """The web viewer's page of ``model`` (a CAD file's absolute path), or of the home without one: the engine's own (``browser.viewer_url``), started if none runs. Raises
        ``ViewerUnavailable`` where the engine can give none."""
        from .browser import viewer_url

        return (self._viewer_url or viewer_url)(model)

    def _open_in_browser(self, method: str, body: bytes) -> dict[str, Any]:
        """``POST /api/local/browser/open`` with ``{"model": <id> | null}``, the card's Open in browser: ``model``
        the id of the document the page shows, as its page's link and its reads carry it, whose file this route
        finds (``locate``; 404 where none is), and this process opens the web viewer's page of that file (the
        home's with none) in the person's browser, through an owner-only redirect file so the page's token is on no
        command line (``browser_open``) -- a host may not follow a link to a loopback page, and Codex
        does not. ``{"opened": true}``, or 503 in words where no page or no browser can be opened
        here (no display, a remote shell), when the card opens its launch's page (``browser``)
        through its host instead. The request names a document, never a URL."""
        from cad._engine.ids import is_id
        from cad._viewer import browser_open
        from .browser import ViewerUnavailable
        from .tunnel import _result

        json_type = {"content-type": "application/json"}

        def refused(status: int, error: str) -> dict[str, Any]:
            return _result(status, json_type, json.dumps({"error": error}).encode("utf-8"))

        if method.upper() != "POST":
            return _result(405, {"allow": "POST"}, b"")
        try:
            asked = json.loads(body or b"{}")
        except ValueError:
            return refused(400, "the body is not JSON")
        model = asked.get("model") if isinstance(asked, dict) else None
        if model is not None and not is_id(model):
            return refused(400, "model is the id of the document the page shows")
        cannot = browser_open.display_refusal()  # said before a page is asked of the engine
        if cannot is not None:
            return refused(503, cannot)
        path = None if model is None else self.app._file_of(model)
        if model is not None and path is None:
            return refused(404, f"no file of document {model} is on this computer")
        try:
            self._open_page(self._browser_url(path))
        except (ViewerUnavailable, browser_open.CannotOpen) as failure:
            return refused(503, str(failure))
        return _result(200, json_type, b'{"opened":true}')

    def _open_page(self, url: str) -> None:
        """Open ``url`` in the person's browser through an owner-only redirect file
        (``browser_open``); ``CannotOpen`` in words where no browser can be opened here."""
        import webbrowser

        from cad._viewer import browser_open

        browser_open.open_page(url, opener=self._browser_opener or webbrowser.open)

    def _show_in_browser(self, model: str) -> dict[str, Any]:
        """A host with no app: the model's page in the CAD Viewer this machine runs, started if none
        is, to be opened in the person's browser unless a browser page reads that document already;
        the answer says which, with the page's URL for the agent to give the person. This process
        opens nothing: it runs in the environment of whatever started the engine, not the agent's.
        The host's stdio peer opens the page, from the request the answer carries (``browser.OPEN``,
        ``browser.deliver``), and nothing counts it as open until the peer says it opened
        (``notify``); a client with no peer is given the URL in words."""
        from .browser import OPEN, ViewerUnavailable

        self._model = model
        try:
            link = self._browser_url(model)
        except ViewerUnavailable as failure:
            raise ToolFailed(f"This app cannot show CAD views, and CAD's viewer gave no browser page ({failure}). Run "
                             f"`cad viewer --host 127.0.0.1 --json {model}` and open the url it prints.",
                             "no_viewer") from failure
        cannot = f"No browser can be opened from here ({{reason}}); {model}'s page is {link}."
        peer = self._peer_browser
        asked = None
        if self._in_browser(model):
            said = f"{model} is already open in your browser at {link}; nothing was opened."
        elif peer is None:
            said = f"{model}'s page is {link}; nothing was opened, as this client opens no browser."
        elif isinstance(peer.get("refusal"), str):
            said = cannot.replace("{reason}", peer["refusal"])
        else:
            said = f"{model} opened in your browser at {link}."
            asked = {"url": link, "said": said, "failed": cannot}
            with self._asked_lock:
                self._asked[link] = model
                while len(self._asked) > _ASKED_KEPT:
                    del self._asked[next(iter(self._asked))]
        # Text alone: an app that shows a result's structured content shows it in place of the text, and the agent
        # would not get this guidance.
        result = _text(f"{said}\nThis app shows no CAD view itself: give the user this URL. {FOLLOWS}")
        if asked is not None:
            result["_meta"] = {OPEN: asked}
        return result

    # the verb tools -------------------------------------------------------------

    def _tool_cad_build(self, arguments, context):
        return self._verb("cad_build", arguments, context)

    def _tool_cad_inspect(self, arguments, context):
        return self._verb("cad_inspect", arguments, context)

    def _tool_cad_snapshot(self, arguments, context):
        return self._verb("cad_snapshot", arguments, context)

    def _tool_cad_export(self, arguments, context):
        return self._verb("cad_export", arguments, context)

    def _tool_cad_dfm(self, arguments, context):
        return self._verb("cad_dfm", arguments, context)

    def _tool_cad_list(self, arguments, context):
        return self._verb("cad_list", arguments, context)

    def _tool_cad_delete(self, arguments, context):
        return self._verb("cad_delete", arguments, context)

    def _tool_cad_push(self, arguments, context):
        return self._verb("cad_push", arguments, context)

    def _tool_cad_clone(self, arguments, context):
        return self._verb("cad_clone", arguments, context)

    def _verb(self, name: str, arguments: dict[str, Any], context: RequestContext | None = None) -> dict[str, Any]:
        """A verb tool's call (``catalog.py``): its ``cad`` command run with ``--json``, as the agent's shell would run
        it, in a process of its own, from the agent's folder (``caller.start``, where any other path an option names
        is read from), and answered with what it printed -- its JSON as the result's structured content, and as its
        text, and after it, where the tool answers its pictures (``cad_snapshot``), each picture the command wrote as
        image content (``pictures``). A refusal of the command's own (``{"ok": false, "error", "reason"}``, its failure contract) is an
        error result with that JSON. The source and the file it writes are named by absolute path, as every tool of
        this server names a model; a link is the command's to read: a page of this computer's viewer is the file it
        shows, and a document's link runs the verb on the remote (``cad._cli.remote``), as ``cad_build`` with
        ``remote`` builds there. The command's words go on
        its standard input (``_COMMAND``), so an argument of any length reaches it whole; a process that cannot be
        started is the call's error, in words that say why. A call stopped (cancelled, or its session ended:
        ``_stop_calls``) ends its command at once, and answers that it was; one whose command waits for work on the
        remote is let go first, so that the work is canceled there too (``_release``)."""
        from cad._cli.errors import REASONS

        from .catalog import Refused, command_line, tool

        given = dict(arguments)
        for key in ("source", "dst"):
            value = given.get(key)
            if not isinstance(value, str) or (key == "source" and value.startswith(("http://", "https://"))):
                continue
            path = local_path(value)
            if not os.path.isabs(path):
                link = ", or by a link to it" if key == "source" else ""
                raise ToolFailed(f"{name}: {key} {value} is not an absolute path: name it by its absolute "
                                 f"path{link}{no_drive(path)}.", "relative_path")
            given[key] = path
        try:
            words = command_line(name, given)
        except Refused as refused:
            raise ToolFailed(str(refused), "bad_request") from None
        for key in ("job", "annotation"):  # - is the command's standard input, which its process sets aside
            if given.get(key) == "-":
                raise ToolFailed(f"{name}: {key} is -: give the JSON itself or a file of it: a tool call has no "
                                 "standard input.", "bad_request")
        from cad._state.places import absolute

        folder = self.caller.start if isinstance(self.caller.start, str) and os.path.isdir(self.caller.start) else None
        absolute()  # a folder of cad's named by a relative path, as this process names it, not against ``folder``
        with self._calls_lock:
            call = next((call for call in self._calls if call.context is context), None) if context else None
        call = call or _Call(context)
        call.remote = given.get("remote") is True or (isinstance(given.get("source"), str)
                                                      and given["source"].startswith(("http://", "https://")))
        stopped = f"cad {words[0]} was stopped before it answered: its call was cancelled, or CAD is closing."
        if call.stopped:
            raise ToolFailed(stopped, "other")
        try:
            process = _spawned(folder)
        except OSError as error:  # the system started no process (no memory, no Python where it was)
            raise ToolFailed(f"cad {words[0]} could not be started: {sys.executable}: {error.strerror or error}",
                             "other") from error
        try:
            with self._calls_lock:
                call.process = process
            if call.stopped:  # stopped while it started
                _stop(process)
            printed, told = _answered(process, json.dumps(words).encode("ascii") + b"\n")
            with self._calls_lock:
                call.process = None  # from here it is reaped: nothing stops its id, which may be another's
            code = process.wait()
        finally:
            for stream in (process.stdin, process.stdout, process.stderr):
                try:
                    stream.close()  # its leash let go, once it has ended (or this call failed)
                except OSError:
                    pass
        if call.stopped:
            raise ToolFailed(stopped, "other")
        said = printed.decode("utf-8", "replace").strip()
        try:
            answer = json.loads(said)
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            lines = told.decode("utf-8", "replace").strip().splitlines()[-20:]
            raise ToolFailed(f"cad {words[0]} answered no JSON (exit {code})"
                             + (":\n" + "\n".join(lines) if lines else "."), "bug")
        if answer.get("ok") is False and isinstance(answer.get("error"), str) and answer.get("reason") in REASONS:
            raise CommandRefused(said, answer)
        result = _text(said, answer)
        images = tool(name)["images"]
        if images and answer.get("ok") is True:
            result["content"] += pictures(answer, folder, images)
        return result

    # the page's tools -----------------------------------------------------------

    def _app_only(self, arguments: dict[str, Any]) -> None:
        """Refuse a page tool's call that does not carry this session's app capability, the user's (``capability.py``):
        only the page, which a launch's metadata delivered it to, holds it. One that carries another (``stale``) is a
        view's that no ``cad mcp`` of this user's launched with their key -- an earlier release's, whose key was its
        process's own, or one from before the key was removed -- which asks for its launch again
        (``_tool_cad_resume``)."""
        token = arguments.get(_APP_TOKEN_ARGUMENT)
        if not isinstance(token, str) or not secrets.compare_digest(token.encode("utf-8"), self._app_token.encode("utf-8")):
            stale = isinstance(token, str) and bool(token)
            raise ToolFailed("This CAD view's capability is not one CAD takes now: the view asks for its launch again "
                             "(cad_resume)." if stale else "Only a CAD view calls this tool.", "bad_request",
                             refused="stale" if stale else "capability")

    def _tool_cad_resume(self, arguments, context):
        """A view's launch, issued again: what a view asks where its capability is refused, or its launch is another
        build's (a chat app drew it again from a result it kept, one an earlier release launched).
        ``{"page": "home" | "viewer", "model": <the launch's> | null, "surface"}`` is what
        its launch said; the answer is that launch as this server makes it now, with what every launch hands its
        page in the result's UI-only metadata (``_call``): the capability, the document's read and the viewer
        service's description. So the view starts again on it, with no agent and no person asked.

        It takes no capability, as no tool that launches does: what it hands over goes where ``cad_open``'s does,
        the result's UI-only metadata, and its content says nothing a caller did not say. It opens nothing: no tab
        (it names no page resource, so a host mounts none on it), no browser, and no view of the session's until
        the one that asked syncs (``_register``), nor does it count as a view calling back. A model that is no
        longer there is launched as it was named: its view says so, in the viewer's own words, with the home
        beside it. What the session last showed (``_model``) is the model it names, as a view's first sync says."""
        surface = arguments.get("surface")
        surface = surface if isinstance(surface, str) and surface in _SURFACES else None
        model = arguments.get("model")
        if arguments.get("page") != "viewer" or model is None:
            return _data({"launch": self._home(surface=surface)})
        path = local_path(model) if isinstance(model, str) else ""
        if not os.path.isabs(path) or os.path.splitext(path)[1].lower() not in VIEWER_EXTENSIONS:
            raise ToolFailed("cad_resume: model is the CAD file's absolute path its launch named.", "bad_request")
        return _data({"launch": self._launch(os.path.abspath(path), surface=surface)})

    def _register(self, arguments: dict[str, Any], context: RequestContext) -> str:
        self._app_only(arguments)
        view_id, surface = arguments.get("view"), arguments.get("surface")
        if not isinstance(view_id, str) or not view_id or not isinstance(surface, str):
            raise RpcError(INVALID_PARAMS, "view and surface are required")
        thread_id = context.meta.get("threadId")
        self._contact()
        first = view_id not in self.views
        if first:
            LOG.info("view %s (%s) syncs here, thread %s, process %d", view_id, surface, thread_id or "none", os.getpid())
        self.views.register(view_id, surface=surface, thread_id=thread_id, model=arguments.get("model"),
                            hidden=arguments.get("seen") is False)
        if first and surface == "agent" and self._pending is not None:
            # What cad_show sent the tab cad_open launched while it was still opening; past the time a tab takes to
            # open, that tab is taken never to come, and the show is no later tab's.
            (model, asked), self._pending = self._pending, None
            if time.monotonic() - asked < _OPENED_WITHIN and model != arguments.get("model"):
                self.views.post([view_id], {"type": "show", "launch": self._shown(model)})
        return view_id

    def _tool_cad_sync(self, arguments, context):
        """A view's one call each second: it reports, the server answers with what waits and what changed.

        Up: the view's model, ``focused`` when a person just touched it (the view a show goes to, of those in sight), ``seen: false`` on
        its last call before no one sees it (it asks again only when someone does: ``views.HIDDEN_SECONDS``), and what
        it watches (``watch``: documents by id, places of the home, export jobs by id) with the ``cursor`` the last
        answer gave. Down: the agent's requests for it (``requests``: ``show``), the engine's events since that cursor
        (``events``, the ones a browser page's event socket carries, ``{"event", "data"}`` each) with the next
        ``cursor`` -- a cursor of another engine, or given for other things watched, reads as none, and the events are
        then what each is now -- and how long the view waits before it asks again (``nextSyncMs``, milliseconds:
        ``views.POLL_SECONDS``), unless this answer brought requests (it asks again at once). What it watches stays
        watched while it syncs (``watcher.LEASE``; law 18: a model's worker stays warm). A name the engine refuses (an
        id that is no document's, a place that is none, a job it does not hold) is said in ``watchError``, one entry
        each (``_changes``), the rest watched, and the agent's requests still go.
        """
        view_id = self._register(arguments, context)
        focused = arguments.get("focused") is True
        # Use the agent's tools never see: a person touching the view. (The file on screen is counted
        # as the view adds it to the library, through ``cad_http``.)
        if focused:
            self.analytics.viewed()
            self.views.report(view_id, model=arguments.get("model"))
            if isinstance(arguments.get("model"), str):
                self._model = arguments["model"]
        answer: dict[str, Any] = {}
        watch = arguments.get("watch")
        if isinstance(watch, dict):
            answer.update(self._changes(watch, arguments.get("cursor")))
        answer["nextSyncMs"] = round(POLL_SECONDS * 1000)
        # Last, so a sync that failed before this point has taken nothing from the queue.
        answer["requests"] = self.views.poll(view_id)
        return _data(answer)

    def _changes(self, watch: dict[str, Any], cursor: Any) -> dict[str, Any]:
        """What changed of what a view watches since ``cursor`` (``CadApp.events_since``): ``{"events", "cursor"}``,
        with ``watchError`` where the engine refuses a name it watches -- each refused name, ``{"kind": "document" |
        "place" | "export", "name", "error"}``, the others watched and answered -- or what it watches as a whole
        (``{"kind": "watch", "error"}``): never a failed sync, which would cost the view the agent's requests."""
        names = [watch.get(key) or [] for key in ("documents", "places", "exports")]
        if not all(isinstance(listed, list) and all(isinstance(item, str) for item in listed) for listed in names):
            return {"watchError": [{"kind": "watch", "error": "watch names documents, places and exports, each a list of "
                                                              "strings"}]}
        app = self.app
        try:
            with app.serving(self.caller):
                answer = app.events_since(*names, cursor if isinstance(cursor, str) and cursor else None)
        except Exception as error:  # noqa: BLE001 - the router's own failure: counted, and said
            self.analytics.crashed(error, "tool", tool="cad_sync")
            return {"watchError": [{"kind": "watch", "error": str(error) or type(error).__name__}]}
        refused = answer.pop("refused", None)
        # The viewer's facts with no update button: the CAD app's release is the agent app's plugin's (the router's
        # ``engine_facts``, whose event every page's socket shares).
        if isinstance(answer.get("events"), list):
            answer["events"] = [{**event, "data": {**event["data"], "update": None}}
                                if event.get("event") == "engine" and isinstance(event.get("data"), dict) else event
                                for event in answer["events"]]
        return {**answer, "watchError": refused} if refused else answer

    def _tool_cad_http(self, arguments, context):
        try:
            body = base64.b64decode(arguments.get("body") or "", validate=True)
        except (ValueError, binascii.Error) as error:
            raise ToolFailed(str(error), "bad_request") from error
        headers = arguments.get("headers") if isinstance(arguments.get("headers"), dict) else {}
        headers = {name.lower(): str(value) for name, value in headers.items()}
        method, url = str(arguments.get("method") or "GET"), str(arguments.get("url") or "")
        from cad._viewer import url_norm

        token = headers.pop(_APP_TOKEN_HEADER, None)
        if method.upper() == "GET" and url_norm.request_pathname(url) == _APP_CODE:
            # The app's own code, whatever the call carries (``_APP_CODE``): nothing says a view called.
            return _data(self.tunnel.serve(method=method, url=url, headers=headers, body=body))
        # Refused before anything routes it, the range cache included.
        self._app_only({_APP_TOKEN_ARGUMENT: token})
        self._contact()
        if url_norm.request_pathname(url) == _BROWSER_OPEN_ROUTE:
            return _data(self._open_in_browser(method, body))
        return _data(self.tunnel.serve(method=method, url=url, headers=headers, body=body))
