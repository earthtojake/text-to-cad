"""An MCP session's server for a test, as the engine makes one (``cad_server.mcp.http``) but over a router of the
test's own: its library and the person's settings in the test's folder, the session's use counted by a recorder of
its own there, its views served as that session's caller (``http_app.Caller``)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from cad_server.analytics import Recorder
from cad_server.engine.library import Library
from cad_server.mcp.server import Server
from cad_server.settings import FILE
from cad_server.viewer.http_app import CadApp, Caller
from cad_server.viewer.scanner import to_posix_path
from tests.python.support.router import router as engine_router


def router(state: Path) -> CadApp:
    """A router over the library in ``state``, as the engine's one router is over the person's."""
    app = engine_router()
    app.library = Library(state)
    return app


def caller(state: Path, *, analytics: Any = None, start: Path | None = None) -> Caller:
    """A session's caller: its recorder (``analytics``, else one whose settings are in ``state``) and its agent's
    folder (``start``, else ``state``'s)."""
    return Caller(analytics=analytics if analytics is not None else Recorder(path=Library(state).state.root / FILE),
                  start=to_posix_path(str(start or state)))


def session(state: Path, *, app: CadApp | None = None, analytics: Any = None, **options: Any) -> Server:
    """A session's server over ``app`` (else a router of its own over ``state``), served as its own caller."""
    app = app if app is not None else router(state)
    return Server(router=lambda: app, caller=caller(state, analytics=analytics), **options)
