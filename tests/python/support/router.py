"""The engine's one router for a test (``http_app.CadApp``), the one way a test builds it: the class the engine's own
``EngineApp.default_app`` builds, over an engine's server held in this process (``cad._engine.serve.Server``, its
meshing inline and no daemon behind it, so it builds nothing, previews nothing and updates nothing), whose files are
the ones the test names.

It is the router, not the engine's HTTP application around it: no credential, no link issued, no usage recorder,
so a test reaches a route without a token and counts nothing it does not give. Whose request it serves is the
test's to say: ``page=True`` is the browser page's application, as ``default_app`` makes it (a document its stream
names is shown in a page); without it, the router serves as an MCP session's caller does, no page."""

from __future__ import annotations

from typing import Any

from cad._engine.serve import Server
from cad_server.viewer.http_app import CadApp


def router(*, server: Server | None = None, page: bool = False, **options: Any) -> CadApp:
    """A router on loopback over ``server`` (none: an engine's server of its own); ``page`` as the browser page's
    application; ``options`` as ``CadApp`` takes them (``start``, ``dist_dir``, ...)."""
    app = CadApp(server if server is not None else Server(mesh_mode="inline"), **{"host": "127.0.0.1", "port": 0, **options})
    app.page = page
    return app
