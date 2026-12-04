"""The two services cad talks to.

api.texttocad.dev: telemetry (``cad/_telemetry/recorder.py``: ``/events`` and ``/forget``) and the hourly version check
(``cad/_update/newest.py``: ``/releases``). It is ours, so the service behind it can change without a release.
``CAD_API_URL`` points both at another -- a local receiver -- when it is http(s).

cad.fun: the share service ``cad share`` uploads a document's files to and deletes them from
(``cad/_share/sharing.py``), asked only by that command, which a person runs by name. ``CAD_SHARE_URL`` points it at
another origin when it is http(s): a test's stand-in, a local run of the service.

The remote, ``https://cad.fun`` too: the hosted service ``cad login`` signs in to and the account's commands reach
(``cad/_account``), asked only by those commands and by ``cad status``'s account line. ``CAD_REMOTE_URL`` points them
at another origin when it is http(s) (a test's stand-in, staging), else the ``remote`` setting does
(``cad/_state/remote.py``).
"""

from __future__ import annotations

import os

API = "https://api.texttocad.dev/v1"
SHARE = "https://cad.fun"
REMOTE = "https://cad.fun"


def _override(name: str) -> str | None:
    given = str(os.environ.get(name) or "").strip().rstrip("/")
    return given if given.startswith(("https://", "http://")) else None


def api_url() -> str:
    """The service's base: ``CAD_API_URL`` when it is http(s), else ours."""
    return _override("CAD_API_URL") or API


def share_url() -> str:
    """The share service's origin: ``CAD_SHARE_URL`` when it is http(s), else ours."""
    return _override("CAD_SHARE_URL") or SHARE


def remote_url() -> str:
    """The remote's origin: ``CAD_REMOTE_URL`` when it is http(s), else the ``remote`` setting, else ours."""
    from cad._state import remote

    given = _override("CAD_REMOTE_URL")
    if given:
        try:
            return remote.origin(given)
        except ValueError:
            pass
    return remote.read()["url"] or REMOTE
