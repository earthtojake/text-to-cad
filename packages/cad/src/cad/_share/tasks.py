"""CAD work run on the remote: its tasks (``/api/tasks``), as a command of this computer asks for one and waits.

A path is on this computer and a document's link is on the remote, so a build asked for there (``cad build
--remote``) and a verb on a link (``cad inspect``, ``cad snapshot``, ``cad export``, ``cad dfm``) run there, as a
task of the signed-in account:

- **started** (``Tasks.start``): ``POST /api/tasks`` with what it is -- a build, ``{"kind": "build", "name",
  "code", "model"}``, or a verb on a document, ``{"kind", "source", ...the verb's arguments}`` -- answers its id and
  its state at once (``?wait=0``: the remote would hold the answer for the task's end, and a task whose id this
  process does not hold yet is one an interrupt cannot cancel);
- **waited for** (``Tasks.ended``): ``GET /api/tasks/<id>?wait=<MAX_WAIT>``, again until it has ended (``done``,
  ``failed``, ``canceled``); the remote holds each read until then or until the wait is out, so nothing here sleeps
  but where an answer came back sooner than that (``PAUSE``);
- **canceled** (``Tasks.cancel``): ``DELETE /api/tasks/<id>``. An interrupt while one is waited for cancels it
  (``Tasks.run``: ``Canceled``, which says what the remote answered), and so does the end of a process that waits for
  one where something else ends it (``abandon``: an agent app's tool call stopped);
- **its files** (``fetch``): a task's result names each file it wrote by a link that reads it for a few minutes, at
  another origin than the remote's: read with no credential of the account's, the link being the credential there.

A request is the signed-in account's (``cad._account.client.request``) and carries the header the API asks of a
change (``sharing.GUARD``). The remote's refusal is ``Refused``, with all it said (``found``: the tasks running at
a 429, the build in the way at a 409) and how long it asks to wait (``after``). A start refused is never waited out
here, since a task refused for the account's limit is refused until another of its tasks ends; a read of a task
that runs, refused for asking too often (429), is asked again after the wait it names (``LONGEST_PAUSE`` at most):
the task is there still. No answer is ``sharing.Unreachable``.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cad._share import sharing

__all__ = ["ANSWER_BYTES", "Canceled", "ENDED", "LONGEST_PAUSE", "MAX_WAIT", "PAUSE", "Refused", "Tasks", "abandon",
           "fetch", "result"]

#: The longest a request asks the remote to hold its answer for a task's end, in seconds: the API's own most.
MAX_WAIT = 20
#: The states a task ends in.
ENDED = ("done", "failed", "canceled")
#: How long a request that waits may take past its wait before the remote counts as not answering.
SLACK = 30.0
#: The least time between two reads of a task that has not ended, where the remote answered sooner than asked.
PAUSE = 1.0
#: The longest a read refused for asking too often waits before it asks again.
LONGEST_PAUSE = 60.0
#: The most of a task's answer that is read: its result is at most a few megabytes, a larger one a link.
ANSWER_BYTES = 8 * 1024 * 1024
#: How long a cancel may take where the process is ending (``abandon``).
ABANDON_SECONDS = 5.0


class Refused(sharing.Refused):
    """The remote's refusal of a task's request: ``sharing.Refused`` with everything it answered (``found``) and
    the seconds its ``Retry-After`` names (``after``, None for none)."""

    def __init__(self, status: int, found: dict[str, Any] | None, what: str, after: float | None = None) -> None:
        said = sharing._refused(status, found, what)  # noqa: SLF001 - the one reading of a refusal's body
        super().__init__(said.status, said.error, said.hint, what=what, code=said.code)
        self.found = found or {}
        self.after = after


class Canceled(Exception):
    """A task this process waited for, interrupted: ``task`` as the remote answered the cancel (its ``state``
    ``canceled`` where it had not begun, else what it was with ``cancel`` set: asked to stop), or as it ended where
    it had ended before the cancel reached it (``ended``); ``unasked`` where the remote could not be told."""

    def __init__(self, task: dict[str, Any], *, ended: bool = False, unasked: str | None = None) -> None:
        super().__init__(f"task {task.get('id')} canceled")
        self.task, self.ended, self.unasked = task, ended, unasked


# The tasks this process waits for, each with what cancels it: what ``abandon`` ends.
_WAITING: list[tuple["Tasks", str]] = []
_LOCK = threading.Lock()


def abandon() -> None:
    """Every task this process waits for canceled, each in ``ABANDON_SECONDS`` at most and with no word said: what a
    process does as something else ends it, so that the remote does not go on with work nobody reads."""
    with _LOCK:
        waiting = list(_WAITING)
        _WAITING.clear()
    for tasks, ident in waiting:
        try:
            tasks.cancel(ident, timeout=ABANDON_SECONDS)
        except Exception:  # noqa: BLE001 - the process is ending: nothing is said, and nothing more is tried
            pass


class Tasks:
    """The tasks of the signed-in account on the remote at ``origin`` (the module)."""

    def __init__(self, origin: str, *, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.origin, self.sleep, self.clock = origin, sleep, clock

    def _ask(self, method: str, path: str, what: str, *, body: Any = None, timeout: float) -> tuple[int, dict[str, Any]]:
        from cad._account import client

        headers = {sharing.GUARD: "1"} if method not in ("GET", "HEAD") else None
        try:
            answer = client.request(method, path, origin=self.origin, body=body, headers=headers, under="/api",
                                    timeout=timeout, waits=0, most=ANSWER_BYTES)
        except client.Unreachable as error:
            raise sharing.Unreachable(str(error)) from None
        if answer.status >= 400:
            after = answer.headers.get("Retry-After") if answer.headers is not None else None
            raise Refused(answer.status, answer.body, what,
                          sharing._seconds(after) if after else None)  # noqa: SLF001 - a Retry-After's one reading
        return answer.status, answer.body or {}

    def start(self, body: dict[str, Any], *, wait: int = 0) -> dict[str, Any]:
        """A task started: ``{"id", "state"}`` at once, or, asked to ``wait`` seconds for its end, the task whole
        where it ended in them."""
        _status, task = self._ask("POST", f"/tasks?wait={wait}", f"the {body.get('kind')}", body=body,
                                  timeout=wait + SLACK)
        if not isinstance(task.get("id"), str) or not isinstance(task.get("state"), str):
            raise Refused(502, {"error": "the remote answered no task"}, f"the {body.get('kind')}")
        return task

    def read(self, ident: str, *, wait: int = MAX_WAIT) -> dict[str, Any]:
        """The task as it is once it has ended, or when ``wait`` seconds have passed."""
        _status, task = self._ask("GET", f"/tasks/{ident}?wait={wait}", "the task", timeout=wait + SLACK)
        if not isinstance(task.get("state"), str):
            raise Refused(502, {"error": "the remote answered no task"}, "the task")
        return task

    def cancel(self, ident: str, *, timeout: float = SLACK) -> dict[str, Any]:
        """The task canceled where it waited, asked to stop where it runs: what the remote answers (``{"id",
        "state"}``, with ``cancel`` where it runs on until its function reads the word). ``Refused`` with 409 for
        one that has ended."""
        _status, task = self._ask("DELETE", f"/tasks/{ident}", "the cancel", timeout=timeout)
        return task

    def ended(self, task: dict[str, Any], waiting: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        """``task`` once it has ended, read again until then; ``waiting`` told each state it is found in
        meanwhile."""
        while task.get("state") not in ENDED:
            if waiting is not None:
                waiting(task)
            asked = self.clock()
            try:
                task = self.read(task["id"])
            except Refused as refusal:
                if refusal.status != 429:
                    raise
                self.sleep(min(refusal.after or PAUSE, LONGEST_PAUSE))  # asked too often: the task is there still
                continue
            short = PAUSE - (self.clock() - asked)
            if task.get("state") not in ENDED and short > 0:
                self.sleep(short)  # an answer sooner than the wait asked: never a loop that only asks
        return task

    def run(self, body: dict[str, Any], waiting: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        """A task started and waited for: as it ended. An interrupt meanwhile cancels it and raises ``Canceled``;
        one before the remote answered its start has no task to name, and is the interrupt it was."""
        task = self.start(body)
        if task.get("state") in ENDED:
            return task
        held = (self, task["id"])
        with _LOCK:
            _WAITING.append(held)
        try:
            return self.ended(task, waiting)
        except KeyboardInterrupt:
            raise self._interrupted(task) from None
        finally:
            with _LOCK:
                if held in _WAITING:
                    _WAITING.remove(held)

    def _interrupted(self, task: dict[str, Any]) -> Canceled:
        try:
            return Canceled({**task, **self.cancel(task["id"])})
        except Refused as refusal:
            if refusal.status != 409:
                return Canceled(task, unasked=f"{refusal.error} (HTTP {refusal.status})")
            try:
                return Canceled(self.read(task["id"], wait=0), ended=True)  # it ended first: how it ended
            except (Refused, sharing.Unreachable, KeyboardInterrupt) as error:
                return Canceled(task, unasked=str(error) or "interrupted")
        except (sharing.Unreachable, KeyboardInterrupt) as error:
            return Canceled(task, unasked=str(error) or "interrupted")
        except Exception as error:  # noqa: BLE001 - no sign-in left, a request refused before it was sent
            return Canceled(task, unasked=str(error))


def _read(url: str, most: int) -> bytes:
    """What a link reads, ``most`` bytes at most, asked with no credential: the link is the credential, and it names
    another origin than the account's."""
    import http.client
    import urllib.error
    import urllib.request

    from cad._account import client

    host = sharing._host(url)  # noqa: SLF001 - a link's host, as every refusal names one
    request = urllib.request.Request(url, method="GET", headers={"User-Agent": "cad"})
    try:
        with client.opened(request, sharing.TIMEOUT_SECONDS) as answer:
            data = answer.read(most + 1)
    except urllib.error.HTTPError as refusal:
        with refusal:
            raise sharing._stored(refusal.code, refusal.read(sharing.ANSWER_BYTES)) from None  # noqa: SLF001
    except TimeoutError:
        raise sharing.Unreachable(f"{host} did not answer within {sharing.TIMEOUT_SECONDS:.0f} seconds") from None
    except urllib.error.URLError as error:
        raise sharing.Unreachable(f"{host} could not be reached ({error.reason})") from None
    except (OSError, http.client.HTTPException) as error:
        raise sharing.Unreachable(f"{host} could not be reached ({type(error).__name__}: {error})") from None
    if len(data) > most:
        raise sharing.Damaged(f"{host} answered more than the {most} bytes the task names")
    return data


def result(task: dict[str, Any]) -> dict[str, Any]:
    """A done task's result: as the task carries it, or, of one too large for an answer, read from the link the
    remote gives in its place."""
    found = task.get("result")
    if isinstance(found, dict) and set(found) == {"link"} and isinstance(found["link"], str):
        try:
            found = json.loads(_read(found["link"], 64 * 1024 * 1024).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise sharing.Damaged("the task's result did not arrive as JSON") from None
    return found if isinstance(found, dict) else {}


def fetch(file: dict[str, Any], target: Path) -> Path:
    """One file of a task's result (``{"name", "bytes", "url"}``) written at ``target``, in place of what is there:
    the bytes its link reads, of the size the result names (``sharing.Damaged`` for any other), written beside the
    target first, so a failure leaves what was there. ``OSError`` where this computer refuses the write."""
    url, size = file.get("url"), file.get("bytes")
    if not isinstance(url, str) or type(size) is not int:
        raise sharing.Damaged(f"the task names no link for {file.get('name')}")
    data = _read(url, size)
    if len(data) != size:
        raise sharing.Damaged(f"{file.get('name')} arrived as {len(data)} bytes; the task says {size}")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    from cad._internal.atomic_replace import replace_atomic

    staged = target.with_name(f".{target.name}.{os.getpid()}.part")
    try:
        staged.write_bytes(data)
        replace_atomic(staged, target)
    finally:
        staged.unlink(missing_ok=True)
    return target
