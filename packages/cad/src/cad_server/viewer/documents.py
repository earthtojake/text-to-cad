"""Asynchronous document acquisition in the engine's HTTP application; no relay."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from cad.engine.addresses import document_id
from cad.engine.ids import canonical, is_id

from cad.registry import DOCUMENT_TYPES

from .backend import absolute_path
from .scanner import node_basename

# The files the engine reads into its own documents: every type viewed as one (``cad.registry``).
ENGINE_DOCUMENTS = tuple(extension for entry in DOCUMENT_TYPES.values() if entry.view == "document"
                         for extension in entry.extensions)
# A STEP's: the engine converts it into an .xbf's bytes, which its page reads (``serve.Server.convert``).
STEP = DOCUMENT_TYPES["step"].extensions
SERVE_HOLD_SECONDS = 2.0
FINISHED_SECONDS = 30.0
# How often a held request looks for the import's frame to have moved.
IMPORT_POLL_SECONDS = 0.25
# What to do about a file the engine may not read (``_unreadable``).
UNREADABLE_HINT = ("another program may have it open, or be writing, syncing or scanning it: close it there or let "
                   "that finish, then open it again; else check that this account may read it")


def engine_document_path(file_ref):
    """The engine document a request names: a document's id as it is, or an on-disk ``.xbf`` or
    STEP's absolute path. A script is no document."""
    if not file_ref:
        raise ValueError("a document is opened by a document id, or an absolute document path")
    if is_id(file_ref):
        return file_ref
    path = absolute_path(file_ref)
    if os.path.splitext(path)[1].lower() not in ENGINE_DOCUMENTS:
        raise ValueError(f"{node_basename(path)} is not a document the engine reads (.xbf, .step, .stp)")
    if not os.path.isfile(path):
        raise ValueError(f"no document {path}")
    return path


class _Serve:
    """One file's serve, which every request for it joins."""

    __slots__ = ("done", "status", "body", "finished_at")

    def __init__(self) -> None:
        self.done = threading.Event()
        self.status = 500
        self.body: dict = {"error": "the engine's serve stopped before it answered"}
        self.finished_at = 0.0


class EngineDocuments:
    """Acquire each document once in the engine, off the HTTP request thread.

    Concurrent requests for one document -- by its id, however its path is spelled -- join one
    read. ``hold_seconds`` bounds the time a caller waits before a 202 response; the client uses
    ``retry_ms`` to request again.
    ``on_crash`` hears unexpected failures once.
    """

    def __init__(self, *, hold_seconds: float = SERVE_HOLD_SECONDS, retry_ms: int = 0,
                 server=None, on_crash=None, clock=time.monotonic) -> None:
        self.hold_seconds = hold_seconds
        self.retry_ms = retry_ms
        self.server = server
        self._on_crash = on_crash
        self._clock = clock
        self._lock = threading.Lock()
        self._serves: dict[str, _Serve] = {}  # by document id

    # --- the serve -------------------------------------------------------------------------

    def response(self, file_ref) -> tuple[int, dict]:
        """``(status, body)``: ``{"doc"}`` at 200; 202 while the engine reads the file,
        ``{"state": "reading", "retryMs", "building"}``, ``building`` the last frame of the file's
        import where the engine has one (``serve.Server.importing``: a STEP's reader parsing it, then
        collecting its parts, counted), else null; or the engine's refusal at 400, and a file it may not
        read at 403 (``_unreadable``), which the next request reads again. A request is held
        up to ``hold_seconds``, or until the import's frame moves, so a page asking again shows each
        frame as it comes. ``ValueError`` for a request that names no engine document."""
        path = engine_document_path(file_ref)
        ident = document_id(path)
        serve = self._joined(ident) or self._started(ident, path)
        heard = self._progress(ident)
        left = self.hold_seconds
        while True:
            slice_ = min(IMPORT_POLL_SECONDS, max(0.0, left))
            if serve.done.wait(slice_):
                if serve.status == 403:
                    # A read the file refused is said once, then asked again: the program that held it
                    # may have let go, and nothing is known of its contents to remember.
                    with self._lock:
                        if self._serves.get(ident) is serve:
                            del self._serves[ident]
                return serve.status, serve.body
            left -= slice_
            if left <= 0 or self._progress(ident) != heard:
                break
        return 202, {"state": "reading", "retryMs": self.retry_ms, "building": self._building(ident)}

    def _progress(self, ident: str) -> int:
        """The count the engine moves with each frame of the document's import (``build_of``)."""
        return int(self.server.build_of(ident)["progress"]) if self.server is not None else 0

    def _building(self, ident: str) -> dict | None:
        """The last frame of the document's import, or None."""
        return self.server.build_of(ident)["building"] if self.server is not None else None

    def _joined(self, ident: str) -> _Serve | None:
        now = self._clock()
        with self._lock:
            for name, serve in list(self._serves.items()):
                if serve.done.is_set() and now - serve.finished_at > FINISHED_SECONDS:
                    del self._serves[name]
            return self._serves.get(ident)

    def _started(self, ident: str, path: str) -> _Serve:
        with self._lock:
            serve = self._serves.get(ident)
            if serve is not None:
                return serve
            serve = self._serves[ident] = _Serve()
        threading.Thread(target=self._run, args=(serve, path), name="cad-engine-serve", daemon=True).start()
        return serve

    def _run(self, serve: _Serve, path: str) -> None:
        try:
            serve.status, serve.body = 200, self.serve(path)
        except PermissionError as error:
            serve.status, serve.body = _unreadable(path, error) or (400, {"error": str(error) or type(error).__name__})
        except (ConnectionError, OSError, ValueError) as error:
            # The engine's own words for a file it will not serve, or a daemon that would not start.
            serve.status, serve.body = 400, {"error": str(error) or type(error).__name__}
        except Exception as error:  # noqa: BLE001 - answered as the GET funnel answers a route's bug
            if self._on_crash is not None:
                self._on_crash(error)
            serve.status, serve.body = 400, {"error": str(error) or type(error).__name__}
        finally:
            serve.finished_at = self._clock()
            serve.done.set()

    def serve(self, path: str) -> dict:
        if self.server is None:
            raise ValueError("documents are served by the installation's engine")
        if is_id(path):
            # Served as the engine holds it, by its daemon: never built (``Daemon`` ``serve``).
            from cad.engine.client import request

            answer = request({"op": "serve", "path": path, "read": False})
            if not answer or "failed" in answer:
                raise ValueError((answer or {}).get("failed", "engine did not answer"))
            ident = answer["doc"]
        else:
            ident = self.server.add(Path(path))
            if os.path.splitext(path)[1].lower() in STEP:
                # A STEP's bytes are its conversion, which its page reads (``serve.Server.convert``): made now,
                # its import heard as it goes. Any other document is read by its page itself.
                self.server.convert(ident)
        return {"doc": ident}


def _unreadable(path: str, error: PermissionError) -> tuple[int, dict] | None:
    """The 403 of a file the engine may not read (``code`` ``unreadable``), when ``error`` is the
    refusal of the file itself: on Windows, another program holding it (``open`` says so as
    ``[Errno 13]``, as it says a denied account), or this account may not read it. Its person's to
    free, not a fault of its contents nor of cad's. None for a refusal of anything else."""
    named = getattr(error, "filename", None)
    if not named or canonical(os.fsdecode(named)) != canonical(path):  # as the engine spells the file it opened
        return None
    why = error.strerror or "permission denied"
    return 403, {"error": f"{path} cannot be read: {why[:1].lower()}{why[1:]}", "hint": UNREADABLE_HINT,
                 "code": "unreadable"}
