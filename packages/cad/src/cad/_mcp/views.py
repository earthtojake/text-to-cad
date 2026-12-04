"""The views one MCP session serves, and the agent's requests waiting for each one.

A tab host starts one shim and MCP session per thread, so the registry holds that
thread's views: its tab, the tabs the agent opened, a file view. A view is live
while it keeps syncing; one that has not synced for :data:`LIVE_SECONDS` is
forgotten.

Nothing here reaches into a view. A view syncs about once a second (``cad_sync``):
it reports what it shows -- its model, and when a person touched it, which makes it
the view a show goes to -- and :meth:`ViewRegistry.poll` hands it the requests the
server queued for it since (show this model). A poll never waits: a host relays
every call its views make through a few slots they all share (Codex holds a call
until one frees), so a request held open is a slot taken from every view's model
loads.
"""

from __future__ import annotations

import itertools
import threading
import time
from dataclasses import dataclass, field
from typing import Any

# How often a view polls (the page's own pace, written here once for its docs and tests).
POLL_SECONDS = 1.0
# A view that has not polled for this long is gone. A browser wakes a page hidden for minutes about
# once a minute, so a tab in the background still polls well inside it.
LIVE_SECONDS = 75.0


@dataclass
class View:
    id: str
    surface: str
    thread_id: str | None
    model: str | None = None
    seen: float = 0.0
    focused: float = 0.0
    requests: list[dict[str, Any]] = field(default_factory=list)


class ViewRegistry:
    def __init__(self, *, clock=time.monotonic) -> None:
        self._clock = clock
        self._views: dict[str, View] = {}
        self._lock = threading.Lock()
        self._seq = itertools.count(1)

    # -- views -----------------------------------------------------------------

    def __contains__(self, view_id: object) -> bool:
        with self._lock:
            return view_id in self._views

    def view(self, view_id: str) -> View | None:
        with self._lock:
            return self._views.get(view_id)

    def register(self, view_id: str, *, surface: str, thread_id: str | None, model: str | None) -> View:
        with self._lock:
            view = self._views.get(view_id)
            if view is None:
                view = View(id=view_id, surface=surface, thread_id=thread_id)
                self._views[view_id] = view
                # New, it is the one the person just opened; after that, focus is what the view reports.
                view.focused = self._clock()
            view.model = model if model is not None else view.model
            view.seen = self._clock()
            return view

    def report(self, view_id: str, *, model: str | None) -> None:
        """A person just touched the view, which shows ``model``: it is the one a show goes to."""
        with self._lock:
            view = self._views.get(view_id)
            if view is None:
                return
            view.model = model
            view.seen = view.focused = self._clock()

    def live(self, thread_id: str | None = None) -> list[View]:
        """Live views, most recently focused first."""
        with self._lock:
            self._expire()
            views = [view for view in self._views.values() if thread_id is None or view.thread_id in (None, thread_id)]
            return sorted(views, key=lambda view: view.focused, reverse=True)

    def _expire(self) -> None:
        cutoff = self._clock() - LIVE_SECONDS
        for view_id in [view_id for view_id, view in self._views.items() if view.seen < cutoff]:
            del self._views[view_id]

    # -- requests --------------------------------------------------------------

    def post(self, view_ids: list[str], request: dict[str, Any]) -> int:
        """Queue ``request`` for each live view in ``view_ids``; return how many took it."""
        delivered = 0
        with self._lock:
            for view_id in view_ids:
                view = self._views.get(view_id)
                if view is not None:
                    view.requests.append({"seq": next(self._seq), **request})
                    delivered += 1
        return delivered

    def poll(self, view_id: str) -> list[dict[str, Any]]:
        """Hand over the requests waiting for ``view_id``, at once: a poll never waits (see above). A
        view forgotten while its sync was in flight (it closed) has none."""
        with self._lock:
            view = self._views.get(view_id)
            if view is None:
                return []
            view.seen = self._clock()
            requests, view.requests = view.requests, []
            return requests
