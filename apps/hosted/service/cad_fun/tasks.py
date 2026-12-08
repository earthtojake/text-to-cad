"""Tasks: the one way the service offers work that outlasts a request, a build of a model and each verb of the command
on a document. The API function never waits on such work (its answer is due within seconds); it starts a task, which
a CAD function runs (``work/``), and reads it. The routes here and the MCP server's CAD tools (``tools.py``) are its
two callers, and start, read and cancel the same tasks.

* ``POST /api/tasks`` ``{"kind": "build", "name", "code", "model"?}`` or ``{"kind": "inspect" | "snapshot" |
  "export" | "dfm", "source", ...the verb's arguments, "dst"?}``: ``202 {"id", "state"}``, the task queued and its
  function asked to run it (an asynchronous invocation, the account its tenant);
* ``GET /api/tasks/<id>``: ``{"id", "kind", "state", "created", "started", "ended", "timings", "result" | "error"}``,
  ``state`` one of ``STATES``, its ``result`` or its ``error`` once it has ended;
* ``DELETE /api/tasks/<id>``: ``202 {"id", "state"}``, the task canceled where it was queued, asked to stop where it
  runs (its function polls for it, and kills what it started); ``409`` for one that has ended.

``POST`` and ``GET`` take ``?wait=<seconds>`` (``MAX_WAIT`` at most) and then hold the answer until the task ends or
the wait runs out, so a short task costs one round trip: a ``POST`` whose task ended in time answers ``200`` with the
task as ``GET`` answers it.

**Who may.** A verb that reads needs ``cad:read``; a build, and a verb that writes a document of the account (an
export with a ``dst``), ``cad:build``. A task is its account's: any other's is a 404, as one that is not there.

**A build's input** is one module: ``name`` its file's name in the account (``arm.py``, ``robots/arm.py``), ``code``
its text, ``model`` the function to build (it may be left out where the module declares one). The code is kept as
the account's bytes first (it is the source the built document carries), so a task holds its digest, never the text;
and which bytes a module's name last was is kept (``script:``, below), so a build that sends no ``code`` builds the
module as it was last sent.

**A verb's input** is its tool's, as the hosted server of the command's own catalogue offers it
(``cad._mcp.catalog``, read by ``verbs``): ``source`` names a document the asker reads (``documents.named``: its id,
its link, ``https://<host>/p/<id>``, or the account's name of it, ``robots/arm.xbf``; the account's own, or a
share's); the rest are the command's options by their names. ``dst``, which the catalogue keeps for a computer's
path, is here a name in the account: an export is then committed there as a document (a new one, or the next version
of the one of that name), where otherwise the file is answered as a short-lived link.

**What a CAD function is given, and what is taken from it.** A CAD function runs the account's code, which can read
whatever the function holds; so it holds no credential of the service's, and the API hands each task what it needs
as links it signs for that task alone (``Tasks._grant``, read by ``work/carry.py``): a read of each file to place
(the module; the document's files), one form that writes under the task's own prefix of the bucket
(``tmp/tasks/<account>/<task>/``, kept a day) and nowhere else, and the reads of the task's two marks. The function
writes what its run made (``out/<name>``), then its answer (``result.json``), and commits nothing.

The service **settles** a task from what its prefix holds (``Tasks.settle``): whenever the task is read, and when
its invocation ends (Lambda sends each one's end to the ``finish`` function, ``finished``, so a task nobody waits
for is settled too). What the function wrote is the account's own word, checked as such: the answer's shape, each
file's name, its size and its SHA-256 as S3 took it. A build's document (its file, and the module's code the API
kept as its source) and an export's (``dst``) are committed here, by the service, through the one path every commit
takes (``documents.commit``, as ``POST /api/documents`` commits): the next version of the account's document of that
name (found by the name's claim) or a new one, numbered in the account's feed, so a page that watches the document
hears the build's version as it hears any other. One settles at a time (``settling``), and an ended task is never
settled again.

**The record** (the tasks table, ``account`` and ``sk``; every item is deleted at its ``expires``, the table's TTL):

* ``task:<id>``: the task: ``kind``, ``function`` (which CAD function runs it), ``scope``, ``state``, ``request``
  (JSON), ``created``, ``started``, ``ended``, ``deadline``, ``cancel`` (asked to stop), ``key`` (the SHA-256 of
  the word its invocation carries, which ``finished`` asks for), ``timings`` and its ``result`` or ``error`` (JSON;
  a result too long for an item is an object of the bucket, ``result_key``). Kept ``TASK_SECONDS``;
* ``run:<id>``: one for each task of the account that has not ended, until its deadline: what an account runs at
  once is counted from these (``ACCOUNT_TASKS``, ``ACCOUNT_BUILDS`` of them builds; ``ACCOUNT_MAKINGS`` of the
  service's own kind, apart), and how long each has run so far (``created``, and no longer than its ``grant``);
* ``spent:<function>:<hour>``: the seconds the account's tasks of that CAD function ran in that hour of the clock
  (**An hour's seconds**), kept an hour past its end;
* ``lock:<name>``: the build of a module going now, by the module's name: one build at a time for a document, a
  second refused (409) naming the first;
* ``script:<the name's SHA-256>``: the bytes a module's name was last built from (``code``, their SHA-256), kept
  with no end: what a build that sends no code builds, where the account still holds them.

**The service's own kind**, ``pieces`` (``pieces.py``): what a page draws of a document, and a document written as
another file, each made by the ``read`` function as a task no caller starts here (``POST /api/tasks`` knows the kinds
of ``KINDS`` alone). A commit and a read by the document's owner start them, one for each version (the rows
``pieces:<what>:<the bytes' SHA-256>:...``, each the task that makes it, and ``drawn:<document>``, what the
document's last commit started); they take no place among what the account's callers run at once, the account has
``ACCOUNT_MAKINGS`` of them at once (one past that is not started: its page asks again, and a commit's is started by
its owner's page), they run on the ``read`` function's seconds of the hour as any read does, and their results are
kept under the account (``pieces.settled``), not committed as documents.

**An hour's seconds.** A CAD function's instances are everyone's (the stack reserves so many of each), so what one
account's tasks hold of them is counted and has an end: ``HOUR_SECONDS`` of each function in an hour of the clock.
A task that ends is counted for the seconds from when it was started to when the service read its end, by the
service's own clock and no more than it was given (a task no function took counts nothing); a task started is given
its function's time, or what the account has left of the hour where that is less (its invocation carries it,
``seconds``, and its function kills what runs past it: ``timeout``, said with what it had); and one started with
less than ``LEAST_SECONDS`` left -- what the hour's ended tasks ran, and what those not ended have run so far, from
when each was started and no longer than it was given -- is refused 429, ``retry-after`` the seconds to the hour's end. Tasks started together are each given what was left
when they started, so an hour's worst is its seconds and the time of the others an account runs at once. The
numbers are of what was measured: a build takes seconds (7 of the function's time for a bracket), a read 2 to 10,
a large assembly's two makings 25 each, so 1200 seconds of builds are some 170 builds or one that runs its whole
900 and another 300, and 1800 of reads some 300 reads, or 36 versions of a large assembly drawn; and to hold every
instance of a function all hour takes some 20 accounts where it took 5.

**An account being deleted** starts no task (who is asking refuses its every credential) and commits nothing (a
task of it that settles meanwhile fails: ``Store.commit`` refuses the account). Its deletion takes its tasks with it
(``sweeper.Sweeper._tasks``): each one not ended is asked to stop, every item of the account's here is deleted, and
so is what its tasks left under ``tmp/tasks/<account>/``.

**The sweep** of bytes no document names (``sweeper``) is told of the bytes a task writes among the account's: a
build's code as it is kept (``Store.put_blob``) and a file copied at settling (``Store.dirty``), each named by a
document only once its task's commit is written. A commit waits on a sweep and asks which bytes are held after it,
so one whose file a sweep took copies it again from the task's prefix; one whose code a sweep took (bytes held from
before, older than the sweep's grace and named by nothing) fails, saying so, to be sent again.

A task that has not ended by its ``deadline`` (the time its function may take, and ``QUEUE_SECONDS`` to start) is
read as failed: ``not_started`` where no function took it, ``lost`` where one did and never answered (it ran out of
memory or of time); ``finished`` says the same sooner, as the invocation ends.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable

from cad._engine.ids import is_id
from cad._engine.parameters import record as parameters_record
from cad._engine.parameters import recorded
from cad._viewer.content_types import content_type_for_path
from cad._viewer.http_app import ApiError, send_json
from cad._viewer.kinds import file_kind
from cad._viewer.pages import document_page

from . import documents
from .auth.basics import origin_of
from .auth.store import Table
from .storage import (LINK_SECONDS, Conflict, Missing, Store, TooLarge, Withheld, _name, blob_key, error_code,
                      tables_of_environment)

__all__ = ["ACCOUNT_BUILDS", "ACCOUNT_TASKS", "BUILD", "CANCEL", "ENDED", "FUNCTIONS", "Functions", "KINDS",
           "ACCOUNT_MAKINGS", "Busy", "HOUR_SECONDS", "LEAST_SECONDS",
           "MAX_DOCUMENT", "MAX_FILES", "MAX_PLACED", "MAX_UPLOAD", "MAX_WAIT", "OUT", "PIECES", "READS", "RESULT",
           "SECONDS", "STARTED", "STATES", "TASK_SECONDS", "Tasks", "answer", "finished", "of_environment", "settled",
           "temporary_key"]

BUILD = "build"
#: The verbs that are tasks: the command's own (``cad._mcp.catalog.VERBS``), which ``verbs`` reads.
READS = ("inspect", "snapshot", "export", "dfm")
#: Every kind of task a caller starts, and the CAD function that runs it.
KINDS = {BUILD: "build", **{verb: "read" for verb in READS}}
#: The service's own kind beside them: the pieces a page draws a document from, and a document's exports
#: (``pieces.py``), which no caller starts here.
PIECES = "pieces"
FUNCTIONS = {**KINDS, PIECES: "read"}
STATES = ("queued", "running", "done", "failed", "canceled")
ENDED = frozenset(STATES[2:])
#: The longest a request waits for a task's end, in seconds: under the API function's own time.
MAX_WAIT = 20
#: How long each CAD function may take (its timeout in the stack), by its name.
SECONDS = {"build": 900, "read": 300}
#: How long a task may wait for its function to start before it is dropped.
QUEUE_SECONDS = 300
#: How long a task is kept after it was made: the bucket's temporary prefix keeps its files as long.
TASK_SECONDS = 86400
#: What one account runs at once: tasks that have not ended, and builds among them; and, apart from those, the
#: service's own makings of what its documents' pages draw (``pieces.py``: what two commits start, three each).
ACCOUNT_TASKS = 6
ACCOUNT_BUILDS = 2
ACCOUNT_MAKINGS = 6
#: How many seconds of each CAD function one account's tasks have in an hour of the clock (**An hour's seconds**),
#: by the function's name; and the least a task is started for: with less left, it is refused.
HOUR_SECONDS = {"build": 1200, "read": 1800}
LEAST_SECONDS = 10
#: The longest module's code, in characters, and a verb's arguments, in bytes of JSON.
MAX_CODE = 1_000_000
MAX_ARGUMENTS = 100_000
#: The longest result an item holds, in bytes of JSON; a longer one is an object of the bucket.
INLINE_RESULT = 200_000
#: The longest result an answer carries (a function's answer is at most about 6 MB).
MAX_RESULT = 4_000_000
#: The names under a task's prefix (``work/carry.py`` has the same): what its run made (``OUT`` and the file's
#: name), what its function answered, and its two marks.
OUT = "out/"
RESULT = "result.json"
STARTED = "started"
CANCEL = "cancel"
#: The largest object a task's form writes, in bytes; the largest document a build commits; the most files a read
#: answers, and the most bytes of them.
MAX_UPLOAD = 500 * 2**20
MAX_DOCUMENT = 300 * 2**20
MAX_FILES = 32
MAX_BYTES = 500 * 2**20
#: The most files of a document a read places (each is a link in its invocation), and the most bytes of them.
MAX_PLACED = 64
MAX_PLACED_BYTES = 2**30
#: How long one settling of a task holds it before another may take it over.
SETTLE_SECONDS = 120
#: What a task's file is sent as where it is no document's (a document's file by ``content_type_for_path``).
_TYPES = {"png": "image/png", "json": "application/json", "txt": "text/plain; charset=utf-8"}
_MODEL = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_HINT = "a task's routes are POST /api/tasks, GET /api/tasks/<id> and DELETE /api/tasks/<id>"


def temporary_key(account: str, task: str, name: str) -> str:
    """Where a task's file is kept until the bucket's temporary prefix lets it go: a picture, an exported file, what
    its function answered. Everything under a task's prefix (``tmp/tasks/<account>/<task>/``) is its function's to
    write, by the form the task carries, for as long as the form lasts: the account's own code holds that form, so
    nothing here is believed for more than the task's own word about itself."""
    return f"tmp/tasks/{account}/{task}/{name}"


def kept_result_key(account: str, task: str) -> str:
    """Where the service keeps a task's result too long for an item: beside the task's prefix, never under it, so the
    task's form (which writes ``<task>/...`` alone) cannot write it; under ``tmp/tasks/<account>/``, which an
    account's deletion lists and the bucket lets go in a day."""
    return f"tmp/tasks/{account}/{task}.kept-result.json"


def kept_file_key(account: str, task: str, name: str) -> str:
    """Where the service keeps its own copy of the file ``name`` a task's function wrote, while it reads which bytes
    they are: beside the task's prefix, as ``kept_result_key`` is, where no form writes."""
    return f"tmp/tasks/{account}/{task}.kept/{hashlib.sha256(name.encode('utf-8')).hexdigest()}"


def builds(request: dict[str, Any], name: str) -> bool:
    """Whether a build of ``request`` may commit the document ``name`` (its name in the account): held to what the
    request says, never to what its code answers (the code may be anyone's: a clone rebuilt, a module an agent was
    handed). The module's own document, beside it (its folder, and its stem or the model the request names, of any
    kind a document is), or the one the request names (``out``)."""
    if request.get("out") == name:
        return True
    folder, _, module = request["name"].rpartition("/")
    there, _, file = name.rpartition("/")
    stem = file.rpartition(".")[0]
    return there == folder and stem in (module.removesuffix(".py"), request.get("model") or module.removesuffix(".py"))


def _script(name: str) -> str:
    """The sort key of the item that holds which bytes the module ``name`` was last built from."""
    return f"script:{hashlib.sha256(name.encode('utf-8')).hexdigest()}"


@dataclass(frozen=True)
class Functions:
    """The CAD functions' names, as the stack names them."""

    build: str
    read: str


class Busy(ApiError):
    """A making not started because the account's makings that have not ended are as many as it has at once: what
    asked for it asks again in a moment (a page's read answers that its pieces are still to come)."""


class _Unread(ValueError):
    """What a CAD function left for its task is not what one leaves: the task fails, saying so."""


class _Refused(Exception):
    """What a task made is not kept: the task fails with ``error``."""

    def __init__(self, error: dict[str, Any]) -> None:
        super().__init__(error.get("message"))
        self.error = error


def _text(value: Any, most: int = 20_000) -> str:
    return value[-most:] if isinstance(value, str) else ""


def _wrote(value: Any, most: int = 20_000) -> str:
    """The end of what a run wrote on a stream, as its function bounded it (``work.runs.tail``: ``...`` leads
    where it was cut), and bounded again here, the same way, whatever a function says."""
    text = value if isinstance(value, str) else ""
    return text if len(text) <= most + 3 else "..." + text[-most:]


class Tasks:
    """The tasks of every account (the module): started, read and settled by the service, run by the CAD functions.
    ``invoke(function, account, payload)`` asks a CAD function to run a task, without waiting for it."""

    def __init__(self, store: Store, table: str, functions: Functions,
                 invoke: Callable[[str, str, dict[str, Any]], None], *, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep,
                 new_id: Callable[[], str] = lambda: str(uuid.uuid4())) -> None:
        self.store, self.table, self.functions, self.invoke = store, Table(store.dynamodb, table), functions, invoke
        self.clock, self.sleep, self.new_id = clock, sleep, new_id
        # Whether an account's wait may hold the API's instance (``limits.Limits.wait``, set by the app); None: any.
        self.holds: Callable[[str], bool] | None = None

    # --- the record ----------------------------------------------------------------------------------------------

    def get(self, account: str, ident: str) -> dict[str, Any] | None:
        """The account's task ``ident`` as its item holds it, or None; one past its deadline is ended first."""
        found = self.table.get(account=account, sk=f"task:{ident}")
        if found is None:
            return None
        if found["state"] not in ENDED:
            found = self.settle(account, ident, found) or found
        if found["state"] not in ENDED and self.clock() > found["deadline"]:
            waiting = found["state"] == "queued"
            error = {"reason": "not_started" if waiting else "lost",
                     "message": "no function took the task in time: the service is busy, send it again" if waiting
                     else "the task's function stopped before it answered: it ran out of memory or of time"}
            found = self._ended(found, "failed", error=error, was=found["state"]) or self.table.get(
                account=account, sk=f"task:{ident}") or found
        return found

    def _release(self, task: dict[str, Any]) -> None:
        """What a task that has ended no longer holds: its place among the account's running, and a build's lock."""
        self.table.delete({"account": task["account"], "sk": f"run:{task['id']}"})
        if task["kind"] == BUILD:
            name = json.loads(task["request"])["name"]
            self.table.delete({"account": task["account"], "sk": f"lock:{name}"}, "#task = :task", {"#task": "task"},
                              {":task": task["id"]})

    def _ended(self, task: dict[str, Any], state: str, *, was: str, result: Any = None, error: Any = None,
               timings: dict[str, Any] | None = None, started: float | None = None) -> dict[str, Any] | None:
        """The task ended as ``state`` where it is still ``was``: its item then, or None where it moved meanwhile."""
        names = {"#state": "state", "#ended": "ended"}
        values: dict[str, Any] = {":state": state, ":ended": self.clock(), ":was": was}
        sets = ["#state = :state", "#ended = :ended"]
        if started is not None:
            names["#started"], values[":started"] = "started", started
            sets.append("#started = :started")
        if result is not None:
            text = json.dumps(result, separators=(",", ":"))
            if len(text.encode("utf-8")) > INLINE_RESULT:
                key = kept_result_key(task["account"], task["id"])
                self.store.s3.put_object(Bucket=self.store.bucket, Key=key, Body=text.encode("utf-8"),
                                         ContentType="application/json")
                names["#key"], values[":key"] = "result_key", key
                sets.append("#key = :key")
            else:
                names["#result"], values[":result"] = "result", text
                sets.append("#result = :result")
        if error is not None:
            names["#error"], values[":error"] = "error", json.dumps(error, separators=(",", ":"))
            sets.append("#error = :error")
        if timings is not None:
            names["#timings"], values[":timings"] = "timings", json.dumps(timings, separators=(",", ":"))
            sets.append("#timings = :timings")
        done = self.table.update({"account": task["account"], "sk": f"task:{task['id']}"}, "SET " + ", ".join(sets),
                                 names, values, condition="#state = :was")
        if done is not None:
            reached = not (was == "queued" and (state == "canceled" or (error or {}).get("reason") == "not_started"))
            self._charge(task, values[":ended"] if reached else None)
            self._release(task)
        return done

    # --- an hour's seconds ---------------------------------------------------------------------------------------

    def _spent(self, account: str, function: str, now: float) -> dict[str, Any]:
        """The key of the item that counts what the account's tasks of ``function`` ran in the hour ``now`` is in."""
        return {"account": account, "sk": f"spent:{function}:{int(now // 3600)}"}

    def _charge(self, task: dict[str, Any], ended: float | None) -> None:
        """What a task that ended ran, counted against its account's hour: the seconds from when it was started to
        ``ended``, by the service's own clock (what a function says of its time is its account's word), and no more
        than it was given; nothing for one no function took (``ended`` None)."""
        if ended is None:
            return
        function = task.get("function") or FUNCTIONS[task["kind"]]
        given = float(task.get("grant") or SECONDS[function])
        seconds = max(1, math.ceil(min(max(ended - float(task["created"]), 0.0), given)))
        self.table.update(self._spent(task["account"], function, ended),
                          "SET #seconds = if_not_exists(#seconds, :none) + :seconds, #expires = :expires",
                          {"#seconds": "seconds", "#expires": "expires"},
                          {":none": 0, ":seconds": seconds, ":expires": (int(ended // 3600) + 2) * 3600})

    def _granted(self, account: str, function: str, running: list[dict[str, Any]], now: float) -> int:
        """How many seconds a task of ``function`` started now may run: its function's time, or what the account has
        left of the hour's where that is less. Refused (429, ``retry-after`` the hour's end) with too little left."""
        held = self.table.get(**self._spent(account, function, now)) or {}
        spent = float(held.get("seconds") or 0) + sum(
            min(max(now - float(each.get("created") or now), 0.0), float(each.get("grant") or SECONDS[function]))
            for each in running if FUNCTIONS.get(each["kind"]) == function)
        left = HOUR_SECONDS[function] - spent
        if left < LEAST_SECONDS:
            ends = max(1, math.ceil(3600 - now % 3600))
            what = "builds" if function == "build" else "reads"
            raise ApiError(429, f"this account's {what} have run {HOUR_SECONDS[function]} seconds this hour, which "
                           f"is what an account's {what} have in one",
                           f"the hour ends in {ends} seconds: send it again then; cad on a computer has no such "
                           "limit", [("retry-after", str(ends))], seconds=HOUR_SECONDS[function])
        return int(min(SECONDS[function], left))

    # --- what a CAD function left -------------------------------------------------------------------------------

    def _head(self, key: str) -> dict[str, Any] | None:
        """What S3 says of the object ``key`` (its size, the SHA-256 it took it with), or None for none."""
        try:
            return self.store.s3.head_object(Bucket=self.store.bucket, Key=key, ChecksumMode="ENABLED")
        except Exception as error:  # noqa: BLE001 -- only S3's word for an object that is not there is taken
            if error_code(error) in ("404", "NoSuchKey", "NotFound"):
                return None
            raise

    def _claim(self, task: dict[str, Any]) -> dict[str, Any] | None:
        """The task taken to be settled, by this caller alone: its item, or None where another holds it (one that
        held it ``SETTLE_SECONDS`` and did not end it lost it)."""
        now = self.clock()
        key = {"account": task["account"], "sk": f"task:{task['id']}"}
        names = {"#state": "state", "#settling": "settling"}
        values = {":now": now, ":was": task["state"]}
        return (self.table.update(key, "SET #settling = :now", names, values,
                                  condition="#state = :was AND attribute_not_exists(#settling)")
                or self.table.update(key, "SET #settling = :now", names, {**values, ":stale": now - SETTLE_SECONDS},
                                     condition="#state = :was AND #settling < :stale"))

    def settle(self, account: str, ident: str, found: dict[str, Any] | None = None,
               lost: str | None = None, over: bool = False) -> dict[str, Any] | None:
        """The account's task brought up to what its function left (the module): ended, where the function
        answered; running, where it only marked it started; as it was otherwise -- or, with ``lost`` (how its
        invocation ended without an answer), failed. Its item then; None for no such task. ``over``: Lambda said
        the invocation that ran it ended. An answer read before that is its function's word alone, which code the
        function ran could have written while it runs on: the task is then asked to stop as it is ended, so what
        it no longer counts as running does not run."""
        found = found or self.table.get(account=account, sk=f"task:{ident}")
        if found is None or found["state"] in ENDED:
            return found
        key = {"account": account, "sk": f"task:{ident}"}
        answered = self._head(temporary_key(account, ident, RESULT))
        if answered is None:
            if lost is not None:
                began = found["state"] == "running" or self._head(temporary_key(account, ident, STARTED)) is not None
                error = {"reason": "lost" if began else "not_started", "how": lost,
                         "message": "the task's function stopped before it answered: it ran out of memory or of time"
                         if began else "no function took the task in time: the service is busy, send it again"}
                return self._ended(found, "failed", error=error, was=found["state"]) or self.table.get(**key)
            if found["state"] == "queued" and self._head(temporary_key(account, ident, STARTED)) is not None:
                found = self.table.update(key, "SET #state = :running, #started = :now",
                                          {"#state": "state", "#started": "started"},
                                          {":running": "running", ":queued": "queued", ":now": self.clock()},
                                          condition="#state = :queued") or self.table.get(**key) or found
            return found
        claimed = self._claim(found)
        if claimed is None:
            return self.table.get(**key) or found
        if not over:
            self.store.s3.put_object(Bucket=self.store.bucket, Key=temporary_key(account, ident, CANCEL), Body=b"",
                                     ContentType="application/octet-stream")
        result = None
        timings: dict[str, Any] = {}
        try:
            state, said, error, timings = self._answer(account, ident, int(answered.get("ContentLength") or 0))
            if state == "done":
                began = self.clock()
                request = json.loads(claimed["request"])
                if claimed["kind"] == PIECES:
                    from . import pieces  # what a page draws of a document, kept where its reads find it

                    result = pieces.settled(self, account, ident, request, said)
                else:
                    result = (self._built(account, ident, request, said) if claimed["kind"] == BUILD
                              else self._read(account, ident, request, said))
                timings["settle"] = round(self.clock() - began, 3)
            function = claimed.get("function") or FUNCTIONS[claimed["kind"]]
            given = float(claimed.get("grant") or SECONDS[function])
            if state == "failed" and isinstance(error, dict) and error.get("reason") == "timeout" \
                    and given < SECONDS[function]:
                what = "builds" if function == "build" else "reads"
                error = {**error, "message": f"{error.get('message') or 'it ran past its time'}: it had the "
                         f"{int(given)} seconds this account's {what} had left of the hour's {HOUR_SECONDS[function]}",
                         "hint": "send it again when the hour ends; cad on a computer has no such limit"}
        except _Unread as unread:
            state, result = "failed", None
            error = {"reason": "internal_error", "message": f"the task's function left no answer to keep: {unread}"}
        except _Refused as refused:
            state, result, error = "failed", None, refused.error
        except BaseException:
            self.table.update(key, "REMOVE #settling", {"#settling": "settling"}, None)
            raise
        queued = timings.get("queued")
        started = claimed.get("started")
        if isinstance(queued, (int, float)) and not isinstance(queued, bool) and queued >= 0:
            started = min(claimed["created"] + queued, self.clock())  # its function's own count of its wait
        return (self._ended(claimed, state, was=claimed["state"], result=result, error=error, timings=timings,
                            started=started) or self.table.get(**key))

    def _answer(self, account: str, ident: str, size: int) -> tuple[str, dict[str, Any], dict[str, Any] | None,
                                                                  dict[str, Any]]:
        """What the task's function answered, as far as it is an answer: its state, its result and its error (each
        an object or nothing) and its timings (numbers by short names)."""
        if size > MAX_RESULT:
            raise _Unread(f"its answer is {size} bytes")
        held = self.store.s3.get_object(Bucket=self.store.bucket, Key=temporary_key(account, ident, RESULT))
        try:
            said = json.loads(held["Body"].read())
        except ValueError:
            raise _Unread("its answer is no JSON") from None
        if not isinstance(said, dict) or said.get("state") not in ENDED:
            raise _Unread("its answer says no state a task ends in")
        result = said.get("result") if isinstance(said.get("result"), dict) else {}
        error = said.get("error") if isinstance(said.get("error"), dict) else None
        if said["state"] != "done" and error is None:
            error = {"reason": "failed", "message": "the task failed, and its function did not say why"}
        if error is not None and len(json.dumps(error).encode("utf-8")) > INLINE_RESULT:  # an item holds it
            error = {"reason": _text(error.get("reason"), 100) or "failed", "message": _text(error.get("message"), 4000),
                     "trimmed": True}
        timed = said.get("timings") if isinstance(said.get("timings"), dict) else {}
        timings = {name: value for name, value in list(timed.items())[:16]
                   if isinstance(name, str) and len(name) <= 24 and (value is None or isinstance(value, (int, float)))}
        return said["state"], result, error, timings

    def _kept(self, account: str, ident: str, name: str, most: int) -> tuple[str, Callable[[], None]]:
        """The file ``name`` a task's function wrote, kept among the account's bytes by its SHA-256: which, and what
        copies it there again (a sweep may take bytes no document names yet: the commit that finds them gone asks
        for them once more). Bytes copied are marked for the sweep (``Store.dirty``), which takes them later where
        the commit that would name them never happens. Refused where the file is not there, or larger than
        ``most``.

        The task's form may write the file's key again at any moment, so nothing read of that key is believed past
        the read. The file is first copied to where the service alone writes (``kept_file_key``), as it was when its
        size was read (the copy is of that ETag: 412 else); the SHA-256 is S3's own of that copy, which no form
        writes; and the account's bytes are a copy of the copy. So the bytes kept are the bytes named, whatever is
        written meanwhile, and whatever two files an ETag (an MD5) can be made to say alike."""
        s3, bucket, key = self.store.s3, self.store.bucket, temporary_key(account, ident, OUT + name)
        found = self._head(key)
        if found is None:
            raise _Unread(f"it names {name}, and wrote no such file")
        size, etag = int(found.get("ContentLength") or 0), found.get("ETag")
        if size > most:
            raise _Refused({"reason": "too_large", "message": f"{name} is {size} bytes: {most} bytes at most are kept"})
        if not etag:
            raise _Unread("S3 said no ETag for a file it wrote")
        held = kept_file_key(account, ident, name)
        try:
            copied = s3.copy_object(Bucket=bucket, Key=held, CopySource={"Bucket": bucket, "Key": key},
                                    CopySourceIfMatch=etag, ChecksumAlgorithm="SHA256",
                                    ContentType="application/octet-stream", MetadataDirective="REPLACE")
        except Exception as error:  # noqa: BLE001 -- only S3's word for a source that changed is taken
            if error_code(error) not in ("PreconditionFailed", "412"):
                raise
            raise _Refused({"reason": "failed", "message": f"{name} was written again after the task answered: "
                            "nothing of it is kept"}) from None
        said = copied.get("CopyObjectResult") or {}
        checksum = said.get("ChecksumSHA256")
        if not isinstance(checksum, str) or said.get("ChecksumType", "FULL_OBJECT") != "FULL_OBJECT":
            raise _Unread("S3 said no SHA-256 for a file it copied")
        sha = base64.b64decode(checksum).hex()

        def copy() -> None:
            s3.copy_object(Bucket=bucket, Key=blob_key(account, sha), CopySource={"Bucket": bucket, "Key": held},
                           ContentType="application/octet-stream", MetadataDirective="REPLACE")
            self.store.dirty(account)

        if self.store.held(account, sha) is None:
            copy()
        return sha, copy

    def _committed(self, account: str, location: str, kept: tuple[str, Callable[[], None]],
                   source: list[tuple[str, str]] = (), parameters: Any = None) -> dict[str, Any]:
        """The bytes ``kept`` (``_kept``'s) committed as the account's document named ``location`` (its own file, by
        that name's last part), with ``source`` where it is a model's: its next version, or a new document. The one
        commit path's (``documents.commit``, which waits on a sweep of the account and is refused for an account
        being deleted), its refusals the task's."""
        sha, copy = kept
        kind = file_kind(location)
        payload: dict[str, Any] = {"name": location, "kind": kind,
                                   "files": [{"name": location.rsplit("/", 1)[-1], "sha256": sha}]}
        if source and kind == "xbf":  # only a model has a source
            payload["source"] = [{"name": name, "sha256": held} for name, held in source]
        if parameters is not None:
            payload["parameters"] = parameters
        try:
            given = documents.checked_commit(payload)
            new = self.store.claimed(account, given["location"]) is None  # the account names no document so yet
            try:
                committed = documents.commit(self.store, account, given)
            except Missing as missing:
                if sha not in missing.shas:
                    raise
                copy()  # a sweep took the file between its copy and this commit: it is still under the task's prefix
                committed = documents.commit(self.store, account, given)
        except (ValueError, ApiError, Missing, Conflict, TooLarge, Withheld) as refused:
            words = str(refused) if not isinstance(refused, Missing) else "the account no longer holds its bytes"
            reason = "too_large" if isinstance(refused, TooLarge) else "taken_down" if isinstance(refused, Withheld) \
                else "failed"
            raise _Refused({"reason": reason,
                            "message": f"{location} was made, and could not be kept as a document: {words}"}) from None
        return {"id": committed["id"], "kind": committed["kind"], "name": committed["name"], "location": location,
                "version": committed["version"], "new": new}

    def _built(self, account: str, ident: str, request: dict[str, Any], said: dict[str, Any]) -> dict[str, Any]:
        """A build's result: the file it names committed with the module's code as the document of that name."""
        built = said.get("built") if isinstance(said.get("built"), dict) else {}
        try:
            name = _name(built.get("name"))
        except ValueError:
            raise _Unread("a build names the document it made") from None
        if file_kind(name) is None or name == request["name"]:
            raise _Unread(f"{name} is no document")
        if not builds(request, name):
            raise _Refused({"reason": "failed", "message": f"{request['name']} built {name}: a build commits its "
                            "module's own document (beside the module, named as the module or as the model its "
                            'request names) or the one its request names ("out"), and no other of the account',
                            "hint": f'send the build with "out": "{name}" where that is the document it makes'})
        kept = self._kept(account, ident, name, MAX_DOCUMENT)
        report = said.get("report") if isinstance(said.get("report"), dict) else {}
        try:
            parameters = recorded(parameters_record(report.get("parameters"))) or None
        except Exception:  # noqa: BLE001 -- parameters that are none are not recorded
            parameters = None
        left = said.get("left_out") if isinstance(said.get("left_out"), list) else []
        source = [(request["name"].rsplit("/", 1)[-1], request["code"])]
        return {"document": self._committed(account, name, kept, source, parameters),
                "report": report, "warm": said.get("warm") is True,
                "left_out": [{"name": _text(each.get("name"), 500), "bytes": each.get("bytes")} for each in left[:100]
                             if isinstance(each, dict) and isinstance(each.get("bytes"), int)],
                "stdout": _wrote(said.get("stdout")), "stderr": _wrote(said.get("stderr"))}

    def _read(self, account: str, ident: str, request: dict[str, Any], said: dict[str, Any]) -> dict[str, Any]:
        """A read's result: the command's answer, and each file it names, as S3 holds it under the task's prefix
        -- or, where the request names a destination, that file committed there."""
        listed = said.get("files") if isinstance(said.get("files"), list) else []
        if len(listed) > MAX_FILES:
            raise _Refused({"reason": "too_large", "message": f"the {request.get('kind', 'task')} wrote "
                            f"{len(listed)} files: a task answers {MAX_FILES} at most"})
        result: dict[str, Any] = {"json": said.get("json"), "files": [], "stderr": _wrote(said.get("stderr"))}
        names = []
        for each in listed:
            try:
                names.append(_name(each.get("name") if isinstance(each, dict) else None))
            except ValueError:
                raise _Unread("a read names each file it wrote") from None
        dst = request.get("dst")
        if dst is not None and len(names) == 1:
            kept = self._kept(account, ident, names[0], MAX_DOCUMENT)
            result["document"] = self._committed(account, dst, kept)
            return result
        total = 0
        for name in names:
            key = temporary_key(account, ident, OUT + name)
            found = self._head(key)
            if found is None:
                raise _Unread(f"it names {name}, and wrote no such file")
            size = int(found.get("ContentLength") or 0)
            total += size
            result["files"].append({"name": name, "bytes": size})
        if total > MAX_BYTES:
            raise _Refused({"reason": "too_large", "message": f"the task wrote {total} bytes: it answers {MAX_BYTES} "
                            "at most"})
        return result

    def _grant(self, account: str, ident: str, files: list[tuple[str, str]], seconds: int,
               owner: str | None = None) -> dict[str, Any]:
        """What the task's invocation carries to work with (the module): links signed here, for it alone. The
        files are ``owner``'s bytes (the account's own, unless it reads a share)."""
        s3, bucket, prefix = self.store.s3, self.store.bucket, temporary_key(account, ident, "")

        def link(key: str) -> str:
            return s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=seconds)

        form = s3.generate_presigned_post(
            Bucket=bucket, Key=prefix + "${filename}", Fields={"x-amz-checksum-algorithm": "SHA256"},
            Conditions=[["content-length-range", 0, MAX_UPLOAD], {"x-amz-checksum-algorithm": "SHA256"},
                        ["starts-with", "$x-amz-checksum-sha256", ""]], ExpiresIn=seconds)
        return {"files": [{"name": name, "url": link(blob_key(owner or account, sha))} for name, sha in files],
                "upload": {"url": form["url"], "prefix": prefix,
                           "fields": {name: value for name, value in form["fields"].items() if name != "key"}},
                "marks": {STARTED: link(prefix + STARTED), CANCEL: link(prefix + CANCEL)}}

    # --- the API's side ------------------------------------------------------------------------------------------

    def start(self, account: str, kind: str, request: dict[str, Any], scope: str,
              files: list[tuple[str, str]], *, counted: bool = True, ident: str | None = None) -> dict[str, Any]:
        """A task of ``account`` queued and its function asked to run it on ``files`` (``(name, sha256)`` each, the
        bytes it places: the account's, or those of the account ``request`` names, a share's): its item. Refused
        (``ApiError``) where the account runs as many as it may, where the module is being built already, or where
        no function takes it, or where its function's seconds of this hour are spent (``_granted``). One not
        ``counted`` is the service's own (``pieces.py``, which gives it its ``ident``): it takes no place among
        what the account's callers run at once, and is refused (``Busy``) where the account's own makings are as
        many as it has at once."""
        now = self.clock()
        function = FUNCTIONS[kind]
        every = [each for each in self.table.query("#account = :account AND begins_with(#sk, :run)",
                                                   {"#account": "account", "#sk": "sk"},
                                                   {":account": account, ":run": "run:"})
                 if each["expires"] > now]
        running = [each for each in every if each["kind"] != PIECES]
        if not counted and len(every) - len(running) >= ACCOUNT_MAKINGS:
            raise Busy(429, f"this account's documents are being drawn, {ACCOUNT_MAKINGS} at once: this one waits",
                       "ask again in a moment", [("retry-after", "2")])
        if counted:
            builds = sum(each["kind"] == BUILD for each in running)
            if len(running) >= ACCOUNT_TASKS or (kind == BUILD and builds >= ACCOUNT_BUILDS):
                most = (f"{ACCOUNT_BUILDS} builds" if kind == BUILD and builds >= ACCOUNT_BUILDS
                        else f"{ACCOUNT_TASKS} tasks")
                raise ApiError(429, f"this account runs {most} at once, and that many have not ended",
                               "wait for one to end (GET /api/tasks/<id>?wait=20), or cancel one (DELETE "
                               "/api/tasks/<id>)", [("retry-after", "10")],
                               running=[each["sk"][len("run:"):] for each in running])
        grant = self._granted(account, function, every, now)
        ident = ident or self.new_id()
        deadline = now + QUEUE_SECONDS + SECONDS[function] + 60
        word = secrets.token_urlsafe(32)
        task = {"account": account, "sk": f"task:{ident}", "id": ident, "kind": kind, "function": function,
                "scope": scope, "state": "queued", "request": json.dumps(request, separators=(",", ":")),
                "created": now, "deadline": deadline, "grant": grant, "expires": int(now) + TASK_SECONDS,
                "key": hashlib.sha256(word.encode("ascii")).hexdigest()}
        if kind == BUILD:
            lock = {"account": account, "sk": f"lock:{request['name']}", "task": ident, "until": deadline,
                    "expires": int(deadline) + 1}
            if not self.table.put(lock, "attribute_not_exists(#sk) OR #until < :now", {"#sk": "sk", "#until": "until"},
                                  {":now": now}):
                held = self.table.get(account=account, sk=lock["sk"]) or {}
                raise ApiError(409, f"{request['name']} is being built now: one build at a time for a document",
                               "wait for that build to end (GET /api/tasks/<id>?wait=20), or cancel it "
                               "(DELETE /api/tasks/<id>)", task=held.get("task"))
        self.table.put(task)
        self.table.put({"account": account, "sk": f"run:{ident}", "kind": kind, "created": now, "grant": grant,
                        "expires": int(deadline) + 1})
        try:
            asked = {key: value for key, value in request.items() if key in ("name", "model", "arguments")}
            self.invoke(getattr(self.functions, function), account, {
                "account": account, "task": ident, "kind": kind, "created": now, "key": word, "request": asked,
                "seconds": grant,
                **self._grant(account, ident, files, int(deadline - now), request.get("account"))})
        except Exception as error:  # noqa: BLE001 -- whatever kept the function from being asked ends the task
            self._ended(task, "failed", was="queued",
                        error={"reason": "not_started", "message": "the task's function could not be asked to run it"})
            if error_code(error) == "ResourceNotFoundException":  # a stack deployed without the CAD functions' image
                raise ApiError(501, f"a {kind} is not offered by this deployment: it has no CAD functions",
                               "nothing to send again: the deployment runs no builds and no reads") from error
            raise ApiError(503, f"the {kind} could not be started ({type(error).__name__})",
                           "send it again in a moment", [("retry-after", "5")]) from error
        return task

    def wait(self, account: str, ident: str, seconds: float) -> dict[str, Any] | None:
        """The account's task once it has ended, or as it is when ``seconds`` have passed (None for none); as it is
        at once where a wait that would hold is past the waits' limits (``holds``)."""
        until = self.clock() + seconds
        pause, first = 0.1, True
        while True:
            found = self.get(account, ident)
            left = until - self.clock()
            if found is None or found["state"] in ENDED or left <= 0:
                return found
            if first and self.holds is not None and not self.holds(account):
                return found
            first = False
            self.sleep(min(pause, left))
            pause = min(pause * 1.5, 0.5)

    def cancel(self, account: str, ident: str) -> dict[str, Any] | None:
        """The account's task canceled where it waits, asked to stop where it runs; its item then (None for none).
        One that has ended is as it was."""
        found = self.get(account, ident)
        if found is None or found["state"] in ENDED:
            return found
        self.store.s3.put_object(Bucket=self.store.bucket, Key=temporary_key(account, ident, CANCEL), Body=b"",
                                 ContentType="application/octet-stream")  # what its function reads, now or later
        if found["state"] == "queued":
            done = self._ended(found, "canceled", was="queued",
                               error={"reason": "canceled", "message": "the task was canceled before it began"})
            if done is not None:
                return done
        asked = self.table.update({"account": account, "sk": f"task:{ident}"}, "SET #cancel = :yes", {
            "#cancel": "cancel", "#state": "state"}, {":yes": True, ":running": "running"}, condition="#state = :running")
        return asked or self.get(account, ident)

    def shown(self, task: dict[str, Any], origin: str) -> dict[str, Any]:
        """A task as the API answers it: its result's files each with a link that reads it for a few minutes, a
        document it committed with its page's link."""
        answer: dict[str, Any] = {"id": task["id"], "kind": task["kind"], "state": task["state"],
                                  "created": task["created"], "started": task.get("started"),
                                  "ended": task.get("ended"),
                                  "timings": json.loads(task["timings"]) if task.get("timings") else None}
        if task.get("cancel") and task["state"] not in ENDED:
            answer["cancel"] = True
        if task.get("error"):
            answer["error"] = json.loads(task["error"])
        result = None
        if task.get("result"):
            result = json.loads(task["result"])
        elif task.get("result_key"):
            # Where the service itself wrote it (``kept_result_key``), named from the task alone.
            kept = kept_result_key(task["account"], task["id"])
            held = self.store.s3.get_object(Bucket=self.store.bucket, Key=kept)
            if int(held.get("ContentLength") or 0) > MAX_RESULT:
                result = {"link": self._link(kept, "result.json")}
            else:
                result = json.loads(held["Body"].read())
        if result is not None:
            # A file's link is signed for the key this task's own account, id and the file's name make, and no
            # other: never for a key a stored result names.
            files = []
            for file in result.get("files") or []:
                try:
                    name = _name(file.get("name") if isinstance(file, dict) else None)
                except ValueError:
                    continue
                files.append({"name": name, "bytes": file.get("bytes"),
                              "url": self._link(temporary_key(task["account"], task["id"], OUT + name), name)})
            if "files" in result:
                result["files"] = files
            if isinstance(result.get("document"), dict):
                result["document"]["link"] = origin + document_page(result["document"]["id"])
            answer["result"] = result
        return answer

    def _link(self, key: str, name: str) -> str:
        kind = _TYPES.get(name.rpartition(".")[2].lower()) or content_type_for_path(name)
        return self.store.s3.generate_presigned_url(
            "get_object", Params={"Bucket": self.store.bucket, "Key": key, "ResponseContentType": kind},
            ExpiresIn=LINK_SECONDS)

    # --- what a request asks ---------------------------------------------------------------------------------------

    def build_request(self, account: str, given: dict[str, Any]) -> tuple[dict[str, Any], list[tuple[str, str]]]:
        """A build's request (``{"name", "code"?, "model"?, "out"?}``), checked, its code kept among the account's
        bytes: ``{"name", "model", "code", "out"?}``, ``code`` its SHA-256; and the file its function places, the
        module. With no code, the module is the bytes its name was last built from. ``out`` names the document the
        build commits where it is not the module's own (``builds``)."""
        unknown = sorted(set(given) - {"name", "code", "model", "out"})
        if unknown:
            raise ValueError(f"a build takes name, code, model and out, not {', '.join(unknown)}")
        name, code, model, out = given.get("name"), given.get("code"), given.get("model"), given.get("out")
        if out is not None:
            try:
                _name(out)
            except ValueError:
                raise ValueError('"out" is the document the build makes, by its name in the account') from None
            if file_kind(out) is None or any(part.startswith(".") for part in out.split("/")):
                raise ValueError(f'"out" names a document the build makes ("parts/plate.xbf"), and {out} is none')
        if not isinstance(name, str) or not name.endswith(".py"):
            raise ValueError('a build names its module, a .py file: "name": "arm.py" (in a folder: "robots/arm.py")')
        _name(name)
        if any(part.startswith(".") for part in name.split("/")):
            raise ValueError(f"{name} names a hidden file or folder: a module's name starts with none")
        if model is not None and (not isinstance(model, str) or not _MODEL.fullmatch(model)):
            raise ValueError('"model" is the function to build, by its name')
        if code is None:
            kept = self.table.get(account=account, sk=_script(name))
            if kept is None or self.store.held(account, kept["code"]) is None:
                raise ValueError(f'{name} has no text in the account to build again: send it, "code"')
            sha = kept["code"]
        elif not isinstance(code, str) or not code.strip() or len(code) > MAX_CODE:
            raise ValueError(f'a build sends its module\'s text: "code", {MAX_CODE} characters at most')
        else:
            sha = self.store.put_blob(account, code.encode("utf-8"))
            self.table.put({"account": account, "sk": _script(name), "name": name, "code": sha, "at": self.clock()})
        return {"name": name, "model": model, "code": sha, **({"out": out} if out is not None else {})}, [(name, sha)]

    def read_request(self, account: str, kind: str, arguments: dict[str, Any], record: dict[str, Any],
                     dst: Any = None) -> tuple[dict[str, Any], list[tuple[str, str]]]:
        """A verb's request on the document ``record`` (one the account reads: its own, or a share), its
        ``arguments`` (the tool's, but its source) checked against the command's own catalogue: ``{"kind",
        "document", "account", "version", "arguments", "dst"}``, the document as it is now and whose it is; and the
        files its function places, the document's, its own first."""
        from . import verbs  # the catalogue, read off the command's parsers: only a verb's task needs it

        if len(json.dumps(arguments).encode("utf-8")) > MAX_ARGUMENTS:
            raise ValueError(f"a task's arguments are {MAX_ARGUMENTS} bytes of JSON at most")
        try:
            verbs.words(kind, arguments, record["files"][0]["name"])
        except verbs.Refused as refused:
            raise ValueError(str(refused)) from None
        if dst is not None:
            if kind != "export":
                raise ValueError(f"cad {kind} writes no document: only an export takes dst, a name in the account")
            if not isinstance(dst, str) or file_kind(dst) != verbs.kind_of(arguments["format"]):
                raise ValueError(f'"dst" is the exported document\'s name in the account, a {arguments["format"]} '
                                 f"file's (exports/part.{arguments['format']})")
            documents.checked_commit({"name": dst, "kind": file_kind(dst),
                                      "files": [{"name": dst.rsplit("/", 1)[-1], "sha256": "0" * 64}]})
        files = record["files"]
        size = sum(int(each.get("size") or 0) for each in files)
        if len(files) > MAX_PLACED or size > MAX_PLACED_BYTES:
            raise ValueError(f"{files[0]['name']} is {len(files)} files of {size} bytes: a task reads a document of "
                             f"{MAX_PLACED} files and {MAX_PLACED_BYTES} bytes at most")
        return ({"kind": kind, "document": record["id"], "account": record["account"], "version": record["version"],
                 "arguments": arguments, "dst": dst}, [(each["name"], each["version"]) for each in files])

    def picture(self, account: str, ident: str, name: str, most: int) -> bytes | None:
        """The bytes of the file ``name`` the account's task left, where they are ``most`` bytes at most."""
        key = temporary_key(account, ident, OUT + name)
        found = self._head(key)
        if found is None or int(found.get("ContentLength") or 0) > most:
            return None
        return self.store.s3.get_object(Bucket=self.store.bucket, Key=key)["Body"].read()


# --- the routes --------------------------------------------------------------------------------------------------


def of(app: Any) -> Tasks:
    """The app's tasks (``app.tasks``); 501 where the deployment has no CAD functions."""
    held = getattr(app, "tasks", None)
    if held is None:
        raise ApiError(501, "tasks are not offered by this deployment: it has no CAD functions",
                       "nothing to send again: the deployment runs no builds and no reads")
    return held


def of_environment(store: Store, environ: Any = os.environ) -> Tasks | None:
    """The task mechanism over the stack's tasks table and CAD functions, as the environment names them
    (``TASKS_TABLE``, ``BUILD_FUNCTION``, ``READ_FUNCTION``); None where the stack has no CAD functions."""
    if not (environ.get("TASKS_TABLE") and environ.get("BUILD_FUNCTION") and environ.get("READ_FUNCTION")):
        return None
    return Tasks(store, environ["TASKS_TABLE"], Functions(environ["BUILD_FUNCTION"], environ["READ_FUNCTION"]),
                 _invoker(environ))


def _invoker(environ: Any = os.environ) -> Callable[[str, str, dict[str, Any]], None]:
    """Asks a CAD function to run, as its tenant, without waiting (Lambda's asynchronous invocation)."""
    import boto3
    from botocore.config import Config

    client = boto3.client("lambda", region_name=environ.get("AWS_REGION"),
                          config=Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 2}))

    def invoke(function: str, account: str, payload: dict[str, Any]) -> None:
        client.invoke(FunctionName=function, InvocationType="Event", TenantId=account,
                      Payload=json.dumps(payload).encode("utf-8"))

    return invoke


_FINISHER: Tasks | None = None


def _refuse_invoke(function: str, account: str, payload: dict[str, Any]) -> None:
    raise RuntimeError("no CAD function is named here: nothing is started")


def settled(tasks: Tasks, event: dict[str, Any]) -> dict[str, Any]:
    """One invocation's end, as Lambda sends it (a destination's record: what the invocation was sent, and how it
    ended): the task it names settled. The record is believed only as far as it carries the task's own word
    (``key``), which the API made for that invocation: another task's cannot be named with it."""
    sent = event.get("requestPayload") if isinstance(event.get("requestPayload"), dict) else {}
    account, ident, word = sent.get("account"), sent.get("task"), sent.get("key")
    if not (isinstance(account, str) and isinstance(ident, str) and is_id(ident) and isinstance(word, str)):
        return {"settled": False, "why": "the record names no task"}
    task = tasks.table.get(account=account, sk=f"task:{ident}")
    if task is None or not hmac.compare_digest(str(task.get("key")),
                                               hashlib.sha256(word.encode("utf-8")).hexdigest()):
        return {"settled": False, "why": "the record is not this task's"}
    said = event.get("responsePayload") if isinstance(event.get("responsePayload"), dict) else {}
    condition = (event.get("requestContext") or {}).get("condition")
    # An invocation that ended by itself and left no answer was not the one that ran the task (one delivered
    # twice): only one that failed, or was never delivered, says the task is lost.
    how = None if condition == "Success" else str(said.get("errorType") or condition or "failed")[:100]
    task = tasks.settle(account, ident, task, lost=how, over=how is not None or said.get("ran") is True) or task
    return {"settled": True, "state": task["state"]}


def finished(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The ``finish`` function's entry (``settled``), over the stack's bucket and tables as its environment names
    them."""
    global _FINISHER
    if _FINISHER is None:
        import boto3
        from botocore.config import Config

        environ = os.environ
        region = environ.get("AWS_REGION")
        s3 = boto3.client("s3", region_name=region,
                          config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
        store = Store(s3, boto3.client("dynamodb", region_name=region), environ["BUCKET"],
                      tables_of_environment(environ))
        _FINISHER = of_environment(store, environ) or Tasks(store, environ["TASKS_TABLE"], Functions("", ""),
                                                            _refuse_invoke)
        if _FINISHER.invoke is not _refuse_invoke:
            from . import pieces  # a build's document settled here has what its page draws started, as any commit's

            store.committed = lambda record: pieces.committed(_FINISHER, record)
    answered = settled(_FINISHER, event)
    print(json.dumps(answered), flush=True)
    return answered


def _wait(request: Any) -> float:
    text = request.query.get("wait")
    if text in (None, ""):
        return 0.0
    try:
        seconds = float(text)
    except ValueError:
        seconds = -1.0
    if not 0 <= seconds <= MAX_WAIT:
        raise ValueError(f"wait is a number of seconds, 0 to {MAX_WAIT}")
    return seconds


def _body(request: Any) -> dict[str, Any] | None:
    """The request's body where it is a JSON object, else None."""
    try:
        body = json.loads(request.body().decode("utf-8"))
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def answer(app: Any, request: Any, response: Any, rest: list[str]) -> None:
    """``/api/tasks`` and ``/api/tasks/<id>`` (the module): the route table's one line for them."""
    tasks = of(app)
    if not rest:
        return app._methods(request, {"POST": lambda: _post(app, tasks, request, response)})
    if len(rest) == 1:
        return app._methods(request, {"GET": lambda: _get(app, tasks, request, response, rest[0]),
                                      "DELETE": lambda: _delete(app, tasks, request, response, rest[0])})
    raise ApiError(404, f"no route {request.path}", _HINT)


def _post(app: Any, tasks: Tasks, request: Any, response: Any) -> None:
    body = _body(request)
    kind = body.get("kind") if body is not None else None
    writes = kind == BUILD or (body is not None and body.get("dst") is not None)
    scope = "cad:build" if writes else "cad:read"
    asker = app._asker(request, scope)
    if body is None or kind not in KINDS:
        raise ValueError('a task is {"kind": ' + " | ".join(f'"{each}"' for each in KINDS) + ", ...its input}")
    seconds = _wait(request)
    given = {key: value for key, value in body.items() if key != "kind"}
    if kind == BUILD:
        asked, files = tasks.build_request(asker.account, given)
    else:
        source, dst = given.pop("source", None), given.pop("dst", None)
        if not isinstance(source, str) or not source.strip():
            raise ValueError(f'cad {kind} reads a document: "source", its id, its link (https://<host>/p/<id>) or '
                             "its name in the account (parts/bracket.xbf)")
        record = documents.named(app, asker.account, source.strip(), origin_of(request))
        if record is None:
            raise ApiError(404, f"no document {source} is here",
                           "name a document of the account by its id, its link or its name in the account, or a "
                           "share by its link")
        asked, files = tasks.read_request(asker.account, kind, given, record, dst)
    task = tasks.start(asker.account, kind, asked, scope, files)
    if seconds:
        ended = tasks.wait(asker.account, task["id"], seconds)
        if ended is not None and ended["state"] in ENDED:
            return send_json(response, 200, tasks.shown(ended, origin_of(request)))
        task = ended or task
    send_json(response, 202, {"id": task["id"], "state": task["state"]})


def _owned(tasks: Tasks, account: str, ident: str) -> dict[str, Any]:
    found = tasks.get(account, ident) if is_id(ident) else None
    if found is None:
        raise ApiError(404, f"no task {ident} is here", "a task is read by the account that started it, for a day")
    return found


def _get(app: Any, tasks: Tasks, request: Any, response: Any, ident: str) -> None:
    asker = app._asker(request, "cad:read")
    seconds = _wait(request)
    task = _owned(tasks, asker.account, ident)
    if seconds and task["state"] not in ENDED:
        task = tasks.wait(asker.account, ident, seconds) or task
    send_json(response, 200, tasks.shown(task, origin_of(request)))


def _delete(app: Any, tasks: Tasks, request: Any, response: Any, ident: str) -> None:
    asker = app._asker(request, "cad:read")
    task = _owned(tasks, asker.account, ident)
    if task["scope"] != "cad:read":
        app._asker(request, task["scope"])  # what started it stops it
    if task["state"] in ENDED:
        raise ApiError(409, f"task {ident} has ended ({task['state']})", "GET /api/tasks/<id> reads how it ended")
    task = tasks.cancel(asker.account, ident) or task
    send_json(response, 202, {"id": task["id"], "state": task["state"],
                              **({"cancel": True} if task["state"] not in ENDED else {})})
