"""MCP as cad answers it, written once for every server of the CAD app: the one an agent app starts on a computer
(``cad mcp``: ``server.py``, ``core.py``) and the one a remote serves an account (the hosted service's). Neither
keeps a copy of what is here, so the two cannot drift: a host that draws a CAD view talks to either the same way.

- **The versions.** ``PROTOCOL``, the launch/view protocol between a server and the CAD app's page;
  ``PROTOCOL_VERSIONS``, the MCP revisions a server speaks, newest first, and ``BATCHED``, those whose sessions take
  JSON-RPC batches; ``negotiated`` picks the one an ``initialize`` settles, and ``initialized`` is its answer.
- **The request loop.** ``answer`` reads one JSON-RPC 2.0 message and answers it: the error codes, an id's shape
  (``valid_id``), a notification and a response answered with nothing, an error a handler raises returned as it is
  (``RpcError``), and what a handler knows of the request it serves (``RequestContext``). ``resources`` answers the
  three resource methods over a server's page. The stdio transport a host starts speaks the same over its standard
  input and output (``cad._mcp.stdio.protocol``).
- **The shapes.** A tool's schema (``schema``) and its text result (``text``); the server's name, title and icon; the
  page's type and what its frame may reach (``MIME``, ``RESOURCE_META``); the names a launch's UI-only metadata
  carries (``APP_TOKEN_META``, ``DOCUMENT_META``, ``SERVER_META``) and how a page's calls carry its capability; the
  tools an agent calls to show a model (``agent_tools``: ``cad_open``, ``cad_show``) and the ones only the page
  calls (``page_tools``: ``cad_resume``, ``cad_sync``, ``cad_http``), each server's own words for what it shows
  given in; and an agent tool's arguments checked against its schema (``unknown_arguments``).

What a server shows (a computer's files, an account's documents), which tools run a command, its views and its
tunnel are each server's own. The standard library alone, and no import of cad's: the hosted service's function
loads it.
"""

from __future__ import annotations

import base64
import math
from collections.abc import Callable
from typing import Any

NAME = "cad"
TITLE = "CAD"
# The launch/view protocol between a server and its page: a launch names a model (``page: viewer``, with its
# document's read) or the home (``page: home``), and carries what the page needs to start on it alone (the
# service's description, ``GET /api/server``'s); a view syncs by one call (``cad_sync``: the agent's shows and the
# service's events since its cursor) and reaches the service's routes through ``cad_http``.
PROTOCOL = 11
# The MCP revisions a server speaks, newest first: an initialize asking one not here is answered with the newest,
# the one MCP's version negotiation has a server offer (``negotiated``).
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
# The revisions whose sessions take JSON-RPC batches: 2025-03-26 alone, whose servers must receive them (2024-11-05
# says nothing of batches, and 2025-06-18 removed them).
BATCHED = frozenset({"2025-03-26"})

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
RESOURCE_NOT_FOUND = -32002
# What a request whose id is none a request can have is answered with (``INVALID_REQUEST``, its id null).
INVALID_ID = "a request's id is a string or a number"


def valid_id(value: Any) -> bool:
    """Whether ``value`` is an id a request can have, which its answer carries back: a string or a number, as JSON-RPC
    2.0 has them (or null), never an object, a list or a boolean, nor a number JSON cannot write."""
    if isinstance(value, float):
        return math.isfinite(value)
    return value is None or isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool))


class RpcError(Exception):
    """A JSON-RPC error the handler wants returned to the caller as-is."""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data

    def payload(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.data is not None:
            error["data"] = self.data
        return error


class RequestContext:
    """What a handler knows about the request it is serving."""

    __slots__ = ("request_id", "meta")

    def __init__(self, request_id: Any, meta: dict[str, Any]) -> None:
        self.request_id = request_id
        self.meta = meta


# --- the request loop ------------------------------------------------------------------------------------------------


def error(ident: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    """A JSON-RPC error response to the request of id ``ident`` (null where the message had none to answer by)."""
    said: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        said["data"] = data
    return {"jsonrpc": "2.0", "id": ident, "error": said}


def answer(message: Any, request: Callable[[str, dict[str, Any], RequestContext], Any], *,
           failed: Callable[[str, BaseException], str],
           notify: Callable[[str, dict[str, Any]], None] | None = None,
           passing: tuple[type[BaseException], ...] = ()) -> dict[str, Any] | None:
    """The response to one JSON-RPC 2.0 ``message``, or None for one that is answered with nothing: a notification
    (handed to ``notify``, where a server heeds any) and a response, for cad asks a client nothing.

    A request is answered by ``request(method, params, context)``: its result (``{}`` for None), the error an
    ``RpcError`` it raises carries, or, for anything else it raises, ``INTERNAL_ERROR`` in the words ``failed(method,
    error)`` gives (a server logs it there: the words are cad's own, never a traceback's). An exception of
    ``passing`` is the transport's to answer (a refusal that is an HTTP status), and is raised through. A message
    that is no JSON-RPC 2.0 object, an id that is none a request can have, and a method or params of the wrong
    type are refused here, the same by every server."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return error(None, INVALID_REQUEST, "expected one JSON-RPC 2.0 object")
    if "method" not in message:
        return None  # a response: cad asks the client nothing
    asked = "id" in message
    ident = message.get("id")
    if not valid_id(ident):
        return error(None, INVALID_REQUEST, INVALID_ID)  # an object, a list, a boolean: no request's id
    method = message.get("method")
    params = message.get("params")
    params = {} if params is None else params
    if not isinstance(method, str) or not isinstance(params, dict):
        return error(ident, INVALID_PARAMS, "method and object params required") if asked else None
    if not asked:
        if notify is not None:
            try:
                notify(method, params)
            except Exception as mistake:  # noqa: BLE001 - a notification is answered with nothing, whatever it meets
                failed(method, mistake)
        return None
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    try:
        result = request(method, params, RequestContext(ident, meta))
    except RpcError as refusal:
        return {"jsonrpc": "2.0", "id": ident, "error": refusal.payload()}
    except passing:
        raise
    except Exception as mistake:  # noqa: BLE001 - every request gets an answer
        return error(ident, INTERNAL_ERROR, failed(method, mistake))
    return {"jsonrpc": "2.0", "id": ident, "result": {} if result is None else result}


def negotiated(requested: Any) -> str:
    """The MCP revision an ``initialize`` asking ``requested`` settles: that one where a server speaks it, else the
    newest it speaks."""
    return requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]


def initialized(requested: Any, *, version: str, instructions: str,
                capabilities: dict[str, Any] | None = None) -> dict[str, Any]:
    """An ``initialize``'s answer: the revision settled, what the server does (tools and resources, neither list
    changing, and what ``capabilities`` adds), who it is (its release, ``version``) and what an agent is told."""
    return {
        "protocolVersion": negotiated(requested),
        "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False}, **(capabilities or {})},
        "serverInfo": {"name": NAME, "title": TITLE, "version": version, "icons": [ICON]},
        "instructions": instructions,
    }


def resources(method: str, params: dict[str, Any], page: Any) -> dict[str, Any] | None:
    """The answer to a resource method over a server's ``page`` (its ``uri``, ``owns(uri)`` and ``html()``): the one
    resource a server has, the CAD app's page. None for any other method."""
    if method == "resources/list":
        return {"resources": [{"uri": page.uri, "name": "CAD", "title": TITLE, "mimeType": MIME,
                               "_meta": RESOURCE_META}]}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        uri = params.get("uri")
        if not page.owns(uri):
            raise RpcError(RESOURCE_NOT_FOUND, f"no resource {uri}")
        return {"contents": [{"uri": uri, "mimeType": MIME, "text": page.html(), "_meta": RESOURCE_META}]}
    return None


# --- the shapes --------------------------------------------------------------------------------------------------------

_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-0.86 -1.2 5.56 5.56" fill="currentColor">'
    '<path d="M0 0H3V1.5H1.5V2.5H3V4H0Z"/>'
    '<path opacity=".55" d="M0 0L.84-.84H3.84L3 0ZM1.5 2.5L2.34 1.66H3.84L3 2.5Z"/>'
    '<path opacity=".3" d="M3 0L3.84-.84V.66L3 1.5ZM3 2.5L3.84 1.66V3.16L3 4ZM1.5 1.5L2.34.66V1.66L1.5 2.5Z"/>'
    "</svg>"
)
ICON = {"src": "data:image/svg+xml;base64," + base64.b64encode(_ICON_SVG.encode("utf-8")).decode("ascii"),
        "mimeType": "image/svg+xml", "sizes": ["any"]}

# The page's type, which a host that renders MCP Apps lists, and what the page needs from its sandbox: blob workers
# and modules (the bundle inlines its workers) and data URIs (its fonts and images). No network origin.
MIME = "text/html;profile=mcp-app"
RESOURCE_META = {
    "ui": {
        "prefersBorder": False,
        "csp": {"connectDomains": ["data:", "blob:"], "resourceDomains": ["data:", "blob:"]},
        "permissions": {"clipboardWrite": {}},
    },
}

# The capability a page's launch delivers it, in UI-only result metadata, so a view a chat app draws again from a
# result it kept goes on. The page's calls refuse one without it: a host is asked to keep app-only tools from the
# model, and a server does not rely on it. ``cad_http`` takes it as a header, ``cad_sync`` as an argument. Two
# things a page has without it, neither of which reads or changes anything of the person's: the app's own code
# (``APP_CODE``), and its launch issued again (``cad_resume``), which hands the capability where every launch does.
APP_TOKEN_META = "dev.texttocad/httpToken"
APP_TOKEN_HEADER = "x-cad-app"
APP_TOKEN_ARGUMENT = "app"
APP_TOKEN_SCHEMA = {"type": "string", "description": "The view's capability, from its launch's metadata."}
# Where a launch hands the page what it reads to start, beside the capability: the document's read and the
# service's description, never in what the model reads.
DOCUMENT_META = "dev.texttocad/document"
SERVER_META = "dev.texttocad/server"
# The app's own code, answered whatever capability the call carries.
APP_CODE = "/app"
# The tools the agent calls with a model or a view, whose arguments are checked against what they take
# (``unknown_arguments``), the ones only the page calls, and the surfaces a view is drawn on.
AGENT_TOOLS = ("cad_open", "cad_show")
PAGE_TOOLS = ("cad_resume", "cad_sync", "cad_http")
SURFACES = ("sidebar", "tab", "agent", "file")
READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}


def schema(properties: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    """A tool's input: an object of ``properties`` and no other, the ``required`` ones named."""
    said: dict[str, Any] = {"type": "object", "properties": properties or {}, "additionalProperties": False}
    if required:
        said["required"] = required
    return said


def text(said: str, structured: dict[str, Any] | None = None, *, error: bool = False) -> dict[str, Any]:
    """A tool's result in words, with its structured content where it has any, an error where it failed."""
    result: dict[str, Any] = {"content": [{"type": "text", "text": said}]}
    if structured is not None:
        result["structuredContent"] = structured
    if error:
        result["isError"] = True
    return result


VIEW = {"type": "string", "description": "A view id from an earlier cad_show; defaults to the most recently used viewer."}
# What a view watches: documents by id, places of the home, export jobs by id.
WATCH = schema({"documents": {"type": "array", "items": {"type": "string"}},
                "places": {"type": "array", "items": {"type": "string"}},
                "exports": {"type": "array", "items": {"type": "string"}}})


def agent_tools(uri: str, *, source: dict[str, Any], opens: str) -> list[dict[str, Any]]:
    """``cad_open`` and ``cad_show`` as a server lists them, over its page (``uri``): ``source`` is the schema of
    what names a model there, and ``opens`` the server's words for what ``cad_open`` shows and when to call it."""
    opened = {"ui": {"resourceUri": uri}, "openai/iconStyle": "monochrome",
              "openai/ui": {"preferredModelDisplayMode": "fullscreen"}}
    return [
        {"name": "cad_open", "title": TITLE, "icons": [ICON], "annotations": READ_ONLY, "_meta": opened,
         "description": opens, "inputSchema": schema({"source": source}, ["source"])},
        {"name": "cad_show", "title": "Show in CAD", "icons": [ICON], "annotations": READ_ONLY,
         "description": ("Show a model in the CAD viewer already open in this thread, switching it if another model "
                         "is showing. Never opens a tab. Reports whether a viewer took it; if none is open, call cad_open."),
         "inputSchema": schema({"source": source, "view": VIEW}, ["source"])},
    ]


def page_tools(*, every: str, routes: str) -> list[dict[str, Any]]:
    """The tools only the page calls, as a server lists them: its launch issued again, its sync (one call ``every``
    so often, in the server's words) and its requests of the service's ``routes`` (the server's name for them)."""

    def app(name: str, title: str, description: str, takes: dict[str, Any],
            annotations: dict[str, Any] = READ_ONLY) -> dict[str, Any]:
        return {"name": name, "title": title, "description": description, "inputSchema": takes,
                "annotations": annotations, "_meta": {"ui": {"visibility": ["app"]}}}

    return [
        app("cad_resume", "CAD resume", "This view's launch, issued again: what it was opened to show, for a "
            "view drawn again from a result its chat kept.",
            schema({"page": {"type": "string", "enum": ["home", "viewer"]}, "model": {"type": ["string", "null"]},
                    "surface": {"type": "string"}}, ["page"])),
        app("cad_sync", "CAD sync", f"This view's one call {every}: what it shows and watches, and what is "
            "waiting for it and what changed since its cursor.",
            schema({"view": {"type": "string"}, "surface": {"type": "string"}, "model": {"type": ["string", "null"]},
                    "focused": {"type": "boolean"}, "seen": {"type": "boolean"}, "watch": WATCH,
                    "cursor": {"type": "string"}, APP_TOKEN_ARGUMENT: APP_TOKEN_SCHEMA},
                   ["view", "surface", APP_TOKEN_ARGUMENT])),
        # Its library, settings and every other route of the service's among them.
        app("cad_http", "CAD HTTP request", f"This view's request of one of {routes}; the reply is its "
            "HTTP status, headers and base64 body.",
            schema({"method": {"type": "string"}, "url": {"type": "string"},
                    "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                    "body": {"type": "string", "description": "Base64-encoded request body."}}, ["method", "url"]),
            {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True}),
    ]


def unknown_arguments(name: str, arguments: dict[str, Any], takes: dict[str, Any], source: str) -> tuple[str, bool] | None:
    """An agent tool's ``arguments`` against the schema it was listed with (``takes``): None where it takes every
    one given; else the refusal in words -- every one it does not take, every one missing, and what the tool takes,
    ``source`` saying what names a model there -- and whether the model itself is what is missing. One only missing
    is the handler's to refuse, in its own words."""
    unknown = sorted(key for key in arguments if key not in takes["properties"])
    if not unknown:
        return None
    required = takes.get("required", [])
    missing = [key for key in required if key not in arguments]
    optional = [key for key in takes["properties"] if key not in required]
    said = ([f"missing {', '.join(missing)}"] if missing else []) + [f"unknown {', '.join(unknown)}"]
    shape = (f"{name} takes {' and '.join(required) or 'nothing'}"
             + (f", optionally {' and '.join(optional)}" if optional else "")
             + (f"; source is {source}" if "source" in takes["properties"] else "") + ".")
    return f"{name}: {'; '.join(said)}. {shape}", "source" in missing
