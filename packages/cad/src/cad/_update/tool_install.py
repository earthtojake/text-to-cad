"""cad installed globally, as the uv tool ``cad``, by the bridge an earlier release's updater runs (``cli.setup``), and
the command cad's own update takes (``command``: ``cad._update.updater``).

**The install** (``install``): ``uv tool install --managed-python --python 3.14 cad`` (``command``), the newest
release, as the install command and cad's own update take it (``auto_update``); uv's receipt names ``cad`` with no
range, so nothing holds it back later. With the Python flags of cad's own uv calls (``launch.PYTHON``: they change
with any release). Never
``--force``: where uv refuses -- a ``cad`` executable uv did not install is in the way, there is no network -- nothing
is forced, and ``Failed`` carries uv's last line. Bounded: a uv that hangs is stopped (``timeout``). Several at once
make one install: uv locks its tool folder, the others wait, then find cad installed and say so (exit status 0).

BRIDGE-ONLY, the one exception to never forcing: the ``cad`` command 0.10.0 to 0.11.11 wrote in uv's bin folder (``old_launcher``),
which uv would refuse to replace. Where uv's bin folder holds it (``uv tool dir --bin``; on Windows its ``cad.exe``),
it is renamed beside itself first (``ASIDE``). It is deleted once uv ends 0 (one that still runs on Windows stays,
harmless, for the install command to delete), and put back where uv did not, unless uv left a ``cad`` there. Nothing
else is moved: another program's ``cad`` still makes uv refuse. This is how a computer of those releases gets cad
installed globally, by this bridge (``cli.setup``).

uv is the person's, found as everywhere in cad (``base.find_uv``).
Imports the standard library alone at module scope.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

__all__ = ["ASK_SECONDS", "Failed", "command", "find", "install", "old_launcher"]

# How long one ``uv`` question (``uv tool dir --bin``) may take.
ASK_SECONDS = 15.0
# BRIDGE-ONLY: the mark in the first lines of the ``cad`` command 0.10.0 to 0.11.11 wrote, with its revision: ``# `` in
# the sh script and in the ``__main__.py`` of the zip behind 0.11's cad.exe (Windows), ``rem `` in 0.10's cad.cmd.
OLD_LAUNCHER = re.compile(r"(#|rem) cad proxy: \d+")
# BRIDGE-ONLY: the name the old ``cad`` command is renamed to (``_set_aside``): ``<stamp>`` names the run.
ASIDE = ".cad.exe.{stamp}.{n}.old"


class Failed(Exception):
    """The install did not happen: uv not found, refused, failed, or past its time. Its one line says why."""


def find() -> str | None:
    """The person's uv (``auto_update.find_uv``), or None."""
    from cad._update.auto import find_uv

    return find_uv()


def _run(command: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    """``command`` run with no input and no window, its output kept, in an environment that points at nothing of this
    one's Python (``auto_update._UNSET``)."""
    from cad._update.auto import _UNSET

    return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout,
                          env={name: value for name, value in os.environ.items() if name not in _UNSET},
                          creationflags=0x08000000 if os.name == "nt" else 0)  # CREATE_NO_WINDOW


def command(uv: str) -> list[str]:
    """``uv tool install`` of the newest ``cad``, with the Python flags of cad's own uv calls."""
    from cad._update.launch import COMMAND, PYTHON

    return [uv, "tool", "install", "--managed-python", "--python", PYTHON, COMMAND]


def old_launcher(path: Path) -> bool:
    """BRIDGE-ONLY. Whether ``path`` is the ``cad`` command 0.10.0 to 0.11.11 wrote: ``OLD_LAUNCHER`` in its first
    lines (0.11's cad.exe: in the ``__main__.py`` of the zip behind its launcher). A link is never one."""
    import zipfile

    if path.is_symlink() or not path.is_file():
        return False
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                head = archive.read("__main__.py")[:512]
        else:
            with open(path, "rb") as handle:
                head = handle.read(4096)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return False
    return any(OLD_LAUNCHER.match(line.strip()) for line in head.decode("utf-8", "replace").splitlines()[:3])


def _bin(uv: str) -> Path | None:
    """uv's bin folder, as uv names it (``uv tool dir --bin``), or None."""
    try:
        done = _run([uv, "tool", "dir", "--bin"], ASK_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = [line.strip() for line in done.stdout.splitlines() if line.strip()]
    return Path(lines[-1]) if done.returncode == 0 and lines else None


def _set_aside(uv: str) -> tuple[Path, Path] | None:
    """BRIDGE-ONLY. The old ``cad`` command in uv's bin folder renamed beside itself (see the module): where it was
    and where it is now. None where there is none, or it could not be renamed."""
    folder = _bin(uv)
    if folder is None:
        return None
    path = folder / ("cad.exe" if os.name == "nt" else "cad")
    if not old_launcher(path):
        return None
    aside = path.with_name(ASIDE.format(stamp=f"{os.getpid()}-{time.time_ns()}", n=0))
    try:
        os.replace(path, aside)
    except OSError:
        return None
    return path, aside


def _settle(moved: tuple[Path, Path] | None, ok: bool) -> None:
    """BRIDGE-ONLY. What ``_set_aside`` renamed: deleted where uv ended 0 and put a ``cad`` in its place; put back
    where nothing is in its place; else left. Quiet: a file that still runs stays."""
    if moved is None:
        return
    path, aside = moved
    try:
        if not os.path.lexists(path):
            os.replace(aside, path)
        elif ok:
            aside.unlink()
    except OSError:
        pass


def install(uv: str | None = None, *, timeout: float) -> list[str]:
    """cad installed as the uv tool ``cad`` (``command``), ``timeout`` seconds at most: what uv said, line by line.
    ``Failed`` in one line where it was not. The old ``cad`` command set aside first (see the module)."""
    uv = uv or find()
    if uv is None:
        raise Failed("uv is not found")
    moved, ok = _set_aside(uv), False
    try:
        done = _run(command(uv), timeout)
        ok = done.returncode == 0
    except subprocess.TimeoutExpired:
        raise Failed(f"uv did not finish within {timeout:g} s, and was stopped") from None
    except OSError as error:
        raise Failed(f"uv could not run: {error}") from None
    finally:
        _settle(moved, ok)
    said = [line.strip() for line in (done.stderr + "\n" + done.stdout).splitlines() if line.strip()]
    if done.returncode != 0:
        errors = [line for line in said if line.lower().startswith("error")]
        raise Failed((errors or said or [f"uv exited with status {done.returncode}"])[-1])
    return said
