"""The two services cad talks to.

api.texttocad.dev: telemetry (``cad/_telemetry/recorder.py``: ``/events`` and ``/forget``) and the project's notices,
read with the hourly version check (``cad/_update/newest.py``: ``/notices``; the releases it reads are PyPI's). It is ours, so the service behind it can change without a release.
``CAD_API_URL`` points both at another -- a local receiver -- when it is http(s).

The remote, ``https://cad.fun``: the hosted service ``cad login`` signs in to and the account's commands reach
(``cad/_account``; ``cad push``, ``cad run --share`` and ``cad clone``: ``cad/_share/sharing.py``), asked only by those
commands, which a person runs by name, and by ``cad status``'s account line. ``CAD_REMOTE_URL`` points them at another
origin when it is http(s) (a test's stand-in, staging), else the ``remote`` setting does (``cad/_state/remote.py``).
The variable's earlier name, from when cad.fun was a share service alone, is still read in its place
(``cad._compat.env``), with one line on stderr naming the current one.
"""

from __future__ import annotations

import sys

API = "https://api.texttocad.dev/v1"
REMOTE = "https://cad.fun"


_TOLD: set[str] = set()


def _override(name: str) -> str | None:
    from cad._compat import env

    given = str(env.get(name) or "").strip().rstrip("/")
    spelled = env.named(name)
    if given and spelled != name and spelled not in _TOLD:
        _TOLD.add(spelled)
        print(f"cad: {spelled} is {name} now; it is read for one more minor release", file=sys.stderr, flush=True)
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
