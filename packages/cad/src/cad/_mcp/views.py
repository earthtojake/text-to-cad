"""The views one MCP session serves, and the agent's requests waiting for each one.

A tab host starts one shim and MCP session per thread, so the registry holds that
thread's views: its tab, the tabs the agent opened, a file view. A view is live
while it keeps syncing; one that has not synced for :data:`LIVE_SECONDS` is
forgotten. A view no one can see (its tab in the background, its frame scrolled out
of sight) stops syncing until it is seen again, and says so on its last sync
(``seen: false``): it stays live for :data:`HIDDEN_SECONDS`, its requests kept for
when it is seen again and syncs at once.

Nothing here reaches into a view. A view syncs about once a second, the pace each
answer sets (``nextSyncMs``, :data:`POLL_SECONDS`): it reports what it shows -- its
model, and when a person touched it, which makes it the view a show goes to of those
in sight (one no one sees takes a show only where none is in sight) -- and
:meth:`ViewRegistry.poll` hands it the requests the server queued for it since (show
this model). A poll never waits: a host relays every call its views make through a
few slots they all share (Codex holds a call until one frees), so a request held
open is a slot taken from every view's model loads.
"""

from __future__ import annotations

import itertools
import threading
import time
from dataclasses import dataclass, field
from typing import Any

# How often a view polls: each answer tells it (``cad_sync``'s ``nextSyncMs``), and the page keeps to it.
POLL_SECONDS = 1.0
# A view that has not polled for this long is gone: a view in sight polls each POLL_SECONDS.
LIVE_SECONDS = 75.0
# A view that said no one sees it (``seen: false``) polls again only when it is seen: it is gone after this long,
# a frame closed unseen with it. The cost: a frame closed while unseen stays a show's target this long where no view
# in sight exists, which is why a show takes a view in sight first (``server._target``) and says when its view is not.
HIDDEN_SECONDS = 30 * 60.0


@dataclass
class View:
    id: str
    surface: str
    thread_id: str | None
    model: str | None = None
    seen: float = 0.0
    focused: float = 0.0
    # Whether it said, on its last poll, that no one sees it: it polls again only once someone does.
    hidden: bool = False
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

    def register(self, view_id: str, *, surface: str, thread_id: str | None, model: str | None,
                 hidden: bool = False) -> View:
        with self._lock:
            view = self._views.get(view_id)
            if view is None:
                view = View(id=view_id, surface=surface, thread_id=thread_id)
                self._views[view_id] = view
                # New, it is the one the person just opened; after that, focus is what the view reports.
                view.focused = self._clock()
            view.model = model if model is not None else view.model
            view.seen = self._clock()
            view.hidden = hidden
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
        now = self._clock()
        for view_id in [view_id for view_id, view in self._views.items()
                        if view.seen < now - (HIDDEN_SECONDS if view.hidden else LIVE_SECONDS)]:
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
