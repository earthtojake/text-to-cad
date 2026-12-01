"""Files by absolute path: the one rule every route applies to a file it is named.

There is no served directory. Every ``?path=`` -- and every path in a request's body -- names a
file by its ABSOLUTE path, anywhere on this machine, and anything else is refused with a 400: a
relative file a launch names is read from the launch's folder before it is registered. Nothing is
refused for WHERE it is: no root, no containment, and no rule about hidden folders on the way to a
file that is named. What leaves as bytes is a document's own files alone, each by the name its read
lists (``document_files``), and the browser's same-origin policy -- no ``Access-Control-*`` header is
ever served (``http_app``) -- keeps another site from reading even those.

A path is a filesystem path, never a URL: nothing here percent-decodes it. On Windows it names its
drive (``C:\\models\\a.step`` or ``C:/models/a.step``); a UNC path (``\\\\host\\share\\a.step``) is
refused, because any web page can make the browser send this server a GET, and a GET must never
send this machine out to the network.
"""

from __future__ import annotations

import os

__all__ = ["absolute_path"]


def absolute_path(ref) -> str:
    """The absolute path ``ref`` names, in this platform's spelling; ``ValueError`` (400) for a ref
    that is not one."""
    if not isinstance(ref, str) or not ref:
        raise ValueError("name the file by its absolute path")
    if "\0" in ref:
        raise ValueError("File path contains an invalid null byte")
    if os.name == "nt":
        drive, rest = os.path.splitdrive(ref.replace("/", "\\"))
        absolute = len(drive) == 2 and drive[1] == ":" and rest.startswith("\\")
    else:
        absolute = ref.startswith("/")
    if not absolute:
        raise ValueError(f"{ref} is not an absolute path: name the file by its absolute path")
    return os.path.abspath(ref)
