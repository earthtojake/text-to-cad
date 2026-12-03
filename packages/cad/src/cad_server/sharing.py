"""Sharing a file: its files -- the file itself and the assets its viewing reads -- and, of a model, its source,
uploaded to the share service where its share lacks them, for anyone with its link to open in the hosted viewer and to download (``cad share``, ``cad_server.cli.share``); and a share's files written
into a folder (``cad import``, ``cad_server.cli.import_``; the engine's **Sharing**). A share is of one file, named by
its canonical path: a model is shared by its ``.xbf``, and a file that moves is another file, which shares to another
link.

What is here is the client's half of the protocol, ``FORMAT``, the standard library alone:

- **names** (``Share.new``): a share's id (16 random bytes, never text that begins with ``-``), its write secret and
  its delete secret (32 each), every one from ``secrets``, base64url without padding. The id is the capability: the service derives from it the key it
  seals the share with, and keeps neither; of the two secrets it keeps only each one's SHA-256 (``digest``);
- **links** (``Share.view``, ``Share.zip``, ``Share.remove``): ``<origin>/<id>``, ``<origin>/<id>.zip`` (its files),
  and ``<origin>/<id>#delete=<secret>``, whose part after ``#`` no browser sends to a server;
- **its files** (``Sources``, ``file_sources``): the file itself -- a model's ``.xbf`` alone among them --; a robot
  description's mesh files (``file_sources``) and a KiCad board's or schematic's project
  (``kicad_sources``): its project file, its project's own libraries, a board's 3D model files and rules, a
  schematic's sheets, each at their paths under the files' root (``root_of``: its project, never the home folder; a file
  outside it is left out, and said). Only assets among them: a file of no kind ``ASSETS`` lists for the document's
  kind is left out, and said, and ``send`` refuses a share that would hold one (``asset``). Never an installed library
  (KiCad's are KiCad's), nor a version control's file (``controlled``). Each is judged as the file it would read, every
  segment of its path resolved (``_judged``): through a link only to a file inside the root that is an asset too, read
  once (``_open_regular``: never a pipe or a device), and sent as the bytes it was judged by or not at all
  (``File.read``); and the manifest's pointer at the document among them (``document``), which is all a page reads:
  the files themselves;
- **its source** (``source_files``): of a model's ``.xbf``, exactly what made it -- each file its build record names
  (its script, its modules, the files its build read, its dependency files) inside the model's project
  (``source_root``: found from the ``.xbf`` and its script alone; never the home folder, a disk's root or a mount
  point) whose bytes, read once, are the ones the record holds for it --, at its path there, less what the project's
  own rules skip (``cad_server.ignored``: git's, read with no git, ``export-ignore``, another repository inside it),
  each judged as a file of the share is, through no link, of one name, by the names a source takes
  (``source_name``); a path the record names outside the project is judged by its text alone and never touched
  (``previous.recipe``), as by every reader of a record here (``recorded_source``, ``edited``). Of any other document
  none, as no other file names what made it. It travels beside the files, in packs of its own, which no page fetches;
- **the packs** (``Packer``): each file the share lacks as one gzip member (RFC 1952: mtime 0, no name), back to
  back, the document's own file first, the source after the files in packs of its own, a pack closed at ``PACK_BYTES`` and a member that does not fit the room left going
  on into the next, so a file of any size travels; a pack is named by the lowercase hex SHA-256 of its bytes; two
  files of the same bytes are one member, named twice;
- **the API** (``send``, ``delete``, ``download``): ``PUT /v1/shares/<id>/packs/<pack id>``, ``UPLOADS`` at a time as
  each pack closes, then the commit of the share's manifest, ``PUT /v1/shares/<id>``; ``DELETE /v1/shares/<id>``; and
  ``GET /<id>.zip``, a share's files and its source, and the document among them (``Cad-Share-Document``). With
  ``urllib``, in the calling process, so an agent app's sandbox sees the
  connection and its network rules apply; proxies as ``urllib`` takes them from the environment. A 429 waits for its
  ``Retry-After``; a commit's 409 that names missing packs sends the files in them again (``RESENDS`` times at most),
  and one that names none commits again, once. A connection that cannot be made, or an answer that is not the
  service's (a proxy's refusal: no JSON ``error``), is ``Unreachable``; the service's own refusal is ``Refused``, with
  its ``error`` and ``hint``;
- **an import** (``import_link``, ``zip_entries``, ``unpack``, ``checked_source``, ``import_record``): a share's zip
  read as the service makes one, one folder of files and the document's own among them, and written into a folder
  through one made beside it, refusing any entry that would land outside it, and any that would make a later command
  there run what a version control's settings name (a ``.git``: ``controlled``, ``unsafe_folder``), and the whole zip
  where any entry is neither an asset of the document's kind nor a file a source takes (``asset``, ``source_name``,
  ``Foreign``: a hidden file, an agent's settings or instructions, a file Python or a loader runs unread
  (``EXECUTED``), a file Python runs at start-up);
  nothing of it is run; a model's source written only where it is what the build record its ``.xbf`` holds names,
  byte for byte, else the whole import refused (``checked_source``); the document, which the library keeps with the
  link it came from;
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
  (``folder_of``, ``<cache>/documents/<id>/``): where each file of the share's last commit lives (``STORED``). A
  command asks the
  running server to write them (``{"op": "share"}``: ``answer``), which writes the library as it writes every change
  of it, and writes them itself where none answers. As a share is kept or dropped, the share's files of a folder that
  no live share's file names are removed (a share deleted, expired, or never committed). Nothing in the cache is
  needed: deleted, the next share sends every file again and keeps its link, whose keys are the library's.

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
import itertools
import json
import os
import posixpath
import re
import secrets
import shutil
import stat
import time
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO

if TYPE_CHECKING:
    import zipfile

FORMAT = "cad-share/3"
SECTION = "share"
EXPIRY_DAYS = 7
# What a share keeps in its file's folder of the cache (``folder_of``): where each file of its last commit lives.
STORED = "stored.json"
# Why a file of a document was left out of its share (``Sources.left_out``), in a line's words: what ``cad share``
# says of each, and a shared robot's page of a file its description names (``robot_view``).
LEFT_OUT_SAID = {"outside": "left out, outside the project", "gone": "left out, no longer on the disk",
                 "name": "left out, named in a way a share cannot hold",
                 "control": "left out, a version control's file (a .git folder's), which no share holds",
                 "kind": "left out, not a design file of it",
                 "ignored": "left out, which the project's own rules skip (a .gitignore, git's excludes, an "
                            "export-ignore attribute)",
                 "link": "left out, a link to a file that is not a design file of it inside the project (a share "
                         "takes a link only to one)",
                 "special": "left out, not a file but a pipe, a device or a socket, which no share reads",
                 "nested": "left out, inside another repository in the project (a submodule's, a checkout's), whose "
                           "files are not the project's",
                 "linked": "left out, a file of more than one name (a hard link), which may be the same file as one "
                           "outside the project",
                 "changed": "left out, changed since the run that made the model (not the bytes its build record "
                            "holds; run it again to share them)",
                 "unrecorded": "left out, of no bytes its build record holds",
                 "executed": "left out, what Python, a loader or Windows runs without reading it as text "
                             "(compiled code, an extension module Python imports ahead of a .py of its name, a "
                             "library, a path file, a program or script Windows runs from the folder), which no "
                             "source holds",
                 "collides": "left out, one file with another of the share where a system compares names without "
                             "their case (as an import does)"}
# The kinds whose page resolves a robot from its files: the share's manifest says beside them what its page needs to
# find each file its description names (``document``, ``robot_view``).
ROBOT = frozenset({"urdf", "srdf"})
# The names no share's source holds, whatever selects them (as each system compares a name: ``name_key``), so that a
# folder an import writes holds nothing another program acts on there unasked, before the person has read the code and
# chosen to run it. Any command the person runs there -- the printed ``cad run``, a test runner, an install from its
# dependency files -- runs the source: that is theirs to choose. Two families, a plain list each, never another
# module's idea of them:
# - what Python itself runs at start-up, before any script: ``sitecustomize.py``, ``usercustomize.py``; and, by its
#   suffix, a path file (``.pth``, ``source_name``);
# - what an agent started in that folder reads as its instructions: each agent's instructions file, in any case.
UNSAFE_SOURCE = frozenset({
    "sitecustomize.py", "usercustomize.py",
    "agents.md", "agents.override.md", "agent.md", "claude.md", "claude.local.md", "gemini.md", "warp.md", "qwen.md",
    "crush.md", "copilot-instructions.md"})
# The suffixes of what Python or the system's loader runs without reading it as text, and so never a source's, which is
# what a person reads: compiled code Python runs in place of a module's source (``.pyc``, ``.pyo``; and any file under a
# ``__pycache__``), an extension module it imports ahead of a ``.py`` of the same name (each of
# ``importlib.machinery.EXTENSION_SUFFIXES`` on every platform ends in ``.so`` or ``.pyd``; iOS's in ``.fwork``), a
# library a loader takes (``.dll``, ``.dylib``), a path file ``site`` runs at start-up (``.pth``), and what Windows
# runs by its name alone, looking in the current folder first (``cmd.exe``'s search, ``shutil.which``'s there): a
# program or a script it launches (``.exe``, ``.com``, ``.bat``, ``.cmd``, ``.ps1``), so that ``cad run``, ``uv`` or
# ``python`` typed in the folder an import wrote run the tool meant, never one of the share's. Compared on a name's
# ``name_key``.
EXECUTED = (".pyc", ".pyo", ".so", ".pyd", ".fwork", ".dll", ".dylib", ".pth", ".exe", ".com", ".bat", ".cmd", ".ps1")
# What no path a share holds has, by explicit ranges of code points, so that ``cad share``, ``cad import``, the service
# and the page judge alike whatever Unicode tables each carries: C0 and C1 controls and DEL; every space but the ASCII
# one; the invisible and format characters (a soft hyphen, joiners, bidirectional controls, variation selectors,
# tags, a byte order mark); surrogates and the two noncharacters at the end of a plane.
_UNPRINTABLE = ((0x00, 0x1F), (0x7F, 0xA0), (0xAD, 0xAD), (0x34F, 0x34F), (0x61C, 0x61C), (0x115F, 0x1160),
                (0x1680, 0x1680), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x2000, 0x200F), (0x2028, 0x202F),
                (0x205F, 0x206F), (0x3000, 0x3000), (0x3164, 0x3164), (0xD800, 0xDFFF), (0xFE00, 0xFE0F),
                (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFFB), (0xFFFE, 0xFFFF), (0x1BCA0, 0x1BCA3),
                (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))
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
_DEVICES = frozenset({"con", "prn", "aux", "nul", "conin$", "conout$",
                      *(f"{port}{n}" for port in ("com", "lpt") for n in (*"0123456789", "\u00b9", "\u00b2", "\u00b3"))})
# The folders of a version control, whose settings name commands that an ordinary command run in the folder they
# are in, or below it, runs: git's (``core.fsmonitor``, which ``git status`` runs; a hook, an alias, a pager,
# ``core.sshCommand``), Mercurial's hooks, and the like of Subversion, Bazaar, Darcs, Jujutsu, Pijul and Fossil (a
# checkout's database). Agents, shell prompts and editors run such commands unasked, so no share holds a file in one:
# ``cad share`` leaves it out, saying so, the service refuses a manifest that names one, and ``cad import`` writes
# none, whoever made the share. Each as ``name_key`` spells it.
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


class Damaged(ValueError):
    """A share's zip that is not one the service makes (``zip_entries``, ``unpack``, ``download``): its words."""


class Unsafe(Damaged):
    """A share's zip, or the folder an import would write it into, that would make a later command there run what a
    version control's settings name (``controlled``, ``unsafe_folder``): the path, in its words."""


class Foreign(Damaged):
    """A share's zip that holds a file no share of its kind holds (``zip_entries``: ``asset``, ``source_name``), or
    whose document is of no kind this release shares: the first such entry (``entry``, by its name in the zip, None
    where its document is of no kind) and the kind (``kind``, None for none). No share cad makes holds one: nothing of
    the zip is written."""

    def __init__(self, entry: str | None, kind: str | None, paths: list[str] = (), why: str = "") -> None:
        if entry is not None and kind is not None and why:
            words = f"it holds {entry}, {why}"
        elif entry is not None and kind is not None:
            words = f"it holds {entry}, which is no file of {KIND_WORDS.get(kind, 'a document')}'s share"
        else:
            named = ", ".join(list(paths)[:5]) + (", ..." if len(paths) > 5 else "")
            words = f"its document ({named or 'none named'}) is of no kind this release of cad shares"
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


# --- a share's files ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class File:
    """One file a share holds: its path in the share (under the files' root), its bytes' SHA-256 and size, and the file
    on this computer it is read from (``source``)."""

    path: str
    sha256: str
    size: int
    source: Path

    def read(self) -> bytes:
        """Its bytes, still the ones that were judged and read of it (``Unsharable`` for a file changed since: other
        bytes, a link where the file was, a pipe or a device), never more than its size: whatever is at its place
        now, what is sent is the bytes the share's files were judged by, or nothing."""
        try:
            with _open_regular(self.source) as handle:
                data = handle.read(self.size + 1)
        except OSError:  # gone, a link at its place, a pipe or a device (``_Special``)
            raise Unsharable(f"{self.path} changed while it was shared: share it again") from None
        if len(data) != self.size or hashlib.sha256(data).hexdigest() != self.sha256:
            raise Unsharable(f"{self.path} changed while it was shared: share it again")
        return data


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
    if not isinstance(path, str) or not path or not printable(path) or "\\" in path or ":" in path:
        return False
    try:
        size = len(path.encode("utf-8"))
    except UnicodeEncodeError:
        return False
    parts = path.split("/")
    return size <= PATH_BYTES and all(part not in ("", ".", "..") and not controls(part) for part in parts)


def printable(text: str) -> bool:
    """Whether ``text`` holds no code point of ``_UNPRINTABLE``'s ranges."""
    return not any(low <= ord(character) <= high for character in text for low, high in _UNPRINTABLE)


_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def name_key(segment: str) -> str:
    """A path's segment as every rule of a name here compares it (a version control's folder, a repository's bare form,
    a name no source holds, a device's name), by one recipe the service and the page follow too: without the code
    points HFS+ ignores, before an NTFS stream's ``:``, in Unicode's compatibility form (NFKC: ``ſ`` is ``s``, ``ﬁ`` is
    ``fi``, a full-width letter its ASCII one), ``İ`` and ``ı`` as ``i`` (the two letters whose case maps them onto an
    ASCII one), without the dots and spaces Windows drops from a name's end, its ASCII letters in lower case."""
    name = "".join(character for character in segment if character not in _IGNORED).split(":", 1)[0]
    name = unicodedata.normalize("NFKC", name).replace("\u0130", "i").replace("\u0131", "i")
    return name.rstrip(". ").translate(_ASCII_LOWER)


def collision_key(path: str) -> str:
    """The key two paths of one share are one file by where a system compares names without their case, the same in
    ``cad share``, ``cad import``, the service and the page: each segment's ``name_key`` in Unicode's lowercase mapping
    (``str.lower``: ``①.py`` and ``1.py`` are one, as ``ﾓﾃﾞﾙ`` and ``モデル``, and ``Gehäuse`` and ``GEHÄUSE``)."""
    return "/".join(name_key(segment).lower() for segment in path.split("/"))


def controls(segment: str) -> bool:
    """Whether a path's segment names a version control's folder (``CONTROL``) on some system: as any of them
    compares it (``name_key``), or as Windows' short name of it (``GIT~1``)."""
    name = name_key(segment)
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
            children.setdefault(folder, {}).setdefault(name_key(parts[depth]),
                                                       path if depth == len(parts) - 1 else "")
    for folder, names in children.items():
        if BARE <= names.keys() and names["head"]:
            return names["head"]
    return None


def _digested(handle: BinaryIO) -> tuple[str, int]:
    found, size = hashlib.sha256(), 0
    while chunk := handle.read(1 << 20):
        found.update(chunk)
        size += len(chunk)
    return found.hexdigest(), size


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
    absolute path (``file``) and its path among ``files`` (``shared``); of a source, its script. ``withheld``: why none
    of a model's source goes, where none does (``source_files``)."""

    files: tuple[File, ...] = ()
    kind: str = ""
    root: str | None = None
    left_out: tuple[tuple[str, str], ...] = ()
    file: str | None = None
    shared: str | None = None
    links: tuple[tuple[str, str | None], ...] = ()
    withheld: str = ""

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


def _executed(path: str) -> bool:
    """Whether a path (``/`` separated) is of what Python or a loader runs without reading it as text: a suffix of
    ``EXECUTED``, or under a ``__pycache__``, as ``name_key`` spells each segment."""
    parts = path.split("/")
    return name_key(parts[-1]).endswith(EXECUTED) or any(name_key(part) == "__pycache__" for part in parts)


def source_name(path: str) -> bool:
    """Whether a share's source may hold a file at ``path`` (``/`` separated, under the files' root), on the computer
    that sends it and on the one that imports it alike: a path a share takes (``sharable``), every segment one Windows
    holds too (``_windows_holds``: an import there writes it), none hidden (a ``.``: an agent's, an editor's or a
    shell's settings, a ``.env``) or a ``__pycache__``, and no name of ``UNSAFE_SOURCE``'s nor one that ends in a suffix
    of what Python or a loader runs without reading it as text (``EXECUTED``: compiled code, an extension module, which
    Python imports ahead of a ``.py`` of its name, a library, a path file), each as ``name_key`` spells it. It judges names, never
    contents: what an import writes of a source is also what its document's build record names, byte for byte
    (``recorded_source``)."""
    if not sharable(path):
        return False
    parts = path.split("/")
    name = name_key(parts[-1])
    return not any(part.startswith(".") or not _windows_holds(part) or name_key(part) == "__pycache__"
                   for part in parts) \
        and name not in UNSAFE_SOURCE and not name.endswith(EXECUTED)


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
    ``.git``), wherever it is -- at a mount point (a container's or a devcontainer's project folder), over one (a
    folder of a checkout mounted from elsewhere), a disk's root that is one. Where there is none, the deepest folder
    that holds them all, never a mount point nor one over it.
    Never, in either case, the home folder (``home``, else this user's) or a folder over it, nor a disk's root: where
    none holds them all, the deepest that holds ``core`` and those of ``paths`` that the highest folder allowed over
    ``core`` holds; the files outside the root are left out by the caller. ``Unsharable`` where ``core`` alone needs a
    folder never allowed (a board in the home folder itself, or at a mount point that is no checkout and no project),
    its hint the way round there is in that case."""
    home = home if home is not None else os.path.expanduser("~")
    homes = [os.path.realpath(home)] if os.path.isabs(home) else []
    held = {os.path.normcase(os.path.realpath(root)) for root in projects or ()}

    def allowed(at: str) -> bool:  # neither a disk's root nor the home folder or one over it
        real = os.path.realpath(at)
        return os.path.dirname(real) != real and not any(_inside(each, real) for each in homes)

    def mounted(at: str) -> bool:
        return os.path.ismount(os.path.realpath(at))

    def chain(at: str) -> list[str]:
        found = [at]
        while os.path.dirname(found[-1]) != found[-1]:
            found.append(os.path.dirname(found[-1]))
        return found

    first = os.path.normpath(core[0])
    drive = os.path.normcase(os.path.splitdrive(first)[0])
    core = [os.path.normpath(path) for path in core]
    for at in chain(os.path.dirname(first)):
        if homes and _inside(homes[0], os.path.realpath(at)):  # the home folder, or one over it: never
            break
        # A checkout's root or a project the viewer has, wherever it is: at a mount point, over one (a folder of a
        # checkout mounted from elsewhere), a disk's root that is one.
        if (os.path.normcase(os.path.realpath(at)) in held or os.path.lexists(os.path.join(at, ".git"))) \
                and all(_inside(path, at) for path in core):
            return at
    same = [os.path.normpath(path) for path in paths if os.path.normcase(os.path.splitdrive(path)[0]) == drive]
    try:
        centre = os.path.commonpath([os.path.dirname(path) for path in core])
    except ValueError:  # another drive
        centre = os.path.dirname(first)
    room = list(itertools.takewhile(lambda at: allowed(at) and not mounted(at), chain(centre)))
    if not room or room[0] != centre:
        names = " and ".join(dict.fromkeys(os.path.basename(path) for path in core))
        if allowed(centre):  # a mount point that is no checkout and no project the viewer has
            raise Unsharable(f"no folder but {centre} (a mount point) holds {names}, and a share holds a project's "
                             "files, never a whole disk's: move them into a folder of their own, or open "
                             f"{centre} as a project in the viewer (a checkout there is one too)")
        above = ("the home folder, or a folder over it" if homes and _inside(homes[0], os.path.realpath(centre))
                 else "a disk's root")
        raise Unsharable(f"no folder but {centre} ({above}) holds {names}, and a share holds a project's files, never "
                         "those of the home folder or a disk: move them into a folder of their own")
    top = room[-1]
    return os.path.commonpath([centre, *(os.path.dirname(path) for path in same if _inside(path, top))])


def _taken(path: str, root: str) -> str | None:
    """``path``'s path under ``root``, as a share's manifest names it (``/`` separated), where a share takes it. Both
    are absolute and normalized, and the path is judged by its text as named: never as Windows completes a path
    (``os.path.relpath`` there drops a last segment's trailing dots and spaces, so ``note.`` would be judged as the
    ``note`` Windows opens for it)."""
    try:
        relative = Path(path).relative_to(root).as_posix()
    except ValueError:  # not under the root
        return None
    return relative if sharable(relative) else None


def _untaken(path: str, root: str) -> str:
    """Why a share does not take ``path``, which lies under ``root``: ``control``, in a version control's folder
    (``controls``), else ``name``, a name no share holds."""
    relative = Path(path).relative_to(root).as_posix()
    return "control" if any(controls(part) for part in relative.split("/")) else "name"


def paired_urdf(path: str) -> Path | None:
    """The URDF the SRDF at ``path`` plans for, as ``cad inspect`` and the viewer pair one
    (``cad.srdf._validation.find_paired_urdf``: the one same-folder ``.urdf``, in any case, whose ``<robot name>`` is
    its own), or None where it pairs with none. Pairing reads names alone: whether either description reads whole
    is its page's to say."""
    import xml.etree.ElementTree as ET

    from cad._engine.robot_model import local_name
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

    from cad._engine.robot_model import local_name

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
    no share holds (``document``)."""
    from cad._engine import urdf_source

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


def robot_facts(file: str, kind: str, name: Callable[[str], str | None]) -> tuple[dict[str, Any], list[str]]:
    """The one rule for what a page needs beside a robot's files to find each file its description (``file``, of
    ``kind``: ``urdf``, ``srdf``) names, as the engine finds it, each path said by ``name`` (its name among the files
    the page has, from the folder they are named from; None for none): ``urdf``, an SRDF's URDF (the one it pairs with,
    ``paired_urdf``; None for a URDF, and for an SRDF that pairs with none); ``packages``, the folder of each ROS
    package a ``package://`` reference names (``mesh_uri.package_root``), by such a name; ``references``, the file each
    reference that names one by an absolute path or a ``file:`` URI names (or by a relative path spelt with ``\\``,
    which a page reads as no path of its). With them, the path of the file each reference names, in their order
    (``as_named``, a path beside the description): what a share holds and what the engine's listing reads are judged
    from these. A share's facts (``robot_view``) and the engine's listing of a robot (``viewer.robot_files``) are
    these."""
    from urllib.parse import unquote, urlparse

    from cad._engine import mesh_uri

    urdf = paired_urdf(file) if kind == "srdf" else Path(file)
    facts: dict[str, Any] = {"urdf": name(os.path.normpath(os.path.abspath(urdf))) if kind == "srdf" and urdf else None,
                             "packages": {}, "references": {}}
    named: list[str] = []
    for reference in mesh_references(urdf) if urdf is not None else []:
        if mesh_uri.scheme(reference) == "package":
            package = unquote(urlparse(reference).netloc).strip()
            folder = mesh_uri.package_root(package, urdf.parent.resolve()) if package else None
            placed = name(str(folder)) if folder is not None else None
            if placed is not None:
                facts["packages"].setdefault(package, placed)
            path = as_named(reference, urdf.parent)
        else:
            local = mesh_uri.local_path(reference)
            path = os.path.normpath(os.path.join(urdf.parent, local)) if local is not None else None
            if path is not None and (os.path.isabs(local) or "\\" in local):
                placed = name(path)
                if placed is not None:
                    facts["references"].setdefault(reference, placed)
        if path is not None:
            named.append(path)
    return facts, named


def robot_view(sources: Sources) -> dict[str, Any]:
    """What a share's manifest says of a robot beside its files (``document``), which the share's page reads them with:
    what its page needs to find each file its description names (``robot_facts``, each file by its path from
    ``sources.root``, ``..`` steps where it is over it; ``urdf`` only where the share holds it) and ``leftOut``, each
    file left out of them by its path from the root, why (``reason``, ``left_out``'s) and that said in words
    (``said``, ``LEFT_OUT_SAID``)."""
    root = sources.root or os.path.dirname(sources.file or ".")

    def under(path: str) -> str | None:
        try:
            return Path(os.path.relpath(path, root)).as_posix()
        except ValueError:  # another drive
            return None

    facts, _named = robot_facts(sources.file or ".", sources.kind, under)
    if facts["urdf"] not in {file.path for file in sources.files}:
        facts["urdf"] = None
    left = [{"name": name, "reason": why, "said": LEFT_OUT_SAID.get(why, why)}
            for path, why in sources.left_out for name in [under(path)] if name is not None]
    return {**facts, "leftOut": left}


def document(sources: Sources) -> dict[str, Any]:
    """What a share's manifest says of its document (``document``): its ``kind`` (its type's id), its ``name`` (its
    file's), and its own ``file``, its path among the share's files; of a robot, what its page needs beside them to
    find each file its description names (``robot_view``: ``urdf``, ``packages``, ``references``, ``leftOut``).
    ``Unsharable`` for an SRDF that pairs with no URDF, which has nothing to show: in the engine's words, where it reads
    none."""
    if not sources.shared or not sources.file:
        raise Unsharable("the document has no file to show")
    found = {"kind": sources.kind, "name": os.path.basename(sources.file), "file": sources.shared}
    if sources.kind not in ROBOT:
        return found
    if sources.kind == "srdf" and paired_urdf(sources.file) is None:
        from cad._engine import urdf_source

        try:
            urdf_source.read_srdf(Path(sources.file))
        except Exception as error:  # noqa: BLE001 - its words, whatever refused it
            raise Unsharable(str(error)) from None
        raise Unsharable(f"{os.path.basename(sources.file)} pairs with no URDF beside it")
    return {**found, **{name: value for name, value in robot_view(sources).items() if value}}


def as_named(reference: str, base: Path) -> str | None:
    """Where a mesh reference that names a file (``urdf_source.mesh_file``) puts it, as it is named, never resolved: a
    ``package://`` one in its package's folder, any other beside the description, so that a link on the way is judged
    as the file it reaches (``_judged``). None where the reference names no place this way."""
    from urllib.parse import unquote, urlparse

    from cad._engine import mesh_uri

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
        except (OSError, ValueError):  # no readable schematic: its page, reading its files, says why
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


def _build_record(xbf: str | os.PathLike[str]) -> dict[str, Any] | None:
    """The build record the ``.xbf`` at ``xbf`` holds (``previous.of``), or None where it holds none that reads."""
    from cad._engine import previous

    try:
        found = previous.of(Path(xbf))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def _source_root(xbf: str, record: dict[str, Any], *, home: str | None = None,
                 projects: list[str] | None = None) -> tuple[str | None, str | None, str | None]:
    """``source_root``'s root, the script the record names (absolute, as ``previous.recorded_path`` places it, or None)
    and why it does not choose the root (None where it does): ``gone``, ``changed`` (not the bytes the record holds),
    ``outside`` (only a folder never allowed holds it with the ``.xbf``, or a path no reader takes)."""
    from cad._engine import previous

    told = record.get("source") if isinstance(record.get("source"), dict) else {}
    if told.get("kind") != "script":
        return None, None, None
    script = previous.recorded_path(told.get("path"), os.path.dirname(xbf))
    why = "outside"
    if script is not None:
        try:
            candidate = root_of([xbf, script], [], home=home, projects=projects)
        except Unsharable:
            candidate = None
        if candidate is not None:
            # Read only inside a folder a source may be judged in, and only a regular file, never waiting.
            found = previous.bytes_digest(script) if os.path.lexists(script) else None
            if found is not None and found == told.get("sha256"):
                return candidate, script, None
            why = "gone" if not os.path.lexists(script) else "changed"
    return root_of([xbf], [], home=home, projects=projects), script, why


def source_root(xbf: str, record: dict[str, Any], *, home: str | None = None,
                projects: list[str] | None = None) -> str | None:
    """The folder a model's source is judged in: its project. It is found from its ``.xbf`` (at ``xbf``) and the script
    its build ``record`` names, never from the record's other paths, and from the script only where that is there with
    the bytes the record holds for it (a record cannot widen the root with a script it names and does not hold):
    ``root_of`` over both, the nearest folder that is a project the viewer has (``projects``) or a checkout's root,
    else the deepest that holds both. Otherwise, the ``.xbf``'s own project (``root_of`` over it alone: a checkout's
    root or a project over it, else its folder). Never the home folder or one over it, a disk's root, nor a mount point
    that is no project (``root_of``). None where the record names no script. ``Unsharable`` where only a folder never
    allowed holds the ``.xbf``."""
    return _source_root(xbf, record, home=home, projects=projects)[0]


def _read_source(each: str) -> tuple[str, int, int]:
    """The SHA-256, size and count of names of the file at ``each`` (absolute, inside its root, reaching itself), read
    once as ``_open_regular`` opens it, through no link: ``Unsharable`` where ``each`` reaches another file now than the
    one it opened, ``_Special`` for one that is no regular file. Its path is compared as this system compares paths
    (``_resolves_as_named``): on Windows ``Parts.py`` reaches the file named ``parts.py``, unchanged."""
    with _open_regular(each) as handle:
        opened = os.fstat(handle.fileno())
        try:
            now = os.stat(each, follow_symlinks=False)
        except OSError:
            now = None
        if now is None or os.path.normcase(os.path.realpath(each)) != os.path.normcase(os.path.normpath(each)) \
                or not os.path.samestat(opened, now):
            raise Unsharable(f"{each} changed while it was shared: share it again")
        sha256, size = _digested(handle)
        return sha256, size, opened.st_nlink


def _skipped(rules: Any, each: str) -> str | None:
    """Why the project's own rules skip ``each`` (``ignored.Rules.skipped``), or None; ``!`` and the words where a file
    of git's that decides it cannot be read (``ignored.Unreadable``): nothing is told of it then."""
    from cad_server.ignored import Unreadable

    try:
        return rules.skipped(each)
    except Unreadable as error:
        return f"!{error}"


def source_files(sources: Sources, *, home: str | None = None,
                 projects: list[str] | None = None) -> tuple[Sources, Sources | None]:
    """The source of the document whose files are ``sources`` (``file_sources``), and those files again at their paths
    under the source's root: exactly what made it, as the build record its ``.xbf`` holds names it
    (``previous.recipe``: the script, its modules, each file a body read, its dependency files), each file whose bytes,
    read once, are the ones the record holds for it (its SHA-256), and no other. The root is the model's project
    (``source_root``, from the ``.xbf`` and its script alone); what the record names outside it is left out, judged by
    its text alone, never touched (``outside``). Each file inside is judged as a file of the share is, but that a link
    is never followed (``link``), a file of more than one name is left out (``linked``: a hard link to a file outside
    would not show), the name a source takes (``source_name``), the project's own rules (``ignored.Rules``: git's, read
    with no git, and ``export-ignore``: ``ignored``, ``export-ignore``, ``nested``), and its bytes: ``changed`` where
    they are not the record's, ``unrecorded`` where it holds none. Each left out is said. The files' own ``.xbf`` goes
    among the files alone. None for a document whose producer this engine does not know: every kind but an ``.xbf`` (a
    STEP, a mesh, a DXF a model declared names no model), and an ``.xbf`` with no build record of a script (a shape
    handed over, a file another program wrote). A source with no file and a reason (``withheld``) where the record is
    of an earlier release, which holds no bytes to check a file by, where its script lies outside any folder a source
    is judged in, or where a file of git's that decides what the project skips cannot be read: none of it goes then."""
    from cad._engine import previous
    from cad_server.ignored import Rules, Unreadable

    if sources.kind != "xbf" or not sources.file:
        return sources, None
    xbf = sources.file
    record = _build_record(xbf)
    told = record.get("source") if record is not None and isinstance(record.get("source"), dict) else {}
    if record is None or told.get("kind") != "script":
        return sources, None
    if record.get("schema") != previous.SCHEMA:
        return sources, Sources(kind="source", withheld="its build record is of an earlier release of cad, which "
                                "holds no bytes to check its files by: run the model again to share its source")
    root, named_script, script_why = _source_root(xbf, record, home=home, projects=projects)
    recipe = previous.recipe(record, Path(xbf).parent, root) if root is not None else None
    if root is None or recipe is None:
        return sources, Sources(kind="source", withheld="its build record names no script")
    script = os.path.normpath(recipe["script"]) if recipe["script"] is not None else None
    files = _gathered(xbf, "xbf", [xbf], root)
    try:
        rules = Rules(root)
    except Unreadable as error:
        return files, Sources(kind="source", root=root, file=script, withheld=f"{error}, so what the project skips "
                              "cannot be told and none of its source goes")
    # The script, where it did not choose the root: as why (gone, of other bytes, outside), never read again.
    left: list[tuple[str, str]] = [(row["path"] or row["recorded"],
                                    script_why if script_why and row["path"] == named_script else "outside")
                                   for row in recipe["outside"]]
    chosen: dict[str, File] = {}
    for entry in recipe["files"]:
        each = os.path.normpath(entry["path"])
        if os.path.normcase(each) == os.path.normcase(xbf):
            continue
        taken = _taken(each, root)
        if taken is None:
            left.append((each, _untaken(each, root)))
        elif not source_name(taken):
            left.append((each, "executed" if _executed(taken) else "name"))
        elif not os.path.lexists(each):
            left.append((each, "gone"))
        elif not _resolves_as_named(each):
            left.append((each, "link"))
        elif os.path.isdir(each):
            left.append((each, "gone"))
        elif (why := _skipped(rules, each)) is not None:
            if why.startswith("!"):
                return files, Sources(kind="source", root=root, file=script, withheld=f"{why[1:]}, so what the "
                                      "project skips cannot be told and none of its source goes")
            left.append((each, "ignored" if why == "export-ignore" else why))
        else:
            try:
                sha256, size, names = _read_source(each)
            except _Special:
                left.append((each, "special"))
                continue
            except OSError as error:  # a link put in its place since it was judged, among others
                raise Unsharable(f"{each} could not be read as it was judged ({error.strerror or error}): share it "
                                 "again") from None
            if names > 1:
                left.append((each, "linked"))
            elif entry["sha256"] is None:
                left.append((each, "unrecorded"))
            elif sha256 != entry["sha256"]:
                left.append((each, "changed"))
            else:
                # By its path as the record names it: two names this system takes for one file are two here, and
                # both left out below.
                chosen[each] = File(taken, sha256, size, Path(each))
    # No two of them one file where a system compares names without their case or composition (as an import does):
    # each such source file left out, and said.
    owned = {collision_key(file.path) for file in files.files}
    keys: dict[str, list[str]] = {}
    for key, file in chosen.items():
        keys.setdefault(collision_key(file.path), []).append(key)
    for folded_path, held_keys in keys.items():
        if len(held_keys) > 1 or folded_path in owned:
            for key in held_keys:
                left.append((str(chosen.pop(key).source), "collides"))
    # No repository's bare form among the files and the source, which an import writes into one folder.
    while (found := controlled([*(file.path for file in files.files), *(file.path for file in chosen.values())])):
        key = next((key for key, file in chosen.items() if file.path == found), None)
        if key is None:
            break
        left.append((str(chosen.pop(key).source), "control"))
    held = sorted(chosen.values(), key=lambda file: file.path)
    if sum(file.size for file in (*held, *files.files)) > IMPORT_BYTES:
        raise Unsharable(f"its files and its source are more than the {IMPORT_BYTES // 1024 ** 3} GiB an import writes")
    return files, Sources(tuple(held), "source", root, tuple(left), script,
                          _taken(script, root) if script is not None else None)


def edited(xbf: str, built: float, *, home: str | None = None, projects: list[str] | None = None) -> list[str]:
    """The code the model whose ``.xbf`` is at ``xbf`` was made from that was modified after ``built``, when it was last
    made here (the ``.xbf``'s time, or a later run's, which may take the ``.xbf`` whole and write nothing): its script
    and its modules as the build record the file holds names them, of those inside its project (``source_root``, else
    the ``.xbf``'s own folder; judged by their paths' text first, ``previous.recipe``), each by its path here, of those
    still on the disk. Its share holds the model as that run made it, never the edit. None where it holds no record."""
    from cad._engine import previous

    record = _build_record(xbf)
    if record is None:
        return []
    try:
        root = source_root(xbf, record, home=home, projects=projects)
    except Unsharable:
        root = None
    recipe = previous.recipe(record, Path(xbf).parent, root or os.path.dirname(xbf))
    if recipe is None:
        return []
    told = record["source"]
    code = {os.path.normcase(path) for path in (previous.recorded_path(told.get("path"), os.path.dirname(xbf)),
                                                *(previous.recorded_path(row[0], os.path.dirname(xbf))
                                                  for row in record.get("modules") or [] if isinstance(row, list) and row))
            if path is not None}
    found = []
    for entry in recipe["files"]:
        if os.path.normcase(entry["path"]) not in code:
            continue
        try:
            if os.stat(entry["path"]).st_mtime > built:
                found.append(entry["path"])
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


def _manifest(name: str, document: dict[str, Any], sources: Sources, source: Sources | None,
              where: dict[str, list[list[Any]]]) -> bytes:
    """The share's manifest (``FORMAT``): its ``name``; its ``document`` (``document``: the document's kind, name and
    own file among its files, and for a robot what its page needs beside them); its ``files``, and where any travels,
    its ``source`` (``source_files``), each by its path under the files' root, with its bytes' SHA-256 and size, and
    the ranges of the packs its gzip member lies in."""

    def listed(found: tuple[File, ...]) -> dict[str, Any]:
        return {file.path: {"sha256": file.sha256, "bytes": file.size, "at": where[file.sha256]} for file in found}

    return json.dumps({"format": FORMAT, "name": name, "document": document, "files": listed(sources.files),
                       **({"source": listed(source.files)} if source is not None and source.files else {})},
                      separators=(",", ":")).encode("utf-8")


def forbidden(sources: Sources, source: Sources | None = None) -> str | None:
    """The first of a share's files that no share holds, or None: one that is no asset of its document's kind
    (``asset``) -- code, above all: whatever gathered the files, none of it goes among them --, one of its source
    whose name no source takes (``source_name``), and a path of both."""
    held = source.files if source is not None else ()
    paths = {file.path for file in sources.files}
    if held and sources.kind != "xbf":  # only a model has a source: no other document names what made it
        return held[0].path
    return next((file.path for file in sources.files if not asset(sources.kind, file.path)),
                next((file.path for file in held if not source_name(file.path) or file.path in paths), None))


def send(share: Share, sources: Sources, stored: dict[str, Any] | None = None, *, name: str,
         document: dict[str, Any], source: Sources | None = None, waiting: Callable[[float], None] | None = None) -> Sent:
    """The share of ``sources`` (the document's files) and of ``source`` (the source that made it, ``source_files``;
    none where None), named ``name`` (``share_name``), its ``document`` the pointer ``document`` makes, committed once
    the packs it names are uploaded: a file whose content ``stored`` holds for this share (``STORED``: its last commit)
    keeps its ranges, and every other goes into new packs, the document's own file first, as its page reads it first,
    then the others by their paths, then the source in packs of its own, which a page never fetches; two files of the
    same bytes are one member, named twice. A commit's 409 naming missing packs forgets them and sends the files in them again (``RESENDS`` times
    at most); a 409 naming none commits again, once. ``Refused`` for any other refusal (a 403: a share of that id that
    another write secret made, which only a new share can be), ``Unreachable`` where the service does not answer,
    ``Unsharable`` for a file no share holds (``forbidden``) or more files than a share holds, before anything is sent,
    and for a file changed meanwhile. ``waiting``: told each wait a 429 asks for."""
    refused = forbidden(sources, source)
    if refused is not None:
        raise Unsharable(f"the share would hold {refused}, which is no asset of a {sources.kind or 'document'} and "
                         "no file a share's source takes: a share holds the file and its assets, and its source apart")
    found = sorted(sources.files, key=lambda file: (file.path != sources.shared, file.path))
    made = list(source.files) if source is not None else []
    if len(found) + len(made) > MOST_FILES:
        raise Unsharable(f"its files are {len(found)}, more than the {MOST_FILES} a share holds")
    where = {sha256: ranges for sha256, ranges in stored["files"].items()} \
        if stored is not None and stored.get("share") == share.named else {}
    unique: dict[str, File] = {}
    for file in [*found, *made]:
        unique.setdefault(file.sha256, file)
    read = {file.sha256 for file in found}  # what a page reads: never in a pack of the source's
    went: set[str] = set()
    packs = size = 0

    def pack(todo: list[File]) -> None:
        nonlocal packs, size
        for part in ([file for file in todo if file.sha256 in read], [file for file in todo if file.sha256 not in read]):
            if part:
                at, count, sent = _upload(share, part, waiting)
                where.update(at)
                went.update(at)
                packs, size = packs + count, size + sent

    pack([file for sha256, file in unique.items() if sha256 not in where])
    resent, again = 0, False
    while True:
        try:
            answer = _commit(share, _manifest(name, document, sources, source, where), waiting)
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
    return Sent(answer, {"files": sum(1 for file in [*found, *made] if file.sha256 in went), "bytes": size,
                         "packs": packs}, {"share": share.named, "files": {sha256: where[sha256] for sha256 in unique}})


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


def download(origin: str, ident: str, into: BinaryIO, *, waiting: Callable[[float], None] | None = None) -> str:
    """``GET <origin>/<id>.zip``: a share's files and its source, a zip of one folder, written into ``into``
    (``ZIP_BYTES`` at most), from this process as every request here is; the path among them of the document's own
    file, as the zip's ``Cad-Share-Document`` names it (percent-encoded UTF-8; ``""`` where it names none). A 429 is
    waited out as every request's is; ``Refused`` for the service's refusal (a 404: no share of that id, expired or
    deleted), ``Unreachable`` where it does not answer, ``Damaged`` for a zip larger than a share's."""
    from urllib.parse import unquote

    share = Share(origin, ident, "", "")
    status, found, told = _asked("GET", share, "", {"Accept": "application/zip"}, None, waiting,
                                 address=f"{origin}/{ident}.zip", into=into)
    if status != 200:
        raise _refused(status, found, "the share's files", share)
    try:
        return unquote(str(told.get("Cad-Share-Document") or ""), errors="strict") if told is not None else ""
    except UnicodeDecodeError:
        raise Damaged("its Cad-Share-Document header names no path") from None


def _windows_holds(segment: str) -> bool:
    """Whether Windows holds a file or a folder of the name ``segment``: none of ``<>"|?*``, no dot or space at its end,
    and no device's name before its first dot (``aux.py``, ``con``)."""
    return bool(segment) and not any(character in segment for character in '<>"|?*') and segment[-1] not in ". " \
        and name_key(segment).split(".")[0].strip(" ") not in _DEVICES


def _plain(segment: str) -> bool:
    """Whether a path's segment names a file or a folder here as it does everywhere: no empty, ``.`` or ``..``
    segment, nothing unprintable, no ``\\`` or ``:`` (a drive, a stream); on Windows none of its device names and
    nothing it cannot hold (``_windows_holds``)."""
    if segment in ("", ".", "..") or not printable(segment) or "\\" in segment or ":" in segment:
        return False
    return os.name != "nt" or _windows_holds(segment)


def zip_entries(archive: zipfile.ZipFile, document: str) -> tuple[str, str, list[tuple[str, zipfile.ZipInfo]]]:
    """A share's zip read as the service makes one: the name of its one folder, the kind of the document it is of (its
    own file ``document``, by its path among them, which the zip's ``Cad-Share-Document`` names), and each file in it by
    its path there (``/`` separated), in the zip's order: the document's files and its source, in one tree. ``Damaged``
    for anything else: an entry outside the folder; a path that is absolute, names a drive or holds a segment no
    folder here takes (``_plain``: a control character among them); a link, or anything but a file or a folder; an
    encrypted entry; a path twice, as this system or another compares names (``collision_key``: case, compatibility form, Windows'
    trailing dots and spaces), or a file where another's folder is; more entries than a share's, or files it says are
    more than ``IMPORT_BYTES``. ``Unsafe`` for a folder or a file that would make a later command in the folder
    written, or below it, run what a version control's settings name (``controlled``): one of a ``.git`` (its own name
    ``.git`` too), a repository's bare form. ``Foreign`` for a document of no kind this release shares, or that is
    none of its files, and for the first entry that is neither an asset of its kind (``asset``) nor a file a share's
    source takes (``source_name``: a hidden file or folder, an agent's settings or instructions, a file Python or a
    loader runs unread (``EXECUTED``), a file Python runs at start-up): no share cad makes holds one. Whoever made the zip, nothing of it is written then. That a
    source is what its document's build record names is judged once it is written aside (``checked_source``)."""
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
            seen = folded.setdefault(collision_key(prefix), prefix)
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
    from cad.registry import type_of

    kind = getattr(type_of(document), "id", None) if document in paths else None
    if kind not in ASSETS:
        raise Foreign(None, None, [document] if document else [])
    # Only a model's share holds a source: no other document names what made it.
    stranger = next((path for path in paths if not asset(kind, path) and not (kind == "xbf" and source_name(path))),
                    None)
    if stranger is not None or not _plain(top) or top.startswith("."):
        raise Foreign(f"{top}/{stranger}" if stranger is not None else top, kind)
    return top, kind, found


def _bytes(count: int) -> str:
    for unit, scale in (("GiB", 1024 ** 3), ("MiB", 1024 * 1024), ("KiB", 1024)):
        if count >= scale:
            return f"{count / scale:.1f} {unit}"
    return f"{count} B"


def unsafe_folder(folder: Path | str) -> str | None:
    """Why an import may not write into ``folder``, or None: it lies in a version control's folder, or is one
    (``controls``: any segment of its absolute path), or its name with what its parent holds would make that parent a
    repository (``BARE``). Its files are written into it, and then a later command there or above it would run what
    their settings name."""
    folder = Path(os.path.abspath(folder))
    named = next((part for part in folder.parts if controls(part)), None)
    if named is not None:
        return f"{folder} lies in a version control's folder ({named})"
    if name_key(folder.name) in BARE:
        try:
            beside = {name_key(name) for name in os.listdir(folder.parent)}
        except OSError:
            beside = set()
        if BARE <= beside | {name_key(folder.name)}:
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


def unpack(archive: zipfile.ZipFile, entries: list[tuple[str, zipfile.ZipInfo]], folder: Path,
           check: Callable[[Path], None] | None = None) -> list[tuple[str, int]]:
    """``entries`` (``zip_entries``) of ``archive`` written into ``folder`` -- one not there yet, or an empty one --
    through a folder made beside it, moved into place once every file is written whole: each checked against its
    CRC-32 as ``zipfile`` reads it, ``IMPORT_BYTES`` at most in all, never over another (two paths this system takes for
    one). Whatever fails leaves no file of this run's (``Damaged`` for the zip's fault, ``OSError`` for the disk's).
    ``check``, given the folder they are written into before they are moved into place, refuses them there by raising
    (``checked_source``). Each file written, by its path, with its size."""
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
        if check is not None:
            check(stage)
        _place(stage, folder)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return written


def recorded_source(folder: Path | str, document: str) -> dict[str, Any] | None:
    """What the build record of the model ``document`` (its ``.xbf``, by its path in ``folder``) names of its source,
    judged against ``folder`` by the text of each path alone (``previous.recipe``), no file of it read: ``script`` (its
    path in the folder), ``function``, ``run`` (the command that builds it again there), ``files``, each file the
    record names in the folder by its path there (``/`` separated) with the SHA-256 the record holds for it (None where
    it holds none), and ``outside``, each path it names that leaves the folder (an absolute path, a drive, a UNC host
    among them), as the record spells it. None for a document with no build record of a script, or whose script lies
    outside the folder."""
    from cad._engine import previous

    top = os.path.abspath(folder)
    xbf = Path(top, *document.split("/"))
    record = _build_record(xbf)
    recipe = previous.recipe(record, xbf.parent, top) if record is not None else None
    if recipe is None:
        return None

    def shown(path: str) -> str:
        return Path(os.path.relpath(path, top)).as_posix()

    return {"script": shown(recipe["script"]) if recipe["script"] is not None else None,
            "function": recipe["function"], "run": recipe["run"],
            "files": {shown(entry["path"]): entry["sha256"] for entry in recipe["files"]
                      if os.path.normcase(entry["path"]) != os.path.normcase(str(xbf))},
            "outside": [row["recorded"] for row in recipe["outside"]]}


def checked_source(folder: Path | str, top: str, document: str, kind: str,
                   source: list[str]) -> dict[str, Any] | None:
    """An import's source (``source``: the paths of its files in ``folder``, where the import has written them and
    nothing else yet) held to its document's build record (``recorded_source``): each must be a file the record names
    there, of the bytes the record holds for it (``Foreign`` for the first that is not: ``top``, the zip's folder, names
    it), so that what the import writes is what the record says made the document, and no other file (a module Python
    would run in place of one, a file of a name the record does not hold). What the record names that the share holds
    not is said (``differs``: ``missing``, a file in the folder the share does not hold; ``outside``, a path that leaves
    it, never read). The record (``recorded_source``) and ``differs``; None where the share holds no source and the
    document no record of a script."""
    from cad._engine import previous

    named = recorded_source(folder, document) if kind == "xbf" else None
    held = set(source)
    for path in source:
        if named is None or path not in named["files"]:
            raise Foreign(f"{top}/{path}", kind, why="which the build record of the document it is the source of does "
                          "not name: a share's source is what that record names, and no other file")
        if named["files"][path] is None or previous.bytes_digest(Path(folder, *path.split("/"))) != \
                named["files"][path]:
            raise Foreign(f"{top}/{path}", kind, why="whose bytes are not the ones the build record of the document "
                          "it is the source of holds for it")
    if named is None:
        return None
    return {**named, "differs": [*({"path": path, "why": "missing"} for path in named["files"] if path not in held),
                                 *({"path": path, "why": "outside"} for path in named["outside"])]}


def import_record(origin: str, ident: str, file: Path | str) -> dict[str, Any]:
    """What the library keeps of an import (``change``'s ``imported``): the share's view link, and the file it wrote
    that the share is of (its zip's document, absolute), whose entry the link is kept in, so the link names it here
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
    from cad._state.places import state_dir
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
                         "name": share_name(Path(path).stem if kind == "xbf" else os.path.basename(path)),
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
    from cad._engine.ids import is_id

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
    from cad._engine.ids import is_id
    from cad._state.places import cache_dir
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


def _clear(folder: Path) -> None:
    """What a share keeps in a file's folder (``STORED``) removed. Nothing else of the folder is touched: what the cache
    keeps of the file (its note, its picture, its kept checks) is not a share's."""
    with contextlib.suppress(OSError):
        (folder / STORED).unlink()


def _sweep(live: set[str], spared: str | None) -> None:
    """What a share keeps in each file's folder of the cache that no live record names (``live``: their files' ids)
    removed, but ``spared``'s: a share deleted, expired or never committed."""
    from cad._engine.ids import is_id
    from cad._state.places import cache_dir
    from cad_server.engine.library import DOCUMENTS

    try:
        entries = list(os.scandir(cache_dir() / DOCUMENTS))
    except OSError:
        return
    for entry in entries:
        if entry.name in live or entry.name == spared or not is_id(entry.name) \
                or not entry.is_dir(follow_symlinks=False):
            continue
        _clear(Path(entry.path))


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
    from cad._engine.ids import canonical, file_id

    path = canonical(row["path"])
    origin, ident, _none = parse_link(row["link"]) or ("", "", None)  # a view link: ``_imported`` holds it so

    def put(data: dict[str, Any]) -> None:
        for entry in data["files"].values():
            if isinstance(entry.get("imported"), str) and _of(entry["imported"], origin, ident):
                del entry["imported"]
        data["files"].setdefault(file_id(path), {"path": path, "created": time.time()})["imported"] = row["link"]

    return put


def change(request: dict[str, Any]) -> dict[str, Any]:
    """One change of what is kept, in this process: ``{"set": "on"|"off"}``, ``{"agree": true}``, ``{"record": <a
    share's record>, "stored": <its STORED>}`` (the record kept in its file's entry of the library, in place of any of
    the same share, or of the same file at the same service, and ``stored``, where given, written in the file's folder
    of the cache), ``{"forget": <share id>}`` (the share dropped from its entry, and what it kept in its file's folder
    removed, where no other live share is of that file) or ``{"imported": <an import's record>}``
    (``import_record``: its file's entry holds its link). A share past its expiry goes from its entry as the library is
    written, and what a share kept in every folder no live share's file names is removed (``_sweep``), under the
    library's lock. ``{"ok": true, "settings"}``, or ``{"failed"}`` in one line for a change it does not take.
    ``OSError`` where the state folder cannot be written."""
    from cad_server.engine.library import live as alive
    from cad_server.settings import update_section

    asked = [name for name in ("set", "agree", "record", "forget", "imported") if name in request]
    if len(asked) != 1 or ("stored" in request and asked != ["record"]):
        return {"failed": "a change of what sharing keeps is one of set, agree, record (with stored), forget or "
                          "imported"}
    if "set" in request:
        if request["set"] not in ("on", "off"):
            return {"failed": "sharing is set on or off"}
        update_section(SECTION, lambda kept: {**{k: v for k, v in kept.items() if k != "on"},
                                              **({} if request["set"] == "on" else {"on": False})})
    elif "agree" in request:
        if request["agree"] is not True:
            return {"failed": "an agreement is true"}
        update_section(SECTION, lambda kept: {**kept, "agreed": now()})
    elif "imported" in request:
        if not _imported(request["imported"]):
            return {"failed": "not an import's record"}
        _library().update(_import(request["imported"]))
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
            data = library.update(_keep_record(record) if record is not None else _forget(forget))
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
    from cad._engine import client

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
