"""Local PNG clipboard delivery for the viewer's explicit snapshot action."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from cad._engine import executables

MAX_PNG_BYTES = 20 * 1024 * 1024


class NoClipboard(OSError):
    """This computer has no clipboard the viewer can put a picture on: no tool for one (Windows, where the viewer runs
    none; a Linux with neither ``wl-copy`` nor ``xclip``), or a tool that reached none (``xclip`` with no display)."""


def copy_png(data: bytes) -> None:
    """``data``, a PNG, put on this computer's clipboard: ``osascript`` on macOS, else ``wl-copy``, else ``xclip``.
    ``ValueError`` for anything but a PNG of at most 20 MiB, ``NoClipboard`` where it cannot be put there."""
    if len(data) > MAX_PNG_BYTES or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Expected a PNG image of at most 20 MiB")
    try:
        if sys.platform == "darwin":
            # Only the generated temporary path is passed as data, never script text.
            with tempfile.TemporaryDirectory(prefix="cad-clipboard-") as directory:
                image = Path(directory) / "snapshot.png"
                image.write_bytes(data)
                subprocess.run(["/usr/bin/osascript", "-e", 'on run argv\nset the clipboard to (read POSIX file (item 1 of argv) as «class PNGf»)\nend run', str(image)], check=True, capture_output=True, timeout=10)
        elif wayland := executables.find("wl-copy"):  # each tool by its absolute path, never the working folder's
            # Neither's output is captured: each leaves a process behind that serves the clipboard, and it would hold
            # the pipe open, the run waiting on it.
            subprocess.run([wayland, "--type", "image/png"], input=data, check=True, timeout=10)
        elif x11 := executables.find("xclip"):
            subprocess.run([x11, "-selection", "clipboard", "-t", "image/png"], input=data, check=True, timeout=10)
        else:
            raise NoClipboard("no clipboard tool: neither wl-copy nor xclip is installed")
    except NoClipboard:
        raise
    except (OSError, subprocess.SubprocessError) as error:  # the tool failed, hung or could not be run
        raise NoClipboard(f"the clipboard tool reached no clipboard: {error}") from error
