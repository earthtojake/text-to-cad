"""The one folder walker: what a folder holds as the home lists it, and the files below it a search finds.

A folder is listed one way (``scan``): every subfolder and every file directly in it whose name is not hidden (no
leading dot), each in natural order (``natural_sort``), at most ``LIST_LIMIT`` entries, folders first. A file of any
extension is listed: a document's kind is its extension's (``cad.registry``), and any other file is listed too, as no
document. Nothing is read of a file to list it. A listing reads at most ``SCAN_ENTRIES`` entries and for at most
``SCAN_SECONDS``, and lists what it read by then: no folder, however full or slow, holds up who lists it.

A search (``walk``, ``search``) is the one place the levels are flattened: the files anywhere below a folder, found by
a walk that no folder can hold up -- it stops at ``WALK_LIMIT`` files, ``WALK_DEPTH`` folders down and
``WALK_SECONDS``, enters no hidden folder and none of ``SKIPPED`` (build output and dependencies), and never walks a
folder twice (a link back into one is how a walk would never end). Each says when it stopped early (``truncated``).

Paths go out with ``/`` separators on every platform.
"""

from __future__ import annotations

import os
import time
from collections import deque
from typing import Callable

from cad._engine.ids import file_id

from .content_types import extension_of
from .natural_sort import collation_key
from .scanner import VIEWER_EXTENSIONS, is_hidden_name, to_posix_path

__all__ = ["LIST_LIMIT", "SCAN_ENTRIES", "SCAN_SECONDS", "SKIPPED", "WALK_DEPTH", "WALK_LIMIT", "WALK_SECONDS", "matching",
           "scan", "search", "walk"]

# A folder this full lists its first entries and says so.
LIST_LIMIT = 2000
# The most entries a folder's listing reads, and for how long it reads and names them: a folder of a hundred thousand
# entries, or one on a share that is slow to answer, lists what was read by then and says so, and holds up nothing.
SCAN_ENTRIES = 20_000
SCAN_SECONDS = 1.5
# How many of a listing's files are named between two looks at the clock.
SCAN_CLOCK_FILES = 64
# The most files a walk lists, how deep it goes, and for how long it walks.
WALK_LIMIT = 1000
WALK_DEPTH = 24
WALK_SECONDS = 1.5
# How many of a folder's entries are read between two looks at the clock.
WALK_CLOCK_ENTRIES = 512
# The folders a walk never enters, beside every hidden one. Matched with EXACT case: ``Dist/`` and ``Build/`` are
# walked, only the lowercase spellings are skipped. A folder's own listing (``scan``) lists them as any other.
SKIPPED = frozenset({"__cadgen__", "__pycache__", "build", "coverage", "dist", "node_modules", "viewer"})


def scan(folder: str, *, entries: int | None = None, seconds: float | None = None,
         clock: Callable[[], float] = time.monotonic) -> tuple[list[str], list[tuple[str, str]], bool]:
    """What the home lists of ``folder``: the names of its subfolders, each file directly in it with its id, both in
    natural order and none with a hidden name, and whether that is not all of it: it holds more than ``LIST_LIMIT``
    entries, of which the first are listed, folders first; or more than ``entries`` (``SCAN_ENTRIES``), or it took
    longer than ``seconds`` to read (``SCAN_SECONDS``), and what was read by then is listed."""
    entries = SCAN_ENTRIES if entries is None else entries
    deadline = clock() + (SCAN_SECONDS if seconds is None else seconds)
    folders, files = [], []
    cut = False
    try:
        with os.scandir(folder) as found:
            for read, entry in enumerate(found, 1):
                if read > entries or (read % WALK_CLOCK_ENTRIES == 0 and clock() > deadline):
                    cut = True
                    break
                try:
                    if is_hidden_name(entry.name):
                        continue
                    if entry.is_dir():
                        folders.append(entry.name)
                    elif entry.is_file():
                        files.append(entry.name)
                except OSError:  # a broken link or an entry that went away while it was read
                    continue
    except OSError:  # a folder that cannot be read lists nothing
        pass
    folders.sort(key=collation_key)
    files.sort(key=collation_key)
    kept = max(LIST_LIMIT - len(folders), 0)
    listed = []
    for name in files[:kept]:
        if len(listed) % SCAN_CLOCK_FILES == 0 and clock() > deadline:  # an id is its file's real path: a link read
            cut = True
            break
        listed.append((name, file_id(os.path.join(folder, name))))
    return folders[:LIST_LIMIT], listed, cut or len(folders) + len(files) > LIST_LIMIT


def search(folder: str, words: str) -> tuple[list[str], bool]:
    """The files anywhere below ``folder`` (``walk``, every file) whose path below it holds every word of ``words``
    (``matching``), in the walk's order; and whether the walk stopped early."""
    paths, truncated = walk(folder, every=True)
    return matching(paths, folder, words), truncated


def matching(paths: list[str], folder: str, words: str) -> list[str]:
    """Those of ``paths`` (below ``folder``) whose path below it holds every word of ``words``, whatever its case."""
    needles = words.casefold().split()
    return [found for found in paths if all(
        needle in to_posix_path(os.path.relpath(found, folder)).casefold() for needle in needles)]


def walk(root: str, *, every: bool = False, limit: int = WALK_LIMIT, depth: int = WALK_DEPTH,
         seconds: float = WALK_SECONDS, clock: Callable[[], float] = time.monotonic) -> tuple[list[str], bool]:
    """The CAD files under the folder ``root`` (the module docstring) -- with ``every``, every file --,
    ``/``-separated: the folder's own first, then each folder's under it by its path below ``root``, each
    folder's in natural order; and whether it stopped early: at ``limit`` files, past ``depth`` or past
    ``seconds``."""
    deadline = clock() + seconds
    folders: list[tuple[str, list[str]]] = []
    count = 0
    truncated = False
    walked: set[str] = set()
    late = False  # the clock ran out inside a folder
    queue = deque([(root, 0)])
    while queue and not late:
        current, level = queue.popleft()
        if clock() > deadline:
            truncated = True
            break
        names, children = [], []
        try:
            real = os.path.realpath(current)
            if real in walked:
                continue
            walked.add(real)
            with os.scandir(current) as found:
                # Read unsorted, and only what is kept is sorted: a folder of a hundred thousand other files costs
                # its read, never their order. The clock is looked at as it is read, so one such folder ends the walk.
                for read, entry in enumerate(found, 1):
                    if read % WALK_CLOCK_ENTRIES == 0 and clock() > deadline:
                        late = True
                        break
                    try:
                        if entry.is_dir():
                            if not (is_hidden_name(entry.name) or entry.name in SKIPPED):
                                children.append(entry.name)
                        elif entry.is_file() and not is_hidden_name(entry.name) \
                                and (every or extension_of(entry.name) in VIEWER_EXTENSIONS):
                            names.append(entry.name)
                    except OSError:  # a broken link or an entry that went away while it was read
                        continue
        except OSError:  # a folder that cannot be read is passed over, as a person would
            continue
        truncated = truncated or late
        if children and level + 1 > depth:
            truncated = True
        elif not late:
            queue.extend((os.path.join(current, name), level + 1) for name in sorted(children, key=collation_key))
        if not names:
            continue
        names.sort(key=collation_key)
        room = limit - count
        if len(names) > room:
            names, truncated = names[:room], True
        folders.append((current, names))
        count += len(names)
        if count >= limit:
            truncated = truncated or bool(queue)
            break

    def under(folder: str) -> tuple:
        """A folder's place among the folders: by its path below ``root``, a name at a time (``a/b`` before ``a b``)."""
        if folder == root:
            return ()
        below = os.path.normcase(os.path.relpath(folder, root)).replace("\\", "/")
        return tuple(collation_key(part) for part in below.split("/"))

    folders.sort(key=lambda item: under(item[0]))
    return [to_posix_path(os.path.join(folder, name)) for folder, names in folders for name in names], truncated
