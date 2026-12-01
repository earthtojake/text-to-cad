"""The engine's one router for a test (``http_app.CadApp``), as the engine builds it: over an engine's server held in
this process (``cad.engine.serve.Server``, its meshing inline and no daemon behind it, so it builds nothing, previews
nothing and updates nothing), whose files are the ones the test names."""

from __future__ import annotations

from typing import Any

from cad.engine.serve import Server
from cad_server.viewer.http_app import CadApp


def router(**options: Any) -> CadApp:
    """A router over an engine's server of its own, on loopback; ``options`` as ``CadApp`` takes them."""
    return CadApp(Server(mesh_mode="inline"), **{"host": "127.0.0.1", "port": 0, **options})
