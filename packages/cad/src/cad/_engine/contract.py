"""The worker contract, and what a check is measured by.

**Measuring** (``measuring``, ``measures_for``, ``release``): what a process that measures a check is -- the
library's code and the versions of the libraries it measures with -- kept with each result on disk and compared
before a kept result is served (``cad._engine.checks``, ``api.check``). This is the part every check uses.

**The contract** (``CONTRACT``) is three things, any of which a release may change:

- ``PROTOCOL``, the number of what a script's worker answers: the requests, the frames it answers in (``worker``,
  ``frames``) and the reports a build answers with. Bumped whenever a release changes any of them.
- The document format the worker writes (``previous.FORMAT``, ``xbf/N``).
- The CAD kernel it builds with: the OCCT release of the nanocct the library pins (``KERNEL``: nanocct's
  version leads with it).

No build compares it now. A script's builds are its own worker's, which the library in the script's process starts,
in that process's Python: a worker is keyed by the library's release among the rest (``cad._engine.workers``), so
another release meets another worker and no build meets another release; an earlier release's library that asks the
viewer service to build is answered in one line saying to update it (``cad._viewer.service.EARLIER``).
``interpreter`` (the Python an order came from), ``refusal`` (the one line an order of another contract was refused
with, naming which package to update) and ``notice`` (the line a run said once when its build came from another
release of one contract) are those of the build server earlier releases ran; nothing in cad calls them.
"""

from __future__ import annotations

import re
import sys
from typing import Any

from cad._engine._measuring import MEASURING, measure, measuring
from cad._engine.previous import FORMAT, version
from cad._engine.said import COMMAND, SERVER

__all__ = ["CONTRACT", "KERNEL", "MEASURING", "PROTOCOL", "interpreter", "measure", "measures_for", "measuring",
           "notice", "refusal", "release", "spelled"]

# The number of what a script's worker answers. Bumped by a release that changes a request a worker answers, a
# frame it answers in, or the reports a build answers with.
PROTOCOL = 1
# The CAD kernel the library pins: the OCCT release its nanocct leads with (``nanocct>=8.0.2.2,<8.1``).
KERNEL = "8.0.2"
# The contract, as an order to an earlier release's build server carried it, key by key.
CONTRACT: dict[str, Any] = {"protocol": PROTOCOL, "format": FORMAT, "kernel": f"nanocct {KERNEL}"}


def release() -> str:
    """This library's release: the one declared beside its code (``previous.version``)."""
    return version()


def interpreter() -> dict[str, Any] | None:
    """What an order to an earlier release's build server said of the Python it came from: the executable, its
    environment (``sys.prefix``), this library's release and its contract. None in the base an installation made
    (``places.HOME``: ``cad run``'s with no packages), and where Python names no executable of its own. Nothing in
    cad calls it now: a script's worker runs in the script's own Python (``cad._engine.workers``)."""
    from cad._state import places

    if (places.HOME is not None and not (places.EXTRAS or places.SEPARATE)) or not sys.executable:
        return None
    return {"executable": sys.executable, "prefix": sys.prefix, "release": release(), "contract": dict(CONTRACT)}


def measures_for(asked: Any, mine: Any) -> bool:
    """Whether a process whose measuring side is ``mine`` (``measuring``'s) measures a check its caller asks
    with ``asked``: the same code, and the same version of every library the caller names (a caller with no
    kernel names none: any process of its code measures for it)."""
    if not (isinstance(asked, dict) and isinstance(mine, dict) and isinstance(asked.get("libraries"), dict)
            and isinstance(mine.get("libraries"), dict)):
        return False
    return asked.get("code") == mine.get("code") and all(
        version is None or mine["libraries"].get(name) == version for name, version in asked["libraries"].items())


def spelled(contract: Any) -> str:
    """A contract in words: ``contract 1 (xbf/10, nanocct 8.0.2)``; one that is no contract, said so."""
    if not isinstance(contract, dict) or not all(key in contract for key in CONTRACT):
        return "contract unknown"
    return f"contract {contract['protocol']} ({contract['format']}, {contract['kernel']})"


def refusal(named: Any, *, ours: dict[str, Any] | None = None, server: str | None = None) -> str | None:
    """The one line an earlier release's build server refused an order with when the contract its caller named
    (nothing in cad calls it now: no build meets another release) -- here, when the contract its caller names
    (``interpreter``'s) is not the server's own (``ours``, by default this library's, of the release
    ``server``): which package to update, and to what release -- the cad package in the caller's
    environment to the server's release, never naming an installer; or the computer's cad, which runs the server, to
    the caller's (installing cad in a project's environment neither replaces nor moves the computer's); no installer
    named. None when they speak one contract, whatever their releases."""
    ours = CONTRACT if ours is None else ours
    server = release() if server is None else server
    named = named if isinstance(named, dict) else {}
    theirs = named.get("contract")
    if isinstance(theirs, dict) and all(theirs.get(key) == value for key, value in ours.items()):
        return None
    here = named.get("release")
    known = isinstance(here, str) and _order(here) is not None
    said = (f"cad here is {here if known else 'unknown'}, worker {spelled(theirs)}; {SERVER} {server} speaks "
            f"{spelled(ours)}")
    newer = _compared(here, server) if known else -1
    if newer == 0:
        # One release of two contracts: a build of it changed what its worker says (a checkout that moved
        # the protocol and kept its version). Neither update moves either one: one build of both does.
        return f"{said}: both are {server}, but different builds of it: use one build of both"
    if newer > 0:
        # The caller's own release: the server updated to it.
        return f"{said}: {_server_to(here)}"
    # The server's release: ``cad run`` runs a program with the device's library, that release's.
    return f"{said}: {_library_to(server)}, or run it with `{COMMAND} run`"


def notice(server: Any, here: str | None = None) -> str | None:
    """The line a run said once when an earlier release's build server built its script as another release of
    one contract (nothing in cad calls it now): which side to update, and to what release, for the other's fixes; None for one release,
    or two whose order cannot be told."""
    here = release() if here is None else here
    newer = _compared(here, server) if isinstance(server, str) else 0
    if newer < 0:
        return f"cad here is {here}; {SERVER} is {server}: {_library_to(server)} for its fixes and features"
    if newer > 0:
        return f"cad here is {here}; {SERVER} is {server}: {_server_to(here)}"
    return None


def _library_to(release: str) -> str:
    """The library's side updated: the cad package in this environment, said so, so no one reads it as the
    computer's cad, which runs the server and leaves this environment's library behind; no installer named."""
    return f"update the cad package in this environment to {release}"


def _server_to(release: str) -> str:
    """The server's side updated: the computer's cad, which runs the server, at ``release`` (installing cad into a
    project's environment neither replaces nor moves the computer's); no installer named."""
    return f"update this computer's {COMMAND}, which runs the server, to {release}"


# A release as PEP 440 spells one (its normal forms and their spellings): an epoch, the release, a
# pre-release, a post-release, a development release and a local label, each but the release optional --
# ``0.10.0``, ``0.10.1rc1.dev2``, ``0.10.0.post1``, an installation's ``0.10.0-dev.123``.
_RELEASE = re.compile(
    r"v?(?:(?P<epoch>\d+)!)?(?P<release>\d+(?:\.\d+)*)"
    r"(?:[-_.]?(?P<pre>alpha|beta|preview|pre|rc|a|b|c)[-_.]?(?P<pre_n>\d+)?)?"
    r"(?:-(?P<post_n1>\d+)|[-_.]?(?P<post>post|rev|r)[-_.]?(?P<post_n2>\d+)?)?"
    r"(?:[-_.]?(?P<dev>dev)[-_.]?(?P<dev_n>\d+)?)?"
    r"(?:\+[a-z0-9]+(?:[-_.][a-z0-9]+)*)?")
# The pre-releases in PEP 440's order.
_PRE = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "c": 2, "rc": 2, "pre": 2, "preview": 2}
_LAST, _FIRST = float("inf"), float("-inf")


def _parsed(release: Any) -> Any:
    found = _RELEASE.fullmatch(release.strip().lower()) if isinstance(release, str) else None
    return found


def _order(release: Any) -> tuple[Any, ...] | None:
    """A release as PEP 440 sorts it (``0.10.0`` before ``0.10.2``; ``0.10.1.dev1`` before
    ``0.10.1rc1.dev2`` before ``0.10.1rc1`` before ``0.10.1`` before ``0.10.1.post1``), or None for
    one that is no release. A local label is not ordered."""
    found = _parsed(release)
    if found is None:
        return None
    numbers = [int(part) for part in found["release"].split(".")]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    post = found["post"] is not None or found["post_n1"] is not None
    dev = found["dev"] is not None
    if found["pre"] is not None:
        pre: tuple[Any, ...] = (_PRE[found["pre"]], int(found["pre_n"] or 0))
    else:
        pre = (_FIRST,) if dev and not post else (_LAST,)  # a release's own development builds come first
    return (int(found["epoch"] or 0), tuple(numbers), pre,
            (int(found["post_n1"] or found["post_n2"] or 0),) if post else (_FIRST,),
            (int(found["dev_n"] or 0),) if dev else (_LAST,))


def _compared(one: Any, other: Any) -> int:
    """1 when the release ``one`` is newer than ``other``, -1 when older, 0 when they are one release
    or either is none."""
    first, second = _order(one), _order(other)
    if first is None or second is None or first == second:
        return 0
    return 1 if first > second else -1
