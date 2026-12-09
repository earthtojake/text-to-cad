"""Publishing a file: its files -- the file itself and the assets its viewing reads -- and, of a model, its source,
committed to the account on the remote as the next version of one of its documents, for its owner to open and, where
it is shared, for anyone with its link (``cad push``: ``cad._cli.push``); and an own or a shared document's files
written into a folder (``cad clone``, ``cad._cli.clone``; the engine's **Sharing**). A model is pushed by its
``.xbf``.

What is here is the command's half of the remote's routes for a document, the API a computer's viewer serves too
(``/api/...``), the standard library alone (and the account's client, ``cad._account.client``, which is too). What
differs by a document's type it asks the type (``cad._documents``): the files a share of it holds
(``Type.closure``, ``Type.assets``) and whether it has a source (``Type.sourced``, ``Type.source``); which types the
remote keeps is the registry's table (``cad.registry.KEPT``):

- **its files** (``Sources``, ``file_sources``): the file itself -- a model's ``.xbf`` alone among them --; a robot
  description's mesh files (``file_sources``) and a KiCad board's or schematic's project
  (``kicad_sources``): its project file, its project's own libraries, a board's 3D model files and rules, a
  schematic's sheets, each at their paths under the files' root (``root_of``: its project, never the home folder; a file
  outside it is left out, and said). Only assets among them: a file of no kind the document's type lists
  (``Type.assets``) is left out, and said, and ``push`` refuses a file that would hold one (``asset``). Never an
  installed library (KiCad's are KiCad's), nor a version control's file (``controlled``). Each is judged as the file
  it would read, every segment of its path resolved (``_judged``): through a link only to a file inside the root that
  is an asset too, read once (``_open_regular``: never a pipe or a device), and sent as the bytes it was judged by or
  not at all (``File.read``). The remote keeps the six documents' kinds (``KINDS``, the registry's row); a robot description,
  a KiCad file and a GSL model stay on this computer;
- **its source** (``source_files``): of a model's ``.xbf``, exactly what made it -- each file its build record names
  (its script, its modules, the files its build read, its dependency files) inside the model's project
  (``source_root``: found from the ``.xbf`` and its script alone; never the home folder, a disk's root or a mount
  point) whose bytes, read once, are the ones the record holds for it --, at its path there, less what the project's
  own rules skip (``cad._share.ignored``: git's, read with no git, ``export-ignore``, another repository inside it),
  each judged as a file of the document is, through no link, of one name, by the names a source takes
  (``source_name``); a path the record names outside the project is judged by its text alone and never touched
  (``previous.recipe``), as by every reader of a record here (``recorded_source``, ``edited``). Of any other document
  none, as no other file names what made it. It is committed beside the files, as the document's ``source``, which
  no page fetches;
- **the routes** (``Account``, ``push``, ``written``): ``POST /api/uploads``, which answers a signed link for each
  file whose bytes the account lacks (by their SHA-256; what it holds goes nowhere), a ``PUT`` of each to its link,
  ``UPLOADS`` at a time, then the one commit, ``POST /api/documents``, of the document's name in the account, its
  kind, its files (its own first) and its source, each by name and SHA-256: the next version of the account's
  document of that name, or a new one; ``GET /api/documents/<id>``, a document's read, and
  ``GET /api/documents/<id>/file?name=``, which redirects to a link that reads one file's bytes;
  ``DELETE /api/documents/<id>``; ``GET /api/home``. Each as the signed-in account, a read and a file of a shared
  document as anyone too. With ``urllib``, in the calling process, so an agent app's sandbox sees the connection and
  its network rules apply; proxies as ``urllib`` takes them from the environment. A 429 waits for its
  ``Retry-After``; a commit's 409 that names missing bytes uploads them again, and one another commit won against
  commits again, each once. A connection that cannot be made, or an answer that is not the remote's (a proxy's
  refusal: no JSON ``error``), is ``Unreachable``; the remote's own refusal is ``Refused``, with its ``error`` and
  ``hint``;
- **a clone** (``link_of``, ``entries``, ``written``, ``checked_source``, ``origin_record``): a document's read taken
  as the list of its files, each written into a folder through one made beside it, as the bytes the read names
  (their size, their SHA-256) or not at all, refusing any name that would land outside it, and any that would make
  a later command there run what a version control's settings name (a ``.git``: ``controlled``, ``unsafe_folder``),
  and the whole document where any file is neither an asset of its kind nor a file a source takes (``asset``,
  ``source_name``, ``Foreign``: a hidden file, an agent's settings or instructions, a file Python or a loader runs
  unread (``EXECUTED``), a file Python runs at start-up); nothing of it is run; a model's source written only where
  it is what the build record its ``.xbf`` holds names, byte for byte, else the whole clone refused
  (``checked_source``); the document, which the library keeps with the link it came from;
- **a link as a document's name** (``document_link``): wherever cad takes a document, a link of the remote this
  computer uses or of cad.fun names the document there, with a ``#<selector>`` after it where a ref is taken; never
  a file of this computer's, which a path names. What works on it there, and what refuses it, is the commands'
  (``cad._cli.remote``);
- **what is kept** (``change``): the person's agreement to the first share and whether sharing is on (the settings'
  ``share`` section: ``{"agreed": <ISO time>, "on": false}``, on where ``on`` is absent); in the library
  (``cad._state.library``), a pushed file's entry's ``remote``, by each remote's origin: the document there, its id
  (which its link is made of), its name in the account (which the next push commits to) and the version this
  computer pushed last (``remote_record``), dropped once that document is deleted there (``forget``: the next push
  of the file then makes a new document, by the file's own name); and a cloned file's entry's ``origin``, the link
  it came from and, where the account owns it, the document's id and name there (``origin_record``). A
  command asks the running viewer service to write the library (``{"op": "share"}``: ``answer``), which writes it as
  it writes every change of it, and writes it itself where none answers. Nothing else of a push is kept: the account
  says which bytes it holds, each time.

The account's token leaves this process only as a request's ``Authorization``, to the origin it belongs to
(``cad._account.client.credential``: ``CAD_TOKEN`` the configured remote's alone, a sign-in the origin it was made
with), over https or to this computer itself, never along a redirect to another origin: every request that carries it,
a file's too (``_fetched``), is made by that module's one opener (``client.opened``). A signed link carries none: it
is the credential for the bytes it names, for the minutes it lasts.
"""

from __future__ import annotations

import contextlib
import hashlib
import itertools
import json
import os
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
from typing import Any, BinaryIO

from cad._service.wire import POST_GUARD_HEADER
from cad.registry import DOCUMENT_TYPES, KEPT

SECTION = "share"
# Why a file of a document was left out of its files (``Sources.left_out``), in a line's words: what ``cad push``
# says of each.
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
                 "changed": "left out, changed since the build that made the model (not the bytes its build record "
                            "holds; build it again to push them)",
                 "unrecorded": "left out, of no bytes its build record holds",
                 "executed": "left out, what Python, a loader or Windows runs without reading it as text "
                             "(compiled code, an extension module Python imports ahead of a .py of its name, a "
                             "library, a path file, a program or script Windows runs from the folder), which no "
                             "source holds",
                 "collides": "left out, one file with another of the share where a system compares names without "
                             "their case (as an import does)"}
# The names no share's source holds, whatever selects them (as each system compares a name: ``name_key``), so that a
# folder an import writes holds nothing another program acts on there unasked, before the person has read the code and
# chosen to run it. Any command the person runs there -- the printed ``cad build``, a test runner, an install from its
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
# program or a script it launches (``.exe``, ``.com``, ``.bat``, ``.cmd``, ``.ps1``), so that ``cad build``, ``uv`` or
# ``python`` typed in the folder a clone wrote run the tool meant, never one of the share's. Compared on a name's
# ``name_key``.
EXECUTED = (".pyc", ".pyo", ".so", ".pyd", ".fwork", ".dll", ".dylib", ".pth", ".exe", ".com", ".bat", ".cmd", ".ps1")
# What no path a share holds has, by explicit ranges of code points, so that ``cad push``, ``cad clone``, the service
# and the page judge alike whatever Unicode tables each carries: C0 and C1 controls and DEL; every space but the ASCII
# one; the invisible and format characters (a soft hyphen, joiners, bidirectional controls, variation selectors,
# tags, a byte order mark); surrogates and the two noncharacters at the end of a plane.
_UNPRINTABLE = ((0x00, 0x1F), (0x7F, 0xA0), (0xAD, 0xAD), (0x34F, 0x34F), (0x61C, 0x61C), (0x115F, 0x1160),
                (0x1680, 0x1680), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x2000, 0x200F), (0x2028, 0x202F),
                (0x205F, 0x206F), (0x3000, 0x3000), (0x3164, 0x3164), (0xD800, 0xDFFF), (0xFE00, 0xFE0F),
                (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFFB), (0xFFFE, 0xFFFF), (0x1BCA0, 0x1BCA3),
                (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF))
# What a share of each kind of document holds among its files, and nothing else (law 15), is its type's to say
# (``cad._documents``: ``Type.assets``): the file itself and the assets its own viewing reads -- a robot's meshes, an
# SRDF's URDF, a KiCad project's design files -- each by its suffix, or by its whole name where KiCad gives it none.
# Never code: a file of any other kind is left out of a share, and said, whatever names it (a model's build closure,
# a project's folder, a reference in a file), and ``send`` refuses a share that would hold one (``asset``).
# How many files are uploaded at a time, and how many a clone reads at a time.
UPLOADS = 4
# The most files a document holds, its source with them, and how many one ``POST /api/uploads`` asks after (the
# remote's ceilings), and the longest path of one, in bytes of UTF-8.
MOST_FILES = 1000
ASKED = 1000
PATH_BYTES = 1024
# The most bytes a document's files are, its source with them, and so the most a clone writes (the remote's
# ceiling).
IMPORT_BYTES = 4 * 1024 * 1024 * 1024
# The header a request that changes anything carries, as the API asks of one (``wire.POST_GUARD_HEADER``): a page of
# another site cannot set it.
GUARD = POST_GUARD_HEADER
# The names Windows gives its devices, which no file there takes (``con.py`` neither): the consoles' too, and the ports
# numbered by a superscript digit, which it reads as that digit.
_DEVICES = frozenset({"con", "prn", "aux", "nul", "conin$", "conout$",
                      *(f"{port}{n}" for port in ("com", "lpt") for n in (*"0123456789", "\u00b9", "\u00b2", "\u00b3"))})
# The folders of a version control, whose settings name commands that an ordinary command run in the folder they
# are in, or below it, runs: git's (``core.fsmonitor``, which ``git status`` runs; a hook, an alias, a pager,
# ``core.sshCommand``), Mercurial's hooks, and the like of Subversion, Bazaar, Darcs, Jujutsu, Pijul and Fossil (a
# checkout's database). Agents, shell prompts and editors run such commands unasked, so no share holds a file in one:
# ``cad push`` leaves it out, saying so, the service refuses a version that names one, and ``cad clone`` writes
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
# A 429's waits for one request: each its ``Retry-After`` (``WAIT`` where it names none), of ``LONGEST_WAIT`` at most.
WAITS = 10
WAIT = 5.0
LONGEST_WAIT = 120.0
# How long one request may go without an answer, or an answer without its next bytes.
TIMEOUT_SECONDS = 120.0
# The most of a refusal read: every one of the API's is a small JSON object, the longest a 409's missing bytes.
ANSWER_BYTES = 1024 * 1024

# The kinds of document the remote keeps, by their types' ids, each with the suffixes of its files there: the
# registry's row for the hosted service (``cad.registry.KEPT``), read. A robot description, a KiCad file and a GSL
# model stay on this computer (a GSL model's field and mesh are made by omega-core, which the remote does not run:
# ``docs/design/hosted.md``, Not built yet).
KINDS = {kept: DOCUMENT_TYPES[kept].extensions for kept in KEPT["hosted"]}
_HEX = re.compile(r"[0-9a-f]{64}")


class Unsharable(ValueError):
    """A bundle a share cannot hold as the protocol says: its words."""


class Unreachable(ConnectionError):
    """No answer of the service's: the connection could not be made, or something else answered for it."""


class Cut(Unreachable):
    """An answer of the service's that stopped part way: its status and headers came, then the connection was closed,
    reset or went silent before its body was whole."""


class Refused(Exception):
    """The service's own refusal of ``what`` (``the commit``, ``the delete``): its status, ``error`` and ``hint``, the
    ``code`` a 409 names its reason by (``missing``, ``conflict``) and the bytes a commit found missing
    (``missing``, by their SHA-256)."""

    def __init__(self, status: int, error: str, hint: str = "", *, what: str = "the request",
                 missing: tuple[str, ...] = (), code: str = "") -> None:
        super().__init__(f"{error} ({hint})" if hint else error)
        self.status, self.error, self.hint, self.what, self.missing = status, error, hint, what, missing
        self.code = code


class Damaged(ValueError):
    """A document's read, or a file of it, that is not what a push sends (``entries``, ``written``): its words."""


class Unsafe(Damaged):
    """A document's files, or the folder a clone would write them into, that would make a later command there run what
    a version control's settings name (``controlled``, ``unsafe_folder``): the path, in its words."""


class Foreign(Damaged):
    """A document's read that lists a file no document of its kind holds (``entries``: ``asset``, ``source_name``), or
    whose document is of no kind this release clones: the first such file (``entry``, by its name, None where its
    document is of no kind) and the kind (``kind``, None for none). No push sends one: nothing of it is written."""

    def __init__(self, entry: str | None, kind: str | None, paths: list[str] = (), why: str = "") -> None:
        if entry is not None and kind is not None and why:
            words = f"it holds {entry}, {why}"
        elif entry is not None and kind is not None:
            words = f"it holds {entry}, which is no file of {noun(kind)}"
        else:
            named = ", ".join(list(paths)[:5]) + (", ..." if len(paths) > 5 else "")
            words = f"its document ({named or 'none named'}) is of no kind this release of cad clones"
        super().__init__(words)
        self.entry, self.kind = entry, kind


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
            raise Unsharable(f"{self.path} changed while it was pushed: push it again") from None
        if len(data) != self.size or hashlib.sha256(data).hexdigest() != self.sha256:
            raise Unsharable(f"{self.path} changed while it was pushed: push it again")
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
    """Whether ``path`` is one a shared document's version takes: relative, ``/`` separated, with no empty, ``.`` or ``..``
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
    ``cad push``, ``cad clone``, the service and the page: each segment's ``name_key`` in Unicode's lowercase mapping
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


def _type(kind: object) -> Any | None:
    """The implementation of the document type ``kind`` names (``cad._documents.of``), or None for what names none."""
    from cad._documents import of

    try:
        return of(kind)  # type: ignore[arg-type]
    except ValueError:
        return None


def noun(kind: object) -> str:
    """A document of ``kind`` (its type's id) in a line's words, as its type's entry says it (``a KiCad board``);
    ``a document`` for what names no type."""
    found = _type(kind)
    return found.entry.noun if found is not None else "a document"


def sourced(kind: object) -> bool:
    """Whether a document of ``kind`` (its type's id) has a source (``Type.sourced``): a model alone names what made
    it."""
    found = _type(kind)
    return found is not None and found.sourced()


def asset(kind: str, path: str) -> bool:
    """Whether a share of a document of ``kind`` (its type's id) holds the file at ``path`` (its path in the share,
    ``/`` separated) among its files, as its type judges it (``Type.asset``): its suffix, or its whole name, is one
    the type lists, in any case, and no segment of its path is hidden or names a stream. Nothing else is, code
    above all, and nothing of what names no type."""
    found = _type(kind)
    return found is not None and found.asset(path)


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
    """``path``'s path under ``root``, as a shared document's version names it (``/`` separated), where a share takes it. Both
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
            raise Unsharable(f"{each} changed while it was pushed: push it again")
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
    """A share's files of the file at ``path`` (``kind``: its type's id), as its type gathers them
    (``Type.closure``): the file itself, at its own name (``own_sources``); a robot description's
    (``robot_sources``); a KiCad board's or schematic's project's (``kicad_sources``). ``Unsharable`` for a kind that
    names no type."""
    found = _type(kind)
    if found is None:
        raise Unsharable(f"{os.path.basename(path)} is a file of no document type")
    return found.closure(path, home=home, projects=projects)


def own_sources(path: str, kind: str) -> Sources:
    """A share's files of a document that is its own file alone (``kind``: its type's id): the file at ``path``, at
    its own name -- a model's ``.xbf`` alone, whatever its build closure names --, its path under the file's
    folder."""
    real = os.path.realpath(path)
    return _gathered(real, kind, [real], os.path.dirname(real))


def robot_sources(path: str, kind: str, *, home: str | None = None, projects: list[str] | None = None) -> Sources:
    """A share's files of the robot description at ``path`` (``kind``: ``urdf`` or ``srdf``), at their paths under its
    project (``root_of``, as a KiCad project's: the nearest folder over the description that is a project the viewer
    has, ``projects``, or a checkout's root, else the deepest that holds them, never the home folder or one over it,
    nor a disk's root): the description, an SRDF's URDF beside it, and their mesh files (``_described``), a ROS
    package's laid out as it is (``urdf/``, ``meshes/``). One outside the root is left out, as is one gone from the
    disk, or of a kind no share of it holds, each said (``left_out``)."""
    real = os.path.realpath(path)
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
            raise Unsharable(f"{each} changed while it was pushed: push it again")
        sha256, size = _digested(handle)
        return sha256, size, opened.st_nlink


def _skipped(rules: Any, each: str) -> str | None:
    """Why the project's own rules skip ``each`` (``ignored.Rules.skipped``), or None; ``!`` and the words where a file
    of git's that decides it cannot be read (``ignored.Unreadable``): nothing is told of it then."""
    from cad._share.ignored import Unreadable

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
    is judged in, or where a file of git's that decides what the project skips cannot be read: none of it goes then.
    The type's to gather (``Type.source``): a model's is ``model_source``."""
    found = _type(sources.kind)
    return (sources, None) if found is None else found.source(sources, home=home, projects=projects)


def model_source(sources: Sources, *, home: str | None = None,
                 projects: list[str] | None = None) -> tuple[Sources, Sources | None]:
    """The source of the model whose files are ``sources``, its ``.xbf`` (``sources.file``), and those files again
    under the source's root: what ``source_files`` says of a model."""
    from cad._engine import previous
    from cad._share.ignored import Rules, Unreadable

    if not sources.file:
        return sources, None
    xbf = sources.file
    record = _build_record(xbf)
    told = record.get("source") if record is not None and isinstance(record.get("source"), dict) else {}
    if record is None or told.get("kind") != "script":
        return sources, None
    if record.get("schema") != previous.SCHEMA:
        return sources, Sources(kind="source", withheld="its build record is of an earlier release of cad, which "
                                "holds no bytes to check its files by: build the model again to push its source")
    root, named_script, script_why = _source_root(xbf, record, home=home, projects=projects)
    recipe = previous.recipe(record, Path(xbf).parent, root) if root is not None else None
    if root is None or recipe is None:
        return sources, Sources(kind="source", withheld="its build record names no script")
    script = os.path.normpath(recipe["script"]) if recipe["script"] is not None else None
    files = _gathered(xbf, sources.kind, [xbf], root)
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


# --- the account's documents ------------------------------------------------------------------------------------


def _host(service: str) -> str:
    from urllib.parse import urlsplit

    return urlsplit(service).netloc or service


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


def _refused(status: int, found: dict[str, Any] | None, what: str) -> Refused:
    found = found or {}
    error = found["error"] if isinstance(found.get("error"), str) else f"HTTP {status}"
    hint = found["hint"] if isinstance(found.get("hint"), str) else ""
    missing = found.get("missing")
    named = tuple(name for name in missing if isinstance(name, str) and _HEX.fullmatch(name)) \
        if isinstance(missing, list) else ()
    return Refused(status, error, hint, what=what, missing=named,
                   code=found["code"] if isinstance(found.get("code"), str) else "")


def _stored(status: int, raw: bytes) -> Refused:
    """The refusal of the store an upload's link names (S3 answers XML, its ``Code`` and ``Message``)."""
    text = raw.decode("utf-8", "replace")
    code = re.search(r"<Code>([^<]{1,200})</Code>", text)
    said = re.search(r"<Message>([^<]{1,500})</Message>", text)
    return Refused(status, f"the remote's store refused the bytes (HTTP {status}"
                   + (f", {code.group(1)}" if code else "") + ")", said.group(1) if said else "", what="a file's bytes")


class Account:
    """The remote's routes a push, a clone, a list and a delete speak, the API a computer's viewer serves too
    (``/api/...``), each a request from this process: as the signed-in account (``cad._account.client.request``: its
    credential, refreshed where it must be), or, where ``anyone`` says so, with no credential at all, as anyone with a
    shared document's link asks. A 429 is waited out (``waiting`` told the seconds first). A change carries the
    header the API asks of one (``GUARD``). ``Refused`` for the remote's own refusal, ``Unreachable`` where it does not
    answer."""

    def __init__(self, origin: str, waiting: Callable[[float], None] | None = None, *, anyone: bool = False) -> None:
        self.origin = origin
        self.waiting = waiting
        self.anyone = anyone

    def _sleep(self, seconds: float) -> None:
        if self.waiting is not None:
            self.waiting(seconds)
        time.sleep(seconds)

    def ask(self, method: str, path: str, what: str, *, body: Any = None) -> tuple[int, dict[str, Any]]:
        """One request of the API (``path`` after ``/api``): its status and its JSON."""
        from cad._account import client

        headers = {GUARD: "1"} if method not in ("GET", "HEAD") else None
        try:
            if self.anyone:
                answer = client.call(self.origin, method, f"/api{path}", body=body, headers=headers,
                                     sleep=self._sleep)
            else:
                answer = client.request(method, path, origin=self.origin, body=body, headers=headers,
                                        sleep=self._sleep, under="/api")
        except client.Unreachable as error:
            raise Unreachable(str(error)) from None
        if answer.status >= 400:
            raise _refused(answer.status, answer.body, what)
        return answer.status, answer.body or {}

    def token(self) -> str | None:
        """The bearer a file's request carries: the account's, or none for anyone's."""
        from cad._account import client

        return None if self.anyone else client.credential(self.origin).token

    # -- a push's ------------------------------------------------------------------------------------------------

    def uploads(self, files: list[File]) -> tuple[dict[str, dict[str, Any]], set[str]]:
        """``POST /api/uploads``, ``ASKED`` files at a time: for each of ``files`` whose bytes the account lacks, the
        link that takes them (by their SHA-256: ``{"url", "method", "headers"}``), and the digests of those it
        holds."""
        links: dict[str, dict[str, Any]] = {}
        held: set[str] = set()
        for start in range(0, len(files), ASKED):
            _status, said = self.ask("POST", "/uploads", "the files' upload", body={"files": [
                {"sha256": file.sha256, "size": file.size, "name": file.path} for file in files[start:start + ASKED]]})
            for each in said.get("uploads") or ():
                if isinstance(each, dict) and isinstance(each.get("sha256"), str) and isinstance(each.get("url"), str) \
                        and each.get("method") == "PUT" and isinstance(each.get("headers"), dict):
                    links[each["sha256"]] = each
            held.update(sha256 for sha256 in said.get("held") or () if isinstance(sha256, str))
        return links, held

    def put(self, link: dict[str, Any], data: bytes) -> bool:
        """One file's bytes sent to its link (``uploads``), with the headers the link was signed with, exactly, and no
        credential of the account's: the link is the credential, and it names another origin. Whether they went:
        False where the account holds them since (``412``). ``Refused`` with the store's status for anything else (a
        ``403``: the link's time is out)."""
        import http.client
        import urllib.error
        import urllib.request

        from cad._account import client

        request = urllib.request.Request(link["url"], data=data, method="PUT",
                                         headers={str(name): str(value) for name, value in link["headers"].items()})
        host = _host(link["url"])
        try:
            with client.opened(request, TIMEOUT_SECONDS) as answer:
                answer.read(ANSWER_BYTES)
                return True
        except urllib.error.HTTPError as refusal:
            if refusal.code == 412:
                return False
            raise _stored(refusal.code, refusal.read(ANSWER_BYTES)) from None
        except TimeoutError:
            raise Unreachable(f"{host} did not answer within {TIMEOUT_SECONDS:.0f} seconds") from None
        except urllib.error.URLError as error:
            raise Unreachable(f"{host} could not be reached ({error.reason})") from None
        except (OSError, http.client.HTTPException) as error:
            raise Unreachable(f"{host} could not be reached ({type(error).__name__}: {error})") from None

    def commit(self, body: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """``POST /api/documents``: the next version of the account's document of ``body``'s name, or a new one: its
        read as its owner reads it, and whether the document is new (201)."""
        status, read = self.ask("POST", "/documents", "the commit", body=body)
        from cad._engine.ids import is_id

        if not is_id(read.get("id")) or not isinstance(read.get("version"), str):
            raise Refused(status, "the remote answered no document", what="the commit")
        return read, status == 201

    # -- a clone's, a list's and a delete's ----------------------------------------------------------------------

    def read(self, ident: str) -> dict[str, Any]:
        """``GET /api/documents/<id>``: the document's read (its ``files``, its ``source``; to its owner its
        ``location``, whether it is ``shared`` and its ``link`` too)."""
        _status, read = self.ask("GET", f"/documents/{ident}", "the document")
        return read

    def file(self, ident: str, name: str) -> str:
        """Where ``GET /api/documents/<id>/file?name=`` is asked: it answers a redirect to the file's bytes."""
        from urllib.parse import quote

        return f"{self.origin}/api/documents/{ident}/file?name={quote(name, safe='')}"

    def delete(self, ident: str) -> dict[str, Any]:
        """``DELETE /api/documents/<id>``: the account's document gone, its name and its link with it."""
        _status, said = self.ask("DELETE", f"/documents/{ident}", "the delete")
        return said

    def home(self, place: str, words: str = "") -> dict[str, Any]:
        """``GET /api/home?place=&q=``: the home's read of a place of the account's."""
        from urllib.parse import urlencode

        _status, said = self.ask("GET", "/home?" + urlencode({"place": place, **({"q": words} if words else {})}),
                                 "the home")
        return said


@dataclass(frozen=True)
class Pushed:
    """A document committed (``push``): its read as the remote answers its owner (``id``, ``version``, ``location``,
    ``shared``), whether this push made it (``made``), and what travelled this time (``files`` and ``bytes``: those
    the account lacked)."""

    read: dict[str, Any]
    made: bool
    travelled: dict[str, int]


def forbidden(sources: Sources, source: Sources | None = None) -> str | None:
    """The first of a document's files that no commit holds, or None: one that is no asset of its document's kind
    (``asset``) -- code, above all: whatever gathered the files, none of it goes among them --, one of its source
    whose name no source takes (``source_name``), and a path of both."""
    held = source.files if source is not None else ()
    paths = {file.path for file in sources.files}
    if held and not sourced(sources.kind):  # only a model has a source: no other document names what made it
        return held[0].path
    return next((file.path for file in sources.files if not asset(sources.kind, file.path)),
                next((file.path for file in held if not source_name(file.path) or file.path in paths), None))


def _sent(account: Account, todo: list[File]) -> tuple[int, int]:
    """``todo``'s files, each of other bytes, uploaded where the account lacks them (``Account.uploads``, then each
    by its link, ``UPLOADS`` at a time; a link whose time ran out before its turn is asked for again, once): how many
    files went, and their bytes. The first failure stops the rest, and is raised."""
    from concurrent.futures import ThreadPoolExecutor

    links, _held = account.uploads(todo)
    lacking = [file for file in todo if file.sha256 in links]

    def put(file: File) -> int:
        data = file.read()
        try:
            went = account.put(links[file.sha256], data)
        except Refused as refusal:
            if refusal.status != 403:
                raise
            again, _ = account.uploads([file])  # its link's time was out: a new one, or held since
            went = account.put(again[file.sha256], data) if file.sha256 in again else False
        return file.size if went else -1

    with ThreadPoolExecutor(max_workers=UPLOADS, thread_name_prefix="cad-push") as pool:
        sizes = [size for size in pool.map(put, lacking) if size >= 0]
    return len(sizes), sum(sizes)


def push(account: Account, name: str, sources: Sources, source: Sources | None = None, *,
         shared: bool | None = None) -> Pushed:
    """The document of ``sources`` (its files) and of ``source`` (the source that made it, ``source_files``; none
    where None) committed to the account as its document named ``name``: each file whose bytes the account lacks
    uploaded first, by a link the remote signs for it (``POST /api/uploads``; two files of the same bytes go once),
    then one commit (``POST /api/documents``) of its kind, its files -- its own first, as its page reads it first,
    then the others by their paths -- and its source by their paths, each by the SHA-256 and size of its bytes;
    ``shared`` True makes it readable by anyone with its link, None leaves that as the account has it. A commit that
    finds bytes missing (``409``, ``code`` ``missing``) uploads them again, and one another commit of the document
    won against (``code`` ``conflict``) commits again, each once. ``Refused`` for any other refusal, ``Unreachable``
    where the remote does not answer, ``Unsharable`` for a file no commit holds (``forbidden``), for more files or
    bytes than a document holds, before anything is sent, and for a file changed meanwhile."""
    refused = forbidden(sources, source)
    if refused is not None:
        raise Unsharable(f"it would hold {refused}, which is no asset of a {sources.kind or 'document'} and no file a "
                         "source takes: a document holds its own file and assets, and its source apart")
    if not sources.shared or sources.kind not in KINDS:
        raise Unsharable("the document has no file the remote keeps")
    found = sorted(sources.files, key=lambda file: (file.path != sources.shared, file.path))
    made = list(source.files) if source is not None else []
    if len(found) + len(made) > MOST_FILES:
        raise Unsharable(f"its files are {len(found) + len(made)}, more than the {MOST_FILES} a document holds")
    if sum(file.size for file in [*found, *made]) > IMPORT_BYTES:
        raise Unsharable(f"its files are more than the {IMPORT_BYTES // 1024 ** 3} GiB a document holds")
    unique: dict[str, File] = {}
    for file in [*found, *made]:
        unique.setdefault(file.sha256, file)
    files, size = _sent(account, list(unique.values()))

    def listed(held: list[File]) -> list[dict[str, Any]]:
        return [{"name": file.path, "sha256": file.sha256, "size": file.size} for file in held]

    body = {"name": name, "kind": sources.kind, "files": listed(found), **({"source": listed(made)} if made else {}),
            **({"shared": True} if shared else {})}
    again = lost = False
    while True:
        try:
            read, new = account.commit(body)
            break
        except Refused as refusal:
            if refusal.status != 409:
                raise
            gone = [unique[sha256] for sha256 in refusal.missing if sha256 in unique]
            if refusal.code == "missing" and gone and not lost:
                lost = True
                more, sent = _sent(account, gone)
                files, size = files + more, size + sent
            elif refusal.code == "conflict" and not again:
                again = True  # another commit of this document won while this one was made: once more, over it
            else:
                raise
    return Pushed(read, new, {"files": files, "bytes": size})


# --- the links ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Link:
    """A document's link, read (``link_of``): the ``origin`` of the remote that holds it and its ``id`` there. A
    shared document's link is its own: sharing is a flag on the document, and no other link names it."""

    origin: str
    id: str

    @property
    def view(self) -> str:
        return f"{self.origin}/p/{self.id}"


def link_of(text: str) -> Link | None:
    """``text`` as a document's link (``<origin>/p/<id>``, its id a document's: ``ids.is_id``), whatever its
    fragment; None for anything else."""
    from urllib.parse import urlsplit

    from cad._engine.ids import is_id

    try:
        parts = urlsplit(text.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query:
        return None
    path = parts.path.strip("/")
    if not path.startswith("p/"):
        return None
    ident = path[len("p/"):]
    return Link(f"{parts.scheme}://{parts.netloc}", ident) if is_id(ident) else None


# --- a clone ------------------------------------------------------------------------------------------------------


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


@dataclass(frozen=True)
class Entry:
    """One file a document's read lists (``entries``): its path among the document's files, its size and the SHA-256
    of its bytes (its ``version``), and whether it is of its source."""

    path: str
    size: int
    sha256: str
    source: bool = False


def entries(read: Any) -> tuple[str, str, list[Entry]]:
    """A document's read (``GET /api/documents/<id>``) as a clone takes it: the kind of the document (its own file's,
    the first of its ``files``), that file's path among them, and every file it lists -- its files, then its source
    -- each by its path (``/`` separated), its size and the SHA-256 of its bytes. Whoever answered the read, nothing
    of it is written unless it is what a push sends. ``Damaged`` for a read that is none: no file, an entry that is no
    ``{"name", "size", "version"}``, a path that is absolute, names a drive or holds a segment no folder here takes
    (``_plain``: a control character among them), a path twice, as this system or another compares names
    (``collision_key``: case, compatibility form, Windows' trailing dots and spaces), a file where another's folder
    is, more files than a document's, or files it says are more than ``IMPORT_BYTES``. ``Unsafe`` for a file that
    would make a later command in the folder written, or below it, run what a version control's settings name
    (``controlled``): one of a ``.git``, a repository's bare form. ``Foreign`` for a document of no kind this release
    clones, and for the first file that is no asset of its kind (``asset``), or, of its source, no file a source
    takes (``source_name``: a hidden file or folder, an agent's settings or instructions, a file Python or a loader
    runs unread (``EXECUTED``), a file Python runs at start-up) or of a document that is no model: no push sends
    one. That a source is what its document's build record names is judged once it is written aside
    (``checked_source``)."""
    if not isinstance(read, dict) or not isinstance(read.get("files"), list) or not read["files"] \
            or not isinstance(read.get("source") or [], list):
        raise Damaged("the remote's answer lists no files of a document")
    found: list[Entry] = []
    for listed, source in ((read["files"], False), (read.get("source") or [], True)):
        for each in listed:
            name, size, version = (each.get(key) for key in ("name", "size", "version")) \
                if isinstance(each, dict) else (None, None, None)
            if not isinstance(name, str) or type(size) is not int or size < 0 or not isinstance(version, str) \
                    or _HEX.fullmatch(version) is None:
                raise Damaged("a file its read lists is not a name, a size and the SHA-256 of its bytes")
            segments = name.split("/")
            if any(controls(segment) for segment in segments):
                raise Unsafe(f"it holds {name}, of a version control's folder")
            if not all(_plain(segment) for segment in segments):
                raise Damaged(f"{name!r} is no path inside its folder")
            found.append(Entry(name, size, version, source))
    if len(found) > MOST_FILES:
        raise Damaged(f"it lists {len(found)} files, more than a document's")
    paths = [entry.path for entry in found]
    unsafe = controlled(paths)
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
    declared = sum(entry.size for entry in found)
    if declared > IMPORT_BYTES:
        raise Damaged(f"it says its files are {_bytes(declared)}, more than the {IMPORT_BYTES // 1024 ** 3} GiB a "
                      "clone writes")
    from cad.registry import type_of

    document = found[0].path
    kind = getattr(type_of(document), "id", None)
    if kind is None:
        raise Foreign(None, None, [document])
    # Only a model has a source: no other document names what made it.
    stranger = next((entry.path for entry in found
                     if not (sourced(kind) and source_name(entry.path) if entry.source
                             else asset(kind, entry.path))),
                    None)
    if stranger is not None:
        raise Foreign(stranger, kind)
    return kind, document, found


def _bytes(count: int) -> str:
    for unit, scale in (("GiB", 1024 ** 3), ("MiB", 1024 * 1024), ("KiB", 1024)):
        if count >= scale:
            return f"{count / scale:.1f} {unit}"
    return f"{count} B"


def unsafe_folder(folder: Path | str) -> str | None:
    """Why a clone may not write into ``folder``, or None: it lies in a version control's folder, or is one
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


def _fetched(address: str, target: Path, entry: Entry, token: str | None,
             waiting: Callable[[float], None] | None) -> None:
    """One file of a document (``entry``) read from ``address`` (``Account.file``) into ``target``, a new file: the
    remote answers a redirect to a link that reads its bytes for a few minutes, at another origin, which is followed
    without the request's ``Authorization`` (``cad._account.client.opened``: the link is the credential there, and the
    account's ``token`` never leaves the origin it belongs to). Only the bytes its read names are kept: of its size,
    and of its SHA-256, else ``Damaged``. A 429 is waited out for its ``Retry-After`` (``waiting`` told the seconds
    first), ``WAITS`` times at most; ``Refused`` for the remote's refusal, or the link's; ``Unreachable`` where
    neither answers, ``Cut`` for an answer that stopped part way."""
    import http.client
    import urllib.error
    import urllib.request

    from cad._account import client

    host = _host(address)
    headers = {"User-Agent": "cad", **({"Authorization": f"Bearer {token}"} if token else {})}
    for attempt in range(WAITS + 1):
        request = urllib.request.Request(address, method="GET", headers=headers)
        try:
            try:
                with client.opened(request, TIMEOUT_SECONDS) as answer, open(target, "xb") as out:
                    digest, size = hashlib.sha256(), 0
                    try:
                        while chunk := answer.read(1 << 20):
                            size += len(chunk)
                            if size > entry.size:
                                raise Damaged(f"{entry.path} is more than the {entry.size} bytes its read says")
                            digest.update(chunk)
                            out.write(chunk)
                    except (http.client.HTTPException, ConnectionError, TimeoutError) as error:
                        detail = (f"{error.expected} bytes short" if isinstance(error, http.client.IncompleteRead)
                                  and error.expected else f"{type(error).__name__}{': ' + str(error) if str(error) else ''}")
                        raise Cut(f"{host} began to answer, then stopped ({detail})") from None
                if size != entry.size:
                    if getattr(answer, "length", None):
                        raise Cut(f"{host} began to answer, then stopped ({entry.size - size} bytes short)")
                    raise Damaged(f"{entry.path} is {size} bytes; its read says {entry.size}")
                if digest.hexdigest() != entry.sha256:
                    raise Damaged(f"{entry.path} did not arrive as the bytes its read names")
                return
            except urllib.error.HTTPError as refusal:
                raw = refusal.read(ANSWER_BYTES)
                try:
                    found = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    found = None
                if not isinstance(found, dict) or not isinstance(found.get("error"), str):
                    if not client.same_origin(address, refusal.geturl() or address):
                        raise _stored(refusal.code, raw) from None  # the link's own refusal (its time ran out)
                    raise Unreachable(f"something other than the remote answered for {host} "
                                      f"(HTTP {refusal.code})") from None
                seconds = _seconds(refusal.headers.get("Retry-After") if refusal.headers is not None else None)
                if refusal.code != 429 or attempt == WAITS or seconds > LONGEST_WAIT:
                    raise _refused(refusal.code, found, "a file of the document") from None
        except (Unreachable, Damaged, Refused):
            raise
        except FileExistsError:
            raise Damaged(f"two of its files are one file on this computer: {entry.path}") from None
        except TimeoutError:
            raise Unreachable(f"{host} did not answer within {TIMEOUT_SECONDS:.0f} seconds") from None
        except urllib.error.URLError as error:
            raise Unreachable(f"{host} could not be reached ({error.reason})") from None
        except http.client.HTTPException as error:
            raise Unreachable(f"{host} could not be reached ({type(error).__name__}: {error})") from None
        if waiting is not None:
            waiting(seconds)
        time.sleep(seconds)


def written(account: Account, ident: str, found: list[Entry], folder: Path,
            check: Callable[[Path], None] | None = None) -> list[tuple[str, int]]:
    """``found`` (``entries``) of the account's or a shared document ``ident`` written into ``folder`` -- one not
    there yet, or an empty one -- through a folder made beside it, moved into place once every file is written whole:
    each read by the document's file route (``_fetched``), ``UPLOADS`` at a time, and kept only as the bytes its read
    names, never over another (two paths this system takes for one). Whatever fails leaves no file of this run's
    (``Damaged`` for the remote's fault, ``OSError`` for the disk's). ``check``, given the folder they are written
    into before they are moved into place, refuses them there by raising (``checked_source``). Each file written, by
    its path, with its size."""
    from concurrent.futures import ThreadPoolExecutor

    folder = Path(os.path.abspath(folder))
    folder.parent.mkdir(parents=True, exist_ok=True)
    # Made as any folder is (``mkdtemp``'s would be this user's alone), and named so no two clones share one.
    stage = folder.parent / f".cad-clone-{secrets.token_hex(8)}"
    stage.mkdir()
    try:
        token = account.token()
        targets = []
        for entry in found:
            target = stage.joinpath(*entry.path.split("/"))
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
            except (FileExistsError, NotADirectoryError):
                raise Damaged(f"two of its files are one file on this computer: {entry.path}") from None
            targets.append((entry, target))

        def fetch(row: tuple[Entry, Path]) -> None:
            entry, target = row
            try:
                _fetched(account.file(ident, entry.path), target, entry, token, account.waiting)
            except NotADirectoryError:
                raise Damaged(f"two of its files are one file on this computer: {entry.path}") from None

        with ThreadPoolExecutor(max_workers=UPLOADS, thread_name_prefix="cad-clone") as pool:
            for _done in pool.map(fetch, targets):
                pass
        if check is not None:
            check(stage)
        _place(stage, folder)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return [(entry.path, entry.size) for entry in found]


def recorded_source(folder: Path | str, document: str) -> dict[str, Any] | None:
    """What the build record of the model ``document`` (its ``.xbf``, by its path in ``folder``) names of its source,
    judged against ``folder`` by the text of each path alone (``previous.recipe``), no file of it read: ``script`` (its
    path in the folder), ``function``, ``build`` (the command that builds it again there), ``files``, each file the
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
            "function": recipe["function"], "build": recipe["build"],
            "files": {shown(entry["path"]): entry["sha256"] for entry in recipe["files"]
                      if os.path.normcase(entry["path"]) != os.path.normcase(str(xbf))},
            "outside": [row["recorded"] for row in recipe["outside"]]}


def checked_source(folder: Path | str, document: str, kind: str, source: list[str]) -> dict[str, Any] | None:
    """A clone's source (``source``: the paths of its files in ``folder``, where the clone has written them and
    nothing else yet) held to its document's build record (``recorded_source``): each must be a file the record names
    there, of the bytes the record holds for it (``Foreign`` for the first that is not), so that what the clone
    writes is what the record says made the document, and no other file (a module Python would run in place of one,
    a file of a name the record does not hold). What the record names that the document holds not is said
    (``differs``: ``missing``, a file in the folder the document does not hold; ``outside``, a path that leaves it,
    never read). The record (``recorded_source``) and ``differs``; None where the document holds no source and no
    record of a script."""
    from cad._engine import previous

    named = recorded_source(folder, document) if sourced(kind) else None
    held = set(source)
    for path in source:
        if named is None or path not in named["files"]:
            raise Foreign(path, kind, why="which the build record of the document it is the source of does not "
                          "name: a document's source is what that record names, and no other file")
        if named["files"][path] is None or previous.bytes_digest(Path(folder, *path.split("/"))) != \
                named["files"][path]:
            raise Foreign(path, kind, why="whose bytes are not the ones the build record of the document it is "
                          "the source of holds for it")
    if named is None:
        return None
    return {**named, "differs": [*({"path": path, "why": "missing"} for path in named["files"] if path not in held),
                                 *({"path": path, "why": "outside"} for path in named["outside"])]}


def origin_record(link: Link, file: Path | str, *, name: str | None = None) -> dict[str, Any]:
    """What the library keeps of a clone (``change``'s ``origin``): the link it came from, the file it wrote that the
    link is of (the document's own, absolute), in whose entry it is kept, and, where the signed-in account owns it (``name``: the document's name there, which only its owner reads), its
    id and that name (``owned``), which a push of the file commits to again."""
    return {"path": os.path.abspath(file), "link": link.view, "owned": name is not None,
            **({"id": link.id, "name": name} if name is not None else {})}


def _origin(row: Any) -> bool:
    """Whether ``row`` is a clone's (``origin_record``): a link ``cad clone`` takes, an absolute path, whether it is
    owned, and of one owned its document's id and its name."""
    if not isinstance(row, dict) or not isinstance(row.get("link"), str) or link_of(row["link"]) is None \
            or not isinstance(row.get("path"), str) or not os.path.isabs(row["path"]) \
            or not isinstance(row.get("owned"), bool):
        return False
    from cad._engine.ids import is_id

    return not row["owned"] or (is_id(row.get("id")) and isinstance(row.get("name"), str) and bool(row["name"]))


def remote_record(path: str, origin: str, ident: str, name: str, version: str) -> dict[str, Any]:
    """What the library keeps of a push (``change``'s ``remote``): the file pushed (its canonical path), the remote it
    went to, and the document there as the commit answered it: its id, which its link is made of, its name in the
    account, which the next push of the file commits to, and its version, the one this computer pushed last. Whether
    it is shared is the account's to say, each time, never kept."""
    return {"path": path, "origin": origin, "id": ident, "name": name, "version": version}


def _remote(row: Any) -> bool:
    """Whether ``row`` is a push's (``remote_record``)."""
    from cad._engine.ids import is_id

    return (isinstance(row, dict) and isinstance(row.get("path"), str) and os.path.isabs(row["path"])
            and isinstance(row.get("origin"), str) and row["origin"].startswith(("https://", "http://"))
            and is_id(row.get("id")) and isinstance(row.get("name"), str) and bool(row["name"])
            and isinstance(row.get("version"), str) and bool(row["version"]))


# --- a link as a document's name --------------------------------------------------------------------------------


def document_link(text: object) -> tuple[Link, str | None] | None:
    """A link that names a document on the remote wherever cad takes a document -- a document's (``<origin>/p/<id>``),
    of the remote this computer uses (``remote_url``) or of cad.fun -- and the ``#<selector>`` after it where a ref is
    taken, as ``(link, selector)``, the selector None where it has none; None for any other text: a path, a
    document's id, a link of another origin. Such a link is the document there, never a file of this computer's:
    a command given one works on the remote (``cad._cli.remote``) or refuses it."""
    from cad._state.services import REMOTE, remote_url

    if not isinstance(text, str):
        return None
    head, separator, selector = text.strip().partition("#")
    found = link_of(head)
    if found is None or found.origin.lower() not in (remote_url().lower(), REMOTE.lower()):
        return None
    return found, selector if separator else None


def _same(text: Any, link: Link) -> bool:
    found = link_of(text) if isinstance(text, str) else None
    return found is not None and found.id == link.id and found.origin.lower() == link.origin.lower()


def pushed_as(link: Link) -> list[str]:
    """The files of this computer's the library holds a push of as the document ``link`` names (their entries'
    ``remote``, at the link's origin, with its id): the paths, there or gone."""
    found = []
    for entry in _library().read()["files"].values():
        kept = entry.get("remote")
        row = kept.get(link.origin) if isinstance(kept, dict) else None
        if isinstance(row, dict) and row.get("id") == link.id and isinstance(entry.get("path"), str):
            found.append(entry["path"])
    return sorted(found)


def pushed(path: str, origin: str) -> dict[str, Any] | None:
    """What the library keeps of the file at canonical ``path``'s last push to ``origin`` (``remote_record``'s
    ``{"id", "name", "version"}``), or None; and where it keeps none, of a clone the file is, its
    ``origin`` (``origin_record``'s), as ``{"origin": ...}``."""
    from cad._engine.ids import file_id

    try:
        entry = _library().read()["files"].get(file_id(path))
    except OSError:
        return None
    if not isinstance(entry, dict):
        return None
    kept = entry.get("remote")
    if isinstance(kept, dict) and isinstance(kept.get(origin), dict):
        return kept[origin]
    cloned = entry.get("origin")
    return {"origin": cloned} if isinstance(cloned, dict) else None


# --- what is kept ------------------------------------------------------------------------------------------------


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _library() -> Any:
    """The library of this computer's state folder (``cad._state.library``), where what is kept of a pushed or a
    cloned file is its entry's."""
    from cad._state.library import Library

    return Library()


def library_path() -> Path:
    from cad._state.places import state_dir
    from cad._state.library import LIBRARY

    return state_dir() / LIBRARY


def settings() -> dict[str, Any]:
    """Whether sharing is ``on`` (on unless the person turned it off) and whether this computer's person
    ``agreed``."""
    from cad._state.settings import read_section

    try:
        kept = read_section(SECTION)
    except OSError:
        kept = {}
    return {"on": kept.get("on") is not False, "agreed": isinstance(kept.get("agreed"), str)}


def _keep_remote(row: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
    """The library changed to keep a push's ``row`` (``remote_record``) in its file's entry, made where it had none, at
    its remote, in place of what it kept there."""
    from cad._engine.ids import file_id

    def put(data: dict[str, Any]) -> None:
        entry = data["files"].setdefault(file_id(row["path"]), {"path": row["path"], "created": time.time()})
        kept = entry.get("remote") if isinstance(entry.get("remote"), dict) else {}
        kept[row["origin"]] = {"id": row["id"], "name": row["name"], "version": row["version"]}
        entry["remote"] = kept

    return put


def _keep_origin(row: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
    """The library changed to keep a clone's ``row`` (``origin_record``): its file's entry, made where it had none,
    holds the link it came from, which no other entry holds then: a link names the latest clone of it."""
    from cad._engine.ids import canonical, file_id

    path = canonical(row["path"])
    link = link_of(row["link"])

    def put(data: dict[str, Any]) -> None:
        for entry in data["files"].values():
            if isinstance(entry.get("origin"), dict) and link is not None and _same(entry["origin"].get("link"), link):
                del entry["origin"]
        kept = {key: row[key] for key in ("link", "owned", "id", "name") if key in row}
        data["files"].setdefault(file_id(path), {"path": path, "created": time.time()})["origin"] = kept

    return put


def _forget(link: Link) -> Callable[[dict[str, Any]], None]:
    """The library changed to keep no push as the document ``link`` names: each entry's ``remote`` at the link's
    origin with its id dropped."""

    def drop(data: dict[str, Any]) -> None:
        for entry in data["files"].values():
            kept = entry.get("remote")
            if isinstance(kept, dict) and isinstance(kept.get(link.origin), dict) \
                    and kept[link.origin].get("id") == link.id:
                del kept[link.origin]
                if not kept:
                    del entry["remote"]

    return drop


def change(request: dict[str, Any]) -> dict[str, Any]:
    """One change of what is kept, in this process: ``{"set": "on"|"off"}``, ``{"agree": true}``, ``{"remote": <a
    push's record>}`` (``remote_record``: kept in its file's entry, at its remote), ``{"origin": <a clone's
    record>}`` (``origin_record``: its file's entry holds its link) or ``{"forget": <a document's link>}`` (every
    push kept as that document dropped: it was deleted there). ``{"ok": true, "settings"}``, or ``{"failed"}`` in one
    line for a change it does not take. ``OSError`` where the state folder cannot be written."""
    from cad._state.settings import update_section

    asked = [name for name in ("set", "agree", "remote", "origin", "forget") if name in request]
    if len(asked) != 1 or len(request) != 1:
        return {"failed": "a change of what sharing keeps is one of set, agree, remote, origin or forget"}
    if "forget" in request:
        link = link_of(request["forget"]) if isinstance(request["forget"], str) else None
        if link is None:
            return {"failed": "not a document's link"}
        _library().update(_forget(link))
        return {"ok": True, "settings": settings()}
    if "set" in request:
        if request["set"] not in ("on", "off"):
            return {"failed": "sharing is set on or off"}
        update_section(SECTION, lambda kept: {**{k: v for k, v in kept.items() if k != "on"},
                                              **({} if request["set"] == "on" else {"on": False})})
    elif "agree" in request:
        if request["agree"] is not True:
            return {"failed": "an agreement is true"}
        update_section(SECTION, lambda kept: {**kept, "agreed": now()})
    elif "remote" in request:
        if not _remote(request["remote"]):
            return {"failed": "not a push's record"}
        _library().update(_keep_remote(request["remote"]))
    else:
        if not _origin(request["origin"]):
            return {"failed": "not a clone's record"}
        _library().update(_keep_origin(request["origin"]))
    return {"ok": True, "settings": settings()}


def answer(request: dict[str, Any]) -> dict[str, Any]:
    """The viewer service's answer to ``{"op": "share", ...}``: the change made for a command (``change``), so a shell
    whose sandbox may not write cad's state folder (an agent app's) keeps a push or a clone with no permission
    asked. The request's own words (its ``op``, and the ``token`` a Windows client sends with each) are not the
    change."""
    try:
        return change({name: value for name, value in request.items() if name not in ("op", "token")})
    except OSError as error:
        return {"failed": f"could not keep it: {error.strerror or error}"}


def keep(**asked: Any) -> dict[str, Any]:
    """``change`` made by the running viewer service where one answers that knows it, else in this process -- a sandboxed
    shell's command asks the viewer service, as ``cad update auto`` does. ``OSError`` in either's words where it could not."""
    from cad._engine import client

    try:
        found = client.request({"op": "share", **asked}, start=False, timeout=10.0)
    except ConnectionError:
        found = None
    if isinstance(found, dict) and str(found.get("failed", "")).startswith("unknown request"):
        found = None  # a viewer service of a release before sharing: written here
    if found is None:
        found = change(asked)
    if found.get("ok") is not True:
        raise OSError(str(found.get("failed") or "the viewer did not keep it"))
    return found
