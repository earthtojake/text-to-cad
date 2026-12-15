"""A thread the engine's one router shares across everything it serves, started with nothing of who started it.

The router serves the browser page and every MCP session's views, each session's requests as its own caller
(``http_app.Caller``, a context variable). A thread that outlives the request that happens to start it -- the
watcher's, an engine read every request for a file joins, the export jobs' cleanup -- must not run as that
caller: where Python hands a new thread its starter's context (``-X thread_inherit_context=1``, the default of a
free-threaded build), it would count and answer as that session for as long as it runs. So such a thread runs in
an empty context.
"""
from __future__ import annotations

import contextvars
import threading
from typing import Any, Callable

__all__ = ["start_shared"]


def start_shared(target: Callable[..., Any], *, name: str, args: tuple = ()) -> threading.Thread:
    """Start ``target(*args)`` on a daemon thread named ``name``, in an empty context: no caller's."""
    thread = threading.Thread(target=contextvars.Context().run, args=(target, *args), name=name, daemon=True)
    thread.start()
    return thread
