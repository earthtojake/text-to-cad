"""The MCP server's CAD work: the verb tools of the catalogue (``cad_inspect``, ``cad_snapshot``, ``cad_export``,
``cad_dfm``) and ``cad_build``, each an adapter over ONE small interface (``Work``) that the task mechanism
implements: start a task of a kind with arguments for an account, wait a bounded time for it, read its result.

**The interface.** ``Work.start(account, kind, arguments)`` starts a task and answers it (``Task``);
``Work.wait(account, task, seconds)`` answers it as it is once it ended or ``seconds`` passed, whichever is first
(``0``: as it is now: a read), None for no task of the account's by that id; ``Work.cancel(account, task)`` stops it,
answered as ``wait`` answers. A task's ``kind`` is a verb (``KINDS``); its ``state`` one of ``STATES``; once it is
``done`` its ``result`` is the command's JSON (``cad <verb> --json``'s answer: ``{"ok": true, ...}``, or its refusal
``{"ok": false, "error", "reason"}``), with any pictures it drew (``images``: ``{"name", "mimeType", "data"}``, the
data base64); a task that ``failed`` with no answer of the command's says why in ``message``.

**What each adapter starts.** A verb tool's arguments are checked against the schema the catalogue gives the hosted
server (``catalogue``: ``cad._mcp.catalog``'s, read off the commands' parsers, as ``cad mcp`` lists its own), its
``source`` resolved to a document the asker reads (its own by its path in the account or its link, or a share by its
link: the server's ``resolve``), and the task started is of the verb's kind with ``{"document": {"id", "version",
"account"}, "arguments": <the rest, by the catalogue's names>}``. ``cad_build {name, code?, model?}`` starts a
``build`` with those three: the script's name in the account, its whole text (kept as its next version before it
runs), and the model to build (``FILE.py::MODEL``'s ``MODEL``).

**A call waits** up to ``WAIT_SECONDS`` (the function answers within 29 s: the rest is the call's own reads and
answer). A task that ends within it is answered as the local tool answers: the command's JSON as the text and the
structured content, each picture as image content (at most ``IMAGES``' count and size, and no more than the answer
carries: ``ANSWER_BYTES``), its refusal an error result. One still running then is answered ``{"task", "state"}``,
saying to call ``cad_wait {"task"}``, which waits as long again and answers the same. A client that asks for a task
(MCP's tasks, 2025-11-25: ``tools/call`` with ``task``) is answered the task at once, and reads it by ``tasks/get``,
``tasks/result`` (which waits as a call waits, and is refused while it still works, to be asked again) and
``tasks/cancel``.

The tools are offered only where the mechanism is (``Work`` given to the server); this module holds no state.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

__all__ = ["BUILD", "ENDED", "IMAGES", "KINDS", "STATES", "WAIT", "WAIT_SECONDS", "Task", "Work", "WorkTools",
           "catalogue", "task_of"]

KINDS = ("build", "inspect", "snapshot", "export", "dfm")
STATES = ("queued", "running", "done", "failed", "cancelled")
ENDED = frozenset({"done", "failed", "cancelled"})
# How long one call waits for its task's end, in seconds.
WAIT_SECONDS = 20.0
# What the pictures of a verb's answer may be: the catalogue's (``IMAGES``), for the tools whose entry says so.
IMAGES = {"mimeType": "image/png", "maxCount": 8, "maxBytes": 3 * 1024 * 1024}
# How often a client is asked to poll a task, and how long it is said to be kept.
POLL_MS = 2000
TASK_TTL_MS = 60 * 60 * 1000
# The key of a result's ``_meta`` that names the task it is the result of.
RELATED_TASK = "io.modelcontextprotocol/related-task"
# MCP's task statuses, by a task's state.
_STATUS = {"queued": "working", "running": "working", "done": "completed", "failed": "failed",
           "cancelled": "cancelled"}
_CATALOGUE = "catalogue.json"
_WRITES = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}
_READS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


@dataclass(frozen=True)
class Task:
    """A task as the mechanism answers it (the module)."""

    id: str
    kind: str
    state: str
    created: float
    updated: float
    result: dict[str, Any] | None = None
    images: tuple[dict[str, Any], ...] = ()
    message: str | None = None


class Work(Protocol):
    """The task mechanism (the module)."""

    def start(self, account: str, kind: str, arguments: dict[str, Any]) -> Task: ...

    def wait(self, account: str, task: str, seconds: float) -> Task | None: ...

    def cancel(self, account: str, task: str) -> Task | None: ...


class Failed(Exception):
    """A call refused before any task started: its words, and its reason (``cad._cli.errors``' codes)."""

    def __init__(self, message: str, reason: str = "invalid_argument") -> None:
        super().__init__(message)
        self.reason = reason


def catalogue() -> list[dict[str, Any]]:
    """The verb tools the catalogue gives the hosted server (``cad._mcp.catalog.as_json``): as the package carries it,
    made when it was packaged (``scripts/deploy/hosted_aws.py`` puts it beside this module), else read off the
    commands' parsers now (beside cad's source: a test)."""
    here = Path(__file__).with_name(_CATALOGUE)
    if here.is_file():
        return json.loads(here.read_text("utf-8"))["tools"]
    from cad._mcp.catalog import as_json

    return json.loads(as_json())["tools"]


def _listed(entry: dict[str, Any]) -> dict[str, Any]:
    """A catalogue entry as the hosted server lists it (the catalogue's ``listed("hosted")``)."""
    arguments = [each for each in entry["arguments"] if "hosted" in each["servers"]]
    schema: dict[str, Any] = {"type": "object", "properties": {each["name"]: each["schema"] for each in arguments},
                              "additionalProperties": False}
    required = [each["name"] for each in arguments if each["required"]]
    if required:
        schema["required"] = required
    return {"name": entry["name"], "title": entry["title"], "description": entry["description"],
            "inputSchema": schema, "outputSchema": entry["outputSchema"], "annotations": entry["annotations"]["hosted"],
            "execution": {"taskSupport": "optional"}}


BUILD = {
    "name": "cad_build", "title": "cad build",
    "description": ("Build one model of a script of your account on cad.fun's machines, as `cad build` builds it: the "
                    "script is imported as a module (its `if __name__ == \"__main__\":` block does not run) and the "
                    "model named is called, writing the documents it declares into your account. Send the script's "
                    "whole text in code each time; with no code its current version runs again. Answers the build's "
                    f"report, `cad build --json`'s (its files, among them the .xbf to show or read). A call waits "
                    f"{WAIT_SECONDS:.0f} s at most: a build still running then answers its task, to wait for with "
                    "cad_wait."),
    "inputSchema": {"type": "object", "additionalProperties": False, "required": ["name"], "properties": {
        "name": {"type": "string", "description": "The script's path in your account, a .py: parts/bracket.py."},
        "code": {"type": "string", "description": "The script's whole text, kept as its next version before it runs "
                                                  "(1,000,000 characters at most). Left out, its current version runs."},
        "model": {"type": "string", "description": "The model to build, as cad build FILE.py::MODEL names it. Left "
                                                   "out, the script's one model (with several, nothing is built and "
                                                   "the answer lists each one's address in models)."}}},
    "outputSchema": {"type": "object"}, "annotations": _WRITES, "execution": {"taskSupport": "optional"},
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
_CODE_CHARACTERS = 1_000_000


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat().replace("+00:00", "Z")


def task_of(task: Task) -> dict[str, Any]:
    """A task as MCP says it."""
    said: dict[str, Any] = {"taskId": task.id, "status": _STATUS[task.state], "ttl": TASK_TTL_MS,
                            "createdAt": _iso(task.created), "lastUpdatedAt": _iso(task.updated),
                            "pollInterval": POLL_MS}
    if task.state in ("queued", "running"):
        said["statusMessage"] = task.state
    elif task.state == "failed" and (task.message or (task.result or {}).get("error")):
        said["statusMessage"] = str(task.message or task.result["error"])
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
class WorkTools:
    """The work's tools over ``work``, for the server: ``resolve(asker, source)`` gives the document a source names
    that the asker reads (``Failed`` for none), ``text(answer)``/``refused(answer)`` the local result shapes."""

    work: Work
    resolve: Callable[[Any, Any], dict[str, Any]]
    wait_seconds: float = WAIT_SECONDS
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.entries:
            self.entries = {entry["name"]: entry for entry in catalogue() if "hosted" in entry["servers"]}

    def listed(self) -> list[dict[str, Any]]:
        """The tools the work offers, as ``tools/list`` gives them: ``cad_build``, the verbs, ``cad_wait``."""
        return [BUILD, *(_listed(entry) for entry in self.entries.values()), WAIT]

    def scope(self, name: str) -> str | None:
        """The scope a call of ``name`` needs, or None where it is not one of the work's tools."""
        if name == "cad_build":
            return "cad:build"
        return "cad:read" if name in self.entries or name == "cad_wait" else None

    def tasked(self, name: str) -> bool:
        return name == "cad_build" or name in self.entries

    # -- starting ------------------------------------------------------------------------------------------------

    def start(self, asker: Any, name: str, arguments: dict[str, Any]) -> Task:
        """The task a call of ``name`` starts, its arguments checked (``Failed`` refusing them)."""
        if name == "cad_build":
            checked(name, BUILD["inputSchema"], arguments)
            script = arguments["name"]
            if not script.endswith(".py") or script.startswith("/") or not script.strip("/"):
                raise Failed(f"cad_build: name {script} is no script of your account: its path there, a .py "
                             "(parts/bracket.py)")
            if len(arguments.get("code") or "") > _CODE_CHARACTERS:
                raise Failed(f"cad_build: code is {_CODE_CHARACTERS:,} characters at most")
            given = {key: arguments[key] for key in ("name", "code", "model") if key in arguments}
            return self.work.start(asker.account, "build", given)
        entry = self.entries[name]
        checked(name, _listed(entry)["inputSchema"], arguments)
        rest = {key: value for key, value in arguments.items() if key != "source"}
        document = None
        if "source" in arguments:
            record = self.resolve(asker, arguments["source"])
            document = {"id": record["id"], "version": record["version"], "account": record["account"]}
        return self.work.start(asker.account, entry["command"], {"document": document, "arguments": rest})

    def waited(self, asker: Any, task: str, seconds: float | None = None) -> Task:
        found = self.work.wait(asker.account, task, self.wait_seconds if seconds is None else seconds)
        if found is None:
            raise Failed(f"no task {task} is this account's", "not_found")
        return found

    # -- answering -----------------------------------------------------------------------------------------------

    def answer(self, task: Task, budget: int) -> dict[str, Any]:
        """A task as its tool answers it (the module), its pictures within ``budget`` bytes of answer."""
        if task.state not in ENDED:
            said = {"task": task.id, "state": task.state}
            return {"content": [{"type": "text", "text": (
                f"Still {task.state} after {self.wait_seconds:.0f} s: call cad_wait with "
                f"{json.dumps({'task': task.id})} to wait for it.")}], "structuredContent": said}
        if task.state == "cancelled" or not isinstance(task.result, dict):
            words = task.message or ("It was cancelled." if task.state == "cancelled" else "It answered nothing.")
            failure = {"ok": False, "error": words, "reason": "cancelled" if task.state == "cancelled" else "failed"}
            return {"content": [{"type": "text", "text": json.dumps(failure)}], "structuredContent": failure,
                    "isError": True}
        text = json.dumps(task.result, ensure_ascii=False)
        result: dict[str, Any] = {"content": [{"type": "text", "text": text}], "structuredContent": task.result}
        if task.result.get("ok") is False or task.state == "failed":
            result["isError"] = True
            return result
        entry = self.entries.get(f"cad_{task.kind}")
        images = (entry or {}).get("images")
        if images and task.images:
            result["content"] += _pictures(task.images, images, budget - 2 * len(text) - 1024)
        return result


def _pictures(given: tuple[dict[str, Any], ...], images: dict[str, Any], budget: int) -> list[dict[str, Any]]:
    """The pictures an answer carries: PNGs, at most ``images``' count and size each, while the answer has room;
    each other named in a line."""
    shown: list[dict[str, Any]] = []
    left_out: list[str] = []
    for picture in given:
        data = picture.get("data") if isinstance(picture, dict) else None
        name = str((picture or {}).get("name") or "picture")
        try:
            raw = base64.b64decode(data or "", validate=True)
        except (ValueError, binascii.Error):
            raw = b""
        if (not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw) > images["maxBytes"]
                or len(shown) >= images["maxCount"] or len(data) > budget):
            left_out.append(name)
            continue
        budget -= len(data)
        shown.append({"type": "image", "data": data, "mimeType": images["mimeType"]})
    if left_out:
        shown.append({"type": "text", "text": f"Not carried in this answer: {', '.join(left_out)} (one answer "
                                              f"carries {images['maxCount']} pictures at most, each "
                                              f"{images['maxBytes'] // 2 ** 20} MiB at most, within its size)."})
    return shown
