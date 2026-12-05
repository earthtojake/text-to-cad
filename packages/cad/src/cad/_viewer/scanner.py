"""What a file is to the viewer, by its path alone: a document a page reads (``is_document_file``), a file a robot's
page reads beside its description (``is_served_cad_asset``), and the path helpers every route spells a file with.

FIDELITY NOTES (each one is a place a "natural" Python spelling diverges)
------------------------------------------------------------------------
* A path a page is sent is spelled with ``/`` (``to_posix_path``), on Windows too (``C:/models/part.step``).
* ``path.extname`` is not ``os.path.splitext`` (see ``content_types``).
"""

from __future__ import annotations

import os

from cad.registry import DOCUMENT_TYPES

from .content_types import extension_of

__all__ = [
    "SOURCE_KINDS",
    "SOURCE_EXTENSIONS",
    "VIEWER_EXTENSIONS",
    "is_document_file",
    "is_hidden_name",
    "is_served_cad_asset",
    "node_basename",
    "to_posix_path",
]

# The CAD files a robot's page may read beside its description, and the document type of each
# (``cad.registry``): every type's extensions but an xbf's, which is a model's document of its own.
SOURCE_KINDS = {extension: entry.id for entry in DOCUMENT_TYPES.values() if entry.id != "xbf"
                for extension in entry.extensions}
SOURCE_EXTENSIONS = frozenset(SOURCE_KINDS)
# What every CAD view lists and opens: every document type's files.
VIEWER_EXTENSIONS = frozenset(extension for entry in DOCUMENT_TYPES.values() for extension in entry.extensions)

# --- path helpers ---------------------------------------------------------


def to_posix_path(value) -> str:
    return str(value or "").replace(os.sep, "/")


# Node treats only "/" as a separator on POSIX, and both "\\" and "/" on win32.
_SEPARATORS = "\\/" if os.name == "nt" else "/"


def node_basename(value: str) -> str:
    """``path.basename``: trailing separators are stripped first.

    ``os.path.basename`` answers ``""`` for ``"/a/b/"`` where Node answers
    ``"b"``, and on POSIX a literal backslash is an ordinary filename
    character — normalising it here would let ``.secret\\x.step`` pass the
    hidden-name gate.
    """
    stripped = value.rstrip(_SEPARATORS)
    if not stripped:
        return ""
    for index in range(len(stripped) - 1, -1, -1):
        if stripped[index] in _SEPARATORS:
            return stripped[index + 1 :]
    return stripped


def is_hidden_name(name) -> bool:
    return str(name or "").startswith(".")


def is_document_file(file_path) -> bool:
    """Whether ``file_path`` is a document a page reads: a CAD file whose own name is not hidden.

    Only the file's own name: a file under a hidden folder is named, never found, and is read all the same.
    """
    name = node_basename(str(file_path or ""))
    return not is_hidden_name(name) and extension_of(name) in VIEWER_EXTENSIONS


def is_served_cad_asset(file_path) -> bool:
    """Whether a robot's page may read this path's bytes as a mesh file its description names
    (``robot_files``): a CAD file but a model's, never a hidden one, and nothing else -- never a
    ``.json``, a config or a key file beside it.

    The hidden check is on the BASENAME only: a file is named by its absolute path, and a hidden
    folder on the way to it is no reason to refuse it.
    """
    text = str(file_path or "")
    if is_hidden_name(node_basename(text)):
        return False
    return extension_of(text) in SOURCE_EXTENSIONS
