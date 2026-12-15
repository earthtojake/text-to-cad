"""Open a viewer page in the person's browser without its token on any command line.

The page's URL carries a link, a credential that lasts until the token is rotated (``app.LINK_EXPIRES``),
and a browser (or the launcher that starts it) is given its URL as an argument, which other local users
may read in the process list. So the browser is given a file instead: a page of one redirect to the URL,
written owner-only (0600) in the engine's own folder, which is this user's alone (``places.folder_refusal``).
It is removed ``KEEP_SECONDS`` after it is written, the browser having read it, by a process of its own
(``_remove_later``), whatever becomes of the process that wrote it: a ``cad viewer`` exits as soon as the
browser is started, a ``cad mcp`` its host starts for one turn as soon as its answer is out, and either may be
killed.
One left all the same (its remover could not start, or was ended with it) is removed by the next open, once
older than that."""
from __future__ import annotations

import html
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Callable

KEEP_SECONDS = 10.0
PREFIX = 'open-'
# The remover of a page (``_remove_later``): a Python of no site and no environment's settings, given how long to wait
# and the file, never the URL.
_REMOVER = ("import os, sys, time\n"
            "time.sleep(float(sys.argv[1]))\n"
            "try:\n"
            "    os.unlink(sys.argv[2])\n"
            "except OSError:\n"
            "    pass\n")


class CannotOpen(Exception):
    """No browser could be opened here, said in words (no display, no opener, a refused folder)."""


def redirect_page(url: str) -> bytes:
    """A page that only navigates to ``url``, sending no referrer."""
    return ('<!doctype html><html><head><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            f'<meta http-equiv="refresh" content="0;url={html.escape(url, quote=True)}"><title>CAD</title></head>'
            f'<body><script>location.replace({json.dumps(url)})</script></body></html>\n').encode('utf-8')


def _sweep(folder: Path) -> None:
    """Remove the redirect files an earlier open left past their time."""
    stale = time.time() - KEEP_SECONDS
    for found in folder.glob(f'{PREFIX}*.html'):
        try:
            if found.lstat().st_mtime < stale:
                found.unlink()
        except OSError:
            pass


def _remove_later(path: Path) -> None:
    """``path`` removed ``KEEP_SECONDS`` from now by a process of its own (``_REMOVER``), which this one's end does not
    end: a session of its own on macOS and Linux; on Windows a process group of its own, out of this one's job where
    the job allows it (an agent app that closes the job of what it ran ends every process in it). This process waits
    on it while it lasts. Where none can be started, a thread of this one removes it, if this one lasts as long."""
    from cad._state import places

    command = [sys.executable, '-I', '-S', '-c', _REMOVER, str(KEEP_SECONDS), str(path)]
    for flags in (places.detached(breakaway=True), places.detached()):
        try:
            # Standing at the root, so no folder is held while it waits (Windows keeps a process's folder).
            remover = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, cwd=os.path.abspath(os.sep), **flags)
        except (OSError, ValueError):
            continue  # a job that allows no breakaway refuses the first; no interpreter to start refuses both
        threading.Thread(target=remover.wait, name='cad-browser-open', daemon=True).start()
        return

    def remove() -> None:
        time.sleep(KEEP_SECONDS)
        try:
            path.unlink()
        except OSError:
            pass

    threading.Thread(target=remove, name='cad-browser-open', daemon=True).start()


def display_refusal(environ=None) -> str | None:
    """Why no browser can be shown to the person from this process, or None: a remote shell with no
    forwarded display, or a POSIX desktop-less session (no X11 or Wayland display), where Python's
    ``webbrowser`` would fall back to a console browser nobody sees."""
    environ = os.environ if environ is None else environ
    if os.name == 'nt':
        return None
    shown = environ.get('DISPLAY') or environ.get('WAYLAND_DISPLAY')
    if (environ.get('SSH_CONNECTION') or environ.get('SSH_TTY')) and not shown:
        return 'this is a remote session with no display to open a browser on'
    if sys.platform != 'darwin' and not shown:
        return 'there is no display to open a browser on'
    return None


def open_page(url: str, *, opener: Callable[[str], bool] = webbrowser.open) -> Path:
    """Open ``url`` in the browser through an owner-only redirect file; the file's path, or
    ``CannotOpen`` when no browser can be opened here (the file is removed at once when one did
    not)."""
    from cad._state import places

    refusal = display_refusal()
    if refusal is not None:
        raise CannotOpen(refusal)

    folder = places.engine_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as error:
        raise CannotOpen(f"the runtime folder {folder} cannot be made: {error.strerror or error}") from error
    refusal = places.folder_refusal(folder)
    if refusal is not None:
        raise CannotOpen(refusal)
    _sweep(folder)
    path = folder / f'{PREFIX}{secrets.token_hex(8)}.html'
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(descriptor, 'wb') as handle:
        handle.write(redirect_page(url))
    try:
        opened = opener(path.as_uri())
    except Exception as error:  # noqa: BLE001 - any opener's failure is "no browser here"
        opened, reason = False, str(error)
    else:
        reason = 'no browser could be started here (no display, or no browser to open)'
    if not opened:
        path.unlink(missing_ok=True)
        raise CannotOpen(reason)
    _remove_later(path)
    return path
