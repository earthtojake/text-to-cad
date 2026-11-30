"""Sharing a file: its view bundle kept in its folder of cad's cache, and its files -- the file itself and the assets
its viewing reads, never code --, uploaded to the share service where its share lacks them, for anyone with its link
to open in the hosted viewer and to download (``cad share``, ``cad_server.cli.share``); and a share's files written
into a folder (``cad import``, ``cad_server.cli.import_``; the engine's **Sharing**). A share is of one file, named by
its canonical path: a model is shared by its ``.xbf``, and a file that moves is another file, which shares to another
link.

What is here is the client's half of the protocol, ``cad-share/2``, the standard library alone:

- **names** (``Share.new``): a share's id (16 random bytes, never text that begins with ``-``), its write secret and
  its delete secret (32 each), every one from ``secrets``, base64url without padding. The id is the capability: the service derives from it the key it
  seals the share with, and keeps neither; of the two secrets it keeps only each one's SHA-256 (``digest``);
- **links** (``Share.view``, ``Share.zip``, ``Share.remove``): ``<origin>/<id>``, ``<origin>/<id>.zip`` (its files),
  and ``<origin>/<id>#delete=<secret>``, whose part after ``#`` no browser sends to a server;
- **the view** (``view_files``): ``manifest.json`` and every file it lists but ``LEFT_OUT``'s, each a path the
  protocol takes (``sharable``), a regular file inside the bundle and the bytes the manifest says, in reading order
  (``reading``): the bundle is taken as its manifest lists it, and nothing else of it is read; its document named by
  the share's own id for it (``document_of``), never this computer's, a digest of the file's path;
- **its files** (``Sources``, ``file_sources``): the file itself -- a model's ``.xbf`` alone, whatever its build
  closure names --; a robot description's mesh files (``file_sources``) and a KiCad board's or schematic's project
  (``kicad_sources``): its project file, its project's own libraries, a board's 3D model files and rules, a
  schematic's sheets, each at their paths under the files' root (``root_of``: its project, never the home folder; a file
  outside it is left out, and said). Only assets, never code: a file of no kind ``ASSETS`` lists for the document's
  kind is left out, and said, and ``send`` refuses a share that would hold one (``asset``). Never an installed library
  (KiCad's are KiCad's), nor a version control's file (``controlled``). Each is judged as the file it would read, every
  segment of its path resolved (``_judged``): through a link only to a file inside the root that is an asset too, read
  once (``_open_regular``: never a pipe or a device), and sent as the bytes it was judged by or not at all
  (``File.read``);
- **the packs** (``Packer``): each file the share lacks as one gzip member (RFC 1952: mtime 0, no name), back to
  back, the view's files first, a pack closed at ``PACK_BYTES`` and a member that does not fit the room left going
  on into the next, so a file of any size travels; a pack is named by the lowercase hex SHA-256 of its bytes; two
  files of the same bytes are one member, named twice;
- **the API** (``send``, ``delete``, ``download``): ``PUT /v1/shares/<id>/packs/<pack id>``, ``UPLOADS`` at a time as
  each pack closes, then the commit of the share's manifest, ``PUT /v1/shares/<id>``; ``DELETE /v1/shares/<id>``; and
  ``GET /<id>.zip``, a share's files. With ``urllib``, in the calling process, so an agent app's sandbox sees the
  connection and its network rules apply; proxies as ``urllib`` takes them from the environment. A 429 waits for its
  ``Retry-After``; a commit's 409 that names missing packs sends the files in them again (``RESENDS`` times at most),
  and one that names none commits again, once. A connection that cannot be made, or an answer that is not the
  service's (a proxy's refusal: no JSON ``error``), is ``Unreachable``; the service's own refusal is ``Refused``, with
  its ``error`` and ``hint``;
- **an import** (``import_link``, ``zip_entries``, ``unpack``, ``shared_file``, ``import_record``): a share's zip
  read as the service makes one, one folder of files, and written into a folder through one made beside it, refusing
  any entry that would land outside it, and any that would make a later command there run what a version control's
  settings name (a ``.git``: ``controlled``, ``unsafe_folder``), and the whole zip where any entry is no asset of the
  share's kind (``kind_of``, ``asset``, ``Foreign``: a hidden file, a script, an agent's settings); nothing of it is
  run; the shared file found among them (a model's ``.xbf``, a file document's file), which the library keeps with
  the link it came from;
- **a share's link as a document's name** (``document_link``, ``copy_of``, ``local``): wherever cad takes a
  document, a share's view link of the service this computer shares with or of cad.fun names this computer's copy of
  it -- the file it shared under that link, else the file an import of it wrote, as the library holds them --, a
  ``#<selector>`` after it the same in the copy as in the share; a link this computer has no copy of is refused in a
  line naming the import that makes one (``NoCopy``);
- **what is kept** (``change``): the person's agreement and whether sharing is on (the settings' ``share`` section:
  ``{"agreed": <ISO time>, "on": false}``, on where ``on`` is absent); in the library (``cad_server.engine.library``,
  which this user alone may read), each shared file's entry's ``shares``, by each service's origin: its view link, its
  two keys and its expiry (``record_of``, which ``records`` makes again), and an imported file's entry's
  ``imported``, the link it came from (``import_record``); and in the shared file's own folder of the cache
  (``folder_of``, ``<cache>/documents/<id>/``): its view bundle (``VIEW``), made only when it is shared and written
  over at each share, the base the next one reuses; where each file of the share's last commit lives
  (``STORED``); and the lock one ``cad share`` of the file holds at a time (``LOCK``, ``held``). A command asks the
  running server to write them (``{"op": "share"}``: ``answer``), which writes the library as it writes every change
  of it, and writes them itself where none answers. As a share is kept or dropped, the share's files of a folder that
  no live share's file names are removed (a share deleted, expired, or never committed). Nothing in the cache is
  needed: deleted, the next share makes the bundle again and keeps its link, whose keys are the library's.

The id and the two secrets leave this module only inside the links, in the library, and where the protocol puts them in
a request -- the id in its path, the write secret as its ``Authorization``, the delete secret as a hash, or as a
delete's ``Authorization`` --: never in an exception's words (but a view link a command was given, said back:
``NoCopy``), a log, telemetry or the cache, where ``STORED`` names a share by its id's SHA-256 (``Share.named``).
"""

from __future__ import annotations

import base64
import contextlib
import gzip
import hashlib
import json
import os
import posixpath
import re
import secrets
import shutil
import stat
import sys
import time
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO

if TYPE_CHECKING:
    import zipfile

FORMAT = "cad-share/2"
SECTION = "share"
EXPIRY_DAYS = 7
# What a share keeps in its file's folder of the cache (``folder_of``): the view bundle, where each file of its last
# commit lives, and the lock of the one ``cad share`` of the file at a time.
VIEW = "view"
STORED = "stored.json"
LOCK = "share.lock"
MANIFEST = "manifest.json"
# Left out of every share: the picture a page last kept, which may be of an earlier version of the document.
LEFT_OUT = frozenset({"thumbnail.png"})
# The kinds whose page reads the document's own file itself (an .xbf, a STEP): no bundle is made of one, and its
# share's view is its manifest and that file, ``document`` and its suffix (``kernel_files``): the shared file's own
# bytes, which its files hold too, one member of a pack named twice, so nothing more travels.
KERNEL = frozenset({"xbf", "step"})
# The kinds whose share's view is the shared file alone, as a kernel document's is (``kernel_files``): those, and a
# DXF, whose page draws its file itself. A DXF's files are still a file document's, its zip among them.
VIEWED_AS_FILE = KERNEL | {"dxf"}
DOCUMENT = "document"
# The kinds whose page reads their project's design files itself and plots them (a KiCad board, a schematic): no bundle
# is made of one, and its share's view is its manifest and those files, each at ``files/`` and its path among the
# share's files (``kicad_files``): the same bytes its files hold, so nothing more travels. Of each, the files its page
# reads, by their suffixes: a board and the ``.kicad_pro`` beside it; a schematic's sheets and its project file.
KICAD = frozenset({"kicad_pcb", "kicad_sch"})
KICAD_FILES = "files/"
_KICAD_READ = {"kicad_pcb": (".kicad_pcb", ".kicad_pro"), "kicad_sch": (".kicad_sch", ".kicad_pro")}
# Why a file of a document was left out of its share (``Sources.left_out``), in a line's words: what ``cad share``
# says of each, and a shared robot's page of a file its description names (``robot_view``).
LEFT_OUT_SAID = {"outside": "left out, outside the project", "gone": "left out, no longer on the disk",
                 "name": "left out, named in a way a share cannot hold",
                 "control": "left out, a version control's file (a .git folder's), which no share holds",
                 "kind": "left out, not a design file of it (a share holds no code)",
                 "link": "left out, a link to a file that is not a design file of it inside the project (a share "
                         "takes a link only to one)",
                 "special": "left out, not a file but a pipe, a device or a socket, which no share reads"}
# The kinds whose page resolves a robot from its files itself (a URDF, an SRDF): no bundle is made of one, and its
# share's view is its manifest and the robot's files, each at ``files/`` and its path among the share's files
# (``robot_files``): the same bytes its files hold, so nothing more travels.
ROBOT = frozenset({"urdf", "srdf"})
ROBOT_FILES = "files/"
# The layout that view's manifest is of: a view bundle's (``viewer.bundle.FORMAT``, which a page reads alike).
VIEW_FORMAT = "view-bundle/1"
# A robot description's mesh files, by their suffixes (``cad.urdf``'s known ones).
_MESHES = frozenset({".stl", ".dae", ".obj", ".3mf", ".glb", ".gltf", ".ply"})
# What a share of each kind of document holds among its files, and nothing else (law 15): the file itself and the
# assets its own viewing reads -- a robot's meshes, an SRDF's URDF, a KiCad project's design files (its project file,
# rules, library tables, footprints, symbols, 3D models, sheets) -- each by its suffix, or by its whole name where KiCad
# gives it none. Never code: a file of any other kind is left out of a share, and said, whatever names it (a model's
# build closure, a project's folder, a reference in a file), and ``send`` refuses a share that would hold one.
ASSETS: dict[str, frozenset[str]] = {
    "xbf": frozenset({".xbf"}), "step": frozenset({".step", ".stp"}), "stl": frozenset({".stl"}),
    "glb": frozenset({".glb"}), "threemf": frozenset({".3mf"}), "dxf": frozenset({".dxf"}),
    "urdf": frozenset({".urdf", *_MESHES}), "srdf": frozenset({".srdf", ".urdf", *_MESHES}),
    "kicad_pcb": frozenset({".kicad_pcb", ".kicad_pro", ".kicad_dru", "fp-lib-table", "sym-lib-table", ".kicad_mod",
                            ".kicad_sym", ".lib", ".dcm", ".step", ".stp", ".wrl", ".wrz", ".igs", ".iges"}),
    "kicad_sch": frozenset({".kicad_sch", ".kicad_pro", "sym-lib-table", ".kicad_sym", ".lib", ".dcm"}),
}
# Each kind in a line's words: what a share of it is of.
KIND_WORDS = {"xbf": "a model", "step": "a STEP", "stl": "an STL", "glb": "a GLB", "threemf": "a 3MF", "dxf": "a DXF",
              "urdf": "a URDF", "srdf": "an SRDF", "kicad_pcb": "a KiCad board", "kicad_sch": "a KiCad schematic"}
# Where a pack is closed: half the most a pack may be by the service's default (``MAX_PACK_BYTES``, 8 MiB).
PACK_BYTES = 4 * 1024 * 1024
# How many packs are uploaded at a time.
UPLOADS = 4
# The most files a share holds over its two maps, the view's and its files, and the longest path of one, in bytes of
# UTF-8 (the protocol's).
MOST_FILES = 200_000
PATH_BYTES = 1024
# The longest name of a share (the protocol's: in characters as a browser counts them, UTF-16's).
NAME_CHARACTERS = 200
# What a share's name is where its document's gives nothing a manifest takes.
UNNAMED = "share"
# The most of a share's zip an import downloads, and the most it writes out of it: a share is at most 256 MiB as the
# service stores it (``MAX_SHARE_BYTES``, by default), its files compressed.
ZIP_BYTES = 1024 * 1024 * 1024
IMPORT_BYTES = 4 * 1024 * 1024 * 1024
# The names Windows gives its devices, which no file there takes (``con.py`` neither): the consoles' too, and the ports
# numbered by a superscript digit, which it reads as that digit.
_DEVICES = frozenset({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                      *(f"{port}{n}" for port in ("COM", "LPT") for n in (*"0123456789", "\u00b9", "\u00b2", "\u00b3"))})
# The folders of a version control, whose settings name commands that an ordinary command run in the folder they
# are in, or below it, runs: git's (``core.fsmonitor``, which ``git status`` runs; a hook, an alias, a pager,
# ``core.sshCommand``), Mercurial's hooks, and the like of Subversion, Bazaar, Darcs, Jujutsu, Pijul and Fossil (a
# checkout's database). Agents, shell prompts and editors run such commands unasked, so no share holds a file in one:
# ``cad share`` leaves it out, saying so, the service refuses a manifest that names one, and ``cad import`` writes
# none, whoever made the share. Each as ``_folded`` spells it.
CONTROL = frozenset({".git", ".hg", ".svn", ".bzr", "_darcs", ".jj", ".pijul", ".fslckout", "_fossil_"})
# Windows' short names of them (``GIT~1``, as git's ``core.protectNTFS`` refuses), the first six letters of each and
# a number.
_SHORT = re.compile(r"(?:git|hg|svn|bzr|jj|pijul|fslcko)~[0-9]+")
# What git takes a folder for a repository by, wherever it lies, with no ``.git``: its bare form, a ``HEAD`` file
# beside an ``objects`` and a ``refs`` folder.
BARE = frozenset({"head", "objects", "refs"})
# The code points HFS+ ignores in a name (git's ``core.protectHFS``): ``.g‌it`` opens ``.git`` there.
_IGNORED = frozenset("‌‍‎‏‪‫‬‭‮⁪⁫⁬⁭⁮⁯﻿")
# How many times a commit's 409 naming missing packs has their files sent again before the share fails.
RESENDS = 2
# A 429's waits for one request: each its ``Retry-After`` (``WAIT`` where it names none), of ``LONGEST_WAIT`` at most.
WAITS = 10
WAIT = 5.0
LONGEST_WAIT = 120.0
# How long one request may take: a pack of ``PACK_BYTES`` over a slow link.
TIMEOUT_SECONDS = 120.0
# The most of an answer read: every answer of the API is a small JSON object, the longest a 409's missing packs.
ANSWER_BYTES = 1024 * 1024
# How often a wait for another holder of a document's lock looks again.
_POLL_SECONDS = 0.1

_ID = re.compile(r"[A-Za-z0-9_-]{22}")
_SECRET = re.compile(r"[A-Za-z0-9_-]{43}")
_HEX = re.compile(r"[0-9a-f]{64}")


class Unsharable(ValueError):
    """A bundle a share cannot hold as the protocol says: its words."""


class Unreachable(ConnectionError):
    """No answer of the service's: the connection could not be made, or something else answered for it."""


class Cut(Unreachable):
    """An answer of the service's that stopped part way: its status and headers came, then the connection was closed,
    reset or went silent before its body was whole."""


class Refused(Exception):
    """The service's own refusal of ``what`` (``a pack``, ``the share's manifest``, ``the delete``): its status,
    ``error`` and ``hint``, and the packs a commit's 409 found missing (``missing``)."""

    def __init__(self, status: int, error: str, hint: str = "", *, what: str = "the request",
                 missing: tuple[str, ...] = ()) -> None:
        super().__init__(f"{error} ({hint})" if hint else error)
        self.status, self.error, self.hint, self.what, self.missing = status, error, hint, what, missing


class Busy(Exception):
    """Another holder kept a document's lock for the whole of the wait (``held``)."""


class Damaged(ValueError):
    """A share's zip that is not one the service makes (``zip_entries``, ``unpack``, ``download``): its words."""


class Unsafe(Damaged):
    """A share's zip, or the folder an import would write it into, that would make a later command there run what a
    version control's settings name (``controlled``, ``unsafe_folder``): the path, in its words."""


class Foreign(Damaged):
    """A share's zip that holds a file no share of its kind holds (``zip_entries``: ``asset``), or whose files are of
    no kind this release shares: the first such entry (``entry``, by its name in the zip, None where its files are of
    no kind) and the kind (``kind``, None for none). No share cad makes holds one: nothing of the zip is written."""

    def __init__(self, entry: str | None, kind: str | None, paths: list[str] = ()) -> None:
        if entry is not None and kind is not None:
            words = f"it holds {entry}, which is no file of {KIND_WORDS.get(kind, 'a document')}'s share"
        else:
            named = ", ".join(list(paths)[:5]) + (", ..." if len(paths) > 5 else "")
            words = f"its files ({named or 'none'}) are of no kind this release of cad shares"
        super().__init__(words)
        self.entry, self.kind = entry, kind


def _token(size: int) -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(size)).rstrip(b"=").decode("ascii")


def _ident() -> str:
    """A new share's id: 16 random bytes, drawn again while their text begins with ``-`` (one draw in 64), which a
    command line reads as an option (``cad import <id>``)."""
    while (ident := _token(16)).startswith("-"):
        pass
    return ident


def digest(secret: str) -> str:
    """A secret as the service keeps it: the lowercase hex SHA-256 of its 43-character text (its ASCII bytes), never
    of the bytes it decodes to; the service hashes an ``Authorization`` bearer's text the same way."""
    return hashlib.sha256(secret.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Share:
    """One share's names: its id and its two secrets (the module), and the origin it lives at."""

    service: str
    id: str
    write: str
    delete: str

    @classmethod
    def new(cls, service: str) -> Share:
        return cls(service, _ident(), _token(32), _token(32))

    @property
    def view(self) -> str:
        """The view link: the id is the capability, so the link holds nothing else."""
        return f"{self.service}/{self.id}"

    @property
    def zip(self) -> str:
        """The files' link: the share's files, the document and its assets, as a zip of one folder."""
        return f"{self.service}/{self.id}.zip"

    @property
    def remove(self) -> str:
        return f"{self.service}/{self.id}#delete={self.delete}"

    @property
    def named(self) -> str:
        """The share as the cache names it (``STORED``): its id's lowercase hex SHA-256, never the id."""
        return hashlib.sha256(self.id.encode("ascii")).hexdigest()

    def __repr__(self) -> str:  # never the id or a secret, wherever a share is printed
        return f"Share({_host(self.service)!r})"


# --- the view ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class File:
    """One file a share holds: its path in the share (in the view bundle, or under the files' root), its bytes'
    SHA-256 and size, and where it is; or, for a file a share holds as it made it (``view_files``: the bundle's
    manifest and structure, named by the share), its bytes (``data``)."""

    path: str
    sha256: str
    size: int
    source: Path
    data: bytes | None = None

    def read(self) -> bytes:
        """Its bytes, still the ones that were judged and read of it (``Unsharable`` for a file changed since: other
        bytes, a link where the file was, a pipe or a device), never more than its size: whatever is at its place
        now, what is sent is the bytes the share's files were judged by, or nothing."""
        if self.data is not None:
            data = self.data
        else:
            try:
                with _open_regular(self.source) as handle:
                    data = handle.read(self.size + 1)
            except OSError:  # gone, a link at its place, a pipe or a device (``_Special``)
                raise Unsharable(f"{self.path} changed while it was shared: share it again") from None
        if len(data) != self.size or hashlib.sha256(data).hexdigest() != self.sha256:
            raise Unsharable(f"{self.path} changed while it was shared: share it again")
        return data

    def copy_to(self, target: Path) -> None:
        """Its bytes written at ``target``, as ``read`` takes them but a block at a time, never held whole: the ones
        it was judged by, else ``Unsharable`` (``target`` then removed), whatever is at its place now."""
        if self.data is not None:
            target.write_bytes(self.read())
            return
        found, size = hashlib.sha256(), 0
        try:
            with _open_regular(self.source) as handle, open(target, "wb") as out:
                while size <= self.size and (chunk := handle.read(min(1 << 20, self.size + 1 - size))):
                    found.update(chunk)
                    size += len(chunk)
                    out.write(chunk)
        except OSError:  # gone, a link at its place, a pipe or a device (``_Special``)
            size = -1
        if size != self.size or found.hexdigest() != self.sha256:
            target.unlink(missing_ok=True)
            raise Unsharable(f"{self.path} changed while it was shared: share it again")


class _Special(OSError):
    """A path that reaches no regular file: a pipe, a device, a socket, a folder."""


@contextlib.contextmanager
def _open_regular(path: Path | str) -> Iterator[BinaryIO]:
    """The regular file at ``path`` open to read, as the one file it is: never through a link at its last segment
    (``O_NOFOLLOW``, where the system has it), never waiting on a pipe or reading a device (``O_NONBLOCK``, and the
    opened file's own ``fstat``: ``_Special`` for anything but a regular file). What is judged of a file, and then read
    of it, is the file this opened."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0) \
        | getattr(os, "O_CLOEXEC", 0)
    descriptor = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise _Special(f"{path} is no regular file")
        if getattr(os, "O_NONBLOCK", 0) and hasattr(os, "set_blocking"):
            os.set_blocking(descriptor, True)
        handle = os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise
    with handle:
        yield handle


def sharable(path: object) -> bool:
    """Whether ``path`` is one a share's manifest takes: relative, ``/`` separated, with no empty, ``.`` or ``..``
    segment, at most ``PATH_BYTES`` bytes of UTF-8 (the protocol's); so that it names one file on every system,
    printable, with no ``\\`` or ``:``; and in no version control's folder (``controls``)."""
    if not isinstance(path, str) or not path or not path.isprintable() or "\\" in path or ":" in path:
        return False
    try:
        size = len(path.encode("utf-8"))
    except UnicodeEncodeError:
        return False
    parts = path.split("/")
    return size <= PATH_BYTES and all(part not in ("", ".", "..") and not controls(part) for part in parts)


def _folded(segment: str) -> str:
    """A path's segment as the file systems that open it compare it: without the code points HFS+ ignores, before an
    NTFS stream's ``:`` (``.git::$INDEX_ALLOCATION`` opens ``.git``), composed, without the dots and spaces Windows
    drops from a name's end, case folded."""
    name = "".join(character for character in segment if character not in _IGNORED).split(":", 1)[0]
    return unicodedata.normalize("NFC", name).rstrip(". ").casefold()


def controls(segment: str) -> bool:
    """Whether a path's segment names a version control's folder (``CONTROL``) on some system: as any of them
    compares it (``_folded``), or as Windows' short name of it (``GIT~1``)."""
    name = _folded(segment)
    return name in CONTROL or _SHORT.fullmatch(name) is not None


def controlled(paths: list[str]) -> str | None:
    """The first of ``paths`` (``/`` separated, under one folder) that would make a later command in that folder or
    below it read settings that run commands, or None: one with a segment that names a version control's folder
    (``controls``), or a ``HEAD`` beside an ``objects`` and a ``refs`` folder, which git takes for a repository
    wherever it lies (its bare form, ``BARE``), the one folder too."""
    children: dict[str, dict[str, str]] = {}
    for path in paths:
        parts = path.split("/")
        if any(controls(part) for part in parts):
            return path
        for depth in range(len(parts)):
            folder = "/".join(parts[:depth])
            children.setdefault(folder, {}).setdefault(_folded(parts[depth]),
                                                       path if depth == len(parts) - 1 else "")
    for folder, names in children.items():
        if BARE <= names.keys() and names["head"]:
            return names["head"]
    return None


def reading(file: File) -> tuple[int, str]:
    """A file's place in the order a page reads a bundle, which new files are packed in: ``manifest.json``,
    ``structure.json``, ``names/...``, the other files at the bundle's root, the meshes (``parts/...`` but each part's
    ``elements.json``, and ``meshes/...``), each part's ``elements.json``, then the rest; by path within each."""
    path = file.path
    if path == MANIFEST:
        place = 0
    elif path == "structure.json":
        place = 1
    elif path.startswith("names/"):
        place = 2
    elif "/" not in path:
        place = 3
    elif path.startswith("parts/") and path.rsplit("/", 1)[1] == "elements.json":
        place = 5
    elif path.startswith(("parts/", "meshes/")):
        place = 4
    else:
        place = 6
    return place, path


def _digest_of(path: Path | str) -> tuple[str, int]:
    """The SHA-256 and size of the regular file at ``path``, read as ``_open_regular`` opens it."""
    with _open_regular(path) as handle:
        return _digested(handle)


def _digested(handle: BinaryIO) -> tuple[str, int]:
    found, size = hashlib.sha256(), 0
    while chunk := handle.read(1 << 20):
        found.update(chunk)
        size += len(chunk)
    return found.hexdigest(), size


def document_of(share: Share) -> str:
    """The id a share's view names its document by, in place of the one this computer names it by (``ids.file_id``,
    a digest of the file's path that anyone could test guesses of the person's folders against): one made from the
    share's id alone, so the same in every commit of the share, which a page keeps what it remembers of the document
    by, and of no path."""
    import uuid

    return str(uuid.UUID(bytes=hashlib.sha256(f"{FORMAT} document {share.id}".encode("ascii")).digest()[:16],
                         version=4))


def view_files(folder: Path, share: Share | None = None) -> list[File]:
    """The files of the bundle in ``folder`` that a share holds, in reading order (``reading``): ``manifest.json``, and
    every file it lists but ``LEFT_OUT``'s, each a path a share takes (``sharable``), a regular file inside the folder
    and the bytes the manifest says (its ``sha256`` and ``bytes``). Anything else is ``Unsharable``, in its words.

    For ``share``, the bundle names its document as the share does (``document_of``), never as this computer does:
    the manifest's ``document.id``, the file's id here, a digest of its path, is the share's id for it."""
    manifest = folder / MANIFEST
    try:
        raw = manifest.read_bytes()
    except FileNotFoundError:
        raise Unsharable("the folder holds no view bundle: it has no manifest.json") from None
    try:
        told = json.loads(raw.decode("utf-8"))
        listed = told.get("files")
    except (UnicodeDecodeError, ValueError, AttributeError):
        told, listed = None, None
    if not isinstance(listed, dict):
        raise Unsharable("the view bundle's manifest.json lists no files")
    if len(listed) + 1 > MOST_FILES:
        raise Unsharable(f"the view bundle holds {len(listed) + 1} files, more than the {MOST_FILES} a share holds")
    local = (told.get("document") or {}).get("id") if isinstance(told.get("document"), dict) else None
    renamed = share is not None and isinstance(local, str) and bool(local)
    root = os.path.realpath(folder)
    found: list[File] = []
    for path, entry in listed.items():
        if path in LEFT_OUT or path == MANIFEST:
            continue
        if not sharable(path):
            raise Unsharable(f"the view bundle names {path!r}, which is no path a share takes")
        source = folder / path
        if os.path.islink(source) or not source.is_file() \
                or not os.path.realpath(source).startswith(root + os.sep):
            raise Unsharable(f"the view bundle's {path} is no regular file inside it")
        sha256, size = _digest_of(source)
        if not isinstance(entry, dict) or (entry.get("sha256"), entry.get("bytes")) != (sha256, size):
            raise Unsharable(f"the view bundle's {path} is not what its manifest says: share it again")
        found.append(File(path, sha256, size, source))
    if renamed:
        raw = json.dumps({**told, "document": {**told["document"], "id": document_of(share)}, "files": listed},
                         separators=(",", ":")).encode("utf-8")
        found.append(File(MANIFEST, hashlib.sha256(raw).hexdigest(), len(raw), manifest, raw))
    else:
        found.append(File(MANIFEST, hashlib.sha256(raw).hexdigest(), len(raw), manifest))
    return sorted(found, key=reading)


def bundle(path: str, folder: Path) -> dict[str, Any]:
    """The view bundle of the file at ``path`` (canonical) written into ``folder`` by the running server, from what it
    answers the file's page (``api.bundle``, the engine's **View bundle**), over the one it holds there: its
    manifest. A model's ``.xbf`` is the model a live worker holds, else the file: the same document. A kernel
    document (``KERNEL``), a KiCad board or schematic (``KICAD``) and a robot (``ROBOT``) have no bundle and nothing is
    written: its ``{"document"}``, the document as its page names it, which ``kernel_files``, ``kicad_files`` or
    ``robot_files`` makes its view of."""
    from cad.engine import api

    done = api.bundle(path, folder)
    if isinstance(done, dict) and "files" not in done and isinstance(done.get("document"), dict):
        return {"document": done["document"]}
    return json.loads((folder / MANIFEST).read_text(encoding="utf-8"))


def kernel_files(view: dict[str, Any], sources: "Sources", share: Share | None = None) -> list[File]:
    """A kernel document's view as a share holds it (``bundle``'s ``view``), in reading order (``reading``): its
    manifest, a view bundle's (``VIEW_FORMAT``) whose ``document`` is the share's id for it
    (``document_of``) and whose one file is the document its page reads, ``DOCUMENT`` with the shared file's suffix
    (``document.xbf``, ``document.step``): the shared file itself (``sources.file``), the same bytes its files hold.
    ``Unsharable`` where there is none."""
    from cad_server import __version__

    if not sources.file:
        raise Unsharable("the document has no file to show")
    sha256, size = _digest_of(Path(sources.file))
    shown = File(DOCUMENT + Path(sources.file).suffix.lower(), sha256, size, Path(sources.file))
    told = view.get("document") or {}
    document = {"id": document_of(share) if share is not None else str(told.get("id") or ""),
                "kind": str(told.get("kind") or ""), "name": str(told.get("name") or ""),
                "version": str(told.get("version") or "")}
    raw = (json.dumps({"format": VIEW_FORMAT, "document": document, "made": {"tool": "cad", "release": __version__},
                       "files": {shown.path: {"bytes": shown.size, "sha256": shown.sha256,
                                              "type": "application/step" if shown.path.endswith((".step", ".stp"))
                                              else "application/octet-stream"}}},
                      ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    return sorted([File(MANIFEST, hashlib.sha256(raw).hexdigest(), len(raw), shown.source, raw), shown], key=reading)


def kicad_files(view: dict[str, Any], sources: "Sources", share: Share | None = None) -> list[File]:
    """A KiCad board's or schematic's view as a share holds it (``bundle``'s ``view``), in reading order (``reading``):
    its manifest, a view bundle's (``VIEW_FORMAT``) whose ``document`` is the share's id for it (``document_of``) and
    names its own file among the view's (``file``), and the files of its project its page plots (``_KICAD_READ``: the
    board and its ``.kicad_pro``; every sheet and the project file), each at ``files/`` and its path among the share's
    files: the very files its files hold, judged as every file of a share is (``kicad_sources``, ``_gathered``), so a
    file left out of the share is left out of its view. Its ``version`` is theirs together. ``Unsharable`` where the
    document's own file is not among them."""
    from cad_server import __version__

    kind = sources.kind
    if kind not in KICAD or not sources.shared:
        raise Unsharable("the document has no file to show")
    read = [file for file in sources.files if file.path.lower().endswith(_KICAD_READ[kind])]
    if sources.shared not in {file.path for file in read}:
        raise Unsharable("the document has no file to show")
    shown = [File(KICAD_FILES + file.path, file.sha256, file.size, file.source, file.data) for file in read]
    told = view.get("document") or {}
    lines = sorted(f"{file.path}\0{file.sha256}" for file in shown)
    document = {"id": document_of(share) if share is not None else str(told.get("id") or ""), "kind": kind,
                "name": str(told.get("name") or Path(sources.shared).name),
                "version": hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16],
                "file": KICAD_FILES + sources.shared}
    raw = (json.dumps({"format": VIEW_FORMAT, "document": document, "made": {"tool": "cad", "release": __version__},
                       "files": {file.path: {"bytes": file.size, "sha256": file.sha256, "type": "text/plain"}
                                 for file in sorted(shown, key=lambda each: each.path)}},
                      ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    return sorted([File(MANIFEST, hashlib.sha256(raw).hexdigest(), len(raw), Path(sources.file or "."), raw), *shown],
                  key=reading)


def robot_files(view: dict[str, Any], sources: "Sources", share: Share | None = None) -> list[File]:
    """A robot's view as a share holds it (``bundle``'s ``view``), in reading order (``reading``): its manifest, a view
    bundle's (``VIEW_FORMAT``) whose ``document`` is the share's id for it (``document_of``), names its description
    among the view's (``file``) and says what the page needs beside them to find each file its description names
    (``robot_view``: an SRDF's ``urdf``, ``packages``, ``references``, ``leftOut``, each name at ``files/``'s
    path where it is a file's), and the robot's files, each at ``files/`` and its path among the share's files: the
    very files its files hold, judged as every file of a share is (``file_sources``), so a file left out of the share
    is left out of its view, and said. Its ``version`` is theirs together. ``Unsharable`` where the description is not
    among them."""
    from cad_server import __version__

    kind = sources.kind
    if kind not in ROBOT or not sources.shared or sources.shared not in {file.path for file in sources.files}:
        raise Unsharable("the document has no file to show")
    if kind == "srdf" and paired_urdf(sources.file or "") is None:
        # An SRDF is drawn as the URDF it plans for: one that pairs with none has nothing to show, and is not shared.
        from cad.engine import urdf_source

        try:
            urdf_source.read_srdf(Path(sources.file or ""))
        except Exception as error:  # noqa: BLE001 - its words, whatever refused it
            raise Unsharable(str(error)) from None
        raise Unsharable(f"{Path(sources.file or '').name} pairs with no URDF beside it")
    shown = [File(ROBOT_FILES + file.path, file.sha256, file.size, file.source, file.data) for file in sources.files]
    told = view.get("document") or {}
    lines = sorted(f"{file.path}\0{file.sha256}" for file in shown)
    described = robot_view(sources)
    document = {"id": document_of(share) if share is not None else str(told.get("id") or ""), "kind": kind,
                "name": str(told.get("name") or Path(sources.shared).name),
                "version": hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16],
                "file": ROBOT_FILES + sources.shared,
                "urdf": ROBOT_FILES + described["urdf"] if described["urdf"] else None,
                "packages": described["packages"], "references": described["references"],
                "leftOut": described["leftOut"]}
    raw = (json.dumps({"format": VIEW_FORMAT, "document": document, "made": {"tool": "cad", "release": __version__},
                       "files": {file.path: {"bytes": file.size, "sha256": file.sha256, "type": "application/octet-stream"}
                                 for file in sorted(shown, key=lambda each: each.path)}},
                      ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    return sorted([File(MANIFEST, hashlib.sha256(raw).hexdigest(), len(raw), Path(sources.file or "."), raw), *shown],
                  key=reading)


# --- its files -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Sources:
    """A share's files (``file_sources``), the document's ``kind`` (its type's id) beside them: each a ``File`` by its
    path under the files' ``root``, in path order, every one an asset of that kind (``asset``); each file left out and
    why (``left_out``: ``(path, why)``, ``outside`` the files' root, ``gone`` from the disk, a ``name`` no share takes,
    a version control's file, ``control`` (``controlled``), of a ``kind`` no share of it holds: code, above all, a
    ``link`` that reaches no file a share of it takes (``_judged``), or ``special``, a pipe, a device or a socket);
    where each link left out points (``links``: ``(path, to)``, ``to`` its file's path under the root, or None for one
    outside it, which no line names); and the file shared, a model's ``.xbf`` or a file document's own file: its
    absolute path (``file``) and its path among ``files`` (``shared``)."""

    files: tuple[File, ...] = ()
    kind: str = ""
    root: str | None = None
    left_out: tuple[tuple[str, str], ...] = ()
    file: str | None = None
    shared: str | None = None
    links: tuple[tuple[str, str | None], ...] = ()

    @property
    def size(self) -> int:
        return sum(file.size for file in self.files)


def asset(kind: str, path: str) -> bool:
    """Whether a share of a document of ``kind`` (its type's id) holds the file at ``path`` (its path in the share,
    ``/`` separated) among its files: its suffix, or its whole name, is one ``ASSETS`` lists for that kind, in any
    case, and no segment of its path is hidden (begins with a ``.``: an agent's, an editor's or a shell's settings, a
    ``.envrc``) or names a stream (a ``:``). Nothing else is, code above all. It judges names, never contents: a file of
    a listed suffix goes whatever its bytes are, and is written as that kind's file, which nothing runs."""
    parts = path.replace("\\", "/").split("/")
    if any(not part or part.startswith(".") or ":" in part for part in parts):
        return False
    name = parts[-1].lower()
    allowed = ASSETS.get(kind, frozenset())
    return name in allowed or posixpath.splitext(name)[1] in allowed


def _utf16(text: str) -> int:
    """How many characters a browser counts in ``text``: its UTF-16 code units."""
    return sum(2 if ord(character) > 0xFFFF else 1 for character in text)


def share_name(name: object) -> str:
    """A document's name as a share's manifest takes it (``name``): its text without control characters, at most
    ``NAME_CHARACTERS`` characters; ``UNNAMED`` where nothing is left."""
    kept: list[str] = []
    counted = 0
    for character in str(name or "").strip():
        if unicodedata.category(character) in ("Cc", "Cs"):
            continue
        counted += _utf16(character)
        if counted > NAME_CHARACTERS:
            break
        kept.append(character)
    return "".join(kept).strip() or UNNAMED


def _inside(path: str, folder: str) -> bool:
    """Whether ``path`` is ``folder`` or lies in it (both absolute and normalized), as this system compares them."""
    path, folder = os.path.normcase(path), os.path.normcase(folder)
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:  # another drive
        return False


def project_roots() -> list[str]:
    """The folders the viewer has as projects (the library's ``projects``: each a folder a person opened as one), each
    canonical; none where the library cannot be read (a sandbox may refuse it): a checkout's root still names one."""
    try:
        found = _library().read().get("projects") or {}
    except OSError:
        return []
    return [str(entry["root"]) for entry in found.values() if isinstance(entry, dict) and isinstance(entry.get("root"), str)]


def root_of(core: list[str], paths: list[str], *, home: str | None = None, projects: list[str] | None = None) -> str:
    """The files' root of a KiCad project's files -- ``core`` (absolute: the file shared first, then any that must go
    with it) and ``paths``, the others -- its project: the nearest folder over the first of ``core`` that holds all of
    ``core`` and is a project the viewer has (``projects``: ``project_roots``) or a checkout's root (it holds a
    ``.git``). Where there is none, the deepest folder that holds them all. Never the
    home folder (``home``, else this user's) or a folder over it, nor a disk's root: where none holds them all, the
    deepest that holds ``core`` and those of ``paths`` that the highest folder allowed over ``core`` holds; the files
    outside the root are left out by the caller. ``Unsharable`` where ``core`` alone needs a folder never allowed (a
    board in the home folder itself)."""
    home = home if home is not None else os.path.expanduser("~")
    homes = [os.path.realpath(home)] if os.path.isabs(home) else []
    held = {os.path.normcase(os.path.realpath(root)) for root in projects or ()}

    def allowed(at: str) -> bool:  # neither a disk's root nor the home folder or one over it
        real = os.path.realpath(at)
        return os.path.dirname(real) != real and not any(_inside(each, real) for each in homes)

    def chain(at: str) -> list[str]:
        found = [at]
        while os.path.dirname(found[-1]) != found[-1]:
            found.append(os.path.dirname(found[-1]))
        return found

    first = os.path.normpath(core[0])
    drive = os.path.normcase(os.path.splitdrive(first)[0])
    core = [os.path.normpath(path) for path in core]
    for at in chain(os.path.dirname(first)):
        if not allowed(at):
            break
        if (os.path.normcase(os.path.realpath(at)) in held or os.path.lexists(os.path.join(at, ".git"))) \
                and all(_inside(path, at) for path in core):
            return at
    same = [os.path.normpath(path) for path in paths if os.path.normcase(os.path.splitdrive(path)[0]) == drive]
    try:
        centre = os.path.commonpath([os.path.dirname(path) for path in core])
    except ValueError:  # another drive
        centre = os.path.dirname(first)
    room = [at for at in chain(centre) if allowed(at)]
    if not room or room[0] != centre:
        above = ("the home folder, or a folder over it" if homes and _inside(homes[0], os.path.realpath(centre))
                 else "a disk's root")
        names = " and ".join(dict.fromkeys(os.path.basename(path) for path in core))
        raise Unsharable(f"no folder but {centre} ({above}) holds {names}, and a share holds a project's files, never "
                         "those of the home folder or a disk: move them into a folder of their own, or open the "
                         "folder that holds them as a project in the viewer")
    top = room[-1]
    return os.path.commonpath([centre, *(os.path.dirname(path) for path in same if _inside(path, top))])


def _taken(path: str, root: str) -> str | None:
    """``path``'s path under ``root``, as a share's manifest names it (``/`` separated), where a share takes it."""
    relative = Path(os.path.relpath(path, root)).as_posix()
    return relative if sharable(relative) else None


def _untaken(path: str, root: str) -> str:
    """Why a share does not take ``path``, which lies under ``root``: ``control``, in a version control's folder
    (``controls``), else ``name``, a name no share holds."""
    relative = Path(os.path.relpath(path, root)).as_posix()
    return "control" if any(controls(part) for part in relative.split("/")) else "name"


def paired_urdf(path: str) -> Path | None:
    """The URDF the SRDF at ``path`` plans for, as ``cad inspect`` and the viewer pair one
    (``cad.srdf._validation.find_paired_urdf``: the one same-folder ``.urdf``, in any case, whose ``<robot name>`` is
    its own), or None where it pairs with none. Pairing reads names alone: whether either description reads whole
    is its page's to say."""
    import xml.etree.ElementTree as ET

    from cad.engine.robot_model import local_name
    from cad.srdf._validation import find_paired_urdf

    name = None
    try:
        for _event, element in ET.iterparse(str(path), events=("start",)):
            name = str(element.get("name") or "").strip() if local_name(element.tag) == "robot" else None
            break
    except (OSError, ET.ParseError):
        return None
    if not name:
        return None
    return find_paired_urdf(name, Path(path).parent)[0]


def mesh_references(urdf: Path) -> list[str]:
    """Each ``<mesh filename>`` of a URDF's visuals and collisions, as written (stripped); none of one that does not
    read: its page says why."""
    import xml.etree.ElementTree as ET

    from cad.engine.robot_model import local_name

    try:
        root = ET.parse(urdf).getroot()
    except (OSError, ET.ParseError):
        return []
    return [name for element in root.iter() if local_name(element.tag) == "mesh"
            for name in [str(element.get("filename") or "").strip()] if name]


def _described(path: str, kind: str, paired: Path | None = None) -> list[str]:
    """The files a robot description is drawn from beside itself: a URDF's mesh files, each ``<mesh filename>`` of
    its visuals and its collisions resolved as the engine resolves one (``urdf_source.mesh_file``); an SRDF's URDF,
    the one it plans for (``paired``, ``paired_urdf``), and that one's. None of an SRDF that pairs with no URDF, which
    no share holds (``robot_files``)."""
    from cad.engine import urdf_source

    found: list[str] = []
    urdf = Path(path)
    if kind == "srdf":
        if paired is None:
            return found
        urdf = paired
        found.append(str(urdf))
    for name in mesh_references(urdf):
        mesh = urdf_source.mesh_file(name, urdf.parent, str(urdf))
        if mesh is not None:
            found.append(as_named(name, urdf.parent) or str(mesh))
    return found


def robot_view(sources: Sources) -> dict[str, Any]:
    """What a page needs beside a robot's files (``file_sources``: each at its path under ``sources.root``) to find
    each file its description names, as the engine finds it: ``urdf``, an SRDF's URDF among them (None for none);
    ``packages``, the folder of each ROS package a ``package://`` reference names (``mesh_uri.package_root``), by its
    path from the root (``..`` steps where it is over it); ``references``, the file each reference that names one
    by an absolute path or a ``file:`` URI names (or by a relative path spelt with ``\\``), by its path from the
    root; and ``leftOut``, each file left out of them by its path from the root, why (``reason``, ``left_out``'s)
    and that said in words (``said``, ``LEFT_OUT_SAID``): what a share's manifest of a robot holds beside its files
    (``robot_files``), which the share's page reads them with."""
    from urllib.parse import unquote, urlparse

    from cad.engine import mesh_uri

    root = sources.root or os.path.dirname(sources.file or ".")

    def under(path: str) -> str | None:
        try:
            return Path(os.path.relpath(path, root)).as_posix()
        except ValueError:  # another drive
            return None

    names = {file.path for file in sources.files}
    urdf = paired_urdf(sources.file) if sources.kind == "srdf" and sources.file else Path(sources.file or ".")
    shown = under(os.path.normpath(os.path.abspath(urdf))) if urdf is not None else None
    packages: dict[str, str] = {}
    references: dict[str, str] = {}
    for reference in mesh_references(urdf) if urdf is not None else []:
        if mesh_uri.scheme(reference) == "package":
            name = unquote(urlparse(reference).netloc).strip()
            folder = mesh_uri.package_root(name, urdf.parent.resolve()) if name else None
            placed = under(str(folder)) if folder is not None else None
            if placed is not None:
                packages.setdefault(name, placed)
            continue
        local = mesh_uri.local_path(reference)
        # An absolute path, and a relative one spelt with Windows' separator, which a page reads as no path of its.
        if local is not None and (os.path.isabs(local) or "\\" in local):
            placed = under(os.path.normpath(os.path.join(urdf.parent, local)))
            if placed is not None:
                references.setdefault(reference, placed)
    left = [{"name": name, "reason": why, "said": LEFT_OUT_SAID.get(why, why)}
            for path, why in sources.left_out for name in [under(path)] if name is not None]
    return {"urdf": shown if sources.kind == "srdf" and shown in names else None, "packages": packages,
            "references": references, "leftOut": left}


def as_named(reference: str, base: Path) -> str | None:
    """Where a mesh reference that names a file (``urdf_source.mesh_file``) puts it, as it is named, never resolved: a
    ``package://`` one in its package's folder, any other beside the description, so that a link on the way is judged
    as the file it reaches (``_judged``). None where the reference names no place this way."""
    from urllib.parse import unquote, urlparse

    from cad.engine import mesh_uri

    if mesh_uri.scheme(reference) == "package":
        parsed = urlparse(reference)
        name, rest = unquote(parsed.netloc).strip(), unquote(parsed.path).lstrip("/")
        package = mesh_uri.package_root(name, Path(base).resolve()) if name and rest else None
        return os.path.normpath(os.path.join(package, rest)) if package is not None else None
    local = mesh_uri.local_path(reference)
    return os.path.normpath(os.path.join(base, local)) if local is not None else None


# A KiCad project's library tables, beside its project file: a board's footprint and symbol libraries, a
# schematic's symbol libraries.
_LIBRARY_TABLES = {"kicad_pcb": ("fp-lib-table", "sym-lib-table"), "kicad_sch": ("sym-lib-table",)}
# ${NAME} or $(NAME), KiCad's two spellings of a variable.
_VARIABLE = re.compile(r"\$\{([^}]*)\}|\$\(([^)]*)\)")
_DRIVE_RELATIVE = re.compile(r"^[A-Za-z]:(?!/)")
_VRML = (".wrl", ".wrz")


def _placed(name: str, folder: str, variables: dict[str, str]) -> tuple[str, bool] | None:
    """Where a place a KiCad project names (a library's URI, a 3D model's name) is on this computer, and whether the
    name was relative: ``${KIPRJMOD}`` is the project's ``folder``, a variable the project defines its value (its
    ``.kicad_pro``'s ``text_variables``), a relative place is under ``folder``. None for a name that holds any other
    variable -- a library of KiCad's (``${KICAD9_3DMODEL_DIR}``) or one the person's own settings name, an installed
    library an import has of its own -- and for a network share, a device or a drive-relative name, which nothing here
    looks at (on Windows, looking connects to the share's server)."""
    unknown = False

    def value(match: re.Match) -> str:
        nonlocal unknown
        named = match.group(1) or match.group(2) or ""
        if named == "KIPRJMOD":
            return folder
        if named in variables:
            return variables[named]
        unknown = True
        return match.group(0)

    place = _VARIABLE.sub(value, name.strip()).replace("\\", "/")
    if unknown or not place or "\0" in place or place.startswith("//") or _DRIVE_RELATIVE.match(place):
        return None
    relative = not os.path.isabs(place)
    # As it is named, never resolved: a link on the way is judged as the file it reaches (``_judged``).
    return os.path.normpath(os.path.join(folder, place) if relative else place), relative


def _resolves_as_named(path: str) -> bool:
    """Whether ``path`` (absolute) reaches what it names with no link on the way: its every segment resolved
    (``os.path.realpath``: a link, a junction, a folder reached through one) is itself."""
    return os.path.normcase(os.path.realpath(path)) == os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _listed(folder: str) -> list[str]:
    """The entries of a library folder a share may take, each by its path through ``folder``: every one but a folder
    (KiCad reads none inside a library) and a hidden one, sorted; each judged later as the file it reaches."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return sorted(os.path.join(folder, name) for name in names
                  if not name.startswith(".") and not os.path.isdir(os.path.join(folder, name)))


def _library_files(table: Path, folder: str) -> list[str]:
    """The files of the libraries a KiCad library table lists (``fp-lib-table``, ``sym-lib-table``), each URI where
    the project at ``folder`` has it (``_placed``): a library folder's files (a ``.pretty``'s footprints), a library
    file (a ``.kicad_sym``; a legacy ``.lib`` with the ``.dcm`` beside it); a library gone, its place. A library of
    KiCad's or of the person's own settings is none. A library folder reached through a link is that folder, named,
    which ``_gathered`` judges as the folder it reaches (no folder outside the project is listed)."""
    from cad.kicad._files import library_uris

    try:
        uris = library_uris(table)
    except (OSError, UnicodeDecodeError, ValueError):
        return []
    found: list[str] = []
    for uri in uris:
        placed = _placed(uri, folder, {})
        if placed is None:
            continue
        place = placed[0]
        if os.path.isdir(place) and _resolves_as_named(place):
            found += _listed(place)
        elif os.path.isdir(place):
            found.append(place)
        else:
            found.append(place)
            documentation = _on_disk(place[:-4] + ".dcm") if place.lower().endswith(".lib") else None
            if documentation is not None:
                found.append(documentation)
    return found


def _on_disk(path: str) -> str | None:
    """The file ``path`` reaches, as its folder spells it, or None where it reaches none. A disk blind to case
    (Windows', a Mac's) opens ``lens.step`` for a file named ``lens.STEP``; a share keeps the file's own name, so an
    import on any disk writes the file its board names."""
    if not os.path.isfile(path):
        return None
    folder, name = os.path.split(path)
    try:
        entries = os.listdir(folder or ".")
    except OSError:
        return path
    if name in entries:
        return path
    for entry in entries:
        if entry.lower() == name.lower():
            candidate = os.path.join(folder, entry)
            try:
                if os.path.samefile(candidate, path):
                    return candidate
            except OSError:
                continue
    return path


def _model_files(board: str) -> list[str]:
    """The 3D model files a board's footprints name in its project (``_models3d.model_names``): each name that is a
    place of the project (``_placed``), the file it names, and for a VRML name the STEP beside it, which the viewer's
    3D draws. A name in a library of KiCad's is the library's, as is a relative name the board's folder lacks (KiCad
    looks for it in its 3D library too), and so is a file inside a 3D library (``_models3d.library_roots``); a model
    embedded in the board is the board's. A name of the project's whose file is gone is its place."""
    from cad.kicad._models3d import _project_variables, library_roots, model_names

    try:
        text = Path(board).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    folder, variables = os.path.dirname(board), _project_variables(Path(board))
    libraries = [os.path.normcase(library) for library in library_roots()]
    found: list[str] = []
    for name in model_names(text):
        placed = None if name.strip().lower().startswith("kicad-embed://") else _placed(name, folder, variables)
        if placed is None:
            continue
        place, relative = placed
        if any(_inside(place, library) or _inside(os.path.realpath(place), library) for library in libraries):
            continue
        stem, suffix = os.path.splitext(place)
        beside = [stem + ending for ending in (".step", ".stp", ".STEP", ".STP")] if suffix.lower() in _VRML else []
        there: list[str] = []
        for each in [place, *beside]:
            real = _on_disk(each)
            if real is not None and real not in there:
                there.append(real)
        if there or not relative:
            found += there or [place]
    return found


def kicad_sources(path: str, kind: str, *, home: str | None = None, projects: list[str] | None = None) -> Sources:
    """The files an import of a KiCad board or schematic needs to open it and work on it (``kind``: ``kicad_pcb`` or
    ``kicad_sch``), each at its path under the files' root (``root_of``, from the file's folder): the file itself;
    of a board, its project file (``<board>.kicad_pro``) and custom rules (``.kicad_dru``) beside it, its project's
    footprint and symbol libraries (``fp-lib-table``, ``sym-lib-table`` and the libraries they list in it:
    ``_library_files``) and the 3D model files its footprints name in it (``_model_files``); of a schematic, every
    sheet of the hierarchy it is drawn in (``cad.kicad._files.sheet_files``: its project's, from the root sheet, each
    sheet's ``Sheetfile`` followed), the root's project file and its project's symbol libraries. A file outside the
    root, one gone from the disk, and one of a kind no share of it holds (a script among a library's footprints), is
    left out, each said (``left_out``); a library of KiCad's is installed, and goes in no share."""
    from cad.kicad._files import root_sheet, sheet_files

    real = os.path.realpath(path)
    named = [real]
    if kind == "kicad_sch":
        project_sheet = root_sheet(real)
        try:
            named += [os.path.abspath(sheet) for sheet in sheet_files(real)]
        except (OSError, ValueError):  # no readable schematic: its view bundle says why
            pass
        project, beside = project_sheet.with_suffix(".kicad_pro"), []
    else:
        project, beside = Path(real).with_suffix(".kicad_pro"), [Path(real).with_suffix(".kicad_dru")]
    folder = str(project.parent)
    named += [str(file) for file in (project, *beside) if file.is_file()]
    for table in _LIBRARY_TABLES[kind]:
        listed = Path(folder) / table
        if listed.is_file():
            named += [str(listed), *_library_files(listed, folder)]
    if kind == "kicad_pcb":
        named += _model_files(real)
    candidates = _once(named)
    root = root_of([real], [each for each in candidates if os.path.isfile(each)], home=home, projects=projects)
    return _gathered(real, kind, candidates, root)


def _once(paths: list[str]) -> list[str]:
    """``paths``, each once as this system compares paths, in order."""
    found: dict[str, str] = {}
    for path in paths:
        found.setdefault(os.path.normcase(path), path)
    return list(found.values())


def _judged(each: str, root: str, kind: str) -> tuple[str, str | None]:
    """What of ``each`` (absolute, as a document names it, inside ``root`` and an asset of ``kind`` by its own name)
    a share would read: the file it reaches, every segment resolved (``os.path.realpath``: a link, a junction, a
    folder reached through one), which must be inside ``root`` and an asset of ``kind`` by its own path there too.
    ``(the file, None)`` where it is; else why not: ``("link", to)``, ``to`` the file's path under the root, or None
    for one outside it."""
    resolved = os.path.realpath(each)
    if _resolves_as_named(each):
        return resolved, None
    if not _inside(resolved, root):
        return "link", None
    to = Path(os.path.relpath(resolved, root)).as_posix()
    if _taken(resolved, root) is None or not asset(kind, to):
        return "link", to
    return resolved, to


def _read_judged(each: str, resolved: str) -> tuple[str, int]:
    """The SHA-256 and size of the file at ``resolved``, which ``each`` reached when it was judged, read once as
    ``_open_regular`` opens it: ``Unsharable`` where ``each`` reaches another file now (a link put in its place, or on
    its way, as it was judged), ``_Special`` for one that is no regular file."""
    with _open_regular(resolved) as handle:
        opened = os.fstat(handle.fileno())
        try:
            now, there = os.stat(each), os.stat(resolved)
        except OSError:
            now = there = None
        if now is None or os.path.realpath(each) != resolved or \
                not (os.path.samestat(opened, now) and os.path.samestat(opened, there)):
            raise Unsharable(f"{each} changed while it was shared: share it again")
        return _digested(handle)


def _gathered(real: str, kind: str, candidates: list[str], root: str) -> Sources:
    """The share's files of the file at ``real`` (of ``kind``, its type's id), of ``candidates`` (absolute, each once,
    the file first), at their paths under ``root``: each that is on the disk, inside the root, named as a share takes
    it, of no version control's and an asset of ``kind`` (``asset``), and reaching, through any link on its way, a
    regular file that is all of those too (``_judged``), its bytes read once (``_read_judged``); each other left out,
    and why. A folder among them (a library reached through a link) is judged as the folder it reaches, and its files
    are judged in turn at their paths through it. ``Unsharable`` where the file itself is not among them, and for
    files of more than ``IMPORT_BYTES`` in all, which no import writes."""
    left: list[tuple[str, str]] = []
    links: list[tuple[str, str | None]] = []
    chosen: dict[str, File] = {}
    waiting = list(candidates)
    while waiting:
        each = os.path.normpath(os.path.abspath(waiting.pop(0)))
        taken = _taken(each, root) if _inside(each, root) else None
        if not os.path.lexists(each):
            left.append((each, "gone"))
        elif not _inside(each, root):
            left.append((each, "outside"))
        elif taken is None:
            left.append((each, _untaken(each, root)))
        elif os.path.isdir(each) and not _resolves_as_named(each):
            # A library folder through a link: its files at their paths through it, each judged, where it reaches a
            # folder inside the root; else left out whole, none of its files listed.
            resolved = os.path.realpath(each)
            if _inside(resolved, root) and _taken(resolved, root) is not None:
                waiting[:0] = _listed(each)
            else:
                left.append((each, "link"))
                links.append((each, Path(os.path.relpath(resolved, root)).as_posix()
                               if _inside(resolved, root) else None))
        elif os.path.isdir(each):
            left.append((each, "gone"))  # a folder where a file was named
        elif not asset(kind, taken):
            left.append((each, "kind"))
        elif not os.path.exists(each):  # a link to nothing
            left.append((each, "gone"))
        else:
            judged = _judged(each, root, kind)
            if judged[0] == "link":
                left.append((each, "link"))
                links.append((each, judged[1]))
                continue
            try:
                sha256, size = _read_judged(each, judged[0])
            except _Special:
                left.append((each, "special"))
                continue
            chosen.setdefault(os.path.normcase(each), File(taken, sha256, size, Path(judged[0])))
    found = sorted(chosen.values(), key=lambda file: file.path)
    own = _taken(real, root)
    if not any(file.path == own for file in found):
        raise Unsharable(f"{os.path.basename(real)} is named in a way a share cannot hold: rename it")
    if sum(file.size for file in found) > IMPORT_BYTES:
        raise Unsharable(f"its files are more than the {IMPORT_BYTES // 1024 ** 3} GiB an import writes")
    return Sources(tuple(found), kind, root, tuple(left), real, own, tuple(links))


def file_sources(path: str, kind: str, *, home: str | None = None, projects: list[str] | None = None) -> Sources:
    """A share's files of the file at ``path`` (``kind``: its type's id): the file itself, at its own name -- a
    model's ``.xbf`` alone, whatever its build closure names --, its path under the file's folder; a robot
    description's, at their paths under its project (``root_of``, as a KiCad project's: the nearest folder over the
    description that is a project the viewer has, ``projects``, or a checkout's root, else the deepest that holds
    them, never the home folder or one over it, nor a disk's root): the description, an SRDF's URDF beside it, and
    their mesh files (``_described``), a ROS package's laid out as it is (``urdf/``, ``meshes/``). One outside the
    root is left out, as is one gone from the disk, or of a kind no share of it holds, each said (``left_out``). A
    KiCad board's or schematic's are its project's (``kicad_sources``)."""
    if kind in _LIBRARY_TABLES:
        return kicad_sources(path, kind, home=home, projects=projects)
    real = os.path.realpath(path)
    if kind not in ("urdf", "srdf"):
        return _gathered(real, kind, [real], os.path.dirname(real))
    paired = paired_urdf(real) if kind == "srdf" else None
    described = [os.path.abspath(more) for more in _described(real, kind, paired)]
    core = [real, *described[:1]] if paired is not None else [real]
    candidates = _once([real, *described])
    root = root_of(core, [each for each in candidates if os.path.isfile(each)], home=home, projects=projects)
    return _gathered(real, kind, candidates, root)


def edited(xbf: str, built: float) -> list[str]:
    """The code the model whose ``.xbf`` is at ``xbf`` was made from that was modified after ``built``, when it was last
    made here (the ``.xbf``'s time, or a later run's, which may take the ``.xbf`` whole and write nothing): its script
    and its modules as the build closure the file holds names them (``previous.of``), each by its path here, of those
    still on the disk. Its share holds the model as that run made it, never the edit. None where it holds no closure."""
    from cad.engine import previous

    try:
        closure = previous.of(Path(xbf))
    except (OSError, UnicodeDecodeError, ValueError):
        closure = None
    if not isinstance(closure, dict):
        return []
    base = Path(os.path.dirname(xbf))
    told = closure.get("source") if isinstance(closure.get("source"), dict) else {}
    named = [told.get("path"), *(row[0] for row in closure.get("modules") or [] if isinstance(row, list) and row)]
    found = []
    for path in _once([str(previous.absolute(each, base)) for each in named if isinstance(each, str) and each]):
        try:
            if os.stat(path).st_mtime > built:
                found.append(path)
        except OSError:
            continue
    return found


# --- the packs ---------------------------------------------------------------------------------------------------


def member(data: bytes) -> bytes:
    """``data`` as one gzip member (RFC 1952): deflated at level 6, mtime 0, no file name."""
    return gzip.compress(data, compresslevel=6, mtime=0)


class Packer:
    """Gzip members laid back to back in packs (the module): ``add`` puts a file's member and answers the packs it
    closed, each ``(pack id, bytes)``, ``finish`` the last; ``at`` says, once every pack is closed, where each file's
    member lies: ``[pack id, offset, length]`` for each of its pieces, in order."""

    def __init__(self, size: int = PACK_BYTES) -> None:
        self.size = size
        self.names: list[str] = []
        self._pieces: dict[str, list[tuple[int, int, int]]] = {}
        self._buffer = bytearray()

    def add(self, sha256: str, data: bytes) -> list[tuple[str, bytes]]:
        closed = []
        pieces = self._pieces[sha256] = []
        view, start = memoryview(data), 0
        while start < len(data):
            piece = view[start:start + self.size - len(self._buffer)]
            pieces.append((len(self.names), len(self._buffer), len(piece)))
            self._buffer += piece
            start += len(piece)
            if len(self._buffer) == self.size:
                closed.append(self._close())
        return closed

    def finish(self) -> list[tuple[str, bytes]]:
        return [self._close()] if self._buffer else []

    def _close(self) -> tuple[str, bytes]:
        pack = bytes(self._buffer)
        self._buffer = bytearray()
        self.names.append(hashlib.sha256(pack).hexdigest())
        return self.names[-1], pack

    @property
    def at(self) -> dict[str, list[list[Any]]]:
        return {sha256: [[self.names[pack], offset, length] for pack, offset, length in pieces]
                for sha256, pieces in self._pieces.items()}


# --- the API -----------------------------------------------------------------------------------------------------


def _answer(raw: bytes) -> dict[str, Any] | None:
    try:
        found = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def _host(service: str) -> str:
    from urllib.parse import urlsplit

    return urlsplit(service).netloc or service


def _scrubbed(text: str, share: Share) -> str:
    """``text`` with no name of ``share``'s in it: what an exception says of a request may quote its address."""
    for name in (share.id, share.write, share.delete):
        if name:
            text = text.replace(name, "...")
    return text


def _streamed(answer: Any, into: BinaryIO) -> None:
    """An answer's body written into ``into`` as it arrives: ``ZIP_BYTES`` at most, else ``Damaged``; one that ends
    short of the length it said (a read in parts says so in no other way) is ``http.client.IncompleteRead``."""
    import http.client

    size = 0
    while chunk := answer.read(1 << 20):
        size += len(chunk)
        if size > ZIP_BYTES:
            raise Damaged(f"it is larger than the {ZIP_BYTES // (1024 * 1024)} MiB a share's files are at most")
        into.write(chunk)
    if getattr(answer, "length", None):
        raise http.client.IncompleteRead(b"", answer.length)


def _call(method: str, share: Share, path: str, headers: dict[str, str], body: bytes | None = None,
          timeout: float = TIMEOUT_SECONDS, *, address: str | None = None,
          into: BinaryIO | None = None) -> tuple[int, dict[str, Any] | None, Any]:
    """One request of the API, from this process -- at ``/v1/shares/<id><path>``, or at ``address`` -- its status,
    its JSON answer (None for none) and its headers; with ``into``, a successful answer's body is written there
    (``_streamed``) rather than read as JSON. A connection that cannot be made, or a refusal that is not the
    service's -- no JSON ``error``, as a proxy's is -- is ``Unreachable``, and an answer cut off part way ``Cut``, in
    words that hold no name of the share's."""
    import http.client
    import urllib.error
    import urllib.request

    host = _host(share.service)
    url = address or f"{share.service}/v1/shares/{share.id}{path}"
    request = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": "cad", **headers})
    try:
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310 - http(s) only (``share_url``)
                try:
                    if into is not None:
                        _streamed(answer, into)
                        return answer.status, None, answer.headers
                    said = answer.read(ANSWER_BYTES)
                    if len(said) < ANSWER_BYTES and getattr(answer, "length", None):  # short of the length it said
                        raise http.client.IncompleteRead(b"", answer.length)
                    return answer.status, _answer(said), answer.headers
                except (OSError, http.client.HTTPException) as error:  # the network reached it: the answer stopped
                    if isinstance(error, http.client.IncompleteRead):
                        detail = f"{error.expected} bytes short" if error.expected else "it ended before its last part"
                    else:
                        detail = f"{type(error).__name__}{': ' + _scrubbed(str(error), share) if str(error) else ''}"
                    raise Cut(f"{host} began to answer, then stopped ({detail})") from None
        except urllib.error.HTTPError as refusal:
            found = _answer(refusal.read(ANSWER_BYTES))
            if found is None or not isinstance(found.get("error"), str):
                raise Unreachable(f"something other than the share service answered for {host} "
                                  f"(HTTP {refusal.code})") from None
            return refusal.code, found, refusal.headers
    except (Unreachable, Damaged):
        raise
    except TimeoutError:
        raise Unreachable(f"{host} did not answer within {timeout:.0f} seconds") from None
    except urllib.error.URLError as error:
        raise Unreachable(f"{host} could not be reached ({_scrubbed(str(error.reason), share)})") from None
    except (OSError, http.client.HTTPException) as error:
        raise Unreachable(f"{host} could not be reached ({type(error).__name__}: "
                          f"{_scrubbed(str(error), share)})") from None


def _seconds(after: str | None) -> float:
    """A ``Retry-After``'s wait: its seconds, or until its HTTP date; ``WAIT`` where it names neither."""
    text = (after or "").strip()
    if text.isdigit():
        return float(text)
    from email.utils import parsedate_to_datetime

    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return WAIT
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def _asked(method: str, share: Share, path: str, headers: dict[str, str], body: bytes | None,
           waiting: Callable[[float], None] | None, **more: Any) -> tuple[int, dict[str, Any] | None, Any]:
    """``_call`` (with ``more``: its ``address``, its ``into``), asked again after each 429's ``Retry-After``
    (``waiting`` told the seconds first), ``WAITS`` times at most and never past ``LONGEST_WAIT``: the status, the
    answer and the headers of the last."""
    for attempt in range(WAITS + 1):
        status, found, told = _call(method, share, path, headers, body, **more)
        seconds = _seconds(told.get("Retry-After") if told is not None else None)
        if status != 429 or attempt == WAITS or seconds > LONGEST_WAIT:
            break
        if waiting is not None:
            waiting(seconds)
        time.sleep(seconds)
    return status, found, told


def _refused(status: int, found: dict[str, Any] | None, what: str, share: Share) -> Refused:
    found = found or {}
    error = found["error"] if isinstance(found.get("error"), str) else f"HTTP {status}"
    hint = found["hint"] if isinstance(found.get("hint"), str) else ""
    missing = found.get("missing")
    named = tuple(name for name in missing if isinstance(name, str) and _HEX.fullmatch(name)) \
        if isinstance(missing, list) else ()
    return Refused(status, _scrubbed(error, share), _scrubbed(hint, share), what=what, missing=named)


def _owner(share: Share) -> dict[str, str]:
    """What every write carries: the write secret, and the delete secret's hash, which the first one keeps."""
    return {"Authorization": f"Bearer {share.write}", "Cad-Delete-Hash": digest(share.delete)}


def _put_pack(share: Share, name: str, pack: bytes, waiting: Callable[[float], None] | None) -> None:
    """``PUT /v1/shares/<id>/packs/<pack id>``: one pack uploaded, ``Refused`` for the service's refusal."""
    status, found, _told = _asked("PUT", share, f"/packs/{name}", {
        **_owner(share), "Content-Type": "application/octet-stream", "Content-Length": str(len(pack))}, pack, waiting)
    if status not in (200, 201):
        raise _refused(status, found, "a pack", share)


def _commit(share: Share, body: bytes, waiting: Callable[[float], None] | None) -> dict[str, Any]:
    """``PUT /v1/shares/<id>``: the share's manifest committed. The service's answer, ``{"expires", "bytes", "files",
    "made"}`` (``bytes``: the stored size of the packs it names; ``made``: a new share, 201, or one replaced, 200);
    ``Refused`` for its refusal, a 409's with the packs it found missing."""
    status, found, _told = _asked("PUT", share, "", {**_owner(share), "Content-Type": "application/json",
                                                     "Content-Length": str(len(body))}, body, waiting)
    if status not in (200, 201) or found is None or not isinstance(found.get("expires"), str):
        raise _refused(status, found, "the share's manifest", share)
    counted = {name: found[name] if type(found.get(name)) is int else 0 for name in ("bytes", "files")}
    return {"expires": found["expires"], **counted, "made": status == 201}


def _upload(share: Share, todo: list[File],
            waiting: Callable[[float], None] | None) -> tuple[dict[str, list[list[Any]]], int, int]:
    """``todo``'s files packed in their order (``Packer``) and each pack uploaded as it closes, ``UPLOADS`` at a time:
    where each file's member now lies, and how many packs and bytes went. The first failure stops the rest, and is
    raised."""
    from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait

    packer = Packer()
    count = size = 0
    running: set[Future[None]] = set()

    def settle(most: int) -> None:
        nonlocal running
        while len(running) > most:
            done, running = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                future.result()

    with ThreadPoolExecutor(max_workers=UPLOADS, thread_name_prefix="cad-share") as pool:

        def submit(closed: list[tuple[str, bytes]]) -> None:
            nonlocal count, size
            for name, pack in closed:
                running.add(pool.submit(_put_pack, share, name, pack, waiting))
                count, size = count + 1, size + len(pack)
                settle(2 * UPLOADS)  # what waits to go is held in memory: a few packs at most

        try:
            for file in todo:
                submit(packer.add(file.sha256, member(file.read())))
            submit(packer.finish())
            settle(0)
        except BaseException:
            for future in running:
                future.cancel()
            raise
    return packer.at, count, size


@dataclass(frozen=True)
class Sent:
    """A share committed (``send``): the service's answer (``_commit``), what travelled this time (``files``, ``bytes``
    and ``packs``), and where each file of the share now lives, as ``STORED`` keeps it (``stored``)."""

    answer: dict[str, Any]
    travelled: dict[str, int]
    stored: dict[str, Any]


def _manifest(name: str, view: list[File], sources: Sources, where: dict[str, list[list[Any]]]) -> bytes:
    """The share's manifest (``cad-share/2``): its ``name``; its ``entry`` and ``made``, the protocol's script that
    builds a model and what built it, null, since a share holds no code; then its two maps, ``view`` (the view's files)
    and ``files`` (the file and its assets), each file by its path, with its bytes' SHA-256 and size, and the ranges of
    the packs its gzip member lies in."""

    def listed(found: Any) -> dict[str, Any]:
        return {file.path: {"sha256": file.sha256, "bytes": file.size, "at": where[file.sha256]} for file in found}

    return json.dumps({"format": FORMAT, "name": name, "entry": None, "made": None,
                       "view": listed(view), "files": listed(sources.files)}, separators=(",", ":")).encode("utf-8")


def forbidden(sources: Sources) -> str | None:
    """The first of a share's files that no share holds, or None: one that is no asset of its document's kind
    (``asset``). Code, above all: whatever gathered the files, none of it leaves the computer. (The view is the
    document's own file, or the bundle the engine derived of it, whose layout holds no source: **View bundle**.)"""
    return next((file.path for file in sources.files if not asset(sources.kind, file.path)), None)


def send(share: Share, view: list[File], sources: Sources, stored: dict[str, Any] | None = None, *, name: str,
         waiting: Callable[[float], None] | None = None) -> Sent:
    """The share of ``view`` (``view_files``, ``kernel_files``) and of ``sources`` (its files), named ``name``
    (``share_name``), committed once the packs it names are uploaded: a file whose content ``stored`` holds for this
    share (``STORED``: its last commit) keeps its ranges, and every other goes into new packs, the view's in reading
    order, then the others by their paths; two files of the same bytes are one member, named twice. A commit's 409
    naming missing packs forgets them and sends the files in them again (``RESENDS`` times at most); a 409 naming
    none commits again, once. ``Refused`` for any other refusal (a 403: a share of that id that another write secret
    made, which only a new share can be), ``Unreachable`` where the service does not answer, ``Unsharable`` for a
    file no share holds (``forbidden``) or more files than a share holds, before anything is sent, and for a file
    changed meanwhile. ``waiting``: told each wait a 429 asks for."""
    refused = forbidden(sources)
    if refused is not None:
        raise Unsharable(f"the share would hold {refused}, which is no asset of a {sources.kind or 'document'}: a "
                         "share holds the file and its assets, never code")
    found = [*view, *sources.files]
    if len(found) > MOST_FILES:
        raise Unsharable(f"its view and its files are {len(found)} files, more than the {MOST_FILES} a share holds")
    where = {sha256: ranges for sha256, ranges in stored["files"].items()} \
        if stored is not None and stored.get("share") == share.named else {}
    unique: dict[str, File] = {}
    for file in found:
        unique.setdefault(file.sha256, file)
    went: set[str] = set()
    packs = size = 0

    def pack(todo: list[File]) -> None:
        nonlocal packs, size
        if todo:
            at, count, sent = _upload(share, todo, waiting)
            where.update(at)
            went.update(at)
            packs, size = packs + count, size + sent

    pack([file for sha256, file in unique.items() if sha256 not in where])
    resent, again = 0, False
    while True:
        try:
            answer = _commit(share, _manifest(name, view, sources, where), waiting)
            break
        except Refused as refusal:
            if refusal.status != 409:
                raise
            if refusal.missing:
                gone = set(refusal.missing)
                lost = [file for sha256, file in unique.items() if any(piece[0] in gone for piece in where[sha256])]
                if not lost or resent == RESENDS:
                    raise
                resent += 1
                for file in lost:
                    del where[file.sha256]
                pack(lost)
            elif again:
                raise
            else:
                again = True  # another commit replaced the manifest while this one was judged: once more
    return Sent(answer, {"files": sum(1 for file in found if file.sha256 in went), "bytes": size, "packs": packs},
                {"share": share.named, "files": {sha256: where[sha256] for sha256 in unique}})


def delete(share: Share, secret: str) -> bool:
    """``DELETE /v1/shares/<id>`` with a share's delete (or write) secret: True where it was deleted, False where
    the service holds no share of that id (expired, or deleted before); ``Refused`` otherwise (a 403: a secret that
    matches neither of its hashes)."""
    status, found, _told = _asked("DELETE", share, "", {"Authorization": f"Bearer {secret}"}, None, None)
    if 200 <= status < 300:
        return True
    if status == 404:
        return False
    raise _refused(status, found, "the delete", share)


def parse_link(link: str) -> tuple[str, str, str | None] | None:
    """A share's link as ``(origin, id, delete secret)``: the secret None for a view link (``<origin>/<id>``, with no
    fragment or any but a delete's, as the page reads it); None for text that is neither."""
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(link.strip())
    except ValueError:
        return None
    ident = parts.path.strip("/")
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or not _ID.fullmatch(ident):
        return None
    origin = f"{parts.scheme}://{parts.netloc}"
    if not parts.fragment.startswith("delete="):
        return origin, ident, None
    secret = parts.fragment[len("delete="):]
    return (origin, ident, secret) if _SECRET.fullmatch(secret) else None


# --- an import ---------------------------------------------------------------------------------------------------


def import_link(text: str, service: str) -> tuple[str, str] | None:
    """What ``cad import`` takes, as ``(origin, id)``: a share's view link (``<origin>/<id>``, whatever its fragment),
    its files' link (``<origin>/<id>.zip``), or its id alone, of the share service at ``service``; None for anything
    else."""
    from urllib.parse import urlsplit

    text = text.strip()
    if _ID.fullmatch(text):
        return service, text
    try:
        parts = urlsplit(text)
    except ValueError:
        return None
    ident = parts.path.strip("/")
    ident = ident[:-len(".zip")] if ident.endswith(".zip") else ident
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or not _ID.fullmatch(ident):
        return None
    return f"{parts.scheme}://{parts.netloc}", ident


def download(origin: str, ident: str, into: BinaryIO, *, waiting: Callable[[float], None] | None = None) -> None:
    """``GET <origin>/<id>.zip``: a share's files, a zip of one folder, written into ``into`` (``ZIP_BYTES`` at most),
    from this process as every request here is. A 429 is waited out as every request's is; ``Refused`` for the
    service's refusal (a 404: no share of that id, expired or deleted), ``Unreachable`` where it does not answer,
    ``Damaged`` for a zip larger than a share's."""
    share = Share(origin, ident, "", "")
    status, found, _told = _asked("GET", share, "", {"Accept": "application/zip"}, None, waiting,
                                  address=f"{origin}/{ident}.zip", into=into)
    if status != 200:
        raise _refused(status, found, "the share's files", share)


def _plain(segment: str) -> bool:
    """Whether a path's segment names a file or a folder here as it does everywhere: no empty, ``.`` or ``..``
    segment, nothing unprintable, no ``\\`` or ``:`` (a drive, a stream); on Windows none of its device names and
    nothing it cannot hold (``<>"|?*``, a dot or a space at the end)."""
    if segment in ("", ".", "..") or not segment.isprintable() or "\\" in segment or ":" in segment:
        return False
    if os.name == "nt":
        if any(character in segment for character in '<>"|?*') or segment[-1] in ". " \
                or segment.split(".")[0].strip().upper() in _DEVICES:
            return False
    return True


def zip_entries(archive: zipfile.ZipFile) -> tuple[str, str, list[tuple[str, zipfile.ZipInfo]]]:
    """A share's zip read as the service makes one: the name of its one folder, the kind of document its files are a
    share of (``kind_of``), and each file in it by its path there (``/`` separated), in the zip's order. ``Damaged``
    for anything else: an entry outside the folder; a path that is absolute, names a drive or holds a segment no
    folder here takes (``_plain``: a control character among them); a link, or anything but a file or a folder; an
    encrypted entry; a path twice, as this system or another compares names (``_folded``: case, composition, Windows'
    trailing dots and spaces), or a file where another's folder is; more entries than a share's, or files it says are
    more than ``IMPORT_BYTES``. ``Unsafe`` for a folder or a file that would make a later command in the folder
    written, or below it, run what a version control's settings name (``controlled``): one of a ``.git`` (its own name
    ``.git`` too), a repository's bare form. ``Foreign`` for a zip whose files are of no kind this release shares, and
    for the first entry that is no asset of its kind (``asset``: a hidden file or folder, code, an agent's settings or
    instructions): no share cad makes holds one. Whoever made the zip, nothing of it is written then."""
    infos = archive.infolist()
    if len(infos) > 2 * MOST_FILES + 1:
        raise Damaged(f"it holds {len(infos)} entries, more than a share's files")
    top: str | None = None
    found: list[tuple[str, zipfile.ZipInfo]] = []
    for info in infos:
        name = info.filename
        if "\\" in info.orig_filename or name.startswith("/") or "\x00" in info.orig_filename:
            raise Damaged(f"{name!r} is no path inside its folder")
        kind = stat.S_IFMT(info.external_attr >> 16)
        if kind == stat.S_IFLNK:
            raise Damaged(f"{name!r} is a link")
        if kind not in (0, stat.S_IFREG, stat.S_IFDIR) or (kind == stat.S_IFDIR and not info.is_dir()):
            raise Damaged(f"{name!r} is neither a file nor a folder")
        if info.flag_bits & 0x1:
            raise Damaged(f"{name!r} is encrypted")
        if info.compress_type not in (0, 8):  # stored or deflated: a share's member, or its bytes
            raise Damaged(f"{name!r} is compressed as no share's file is")
        segments = name.rstrip("/").split("/") if info.is_dir() else name.split("/")
        if any(controls(segment) for segment in segments):
            raise Unsafe(f"it holds {name}, of a version control's folder")
        if not all(_plain(segment) for segment in segments):
            raise Damaged(f"{name!r} is no path inside its folder")
        if top is None:
            top = segments[0]
        if segments[0] != top or (not info.is_dir() and len(segments) < 2):
            raise Damaged(f"{name!r} is outside the one folder a share's zip holds")
        if not info.is_dir():
            found.append(("/".join(segments[1:]), info))
    if top is None:
        raise Damaged("it holds nothing, not even its folder")
    paths = [path for path, _info in found]
    unsafe = controlled([top, *(f"{top}/{path}" for path in paths)])
    if unsafe is not None:
        raise Unsafe(f"it holds {unsafe} beside objects and refs, a repository's bare form")
    if len(set(paths)) != len(paths):
        raise Damaged("it names a file twice")
    folded: dict[str, str] = {}
    for path in paths:
        for end in range(1, len(path.split("/")) + 1):
            prefix = "/".join(path.split("/")[:end])
            seen = folded.setdefault("/".join(_folded(part) for part in prefix.split("/")), prefix)
            if seen != prefix:
                raise Damaged(f"it names one file twice, as {seen!r} and {prefix!r}, which a computer that compares "
                              "names without their case, their composition or a dot at their end takes for one")
    named = set(paths)
    for path in paths:
        parts = path.split("/")
        if any("/".join(parts[:end]) in named for end in range(1, len(parts))):
            raise Damaged(f"{path!r} lies in a folder that is a file of it")
    declared = sum(info.file_size for _path, info in found)
    if declared > IMPORT_BYTES:
        raise Damaged(f"it says its files are {_bytes(declared)}, more than the {IMPORT_BYTES // 1024 ** 3} GiB an "
                      "import writes")
    kind = kind_of(paths)
    if kind is None:
        raise Foreign(None, None, paths)
    stranger = next((path for path in paths if not asset(kind, path)), None)
    if stranger is not None or not _plain(top) or top.startswith("."):
        raise Foreign(f"{top}/{stranger}" if stranger is not None else top, kind)
    return top, kind, found


def _bytes(count: int) -> str:
    for unit, scale in (("GiB", 1024 ** 3), ("MiB", 1024 * 1024), ("KiB", 1024)):
        if count >= scale:
            return f"{count / scale:.1f} {unit}"
    return f"{count} B"


def kind_of(paths: list[str]) -> str | None:
    """The kind of document a share's files are of, by their names alone, as ``shared_file`` finds the file among them
    (``/`` separated): an SRDF's, where one SRDF is among them; else a URDF's, where one URDF is (at its path under
    its project, a ROS package's ``urdf/``, or at their top); else a KiCad board's, where one board is among them; else a schematic's, where any sheet is; else the kind of its one file of a
    kind this release shares (``ASSETS``: a model's ``.xbf``, a STEP, a mesh, a drawing), which a share of it holds
    alone. None where none of those is: two such files, or none, as a share of a kind a later release makes."""
    from cad.registry import type_of

    def kind(path: str) -> str | None:
        return getattr(type_of(path), "id", None)

    kinds = [kind(path) for path in paths]
    for wanted in ("srdf", "urdf"):
        if kinds.count(wanted) == 1:
            return wanted
    if kinds.count("kicad_pcb") == 1:
        return "kicad_pcb"
    if "kicad_sch" in kinds:
        return "kicad_sch"
    known = [found for found in kinds if found in ASSETS]
    return known[0] if len(known) == 1 else None


def unsafe_folder(folder: Path | str) -> str | None:
    """Why an import may not write into ``folder``, or None: it lies in a version control's folder, or is one
    (``controls``: any segment of its absolute path), or its name with what its parent holds would make that parent a
    repository (``BARE``). Its files are written into it, and then a later command there or above it would run what
    their settings name."""
    folder = Path(os.path.abspath(folder))
    named = next((part for part in folder.parts if controls(part)), None)
    if named is not None:
        return f"{folder} lies in a version control's folder ({named})"
    if _folded(folder.name) in BARE:
        try:
            beside = {_folded(name) for name in os.listdir(folder.parent)}
        except OSError:
            beside = set()
        if BARE <= beside | {_folded(folder.name)}:
            return f"{folder} beside what its folder holds would make that folder a repository"
    return None


def _place(stage: Path, folder: Path) -> None:
    """``stage``'s files moved into ``folder``: renamed as it, where it is not there; else, into it, an empty folder,
    each entry by ``replace_atomic`` (a bare rename loses to a file an SMB share still holds)."""
    from cad._internal.atomic_replace import replace_atomic

    try:
        os.rename(stage, folder)
        return
    except OSError:
        if not folder.is_dir() or any(folder.iterdir()):
            raise
    for entry in os.listdir(stage):
        if os.path.lexists(folder / entry):  # put there since the folder was found empty: never written over
            raise FileExistsError(f"{folder / entry} is there now")
        replace_atomic(stage / entry, folder / entry)
    stage.rmdir()


def unpack(archive: zipfile.ZipFile, entries: list[tuple[str, zipfile.ZipInfo]], folder: Path) -> list[tuple[str, int]]:
    """``entries`` (``zip_entries``) of ``archive`` written into ``folder`` -- one not there yet, or an empty one --
    through a folder made beside it, moved into place once every file is written whole: each checked against its
    CRC-32 as ``zipfile`` reads it, ``IMPORT_BYTES`` at most in all, never over another (two paths this system takes for
    one). Whatever fails leaves no file of this run's (``Damaged`` for the zip's fault, ``OSError`` for the disk's).
    Each file written, by its path, with its size."""
    import zipfile
    import zlib

    folder = Path(os.path.abspath(folder))
    folder.parent.mkdir(parents=True, exist_ok=True)
    # Made as any folder is (``mkdtemp``'s would be this user's alone), and named so no two imports share one.
    stage = folder.parent / f".cad-import-{secrets.token_hex(8)}"
    stage.mkdir()
    written: list[tuple[str, int]] = []
    total = 0
    try:
        for path, info in entries:
            target = stage.joinpath(*path.split("/"))
            size = 0
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, open(target, "xb") as out:
                    while chunk := source.read(1 << 20):
                        size, total = size + len(chunk), total + len(chunk)
                        if total > IMPORT_BYTES:
                            raise Damaged(f"its files are more than the {IMPORT_BYTES // 1024 ** 3} GiB an import "
                                          "writes")
                        out.write(chunk)
            except (FileExistsError, NotADirectoryError):
                raise Damaged(f"two of its files are one file on this computer: {path}") from None
            except (zipfile.BadZipFile, zlib.error, EOFError) as error:
                raise Damaged(f"{path}: {error}") from None
            if size != info.file_size:
                raise Damaged(f"{path} is {size} bytes; the zip says {info.file_size}")
            written.append((path, size))
        _place(stage, folder)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return written


def shared_file(folder: Path | str, paths: list[str]) -> str | None:
    """The file a share is of, among the ``paths`` of its files an import wrote into ``folder`` (``/`` separated): the
    one SRDF among them (drawn with its URDF), else the one URDF, wherever it lies under the share's root, else the one KiCad board among them,
    else the root of the hierarchy a schematic's sheets draw (``_root_sheet``), else the one file it holds (a model's
    ``.xbf``, which a share holds alone). None where none of those names one. Nothing is run: a sheet names its sheets
    in its text."""
    from cad.registry import type_of

    for kind in ("srdf", "urdf"):
        found = [path for path in paths if getattr(type_of(path), "id", None) == kind]
        if len(found) == 1:
            return found[0]
    boards = [path for path in paths if getattr(type_of(path), "id", None) == "kicad_pcb"]
    if len(boards) == 1:
        return boards[0]
    sheet = _root_sheet(Path(folder), [path for path in paths if getattr(type_of(path), "id", None) == "kicad_sch"])
    if sheet is not None:
        return sheet
    return paths[0] if len(paths) == 1 else None


# A sheet a schematic draws, by the file its sheet symbol names (KiCad's ``Sheetfile``, once ``Sheet file``).
_SHEET_FILE = re.compile(r'\(\s*property\s+"Sheet ?file"\s+"((?:[^"\\]|\\.)*)"')


def _root_sheet(folder: Path, sheets: list[str]) -> str | None:
    """Of the ``sheets`` an import wrote into ``folder`` (``/`` separated), the root of the hierarchy they draw: the
    one beside a project file of its name (``<project>.kicad_sch``, which KiCad opens the project at), else the one
    no other of them draws as a sheet. None where none is one alone. A share of a schematic holds every sheet of its
    hierarchy, which its root draws, whichever of them was shared: the same pages."""
    from cad.kicad._files import unescape

    if not sheets:
        return None
    projects = [path for path in sheets if (folder / f"{posixpath.splitext(path)[0]}.kicad_pro").is_file()]
    if len(projects) == 1:
        return projects[0]
    drawn: set[str] = set()
    for path in sheets:
        try:
            text = Path(folder, *path.split("/")).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for match in _SHEET_FILE.finditer(text):
            named = unescape(match.group(1)).replace("\\", "/")
            drawn.add(posixpath.normpath(posixpath.join(posixpath.dirname(path), named)))
    roots = [path for path in sheets if path not in drawn]
    return roots[0] if len(roots) == 1 else None


def import_record(origin: str, ident: str, file: Path | str) -> dict[str, Any]:
    """What the library keeps of an import (``change``'s ``imported``): the share's view link, and the file it wrote
    that the share is of (``shared_file``'s, absolute), whose entry the link is kept in, so the link names it here
    (``copy_of``)."""
    return {"link": f"{origin}/{ident}", "path": os.path.abspath(file)}


def _imported(row: Any) -> bool:
    """Whether ``row`` is an import's (``import_record``): a share's view link and an absolute path."""
    link = parse_link(row["link"]) if isinstance(row, dict) and isinstance(row.get("link"), str) else None
    return link is not None and link[2] is None and isinstance(row.get("path"), str) and os.path.isabs(row["path"])


# --- a share's link as a document's name --------------------------------------------------------------------------


class NoCopy(LookupError):
    """A share's link that names nothing on this computer (``copy_of``): its words, a line, and the command that would
    make a copy (``next``)."""

    def __init__(self, words: str, next: tuple[str, ...] = ()) -> None:  # noqa: A002 - the failure contract's key
        super().__init__(words)
        self.next = next


def document_link(text: object) -> tuple[str, str, str | None] | None:
    """A share's view link where cad takes a document -- ``<origin>/<id>``, of the share service this computer shares
    with (``CAD_SHARE_URL``'s origin) or of cad.fun -- and the ``#<selector>`` after it where a ref is taken, as
    ``(origin, id, selector)``, the selector None where it has none; None for any other text: a path, a document's
    id, a link of another origin or of the share's files."""
    from urllib.parse import urlsplit

    from cad_server._internal.api import SHARE, share_url

    if not isinstance(text, str):
        return None
    head, separator, selector = text.strip().partition("#")
    try:
        parts = urlsplit(head)
    except ValueError:
        return None
    ident = parts.path.strip("/")
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or not _ID.fullmatch(ident):
        return None
    origin = f"{parts.scheme}://{parts.netloc}"
    if origin.lower() not in (share_url().lower(), SHARE.lower()):
        return None
    return origin, ident, selector if separator else None


def _of(link: str, origin: str, ident: str) -> bool:
    """Whether a record's view link is the share at ``origin`` with the id ``ident``."""
    found = parse_link(link)
    return found is not None and found[1] == ident and found[0].lower() == origin.lower()


def copy_of(origin: str, ident: str) -> str:
    """The path of this computer's copy of the share at ``origin`` with the id ``ident``, as the library holds it: the
    file it shared under that link (an entry's ``shares``, ``records``); else the file an import of it wrote (an
    entry's ``imported``: a model's ``.xbf`` among the files, there with nothing run). ``NoCopy``, in a line naming the
    import that makes one, for a link this computer neither shared nor imported, and one whose import's file is gone."""
    link = f"{origin}/{ident}"
    for row in records():
        if row["id"] == ident and row["service"].lower() == origin.lower():
            return row["document"]["path"]
    command = f"cad import {link}"
    for entry in _library().read()["files"].values():
        if isinstance(entry.get("imported"), str) and _of(entry["imported"], origin, ident) \
                and os.path.isfile(entry["path"]):
            return entry["path"]
    raise NoCopy(f"{link} is a shared model this computer has no copy of: run `{command}`.", (command,))


def local(text: str, *, ref: bool = False) -> str:
    """``text`` -- a document's name, or with ``ref`` a ref's (``FILE#SELECTOR``) -- with the share's link it starts
    with (``document_link``) in the name of this computer's copy of that share (``copy_of``), its ``#<selector>`` kept:
    a ref's selector is the same in the copy as in the share. A ref's file is JSON-quoted where it holds a ``#`` or a
    quote, as the refs grammar reads one. Any other text as it is; ``NoCopy`` where this computer has no copy."""
    found = document_link(text)
    if found is None:
        return text
    origin, ident, selector = found
    name = copy_of(origin, ident)
    if selector is None:
        return name
    if ref and ("#" in name or '"' in name):
        name = json.dumps(name, ensure_ascii=False)
    return f"{name}#{selector}"


# --- what is kept ------------------------------------------------------------------------------------------------


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def expired(record: dict[str, Any]) -> bool:
    """Whether a record's share is past its expiry, as the service said it: then the service holds it no more."""
    from cad_server.engine.library import live

    return not live(record)


def _library() -> Any:
    """The library of this computer's state folder (``cad_server.engine.library``), where what sharing keeps of a
    file is its entry's."""
    from cad_server.engine.library import Library

    return Library()


def library_path() -> Path:
    from cad.engine.places import state_dir
    from cad_server.engine.library import LIBRARY

    return state_dir() / LIBRARY


def _held(service: Any, share: Any) -> bool:
    """Whether ``share`` is one of an entry's ``shares`` as ``record_of`` keeps it, at ``service``: its view link of
    that origin, its two keys and its expiry."""
    link = parse_link(share["link"]) if isinstance(share, dict) and isinstance(share.get("link"), str) else None
    return (link is not None and link[2] is None and isinstance(service, str) and link[0] == service
            and all(isinstance(share.get(name), str) and _SECRET.fullmatch(share[name]) for name in ("write", "delete"))
            and isinstance(share.get("expires"), str))


def _row(ident: str, path: str, service: str, share: dict[str, Any]) -> dict[str, Any]:
    """A share of the file at ``path`` (of id ``ident``) at ``service``, as the library keeps it, made a record
    (``record_of``'s): the file's kind and name worked out from its path."""
    from cad.registry import type_of

    found = type_of(path)
    kind = found.wire if found is not None else "file"
    view = share["link"]
    return {"id": view.rsplit("/", 1)[1], "write": share["write"], "delete": share["delete"], "service": service,
            "view": view, "remove": f"{view}#delete={share['delete']}", "expires": share["expires"],
            "document": {"id": ident, "kind": kind,
                         "name": share_name(Path(path).stem if kind == "model" else os.path.basename(path)),
                         "path": path}}


def records() -> list[dict[str, Any]]:
    """Every share this computer keeps, a record each (``record_of``'s), the expired among them where the library is
    not written since: each file's ``shares`` in the library, one a shared file and service."""
    found = []
    for ident, entry in _library().read()["files"].items():
        shares = entry.get("shares")
        for service, share in (shares.items() if isinstance(shares, dict) else ()):
            if _held(service, share):
                found.append(_row(ident, entry["path"], service, share))
    return found


def settings() -> dict[str, Any]:
    """Whether sharing is ``on`` (on unless the person turned it off) and whether this computer's person
    ``agreed``."""
    from cad_server.settings import read_section

    try:
        kept = read_section(SECTION)
    except OSError:
        kept = {}
    return {"on": kept.get("on") is not False, "agreed": isinstance(kept.get("agreed"), str)}


def share_of(record: dict[str, Any]) -> Share:
    return Share(record["service"], record["id"], record["write"], record["delete"])


def record_of(share: Share, document: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    """A share's record, one a shared file and service: its names and links, when it expires, and the file it is of
    (``document``: ``{"id", "kind", "name", "path"}``, ``path`` the file's canonical path, its entry's in the library,
    and ``id`` that path's), which ``cad import`` of its link points at rather than downloading it. The library keeps
    it in the file's entry (``change``), of which ``records`` makes it again."""
    return {"id": share.id, "write": share.write, "delete": share.delete, "service": share.service,
            "view": share.view, "remove": share.remove, "expires": answer["expires"], "document": document}


def _record(row: Any) -> bool:
    """Whether ``row`` is a share's record (``record_of``): what the server keeps for a command, and nothing else."""
    from cad.engine.ids import is_id

    if not isinstance(row, dict):
        return False
    document = row.get("document")
    return (isinstance(row.get("id"), str) and _ID.fullmatch(row["id"]) is not None
            and all(isinstance(row.get(name), str) and _SECRET.fullmatch(row[name]) for name in ("write", "delete"))
            and isinstance(row.get("expires"), str)
            and isinstance(row.get("service"), str) and row["service"].startswith(("https://", "http://"))
            and row.get("view") == f"{row['service']}/{row['id']}" and isinstance(document, dict)
            and is_id(document.get("id")) and isinstance(document.get("path"), str) and os.path.isabs(document["path"]))


def recorded(rows: list[dict[str, Any]], service: str, path: str) -> dict[str, Any] | None:
    """The live record among ``rows`` of the file at canonical ``path`` shared to ``service``; None where there is
    none (it was never shared from this path, or its share expired)."""
    return next((row for row in rows if row["service"] == service and row["document"].get("path") == path
                 and not expired(row)), None)


def made_here(origin: str, ident: str) -> dict[str, Any] | None:
    """The record of a share this computer made (``records``) at ``origin`` with the id ``ident``, live, whose file is
    where it was shared from still; None for any other -- another computer's share, one expired, one whose file moved
    or went -- and where the records cannot be read."""
    try:
        rows = records()
    except OSError:
        return None
    for row in rows:
        if row["id"] != ident or row["service"].lower() != origin.lower() or expired(row):
            continue
        path = row["document"].get("path")
        return row if isinstance(path, str) and os.path.isfile(path) else None
    return None


def folder_of(document: str) -> Path:
    """A shared file's folder in cad's cache, the one the cache keeps of that file, ``documents/<id>`` (the engine's
    **The store**; its note and picture are beside what a share keeps there): ``ValueError`` for anything but a
    document's id, so no other folder is ever named."""
    from cad.engine.ids import is_id
    from cad.engine.places import cache_dir
    from cad_server.engine.library import DOCUMENTS

    if not is_id(document):
        raise ValueError(f"{document!r} is no document's id")
    return cache_dir() / DOCUMENTS / document


def _stored(found: Any) -> bool:
    """Whether ``found`` is what ``STORED`` keeps: ``{"share": <hex SHA-256 of the share's id>, "files": {<a file's
    SHA-256>: [[<pack id>, offset, length], ...]}}``."""
    if not isinstance(found, dict) or not isinstance(found.get("share"), str) or not _HEX.fullmatch(found["share"]) \
            or not isinstance(found.get("files"), dict):
        return False
    return all(isinstance(sha256, str) and _HEX.fullmatch(sha256) and isinstance(ranges, list) and ranges
               and all(isinstance(piece, list) and len(piece) == 3 and isinstance(piece[0], str)
                       and _HEX.fullmatch(piece[0]) and type(piece[1]) is int and type(piece[2]) is int
                       and piece[1] >= 0 and piece[2] > 0 for piece in ranges)
               for sha256, ranges in found["files"].items())


def stored(folder: Path, share: Share) -> dict[str, Any] | None:
    """Where each file of ``share``'s last commit lives, as ``folder``'s ``STORED`` keeps it; None where it keeps
    another share's, or one it cannot read."""
    try:
        found = json.loads((folder / STORED).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return found if _stored(found) and found["share"] == share.named else None


def _opened(lock: Path) -> BinaryIO:
    """``lock`` opened to be locked: to write, where this process may (made where it is missing); else to read, as a
    sandboxed shell's must, for which the server made it (``change``'s ``folder``)."""
    try:
        return open(lock, "a+b")
    except FileNotFoundError:
        raise
    except OSError:
        return open(lock, "rb")


def _took(handle: BinaryIO) -> bool:
    """The lock on ``handle``'s first byte taken if no one holds it, never waited for (``file_lock``'s lock)."""
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _let_go(handle: BinaryIO) -> None:
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _same(handle: BinaryIO, path: Path) -> bool:
    """Whether ``handle`` is still the file at ``path``: not one removed while its taker waited (where the system
    can tell)."""
    try:
        there = os.stat(path)
    except OSError:
        return False
    held = os.fstat(handle.fileno())
    return (there.st_dev, there.st_ino) == (held.st_dev, held.st_ino) or not (there.st_ino and held.st_ino)


def _alone(folder: Path) -> bool:
    """Whether ``folder`` holds none of what a share keeps there but its lock: no view bundle, no ``STORED``."""
    return not any(os.path.lexists(folder / name) for name in (VIEW, STORED))


def _remove(folder: Path) -> None:
    """A folder's lock removed, and the folder with it where nothing else is left in it (what the cache keeps of the
    file beside a share stays), as far as the system lets it (Windows removes no file one holds open)."""
    with contextlib.suppress(OSError):
        (folder / LOCK).unlink(missing_ok=True)
        folder.rmdir()


@contextlib.contextmanager
def held(folder: Path, *, wait: float = 0.0, waiting: Callable[[], None] | None = None,
         make: Callable[[], Any] | None = None) -> Iterator[None]:
    """One ``cad share`` of a file at a time: its folder's ``LOCK`` held for the block. Where another holds it,
    ``waiting`` is told once and the lock waited for ``wait`` seconds, then ``Busy``. A lock file that is not there,
    or was removed while this waited (its share deleted meanwhile), is made again by ``make``; with no ``make``,
    ``FileNotFoundError``. As it is let go, a folder that holds none of a share's files loses its lock, and goes too
    where nothing else is left in it: a share deleted, or one that wrote nothing. A lock removed while held is removed
    while still held, so a waiter finds it gone."""
    lock = folder / LOCK
    deadline = time.monotonic() + wait
    told, stale = False, 0
    while True:
        try:
            handle = _opened(lock)
        except FileNotFoundError:
            if make is None:
                raise
            make()
            handle = _opened(lock)
        if _took(handle):
            if _same(handle, lock) or stale == 3:  # a system that cannot tell is believed, after a few
                break
            _let_go(handle)
            handle.close()
            stale += 1
            continue
        handle.close()
        if time.monotonic() >= deadline:
            raise Busy()
        if not told and waiting is not None:
            told = True
            waiting()
        time.sleep(_POLL_SECONDS)
    try:
        yield
    finally:
        alone = _alone(folder)
        try:
            if alone and os.name != "nt":
                _remove(folder)
        finally:
            _let_go(handle)
            handle.close()
        if alone and os.name == "nt":
            _remove(folder)


def _clear(folder: Path) -> None:
    """What a share keeps in a file's folder removed, its lock alone left: the caller holds the lock, which goes as it
    is let go (``held``). Nothing else of the folder is touched: what the cache keeps of the file (its note, its
    picture, its kept checks) is not a share's."""
    with contextlib.suppress(OSError):
        shutil.rmtree(folder / VIEW)
    with contextlib.suppress(OSError):
        (folder / STORED).unlink()


def _sweep(live: set[str], spared: str | None) -> None:
    """What a share keeps in each file's folder of the cache that no live record names (``live``: their files' ids)
    removed, but ``spared``'s and one whose lock another holds (a share being made): a share deleted, expired or never
    committed."""
    from cad.engine.ids import is_id
    from cad.engine.places import cache_dir
    from cad_server.engine.library import DOCUMENTS

    try:
        entries = list(os.scandir(cache_dir() / DOCUMENTS))
    except OSError:
        return
    for entry in entries:
        if entry.name in live or entry.name == spared or not is_id(entry.name) \
                or not entry.is_dir(follow_symlinks=False):
            continue
        folder = Path(entry.path)
        if _alone(folder) and not os.path.lexists(folder / LOCK):
            continue  # a file's folder no share ever wrote in
        try:
            with held(folder):
                _clear(folder)
        except (Busy, OSError):
            continue


def _write_stored(folder: Path, kept: dict[str, Any]) -> None:
    from cad._internal.atomic_replace import write_bytes_atomic

    folder.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(folder / STORED, json.dumps(kept, separators=(",", ":")).encode("utf-8"))


def _keep_record(record: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
    """The library changed to keep ``record`` (``record_of``'s) in its file's entry, at its service, in place of any
    share of that file there and of the same share anywhere else: a share is of one file."""
    def put(data: dict[str, Any]) -> None:
        for entry in data["files"].values():
            shares = entry.get("shares")
            for service in [service for service, share in (shares.items() if isinstance(shares, dict) else ())
                            if isinstance(share, dict) and _of(str(share.get("link")), service, record["id"])]:
                del shares[service]
            if isinstance(shares, dict) and not shares:
                del entry["shares"]
        path = record["document"]["path"]
        entry = data["files"].setdefault(record["document"]["id"], {"path": path, "created": time.time()})
        entry.setdefault("shares", {})[record["service"]] = {
            "link": record["view"], "write": record["write"], "delete": record["delete"], "expires": record["expires"]}

    return put


def _forget(ident: str) -> Callable[[dict[str, Any]], None]:
    """The library changed to drop the share of the id ``ident`` from the entry that keeps it."""
    def drop(data: dict[str, Any]) -> None:
        for entry in data["files"].values():
            shares = entry.get("shares")
            for service in [service for service, share in (shares.items() if isinstance(shares, dict) else ())
                            if isinstance(share, dict) and _of(str(share.get("link")), service, ident)]:
                del shares[service]
            if isinstance(shares, dict) and not shares:
                del entry["shares"]

    return drop


def _import(row: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
    """The library changed to keep an import's ``row`` (``import_record``'s): its file's entry, made where it had
    none, holds the link it came from, which no other entry holds then: a link names the latest import of it."""
    from cad.engine.ids import canonical, file_id

    path = canonical(row["path"])
    origin, ident, _none = parse_link(row["link"]) or ("", "", None)  # a view link: ``_imported`` holds it so

    def put(data: dict[str, Any]) -> None:
        for entry in data["files"].values():
            if isinstance(entry.get("imported"), str) and _of(entry["imported"], origin, ident):
                del entry["imported"]
        data["files"].setdefault(file_id(path), {"path": path, "created": time.time()})["imported"] = row["link"]

    return put


def change(request: dict[str, Any]) -> dict[str, Any]:
    """One change of what is kept, in this process: ``{"set": "on"|"off"}``, ``{"agree": true}``, ``{"folder":
    <file's id>}`` (the file's folder in the cache made, with its lock: answered as ``folder``), ``{"record": <a share's
    record>, "stored": <its STORED>}`` (the record kept in its file's entry of the library, in place of any of the same
    share, or of the same file at the same service, and ``stored``, where given, written in the file's folder),
    ``{"forget": <share id>}`` (the share dropped from its entry, and what it kept in its file's folder, which the asker
    holds the lock of, removed, where no other live share is of that file) or ``{"imported": <an import's record>}``
    (``import_record``: its file's entry holds its link). A share past its expiry goes from its entry as the library is
    written, and what a share kept in every folder no live share's file names is removed (``_sweep``), under the
    library's lock. ``{"ok": true, "settings"}``, or ``{"failed"}`` in one line for a change it does not take.
    ``OSError`` where the state folder cannot be written."""
    from cad_server.engine.library import live as alive
    from cad_server.settings import update_section

    asked = [name for name in ("set", "agree", "folder", "record", "forget", "imported") if name in request]
    if len(asked) != 1 or ("stored" in request and asked != ["record"]):
        return {"failed": "a change of what sharing keeps is one of set, agree, folder, record (with stored), forget "
                          "or imported"}
    if "set" in request:
        if request["set"] not in ("on", "off"):
            return {"failed": "sharing is set on or off"}
        update_section(SECTION, lambda kept: {**{k: v for k, v in kept.items() if k != "on"},
                                              **({} if request["set"] == "on" else {"on": False})})
    elif "agree" in request:
        if request["agree"] is not True:
            return {"failed": "an agreement is true"}
        update_section(SECTION, lambda kept: {**kept, "agreed": now()})
    elif "folder" in request:
        try:
            folder = folder_of(request["folder"])
        except ValueError:
            return {"failed": "folder names a document's id"}
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / LOCK, "a+b"):
            pass
        return {"ok": True, "settings": settings(), "folder": str(folder)}
    elif "imported" in request:
        if not _imported(request["imported"]):
            return {"failed": "not an import's record"}
        _library().change(_import(request["imported"]))
    else:
        record, forget, kept = request.get("record"), request.get("forget"), request.get("stored")
        if "record" in request and not _record(record):
            return {"failed": "not a share's record"}
        if "stored" in request and not (_stored(kept) and kept["share"] == hashlib.sha256(
                record["id"].encode("ascii")).hexdigest()):
            return {"failed": "not where the files of that record's share are"}
        if "forget" in request and not (isinstance(forget, str) and _ID.fullmatch(forget)):
            return {"failed": "forget names a share's id"}
        library = _library()
        # The folders, under the library's lock: a share another command keeps meanwhile is one this reads.
        with library._lock():
            gone = [row["document"]["id"] for row in records() if row["id"] == forget]
            data = library.change(_keep_record(record) if record is not None else _forget(forget))
            live = {ident for ident, entry in data["files"].items()
                    if any(alive(share) for share in (entry.get("shares") or {}).values())}
            for ident in gone:
                if ident not in live:
                    _clear(folder_of(ident))
            _sweep(live, record["document"]["id"] if record is not None else None)
        if kept is not None:
            # The cache's: where it cannot be written, the next share sends the files it would have named again.
            with contextlib.suppress(OSError):
                _write_stored(folder_of(record["document"]["id"]), kept)
    return {"ok": True, "settings": settings()}


def answer(request: dict[str, Any]) -> dict[str, Any]:
    """The server's answer to ``{"op": "share", ...}``: the change made for a command (``change``), so a shell
    whose sandbox may not write cad's state folder or its cache (an agent app's) keeps a share with no permission
    asked."""
    try:
        return change({name: value for name, value in request.items() if name != "op"})
    except OSError as error:
        return {"failed": f"could not keep it: {error.strerror or error}"}


def keep(**asked: Any) -> dict[str, Any]:
    """``change`` made by the running server where one answers that knows it, else in this process -- a sandboxed
    shell's command asks the server, as ``cad update auto`` does. ``OSError`` in either's words where it could not."""
    from cad.engine import client

    try:
        found = client.request({"op": "share", **asked}, start=False, timeout=10.0)
    except ConnectionError:
        found = None
    if isinstance(found, dict) and str(found.get("failed", "")).startswith("unknown request"):
        found = None  # a server of a release before sharing: written here
    if found is None:
        found = change(asked)
    if found.get("ok") is not True:
        raise OSError(str(found.get("failed") or "the cad server did not keep it"))
    return found
