"""Sidebar views shared by every process that serves the CAD app, in one file.

The CAD app's sidebar page runs in one thread of the host and syncs through one MCP session; an agent in any other
thread, in any process, names it to show a model in it. So the sidebar's views are not a session's: they are the file
``sidebar.json`` of the engine's folder (``location``), read and changed under a lock of its own beside it, so two
processes serving the same app see the same views. A view is live while it keeps syncing: one not synced for
``views.LIVE_SECONDS`` is forgotten when the file is next listed, and what is queued for it with it.

::

    {"schema": 1, "seq": 7,
     "views": {"<view id>": {"owner": "<session>", "model": "/abs/arm.xbf", "seen": 1764000100.5,
                             "focused": 1764000100.5, "requests": [{"seq": 7, "type": "show", ...}]}},
     "replies": {}}

Times are wall time: another process compares them. A request is queued on a view by ``post`` and handed over, once,
by ``take`` on the view's next sync (a sync never waits for one). ``replies`` is an earlier release's: one serving the app
beside this one waits there for a capture's answer. This release asks for none, keeps the key, without which that
release reads no views, and lets each reply go once it is as old as a view gone. What a release does not know stays in the
file as it was read. A file that does not read is no views, and is replaced.

``Views`` is the file; ``SidebarViews`` is one MCP session's use of it: the views that session's page published are
its own, and its ``live`` lists the others'. With no file (``Views()``) the views are this process's alone, as they are
where the file cannot be written.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from cad._internal.atomic_replace import write_bytes_atomic
from cad._state.file_lock import exclusive
from .views import LIVE_SECONDS

LOG = logging.getLogger(__name__)

SCHEMA = 1
FILE = "sidebar.json"


def location() -> Path:
    """Where the sidebar's views are kept: ``mcp/sidebar.json`` in the engine's folder (``places.engine_dir``), the
    folder every process of this user's finds and a sandboxed one can write. Nothing here is kept past the views'
    own lifetime, so nothing of it is the state folder's."""
    from cad._state.places import engine_dir

    return engine_dir() / "mcp" / FILE


@dataclass
class SidebarView:
    id: str
    model: str | None
    touched: float = 0.0


def _empty() -> dict[str, Any]:
    return {"schema": SCHEMA, "seq": 0, "views": {}, "replies": {}}


class Views:
    """The sidebar's views in the file ``path`` (``location()``), or in this process alone with none."""

    def __init__(self, path: Path | str | None = None, *, clock: Callable[[], float] = time.time) -> None:
        self.path = Path(path) if path is not None else None
        self.clock = clock
        self._memory = _empty()
        self._turn = threading.RLock()

    # -- the file ----------------------------------------------------------------

    def _read(self) -> dict[str, Any]:
        """The views as they are now. A change lands whole, so a read takes no lock."""
        if self.path is None:
            with self._turn:
                return json.loads(json.dumps(self._memory))
        try:
            data = json.loads(self.path.read_bytes())
        except (OSError, ValueError):
            return _empty()
        if not isinstance(data, dict) or data.get("schema") != SCHEMA \
                or not isinstance(data.get("views"), dict) or not isinstance(data.get("replies"), dict):
            return _empty()
        data.setdefault("seq", 0)
        return data

    def _change(self, fn: Callable[[dict[str, Any]], Any]) -> Any:
        """``fn(the views)`` changes them in place, under the file's lock, the file read again under it; written
        when it differs. What ``fn`` answers."""
        if self.path is not None:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self._turn, exclusive(self.path.with_name(f"{self.path.stem}.lock")):
                    return self._written(fn)
            except OSError:
                LOG.warning("the sidebar's views cannot be kept in %s: kept in this process alone", self.path,
                            exc_info=True)
                self.path = None
        with self._turn:
            return self._written(fn)

    def _written(self, fn: Callable[[dict[str, Any]], Any]) -> Any:
        before = self._read()
        data = json.loads(json.dumps(before))
        answer = fn(data)
        if data != before:
            if self.path is None:
                self._memory = data
            else:
                write_bytes_atomic(self.path, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"))
        return answer

    def _expire(self, data: dict[str, Any], now: float) -> None:
        cutoff = now - LIVE_SECONDS
        for view_id in [view_id for view_id, view in data["views"].items() if view.get("seen", 0) < cutoff]:
            del data["views"][view_id]
        for request_id in [request_id for request_id, slot in data["replies"].items()
                           if not isinstance(slot, dict) or slot.get("at", 0) < cutoff]:
            del data["replies"][request_id]

    # -- views -------------------------------------------------------------------

    def publish(self, session: str, view_id: str, *, model: str | None, touched: bool) -> None:
        """What ``session``'s page says it shows: the view made where it is new (the one a person just opened, so
        the most recently focused), its model, and focused where a person touched it."""
        now = self.clock()

        def put(data: dict[str, Any]) -> None:
            self._expire(data, now)
            view = data["views"].get(view_id)
            if view is None:
                view = data["views"][view_id] = {"model": None, "focused": now, "requests": []}
            view["owner"] = session
            view["model"] = model
            view["seen"] = now
            if touched:
                view["focused"] = now

        self._change(put)

    def take(self, view_id: str) -> list[dict[str, Any]]:
        """The requests waiting for ``view_id``, at once: a view's sync never waits for one. A view forgotten while
        its sync was in flight has none."""
        now = self.clock()

        def hand(data: dict[str, Any]) -> list[dict[str, Any]]:
            view = data["views"].get(view_id)
            if view is None:
                return []
            view["seen"] = now
            requests, view["requests"] = view.get("requests") or [], []
            return requests

        return self._change(hand)

    def live(self, session: str) -> list[SidebarView]:
        """The live views other than ``session``'s own, most recently focused first."""
        now = self.clock()
        data = self._read()
        if any(view.get("seen", 0) < now - LIVE_SECONDS for view in data["views"].values()):
            data = self._change(lambda found: (self._expire(found, now), found)[1])
        views = [(view.get("focused", 0.0), ident, view) for ident, view in data["views"].items()
                 if view.get("owner") != session]
        return [SidebarView(ident, view.get("model"), focused)
                for focused, ident, view in sorted(views, key=lambda row: row[0], reverse=True)]

    def forget(self, view_id: str) -> None:
        self._change(lambda data: data["views"].pop(view_id, None))

    def forget_all(self, session: str) -> None:
        """Every view ``session``'s page published."""
        def drop(data: dict[str, Any]) -> None:
            for view_id in [view_id for view_id, view in data["views"].items() if view.get("owner") == session]:
                del data["views"][view_id]

        self._change(drop)

    # -- requests ----------------------------------------------------------------

    def _queue(self, data: dict[str, Any], view_id: str, request: dict[str, Any]) -> bool:
        view = data["views"].get(view_id)
        if view is None:
            return False
        data["seq"] = int(data.get("seq") or 0) + 1
        view.setdefault("requests", []).append({"seq": data["seq"], **request})
        return True

    def post(self, view_id: str, request: dict[str, Any]) -> bool:
        """``request`` queued for ``view_id``; whether the view is live to take it."""
        return self._change(lambda data: self._queue(data, view_id, request))


class SidebarViews:
    """One MCP session's use of the sidebar's views (``Views``). The views its page publishes are its own; the
    session's agent shows models in the others'."""

    def __init__(self, views: Views | None = None) -> None:
        self.views = views if views is not None else Views()
        self.session = uuid.uuid4().hex

    def publish(self, view_id, *, model, touched):
        self.views.publish(self.session, view_id, model=model, touched=touched)

    def take(self, view_id):
        return self.views.take(view_id)

    def forget(self, view_id):
        self.views.forget(view_id)

    def close(self):
        self.views.forget_all(self.session)

    def live(self):
        return self.views.live(self.session)

    def post(self, view_id, request):
        self.views.post(view_id, request)
