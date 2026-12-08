"""The MCP server at ``/mcp``: the agent's tools on the hosted service, with the local server's names, arguments and
answers (``cad/_mcp/server.py``), over an account where the local one has a computer's files.

**The transport** is MCP's streamable HTTP, stateless: each message is one POST, answered as JSON in the response to
it, and forgotten; no session, no stream of the server's own (any other method is 405, ``Allow: POST``). A body is
``application/json`` (415 otherwise), one JSON-RPC message or, for a client of 2025-03-26 (the revision whose servers
must take them, which sends no ``MCP-Protocol-Version``), a batch; one past ``MESSAGE_BYTES`` is refused (413). A
notification, or a response, is taken and answered 202. The revisions are the local server's (``PROTOCOL_VERSIONS``),
an ``initialize`` asking another answered with the newest, and an ``MCP-Protocol-Version`` not among them refused
(400). Who calls is sign-in's to say (``auth.routes.Auth.mcp``): a personal token, or an access token issued for this
resource (``<ORIGIN>/mcp``; one of the API's audience is none here), of an account not suspended; without one, 401
with the challenge naming the resource's metadata. Each tool needs its scope, ``cad:read`` to read and ``cad:build``
to change the account (``SCOPE``): a call whose token lacks it is 403, ``WWW-Authenticate: Bearer
error="insufficient_scope"`` naming the scopes to ask for.

**An answer** is at most ``ANSWER_BYTES`` as the function sends it (a function answers 6 MB at most): the largest
honest one is ``cad_http``'s, a reply of 4 MiB of body, 5.6 MB as base64 (``tunnel.MAX_REPLY_BYTES``). A tool's result
past it is answered as the tool's error, saying so; any other answer, as JSON-RPC's internal error.

**The tools** (``tools/list``), each as the local server lists it where it has it:

* ``cad_open {source}`` and ``cad_show {source, view?}``: a document shown in a CAD view, ``source`` its path in the
  account or a link (the account's own document's, or a share's: ``resolve``). ``cad_open`` answers the launch the
  CAD app's page mounts (``tunnel.Page``, the resource its ``_meta`` names) with, in its UI-only ``_meta``, the view's
  capability, the document's read and the service's facts; ``cad_show`` sends a launch to a view that syncs
  (``views.Views``: the one named, else the one in sight a person touched last, else one no one sees, said so), or to
  the tab ``cad_open`` opened that is still opening, and says where it went.
* ``cad_sync`` and ``cad_http``, the page's own calls (``_meta.ui.visibility: ["app"]``), each refused without the
  view's capability (``app``; ``x-cad-app`` for ``cad_http``): a view's sync (the agent's requests for it, the events
  of what it watches since its cursor, ``events.since``, and ``nextSyncMs``, ``views.POLL_SECONDS``), and its requests
  of this service's routes (``tunnel.Tunnel``), of which the app's own code (``GET /app``, the deployment's one file
  for everyone) is answered whatever the call carries. ``cad_resume {page, model?, surface?}``, the page's too, is a
  view's launch issued again, as the local server issues one: what a view asks where its capability is refused (the
  stage's secret was changed since its launch) or its launch is another build's. It takes no capability and hands one
  over where every launch does, in the result's UI-only ``_meta``, to an asker with the scope to read.
* ``cad_list {place?, search?}``: the home's read of a place (``GET /api/home``'s), as ``cad list --json`` answers it;
  ``cad_delete {source}``: the account's document deleted, with its name and link (destructive: the local tool forgets
  a file and deletes nothing); ``cad_push {name, text? | content? | sha256 + size}``: a file put in the account as
  the next version of its document of that name; ``cad_clone {link, folder?}``: a share copied into the account.
* With the task mechanism (``tasks.Tasks``: a deployment with the CAD functions), the CAD tools: ``cad_build``, the
  catalogue's verb tools and ``cad_wait`` (``tools.py``), and MCP's tasks (``tasks/get``, ``tasks/result``,
  ``tasks/cancel``): each is a task of that one mechanism, which ``/api/tasks`` reads too.

The capability a launch hands the page is the account's, a digest of it under the stage's origin secret
(``Settings.origin_secret``): it is the same for every view of the account and every function instance, and no
other account's. So a view a chat app draws again from a result it kept goes on after any deployment, as a
computer's view goes on through the next ``cad mcp``; one that carries another capability (``stale``) asks for its
launch again.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import sys
import traceback
from collections.abc import Callable
from typing import Any

from cad._engine.ids import is_id
from cad._share import sharing
from cad._viewer import url_norm
from cad._viewer.home import parse_place
from cad._viewer.http_app import ApiError
from cad._viewer.pages import PAGE_PREFIX

from . import documents, events
from .auth.basics import origin_of, said_length
from .auth.provider import cors
from .storage import Conflict, Missing, TooLarge, Withheld, blob_key
from .tools import ENDED, RELATED_TASK, WAIT_SECONDS, Failed, Tools, checked, task_of
from .tunnel import MIME, RESOURCE_META, Page, Tunnel
from .views import POLL_SECONDS, Views
from .who import Asker

__all__ = ["ANSWER_BYTES", "INLINE_BYTES", "MESSAGE_BYTES", "PROTOCOL", "PROTOCOL_VERSIONS", "McpServer"]

NAME = "cad"
TITLE = "CAD"
# The launch/view protocol the CAD app's page speaks (the local server's ``PROTOCOL``).
PROTOCOL = 11
# The MCP revisions this server speaks, newest first, and those whose clients send batches: the local server's.
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
BATCHED = frozenset({"2025-03-26"})
# The most one message carries (its whole body): a function is given 6 MB at most, and the largest honest call,
# cad_push with INLINE_BYTES as base64 and its envelope, is about 4.2 MB.
MESSAGE_BYTES = 5 * 1024 * 1024
# The most one answer carries, as the function sends it (its body as a JSON string): under the 6,291,456 bytes a
# function answers, with room for its status and headers.
ANSWER_BYTES = 6_000_000
# The most bytes cad_push takes in its call: past it, the client PUTs the file to the link it answers.
INLINE_BYTES = 3 * 1024 * 1024
# The most text of a clone's scripts its answer carries.
_CLONED_CODE = 256 * 1024
_PARSE_ERROR, _INVALID_REQUEST, _METHOD_NOT_FOUND, _INVALID_PARAMS, _INTERNAL = -32700, -32600, -32601, -32602, -32603
_RESOURCE_NOT_FOUND = -32002
_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-0.86 -1.2 5.56 5.56" fill="currentColor">'
    '<path d="M0 0H3V1.5H1.5V2.5H3V4H0Z"/>'
    '<path opacity=".55" d="M0 0L.84-.84H3.84L3 0ZM1.5 2.5L2.34 1.66H3.84L3 2.5Z"/>'
    '<path opacity=".3" d="M3 0L3.84-.84V.66L3 1.5ZM3 2.5L3.84 1.66V3.16L3 4ZM1.5 1.5L2.34.66V1.66L1.5 2.5Z"/>'
    "</svg>"
)
ICON = {"src": "data:image/svg+xml;base64," + base64.b64encode(_ICON_SVG.encode("utf-8")).decode("ascii"),
        "mimeType": "image/svg+xml", "sizes": ["any"]}
FORMATS = "XBF, STEP, STL, 3MF, GLB, DXF"
INSTRUCTIONS = (
    f"CAD shows the CAD documents of your cad.fun account ({FORMATS}) in a viewer tab beside the chat. To show one, "
    "call cad_show with its path in your account (parts/bracket.xbf) or its link (https://cad.fun/p/<id>, a share's "
    "too): it switches an open viewer and never opens a tab. Only when cad_show reports no open viewer, call "
    "cad_open, once. Viewers follow every new version of a document, so never reopen after a change. cad_list lists "
    "the account's documents, cad_push puts a file in it, cad_clone copies a share into it and cad_delete deletes one."
)
WORK = (" To build a model, call cad_build with its script's path in your account and its text. To read a document, "
        "draw it into a PNG, export it or check that it can be made, call cad_inspect, cad_snapshot, cad_export or "
        "cad_dfm with its path or link: each answers its `cad` command's JSON. A call still running after "
        f"{WAIT_SECONDS:.0f} s answers its task: wait for it with cad_wait.")
UNPROVEN = "Until a CAD tab opens in this thread, give the user this link too, to open the model in their browser: {link}"

_HOSTED_SOURCE = ("The document: its path in your account (parts/bracket.xbf) or a link (https://cad.fun/p/<id>: your "
                  "own document's or a share's).")
_SOURCE = {"type": "string", "description": _HOSTED_SOURCE}
_VIEW = {"type": "string", "description": "A view id from an earlier cad_show; defaults to the most recently used viewer."}
_READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
_APP_TOKEN_META = "dev.texttocad/httpToken"
_APP_TOKEN_HEADER = "x-cad-app"
_APP_TOKEN_ARGUMENT = "app"
_APP_TOKEN_SCHEMA = {"type": "string", "description": "The view's capability, from its launch's metadata."}
_DOCUMENT_META = "dev.texttocad/document"
_SERVER_META = "dev.texttocad/server"
_AGENT_TOOLS = ("cad_open", "cad_show")
_PAGE_TOOLS = ("cad_resume", "cad_sync", "cad_http")
_SURFACES = ("sidebar", "tab", "agent", "file")
# The app's own code, answered whatever capability the call carries (the local ``_APP_CODE``).
_APP_CODE = "/app"
_JSON = "application/json; charset=utf-8"
_NO_CACHE = (("cache-control", "no-store"),)
# The scope each of the server's own tools needs (the CAD tools': ``Tools.scope``).
SCOPE = {"cad_open": "cad:read", "cad_show": "cad:read", "cad_sync": "cad:read", "cad_http": "cad:read",
         "cad_resume": "cad:read",
         "cad_list": "cad:read", "cad_push": "cad:build", "cad_clone": "cad:build", "cad_delete": "cad:build"}


def _object(properties: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties or {}, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


_WATCH = _object({"documents": {"type": "array", "items": {"type": "string"}},
                  "places": {"type": "array", "items": {"type": "string"}},
                  "exports": {"type": "array", "items": {"type": "string"}}})


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code, self.data = code, data


class ToolFailed(Exception):
    """A tool call that fails as its result says: ``reason`` why (``cad._cli.errors``' codes); ``command`` where the
    tool answers as a command does (its failure ``{"ok": false, "error", "reason"}``, the result's JSON)."""

    def __init__(self, message: str, reason: str, *, command: bool = False, refused: str | None = None) -> None:
        super().__init__(message)
        self.reason, self.command, self.refused = reason, command, refused


class Insufficient(Exception):
    """A call that needs ``scope``, which its token lacks."""

    def __init__(self, scope: str, what: str) -> None:
        super().__init__(f"{what} needs the {scope} scope")
        self.scope = scope


def _text(text: str, structured: dict[str, Any] | None = None, *, error: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
    if structured is not None:
        result["structuredContent"] = structured
    if error:
        result["isError"] = True
    return result


def _data(structured: dict[str, Any]) -> dict[str, Any]:
    """A result only the page reads."""
    return {"content": [], "structuredContent": structured}


def _answered(answer: dict[str, Any]) -> dict[str, Any]:
    """A command's JSON as its tool answers it: the text and the structured content."""
    return _text(json.dumps(answer, ensure_ascii=False), answer)


def _sent(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _carried(payload: Any) -> int:
    """How many bytes ``payload`` takes in the function's answer: its JSON, as the JSON string it is sent as."""
    return len(json.dumps(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))).encode("utf-8"))


def _rpc_error(ident: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": ident, "error": error}


def _kind(name: str) -> str | None:
    """The kind a document's own file of ``name`` is, by its suffix (``sharing.KINDS``), or None."""
    lowered = name.lower()
    return next((kind for kind, suffixes in sharing.KINDS.items() if lowered.endswith(suffixes)), None)


class McpServer:
    """The MCP server (the module), over the route table ``app`` (its store, its facts, sign-in's ``auth``), the
    views table and, where the app has it, the task mechanism (``app.tasks``)."""

    def __init__(self, app: Any, views: Views, secret: Callable[[], str | None] | None = None) -> None:
        self.app, self.views = app, views
        self.store = app.store
        self.page = Page(app.store)
        self.tunnel = Tunnel(app, app.store)
        self.secret = secret or (lambda: None)
        self.work = Tools(app.tasks, self._resolve) if getattr(app, "tasks", None) is not None else None
        # The origin the call being answered was asked at (``origin_of``): what a link it answers names. A function
        # instance answers one request at a time.
        self._origin = ""

    # --- the transport ---------------------------------------------------------------------------------------------

    def serve(self, request: Any, response: Any, asker: Asker, challenge: Callable[..., str]) -> None:
        """One HTTP request to ``/mcp`` of a caller sign-in let through (the module)."""
        headers = cors(request, _NO_CACHE)
        self._origin = origin_of(request)

        def send(status: int, payload: Any, more: tuple[tuple[str, str], ...] = ()) -> None:
            response.send_bytes(status, _sent(payload) if payload is not None else b"",
                                _JSON if payload is not None else "", [*headers, *more])

        if request.method != "POST":
            return send(405, {"error": "method_not_allowed",
                              "hint": "This MCP server is stateless: POST each message; it opens no stream."},
                        (("allow", "POST"),))
        if request.header("content-type").split(";")[0].strip().lower() != "application/json":
            return send(415, _rpc_error(None, _INVALID_REQUEST, "Content-Type is application/json."))
        accept = request.header("accept")
        if accept and not any(each in accept.lower() for each in ("application/json", "*/*", "application/*")):
            return send(406, _rpc_error(None, _INVALID_REQUEST, "Accept application/json: every answer is JSON."))
        version = request.header("mcp-protocol-version") or None
        if version is not None and version not in PROTOCOL_VERSIONS:
            return send(400, _rpc_error(None, _INVALID_REQUEST, f"MCP-Protocol-Version {version} is not served: "
                                                                f"{', '.join(PROTOCOL_VERSIONS)}"))
        said = said_length(request)
        if said is None:
            return send(400, _rpc_error(None, _INVALID_REQUEST, "The request's Content-Length is not a number."))
        if said > MESSAGE_BYTES or len(request.body() or b"") > MESSAGE_BYTES:
            return send(413, _rpc_error(None, _INVALID_REQUEST, (
                f"A message to this server carries {MESSAGE_BYTES // 2 ** 20} MiB at most (its whole body): put a "
                "larger file in the account by the upload link cad_push answers when called with its sha256 and size.")))
        try:
            message = json.loads(request.body() or b"")
        except (ValueError, UnicodeDecodeError):
            return send(400, _rpc_error(None, _PARSE_ERROR, "The body is not JSON."))
        batch = isinstance(message, list)
        if batch and (not message or (version is not None and version not in BATCHED)):
            return send(400, _rpc_error(None, _INVALID_REQUEST, "A batch is taken from a client of 2025-03-26 alone, "
                                                                "and holds at least one message."))
        try:
            answers = [answer for each in (message if batch else [message])
                       if (answer := self._message(each, asker, request)) is not None]
        except Insufficient as lacking:
            asked = [scope for scope in ("cad:read", "cad:build") if scope == lacking.scope or scope in asker.scopes]
            return send(403, {"error": "insufficient_scope", "hint": f"{lacking}: sign in again asking for it."},
                        (("www-authenticate", challenge("insufficient_scope", asked)),))
        if not answers:
            return send(202, None)
        send(200, answers if batch else answers[0])

    def _message(self, message: Any, asker: Asker, request: Any) -> dict[str, Any] | None:
        """One JSON-RPC message's answer; None for a notification or a response, which are answered nothing."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _rpc_error(None, _INVALID_REQUEST, "A message is one JSON-RPC 2.0 object.")
        method = message.get("method")
        if not isinstance(method, str) or "id" not in message:
            return None
        ident = message["id"]
        if not isinstance(ident, (str, int)) or isinstance(ident, bool):
            return _rpc_error(None, _INVALID_REQUEST, "A request's id is a string or a number.")
        params = message.get("params") if message.get("params") is not None else {}
        if not isinstance(params, dict):
            return _rpc_error(ident, _INVALID_PARAMS, "params is an object.")
        try:
            result = self._dispatch(method, params, asker, request)
        except RpcError as error:
            return _rpc_error(ident, error.code, str(error), error.data)
        except Insufficient:
            raise
        except Exception as error:  # noqa: BLE001 -- a mistake of ours: logged whole, said by its kind alone
            traceback.print_exc(file=sys.stderr)
            return _rpc_error(ident, _INTERNAL, f"The MCP server failed to answer ({type(error).__name__}).")
        answer = {"jsonrpc": "2.0", "id": ident, "result": result}
        if _carried(answer) > ANSWER_BYTES:
            said = f"The answer is past the {ANSWER_BYTES:,} bytes one answer of this server carries."
            if method == "tools/call":
                return {"jsonrpc": "2.0", "id": ident, "result": _text(said + " Ask for less of it.", error=True)}
            return _rpc_error(ident, _INTERNAL, said)
        return answer

    # --- the methods -----------------------------------------------------------------------------------------------

    def _dispatch(self, method: str, params: dict[str, Any], asker: Asker, request: Any) -> dict[str, Any]:
        if method == "initialize":
            return self._initialize(params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": self.tools()}
        if method == "tools/call":
            return self._call(params, asker, request)
        if method == "resources/list":
            return {"resources": [{"uri": self.page.uri, "name": "CAD", "title": TITLE, "mimeType": MIME,
                                   "_meta": RESOURCE_META}]}
        if method == "resources/templates/list":
            return {"resourceTemplates": []}
        if method == "resources/read":
            uri = params.get("uri")
            if not self.page.owns(uri):
                raise RpcError(_RESOURCE_NOT_FOUND, f"no resource {uri}")
            return {"contents": [{"uri": uri, "mimeType": MIME, "text": self.page.html(), "_meta": RESOURCE_META}]}
        if self.work is not None and method in ("tasks/get", "tasks/result", "tasks/cancel"):
            return self._task(method, params, asker)
        raise RpcError(_METHOD_NOT_FOUND, f"{method} is not supported")

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        requested = params.get("protocolVersion")
        capabilities: dict[str, Any] = {"tools": {"listChanged": False}, "resources": {"listChanged": False}}
        if self.work is not None:
            capabilities["tasks"] = {"cancel": {}, "requests": {"tools": {"call": {}}}}
        return {
            "protocolVersion": requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": capabilities,
            "serverInfo": {"name": NAME, "title": TITLE, "version": self.app.facts.release, "icons": [ICON]},
            "instructions": INSTRUCTIONS + (WORK if self.work is not None else ""),
        }

    # --- the catalogue -------------------------------------------------------------------------------------------

    def tools(self) -> list[dict[str, Any]]:
        uri = self.page.uri
        agent_open = {"ui": {"resourceUri": uri}, "openai/iconStyle": "monochrome",
                      "openai/ui": {"preferredModelDisplayMode": "fullscreen"}}
        listed = [
            {"name": "cad_open", "title": TITLE, "icons": [ICON], "annotations": _READ_ONLY, "_meta": agent_open,
             "description": (f"Open a NEW CAD viewer tab beside the chat showing a document of your account or a "
                             f"share ({FORMATS}). Every call opens another tab, so call it only when cad_show reports "
                             "that no viewer is open, and never again after a change: open viewers refresh by "
                             "themselves."),
             "inputSchema": _object({"source": _SOURCE}, ["source"])},
            {"name": "cad_show", "title": "Show in CAD", "icons": [ICON], "annotations": _READ_ONLY,
             "description": ("Show a model in the CAD viewer already open in this thread, switching it if another "
                             "model is showing. Never opens a tab. Reports whether a viewer took it; if none is open, "
                             "call cad_open."),
             "inputSchema": _object({"source": _SOURCE, "view": _VIEW}, ["source"])},
            *(self.work.listed() if self.work is not None else ()),
            {"name": "cad_list", "title": "cad list", "annotations": {**_READ_ONLY, "idempotentHint": True},
             "description": ("List what the home shows of your account, a place at a time: recents (its documents, "
                             "starred first, then the latest changed) or starred. Answers the home's own read of the "
                             "place, as `cad list --json` does: its rows (each a document's: its id, kind, name, "
                             "link, path in your account, version, size, when it changed, whether it is starred and "
                             "shared), and whether the place held more than it lists (truncated)."),
             "inputSchema": _object({
                 "place": {"type": "string", "description": "recents (the default) or starred; projects lists none."},
                 "search": {"type": "string", "description": "Only the place's documents whose name or path holds "
                                                             "every word, whatever its case."}}),
             "outputSchema": {"type": "object"}},
            {"name": "cad_push", "title": "Push a file",
             "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
                             "openWorldHint": False},
             "description": (f"Put a file in your account at a name, as the next version of its document there "
                             f"({FORMATS}): send its bytes in the call, {INLINE_BYTES // 2 ** 20} MiB at most, as text "
                             "for a text file (a STEP, a DXF) or as content, base64. Answers the document's read and "
                             "link (https://cad.fun/p/<id>). For a larger file, call it with the file's sha256 and "
                             "size instead: it answers a link to PUT the bytes to (with the headers it names, within "
                             "15 minutes); then call it again with the same three, and it answers the same."),
             "inputSchema": _object({
                 "name": {"type": "string", "description": "Its path in your account, with its kind's suffix: "
                                                           "parts/motor.step."},
                 "text": {"type": "string", "description": "The file's text, as UTF-8."},
                 "content": {"type": "string", "description": "The file's bytes, base64."},
                 "sha256": {"type": "string", "description": "The file's SHA-256, in hex: a file sent by its link."},
                 "size": {"type": "integer", "description": "The file's size in bytes, with sha256."}}, ["name"]),
             "outputSchema": {"type": "object"}},
            {"name": "cad_clone", "title": "Clone a share",
             "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
                             "openWorldHint": False},
             "description": ("Copy a share (https://cad.fun/p/<id>) into your account: its document, and its source "
                             "where it was shared with it, in one folder, the share's name by default. Answers the "
                             "new document's read and link, and its scripts' text, to edit and build."),
             "inputSchema": _object({
                 "link": {"type": "string", "description": "The share's link: https://cad.fun/p/<id>."},
                 "folder": {"type": "string", "description": "The folder of your account it goes in."}}, ["link"]),
             "outputSchema": {"type": "object"}},
            {"name": "cad_delete", "title": "cad delete",
             "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True,
                             "openWorldHint": False},
             "description": ("Delete a document of your account, by its path there or its link: every version of "
                             "it, its name and its link, which stops working for anyone it was shared with. It "
                             "cannot be undone. Answers what it deleted (its row as the home listed it)."),
             "inputSchema": _object({"source": {"type": "string", "description": (
                 "The document: its path in your account (parts/bracket.xbf) or its link (https://cad.fun/p/<id>).")}},
                 ["source"]),
             "outputSchema": {"type": "object"}},
            *self._page_tools(),
        ]
        return listed

    @staticmethod
    def _page_tools() -> list[dict[str, Any]]:
        def app(name: str, title: str, description: str, schema: dict[str, Any],
                annotations: dict[str, Any] = _READ_ONLY) -> dict[str, Any]:
            return {"name": name, "title": title, "description": description, "inputSchema": schema,
                    "annotations": annotations, "_meta": {"ui": {"visibility": ["app"]}}}

        return [
            app("cad_resume", "CAD resume", "This view's launch, issued again: what it was opened to show, for a "
                "view drawn again from a result its chat kept.",
                _object({"page": {"type": "string", "enum": ["home", "viewer"]}, "model": {"type": ["string", "null"]},
                         "surface": {"type": "string"}}, ["page"])),
            app("cad_sync", "CAD sync", "This view's one call every few seconds: what it shows and watches, and what "
                "is waiting for it and what changed since its cursor.",
                _object({"view": {"type": "string"}, "surface": {"type": "string"},
                         "model": {"type": ["string", "null"]}, "focused": {"type": "boolean"},
                         "seen": {"type": "boolean"}, "watch": _WATCH, "cursor": {"type": "string"},
                         _APP_TOKEN_ARGUMENT: _APP_TOKEN_SCHEMA}, ["view", "surface", _APP_TOKEN_ARGUMENT])),
            app("cad_http", "CAD HTTP request", "This view's request of one of the CAD service's routes; the reply is "
                "its HTTP status, headers and base64 body.",
                _object({"method": {"type": "string"}, "url": {"type": "string"},
                         "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                         "body": {"type": "string", "description": "Base64-encoded request body."}}, ["method", "url"]),
                {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}),
        ]

    # --- calls ---------------------------------------------------------------------------------------------------

    def _call(self, params: dict[str, Any], asker: Asker, request: Any) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments") if params.get("arguments") is not None else {}
        if not isinstance(arguments, dict):
            raise RpcError(_INVALID_PARAMS, "arguments must be an object")
        scope = SCOPE.get(name) if isinstance(name, str) else None
        if scope is None and self.work is not None and isinstance(name, str):
            scope = self.work.scope(name)
        if scope is None:
            raise RpcError(_INVALID_PARAMS, f"unknown tool {name!r}")
        if scope not in asker.scopes:
            raise Insufficient(scope, name)
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        thread = meta.get("threadId") if isinstance(meta.get("threadId"), str) else None
        tasked = params.get("task") is not None
        if tasked and (self.work is None or not self.work.tasked(name)):
            raise RpcError(_METHOD_NOT_FOUND, f"{name} is not run as a task")
        try:
            if name in SCOPE:
                if name in _AGENT_TOOLS:
                    self._arguments(name, arguments)
                return getattr(self, f"_tool_{name}")(arguments, asker, request, thread)
            return self._work(name, arguments, asker, tasked)
        except ToolFailed as failure:
            if failure.command:
                return _answered({"ok": False, "error": str(failure), "reason": failure.reason}) | {"isError": True}
            return _text(str(failure), {"refused": failure.refused} if failure.refused else None, error=True)
        except Failed as failure:
            return _answered({"ok": False, "error": str(failure), "reason": failure.reason}) | {"isError": True}

    def _arguments(self, name: str, arguments: dict[str, Any]) -> None:
        """An agent tool's arguments against its schema: one it does not take refused in words (the local
        ``_arguments``)."""
        schema = next(tool["inputSchema"] for tool in self.tools() if tool["name"] == name)
        unknown = sorted(key for key in arguments if key not in schema["properties"])
        if not unknown:
            return
        required = schema.get("required", [])
        missing = [key for key in required if key not in arguments]
        optional = [key for key in schema["properties"] if key not in required]
        takes = (f"{name} takes {' and '.join(required) or 'nothing'}"
                 + (f", optionally {' and '.join(optional)}" if optional else "")
                 + "; source is a document's path in your account or a link.")
        said = ([f"missing {', '.join(missing)}"] if missing else []) + [f"unknown {', '.join(unknown)}"]
        raise ToolFailed(f"{name}: {'; '.join(said)}. {takes}", "no_path" if "source" in missing else "bad_request")

    # --- what a source names -------------------------------------------------------------------------------------

    def _resolve(self, asker: Asker, source: Any, *, own: bool = False) -> dict[str, Any]:
        """The document ``source`` names that ``asker`` reads (its own, or, unless ``own``, a share): its path in the
        account, or a link to it (``<this origin or cad.fun>/p/<id>``). ``Failed`` (``not_found``) for one there is
        none of, and for another account's that is not shared, in the same words."""
        if not isinstance(source, str) or not source.strip():
            raise Failed('Name the document in "source": its path in your account (parts/bracket.xbf) or its link.',
                         "usage")
        try:
            record = documents.named(self.app, asker.account, source.strip(), self._origin, own=own)
        except ValueError as error:
            raise Failed(f"{error}.", "invalid_argument") from None
        if record is None:
            raise Failed(f"No document {source} is in your account" + ("" if own else " or shared") +
                         ": cad_list lists the account's.", "not_found")
        return record

    # --- the agent's tools ---------------------------------------------------------------------------------------

    def _capability(self, account: str) -> str | None:
        """The view's capability (the module), or None where the stage's secret cannot be read."""
        secret = self.secret()
        if not secret:
            return None
        key = hashlib.sha256(b"cad-mcp-app\0" + secret.encode("utf-8")).digest()
        return hmac.new(key, account.encode("utf-8"), hashlib.sha256).hexdigest()

    def _launch(self, record: dict[str, Any], owner: bool) -> tuple[dict[str, Any], dict[str, Any]]:
        """The launch that shows a document (the local one, its model the document's id, ``browser`` its page) and
        the read the page starts on."""
        from .app import owned_read, read

        link = self._origin + PAGE_PREFIX + record["id"]
        launch = {"protocol": PROTOCOL, "page": "viewer", "model": record["id"], "surface": "agent",
                  "browser": link, "version": self.app.facts.release}
        return launch, owned_read(record, self._origin) if owner else read(record)

    @staticmethod
    def _named(record: dict[str, Any], owner: bool, source: str) -> str:
        return record.get("location") or record["name"] if owner else source

    def _tool_cad_open(self, arguments, asker, request, thread):
        record = self._document(asker, arguments.get("source"))
        owner = record["account"] == asker.account
        launch, read = self._launch(record, owner)
        named = self._named(record, owner, arguments["source"])
        self.views.opened(asker.account)
        if self.views.live(asker.account):
            result = _text(f"{named} is open in a new CAD tab. From now on, use cad_show to show models in it.",
                           {"launch": launch})
        else:  # no view of the account's has synced: whether this app shows CAD tabs is not known
            result = _text(f"Where this app shows CAD tabs, {named} opens in a new CAD tab with this answer. Do not "
                           "tell the user a tab opened. Use cad_show next: it says where a model went.",
                           {"launch": launch})
            result["content"].append({"type": "text", "text": UNPROVEN.format(link=launch["browser"])})
        result["_meta"] = {_DOCUMENT_META: read, _SERVER_META: self.app.server_read()}
        capability = self._capability(asker.account)
        if capability is not None:
            result["_meta"][_APP_TOKEN_META] = capability
        return result

    def _document(self, asker: Asker, source: Any, *, own: bool = False) -> dict[str, Any]:
        try:
            return self._resolve(asker, source, own=own)
        except Failed as failure:
            raise ToolFailed(str(failure), "no_file" if failure.reason == "not_found" else "bad_request") from None

    def _not_open(self, account: str, thread: str | None, view_id: str, opening: bool) -> str:
        tabs = [view.id for view in self.views.live(account, thread) if view.surface != "file"]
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

    def _tool_cad_show(self, arguments, asker, request, thread):
        record = self._document(asker, arguments.get("source"))
        owner = record["account"] == asker.account
        named = self._named(record, owner, arguments["source"])
        view_id = arguments.get("view") if isinstance(arguments.get("view"), str) else None
        view = self.views.target(asker.account, thread, view_id)
        launch, read = self._launch(record, owner)
        shown = {**launch, "document": read}
        if view is None:
            opening = self.views.opening(asker.account)
            if view_id:
                raise ToolFailed(self._not_open(asker.account, thread, view_id, opening), "no_view")
            if opening:
                self.views.hold(asker.account, record["id"], shown)
                return _text(f"The CAD tab cad_open opened is still opening; it shows {named} once it opens.\n"
                             + UNPROVEN.format(link=launch["browser"]), {"delivered": 0, "opening": True})
            if any(each.surface == "file" for each in self.views.live(asker.account, thread)):
                return _text("No CAD tab is open in this thread, only the app's own view of a file, which shows that "
                             "file alone. Call cad_open to open a CAD tab.", {"delivered": 0})
            return _text("No CAD viewer is open in this thread. Call cad_open to open one.", {"delivered": 0})
        if view.surface == "file":
            if view.model == record["id"]:
                return _text(f"That view already shows {named}, and shows each new version by itself.",
                             {"delivered": 0, "view": view.id})
            raise ToolFailed(f"That view is the app's own view of {view.model or 'a file'}, and shows that file alone. "
                             "Call cad_show without a view to show a model in this thread's CAD tab.", "wrong_view")
        if not self.views.post(asker.account, view.id, {"type": "show", "launch": shown}):
            return _text("No CAD viewer is open in this thread. Call cad_open to open one.", {"delivered": 0})
        if view.hidden:
            return _text(f"Sent {named} to the CAD view, which is not in sight now: it shows the model when someone "
                         "looks at it.", {"delivered": 1, "view": view.id, "seen": False})
        return _text(f"Showing {named} in CAD.", {"delivered": 1, "view": view.id})

    # --- the page's tools ----------------------------------------------------------------------------------------

    def _app_only(self, asker: Asker, token: Any) -> None:
        """Refuse a page tool's call that does not carry the account's view capability: ``capability`` where it
        carries none, ``stale`` where it carries another (the local ``_app_only``): a view's from before the stage's
        secret was changed, which asks for its launch again (``_tool_cad_resume``)."""
        held = self._capability(asker.account)
        if not isinstance(token, str) or held is None or not hmac.compare_digest(token.encode("utf-8"),
                                                                                 held.encode("utf-8")):
            stale = isinstance(token, str) and bool(token)
            raise ToolFailed("This CAD view's capability is not one CAD takes now: the view asks for its launch again "
                             "(cad_resume)." if stale else "Only a CAD view calls this tool.", "bad_request",
                             refused="stale" if stale else "capability")

    def _tool_cad_resume(self, arguments, asker, request, thread):
        """A view's launch, issued again (the local ``_tool_cad_resume``): ``{"page", "model", "surface"}`` as its
        launch said them, answered with that launch as this service makes it now and, in the result's UI-only
        ``_meta``, what every launch hands its page: the capability, the service's facts and the document's read,
        where the asker reads the document still (its own, or a share's). A document it no longer reads is launched
        as it was named: its view says it is not there. It opens nothing and marks no tab as opening."""
        surface = arguments.get("surface")
        launch: dict[str, Any] = {"protocol": PROTOCOL, "page": "home", "model": None, "browser": self._origin + "/",
                                  "version": self.app.facts.release}
        if isinstance(surface, str) and surface in _SURFACES:
            launch["surface"] = surface
        meta: dict[str, Any] = {_SERVER_META: self.app.server_read()}
        model = arguments.get("model")
        if arguments.get("page") == "viewer" and model is not None:
            if not isinstance(model, str) or not is_id(model):
                raise ToolFailed("cad_resume: model is the document's id its launch named.", "bad_request")
            launch.update(page="viewer", model=model, browser=self._origin + PAGE_PREFIX + model)
            record = documents.named(self.app, asker.account, model, self._origin)
            if record is not None:
                from .app import owned_read, read

                meta[_DOCUMENT_META] = owned_read(record, self._origin) if record["account"] == asker.account \
                    else read(record)
        capability = self._capability(asker.account)
        if capability is not None:
            meta[_APP_TOKEN_META] = capability
        return _data({"launch": launch}) | {"_meta": meta}

    def _tool_cad_sync(self, arguments, asker, request, thread):
        """A view's sync (the local ``_tool_cad_sync``): the events of what it watches first, then the view said and
        its requests taken (``Views.sync``), so a sync that failed before that has taken nothing from its queue."""
        self._app_only(asker, arguments.get(_APP_TOKEN_ARGUMENT))
        view_id, surface = arguments.get("view"), arguments.get("surface")
        if not isinstance(view_id, str) or not view_id or not isinstance(surface, str):
            raise RpcError(_INVALID_PARAMS, "view and surface are required")
        model = arguments.get("model") if isinstance(arguments.get("model"), str) else None
        answer: dict[str, Any] = {}
        watch = arguments.get("watch")
        if isinstance(watch, dict):
            answer.update(self._changes(asker, request, watch, arguments.get("cursor")))
        fresh, requests = self.views.sync(asker.account, view_id, surface=surface, thread_id=thread, model=model,
                                          focused=arguments.get("focused") is True,
                                          hidden=arguments.get("seen") is False)
        if fresh and surface == "agent":
            pending = self.views.take(asker.account)
            if pending is not None and pending.get("model") != model:
                requests.append({"seq": 0, "type": "show", "launch": pending["launch"]})
        answer["nextSyncMs"] = round(POLL_SECONDS * 1000)
        answer["requests"] = requests
        return _data(answer)

    def _changes(self, asker: Asker, request: Any, watch: dict[str, Any], cursor: Any) -> dict[str, Any]:
        names = [watch.get(key) or [] for key in ("documents", "places", "exports")]
        if not all(isinstance(listed, list) and all(isinstance(each, str) for each in listed) for listed in names):
            return {"watchError": [{"kind": "watch", "error": "watch names documents, places and exports, each a list "
                                                              "of strings"}]}
        try:
            answer = events.since(self.app, asker.account, origin_of(request), events.Names.of(*names),
                                  cursor if isinstance(cursor, str) and cursor else None)
        except Exception as error:  # noqa: BLE001 -- the service's own failure: logged, and said
            traceback.print_exc(file=sys.stderr)
            return {"watchError": [{"kind": "watch", "error": str(error) or type(error).__name__}]}
        refused = answer.pop("refused", None)
        return {**answer, "watchError": refused} if refused else answer

    def _tool_cad_http(self, arguments, asker, request, thread):
        try:
            body = base64.b64decode(arguments.get("body") or "", validate=True)
        except (ValueError, binascii.Error) as error:
            raise ToolFailed(str(error), "bad_request") from error
        given = arguments.get("headers") if isinstance(arguments.get("headers"), dict) else {}
        headers = {str(name).lower(): str(value) for name, value in given.items()}
        method, url = str(arguments.get("method") or "GET"), str(arguments.get("url") or "")
        token = headers.pop(_APP_TOKEN_HEADER, None)
        if not (method.upper() == "GET" and url_norm.request_pathname(url) == _APP_CODE):
            self._app_only(asker, token)
        return _data(self.tunnel.serve(request, asker, method=method, url=url, headers=headers, body=body))

    # --- the account's documents ---------------------------------------------------------------------------------

    def _tool_cad_list(self, arguments, asker, request, thread):
        try:
            checked("cad_list", self._schema("cad_list"), arguments)
        except Failed as failure:
            raise ToolFailed(str(failure), failure.reason, command=True) from None
        place = arguments.get("place") or "recents"
        try:
            parse_place(place)
        except ValueError:
            raise ToolFailed(f"{place} is no place of the home: cad_list takes recents or starred", "not_found",
                             command=True) from None
        try:
            answer = self.app.home_read(asker, place, arguments.get("search") or "", self._origin)
        except ApiError as refusal:
            raise ToolFailed(f"{place} is no place of the home: cad_list takes recents or starred", "not_found",
                             command=True) from refusal
        except ValueError as error:
            raise ToolFailed(str(error), "invalid_argument", command=True) from None
        return _answered(answer)

    def _schema(self, name: str) -> dict[str, Any]:
        return next(tool["inputSchema"] for tool in self.tools() if tool["name"] == name)

    def _tool_cad_delete(self, arguments, asker, request, thread):
        from .app import row
        try:
            checked("cad_delete", self._schema("cad_delete"), arguments)
            record = self._resolve(asker, arguments["source"], own=True)
        except Failed as failure:
            raise ToolFailed(str(failure), failure.reason, command=True) from None
        listed = row(record, self._origin)
        try:
            self.store.delete(asker.account, record["id"])
        except LookupError:
            raise ToolFailed(f"No document {arguments['source']} is in your account: cad_list lists the account's.",
                             "not_found", command=True) from None
        return _answered({"ok": True, "deleted": "file", "row": listed})

    def _tool_cad_push(self, arguments, asker, request, thread):
        from .app import owned_read
        try:
            checked("cad_push", self._schema("cad_push"), arguments)
        except Failed as failure:
            raise ToolFailed(str(failure), "bad_request") from None
        name = arguments["name"].strip().lstrip("/")
        kind = _kind(name)
        if kind is None or not sharing.sharable(name):
            raise ToolFailed(f"cad_push: {arguments['name']} is no document's name: a relative path in your account "
                             f"whose suffix is a kind it keeps ({FORMATS}): parts/motor.step.", "bad_request")
        given = [key for key in ("text", "content", "sha256") if key in arguments]
        if len(given) > 1 or ("sha256" in arguments) != ("size" in arguments):
            raise ToolFailed("cad_push takes the file as text, as content, or by its sha256 and size: one of the "
                             "three.", "bad_request")
        if not given:
            raise ToolFailed("cad_push needs the file: its text, its content (base64), or its sha256 and size for "
                             "a link to PUT it to.", "bad_request")
        if "sha256" in arguments:
            sha, size = arguments["sha256"].lower(), arguments["size"]
            try:
                held = self.store.held(asker.account, sha)
            except ValueError as error:
                raise ToolFailed(f"cad_push: {error}", "bad_request") from None
            if held is None:
                try:
                    upload = self.store.upload(asker.account, sha, size)
                except TooLarge as large:
                    raise ToolFailed(f"cad_push: {large}", "too_large") from None
                self.store.dirty(asker.account)
                headers = " ".join(f"-H '{key}: {value}'" for key, value in upload["headers"].items()
                                   if key != "content-length")
                return _text(f"PUT the bytes of {name} to this link once, within 15 minutes (curl -T FILE {headers} "
                             f"'{upload['url']}'), then call cad_push again with the same name, sha256 and size.",
                             {"name": name, "upload": upload})
            if held != size:
                raise ToolFailed(f"cad_push: the account holds {sha} as {held} bytes, not {size}.", "bad_request")
        else:
            if "text" in arguments:
                data = arguments["text"].encode("utf-8")
            else:
                try:
                    data = base64.b64decode("".join(arguments["content"].split()), validate=True)
                except (ValueError, binascii.Error):
                    raise ToolFailed("cad_push: content is the file's bytes in base64.", "bad_request") from None
            if len(data) > INLINE_BYTES:
                raise ToolFailed(f"cad_push carries {INLINE_BYTES} bytes at most: call it with the file's sha256 and "
                                 "size for a link to PUT it to.", "too_large")
            sha, size = self.store.put_blob(asker.account, data), len(data)
        record = self._commit(asker, name, kind, [{"name": name.rsplit("/", 1)[-1], "sha256": sha, "size": size}])
        read = owned_read(record, self._origin)
        return _text(f"{name} is in your account, version {record['version']}: {read['link']}", read)

    def _commit(self, asker: Asker, location: str, kind: str, files: list[dict[str, Any]],
                source: list[dict[str, Any]] | None = None, expect_new: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {"name": location, "kind": kind, "files": files}
        if source:
            payload["source"] = source
        try:
            given = documents.checked_commit(payload)
        except (ValueError, ApiError) as error:
            raise ToolFailed(str(error), "bad_request") from None
        if expect_new and self.store.claimed(asker.account, given["location"]) is not None:
            raise ToolFailed(f"{given['location']} is a document of your account already: name another folder.",
                             "conflict")
        try:
            return documents.commit(self.store, asker.account, given)
        except Missing:
            raise ToolFailed("The account does not hold the file's bytes: send them again.", "not_found") from None
        except Conflict as conflict:
            raise ToolFailed(str(conflict), "conflict") from None
        except TooLarge as large:
            raise ToolFailed(str(large), "too_large") from None
        except Withheld as withheld:
            raise ToolFailed(str(withheld), "taken_down") from None

    def _tool_cad_clone(self, arguments, asker, request, thread):
        """A share copied into the account: its files and source, each one's bytes copied among the account's where it
        holds none of them, and committed as a new document in one folder; its scripts' text answered beside it."""
        from .app import owned_read
        try:
            checked("cad_clone", self._schema("cad_clone"), arguments)
            if not arguments["link"].startswith(("http://", "https://")):
                raise Failed("cad_clone takes a share's link: https://cad.fun/p/<id>.", "invalid_argument")
            record = self._resolve(asker, arguments["link"])
        except Failed as failure:
            raise ToolFailed(str(failure), failure.reason) from None
        stem = record["name"].rsplit(".", 1)[0] or record["id"]
        folder = (arguments.get("folder") or stem).strip("/")
        location = f"{folder}/{record['name']}"
        entries = [*record["files"], *(record.get("source") or [])]
        if record["account"] != asker.account:
            for entry in entries:
                self.store.copy_blob(record["account"], asker.account, entry["version"])
        made = self._commit(
            asker, location, documents.type_of(record["kind"]),
            [{"name": each["name"], "sha256": each["version"], "size": each["size"]} for each in record["files"]],
            [{"name": each["name"], "sha256": each["version"], "size": each["size"]}
             for each in record.get("source") or []], expect_new=True)
        scripts, left = [], _CLONED_CODE
        for each in record.get("source") or []:
            if each["name"].endswith(".py") and each["size"] <= left:
                found = self.store.part(blob_key(asker.account, each["version"]))
                if found is not None and found["body"] is not None:
                    scripts.append({"name": each["name"], "code": found["body"].decode("utf-8", "replace")})
                    left -= each["size"]
        read = owned_read(made, self._origin)
        return _text(f"Cloned into {location}: {read['link']}", {**read, "scripts": scripts})

    # --- the CAD work --------------------------------------------------------------------------------------------

    def _work(self, name: str, arguments: dict[str, Any], asker: Asker, tasked: bool) -> dict[str, Any]:
        assert self.work is not None
        if name == "cad_wait":
            checked(name, self._schema(name), arguments)
            task = self.work.waited(asker, arguments["task"])
        else:
            task = self.work.start(asker, name, arguments)
            if tasked:
                return {"task": task_of(task)}
            if task["state"] not in ENDED:
                task = self.work.waited(asker, task["id"])
        return self.work.answer(task, self._origin, ANSWER_BYTES - 64 * 1024)

    def _task(self, method: str, params: dict[str, Any], asker: Asker) -> dict[str, Any]:
        """MCP's ``tasks/get``, ``tasks/result`` and ``tasks/cancel``: a task is read with ``cad:read``, and
        cancelled with the scope that started it."""
        assert self.work is not None
        if "cad:read" not in asker.scopes:
            raise Insufficient("cad:read", method)
        try:
            found = self.work.waited(asker, params.get("taskId"), None if method == "tasks/result" else 0)
        except Failed:
            raise RpcError(_INVALID_PARAMS, "Failed to retrieve task: Task not found") from None
        if method == "tasks/cancel":
            if found["scope"] not in asker.scopes:
                raise Insufficient(found["scope"], method)
            return task_of(self.work.cancel(asker, found["id"]) or found)
        if method == "tasks/get":
            return task_of(found)
        if found["state"] not in ENDED:
            raise RpcError(-32000, f"Task {found['id']} is still working after {self.work.wait_seconds:.0f} s: poll "
                                   "tasks/get and ask for its result once it has ended.")
        result = self.work.answer(found, self._origin, ANSWER_BYTES - 64 * 1024)
        result["_meta"] = {RELATED_TASK: {"taskId": found["id"]}}
        return result
