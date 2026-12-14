"""The base: the one environment models and the engine's kernel processes run in.

The ``cad`` distribution's required dependencies are the core -- the ``cad`` command, the viewer and the CAD
app --, and the CAD kernel (nanocct, build123d and the rest) is its ``build123d`` extra. So an
installation of the core runs no model itself: cad makes one environment per release, the base, and every
process that loads the kernel starts from it -- the program ``cad run`` runs, its worker, an export only the kernel
writes (``cad._engine.api.KERNEL``), and the kernel processes of the viewer and the CAD app (``kernel``, which they
hand the engine as ``cad._state.places.KERNEL``).

- **What it is**: ``cad[build123d]`` at cad's release -- or the source tree, or the wheel, it was
  installed from (``Installation.requirement``) --, made with the person's uv (``find_uv``), on cad's own
  Python, unless that is a line newer than the
  one this release runs on (``cad._update.launch.PYTHON``): ``uv tool install cad`` takes whatever Python
  uv finds that meets ``requires-python``, which has no upper bound, and the kernel's wheels come for a new line
  months after it. Then it is made on ``PYTHON``, a Python uv manages, fetched on first need
  (``kernel_python``), and the engine starts its kernel processes there. uv makes it at
  ``base/<key>`` in the cache folder (``folder``), its files hard links into uv's cache (``LINK``). An
  installation whose own environment carries the kernel (installed with the extra:
  ``pip install 'cad[build123d]==<release>'``, a checkout's development environment) is its own base, and none is
  made.
- **The key** digests the release, where it installs from, the Python line the base is made on and the platform
  (``_inputs``) -- never where cad is installed: a cad started from one place (uvx's cache, as an agent app
  starts it) makes the base that a ``cad`` installed elsewhere (uv's tool folder) of the same release on the same
  Python line then finds and uses. A ``cad`` on another line (pip on a system 3.12) makes its own.
- **The marker**, ``cad-env.json``, written last, makes it complete: a later use reads the marker
  and resolves nothing. It names the installation that made it (``home``), and records the base's own import
  path, which the engine's spawned kernel processes start with, and its Python's version.
- **One maker**: a lock beside it, so a process that finds another making it waits for it -- a verb tool's command the
  CAD app runs ``WAIT`` at most, then says the base is being made: its agent's app gives a tool call a minute.
- **The network** waits on nothing it need not: uv is asked ``--offline`` first, from its cache, and
  online only for what the cache does not hold, said in a line before it starts.
- **A cooldown keeps nothing of cad's own out**: where a cutoff of the person's uv settings (``exclude-newer``) leaves
  out cad's release itself -- the one this computer runs already -- uv is asked again with it lifted for cad alone
  (``LIFT``), every other package still under it.
- **Made on first need**, never ahead of it: nothing makes it at install or at a start. A command that needs it
  (``cad run``, an integration's command, an export only the kernel writes) makes it itself (``ensure``), saying
  each line of the making as it comes. The viewer and the CAD app make it for their pools in the background
  (``MAKING``, ``Making.follow``: ``kernel``), each line said to the request whose pool waits on it (``TOLD``, which
  the viewer sets for each request it serves).
- **A failed making is remembered** by the engine, in memory alone (``Making.remembered``): its kernel
  processes are told the failure at once rather than making the base again on every request, until a
  failure that can clear by itself has waited (``PASSING``, ``RETRY_SECONDS``), a base made elsewhere is
  found (``RETRY``: ``cad run`` makes it itself), or the engine restarts.
"""

from __future__ import annotations

import contextvars
import dataclasses
import functools
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from cad._state import places

__all__ = ["BASE", "EXTRA", "FIND_LINKS_ENV", "MAKING", "PASSING", "RETRY", "RETRY_SECONDS", "Environment",
           "Installation", "MARKER", "Making", "Recipe", "Refused", "Remembered", "SCHEMA", "TOLD", "WAIT", "busy",
           "complete", "ensure", "failure", "find_uv", "folder", "halt", "interpreter", "kernel", "kernel_python", "make", "marked", "others",
           "release_of", "tidy", "unused", "where"]

# The bases' folder in the cache folder, and the marker that makes one complete, written last: the one a
# process in the base reads its installation from (``places.home``).
BASE = "base"
MARKER = places.MARKER
SCHEMA = places.MARKER_SCHEMA
# The library, which the base installs with its kernel (its extra, ``EXTRA``), and the server, which a release
# folder holds.
LIBRARY = "cad"
EXTRA = "build123d"
SERVER = "cad-server"
# The modules whose presence makes an environment carry the CAD kernel.
KERNEL_MODULES = ("nanocct", "build123d")
# How the base's installed files are made from uv's cache: hard links, as uv makes them on Linux and
# Windows anyway. On macOS uv clones them, new files each, and the system looks at each native library
# a process first loads once per file: a new environment's first kernel load measured 44 s with clones,
# against 32 s for the first environment of hard links and 7.6 s for each one after it (one-box model's
# imports, OCP 8.0, Apple silicon). Nothing writes into an environment's installed files.
LINK = "hardlink"
# The waits between the tries at removing an environment on Windows, where a scanner reading a file just
# written refuses its removal for a moment (``_remove``): the test suite's cleanup ladder's first six.
REMOVE_DELAYS = (0.05, 0.1, 0.2, 0.4, 0.8, 1.6)
# What uv says when it cannot reach an index or a download: the network, not the installation.
NETWORK = re.compile(r"error sending request|network was disabled|dns error|tcp connect error|failed to lookup address"
                     r"|Connection refused|Network is unreachable|timed out|Could not connect", re.I)
# What uv says when the system refuses it a file it writes (its cache, the environment): a sandbox's.
DENIED = re.compile(r"Operation not permitted|Permission denied|Access is denied|os error (?:1|13)\)")
WHAT = "the CAD kernel environment"
# A folder of wheels uv reads beside its index for every cad it installs (``--find-links``): a test's
# seam, a local release a test publishes there, never a setting of a person's.
FIND_LINKS_ENV = "CAD_UPDATE_FIND_LINKS"
# The variables of uv's that say how it resolves -- its indexes, find-links, strategy, credentials' provider,
# TLS, pre-releases, timeouts, build settings, its configuration file, the Python it asks for -- which ``cad
# run`` hands the making from its caller's environment, as ``uv run`` reads them from its own (an environment
# made for a run is made with the caller's alone: one of these in the engine's own is not read). The settings
# the engine owns -- its cache, its link mode, where it installs Pythons, whether it goes online -- stay its.
UV_SETTINGS = frozenset({
    "UV_INDEX", "UV_DEFAULT_INDEX", "UV_INDEX_URL", "UV_EXTRA_INDEX_URL", "UV_FIND_LINKS", "UV_INDEX_STRATEGY",
    "UV_KEYRING_PROVIDER", "UV_NATIVE_TLS", "UV_SYSTEM_CERTS", "UV_PRERELEASE", "UV_HTTP_TIMEOUT", "UV_RESOLUTION",
    "UV_FORK_STRATEGY", "UV_EXCLUDE_NEWER", "UV_NO_BUILD", "UV_NO_BUILD_PACKAGE", "UV_NO_BINARY",
    "UV_NO_BINARY_PACKAGE", "UV_NO_BUILD_ISOLATION", "UV_NO_BUILD_ISOLATION_PACKAGE", "UV_NO_SOURCES",
    "UV_INSECURE_HOST", "UV_CONFIG_FILE", "UV_NO_CONFIG", "UV_TORCH_BACKEND", "UV_PYTHON", "UV_MANAGED_PYTHON",
    "UV_NO_MANAGED_PYTHON", "UV_PYTHON_DOWNLOADS", "UV_LOCKED", "UV_FROZEN",
})


class Refused(Exception):
    """Why the base cannot be made: one line, and ``cause``, a word of ours chosen where the failure is
    classified (``cad._telemetry.recorder.KERNEL_CAUSES``), never read from the line."""

    def __init__(self, message: str = "", cause: str = "other") -> None:
        super().__init__(message)
        self.cause = cause


# The causes of a failed making that can clear by themselves -- the network, a process the system killed, a file
# another process held or space a full disk freed, a download uv's install failed for, a release uv's index
# does not list yet (its cache of an index lags a release by minutes) -- which the engine tries again on the
# first need ``RETRY_SECONDS`` after the failure. Any other cause stays until something that could change it
# happens (``Making.remembered``).
PASSING = frozenset({"network", "killed", "files", "install", "resolve"})
RETRY_SECONDS = 300.0
# The command that makes the base again at once, each step said as it comes: ``cad run`` makes it itself
# (``Making.follow``).
RETRY = 'cad run -c "import build123d"'
# The tool that makes it again at once where the engine is the CAD app's (``cad mcp``: ``launch.APP``), whose agent may
# have no `cad` command at all: its build makes the base in the process it runs, as ``cad build`` does (``ensure``).
RETRY_TOOL = "cad_build"
# How long a maker waits for another process that makes the same environment (``make``'s lock), in seconds: None, as
# long as that takes, each line of it said (``waiting``), as a person's command waits. A verb tool's command the CAD app
# runs (``cad._cli.main``'s ``app``) waits ``APP_WAIT_SECONDS`` at most, then answers that the environment is being
# made: its answer is a tool's result, which an agent app waits a minute for by default (the MCP client of the app
# the CAD app's tools are offered to gives a tool call 60 s), and the work the wait was for needs the rest of that
# minute. A wait past it is a call the app has given up on,
# with nothing said; an answer within it is one the agent acts on (it calls again a minute later). Half the minute:
# the commands' lock is waited for first (``cad._update.in_use.APP_WAIT_SECONDS``), and the two fit in it with room.
WAIT: float | None = None
APP_WAIT_SECONDS = 30.0


# --- the installation ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Installation:
    """The installation whose engine the base serves: what it installs and belongs to."""

    release: str  # the library's release, as its metadata says it (the server's own: one release)
    python: str  # its Python's version, ``3.14.0``
    executable: str  # its Python, as its environment names it (never resolved: that reaches the base interpreter)
    prefix: str  # its environment
    root: str  # the folder cad (``cad``) is imported from
    source: str | None  # the library's source tree, or the wheel it was installed from (a URL); None: its release
    # on the index
    arch: str
    kernel: bool  # whether its own environment carries the kernel: then it is its own base

    @classmethod
    def here(cls) -> "Installation":
        """This process's installation: the one the environment it runs in belongs to (``places.home``),
        else its own environment's."""
        found = places.home()
        if found is not None:
            try:
                return cls(**{name.name: found[name.name] for name in dataclasses.fields(cls)})
            except (KeyError, TypeError):
                pass
        return _own()

    def requirement(self, extras: tuple[str, ...] | list[str] = (EXTRA,)) -> list[str]:
        """What installs this installation's library with ``extras`` (its integrations: by default its
        kernel's), exactly its own: the library's source tree editable, the wheel it was installed from, or
        its release, pinned (``cad[build123d]==0.10.0``; with no extras, ``cad==0.10.0``)."""
        named = f"[{','.join(extras)}]" if extras else ""
        if self.source is None:
            return [f"{LIBRARY}{named}=={self.release}"]
        if os.path.isdir(self.source):
            return ["-e", f"{self.source}{named}"]
        return [f"{LIBRARY}{named} @ {self.source}"]


@functools.cache
def _own() -> Installation:
    """This environment's installation, read once a process."""
    import cad
    from cad._engine.previous import version

    package = Path(cad.__file__).resolve().parent
    prefix = os.path.abspath(sys.prefix)
    return Installation(release=version(), python=platform.python_version(),
                        executable=os.path.abspath(sys.executable), prefix=prefix, root=str(package.parent),
                        source=_source(Path(cad.__file__).resolve().parent, prefix, LIBRARY), arch=_machine(),
                        kernel=_carries_kernel())


def _machine() -> str:
    """The machine's architecture, as ``platform.machine()`` says it -- on Windows read where that reads
    it, the environment the system sets, since ``platform.machine()`` may first run ``cmd /c ver``: a
    console window, from an engine that has none."""
    if os.name == "nt":
        return os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE") or ""
    return platform.machine()


def _carries_kernel() -> bool:
    """Whether this environment has the kernel installed (its modules found, none of them loaded)."""
    import importlib.util

    try:
        return all(importlib.util.find_spec(name) is not None for name in KERNEL_MODULES)
    except (ImportError, ValueError):
        return False


def _source(package: Path, prefix: str, distribution: str) -> str | None:
    """Where the package at ``package`` (of ``distribution``) installs from: the source tree it is imported
    from when that lies outside its environment (an editable install, or a path on ``PYTHONPATH``), else the
    archive it was installed from (``direct_url.json``, PEP 610: a wheel's file, a URL), else None: its
    release, from the index."""
    here = os.path.normcase(os.path.realpath(package))
    inside = os.path.normcase(os.path.realpath(prefix)).rstrip(os.sep) + os.sep
    if not here.startswith(inside):
        tree = package.parent.parent
        return str(tree) if (tree / "pyproject.toml").is_file() else None
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import distribution as distribution_of

    try:
        recorded = json.loads(distribution_of(distribution).read_text("direct_url.json") or "null")
    except (PackageNotFoundError, OSError, ValueError):
        return None
    if isinstance(recorded, dict) and isinstance(recorded.get("archive_info"), dict) \
            and isinstance(recorded.get("url"), str) and recorded["url"]:
        return recorded["url"]
    return None


# --- the base --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Environment:
    """The base as a process is started in it: its Python, its folder, whether it is the installation's
    own, and the import path its interpreter starts with (None for the installation's own: it is this
    process's)."""

    python: str
    prefix: str
    own: bool
    path: tuple[str, ...] | None = None


def interpreter(env: Path) -> Path:
    """The environment's Python."""
    return env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _inputs(installation: Installation) -> dict[str, Any]:
    """What makes the base, which its key digests and its marker holds: the release, where it installs from (None:
    the release on the index), the Python line the base is made on (``kernel_python``: ``3.12`` for a cad on
    3.12.10) and the platform -- nothing of where cad is installed, so every installation of one release on one
    Python line finds the one base its server made, and one on another line makes its own."""
    said = kernel_python(installation)[2]
    line = re.match(r"\d+\.\d+", said)
    return {"schema": SCHEMA, "release": installation.release, "source": installation.source,
            "python": line[0] if line else said, "platform": f"{sys.platform}-{installation.arch}"}


def folder() -> Path:
    """The folder the base and ``cad run``'s environments (``cad._envs.extras``) are made in, each
    ``<key>`` in it: ``base`` in the cache folder."""
    return places.cache_dir() / BASE


def where(installation: Installation | None = None) -> Path:
    """The folder of the installation's base, made or not: ``<key>`` in the environments' ``folder``."""
    found = installation or Installation.here()
    return folder() / hashlib.sha256(json.dumps(_inputs(found), sort_keys=True).encode("utf-8")).hexdigest()[:16]


def complete(env: Path) -> dict[str, Any] | None:
    """The marker of the base at ``env`` when it is complete -- written last, of its key (``marked``), and its
    Python there -- else None."""
    marker = marked(env)
    return marker if marker is not None and interpreter(env).exists() else None


def marked(env: Path) -> dict[str, Any] | None:
    """The marker of the environment at ``env`` when one was made there -- written last, of this schema and
    its key -- whether or not its Python is there still, else None. One whose Python is gone (a Python uv
    managed, uninstalled or its cache wiped) is dead: made again where it is needed, and collected as any
    other where it is not (``extras._collect``)."""
    try:
        marker = json.loads((env / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(marker, dict) and marker.get("schema") == SCHEMA and marker.get("key") == env.name:
        return marker
    return None


def release_of(env: Path) -> str | None:
    """The release the environment at ``env`` was made for, as its marker names it (``marked``: its ``inputs``); None
    where none does -- one being made, whose marker is written last, among them."""
    marker = marked(env)
    inputs = marker.get("inputs") if marker is not None else None
    release = inputs.get("release") if isinstance(inputs, dict) else None
    return release if isinstance(release, str) else None


def others() -> list[tuple[Path, str]]:
    """The environments in ``folder`` made for another release than this one (``release_of``: the base and ``cad
    run``'s alike), each with what it is in words: what ``cad cache prune`` removes of them, and what the store's
    tidying removes by itself (``tidy``). Never this release's, whatever set of integrations it holds."""
    from cad._engine.previous import version

    try:
        found = sorted(Path(entry.path) for entry in os.scandir(folder()) if entry.is_dir(follow_symlinks=False))
    except OSError:
        return []
    mine = version()
    return [(env, f"an environment of cad {release}") for env in found
            if (release := release_of(env)) is not None and release != mine]


def unused(found: list[tuple[Path, str]], kept: list[tuple[Path, str]]):
    """``found`` parted into what may go and what stays, ``kept`` added to: a folder a process runs from stays, with
    why (``releases.running``, this process and those that started it aside). ``(going, kept)``."""
    from cad._compat.bridge.releases import running

    going = []
    for path, what in found:
        if running(path, asking=os.getpid()):
            kept.append((path, "a process runs from it"))
        else:
            going.append((path, what))
    return going, kept


def tidy() -> list[Path]:
    """The environments of other releases (``others``) removed by themselves, as ``cad cache prune`` removes them
    (``unused``: never one a process runs from), quietly: what the store's tidying does beside the store
    (``cad._viewer.service.Service.caught_up``, never while cad's update is underway). One that cannot be
    removed stays, for the next tidying. The removed; never raises."""
    removed = []
    try:
        going, _kept = unused(others(), [])
        for env, what in going:
            try:
                _remove(env, what)
            except Refused:
                continue
            removed.append(env)
    except Exception:  # noqa: BLE001 - a tidying never fails what asked for it
        pass
    return removed


def _found(env: Path, marker: dict[str, Any]) -> Environment:
    path = marker.get("path")
    return Environment(str(interpreter(env)), str(env), False,
                       tuple(path) if isinstance(path, list) and all(isinstance(item, str) for item in path) else None)


def ensure(installation: Installation | None = None, *, make: bool = True,
           told: Callable[[str], None] | None = None) -> Environment | None:
    """The installation's base (see the module): the installation's own environment when it carries the
    kernel; else ``base/<key>`` in the cache folder, made first when it is not complete and ``make``
    (None when it is not, and ``make`` is false), by this process, each line of the making said to ``told``
    (``Making``). ``Refused`` in one line when it cannot be made."""
    installation = installation or Installation.here()
    if installation.kernel:
        return Environment(installation.executable, installation.prefix, True)
    env = where(installation)
    marker = complete(env)
    if marker is not None:
        return _found(env, marker)
    if not make:
        return None
    return _found(env, _make(env, installation, told or _say))


def kernel(make: bool = True) -> dict[str, Any] | None:
    """The environment the engine's kernel processes run in, as the engine is handed it
    (``cad._state.places.KERNEL``): the base's Python, its folder, its import path and whether it is this
    installation's own; None when it is not made and ``make`` is false. With ``make``, one not made is made
    now, on first need, by the engine's one making (``MAKING``: its state in ``status``, every asker waiting
    on the same making, each line of it said to the request this need came from, ``TOLD``), unless that making
    failed and the failure is remembered (``Making.remembered``). ``Refused`` when it cannot be, saying what the
    person can do next, with the failure's cause."""
    found = ensure(make=False)
    if found is None and make:
        earlier = MAKING.remembered()
        if earlier is not None:
            raise Refused(earlier.said(), earlier.cause)
        error = MAKING.follow(TOLD.get())
        if error is not None:
            cause = MAKING.cause or "other"
            raise Refused(f"{error}. {_next(cause, RETRY_SECONDS)}", cause)
        found = ensure(told=lambda _line: None)  # made now: its marker read, nothing resolved
    if found is None:
        return None
    return {"python": found.python, "prefix": found.prefix, "path": None if found.path is None else list(found.path),
            "own": found.own}


def _span(seconds: float) -> str:
    """A wait in words: ``40 s``, ``5 min``."""
    return f"{max(1, round(seconds))} s" if seconds < 90 else f"{max(2, round(seconds / 60))} min"


def _next(cause: str, left: float | None) -> str:
    """What the person can do next about a failed making of the base, the engine's (``kernel``): the engine
    tries again by itself ``left`` seconds from now for a failure that can clear by itself (``PASSING``), and
    never until asked for one that cannot; ``RETRY`` tries at once. Where the engine is the CAD app's (``cad mcp``:
    ``launch.APP``), which runs no viewer and whose agent may have no `cad` command, in its own words: it tries again
    as it starts again (a new chat starts it), and a call of its build tool (``RETRY_TOOL``) tries at once."""
    from cad._update.launch import APP

    if APP:
        again = f"{'once this computer is online, ' if cause == 'network' else ''}calling {RETRY_TOOL} again tries now"
        if cause in PASSING and left is not None:
            return f"CAD tries again on a request {_span(left)} from now; {again}."
        return f"CAD does not try again by itself until it starts again (a new chat starts it); {again}."
    if cause in PASSING and left is not None:
        return f"cad tries again on a request {_span(left)} from now; `{RETRY}` tries now, saying each step."
    return f"cad does not try again until the viewer restarts; `{RETRY}` tries again, saying each step."


@dataclass(frozen=True)
class Remembered:
    """A failed making of the base the engine remembers (``Making.remembered``): what it said, its cause, how
    long ago it failed, and how long until the engine tries again by itself (None: not until asked)."""

    error: str
    cause: str
    since: float
    left: float | None

    def said(self) -> str:
        """The failure as a later request is told it: the earlier one, and what the person can do next."""
        return f"{self.error} (its try {_span(self.since)} ago; nothing made since). {_next(self.cause, self.left)}"


class Making:
    """The installation's base made in this process's background, on first need, for whoever needs it
    (``follow``: a kernel process's start, ``kernel``). One making at a time, under the base's own lock as
    every maker's; its lines go to the engine's log and are kept for whoever follows it and for ``status``. A
    failed making is remembered, in this process alone (``remembered``): a kernel process's start is told it at
    once rather than making it again, until a failure that can clear by itself has waited ``RETRY_SECONDS``, or a
    base made by another process is found (``cad run`` makes it itself: ``RETRY``); an engine that restarts
    remembers nothing. ``clock`` is a test's seam."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.changed = threading.Condition()
        self.state: str | None = None  # None: nothing made here; "making", "made" or "failed"
        self.lines: list[str] = []
        self.error: str | None = None
        self.since: float | None = None
        self.clock = clock
        self.cause: str | None = None  # the failed making's (``Refused.cause``)
        self.failed: float | None = None  # when it failed, on ``clock``
        self.reported = False  # whether telemetry was told this failure (``claim``)

    def key(self) -> str | None:
        """The name of this release's base folder (``where``), which a command names the base it needs by: one
        the server makes for it even where the server's own environment carries the kernel."""
        return where(Installation.here()).name

    def start(self) -> bool:
        """The base made on a thread of its own when it is absent and none is being made here: whether it
        is being made now."""
        with self.changed:
            if self.state == "making":
                return True
            if complete(where(Installation.here())) is not None:
                return False
            self.state, self.lines, self.error, self.since = "making", [], None, time.time()
        threading.Thread(target=self._make, name="cad-base", daemon=True).start()
        return True

    def _said(self, line: str) -> None:
        print(f"cad: {line}", file=sys.stderr, flush=True)  # the engine's log
        with self.changed:
            self.lines.append(line)
            self.changed.notify_all()

    def _make(self) -> None:
        cause = None
        try:
            installation = Installation.here()
            _make(where(installation), installation, self._said)
            state, error = "made", None
        except Refused as refused:
            state, error, cause = "failed", str(refused), refused.cause
        except Exception as failure:  # noqa: BLE001 - said, and remembered as the cause no word names
            state, error, cause = "failed", f"{type(failure).__name__}: {failure}", "other"
        if error is not None:
            print(f"cad: {error}", file=sys.stderr, flush=True)
        with self.changed:
            self.state, self.error, self.cause, self.reported = state, error, cause, False
            self.failed = self.clock() if state == "failed" else None
            self.changed.notify_all()

    def remembered(self) -> Remembered | None:
        """The failure of the last making, when a kernel process's start is to be told it rather than make the
        base again: None when the last making did not fail, or a failure that can clear by itself (``PASSING``)
        has waited ``RETRY_SECONDS``, or the base is there now (made by another process). Never makes or
        waits."""
        with self.changed:
            if self.state != "failed" or self.failed is None or self.error is None:
                return None
            since, error, cause = max(0.0, self.clock() - self.failed), self.error, self.cause or "other"
        left = RETRY_SECONDS - since if cause in PASSING else None
        if left is not None and left <= 0:
            return None
        if complete(where(Installation.here())) is not None:
            return None
        return Remembered(error, cause, since, left)

    def claim(self) -> bool:
        """Whether the failure of the last making is to be reported to telemetry now: True once per making that
        failed, to the first that claims it, however many requests are told it."""
        with self.changed:
            if self.state != "failed" or self.reported:
                return False
            self.reported = True
            return True

    def follow(self, told: Callable[[str], None]) -> str | None:
        """The base made, by the making under way here or one started now -- a failure remembered or not: its
        asker reads ``remembered`` first where it is to be told one -- each of its lines said to ``told``, from its
        first, as it comes. None once the base is made, else why not, in one line."""
        if not self.start():
            return None  # made already, or this installation's own environment
        said = 0
        while True:
            with self.changed:
                while len(self.lines) == said and self.state == "making":
                    self.changed.wait()
                lines, state, error = self.lines[said:], self.state, self.error
            for line in lines:
                told(line)
            said += len(lines)
            if state != "making":  # every line it said is among those told
                return error if state == "failed" else None

    def status(self) -> dict[str, Any] | None:
        """The making as ``status`` says it: its state, its last line, how long it has run, and why it
        failed; None when nothing was made here."""
        with self.changed:
            if self.state is None:
                return None
            return {"state": self.state, "line": self.lines[-1] if self.lines else None, "error": self.error,
                    "seconds": round(time.time() - (self.since or time.time()), 1)}


# The engine's making of its base (``Making``): one a process.
MAKING = Making()
# Where a making's lines go when a kernel process's start waits on it (``kernel``): to the request that start is
# for, which the server sets for each request it serves (``cad._viewer.service``: a ``log`` frame of the
# ``making`` stream, which every client says as it comes); else nowhere.
TOLD: contextvars.ContextVar[Callable[[str], None]] = contextvars.ContextVar("cad_making_told",
                                                                             default=lambda _line: None)


# --- making it -------------------------------------------------------------------------------------


# Homebrew's folders for uv (``brew install uv``: Apple silicon, Intel macs, Linux), where ``find_uv`` looks once
# neither uv's installer's folders nor ``PATH`` hold one: an agent app opened from the Dock hands its server
# macOS's short ``PATH``, without them.
HOMEBREW = ("/opt/homebrew/bin", "/usr/local/bin", "/home/linuxbrew/.linuxbrew/bin")


def find_uv(environ: dict[str, str] | None = None, windows: bool = os.name == "nt",
            beside: tuple[str, ...] | None = None) -> str:
    """The person's uv, the one uv cad is run with everywhere (the environments made here, ``cad run``, cad's own
    update, the global install from uv's cache): where uv's own installer puts it first -- ``UV_INSTALL_DIR`` and its
    ``bin``, ``XDG_BIN_HOME``, ``XDG_DATA_HOME/../bin``, ``~/.local/bin`` (on Windows
    ``%USERPROFILE%\\.local\\bin\\uv.exe``) --, then ``uv`` on ``PATH``. Where neither has one (a server an app started
    with a short ``PATH``, a uv another installer put elsewhere), then the uv that started this process (``UV``, which
    uv sets for what it runs: ``uvx``, ``uv tool run``, ``uv run``), and where other installers put it: ``beside`` (this
    Python's scripts folder, where ``pip install uv`` beside cad puts it, then off Windows Homebrew's, ``HOMEBREW``;
    None: those), Cargo's (``CARGO_HOME``'s ``bin``, else ``~/.cargo/bin``: ``cargo install uv``, and uv's installer
    before 0.5), and on Windows WinGet's links and Scoop's shims. cad carries no uv: each is one the person installed.
    On Windows a ``uv.exe`` alone: Windows runs a batch file (a ``.cmd`` shim) through cmd.exe, which reads the ``<``
    and ``>`` of a requirement such as ``cad>=X,<N`` as redirections, so one found only as a batch file is not found.
    ``Refused`` in one line, naming uv's install command, where there is none."""
    environ = os.environ if environ is None else environ
    name = "uv.exe" if windows else "uv"
    home = Path(environ.get("USERPROFILE" if windows else "HOME") or Path.home())
    install, data = environ.get("UV_INSTALL_DIR"), environ.get("XDG_DATA_HOME")
    folders = [install, install and str(Path(install) / "bin"), environ.get("XDG_BIN_HOME"),
               data and str(Path(data).parent / "bin"), str(home / ".local" / "bin")]
    others = [*(beside if beside is not None else (sysconfig.get_path("scripts"), *(() if windows else HOMEBREW))),
              str(Path(environ.get("CARGO_HOME") or home / ".cargo") / "bin")]
    if windows:
        local = Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        others += [str(local / "Microsoft" / "WinGet" / "Links"),
                   str(Path(environ.get("SCOOP") or home / "scoop") / "shims")]
    for found in (*(str(Path(folder) / name) for folder in folders if folder),
                  shutil.which(name, path=environ.get("PATH")), environ.get("UV"),
                  *(str(Path(folder) / name) for folder in others if folder)):
        if found and os.path.isfile(found) and (not windows or found.lower().endswith(".exe")):
            return found
    from cad._update.auto import UV_INSTALL

    raise Refused(f"uv is not found on PATH or where uv's installers put it: install uv (`{UV_INSTALL}`), or install "
                  "cad again with its install command, which installs uv", "uv")


@dataclass(frozen=True)
class Recipe:
    """What makes an environment with uv (``make``): the Python of its virtual environment, what is
    installed in it, and the words said of it. ``release`` and ``source`` are the cad it installs, as
    an installation names them (``Installation``): a release on the index (``source`` None) is asked for
    again with its index page fetched anew when uv's cached page predates it."""

    what: str  # the environment, in words: "the CAD kernel environment", "cad 0.9.1"
    python: str  # the interpreter its virtual environment is made of
    requirement: tuple[str, ...]  # what ``uv pip install`` installs
    release: str
    source: str | None
    making: str  # said before uv starts
    downloading: str  # said before uv is asked online, for what its cache did not hold
    # Said, before uv's reason, of requirements uv finds unsatisfiable together (a model's own packages
    # beside the kernel's pins: ``cad._envs.extras``); None: uv's words alone.
    unsatisfiable: str | None = None
    # uv's own options, handed to ``uv pip install`` as given (an index, find-links, resolution settings:
    # ``cad run``'s), and to ``uv venv`` (the Python's: ``--managed-python``).
    options: tuple[str, ...] = ()
    venv_options: tuple[str, ...] = ()
    # Asked once uv has installed it, before its marker: a requirement to install again and the line said of
    # it, or None (``cad._envs.extras``: an integration a resolution pulled in).
    revise: Callable[[Path], tuple[tuple[str, ...], str] | None] | None = field(default=None, compare=False)
    # uv's settings from the run's caller (``UV_SETTINGS``, as ``NAME``/``value`` pairs; None: this process's
    # own, the base's and a release's), and the folder uv runs
    # in -- a project's, so its uv configuration is read, and the paths of its lock's export resolve -- (None:
    # the environments' own folder, where no project's settings are read).
    environment: tuple[tuple[str, str], ...] | None = None
    folder: str | None = None
    # Asked once the virtual environment is made, before uv installs into it: more of what it installs (a
    # project's lock, exported: ``-r`` and the file), or ``Refused`` in one line.
    before: Callable[[Path], tuple[str, ...]] | None = field(default=None, compare=False)
    # How much it downloads, in words (``about 240 MB``), said where a maker stops waiting for another process that
    # makes it (``WAIT``); None: nothing said of it.
    size: str | None = None


def commands(uv: str, env: Path, recipe: Recipe) -> list[list[str]]:
    """The uv commands that make an environment: a virtual environment of the recipe's Python, then what
    it installs, the files hard links to uv's cache (``LINK``), and a folder of wheels a test names read
    beside the index (``FIND_LINKS_ENV``)."""
    found = os.environ.get(FIND_LINKS_ENV, "").strip()
    links = ["--find-links", found] if found else []
    link = [] if any(option == "--link-mode" or option.startswith("--link-mode=") for option in recipe.options) \
        else ["--link-mode", LINK]
    return [[uv, "venv", "--no-project", "--python", recipe.python, *recipe.venv_options, str(env)],
            [uv, "pip", "install", "--python", str(interpreter(env)), *link, *links, *recipe.options,
             *recipe.requirement]]


def _kernel_download_mb() -> int:
    """About how many megabytes the kernel's extra downloads: the registry's one figure for it."""
    from cad.registry import INTEGRATIONS

    return INTEGRATIONS[EXTRA].download_mb


def kernel_python(installation: Installation) -> tuple[str, tuple[str, ...], str]:
    """The Python an environment that names none is made on (the base, and ``cad run``'s with no ``--python``), its
    ``uv venv`` options, and its line in words: the installation's own, unless its line is newer than the one this
    release runs on (``launch.PYTHON``: a ``uv tool install cad`` on a Python released after cad, 3.15, for which the
    kernel's wheels may not exist yet); then that line, a Python uv manages, fetched on first need, as an environment
    of an integration built for one line is made (``extras.on``)."""
    from cad._update.launch import PYTHON

    own, known = (re.match(r"(\d+)\.(\d+)", version) for version in (installation.python, PYTHON))
    if own is not None and known is not None and (int(own[1]), int(own[2])) > (int(known[1]), int(known[2])):
        return PYTHON, ("--managed-python",), PYTHON
    return installation.executable, (), installation.python


def recipe(installation: Installation) -> Recipe:
    """The base's recipe: ``cad[build123d]`` as the installation installs it, on its own Python where the kernel is
    known to run on it (``kernel_python``)."""
    python, options, said = kernel_python(installation)
    return Recipe(what=WHAT, python=python, requirement=tuple(installation.requirement()),
                  release=installation.release, source=installation.source,
                  making=f"making {WHAT}, once: {LIBRARY}[{EXTRA}] {installation.release} on Python {said}",
                  downloading=f"downloading the CAD kernel (about {_kernel_download_mb()} MB) and what it needs, once",
                  venv_options=options, size=f"about {_kernel_download_mb()} MB")


def _say(line: str) -> None:
    print(f"cad: {line}", file=sys.stderr, flush=True)


def _make(env: Path, installation: Installation, told: Callable[[str], None]) -> dict[str, Any]:
    """The base at ``env`` made (``make``): the import path its Python starts with, and that Python's version,
    asked of it, and its marker, naming the installation that made it and what its key digests, written last."""

    def finish(steps: list[list[str]], seconds: float) -> dict[str, Any]:
        path, version = _probe(env)
        return {"schema": SCHEMA, "key": env.name, "inputs": _inputs(installation),
                "installation": dataclasses.asdict(installation), "path": path, "python_version": version,
                "commands": steps, "seconds": round(seconds, 2), "made": time.strftime("%Y-%m-%dT%H:%M:%S%z")}

    return make(env, recipe(installation), told, finish=finish, marker=MARKER, done=complete)


def make(env: Path, recipe: Recipe, told: Callable[[str], None], *,
         finish: Callable[[list[list[str]], float], dict[str, Any]], marker: str,
         done: Callable[[Path], dict[str, Any] | None]) -> dict[str, Any]:
    """An environment at ``env`` made with uv (``commands``): what was there removed, the virtual
    environment made, the recipe installed -- from uv's cache first, ``--offline``, and from the network
    only for what it does not hold, said in a line first -- and its marker (``finish``'s, written to
    ``marker`` in it) written last, so ``done`` reads it complete. One process makes it while another
    waits (a lock beside it), ``WAIT`` seconds at most where that is set, and one that finds it made meanwhile takes
    that one. Its marker; ``Refused`` in one line when uv cannot make it (``failure``), a file of it cannot be removed
    or written (``_cannot``), or another process was still making it when the wait ended (``busy``). The base
    (``ensure``) and a release's folder (``cad._compat.bridge.releases``) are both made by it."""
    import contextlib

    from cad._engine.file_lock import Busy
    from cad._state.file_lock import exclusive

    def waiting() -> None:
        told(f"waiting for another process that is making {recipe.what}")

    with contextlib.ExitStack() as held:
        try:
            env.parent.mkdir(parents=True, exist_ok=True)
            held.enter_context(exclusive(env.parent / f"{env.name}.lock", waiting=waiting, seconds=WAIT))
        except Busy:
            raise Refused(busy(recipe, WAIT or 0.0), "files") from None
        except OSError as error:
            raise Refused(_cannot(f"the folder {env.parent}", error, recipe.what), _file_cause(error)) from None
        found = done(env)
        if found is not None:
            return found  # made meanwhile, by the process this one waited for
        _remove(env, recipe.what)
        steps = commands(find_uv(), env, recipe)
        told(f"{recipe.making}, in {env}")
        started = time.monotonic()
        venv, install = steps
        folder = Path(recipe.folder) if recipe.folder else env.parent
        result = _uv(venv, folder, recipe.environment)
        if result.returncode == 0:
            extra: tuple[str, ...] = ()
            if recipe.before is not None:
                extra = recipe.before(env)
                install = steps[1] = [*install, *extra]
            result, install = _install(install, folder, recipe, told)
            steps[1] = step = install
            if result.returncode == 0 and recipe.revise is not None:
                again = recipe.revise(env)
                if again is not None:
                    requirement, said = again
                    told(said)
                    again_recipe = dataclasses.replace(recipe, requirement=requirement, revise=None)
                    again_install = [*commands(steps[0][0], env, again_recipe)[1], *extra]
                    result, step = _install(again_install, folder, again_recipe, told)
                    steps.append(step)
        else:
            step = venv
        if result.returncode != 0:
            raise Refused(*_failure(step, result.stderr or result.stdout, recipe, result.returncode))
        written = finish(steps, time.monotonic() - started)
        from cad._internal.atomic_replace import write_bytes_atomic

        try:
            write_bytes_atomic(env / marker, (json.dumps(written, indent=1) + "\n").encode("utf-8"))
        except OSError as error:
            raise Refused(_cannot(str(env / marker), error, recipe.what), _file_cause(error)) from None
    return written


def busy(recipe: Recipe, seconds: float) -> str:
    """That another process was still making the recipe's environment once a maker had waited ``seconds`` for it
    (``WAIT``), in one line that says what to do: try again in a minute, when it may be made."""
    size = f" ({recipe.size}, once)" if recipe.size else ""
    return (f"another process is making {recipe.what}{size}, and it was not made within {_span(seconds)}: try again in "
            "a minute")


def _install(install: list[str], folder: Path, recipe: Recipe,
             told: Callable[[str], None]) -> tuple[subprocess.CompletedProcess, list[str]]:
    """``uv pip install`` as ``install`` says it: from uv's cache first, ``--offline``, and from the network
    only for what it does not hold, said in a line first -- unless the recipe's own options say ``--offline``.
    Its result, and the command that gave it. Where a cutoff of uv's settings keeps out cad's own release
    (``exclude-newer``, ``_cut_off``), every step after is asked with the cutoff lifted for cad alone (``LIFT``)."""
    environment = recipe.environment

    def asked(step: list[str], *offline: str) -> subprocess.CompletedProcess:
        nonlocal install
        result = _uv([*step, *offline], folder, environment)
        if result.returncode != 0 and _cut_off(result) and not set(LIFT) <= set(step):
            install = step = [*step, *LIFT]
            result = _uv([*step, *offline], folder, environment)
        return result

    if "--offline" in recipe.options:
        return asked(install), install
    result = asked(install, "--offline")
    if result.returncode == 0:
        return result, install
    # uv's cache did not hold all of it: from the network, once.
    told(recipe.downloading)
    result = asked(install)
    if result.returncode != 0 and recipe.source is None and _unlisted(result, recipe.release):
        # uv reads an index page it cached (ten minutes, PyPI's): one from before the release was listed says
        # there is none. Asked again, that page alone fetched anew.
        install = [*install, "--refresh-package", LIBRARY, "--refresh-package", SERVER]
        result = _uv(install, folder, environment)
    return result, install


def _probe(env: Path) -> tuple[list[str], str]:
    """The import path the environment's Python starts with -- what a process started in it imports from,
    which the marker records -- and that Python's version (``3.14.6``)."""
    code = "import json, platform, sys; print(json.dumps([sys.path, platform.python_version()]))"
    try:
        done = subprocess.run([str(interpreter(env)), "-I", "-c", code], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=120)
        found = json.loads(done.stdout.strip().splitlines()[-1]) if done.returncode == 0 else None
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired) as error:
        raise Refused(f"{WHAT} made at {env} does not run: {error}", "probe") from None
    if (not isinstance(found, list) or len(found) != 2 or not isinstance(found[0], list)
            or not all(isinstance(item, str) for item in found[0]) or not isinstance(found[1], str)):
        said = (done.stderr or done.stdout).strip().splitlines()
        raise Refused(f"{WHAT} made at {env} does not run: {said[-1] if said else 'it said nothing'}", "probe")
    return found[0], found[1]


def _path(env: Path) -> list[str]:
    """The import path the environment's Python starts with (``_probe``)."""
    return _probe(env)[0]


def _cannot(what: str, error: OSError, environment: str = WHAT) -> str:
    """That ``what`` (a file or folder of ``environment``) cannot be written, in one line: a denial as a
    sandbox's, which this once outside it, or with its permission, makes."""
    if isinstance(error, PermissionError):
        from cad._update.launch import COMMAND

        return (f"the system denies {COMMAND} {what} ({error.strerror or error}); a sandbox that forbids it does: "
                "run this once outside it, or with its permission")
    return f"cannot write {what}: {error.strerror or error}"


def _file_cause(error: OSError) -> str:
    """The cause of a file of the environment that cannot be written (``_cannot``): a denial, else ``files``."""
    return "denied" if isinstance(error, PermissionError) else "files"


# The uv commands this process runs now (``_uv``): an engine that stops takes them with it (``halt``), so
# none goes on writing an environment the next maker removes and makes again.
_RUNNING: set[subprocess.Popen] = set()
_RUNNING_LOCK = threading.Lock()


def uv_environment(settings: tuple[tuple[str, str], ...] | None = ()) -> dict[str, str]:
    """The environment a uv command runs in: this process's, but for uv's resolution settings
    (``UV_SETTINGS``), which are ``settings`` alone -- a run's caller's."""
    found = {name: value for name, value in os.environ.items() if name not in UV_SETTINGS}
    found.update(dict(settings or ()))
    return found


def _uv(step: list[str], folder: Path, settings: tuple[tuple[str, str], ...] | None = None) -> subprocess.CompletedProcess:
    """A uv command run in ``folder`` -- the environments' own, where no project's uv settings are read, or a
    run's project's -- with uv's settings ``settings`` (a run's caller's: ``uv_environment``; None, this
    process's own)."""
    try:
        process = subprocess.Popen(step, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                   env=None if settings is None else uv_environment(settings))
    except OSError as error:
        raise Refused(f"cannot run uv ({step[0]}): {error.strerror or error}", "uv") from None
    with _RUNNING_LOCK:
        _RUNNING.add(process)
    try:
        out, err = process.communicate()
    finally:
        with _RUNNING_LOCK:
            _RUNNING.discard(process)
    return subprocess.CompletedProcess(step, process.returncode, out, err)


def halt() -> None:
    """The uv commands this process runs now killed: the engine is stopping (a making of its base is cut
    short, and made again by the next asker)."""
    with _RUNNING_LOCK:
        running = list(_RUNNING)
    for process in running:
        try:
            process.kill()
        except OSError:
            pass


# What uv says where a cutoff of its settings -- ``exclude-newer``, a cooldown on new uploads, in a person's uv.toml or
# ``UV_EXCLUDE_NEWER`` -- left a package out: ``hint: `cad` was filtered by `exclude-newer` to only include packages
# uploaded before ...``. Every uv that says it takes ``--exclude-newer-package <name>=false``.
CUT_OFF = re.compile(r"`([A-Za-z0-9][A-Za-z0-9._-]*)` was filtered by `exclude-newer`")
# The cutoff lifted for cad alone: the release a making pins is this computer's own, which the server line (``uvx
# --no-config``, no uv.toml read) or cad's own update already installed, so no cutoff keeps it out of an environment;
# every other package stays under it.
LIFT = ("--exclude-newer-package", f"{LIBRARY}=false")


def _cut_off(done: subprocess.CompletedProcess) -> bool:
    """Whether uv says a cutoff of its settings (``CUT_OFF``) left cad itself out."""
    return LIBRARY in CUT_OFF.findall(done.stderr or done.stdout or "")


def _hint(said: str) -> str | None:
    """uv's hint that a cutoff of its settings left a package out (``CUT_OFF``), as uv says it; else None."""
    return next((line.strip().removeprefix("hint:").strip() for line in said.splitlines()
                 if line.strip().startswith("hint:") and CUT_OFF.search(line)), None)


def _unlisted(done: subprocess.CompletedProcess, release: str) -> bool:
    """Whether uv found no ``cad==<release>`` (or the server's) on its index."""
    said = " ".join((done.stderr or done.stdout or "").split())
    return any(f"no version of {name}=={release}" in said for name in (LIBRARY, f"{LIBRARY}[{EXTRA}]", SERVER))


def _remove(env: Path, what: str = WHAT) -> None:
    """What is at ``env`` removed, before an environment is made there (``what``, in words). On Windows a file another process reads
    a moment (a scanner, an indexer) refuses its removal (``WinError 32``, ``5``): the removal goes on
    after a wait (``REMOVE_DELAYS``), from where it stopped."""
    for delay in (*REMOVE_DELAYS, None):
        if not os.path.lexists(env):
            return
        try:
            if env.is_dir() and not env.is_symlink():
                shutil.rmtree(env)
            else:
                env.unlink()
            return
        except OSError as error:
            if delay is None or getattr(error, "winerror", None) not in (5, 32):
                if isinstance(error, PermissionError) and getattr(error, "winerror", None) is None:
                    raise Refused(_cannot(f"{what} at {env}", error, what), "denied") from None
                raise Refused(f"cannot remove {what} at {env} to make it again: {error.strerror or error}",
                              "files") from None
            time.sleep(delay)


def _explained(said: str) -> str:
    """uv's resolver explanation -- the lines after ``╰─▶``, or after ``cause:`` as uv 0.13 says it --
    unwrapped into one line; else ''."""
    lines = said.splitlines()
    at = next((index for index, line in enumerate(lines) if "╰─▶" in line), None)
    if at is not None:
        first = lines[at].split("╰─▶", 1)[1].strip()
    else:
        at = next((index for index, line in enumerate(lines) if line.strip().startswith("cause:")), None)
        if at is None:
            return ""
        first = lines[at].strip()[len("cause:"):].strip()
    found = [first]
    for line in lines[at + 1:]:
        if not line.strip() or line.lstrip().startswith(("hint:", "cause:", "error:")):
            break
        found.append(line.strip())
    return " ".join(found)


# What uv says of a package its cache does not hold, offline: ``Because pandas was not found in the cache``.
UNCACHED = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*(?:\[[^\]]*\])?) was not found in the cache")


def uncached(said: str) -> list[str]:
    """The packages uv says its cache does not hold (``UNCACHED``), each once, in the order said."""
    return list(dict.fromkeys(UNCACHED.findall(said)))


def _last(said: str) -> str:
    """uv's error in one line: its ``error:`` line, and the last ``Caused by:`` beneath it or else its
    hint; else its last line."""
    lines = [line.strip() for line in said.splitlines() if line.strip()]
    errors = [line for line in lines if line.startswith("error:")]
    causes = [line.removeprefix("Caused by:").strip() for line in lines if line.startswith("Caused by:")]
    hints = [line for line in lines if line.startswith("hint:")]
    if errors:
        words = errors[0].removeprefix("error:").strip()
        return f"{words} ({causes[-1]})" if causes else f"{words} ({hints[0]})" if hints else words
    return lines[-1] if lines else "uv said nothing"


def _stopped(code: int | None) -> str | None:
    """The signal that ended uv, by name (``SIGKILL``), where one did (a negative exit status); else None."""
    if code is None or code >= 0:
        return None
    import signal

    try:
        return signal.Signals(-code).name
    except ValueError:
        return f"signal {-code}"


def failure(step: list[str], said: str, recipe: Recipe, code: int | None = None) -> str:
    """Why uv could not make an environment (``recipe``'s), in one line of cad's (``_failure``)."""
    return _failure(step, said, recipe, code)[0]


def _failure(step: list[str], said: str, recipe: Recipe, code: int | None = None) -> tuple[str, str]:
    """Why uv could not make an environment (``recipe``'s), in one line of cad's that says what to do, and
    its cause (``Refused.cause``): a signal that ended it (``code``, its exit status: it gave no reason, and the
    last line it printed is none: ``killed``); a file the system denies it (a sandbox's: ``denied``); the
    network it needs once (``network``); a Python it cannot use (``python``); a package a cutoff of uv's settings
    holds back (``exclude-newer``, with uv's hint), a release no index it reads has, or requirements it cannot
    resolve (``resolve``); else uv's own words (``resolve`` where its resolver explained them, else ``install``)."""
    explained = _explained(said)
    words = explained or _last(said)
    what = recipe.what
    stopped = _stopped(code)
    if stopped is not None:
        why = ", as the system does to a process when memory runs out" if stopped == "SIGKILL" else ""
        return (f"uv was stopped by {stopped} while it made {what}{why}: run this again "
                f"(the last uv said: {_last(said)})"), "killed"
    if DENIED.search(said) and not explained:
        return (f"the system denies uv what {what} needs ({_last(said)}); a sandbox that forbids it does: run this "
                "once outside it, or with its permission"), "denied"
    if NETWORK.search(said):
        missing = uncached(said)
        if missing:  # what the cache lacks, by name: the network is needed once, for it
            return (f"{what} needs the network once, for {', '.join(missing)}, which uv's cache does not hold: "
                    f"{_last(said)}"), "network"
        return f"{what} needs the network once: {_last(said)}", "network"
    if step[1] == "venv":
        return f"uv cannot make {what} on {recipe.python}: {words}", "python"
    hint = _hint(said)
    if hint is not None:  # a cooldown of the person's: cad's own release lifted from it (``LIFT``), not what cad needs
        return f"a cutoff of uv's settings (exclude-newer) holds back what {what} needs: {hint} (uv: {words})", "resolve"
    release = recipe.release
    if recipe.source is None and any(f"no version of {name}=={release}" in explained
                                     for name in (LIBRARY, f"{LIBRARY}[{EXTRA}]", SERVER)):
        return (f"release {release} is on no package index uv reads: {explained}; one of the indexes uv's settings "
                "name (UV_INDEX_URL, UV_DEFAULT_INDEX) must hold it"), "resolve"
    if recipe.unsatisfiable and explained and "unsatisfiable" in explained:
        return f"{recipe.unsatisfiable}: {explained}", "resolve"
    tried = "from its cache" if "--offline" in step else "from its cache, then from the network"
    return (f"uv could not make {what}, {tried}: {words} (the last of what uv said; the rest is kept nowhere)",
            "resolve" if explained else "install")
