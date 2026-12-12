"""cad's own update: what a global install is, the switches, the check, and its trigger.

**The rule.** cad installs by itself the newest release there is: whatever its installer takes for ``cad`` with
nothing else asked, a new major version too. Nothing here names a release to install or bounds one: uv decides, by the
index and the settings the person gave it, and it never takes a release yanked on PyPI, which is how a release is held
back. Every update is forward only: none begins unless the newest release uv finds is newer than this one.

**How a release arrives.** The installer that made cad updates it where it is, with the person's own settings: uv
(``base.find_uv``) runs ``uv tool upgrade cad`` on its tool, its receipt keeping its own requirements (a range a
person or an earlier release wrote there still holds: it is uv's to keep). What cad adds is what makes that safe where processes run cad, which on Windows hold its files (the installer
downloads and prepares the release before it changes the environment, so a download that fails leaves cad as it was):
the moment nothing is in use waited for (no ``cad`` command running, no viewer page in view: ``quiet``), the viewer
and the documents' readers stopped, on Windows every other process of the environment stopped and its ``cad`` command moved aside, the upgrade, a check that the release runs, the release before again where it does not, and, where that leaves no cad
that runs, the repair in one step: cad installed again whole, as the install command does. That work is the worker's (``auto_update_helper``), run from the release it updates to
in uv's cache, never from the environment it replaces (``from_cache``): the newest release's code does the update.
This module decides when it runs and keeps its record.

**A global install** (``global_install``) is a cad whose environment uv's ``uv tool install cad`` made (uv's receipt
there names ``cad``): it updates itself, by uv. A cad anything else installed (pipx, pip into a project's Python, a
``uvx`` run) does not: it is updated the way it was installed. ``installed_tool`` finds the global install from
anywhere (a cad run from uv's cache).

**The switches** are the person's, in cad's settings (``settings.json`` in the state folder): ``auto_update.on``,
whether cad updates itself, ON where nothing is kept -- but OFF where 0.10.0 to 0.11.11 kept the person's own off
(``updates.automatic: false``) and ``auto_update.on`` was never chosen; ``cad update auto on`` then writes ``true``,
which wins --; and ``plugin.auto_update``, whether the server runs ``cad plugin install`` once where cad is newer than
the release the plugin is up to date for (``plugin_catch_up``), OFF where nothing is kept.

**The check** (``due``): switch on, the check not turned off for this process (``updates.checking``), this cad a
global install, no attempt underway, of whatever release (``underway``, ``believed``), and an update PyPI, as last
read (``updates.feed``), calls for (``choose``): its ``latest``, the newest release not yanked, where it is newer than
this one. PyPI's word is the sign that there is something to take, never what is installed: uv finds that
(``build``). That release (``wanted``) is due by the schedule (``next_try``): after its ``n``-th automatic try it waits ``min(2 ** (n - 1),
WAIT_HOURS)`` hours, and no automatic attempt begins where ``DAILY`` began in the last day, of any release. The tries
are kept by release (``tries``, ``TRIED``), so a newer release starts afresh and a server of another release never
sets them back. One exception: a release an attempt at which ended ``start_failed`` (its server did not start, and
the release before runs again) or ``held`` (uv's record of the install keeps cad from it: a range on cad there, or
its Python; ``holds_back``), automatic or a person's own, is not tried again by itself (``given_up``): a viewer
restarting for nothing once a day is worse than waiting for the next release; ``cad update`` still tries it. Not due
either where the environment already holds ``wanted`` or newer while this older process runs (``stale``).
Where an update is due and none can begin (``blocked``: no uv), the check counts it once for that release
(``BLOCKED``).

**When.** In the background, by one rule: any ``cad`` process outside a sandbox that finds the last check an hour old
starts the hourly check, detached and never waited on, which reads PyPI and, where the check finds an update due,
begins it (``cad._update.check``; the viewer service, which stays up, repeats it every hour). And at
once at a person's ask (``cad update``, and the viewer's button, ``button``, which is ``cad update``'s). No deadline: an
update begun switches releases only when nothing is in use (``auto_update_helper.quiet``): no ``cad`` command running
(the lock every command holds shared, ``in_use``), and, but at a person's ask, no viewer page in view (the viewer
service's ``visible``). Its build workers are neither waited for nor stopped: they run from their scripts' own
environments and end by themselves. Its documents' readers run cad's own code from its environment, as the viewer
does, and are stopped as it is (``auto_update_helper.stop_readers``). With automatic updates off, the check still reads PyPI, so the button and
``notice`` show a newer release, and only a person's ask updates.

**The trigger** (``trigger``) begins the update in one step across processes (``_claim``, under the state folder's
lock): where an attempt is underway none begins (an automatic update) or it is joined (``cad update``); else the
attempt before counted where it was not, and this one kept as underway, its ``phase`` ``waiting`` (nothing switches
yet; a person's ask that joins it marks it ``asked``, which stops its wait for pages). Then uv builds
the environment of the newest release in its cache (``build``, ``cad@latest``, the attempt beating meanwhile,
``_beating``: where uv cannot, the attempt ends ``failed`` with uv's cause, and where what it finds is no newer than
this release, ``current``, nothing touched either way), the record names the release uv built, and the worker starts
from it, detached (``from_cache``, ``helper_command``). The
attempt is kept in the state folder (``RECORD``: ``release``, ``wanted``, ``from``,
``at``, ``tries``, ``asked`` -- a person's own update --, ``phase``, ``beat``, then the worker's
``ended``, ``outcome``,
``detail``, ``restored``, ``started``, ``worker`` (its own release), where systemd runs the server ``supervised`` (what
systemd said of its service: ``auto_update_helper.supervisor``) and ``left`` or ``stayed`` (the service's control
group left, or not: ``auto_update_helper.leave``) and, where it did not install what it was
for, ``cause``: one word of
``auto_update_helper.CAUSES``, said in plain words by ``SAID``, and what to do about it by ``advice``, the one line
``cad doctor``, ``cad update`` and ``notice`` give; ``dismissed`` once the person put its failure away), which ``cad
doctor`` and the viewer's update button (``button``) show, with the worker's log (``LOG``; the attempt before's
``LOG_BEFORE``; never sent). Every change of it holds the state folder's lock and is of the record read under it,
never of a copy read before: the claim, the trigger's own after the build (``_amend``), the worker's beat and its
outcome, ``dismiss``, ``report``. While the
worker switches releases (``switching``, the phase it keeps once nothing is in use) a ``cad`` command that finds no
server waits for the next
(``cad._engine.client.SWITCHING``), and a server of the release being left starts none in its place (``leaving``). A
worker silent for ``LOST_SECONDS`` is taken for lost, unless its process still holds the attempt's lock (``alive``:
a computer's sleep holds the beat back, never the lock); should one taken for lost wake, it writes no outcome over
another attempt's record. One whose worker ended while switching, its lock let go, though the release it was for is
installed -- a supervisor ended it with the server it stopped -- is kept ``installed`` (``current`` where it had only
replaced the server) by the server of that release as it starts (``settle``).

**Counted** (``report``), once per attempt that ended, by the server that runs after it -- one that installed a newer
cad, by a server of that release alone -- (and by a trigger, before a new attempt takes the record's place): one ``update``
event (``analytics.update``): the release before, how it ended (``installed``, ``current``, ``failed``, ``restored``
where the release before runs again, or ``lost``), which step failed (``upgrade``: the release could not be
installed, did not run, or its server did not start; ``older``: it installed a release it may not end on; ``put_back``: and the
release before could not be put back either), why (``cause``; ``already`` where the environment ran the release
already), the tries, whether it was typed, and for a newer cad how the install command's run for it
went (``plugin_catch_up.last``).

**Asked for** (``cad update``, and the viewer's update button: the server judges it, ``asked``, and begins it at once,
``begin``, or hurries the automatic attempt underway, which waits for no page from then on; with no server running,
``cad update`` itself, whose worker then starts none): PyPI asked now
(``updates.pypi``) for the newest release, chosen as the last read's answer is: where it names none newer, the answer
says so and nothing begins. Neither the switch nor the schedule applies, and no automatic try is spent; where PyPI
cannot be reached, the build runs all the same, and uv says what is newest.

**A cad that has stayed behind** (``notice``): where automatic updates are on and a global install has been behind a
release for ``BEHIND_SECONDS``, a ``cad`` command says so in one line on stderr after its own output,
at most once a day (``cad._cli``): the command line's counterpart of the viewer's update button.

Imports the standard library alone; what it asks of cad it imports as it asks.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cad._internal.atomic_replace import read_text_atomic

SECTION = "auto_update"
PLUGIN_SECTION = "plugin"
RECORD = "auto-update.json"  # the last attempt, in the state folder
INSTALL_LOG = "install-command.log"  # the output of the last `cad plugin install` the server ran (``plugin_catch_up``)
LOG, LOG_BEFORE = "auto-update.log", "auto-update.1.log"  # the worker's log of the last attempt and the one before
BLOCKED = "auto-update-blocked.json"  # the last release no update could begin for, counted once (``_blocked``)
# Each release's automatic tries, and the attempts of the last day (``tries``): the name every release from 0.11.12
# keeps them under.
TRIED = "tried"
HOUR, DAY = 3600.0, 86400.0
WAIT_HOURS = 24  # the longest wait between two automatic tries of one release: 1, 2, 4, 8, 16, then 24 hours
DAILY = 4  # the most attempts begun in a day, of every release, that an automatic one may begin beside
KEPT = 8  # how many releases' tries are kept: the newest tried
LOST_SECONDS = 20 * 60.0  # an attempt whose worker has not beaten for this long is lost (``believed``)
# Unless the process that works on the attempt still holds its lock (``alive``): one file an attempt, in the state
# folder, named by its ``at`` in milliseconds, held by the trigger through uv's build (``_beating``), then by the worker
# for its life (``auto_update_helper.Beat``). The system lets a lock go the moment its process ends, however it ends,
# while a computer asleep holds the beat back: woken, the record's beat is as old as the sleep was long until the
# worker's next, up to a minute later, and the attempt is underway still where its lock is held. A worker of a release
# before this one holds none, and is judged by its beat alone.
ALIVE = "auto-update-alive-{at}.lock"
_ALIVE = re.compile(r"auto-update-alive-\d+\.lock")
# Nor is one believed underway this long after it began switching (its ``switched``; one kept before it named none:
# its begin), whatever its beat says. One that waits for nothing to be in use (``WAITING``) has no such bound: it waits
# as long as a page is in view or a command runs, and beats meanwhile.
LONGEST_SECONDS = 6 * HOUR
RETRY_SECONDS = HOUR  # how long an attempt a release before the beat kept is believed underway
# What the record names as the release of a typed update begun with no answer from PyPI, until uv has built it.
LATEST = "latest"
# What uv is asked for, always: the newest release, for the worker's environment in its cache (``build``: ``@latest``
# has uv look again, where a bare name would take what it built before) and for the upgrade (``UPGRADE``: uv's tool
# and pip take the newest the name allows).
NEWEST, UPGRADE = "cad@latest", "cad"
# How long uv may take to upgrade cad (``auto_update_helper``).
UPGRADE_SECONDS = 900.0
# Who makes a global install of cad (``global_install``), as its count names it (``analytics.UPDATE_INSTALLERS``,
# which also keeps the pipx that 0.11.12 to 0.11.18 updated).
INSTALLER = "uv"
# The worker's entry: ``python -P -m <HELPER> <told>``, run by uv from the release it updates to (``from_cache``). A
# contract every later release keeps: an older release starts a newer one's worker by it, and hands it ``told``
# (``helper_command``), of which a worker may use any key and must need none an installed release does not send.
HELPER = "cad_server._internal.auto_update_helper"
# One update begun at a time in a process (``begin``).
_BEGIN = threading.Lock()
# What the worker's environment leaves out: anything that would point its Python, or what it runs, elsewhere.
_UNSET = ("PYTHONPATH", "PYTHONHOME", "PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__", "VIRTUAL_ENV")


def release(text: Any) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", text) if isinstance(text, str) else None
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def newer(theirs: Any, mine: Any) -> bool:
    """Whether release ``theirs`` is later than ``mine``; False where either is no plain ``X.Y.Z``."""
    a, b = release(theirs), release(mine)
    return a is not None and b is not None and a > b


def choose(known: Any, version: str) -> str | None:
    """The release an answer in the shape PyPI is kept in (``known``: ``{"latest"}``, ``updates.feed``'s or
    ``updates.pypi``'s) calls an update for, from release ``version``: its ``latest`` where that is newer, or None.
    Never an older release. A sign that there is something to take: what is installed is uv's to find (``build``)."""
    latest = known.get("latest") if isinstance(known, dict) else None
    return latest if newer(latest, version) else None


def _data() -> Path:
    from cad._state.places import state_dir

    return state_dir()


def _version() -> str:
    from cad import __version__

    return __version__

# --- the switches -----------------------------------------------------------------------------------------------------


def _section(name: str, path: Path | None) -> dict[str, Any]:
    try:
        kept = json.loads(read_text_atomic(path or _data() / "settings.json")).get(name)
    except (OSError, ValueError, AttributeError):
        kept = None
    return kept if isinstance(kept, dict) else {}


# Where 0.10.0 to 0.11.11 kept the person's choice of automatic updates: ``{"updates": {"automatic": false}}`` once they
# turned them off. Read, never written or removed.
EARLIER_SECTION, EARLIER_KEY = "updates", "automatic"


def switches(path: Path | None = None) -> dict[str, Any]:
    """``{"on"}``, whether cad updates itself: what ``auto_update.on`` keeps, where it keeps true or false; where it
    keeps neither, off where the choice of 0.10.0 to 0.11.11 (``updates.automatic``) is false -- then ``"earlier":
    true`` too --, else on (absent, or unreadable: on)."""
    kept = _section(SECTION, path).get("on")
    if isinstance(kept, bool):
        return {"on": kept}
    if _section(EARLIER_SECTION, path).get(EARLIER_KEY) is False:
        return {"on": False, "earlier": True}
    return {"on": True}


def change(on: bool) -> dict[str, Any]:
    """The switch changed under the state folder's lock (``settings.update_section``). ``OSError`` where it cannot be
    written."""
    from cad._state.settings import update_section

    update_section(SECTION, lambda kept: {**kept, "on": on})
    return switches()


def plugin_switch(path: Path | None = None) -> bool:
    """Whether the server runs ``cad plugin install`` once where cad is newer than the release it is up to date for
    (``plugin_catch_up``): off unless ``true`` is kept."""
    return _section(PLUGIN_SECTION, path).get("auto_update") is True


def change_plugin(on: bool, release: str | None = None, *, note: bool = True) -> bool:
    """``plugin.auto_update`` changed under the state folder's lock; turned on, the plugin is taken as up to date for
    ``release``, the cad that turned it on (this one's by default: ``plugin_catch_up.noted``) -- unless ``note`` is
    false: turned on by the hosted install command whose plugin step did not go well for every app it found (it ended
    non-zero, or an app failed: ``plugin_catch_up.FAILED_ENV``), or by a cad that is no global install, which takes
    nothing as up to date. ``OSError`` where it cannot be written."""
    from cad._state.settings import update_section

    update_section(PLUGIN_SECTION, lambda kept: {**kept, "auto_update": on})
    if on and note:
        from cad._update import plugin_catch_up

        plugin_catch_up.noted(release)
    return plugin_switch()


# --- what this cad is: a global install ------------------------------------------------------------------------------


def tool_command(tool: Path, windows: bool = os.name == "nt") -> Path:
    """The ``cad`` command of the environment ``tool``, its own (``Scripts/cad.exe``, ``bin/cad``): the one cad's
    update worker runs (``helper_command``)."""
    return tool / ("Scripts/cad.exe" if windows else "bin/cad")


def uv_tool(prefix: str | None = None) -> Path | None:
    """The environment of the uv tool ``cad`` this process runs from: ``prefix`` (``sys.prefix``) where uv's receipt
    there names ``cad`` first; else None."""
    import tomllib

    folder = Path(prefix or sys.prefix)
    try:
        requirements = tomllib.loads((folder / "uv-receipt.toml").read_text(encoding="utf-8"))["tool"]["requirements"]
        first = requirements[0]
        name = first.get("name") if isinstance(first, dict) else re.split(r"[\s\[<>=!~;@]", str(first))[0]
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None
    return folder if str(name).lower() == "cad" else None


@dataclass(frozen=True)
class Global:
    """A global install of cad: its environment and the person's uv (``base.find_uv``; None where there is none:
    then it cannot update)."""

    prefix: Path
    uv: str | None

    @property
    def launcher(self) -> Path:
        """The environment's own ``cad`` command."""
        return tool_command(self.prefix)


def global_install(prefix: str | None = None) -> Global | None:
    """This process's cad (``prefix``: ``sys.prefix``) as a global install, or None where ``uv tool install`` did not
    make its environment (pipx, pip into a project's Python, a ``uvx`` run from uv's cache, a development checkout)."""
    folder = Path(prefix or sys.prefix)
    return Global(folder, find_uv()) if uv_tool(str(folder)) is not None else None


def find_uv() -> str | None:
    """The person's uv (``base.find_uv``), or None where there is none."""
    from cad._envs.base import Refused, find_uv as found

    try:
        return found()
    except Refused:
        return None


def site_packages(prefix: str | os.PathLike[str] | None = None) -> list[Path]:
    """The packages folders of the environment at ``prefix`` (``sys.prefix``): ``Lib/site-packages`` on Windows,
    ``lib/python*/site-packages`` elsewhere."""
    folder = Path(prefix or sys.prefix)
    return [found for pattern in ("Lib/site-packages", "lib/python*/site-packages") for found in sorted(folder.glob(pattern))]


def holds(folder: str | os.PathLike[str], *, whole: bool = True) -> str | None:
    """The newest release of cad the packages folder ``folder`` holds whole: a ``cad-<release>.dist-info`` with its
    ``RECORD`` and ``METADATA`` (an install stopped midway leaves one with neither; ``whole`` false: any, by its name
    alone); None where it holds none."""
    found = []
    for path in Path(folder).glob("cad-*.dist-info"):
        numbers = release(path.name[len("cad-"):-len(".dist-info")])
        if numbers is not None and (not whole or (path / "RECORD").is_file() and (path / "METADATA").is_file()):
            found.append(numbers)
    return ".".join(map(str, max(found))) if found else None


def installed(prefix: str | os.PathLike[str] | None = None, *, whole: bool = True) -> str | None:
    """The release of cad the environment at ``prefix`` (``sys.prefix``) holds now, as its packages folder says
    (``holds``; ``whole`` false: one an install left half made too), whatever release this process runs: a process
    started before an update runs the release before it. None where it holds none."""
    found = [held for folder in site_packages(prefix) if (held := holds(folder, whole=whole)) is not None]
    return max(found, key=release) if found else None


def _said(command: list[str], timeout: float, *, whole: bool = False) -> str | None:
    """The last line ``command`` printed (``whole``: all it printed) where it ended 0, run with no window in an
    environment that points at nothing of this one; else None."""
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout,
                          env={name: value for name, value in os.environ.items() if name not in _UNSET},
                          creationflags=0x08000000 if os.name == "nt" else 0)  # CREATE_NO_WINDOW
    lines = [line.strip() for line in done.stdout.splitlines() if line.strip()]
    return (done.stdout if whole else lines[-1]) if done.returncode == 0 and lines else None


def installed_tool(uv: str | None = None, *, timeout: float = 30.0) -> Path | None:
    """The environment of the global ``cad`` installed on this computer, wherever this process runs from (uvx's cache,
    say): where uv says its tools are (``uv tool dir``, which reads ``UV_TOOL_DIR`` as every uv command does), the
    person's uv (``find_uv``), and uv's receipt there names ``cad`` (``uv_tool``), only where its own ``cad`` command
    is there (``tool_command``). None where uv names none, or cannot be asked. Never raises."""
    try:
        uv = uv or find_uv()
        if uv is None:
            return None
        folder = _said([uv, "tool", "dir"], timeout)
        tool = Path(folder) / "cad" if folder else None
        return tool if tool is not None and uv_tool(str(tool)) is not None and tool_command(tool).is_file() else None
    except Exception:  # noqa: BLE001 - a uv that cannot answer: no uv tool found
        return None


def tool_bin(install: Global | None = None, timeout: float = 30.0) -> Path | None:
    """The bin folder of the global install ``install`` (this cad's by default), where uv puts cad's command (``uv tool
    dir --bin``, which reads ``UV_TOOL_BIN_DIR`` as every uv command does); None where it cannot say. Never raises."""
    try:
        install = install or global_install()
        said = _said([install.uv, "tool", "dir", "--bin"], timeout) if install is not None and install.uv else None
    except Exception:  # noqa: BLE001 - a uv that cannot answer names no folder
        return None
    return Path(said) if said else None


def tidy(windows: bool = os.name == "nt") -> list[str]:
    """On Windows, for a global install: each ``cad.exe`` cad's update moved aside (``auto_update_helper.ASIDE``) and
    could not remove then, as a process still ran it, removed where none does now: uv's bin folder's (``tool_bin``)
    and the environment's own ``Scripts`` folder's. The paths removed. Elsewhere nothing. Never raises."""
    tool = uv_tool() if windows else None
    if tool is None:
        return []
    from cad._update.updater import ASIDE

    removed: list[str] = []
    folders = [folder for folder in (tool_bin(), tool / "Scripts") if folder is not None]
    for path in sorted(path for folder in folders for path in folder.glob(ASIDE.format(pid="*"))):
        try:
            path.unlink()
            removed.append(str(path))
        except OSError:
            continue  # still running: the next tidying
    return removed


# --- the last attempt -------------------------------------------------------------------------------------------------


class Unreadable(OSError):
    """A file that is there but could not be read, though it was tried for about a second (``_read``): on Windows, one
    another process holds open as it replaces it. Not the same as no file."""


def _read(path: Path) -> Any:
    """The JSON kept in ``path``; None where there is no file, or it holds none (a file no release wrote), or it
    cannot be opened for a reason that will not pass. Where the read is refused (``PermissionError``: on Windows, a
    sharing violation or access denied while another process replaces the file, ``_keep``) it is read again for about
    a second (``atomic_replace.read_text_atomic``); ``Unreadable`` where it is refused still."""
    try:
        return json.loads(read_text_atomic(path))
    except PermissionError as error:
        raise Unreadable(f"{path} cannot be read now: {error}") from error
    except (OSError, ValueError):
        return None


def last(path: Path | None = None, *, strict: bool = False) -> dict[str, Any] | None:
    """The last attempt (``{"release", "from", "at", "outcome", ...}``), or None where there is none. A record that
    cannot be read just now (``Unreadable``, after a second of tries) is none too, or, ``strict``, raises it: a
    reader that begins something on finding none (``_claim``) must not take it for none."""
    try:
        found = _read(path or _data() / RECORD)
    except Unreadable:
        if strict:
            raise
        return None
    ok = isinstance(found, dict) and isinstance(found.get("release"), str) and isinstance(found.get("at"), (int, float))
    return found if ok else None


def _wanted(found: dict[str, Any]) -> Any:
    """The release an attempt was for (``wanted``; a record kept before it named one: its ``release``)."""
    return found.get("wanted", found.get("release"))


def _time(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _count(value: Any) -> int:
    """A count of tries as kept: a whole number from 0; anything else (null, a string, a float, a bool) 0, never
    raising, so a record no release wrote never stops an update."""
    return value if type(value) is int and value >= 0 else 0


def tries(now: float | None = None, *, strict: bool = False) -> dict[str, Any]:
    """The tries (``TRIED``): ``tried``, each release's automatic tries by the release they were for (``{release:
    {"tries", "first", "at", "cause"}}``: how many, when the first and the last began, why the last did not install
    it), the ``KEPT`` newest; ``recent``, when each attempt of the last ``DAY`` began, of every release, typed ones too;
    and ``seen``, the last attempt they count. The last attempt (``RECORD``) is counted in where they do not count it
    yet: one a release before them began, which keeps none of them, by the tries its record names (``_counted``). Kept
    by release and apart from the record, which every release writes whole: a server of another release, an earlier
    one too, never sets a release's count back. Where the tries or the record cannot be read just now
    (``Unreadable``) they count as none, or, ``strict``, it raises. Never raises otherwise."""
    now = time.time() if now is None else now
    try:
        kept = _read(_data() / TRIED)
    except Unreadable:
        if strict:
            raise
        kept = None
    kept = kept if isinstance(kept, dict) else {}
    tried = kept.get("tried") if isinstance(kept.get("tried"), dict) else {}
    found = {"tried": {name: {"tries": _count(entry.get("tries")),
                              **{key: entry[key] for key in ("first", "at") if _time(entry.get(key))},
                              **({"cause": entry["cause"]} if isinstance(entry.get("cause"), str) else {})}
                       for name, entry in tried.items() if isinstance(name, str) and isinstance(entry, dict)},
             "recent": [at for at in kept.get("recent") or () if _time(at)] if isinstance(kept.get("recent"), list)
             else [], "seen": kept.get("seen") if _time(kept.get("seen")) else None}
    return _counted(found, last(strict=strict), now)


def _counted(book: dict[str, Any], found: dict[str, Any] | None, now: float) -> dict[str, Any]:
    """``book`` (``tries``) with the attempt ``found`` (the record) counted in where it is not yet (its ``at`` is not
    ``seen``): its begin among the ``recent``, and, where it was automatic, its release's tries -- one more than kept,
    or the record's own count where that is more (a release before kept them there alone) --; the record's cause the
    last try's where it is that try, and one that holds the release back (``HELD_BACK``) that release's whoever asked
    (a person's own update that ended so holds the release back from the automatic one as an automatic try does:
    ``given_up``); then the ``recent`` of the last ``DAY`` alone (a clock set back counts as long ago)."""
    wanted = _wanted(found) if found is not None else None
    if found is not None and isinstance(wanted, str):
        at, entry = found["at"], book["tried"].get(wanted)
        if at != book["seen"]:
            book["recent"].append(at)
            if found.get("asked") is not True:
                before = entry or {}
                entry = book["tried"][wanted] = {
                    "tries": max(before.get("tries", 0) + 1, _count(found.get("tries", 1))),
                    "first": before.get("first", at), "at": at}
            book["seen"] = at
        if entry is not None and entry.get("at") == at:
            word = cause(found, now)
            if word is not None:
                entry["cause"] = word
        elif found.get("cause") in HELD_BACK:
            # A person's own update, which spends no try, showed it too: the release's server does not start here, or
            # this install does not take it.
            book["tried"][wanted] = {**(entry or {"tries": 0, "first": at, "at": at}), "cause": found["cause"]}
    book["recent"] = sorted(at for at in book["recent"] if 0 <= now - at < DAY)
    return book


def next_try(wanted: str, book: dict[str, Any], now: float) -> float | None:
    """When an automatic try of ``wanted`` may begin by the schedule (``book``: ``tries``), or None: now. After its
    ``n``-th try a release waits ``min(2 ** (n - 1), WAIT_HOURS)`` hours from that try's begin -- 1, 2, 4, 8, 16, then
    24 --, and is never given up on; and no automatic attempt begins where ``DAILY`` began in the last ``DAY``, of
    whatever release, typed or not. A clock set back counts as long ago."""
    later = []
    entry = book["tried"].get(wanted) or {}
    if entry.get("tries", 0) >= 1 and _time(entry.get("at")):
        wait = min(2 ** min(entry["tries"] - 1, 5), WAIT_HOURS) * HOUR
        if 0 <= now - entry["at"] < wait:
            later.append(entry["at"] + wait)
    if len(book["recent"]) >= DAILY:
        later.append(book["recent"][-DAILY] + DAY)
    return max(later) if later else None


def _kept(book: dict[str, Any]) -> dict[str, Any]:
    """``book`` as it is written: the ``KEPT`` releases tried last."""
    newest = sorted(book["tried"].items(), key=lambda item: item[1].get("at", 0.0), reverse=True)[:KEPT]
    return {**book, "tried": dict(newest)}


# --- the check and its trigger ----------------------------------------------------------------------------------------


def due(*, fetch: bool = False, now: float | None = None) -> str | None:
    """The release an update is due for now (``choose``), or None (see the module); one due that cannot begin (``blocked``) counted
    once for its release (``_blocked``). ``fetch``: the feed read first where an hour has passed (``updates.feed``; never for an update that cannot begin);
    else the feed as last read. Never raises."""
    try:
        found = global_install()
        if not switches()["on"] or found is None:
            return None
        from cad._update import newest as updates

        if not updates.checking():
            return None
        stuck = blocked(found)
        chosen = choose(updates.feed(fetch=fetch and stuck is None), _version())
        now = time.time() if now is None else now
        if chosen is None or underway(now) is not None or stale(chosen):
            return None
        book = tries(now)
        if next_try(chosen, book, now) is not None or given_up(chosen, book):
            return None
        if stuck is not None:
            _blocked(found, chosen, stuck, now)
            return None
        return chosen
    except Exception:  # noqa: BLE001 - a check that cannot be made is no update
        return None


# The causes that hold a release back from the automatic update (``given_up``): its server did not start, and the
# release before runs again; uv's record of the install keeps cad from it (``holds_back``).
HELD_BACK = ("start_failed", "held")


def given_up(wanted: str, book: dict[str, Any]) -> bool:
    """Whether an attempt at ``wanted`` (``book``: ``tries``), its last automatic try or a person's own update since,
    ended with a cause that holds it back (``HELD_BACK``): it is not tried again by itself, only by ``cad update``
    (see the module)."""
    return (book["tried"].get(wanted) or {}).get("cause") in HELD_BACK


def _blocked(found: Global, wanted: str, word: str, now: float) -> None:
    """An update to ``wanted`` due, that cannot begin for the global install ``found`` (``word``: ``blocked``'s cause),
    counted once for that release and the one that runs (``BLOCKED`` names the last such pair, kept under the state
    folder's lock before it is counted): the ``update`` event ``blocked``, no try made."""
    from cad._state.file_lock import state

    folder, version = _data(), _version()
    path = folder / BLOCKED
    said = {"from": version, "wanted": wanted}

    def counted() -> bool:
        try:
            kept = json.loads(read_text_atomic(path))
        except (OSError, ValueError):
            return False
        return isinstance(kept, dict) and {name: kept.get(name) for name in said} == said

    if counted():
        return
    folder.mkdir(parents=True, exist_ok=True)
    with state(folder):
        if counted():
            return
        _keep(path, {**said, "cause": word, "at": now})
    from cad._telemetry import recorder as analytics

    analytics.update(earlier=version, outcome="blocked", tries=0, installer=INSTALLER, asked=False, cause=word)


def stale(wanted: str) -> bool:
    """Whether this server is older than what its own environment holds now (``installed``), which is ``wanted`` or
    newer: another update, or one by hand, got there after it started. No update is due for it and no try is spent:
    the server wants restarting, which ``cad server start`` does, as ``cad doctor`` says."""
    held, mine, want = release(installed()), release(_version()), release(wanted)
    return held is not None and mine is not None and held > mine and (want is None or held >= want)


def blocked(found: Global) -> str | None:
    """Why no update can begin for the global install ``found``, as a cause (``SAID``): ``pinned``, the person pinned
    cad to its release (``pinned``); ``no_installer``, no uv is found. None where one can."""
    if pinned(found.prefix):
        return "pinned"
    return "no_installer" if found.uv is None else None


def pinned(prefix: str | os.PathLike[str] | None = None) -> bool:
    """Whether the person pinned the global install at ``prefix`` (``sys.prefix``) to its release, so uv keeps it
    there: uv's receipt's requirement an exact one (``==``, ``===``), as a person's own ``uv tool install cad==X``
    writes it (cad's installers write none, ``<N`` or ``>=X,<N``, and an update leaves the receipt as it is), which
    every upgrade to another release fails on. Never raises."""
    import tomllib

    folder = Path(prefix or sys.prefix)
    try:
        first = tomllib.loads((folder / "uv-receipt.toml").read_text(encoding="utf-8"))["tool"]["requirements"][0]
        specifier = first.get("specifier", "") if isinstance(first, dict) else str(first)[3:]
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return False
    return "==" in str(specifier)


# cad's own entries in uv's cache, removed where a person asks (``tidy_cache``, ``cad cache prune``): how long uv is
# given. It waits while any other uv process is alive (a ``uv run``, an app's ``uvx`` server line), and is never
# forced: what uv protects is another uv's install.
CACHE_SECONDS = 20.0
CLEANED, BUSY, LINKED = "cleaned", "busy", "linked"  # what ``tidy_cache`` came to


def _linked(prefix: str | os.PathLike[str]) -> bool:
    """Whether cad's installed files in the environment at ``prefix`` are symbolic links (uv's link mode ``symlink``,
    a person's own setting): they point into uv's cache, and cleaning it would take cad with it."""
    return any((folder / "cad" / "__init__.py").is_symlink() for folder in site_packages(prefix))


def tidy_cache(timeout: float = CACHE_SECONDS) -> str | None:
    """cad's own entries removed from uv's cache: ``uv cache clean cad``, uv's own command for one package, where a
    person asks (``cad cache prune``). Every update leaves the release before unpacked there (about 15 MB), which
    nothing uses again; the release installed costs nothing there, its files the same ones the install links to. uv
    has no command for past releases alone, so the installed one's entry goes too, and uv fetches cad's wheel again
    where a later environment needs it.

    Never by itself: uv's cache is the person's, shared with everything else uv installs, and uv waits for every other
    uv process to end before it cleans. Only for a global install with a uv to ask; never where cad's installed files
    are links into the cache (``LINKED``). uv is given ``timeout`` seconds and stopped where it has not begun
    (``BUSY``). ``CLEANED`` where it was done; None where there was nothing to ask or uv failed. Never raises."""
    try:
        found = global_install()
        if found is None or found.uv is None:
            return None
        from cad._envs import base

        try:
            made = base.ensure(make=False)
        except Exception:  # noqa: BLE001 - an environment that cannot be told is none made
            made = None
        if any(_linked(env) for env in {str(found.prefix), *([made.prefix] if made is not None else [])}):
            return LINKED
        try:
            done = subprocess.run([found.uv, "cache", "clean", "cad"], stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=timeout,
                                  env={name: value for name, value in os.environ.items() if name not in _UNSET},
                                  creationflags=0x08000000 if os.name == "nt" else 0)  # CREATE_NO_WINDOW
        except subprocess.TimeoutExpired:
            return BUSY
        return CLEANED if done.returncode == 0 else None
    except Exception:  # noqa: BLE001 - a tidying never fails what asked for it
        return None


# A range that only caps cad's major, as cad's own earlier tools wrote it in uv's receipt (``capped``): ``<N``, with
# or without ``>=X.Y.Z`` before it.
_CAP = re.compile(r"(>=\d+(\.\d+)*,)?<\d+")


def capped(prefix: str | os.PathLike[str] | None = None) -> bool:
    """Whether uv's receipt of the global install at ``prefix`` (``sys.prefix``) holds cad below a major and nothing
    else: ``cad<N`` (the bridge of 0.11.12 to 0.11.18 and their repair wrote it) or ``cad>=X.Y.Z,<N`` (their update
    did), ``N`` a whole major. cad holds no major back any more, and ``uv tool upgrade cad`` keeps to uv's record, so
    where such a range is all that keeps the newest release out, the worker installs cad over the record in place,
    which writes ``cad`` alone (``auto_update_helper.uncapping``). Any other range is the person's own, and kept.
    Never raises."""
    import tomllib

    try:
        first = tomllib.loads((Path(prefix or sys.prefix) / "uv-receipt.toml").read_text(
            encoding="utf-8"))["tool"]["requirements"][0]
        name = first.get("name") if isinstance(first, dict) else re.split(r"[\s\[<>=!~;@]", str(first))[0]
        specifier = first.get("specifier", "") if isinstance(first, dict) else str(first)[len(str(name)):]
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return False
    clauses = sorted("".join(str(specifier).split()).split(","), reverse=True)  # ``>=`` before ``<``
    return str(name).lower() == "cad" and _CAP.fullmatch(",".join(clauses)) is not None


# One clause of a version specifier on plain release numbers (``holds_back``): its operator, the release, and ``.*``.
_CLAUSE = re.compile(r"(~=|==|!=|<=|>=|<|>)(\d+(?:\.\d+)*)(\.\*)?")


def _admits(clause: str, target: tuple[int, ...]) -> bool | None:
    """Whether the specifier clause ``clause`` lets release ``target`` in, by the rules of Python's version specifiers
    for plain release numbers; None for a clause of any other form (a pre-release, a local version, ``===``)."""
    found = _CLAUSE.fullmatch(clause)
    if found is None:
        return None
    op, wild = found[1], found[3] is not None
    named = tuple(int(part) for part in found[2].split("."))
    if wild and op not in ("==", "!="):
        return None
    if wild:
        prefix = (target + (0,) * len(named))[:len(named)]
        return (prefix == named) == (op == "==")
    if op == "~=":
        if len(named) < 2:
            return None
        return _admits(f">={found[2]}", target) and target[:len(named) - 1] == named[:-1]
    width = max(len(named), len(target))
    mine, theirs = target + (0,) * (width - len(target)), named + (0,) * (width - len(named))
    return {"==": mine == theirs, "!=": mine != theirs, "<": mine < theirs, "<=": mine <= theirs,
            ">": mine > theirs, ">=": mine >= theirs}[op]


def holds_back(prefix: str | os.PathLike[str] | None, target: str | None) -> str | None:
    """The requirement in uv's receipt of the global install at ``prefix`` that keeps cad from release ``target``, as
    uv's record of the install names it (``cad<0.12``, a range a person set; ``cad==0.11.18``, a pin an earlier
    release's update did not refuse): ``uv tool upgrade cad`` keeps to it, so it would take nothing, and the worker
    knows that before it stops anything. None where the requirement lets ``target`` in, where it is cad's own cap of a
    major (``capped``: the worker replaces it), where it cannot be read here (a clause past plain release numbers, or
    no receipt: the upgrade finds out), or ``target`` is no release. Never raises."""
    import tomllib

    want = release(target)
    if want is None or capped(prefix):
        return None
    try:
        first = tomllib.loads((Path(prefix or sys.prefix) / "uv-receipt.toml").read_text(
            encoding="utf-8"))["tool"]["requirements"][0]
        name, specifier = first["name"], first.get("specifier", "")
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None
    if not isinstance(name, str) or name.lower() != "cad" or not isinstance(specifier, str) or not specifier.strip():
        return None
    clauses = "".join(specifier.split()).split(",")
    admitted = [_admits(clause, want) for clause in clauses]
    if None in admitted or all(admitted):
        return None
    return f"cad{','.join(clauses)}"


def helper_command(target: str | None, *, now: float, version: str, record: str, install: Global, tries: int = 1,
                   asked: bool = False, start: bool = True, wanted: str | None = None,
                   log: str | None = None, python: str = "python",
                   spare: list[int] | None = None) -> list[str]:
    """The worker's entry (``HELPER``): ``python`` (the one of the environment uv runs it from: ``from_cache``; the
    bridge's, the installed environment's own, ``cli.setup.move``), the worker as a module, and its one argument,
    ``told``: ``target``, the release the update is for -- the one uv built, the worker's own; the bridge's, the one
    installed already: an environment that holds it or a newer one is left as it is --, the global
    install ``install``'s environment, its ``cad`` command and its uv; ``wanted``, the release
    the attempt is counted for (``target`` or ``LATEST`` by default), ``tries``, ``asked`` (a typed update), ``start`` (whether
    a server is wanted at the end though none runs now), ``spare`` (on Windows, the processes the switch leaves
    running: ``spared``), ``record`` and ``log``, the files it keeps the attempt and each command in."""
    told = {"record": record, "log": log, "from": version, "at": now, "tries": tries,
            "wanted": wanted or target or LATEST, "asked": asked, "start": start, "target": target,
            "prefix": str(install.prefix),
            "cad": str(tool_command(install.prefix)), "uv": install.uv, "spare": spare or []}
    return [python, "-P", "-m", HELPER, json.dumps(told)]


def from_cache(uv: str, wanted: str, *command: str) -> list[str]:
    """``command`` run by uv from an environment of ``wanted`` (a requirement) in its cache, isolated from the uv tool
    ``cad`` installed (which uv would reuse where it holds the release asked for), on a Python uv manages
    (``--managed-python``: never whatever interpreter an app's PATH finds first), with the person's own uv settings,
    as the update installs by them. No version of Python is named: every release after this one is started by this
    line, and one named here is one it could never leave. uv takes a Python the release's own ``requires-python``
    admits, and fetches one where it has none (measured, uv 0.11: a release that needs a newer Python than the one
    installed gets it; with a version named the same release is refused as unsatisfiable)."""
    return [uv, "tool", "run", "--isolated", "--managed-python", "--from", wanted, *command]


def build(uv: str, timeout: float = UPGRADE_SECONDS) -> tuple[str | None, int | None, str]:
    """uv's environment of the newest cad (``NEWEST``) built in its cache, as the worker runs from it
    (``from_cache``), and asked its release (``cad --version``, which every release answers): ``(that release or None,
    uv's exit status, all it printed)``, the status None where uv could not run or did not end within ``timeout``. The
    newest is uv's to say: by the person's index and settings, never a release yanked. Run with no window, in the
    worker's environment (``environ``)."""
    command = from_cache(uv, NEWEST, "cad", "--version")
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout, env=environ(),
                              creationflags=0x08000000 if os.name == "nt" else 0)  # CREATE_NO_WINDOW
    except (OSError, subprocess.SubprocessError) as error:
        return None, None, f"{type(error).__name__}: {error}"
    lines = [line.strip() for line in (done.stdout or "").splitlines() if line.strip()]
    found = re.fullmatch(r"cad (\d+\.\d+\.\d+)", lines[-1]) if done.returncode == 0 and lines else None
    return (found[1] if found else None), done.returncode, done.stdout or ""


def _unbuilt(kept: dict[str, Any], line: list[str], uv: str,
             found: tuple[str | None, int | None, str], seconds: float) -> dict[str, Any]:
    """The attempt ``kept`` ended where uv's build of the newest cad (``build``'s ``found``, in ``seconds``) gave no
    worker to run, nothing touched, the release before running on (``restored``). Where uv could not build it:
    ``failed``, with uv's cause (``auto_update_helper.cause_of``) and its first error (``auto_update_helper.why``).
    Where the newest release uv finds is no newer than this one (PyPI named one uv does not take: yanked since, hidden
    by a setting of uv's, not on the person's index yet): ``current``, this release its ``release``. Written to the
    log, and to the record over the attempt as the record holds it by then (``_amend``: a person's ask that joined it
    during the build stays in what it ended as); ``{}``, nothing written, where the record is another attempt's by
    then."""
    from cad._update import updater as helper

    named, code, said = found
    log = helper.Log(str(_data() / LOG))
    log.begin(json.loads(line[-1]))
    log.ran(from_cache(uv, NEWEST, "cad", "--version"), code, seconds, said)

    def end(kept: dict[str, Any]) -> dict[str, Any]:
        ended = {**{name: value for name, value in kept.items() if name not in ("phase", "beat")},
                 "ended": time.time(), "restored": True}
        if named is None:
            ended.update(outcome="failed",
                         cause=helper.cause_of(1 if code == 0 else code, said, log),  # 0: no release named
                         detail=f"uv could not build the newest cad to update to, and nothing was changed: "
                                f"{helper.why(said) or 'uv said nothing'}")
        else:
            ended.pop("restored")
            ended.update(outcome="current", release=kept["from"], start=False,
                         detail=f"cad {kept['from']} is the newest release uv finds (it built cad {named})")
        return ended

    ended = _amend(_data() / RECORD, kept, end)
    log.end(ended if ended is not None else end(kept))
    return ended if ended is not None else {}


def _beating(record: Path, kept: dict[str, Any]) -> Any:
    """The attempt ``kept`` marked as still underway every minute while this process works on it, before any worker
    runs (uv's build of the newest cad can take minutes on a slow connection): the worker's own beat
    (``auto_update_helper.Beat``), over the attempt's record, with the attempt's lock held as the worker holds it
    (``alive``). Its ``stop()`` ends both, before the worker starts."""
    from cad._update import updater as helper

    return helper.Beat({"record": str(record), "at": kept["at"]})


def spared(waiting: int | None = None) -> list[int]:
    """On Windows, the processes the switch must leave running though they run from the environment: this one, which
    starts the worker, and ``waiting``, the ``cad update`` that waits on it, each with the processes that started it
    (a ``cad.exe`` and the environment's ``python.exe`` launch the Python under them, and ending either ends it), as
    they are now: the worker cannot ask after this process ends (``auto_update_helper.lineage``). They leave the
    environment before it is installed again whole (``auto_update_helper.reinstall``). Elsewhere none. Never
    raises."""
    if os.name != "nt":
        return []
    try:
        from cad._update import updater as helper

        table = helper.Windows().processes()
        return sorted(set().union(*(helper.lineage(pid, table) for pid in (os.getpid(), waiting) if pid)))
    except Exception:  # noqa: BLE001 - the rest is stopped
        return [os.getpid(), *([waiting] if waiting else [])]


def environ() -> dict[str, str]:
    """The worker's environment: this process's, less what would point its Python elsewhere (``_UNSET``). The state
    folder's variables stay: what the worker runs must find the same one."""
    return {name: value for name, value in os.environ.items() if name not in _UNSET}


BEGUN, UNDERWAY, NOT_YET = "begun", "underway", "not yet"  # what starting an update found (``_claim``)
# The phases of an attempt underway, as its record keeps them: ``WAITING`` from its claim until nothing is in use
# (uv's build, then the worker's wait: ``auto_update_helper.quiet``), ``SWITCHING`` while the worker switches releases,
# ``REPAIRING`` while it installs cad again whole. Releases before this one read the last two alone, and wrote
# ``SWITCHING`` from the claim.
WAITING, SWITCHING, REPAIRING = "waiting", "switching", "repairing"


def _claim(*, release: str, wanted: str, version: str, automatic: bool) -> tuple[str, dict[str, Any]]:
    """Starting an update, one step across processes, under the state folder's lock (see the module's trigger), in
    this order. Where an attempt is underway, of whatever release (``underway``), ``(UNDERWAY, that attempt)``, marked
    ``asked`` first where a person asks (not ``automatic``): its worker then waits for no page in view. Else,
    for an automatic update whose ``wanted`` is not to be tried now (``next_try``, ``given_up``: another process began
    one since the check), ``(NOT_YET, {})``, as where the record or the tries cannot be read just now (``Unreadable``: on Windows, another
    process is replacing it, and one that cannot be seen is not known to be none, so nothing is begun); else the attempt before counted where it was not, as it stands (``event``,
    ``wait`` false: this one takes its place in the record), and this one kept as underway,
    its worker's first beat its begin, in its ``WAITING`` phase: ``(BEGUN, this attempt)``, and in the tries (``TRIED``) among the day's attempts
    and, automatic, as one more try of ``wanted`` (a typed one spends none: its record's ``tries`` is the try it would
    be). The record is written first: where the tries are not, they count it from the record (``tries``). The time is
    read once the lock is held: read before, a process that waited for the lock would find the attempt the other began
    later than its own now, which ``underway`` takes for a clock set back, and begin a second. The count is sent once
    the lock is let go. ``OSError`` where the record cannot be written."""
    from cad._state.file_lock import state

    folder = _data()
    folder.mkdir(parents=True, exist_ok=True)
    counted: Any = None
    with state(folder):
        now = time.time()
        try:
            found = underway(now, strict=True)
        except Unreadable:
            return NOT_YET, {}
        if found is not None:
            if not automatic and found.get("asked") is not True:
                found = {**found, "asked": True}
                try:
                    _keep(folder / RECORD, found)
                except OSError:
                    pass  # joined all the same: its worker waits for the pages as it did
            return UNDERWAY, found
        try:
            book, before = tries(now, strict=True), last(strict=True)
        except Unreadable:
            return NOT_YET, {}
        if automatic and (next_try(wanted, book, now) is not None or given_up(wanted, book)):
            return NOT_YET, {}
        if before is not None and not before.get("reported"):
            counted = event(before, wait=False)
        _unheld(folder)
        entry = book["tried"].get(wanted) or {}
        count = entry.get("tries", 0) + 1
        kept = {"release": release, "wanted": wanted, "from": version, "at": now, "tries": count, "beat": now,
                "outcome": "underway", "phase": WAITING, "asked": not automatic}
        _keep(folder / RECORD, kept)
        if automatic:
            book["tried"][wanted] = {"tries": count, "first": entry.get("first", now), "at": now}
        book["recent"].append(now)
        try:
            _keep(folder / TRIED, _kept({**book, "seen": now}))
        except OSError:
            pass  # counted from the record by the next that reads them
    if isinstance(counted, dict):
        try:
            from cad._telemetry import recorder as analytics

            analytics.update(**counted)
        except Exception:  # noqa: BLE001 - a count never fails the update
            pass
    return BEGUN, kept


def _start(wanted: str | None, *, automatic: bool, start: bool,
           waiting: int | None = None) -> tuple[str, dict[str, Any]]:
    """The update begun for ``wanted`` (the release PyPI named; None: whatever uv finds: ``trigger``'s work), or the
    attempt underway found: ``(BEGUN, the attempt)``, ``(UNDERWAY, the attempt underway)``, or ``("", {})`` where none
    could begin (``NOT_YET`` too). Once claimed (``_claim``), uv builds the environment of the newest cad
    (``build``), the attempt beating while it does (``_beating``): where it gives no newer release, the attempt has
    ended (``_unbuilt``: ``(BEGUN, that record)``); else the record names the release uv built, its beat now, and the
    worker starts from that very release (``from_cache``), told what the record names (``helper_command``), outside
    any Windows app package (``places.outside_package``). Each of those writes is of the record as it is by then,
    read again under the state folder's lock (``_amend``), never of the copy the claim returned: a person's ask that
    joined the attempt during the build (``_claim``: ``asked``) is in the record and in what the worker is told.
    ``waiting``: the process that waits on the attempt (``spared``)."""
    from cad._state.places import detached, outside_package

    found = global_install()
    if found is None or blocked(found) is not None:
        return "", {}
    version = _version()
    if release(version) is None:  # no release to move on from
        return "", {}
    named = wanted or LATEST
    said, kept = _claim(release=named, wanted=named, version=version, automatic=automatic)
    if said != BEGUN:
        return (said if said == UNDERWAY else ""), kept
    record = _data() / RECORD
    try:
        began = time.monotonic()
        beating = _beating(record, kept)
        try:
            built = build(found.uv)
        finally:
            beating.stop()
        target = built[0] if newer(built[0], version) else None

        def told(kept: dict[str, Any]) -> list[str]:
            return helper_command(target, now=kept["at"], version=version, record=str(record), install=found,
                                  tries=kept["tries"], asked=kept["asked"], start=start, wanted=kept["wanted"],
                                  log=str(record.with_name(LOG)), spare=spared(waiting))

        if target is None:
            ended = _unbuilt(kept, told(kept), found.uv, built, time.monotonic() - began)
            return (BEGUN, ended) if ended else ("", {})
        # The build took seconds or minutes, and a person's ask may have joined the attempt meanwhile (``_claim``):
        # the release and the beat go into the record as it is now, never over it, and the worker is told from it.
        current = _amend(record, kept, lambda now: {**now, "release": target, "beat": time.time()})
        if current is None:
            return "", {}  # taken for lost meanwhile, and another begun: that one's worker carries it out
        kept = current
        outside_package(from_cache(found.uv, f"cad=={target}", *told(kept)), stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=environ(), cwd=str(record.parent),
                        **detached(breakaway=True))
    except Exception as error:
        # Kept as underway, an attempt whose worker never started would hold every update for the hour: it failed.
        _amend(record, kept, lambda now: {
            **now, "outcome": "failed", "ended": time.time(), "cause": "helper_start",
            "detail": f"the update's worker could not start: {type(error).__name__}: {error}"})
        raise
    return BEGUN, kept


def trigger(wanted: str | None = None, *, automatic: bool = True, start: bool = True,
            waiting: int | None = None) -> dict[str, Any] | None:
    """The update to the newest release begun, counted for ``wanted`` (the release PyPI named; None: whatever uv
    finds): in one step
    across processes (``_claim``) the attempt before counted where it was not and this one kept (``RECORD``, outcome
    ``underway``), unless one is underway (or, ``automatic``, ``wanted`` was tried since the check); then the worker
    started from the release uv built in its cache (``_start``), detached, with no window, in ``environ``; ``automatic``: the
    server's own update, else a typed one (``asked`` in the record); ``start``: a server wanted at the end though none
    runs now; ``waiting``: the process that waits on it (``spared``). The attempt this call began and its worker
    carries out (its record), or None; never raises."""
    try:
        said, kept = _start(wanted, automatic=automatic, start=start, waiting=waiting)
    except Exception:  # noqa: BLE001 - an update that cannot begin leaves cad as it is
        return None
    return kept if said == BEGUN and kept.get("outcome") == "underway" else None


def _keep(path: Path, record: dict[str, Any]) -> None:
    from cad._internal.atomic_replace import write_bytes_atomic

    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, json.dumps(record, sort_keys=True).encode("utf-8"))


def _amend(path: Path, kept: dict[str, Any],
           change: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any] | None:
    """The attempt ``kept`` (as this process last knew it) changed in its record ``path``: under the state folder's
    lock, the record read again, ``change`` given the attempt as the record holds it now, and what it returns written
    in its place, as every writer of the record does (``_claim``, the worker's ``Beat.mark``). A copy read before
    is never written back: what another process changed meanwhile -- a person's ask that joined the attempt
    (``asked``), a beat -- stays. Where the record is gone or cannot be read, the change is of ``kept``; where it
    is another attempt's by now (this one was taken for lost and another begun), nothing is written and None is
    returned. What was written otherwise. ``OSError`` where it cannot be written."""
    from cad._state.file_lock import state

    path.parent.mkdir(parents=True, exist_ok=True)
    with state(path.parent):
        found = last(path)
        if found is not None and found.get("at") != kept.get("at"):
            return None
        changed = change(dict(found if found is not None else kept))
        _keep(path, changed)
    return changed


# --- an update asked for: ``cad update`` ------------------------------------------------------------------------------

NOT_THE_TOOL = ("the cad viewer running is not a global install of cad: run `cad stop`, then `cad viewer`, then "
                "`cad update` again")
CHECK_OFF = ("this cad viewer does not look for updates (CAD_UPDATE_CHECK=0, CI, or a development build), so it does "
             "not update cad")


def asked(*, pypi: Callable[[], dict[str, Any] | None] | None = None) -> dict[str, Any]:
    """``cad update`` judged by the server it asks (``{"op": "update"}``), for the cad this process is: ``{"failed"}``
    in one line where it cannot update cad -- not a global install, the check turned off for this process
    (``updates.checking``), none can begin (``blocked``: why, then what to do, ``advice``), no release cad can bound a
    build by --; ``{"ok": true, "newest"}``, this release, where PyPI names none newer (``choose``); or ``{"ok":
    true, "updating", "from"}``, the update to ``begin``: ``updating`` the release PyPI names, or None where PyPI
    could not be asked (the build then runs all the same, and uv says what is newest). PyPI is asked now
    (``updates.pypi``, or ``pypi``). Never raises."""
    try:
        version = _version()
        found = global_install()
        if found is None:
            return {"failed": NOT_THE_TOOL}
        from cad._update import newest as updates

        if not updates.checking():
            return {"failed": CHECK_OFF}
        stuck = blocked(found)
        if stuck is not None:
            return {"failed": f"{in_words(stuck)}: {advice(stuck)}"}
        if release(version) is None:
            return {"failed": f"cad {version} is no release, so it does not update itself"}
        known = (pypi or updates.pypi)()
        chosen = choose(known, version)
        if chosen is None and known is not None:
            return {"ok": True, "newest": version}
        return {"ok": True, "updating": chosen, "from": version}
    except Exception as error:  # noqa: BLE001 - said in its one line, never a crash of the server's
        return {"failed": f"could not look for an update: {type(error).__name__}: {error}"}


def underway(now: float | None = None, *, strict: bool = False) -> dict[str, Any] | None:
    """The attempt underway now, of any release: the last one, not ended and still believed (``believed``: a worker
    that died ends nothing, and stops beating). None where none is; where the record cannot be read just now, none
    too, or, ``strict``, ``Unreadable`` (``last``)."""
    found = last(strict=strict)
    if found is None or found.get("outcome") != "underway":
        return None
    return found if believed(found, time.time() if now is None else now) else None


def believed(found: dict[str, Any], now: float) -> bool:
    """Whether the attempt ``found``, kept as underway, is underway still: its worker beat (``beat``, which it writes
    every minute as it runs, ``auto_update_helper.Beat``) less than ``LOST_SECONDS`` ago, or, silent longer, the process
    that works on it still holds its lock (``alive``: woken from a sleep, a worker beats again within the minute), and,
    past its wait for nothing to be in use (``WAITING``, which has no bound), it began switching (``switched``, else its
    begin) less than ``LONGEST_SECONDS`` ago; one a release before the beat kept (no ``beat``), begun less than
    ``RETRY_SECONDS`` ago. Past that it is ``lost``. A clock set back counts as long ago, unless the lock is held."""
    at, beat = found.get("at"), found.get("beat")
    if not _time(at):
        return False
    if not _time(beat):
        return 0 <= now - at < RETRY_SECONDS
    if not 0 <= now - beat < LOST_SECONDS and not alive(found):
        return False
    if found.get("phase") == WAITING:
        return True
    began = found.get("switched") if _time(found.get("switched")) else at
    return 0 <= now - began < LONGEST_SECONDS


def alive_lock(at: float, folder: Path | None = None) -> Path:
    """The lock of the attempt begun at ``at`` (``ALIVE``), in ``folder``, the state folder by default."""
    return (folder or _data()) / ALIVE.format(at=round(at * 1000))


def alive(found: dict[str, Any], folder: Path | None = None) -> bool:
    """Whether a process holds the lock of the attempt ``found`` (``ALIVE``, in ``folder``): its worker, or its trigger
    through uv's build, runs, however long it has been silent. Tried, never waited for: False where there is no such
    file (a worker of a release before this one), where it can be taken (the process that held it ended), or where it
    cannot be told. Never raises."""
    try:
        at = found.get("at")
        if not _time(at):
            return False
        path = alive_lock(at, folder)
        if not path.is_file():  # tried, it would be made: a file for every attempt whose worker held none
            return False
        from cad._state.file_lock import attempt

        with attempt(path) as taken:
            return not taken
    except Exception:  # noqa: BLE001 - a lock that cannot be tried is none: the beat alone tells
        return False


def _unheld(folder: Path) -> None:
    """The attempts' locks (``ALIVE``) no process holds removed from ``folder``: one a worker that was killed left,
    since its own end removes it (``auto_update_helper.Beat``). Under the state folder's lock, as an attempt is claimed
    (``_claim``), when none is believed underway; one held (a worker taken for lost that runs on) is left. Never
    raises."""
    try:
        from cad._state.file_lock import attempt

        for path in folder.iterdir():
            if not _ALIVE.fullmatch(path.name):
                continue
            try:
                with attempt(path) as taken:
                    pass
                if taken:  # removed once closed: Windows deletes no file a process has open
                    path.unlink()
            except OSError:
                continue
    except Exception:  # noqa: BLE001 - a lock left is an empty file, never a reason for an update not to begin
        pass


def settle() -> bool:
    """The attempt whose worker ended before it wrote how it went, though the release it was for is installed, kept as
    ``installed``, by a server of that release as it starts (``cad._viewer.service``): an attempt still underway in
    its ``switching`` phase, for this release (its ``release``, newer than its ``from``), which the environment holds
    whole (``installed``), whose worker's lock is there and held by none (``alive``: the worker ended, however it
    ended). A supervisor that ends a worker with the server it stops leaves it so, where that worker could not leave
    its control group and upgraded first (``auto_update_helper.leave``); ``current`` where that worker found the
    release installed already and only replaced the server (its ``current``, ``auto_update_helper.replace``). Under
    the state folder's lock, and said in the worker's log. A ``cad update`` that waits on it then ends at once, and it
    is counted as it is kept (``report``). Whether it settled one. Never raises."""
    try:
        from cad._state.file_lock import state

        folder, version = _data(), _version()
        if not (folder / RECORD).is_file():
            return False
        with state(folder):
            found = last()
            if found is None or found.get("outcome") != "underway" or found.get("phase") != SWITCHING \
                    or found.get("release") != version or not newer(version, found.get("from")) \
                    or not _time(found.get("at")) or installed() != version \
                    or not alive_lock(found["at"], folder).is_file() or alive(found, folder):
                return False
            outcome = "current" if found.get("current") is True else "installed"
            detail = (f"cad {version} " + ("is installed" if outcome == "current" else "runs, upgraded in place by uv")
                      + f"; the worker ended before it said so, and the server of cad {version} found it installed")
            _keep(folder / RECORD, {**{name: value for name, value in found.items()
                                       if name not in ("phase", "beat", "current")},
                                    "outcome": outcome, "ended": time.time(), "detail": detail})
        from cad._update import updater as helper

        helper.Log(str(folder / LOG)).write(f"ended {helper._when(time.time())}: {outcome}; {detail}")  # noqa: SLF001
        return True
    except Exception:  # noqa: BLE001 - an attempt left as it is ends as one whose worker died: lost
        return False


def switching(now: float | None = None) -> bool:
    """Whether an update is between two servers now: the attempt underway (``underway``) has stopped the server, or
    is about to, and is upgrading cad and starting the next, or repairing it (its ``phase``, ``switching``). A ``cad``
    command that finds no server then waits for the one the update starts (``cad._engine.client.SWITCHING``). Never
    raises."""
    try:
        found = underway(now)
    except Exception:  # noqa: BLE001 - a record that cannot be read is no switch
        return False
    return found is not None and found.get("phase") == SWITCHING


# How fresh the worker's beat must be for a server's start to stand aside for its switch (``leaving``). It beats every
# minute and as it begins the switch (``auto_update_helper.Beat``), so a worker that died holds a start back no longer.
LEAVING_SECONDS = 150.0
# What the worker sets for every command it runs (``auto_update_helper.main``): the ``at`` of its attempt, so its own
# check of a release, the release being left included where its repair goes back to it, is never held by ``leaving``.
WORKER_ENV = "CAD_UPDATE_WORKER"


def leaving(now: float | None = None) -> bool:
    """Whether cad's own update is switching away from the release this process runs, right now: the attempt underway
    is in its ``switching`` phase, it began from this release (its ``from``), and its worker beat in the last
    ``LEAVING_SECONDS``. The server the update stopped is gone or going, and the next to start is the next release's:
    a server of this release started in between (a ``cad server start`` at that moment) would run from files uv is
    replacing, and hold them on Windows. So it starts none (``cad._viewer.service.main``), and its starter
    launches none meanwhile and waits for the server that answers (``cad._engine.client.LEAVING``): the worker starts
    the next release's, or, where that does not run, the one of whatever release its repair leaves. Never for the
    worker's own commands (``WORKER_ENV``): it checks the release before by starting its server where its repair goes
    back to it. Never raises."""
    try:
        now = time.time() if now is None else now
        found = underway(now)
        if found is None or found.get("phase") != SWITCHING or found.get("from") != _version():
            return False
        if os.environ.get(WORKER_ENV) == json.dumps(found.get("at")):
            return False
        beat = found.get("beat")
        return _time(beat) and 0 <= now - beat < LEAVING_SECONDS
    except Exception:  # noqa: BLE001 - what cannot be told is no reason for a server not to start
        return False


# Each cause an attempt's record keeps (``auto_update_helper.CAUSES``), or a reader tells (``lost``, ``blocked``), in
# plain words: what ``cad doctor`` and the viewer say.
SAID = {
    "timeout": "uv did not end within 15 minutes",
    "no_program": "uv could not be run",
    "in_use": "a file of cad's was in use by another program",
    "denied": "uv was refused access to a file",
    "disk_full": "the disk is full",
    "network": "uv could not reach the package index",
    "offline": "uv is set to work offline",
    "no_release": "the package index has no release the update may take",
    "python": "the release asks for a newer Python than cad's environment has",
    "platform": "the release has no build for this computer",
    "config_exclude": "a setting of uv's hides newer releases (exclude-newer)",
    "config_index": "a package index named in uv's settings did not give the release",
    "config_tls": "a TLS setting of uv's failed the connection to the package index",
    "cad_running": ("a program run from cad's environment could not be stopped, and a file it holds could not be "
                    "replaced"),
    "broken": "the update left cad unable to run",
    "start_failed": "the new release did not start, so the release before runs again",
    "helper_start": "the update's worker could not start",
    "helper_crash": "the update's worker stopped with an error",
    "lost": "the update's worker ended without saying how",
    "no_installer": "uv cannot be found, so no update can begin",
    "pinned": "cad is pinned to its release in uv's tool receipt (a `uv tool install cad==X`), so it does not update",
    "held": "uv's record of this install keeps cad from the release (a range set on cad there, or its Python)",
    # Said of records an earlier release kept: no update says it now.
    "no_switch": "this cad's own install is damaged, so an update would change nothing",
    "packaged": ("cad's update ran inside a Windows app's package, where it would hide cad's new files from every "
                 "other program"),
    "unknown": "uv's output names no cause cad knows",
}
# The command that installs cad again: what a reinstall line names (``advice``), never another.
REINSTALL = "uv tool install --force cad"
# uv's own install command, as cad's install command runs it: what a line names where no uv is found. cad installs no uv.
UV_INSTALL = ('powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"' if os.name == "nt"
              else "curl -LsSf https://astral.sh/uv/install.sh | sh")
# What to do about each cause (``advice``), by kind: the update tries again by itself; it follows a setting of uv's,
# which the person changes; nothing is to be done; uv is to be installed; cad is to be installed again.
RETRIES = "cad tries again by itself; `cad update` tries now"
_SETTING = "the update follows your uv settings: change {setting}, then `cad update`"
ADVICE = {
    **dict.fromkeys(("network", "timeout", "no_release", "in_use", "unknown", "helper_start", "helper_crash", "lost"),
                    RETRIES),
    "cad_running": "close the programs that run cad (an agent app, a terminal), then `cad update`",
    "denied": "give your user write access to cad's state folder ({state}), uv's tools and uv's cache, then " + RETRIES,
    "disk_full": "free room on the disk, then " + RETRIES,
    "offline": _SETTING.format(setting="uv's offline setting"),
    "config_exclude": _SETTING.format(setting="uv's exclude-newer setting"),
    "config_index": _SETTING.format(setting="the package index named in uv's settings"),
    "config_tls": _SETTING.format(setting="uv's TLS settings"),
    "python": "the release asks for a newer Python than this cad was installed on: install cad again: `{reinstall}`",
    "platform": "nothing to do: this computer cannot take the release, and cad tries each newer one by itself",
    "broken": "install cad again: `{reinstall}`",
    "start_failed": ("nothing to do: cad went back to the release before and takes the next release when it is out; "
                     "`cad update` tries this one again"),
    "no_switch": "install cad again: `{reinstall}`",
    "packaged": "run `cad update` in a terminal (PowerShell opened from the Start menu)",
    **dict.fromkeys(("no_installer", "no_program"), f"install uv: `{UV_INSTALL}`"),
    "pinned": "to have cad update itself again, install it unpinned: `uv tool install --force cad`",
    "held": "install cad again, which takes the newest release and keeps no range: `{reinstall}`",
}
def cause(found: dict[str, Any], now: float | None = None) -> str | None:
    """Why the attempt ``found`` (a record) did not install what it was for: its ``cause``, where it is one of
    ``SAID``; ``lost`` where it is still kept as underway and no longer ``believed``, with none (its worker died
    without a word); else None (it installed, or it is underway)."""
    kept, at = found.get("cause"), found.get("at")
    if kept in SAID:
        return kept
    now = time.time() if now is None else now
    if found.get("outcome") == "underway" and _time(at) and not believed(found, now):
        return "lost"
    return None


def in_words(word: str) -> str:
    """A cause in plain words (``SAID``)."""
    return SAID[word]


def advice(word: str) -> str:
    """What to do about a cause (``ADVICE``), in one line that names one command where there is one to run: the one
    ``cad doctor``, ``cad update``'s failure and the line a cad behind says (``notice``) give. ``KeyError`` for a word
    that is no cause."""
    return ADVICE[word].format(reinstall=REINSTALL, state=_data())


def waiting(known: Any = None, version: str | None = None,
            now: float | None = None) -> tuple[str, dict[str, Any], float | None] | None:
    """The release PyPI as last read (``known``) calls for from release ``version`` (this one's), where it
    has been tried by itself: ``(that release, its tries, when the next may begin by the schedule or None: at the next
    check)``; else None. A release held back (``given_up``: its tries' ``cause`` is one of ``HELD_BACK``) has no next try
    by itself, whatever the schedule says: its reader says it is held back. ``cad update`` tries it now whatever the
    schedule says."""
    from cad._update import newest as updates

    now = time.time() if now is None else now
    chosen = choose(updates.feed(fetch=False) if known is None else known, version or _version())
    book = tries(now)
    entry = book["tried"].get(chosen) if chosen is not None else None
    if chosen is None or not entry or entry.get("tries", 0) < 1:
        return None
    return chosen, entry, next_try(chosen, book, now)


def begin(wanted: str | None = None, *, start: bool = True, waiting: int | None = None) -> dict[str, Any] | None:
    """The update to the newest release (``wanted``: the one PyPI named, None where it could not be asked) that ``cad update`` asked for, begun now, in the one step
    across processes (``_claim``): the attempt underway joined, whatever its release, another process's too; else a
    new attempt. Never a second at once, never the install command after it. ``start``: a server wanted after it
    though none runs (false where ``cad update`` found none running); ``waiting``: the ``cad update`` that waits on
    it, which the switch leaves running (``spared``; this process where it is that one). The attempt's record
    (``release``, ``at``; ended already where uv built no newer release, ``_unbuilt``), or None where it could
    not begin."""
    with _BEGIN:
        try:
            said, found = _start(wanted, automatic=False, start=start, waiting=waiting)
        except Exception:  # noqa: BLE001 - an update that cannot begin leaves cad as it is
            return None
        return found if said in (BEGUN, UNDERWAY) else None


# --- the viewer's update button --------------------------------------------------------------------------------------


def button(*, now: float | None = None) -> dict[str, Any] | None:
    """What the viewer's update button shows (the engine's ``update``: ``GET /api/server``, the ``engine`` event), from the feed as last read and the
    attempt's record, never asked of the network here: None where cad cannot update itself -- no global install, the
    check turned off for this process (``updates.checking``: ``CAD_UPDATE_CHECK=0``, CI), no release that runs --,
    whatever the switch says (a person can always click); else ``{"version", "latest", "state"}``: ``latest`` the
    newest release PyPI names, as last read, where it is newer (``choose``), else
    None; ``state`` ``working`` (an attempt of this release underway and still believed, asked, or automatic and past
    its wait for nothing in use -- one still ``WAITING`` is ``idle``, its release offered: a page in view is what it
    waits for, and a click is a person's ask, which it then answers at once --, with the attempt's ``at`` and
    ``asked``), ``failed`` (the last attempt of this
    release did not install what it was for -- ``lost`` too --, and this cad is still behind), with ``at`` the
    attempt's start, ``cause`` its word, ``said`` it in plain words (``in_words``), ``log`` the worker's log of it (``LOG``, where there is one) and ``dismissed`` where the person put
    it away (``dismiss``), else ``idle``. An attempt underway from another release is the one that installed this one:
    ``idle``; and so is a server older than its own environment (``stale``): the release is there already, and the
    click's update only restarts the server on it. A click updates whenever ``latest`` is named. Never raises."""
    try:
        version = _version()
        install = global_install()
        if install is None or release(version) is None:
            return None
        from cad._update import newest as updates

        if not updates.checking():
            return None
        latest = choose(updates.feed(fetch=False), version)
        out: dict[str, Any] = {"version": version, "latest": latest, "state": "idle"}
        now = time.time() if now is None else now
        found = last()
        mine = found is not None and found.get("from") == version
        word = cause(found, now) if mine else None
        attempt = {"at": found["at"], "asked": found.get("asked") is True} if mine else {}
        if mine and word is None and underway(now) is not None:
            if found.get("asked") is not True and found.get("phase") == WAITING:
                return out
            return {**out, **attempt, "state": "working"}
        if word is not None and latest is not None and not stale(latest):
            log = _data() / LOG
            return {**out, **attempt, "state": "failed", "cause": word, "said": in_words(word),
                    **({"log": str(log)} if log.is_file() else {}),
                    **({"dismissed": True} if found.get("dismissed") is True else {})}
        return out
    except Exception:  # noqa: BLE001 - a button that cannot say shows nothing
        return None


def dismiss(at: float) -> bool:
    """The failure of the attempt begun at ``at`` put away by the person (the viewer's alert of it closed): marked
    ``dismissed`` in the record, under the state folder's lock, where the record is still that attempt's and it has
    ended; every page, here or after a reload, keeps it put away (``button``'s ``dismissed``) until another attempt
    takes the record's place. Whether it was. Never raises."""
    try:
        from cad._state.file_lock import state

        folder = _data()
        if not (folder / RECORD).is_file():
            return False
        with state(folder):
            found = last()
            if found is None or found.get("at") != at or (found.get("outcome") == "underway" and cause(found) is None):
                return False
            _keep(folder / RECORD, {**found, "dismissed": True})
        return True
    except Exception:  # noqa: BLE001 - a failure not put away is shown again
        return False


# --- a cad that has stayed behind: one line on stderr ----------------------------------------------------------------

NOTICE = "auto-update-notice.json"  # in the state folder: the release this cad is behind, since when, when it was said
BEHIND_SECONDS = 3 * DAY  # how long a cad is behind before a command says so


def notice(now: float | None = None) -> str | None:
    """The one line a ``cad`` command says on stderr, after its own output, where this cad has stayed behind: the
    command line's counterpart of the viewer's update button, for computers that never open the viewer. Only for a
    global install with automatic updates on (a person who turned them off chose the release they have, and an agent
    that read "run `cad update`" might run it against that choice) and the check not turned off for this process
    (``updates.checking``); never where this cad is current by PyPI as last read (``choose``, never the
    network), where an update is underway (``underway``) or the environment runs a newer release already (``stale``).
    Kept in ``NOTICE`` (written whole): ``from``, this release, ``behind``, the release it is behind,
    ``since``, when a cad of this release was first seen behind, whatever newer release came out since, and ``said``.
    The first time only the time is noted; from ``BEHIND_SECONDS`` after it, and not within a ``DAY`` of the last time
    (a clock set back counts as long ago), the line, noted as said first: a file it cannot write says nothing, so it
    can never be said on every command; noted under the state folder's lock, by the file as it is then, so commands
    that end at the same moment say it once between them. The line names both releases, why in plain words (``in_words``), and what
    to do (``advice``, the line ``cad doctor`` and ``cad update`` give for that cause): where none can begin
    (``blocked``), and where this release's last attempt did not install (``cause``); else, no attempt on record,
    ``cad update``. None otherwise. Never raises."""
    try:
        now = time.time() if now is None else now
        lag = _lag(now)
        if lag is None:
            return None
        version, target, kept = lag
        path = _data() / NOTICE
        if target is None:
            if kept:
                path.unlink()  # current: a release behind a later one starts afresh
            return None

        def noted(kept: dict[str, Any]) -> tuple[dict[str, Any] | None, bool]:
            """What ``NOTICE`` is to hold in place of ``kept`` (None: as it is), and whether the line is said."""
            since = kept.get("since")
            if kept.get("from") != version or not _time(since) or since > now:
                return {"from": version, "behind": target, "since": now}, False
            said = kept.get("said")
            if now - since < BEHIND_SECONDS or (_time(said) and 0 <= now - said < DAY):
                return None, False
            return {**kept, "behind": target, "said": now}, True

        if noted(kept)[0] is None:
            return None
        from cad._state.file_lock import state

        # Judged again by what the file holds once the lock is held: of the commands that end at the same moment (an
        # agent runs several at once), one notes it and says the line, and the others find it said.
        path.parent.mkdir(parents=True, exist_ok=True)
        with state(path.parent):
            try:
                kept = json.loads(read_text_atomic(path))
            except (OSError, ValueError):
                kept = None
            write, say = noted(kept if isinstance(kept, dict) else {})
            if write is None:
                return None
            _keep(path, write)
        return behind_line(version, target, now) if say else None
    except Exception:  # noqa: BLE001 - the line never fails the command it follows, and one not kept is not said
        return None


def stayed_behind(now: float | None = None) -> str | None:
    """The release this cad has been behind for ``BEHIND_SECONDS`` by ``notice``'s rule and record, read and never
    written (``cad doctor``); else None. Never raises."""
    try:
        now = time.time() if now is None else now
        lag = _lag(now)
        if lag is None or lag[1] is None:
            return None
        version, target, kept = lag
        since = kept.get("since")
        return target if kept.get("from") == version and _time(since) and BEHIND_SECONDS <= now - since else None
    except Exception:  # noqa: BLE001 - a report line, never a reason for it to fail
        return None


def _lag(now: float) -> tuple[str, str | None, dict[str, Any]] | None:
    """What ``notice`` judges by: ``(this release, the release PyPI as last read calls for or None where it is
    current, what ``NOTICE`` keeps)``; None where nothing is said (see ``notice``)."""
    if uv_tool() is None or not switches()["on"]:
        return None
    from cad._update import newest as updates

    if not updates.checking():
        return None
    version = _version()
    chosen = choose(updates.feed(fetch=False), version)
    if chosen is not None and (underway(now) is not None or stale(chosen)):
        return None
    try:
        kept = json.loads(read_text_atomic(_data() / NOTICE))
    except (OSError, ValueError):
        kept = None
    return version, chosen, kept if isinstance(kept, dict) else {}


def behind_line(version: str, target: str, now: float) -> str:
    """``notice``'s line for this cad, release ``version``, behind ``target``."""
    found = global_install()
    stuck = blocked(found) if found is not None else None
    if stuck is not None:
        return (f"cad: this cad is {version} and cannot update itself to {target} ({in_words(stuck)}): "
                f"{advice(stuck)}")
    record = last()
    word = cause(record, now) if record is not None and record.get("from") == version else None
    if word is not None:
        return (f"cad: this cad is {version} and has not been able to update itself to {target} "
                f"({in_words(word)}): {advice(word)}")
    return f"cad: cad {target} is out and this is {version}: `cad update` updates it"



# --- an attempt counted -----------------------------------------------------------------------------------------------

# The worker's outcomes that end an attempt (an earlier release's ``ready`` is none).
ENDED = frozenset({"installed", "current", "failed"})
ALREADY = re.compile(r"cad \S+ is installed")  # the worker's detail where the environment ran the release already
WAIT = object()  # ``event``: not yet, the install command's run for the new cad still underway


def event(found: dict[str, Any], *, wait: bool = True) -> dict[str, Any] | object | None:
    """The ``update`` event an ended attempt (``found``, the record) is counted as (``analytics.update``'s arguments),
    ``WAIT`` while the install command's run for the cad it installed is underway (``wait`` false: the event as it
    stands, that run ``underway``), or None for a record that is none of an ended attempt. That
    run is one begun since the attempt began (``plugin_catch_up.last``, ``since``): a run begun before it is another's.
    An attempt kept as
    underway and no longer ``believed`` never ends: it is counted ``lost``, or ``installed`` where the cad that counts
    it is the release it was for (``_landed``). Every outcome but ``installed`` says why (``cause``, ``_sent``)."""
    outcome = found.get("outcome")
    if outcome == "underway":
        if not _time(found.get("at")) or believed(found, time.time()):
            return None  # still underway (``underway``)
        outcome = "installed" if _landed(found) else "lost"
    elif outcome not in ENDED:
        return None
    reason = None
    if outcome == "failed":
        detail = found.get("detail")
        # ``older``: a release it may not end on (the worker's "which it may not end on"); any other failure is the
        # build's, the release's run or its server's start.
        reason = "older" if isinstance(detail, str) and detail.endswith("which it may not end on") else "upgrade"
        if found.get("restored") is True:
            outcome = "restored"
        elif found.get("restored") is False:
            reason = "put_back"
    plugin = "none"
    if outcome == "installed":
        from cad._update import plugin_catch_up

        at = found.get("at")
        ran = plugin_catch_up.last(str(found.get("release")), since=float(at) if isinstance(at, (int, float)) else 0.0)
        if ran == plugin_catch_up.UNDERWAY and wait:
            return WAIT
        plugin = ran or "none"
    # A record 0.11.12 to 0.11.18 kept names who made that install (pipx too); cad's own name none: uv made it.
    installer = found.get("installer") if found.get("installer") in ("uv", "pipx") else INSTALLER
    tries = found.get("tries", 1)
    return {"earlier": found.get("from"), "outcome": outcome, "reason": reason,
            "tries": tries if type(tries) is int else 1, "installer": installer, "asked": found.get("asked") is True,
            "plugin": plugin, "cause": None if outcome == "installed" else _sent(found, outcome)}


def _landed(found: dict[str, Any]) -> bool:
    """Whether the attempt ``found``, its worker silent, got where it was going all the same: the cad that reads it is
    the release it was for, a named release (not ``LATEST``) other than the one it began from. Its worker died after
    the new release was installed and started (on Windows, mostly ended with the agent's job that started it), so it
    wrote no outcome; the update itself arrived."""
    release = found.get("release")
    return isinstance(release, str) and release not in (LATEST, found.get("from")) and release == _version()


def _sent(found: dict[str, Any], outcome: str) -> str:
    """Why the attempt ``found``, counted as ``outcome``, did not install a newer cad, as its event says it
    (``analytics.UPDATE_CAUSES``): a ``lost`` one's worker stopped with an error (``helper_crash``) or without a word
    (``lost``); else the record's cause (``cause``), ``already`` for a ``current`` one whose environment held the
    release already (its worker's detail), and ``none`` where the record names none."""
    if outcome == "lost":
        return "helper_crash" if found.get("cause") == "helper_crash" else "lost"
    word, detail = cause(found), found.get("detail")
    if word is None and outcome == "current" and isinstance(detail, str) and ALREADY.fullmatch(detail):
        return "already"
    return word or "none"


def report() -> bool:
    """The last attempt counted (see the module), once: where it ended and is not ``reported`` yet, and nothing it
    waits for is underway (``event``; a new attempt about to take its place in the record counts it as it stands,
    ``_claim``), the record marked ``reported`` under the state folder's lock, then the event kept for the sender
    (``analytics.update``, under the rules every count goes by). One that installed a newer cad is counted only by a
    process of that release: the event says the version that counted it (``analytics.source``), and a server of the
    release left -- a second one on the same state folder, which the update did not stop -- or of any other would
    say it arrived where it did not; it leaves it for the new release's. Whether it was counted now; never
    raises."""
    try:
        from cad._state.file_lock import state

        folder = _data()
        if not (folder / RECORD).is_file():
            return False
        with state(folder):
            found = last()
            if found is None or found.get("reported"):
                return False
            if found.get("outcome") == "installed" and found.get("release") != _version():
                return False  # the new release's to count
            counted = event(found)
            if not isinstance(counted, dict):
                return False
            _keep(folder / RECORD, {**found, "reported": True})
        from cad._telemetry import recorder as analytics

        analytics.update(**counted)
        return True
    except Exception:  # noqa: BLE001 - a count never fails the server, nor the update
        return False
