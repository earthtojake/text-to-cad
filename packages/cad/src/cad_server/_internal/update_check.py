"""cad's hourly check for a newer release, and the update it begins: one rule for every process.

Any ``cad`` process that runs outside a sandbox and finds the last check an hour old or more (``updates.due``) starts
the check in a process of its own, detached, and never waits on it (``begin``): a ``cad`` command as it begins
(``cad_server.cli``), and the viewer service as it starts and as it tends itself, which, staying up, repeats it every
hour. The hour is taken in one step across processes (``updates.claim``, under the state folder's lock), so a second
process within the hour starts none, and two at the same moment start one. Inside a sandbox -- no loopback port to
listen on (``client._sandboxed``), which is how an agent app's sandbox with no network shows itself -- nothing is
started and nothing is said: neither PyPI nor uv could be reached from there, and the viewer service, outside it, checks
for it. Never for a process cad's own update runs (``auto_update.WORKER_ENV``), nor where the check is turned off
(``updates.checking``: ``CAD_UPDATE_CHECK=0``, CI, a development build).

The check (``main``) reads PyPI and the project's notices (``updates.feed``), which is all it does where automatic
updates are off: the viewer's button and ``cad update`` read what it found. Where an update is due by what it read
(``auto_update.due``: automatic updates on, a global install, the release newer, the schedule), it begins it
(``auto_update.trigger``): uv builds the newest release in its cache, and that release's worker starts, detached, and
waits for the moment nothing is in use before it switches (``auto_update_helper.quiet``). No deadline: nothing is
forced. A person's ask (``cad update``, the viewer's button) needs none of this, and updates at once.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from typing import Any

# The check's entry: ``python -P -m <MODULE>``, by the interpreter of the process that starts it.
MODULE = "cad_server._internal.update_check"


def begin(*, start: Callable[[list[str]], Any] | None = None) -> bool:
    """The check started (see the module), detached, never waited on, where it is due and this process may start
    it: ``start`` (``_start`` by default, a test's stand-in) handed its command line. Whether one was started. Never
    raises, and says nothing."""
    try:
        from cad_server import updates
        from cad_server._internal.auto_update import WORKER_ENV

        if os.environ.get(WORKER_ENV) is not None or not updates.due() or not updates.checking():
            return False
        from cad._engine.client import _sandboxed

        if _sandboxed() or not updates.claim():
            return False
        (start or _start)([sys.executable, "-P", "-m", MODULE])
        return True
    except Exception:  # noqa: BLE001 - a check that cannot start is the next hour's
        return False


def _start(command: list[str]) -> None:
    """``command`` started detached, with no window, out of the starter's job and outside any Windows app package
    (``places.outside_package``), its streams the null device, in the environment cad's update runs in
    (``auto_update.environ``)."""
    from cad._state.places import detached, outside_package, state_dir
    from cad_server._internal.auto_update import environ

    folder = state_dir()
    outside_package(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    env=environ(), cwd=str(folder) if folder.is_dir() else None, **detached(breakaway=True))


def main() -> int:
    """The check (see the module): PyPI and the notices read, then the update begun where one is due. Exit 0
    always: what it found is in the state folder."""
    from cad_server import updates
    from cad_server._internal import auto_update

    try:
        updates.feed(force=True)
        found = auto_update.due()
        if found is not None:
            auto_update.trigger(found)
    except Exception:  # noqa: BLE001 - the next hour's check tries again
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
