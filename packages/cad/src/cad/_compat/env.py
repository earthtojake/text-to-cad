"""cad's environment variables by their earlier spellings: each is still read, where its current name is not set.

A variable is named for what it sets: the folder where the viewer's, the workers' and the readers' doors and
locks live (``CAD_RUNTIME_DIR``, beside ``CAD_STATE_DIR`` and ``CAD_CACHE_DIR``), the viewer's port, the workers,
the manufacturing checks. ``CAD_ENGINE_`` is left on the variables that tune the engine alone. People's shells and CI set the earlier spellings, and an
earlier release on the same computer reads them, so every one is read here as a fallback: the current name wins
where both are set. Nothing else in cad spells an earlier name.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

# Current name -> its earlier spelling.
EARLIER = {
    "CAD_RUNTIME_DIR": "CAD_ENGINE_DIR",
    "CAD_VIEWER_PORT": "CAD_ENGINE_PORT",
    "CAD_VIEWER_DEFAULT_PORT": "CAD_ENGINE_DEFAULT_PORT",
    "CAD_WORKERS": "CAD_ENGINE_WORKERS",
    "CAD_WORKER_RSS_MB": "CAD_ENGINE_WORKER_RSS_MB",
    "CAD_WORKER_CEILING_MB": "CAD_ENGINE_WORKER_CEILING_MB",
    "CAD_IN_WORKER": "CAD_ENGINE_WORKER",
    "CAD_CHECK_SECONDS": "CAD_ENGINE_CHECK_SECONDS",
    "CAD_CHECK_RSS_MB": "CAD_ENGINE_CHECK_RSS_MB",
    # The remote's origin, named for the share service cad.fun was until the account's commands took its place
    # (``cad._state.services``, which says so on stderr when it reads it).
    "CAD_REMOTE_URL": "CAD_SHARE_URL",
}


def get(name: str, default: str | None = None, environ: Mapping[str, str] | None = None) -> str | None:
    """The variable ``name`` (a current name of ``EARLIER``'s, or any other), else its earlier spelling, else
    ``default``: ``os.environ.get`` that reads both."""
    environ = os.environ if environ is None else environ
    if name in environ:
        return environ[name]
    earlier = EARLIER.get(name)
    if earlier is not None and earlier in environ:
        return environ[earlier]
    return default


def named(name: str, environ: Mapping[str, str] | None = None) -> str:
    """The spelling of ``name`` that is set (the current one where both are), to say which one a person set: the
    current name where neither is."""
    environ = os.environ if environ is None else environ
    earlier = EARLIER.get(name)
    return earlier if name not in environ and earlier is not None and earlier in environ else name
