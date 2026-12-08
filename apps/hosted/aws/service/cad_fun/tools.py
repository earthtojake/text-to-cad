"""The MCP server's CAD tools: ``cad_build``, the command's verb tools (``cad_inspect``, ``cad_snapshot``,
``cad_export``, ``cad_dfm``) and ``cad_wait``, each a task of the one mechanism the service has (``tasks.Tasks``),
which ``/api/tasks`` starts and reads too: a task a tool started is read at that route by its id, and the other way.

**What each tool starts.** A verb tool is listed as the command's own catalogue lists it for the hosted server
(``cad._mcp.catalog``, read by ``verbs``: its arguments are the command's parsers', and no copy of them is kept
here); its ``source`` is resolved to a document the asker reads (its own by its path in the account or its link, or
a share by its link: the server's ``resolve``), and the rest are the task's arguments. ``cad_build {name, code?,
model?}`` starts a build with those three: the script's name in the account, its whole text (kept before it runs;
left out, the text the name was last built from), and the model to build (``FILE.py::MODEL``'s ``MODEL``).

**A call waits** up to ``WAIT_SECONDS`` (the function answers within 29 s: the rest is the call's own reads and
answer). A task that ends within it is answered as the local tool answers: the command's JSON as the text and the
structured content, each picture a snapshot drew as image content (at most the catalogue's ``IMAGES`` count and
size, and no more than the answer carries), its refusal an error result. What the hosted answer adds is where its
files are: ``downloads``, each file the task wrote (``{"name", "bytes", "url"}``, a link that reads it for a few
minutes: an export's file, a picture too large to carry), and a build's ``document`` (the account's document it
committed: ``{"id", "kind", "name", "location", "version", "new", "link"}``, ``location`` what ``cad_show`` and the
verb tools take as ``source``). One still running then is answered ``{"task", "state"}``, saying to call ``cad_wait
{"task"}``, which waits as long again and answers the same. A client that asks for a task (MCP's tasks, 2025-11-25:
``tools/call`` with ``task``) is answered the task at once, and reads it by ``tasks/get``, ``tasks/result`` (which
waits as a call waits, and is refused while it still works, to be asked again) and ``tasks/cancel``.

The tools are offered only where the mechanism is (a deployment with the CAD functions); this module holds no state.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from cad._viewer.http_app import ApiError

from . import verbs
from .tasks import BUILD as BUILD_KIND
from .tasks import ENDED, MAX_CODE, MAX_WAIT, READS, TASK_SECONDS, Tasks

__all__ = ["BUILD", "ENDED", "RELATED_TASK", "WAIT", "WAIT_SECONDS", "Failed", "Tools", "checked", "task_of"]

# How long one call waits for its task's end, in seconds: the longest a request of the mechanism waits.
WAIT_SECONDS = float(MAX_WAIT)
# How often a client is asked to poll a task.
POLL_MS = 2000
# The key of a result's ``_meta`` that names the task it is the result of.
RELATED_TASK = "io.modelcontextprotocol/related-task"
# MCP's task statuses, by a task's state.
_STATUS = {"queued": "working", "running": "working", "done": "completed", "failed": "failed",
           "canceled": "cancelled"}
# What a refusal of the mechanism's is, as a command's failure names it, by the status the API would answer.
_REASONS = {404: "not_found", 409: "conflict", 413: "too_large", 429: "busy", 501: "unavailable", 503: "unavailable"}
_WRITES = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}
_READS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
_TASKED = {"taskSupport": "optional"}

BUILD = {
    "name": "cad_build", "title": "cad build",
    "description": ("Build one model of a script of your account on cad.fun's machines, as `cad build` builds it: the "
                    "script is imported as a module (its `if __name__ == \"__main__\":` block does not run) and the "
                    "model named is called; the .xbf it writes is kept in your account as the next version of the "
                    "document of that name, with the script as its source. Send the script's whole text in code each "
                    "time; with no code the text it was last built from runs again. A script imports cad, what its "
                    "build123d and trimesh extras bring, and the standard library: nothing is installed for a build, "
                    "and one that asks for another package is refused, saying which. Answers the build's report, "
                    "`cad build --json`'s, and the document it committed (document: its location is what cad_show "
                    f"and the other tools take as source). A call waits {WAIT_SECONDS:.0f} s at most: a build still "
                    "running then answers its task, to wait for with cad_wait."),
    "inputSchema": {"type": "object", "additionalProperties": False, "required": ["name"], "properties": {
        "name": {"type": "string", "description": "The script's path in your account, a .py: parts/bracket.py."},
        "code": {"type": "string", "description": "The script's whole text, kept before it runs "
                                                  f"({MAX_CODE:,} characters at most). Left out, the text it was "
                                                  "last built from runs."},
        "model": {"type": "string", "description": "The model to build, as cad build FILE.py::MODEL names it. Left "
                                                   "out, the script's one model (with several, nothing is built and "
                                                   "the answer lists each one's address in models)."}}},
    "outputSchema": {"type": "object"}, "annotations": _WRITES, "execution": _TASKED,
}
WAIT = {
    "name": "cad_wait", "title": "Wait for CAD work",
    "description": ("Wait for a build or a read that was still running when its call answered (its task): answers "
                    f"as that call would have once it ends, or after {WAIT_SECONDS:.0f} s that it still runs, to call "
                    "again."),
    "inputSchema": {"type": "object", "additionalProperties": False, "required": ["task"],
                    "properties": {"task": {"type": "string", "description": "The task an earlier answer named."}}},
    "outputSchema": {"type": "object"}, "annotations": _READS,
}


class Failed(Exception):
    """A call refused before any task started: its words, and its reason (``cad._cli.errors``' codes)."""

    def __init__(self, message: str, reason: str = "invalid_argument") -> None:
        super().__init__(message)
        self.reason = reason


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat().replace("+00:00", "Z")


def task_of(task: dict[str, Any]) -> dict[str, Any]:
    """A task (its item) as MCP says it."""
    updated = task.get("ended") or task.get("started") or task["created"]
    said: dict[str, Any] = {"taskId": task["id"], "status": _STATUS[task["state"]], "ttl": TASK_SECONDS * 1000,
                            "createdAt": _iso(task["created"]), "lastUpdatedAt": _iso(updated),
                            "pollInterval": POLL_MS}
    if task["state"] in ("queued", "running"):
        said["statusMessage"] = task["state"]
    elif task["state"] == "failed" and task.get("error"):
        said["statusMessage"] = str(json.loads(task["error"]).get("message") or "failed")[:500]
    return said


def _is(value: Any, kind: Any) -> bool:
    kinds = kind if isinstance(kind, list) else [kind]
    for each in kinds:
        if each == "boolean" and isinstance(value, bool):
            return True
        if each == "integer" and isinstance(value, int) and not isinstance(value, bool):
            return True
        if each == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
            return True
        if each in ("string", "array", "object", "null") and isinstance(value, {"string": str, "array": list,
                                                                                   "object": dict,
                                                                                   "null": type(None)}[each]):
            return True
    return False


def checked(name: str, schema: dict[str, Any], arguments: dict[str, Any]) -> None:
    """A call's ``arguments`` against its tool's input schema: ``Failed`` naming what is missing, what it does not
    take and what has the wrong type, with what the tool takes (the local server's words)."""
    properties = schema.get("properties", {})
    required = schema.get("required", [])
    missing = [key for key in required if key not in arguments]
    unknown = sorted(key for key in arguments if key not in properties)
    wrong = []
    for key, value in arguments.items():
        said = properties.get(key)
        if said is None:
            continue
        if "type" in said and not _is(value, said["type"]):
            wrong.append(f"{key} is a {said['type']}")
        elif said.get("type") == "array" and "items" in said and "type" in said["items"] and \
                not all(_is(each, said["items"]["type"]) for each in value):
            wrong.append(f"{key} is an array of {said['items']['type']}s")
        elif "enum" in said and value not in said["enum"]:
            wrong.append(f"{key} is one of {', '.join(map(str, said['enum']))}")
    if not (missing or unknown or wrong):
        return
    optional = [key for key in properties if key not in required]
    takes = (f"{name} takes {' and '.join(required) or 'nothing'}"
             + (f", optionally {', '.join(optional)}" if optional else "") + ".")
    said = ([f"missing {', '.join(missing)}"] if missing else []) + ([f"unknown {', '.join(unknown)}"] if unknown else
                                                                       []) + wrong
    raise Failed(f"{name}: {'; '.join(said)}. {takes}", "usage")


@dataclass
class Tools:
    """The CAD tools over ``tasks``, for the server: ``resolve(asker, source)`` gives the document a source names
    that the asker reads (``Failed`` for none)."""

    tasks: Tasks
    resolve: Callable[[Any, Any], dict[str, Any]]
    wait_seconds: float = WAIT_SECONDS

    def __post_init__(self) -> None:
        self.entries = {entry["name"]: {**entry, "execution": _TASKED} for entry in verbs.listed()
                        if entry["name"].removeprefix("cad_") in READS}

    def listed(self) -> list[dict[str, Any]]:
        """The tools, as ``tools/list`` gives them: ``cad_build``, the verbs, ``cad_wait``."""
        return [BUILD, *self.entries.values(), WAIT]

    def scope(self, name: str) -> str | None:
        """The scope a call of ``name`` needs, or None where it is not one of these tools."""
        if name == "cad_build":
            return "cad:build"
        return "cad:read" if name in self.entries or name == "cad_wait" else None

    def tasked(self, name: str) -> bool:
        return name == "cad_build" or name in self.entries

    # -- starting ------------------------------------------------------------------------------------------------

    def start(self, asker: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """The task a call of ``name`` starts, its arguments checked (``Failed`` refusing them, and where the
        mechanism refuses the task: the account runs as many as it may, the module is being built already)."""
        try:
            if name == "cad_build":
                checked(name, BUILD["inputSchema"], arguments)
                asked, files = self.tasks.build_request(asker.account, arguments)
                return self.tasks.start(asker.account, BUILD_KIND, asked, "cad:build", files)
            checked(name, self.entries[name]["inputSchema"], arguments)
            record = self.resolve(asker, arguments.get("source"))
            kind = name.removeprefix("cad_")
            rest = {key: value for key, value in arguments.items() if key != "source"}
            asked, files = self.tasks.read_request(asker.account, kind, rest, record)
            return self.tasks.start(asker.account, kind, asked, "cad:read", files)
        except ApiError as refused:
            hint = refused.hint
            if refused.status == 429:  # the limit's hint is the API's: a tool waits with cad_wait
                hint = "wait for one to end with cad_wait: " + ", ".join(refused.extra.get("running", []))
            raise Failed(f"{refused.error}: {hint}", _REASONS.get(refused.status, "failed")) from None
        except ValueError as refused:
            raise Failed(f"{name}: {refused}") from None

    def waited(self, asker: Any, ident: Any, seconds: float | None = None) -> dict[str, Any]:
        """The asker's task once it ended, or as it is after ``seconds`` (a call's wait, unless given)."""
        seconds = self.wait_seconds if seconds is None else seconds
        found = None
        if isinstance(ident, str):
            found = self.tasks.wait(asker.account, ident, seconds) if seconds else self.tasks.get(asker.account, ident)
        if found is None:
            raise Failed(f"no task {ident} is this account's", "not_found")
        return found

    def cancel(self, asker: Any, ident: Any) -> dict[str, Any] | None:
        return self.tasks.cancel(asker.account, ident) if isinstance(ident, str) else None

    # -- answering -----------------------------------------------------------------------------------------------

    def answer(self, task: dict[str, Any], origin: str, budget: int) -> dict[str, Any]:
        """A task as its tool answers it (the module), its pictures within ``budget`` bytes of answer."""
        if task["state"] not in ENDED:
            said = {"task": task["id"], "state": task["state"]}
            return {"content": [{"type": "text", "text": (
                f"Still {task['state']} after {self.wait_seconds:.0f} s: call cad_wait with "
                f"{json.dumps({'task': task['id']})} to wait for it.")}], "structuredContent": said}
        shown = self.tasks.shown(task, origin)
        result = shown.get("result") if isinstance(shown.get("result"), dict) else None
        if task["state"] != "done" or result is None:
            error = shown.get("error") or {}
            failure = {"ok": False, "error": error.get("message") or f"The {task['kind']} {task['state']}.",
                       "reason": error.get("reason") or "failed",
                       **{key: value for key, value in error.items() if key not in ("message", "reason")}}
            return {"content": [{"type": "text", "text": json.dumps(failure, ensure_ascii=False)}],
                    "structuredContent": failure, "isError": True}
        if task["kind"] == BUILD_KIND:
            said = {**(result.get("report") or {"ok": True}), "document": result["document"]}
            if result.get("left_out"):
                said["left_out"] = result["left_out"]
            return {"content": [{"type": "text", "text": json.dumps(said, ensure_ascii=False)}],
                    "structuredContent": said}
        said = result.get("json") if isinstance(result.get("json"), dict) else {"ok": True}
        files = result.get("files") or []
        if isinstance(result.get("document"), dict):
            said = {**said, "document": result["document"]}
        if files:
            said = {**said, "downloads": files}
        text = json.dumps(said, ensure_ascii=False)
        answered: dict[str, Any] = {"content": [{"type": "text", "text": text}], "structuredContent": said}
        if said.get("ok") is False:
            answered["isError"] = True
            return answered
        images = verbs.images(task["kind"])
        if images and files:
            answered["content"] += self._pictures(task, files, images, budget - 2 * len(text) - 1024)
        return answered

    def _pictures(self, task: dict[str, Any], files: list[dict[str, Any]], images: dict[str, Any],
                  budget: int) -> list[dict[str, Any]]:
        """The pictures an answer carries: the task's PNGs, at most ``images``' count and size each, while the
        answer has room; each other named in a line (it is among the answer's ``downloads``)."""
        carried: list[dict[str, Any]] = []
        left_out: list[str] = []
        for file in files:
            name = file["name"]
            if not name.lower().endswith(".png"):
                continue
            raw = None
            if len(carried) < images["maxCount"] and file["bytes"] <= images["maxBytes"] \
                    and 4 * (file["bytes"] + 2) // 3 <= budget:
                raw = self.tasks.picture(task["account"], task["id"], name, images["maxBytes"])
            if raw is None or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                left_out.append(name)
                continue
            data = base64.b64encode(raw).decode("ascii")
            budget -= len(data)
            carried.append({"type": "image", "data": data, "mimeType": images["mimeType"]})
        if left_out:
            carried.append({"type": "text", "text": f"Not carried in this answer: {', '.join(left_out)} (one answer "
                                                    f"carries {images['maxCount']} pictures at most, each "
                                                    f"{images['maxBytes'] // 2 ** 20} MiB at most, within its size): "
                                                    "each is among downloads."})
        return carried
