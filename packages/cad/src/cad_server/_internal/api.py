"""api.texttocad.dev: the one service cad talks to.

Three things use it: telemetry (``cad_server/analytics.py``: ``/events`` and ``/forget``), the hourly
version check (``cad_server/updates.py``: ``/releases``) and a page's Send feedback, which its server forwards
(``cad_server/feedback.py``: ``/feedback``). It is ours, so the service behind it can change without a release.
``CAD_API_URL`` points all three at another -- a local receiver -- when it is http(s).
"""

from __future__ import annotations

import os

API = "https://api.texttocad.dev/v1"


def api_url() -> str:
    """The service's base: ``CAD_API_URL`` when it is http(s), else ours."""
    override = str(os.environ.get("CAD_API_URL") or "").strip().rstrip("/")
    return override if override.startswith(("https://", "http://")) else API
