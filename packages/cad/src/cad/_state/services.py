"""The two services cad talks to.

api.texttocad.dev: telemetry (``cad/_telemetry/recorder.py``: ``/events`` and ``/forget``), the project's notices,
read with the hourly version check (``cad/_update/newest.py``: ``/notices``; the releases it reads are PyPI's), and a
page's Send feedback, which the service that serves the page forwards (``cad/_service/feedback.py``: ``/feedback``).
It is ours, so the service behind it can change without a release. ``CAD_API_URL`` points all three at another -- a
local receiver -- when it is http(s).

The remote, ``https://cad.fun``: the hosted service ``cad login`` signs in to and the account's commands reach
(``cad/_account``; ``cad push``, ``cad clone``, ``cad list --remote`` and ``cad delete LINK``:
``cad/_share/sharing.py``), asked only by those commands, which a person runs by name, and by ``cad status``'s account
line. ``CAD_REMOTE_URL`` points them at another origin when it is http(s) (a test's stand-in, staging), else the
``remote`` setting does (``cad/_state/remote.py``).
"""

from __future__ import annotations

API = "https://api.texttocad.dev/v1"
REMOTE = "https://cad.fun"


def _override(name: str) -> str | None:
    from cad._compat import env

    given = str(env.get(name) or "").strip().rstrip("/")
    return given if given.startswith(("https://", "http://")) else None


def api_url() -> str:
    """The service's base: ``CAD_API_URL`` when it is http(s), else ours."""
    return _override("CAD_API_URL") or API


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
