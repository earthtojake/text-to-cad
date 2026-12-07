"""``cad cache dir | prune | clean``: cad's cache, as ``uv cache dir | prune | clean`` treat uv's.

The cache is what cad makes again when it needs it, in its cache folder (``places.cache_dir``: ``CAD_CACHE_DIR``,
else ``~/.cache/cad``): the CAD kernel environment and the environments ``cad run`` makes (``base/``, one per release
and set of integrations, ``cad._envs.base``), the engine's bytecode, hulls, MJCF assets, integrations'
homes, kept interference measurements, the software stills' light, each part's mesh the stills read back by its
geometry key and what a viewer's pages derived of the documents they read (``OWN``: ``parts/``), and what the engine derived of each document (``documents/<id>/``: the file's note
and picture, a KiCad board's kept exports, kept checks, and where a shared file's share's files are).
The library and the settings in the state folder stay, and anything else in the folder, which may be another
program's.

- ``dir``: the cache folder.
- ``prune``: what no file and no release of cad needs: the environments made for another release (their marker names
  it, ``base.marked``); the release folders of the layout of 0.11.11 and earlier (``<state>/releases/<release>``,
  ``releases.root``) but the one ``installations/current`` names, which those releases' server lines still start; a
  document's folder whose file is gone (its note names the file, ``library.Notes``), and one whose note names none (a
  note an earlier build wrote) or that has none, once nothing in it has been written for ``UNUSED_DAYS``
  (``documents``); the parts' convex hulls, the least recently used first, past ``HULL_BYTES`` (``hulls``); the parts'
  meshes kept for the stills by another reader than this cad's (``parts/<reader>/``: another mesher, mesh format,
  OCCT or tessellation; a folder another install that meshes the same bytes shares is this cad's too) and what the
  pages of another viewer's module kept, the whole-file reads the stills of earlier
  releases kept (``documents/<id>/stills/``), and this reader's parts and this viewer's pages' pieces together, the
  least recently used first, past ``PARTS_BYTES`` (``parts``); and, where no update is underway (``_tidy``), on Windows each ``cad.exe`` cad's update moved aside in
  uv's bin folder and could not remove then, and cad's own entries in uv's cache (``uv cache clean cad``: each past
  release stays unpacked there; nothing of another package is touched).
- ``clean``: all of the cache but the documents' folders (``OWN``), and what ``prune`` removes of it; refused while a
  server runs, which runs from it.

Neither asks first: each says what it removed, and the disk that freed (``freed``); ``prune --json`` says it as one
document, what it removed and freed by kind (``KINDS``), what came of uv's cache, and what it kept and why. Neither
removes what is in use: a folder a process runs from is kept, and said (``base.unused``). Nothing else of the cache is
held open by a running engine (a hull is read whole, and a note, a
picture and a kept check are written whole), so ``prune`` runs beside a server rather than being refused. Nothing
else of cad deletes a past release's folders or environments but its server, once as it starts, which removes by the
same rules, quietly, what ``prune`` removes of cad's own: the environments made for another release, the release
folders of 0.11.11 and earlier, and the ``cad.exe`` files moved aside (``base.tidy``, ``releases.tidy``,
``auto_update.tidy``). uv's cache is touched by ``prune`` alone.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

DEFAULT_PROG = "cad cache"
COMMANDS = ("dir", "prune", "clean")
#: How long a document's folder whose note names no file -- one a build wrote before a note named its file, or one with
#: no note -- goes unwritten before ``prune`` removes it: a month, longer than a share lives (7 days) and than a
#: project is left for a holiday, so what goes is what a person has left behind. Its file may be there still: what the
#: folder held (the file's count and picture, kept checks, a board's kept exports, where a share's files are) is made again as the file
#: is next opened, built, checked or shared, and the note it writes then names it.
UNUSED_DAYS = 30
#: The most disk the parts' convex hulls (``hulls/``) may take. A gibibyte is about what the CAD kernel's own
#: environment takes, so the hulls never cost more than the kernel does: room for the hulls of thousands of parts.
#: Past it the hulls used longest ago (read or written: ``places.used``) go first, each made again by CoACD, in
#: minutes, when it is next needed.
HULL_BYTES = 2**30
#: The most disk the parts' meshes the stills keep and what the viewer's pages keep of the documents they read
#: (``parts/``) may take together: a gibibyte, the meshes of some tens of thousands of parts. Past it the ones used
#: longest ago (read or written: ``places.used``) go first, each made again by libcad, in milliseconds, when a still
#: or a page next needs it.
PARTS_BYTES = 2**30
# What cad keeps in its cache folder, each made again on demand (the module): ``documents/`` is its documents', and stays.
OWN = ("base", "pycache", "hulls", "mjcf", "homes", "interference", "stills", "parts")
#: What ``prune`` removes, by kind, as its ``--json`` document names each: the environments made for another release,
#: the release folders of 0.11.11 and earlier, a document's folder whose file is gone, one whose note names no file
#: unwritten for ``UNUSED_DAYS``, the hulls past ``HULL_BYTES``, the parts' meshes of another reader and past
#: ``PARTS_BYTES`` (and the whole-file reads earlier releases kept for their stills), and on Windows each ``cad.exe`` cad's update moved aside (``_tidy``). What came of uv's cache is its own key, ``uv``: ``cleaned``, ``busy`` or ``linked``
#: (``auto_update.tidy_cache``), or null where nothing was asked of it or uv failed.
KINDS = ("environments", "releases", "gone", "unused", "hulls", "parts", "aside")


def build_parser(prog: str = DEFAULT_PROG):
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog, description="cad's cache: what cad makes again when it needs it (environments, "
                                              "bytecode, hulls it derived). Never your documents or settings.")
    commands = parser.add_subparsers(dest="command", metavar="{" + ",".join(COMMANDS) + "}", required=True)
    commands.add_parser("dir", help="print where cad's cache is", description="Print where cad's cache is.")
    prune = commands.add_parser(
        "prune", help="remove what no file and no release of cad needs",
        description="Remove what no file and no release of cad needs: environments made for other releases; the "
                    "release folders of 0.11.11 and earlier; the cache's folder of a file that is gone, and of a file "
                    f"no note names once unused for {UNUSED_DAYS} days; past {size(HULL_BYTES)}, the parts' hulls "
                    "used longest ago: about what the CAD kernel takes, each made again when next needed; the parts' "
                    f"meshes the stills and the viewer's pages keep of another reader, and past {size(PARTS_BYTES)} those used longest ago. Where no update is underway, also cad's own "
                    "releases in uv's cache (`uv cache clean cad`) and, on Windows, each cad.exe cad's update moved "
                    "aside. What is in use stays: an environment a process runs from.")
    prune.add_argument("--json", action="store_true",
                       help="one JSON document: by kind (environments, releases, gone, unused, hulls, parts, aside) the "
                            "paths removed and the bytes freed, the bytes freed in all, what came of uv's cache "
                            "(cleaned, busy, linked or null), and each path kept, of which kind, and why")
    commands.add_parser("clean", help="remove all of cad's cache; cad makes it again as it needs it",
                        description="Remove all of cad's cache, and what prune removes; cad makes it again as it needs "
                                    "it. Refused while the viewer runs.")
    return parser


def folder() -> Path:
    """cad's cache folder."""
    from cad._state.places import cache_dir

    return cache_dir()


def _folders(parent: Path) -> list[Path]:
    """The folders in ``parent`` (no link), by name; none where it cannot be read."""
    try:
        return sorted(Path(entry.path) for entry in os.scandir(parent) if entry.is_dir(follow_symlinks=False))
    except OSError:
        return []


def prunable() -> tuple[list[tuple[Path, str, str]], list[tuple[Path, str, str]]]:
    """What ``prune`` removes, each with what it is and its kind (``KINDS``), and what it keeps of that, each with why
    and its kind: the environments made for another release (``base.others``), and the release folders of 0.11.11 and
    earlier but ``installations/current``'s (``releases.past``); a folder a process runs from kept."""
    from cad._envs import base
    from cad._compat.bridge import releases

    envs = [(path, what, "environments") for path, what in base.others()]
    going, kept = releases.past()
    return _unused(envs + [(path, what, "releases") for path, what in going],
                   [(path, why, "releases") for path, why in kept])


def _unused(found: list[tuple[Path, str, str]], kept: list[tuple[Path, str, str]]):
    """``base.unused`` of entries that carry their kind: ``found`` parted into what may go and what stays (a folder a
    process runs from), ``kept`` added to, each keeping its kind. ``(going, kept)``."""
    from cad._envs import base

    kinds = {path: kind for path, _what, kind in [*found, *kept]}
    going, held = base.unused([(path, what) for path, what, _kind in found], [])
    return ([(path, what, kinds[path]) for path, what in going],
            kept + [(path, why, kinds[path]) for path, why in held])


def _noted(found: Path) -> str | None:
    """The file whose folder of the cache ``found`` is, as its note names it (``library.Notes``); None where its note
    names none (one an earlier build wrote), names another folder's file, or does not read, or there is no note."""
    from cad._engine.ids import file_id
    from cad._state.library import NOTE, SCHEMA

    try:
        note = json.loads((found / NOTE).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    path = note.get("path") if isinstance(note, dict) and note.get("schema") == SCHEMA else None
    if not isinstance(path, str) or not os.path.isabs(path):
        return None
    try:
        return path if file_id(path) == found.name else None
    except (OSError, ValueError):
        return None


def _written(found: Path) -> float:
    """When anything in the folder ``found`` was last written: the newest modification time of it and of every entry
    under it."""
    newest = 0.0
    for parent, folders, files in os.walk(found):
        for name in (os.curdir, *folders, *files):
            with contextlib.suppress(OSError):
                newest = max(newest, os.lstat(os.path.join(parent, name)).st_mtime)
    return newest


def documents(now: float | None = None) -> list[tuple[Path, str, str]]:
    """The documents' folders ``prune`` removes, each with what it is and its kind: one whose file, as its note names
    it, is gone (``gone``); one whose note names no file, or that has none, nothing in it written for ``UNUSED_DAYS``
    (``unused``). A folder whose file is there stays, whatever its age."""
    from cad._engine.ids import is_id
    from cad._state.library import DOCUMENTS

    now = time.time() if now is None else now
    found: list[tuple[Path, str, str]] = []
    for kept in _folders(folder() / DOCUMENTS):
        if not is_id(kept.name):
            continue  # no document's: another program's, or a person's
        path = _noted(kept)
        if path is not None:
            if not os.path.isfile(path):
                found.append((kept, f"what the cache kept of {path}, which is gone", "gone"))
        elif now - _written(kept) >= UNUSED_DAYS * 86400:
            found.append((kept, f"what the cache kept of a file no note names, unwritten for {UNUSED_DAYS} days",
                          "unused"))
    return found


def _stat(path: Path) -> os.stat_result | None:
    try:
        return os.lstat(path)
    except OSError:
        return None


def _disk(found: os.stat_result) -> int:
    """The disk a file takes: its blocks where the system says them, else its size."""
    blocks = getattr(found, "st_blocks", None)
    return found.st_size if blocks is None else blocks * 512


def hulls() -> tuple[list[tuple[Path, int]], int]:
    """The hulls ``prune`` removes, each with the disk it takes, the least recently used first, and the disk all the
    hulls take: of each part's hulls (``hulls/<digest>.npz``) the ones used longest ago (the later of a hull's last read
    and last write: ``places.used``) past ``HULL_BYTES``."""
    held: list[tuple[float, str, Path, int]] = []
    with contextlib.suppress(OSError):
        for entry in os.scandir(folder() / "hulls"):
            if entry.name.endswith(".npz") and entry.is_file(follow_symlinks=False):
                with contextlib.suppress(OSError):
                    found = os.lstat(entry.path)
                    held.append((max(found.st_atime, found.st_mtime), entry.path, Path(entry.path), _disk(found)))
    total = sum(disk for _when, _name, _path, disk in held)
    over, left = [], total
    for _when, _name, path, disk in sorted(held):
        if left <= HULL_BYTES:
            break
        over.append((path, disk))
        left -= disk
    return over, total


def _reader() -> str | None:
    """The folder this cad's reader keeps its parts' meshes in (``kept.Parts``), or None where libcad does not load
    here (then no reader's folder is another's)."""
    try:
        from cad._engine.render.kept import Parts

        return Parts(folder() / "parts").reader
    except Exception:  # noqa: BLE001 - no reader here: every folder stays
        return None


def _page_readers() -> list[str]:
    """The folders the pages this cad's viewer serves keep what they derived in: the module's own
    (``kept.page_reader``: named by the module its build carries, ``assets.page_module``) and the ones they keep their
    structures and meshes in (``kept.page_structures``, ``kept.page_meshes``), which may be the same; none where it has
    no build of the page."""
    try:
        from cad._engine.render.kept import page_meshes, page_reader, page_structures
        from cad._viewer.assets import page_module, runtime_root

        module = page_module()
        if module is None:
            return []
        carried = page_module(runtime_root() / "viewer")
        return list(dict.fromkeys((page_reader(module), page_structures(module, carried), page_meshes(module, carried))))
    except Exception:  # noqa: BLE001 - no page here: its folders are another reader's
        return []


def parts() -> tuple[list[tuple[Path, str, str]], list[tuple[Path, int]]]:
    """What ``prune`` removes of the parts' meshes the stills keep (``kept.Parts``) and of what the viewer's pages keep
    beside them (``cad._viewer.derived``): each folder of another reader than this cad's and its viewer's pages', and
    each whole-file read an earlier release kept for its stills (``documents/<id>/stills``), as entries of kind
    ``parts``; and of this reader's parts and those pages' pieces together the ones used longest ago (the later of a
    last read and a last write: ``places.used``) past ``PARTS_BYTES``, each with the disk it takes, the least recently
    used first."""
    from cad._state.library import DOCUMENTS

    going: list[tuple[Path, str, str]] = []
    own = _reader()
    readers = [own, *_page_readers()] if own is not None else []
    if own is not None:
        going += [(found, "the parts' meshes another mesher made", "parts")
                  for found in _folders(folder() / "parts") if found.name not in readers]
    going += [(kept / "stills", "the whole-file reads an earlier release kept for its stills", "parts")
              for kept in _folders(folder() / DOCUMENTS) if (kept / "stills").is_dir()]
    held: list[tuple[float, str, Path, int]] = []
    for reader in readers:
        for parent, _folders_here, files in os.walk(folder() / "parts" / reader):
            for name in files:
                if name.endswith(".part"):
                    path = os.path.join(parent, name)
                    with contextlib.suppress(OSError):
                        found = os.lstat(path)
                        held.append((max(found.st_atime, found.st_mtime), path, Path(path), _disk(found)))
    over, left = [], sum(disk for _when, _name, _path, disk in held)
    for _when, _name, path, disk in sorted(held):
        if left <= PARTS_BYTES:
            break
        over.append((path, disk))
        left -= disk
    return going, over


def _drop_hulls(going: list[tuple[Path, int]]) -> list[tuple[Path, int]]:
    """``going``'s hulls removed: each removed, with the disk it took."""
    removed: list[tuple[Path, int]] = []
    for path, disk in going:
        try:
            path.unlink()
        except OSError:
            continue  # gone meanwhile, or held open where the system keeps an open file (Windows): it frees nothing
        removed.append((path, disk))
    return removed


def freed(paths: Iterable[Path]) -> int:
    """The disk removing ``paths`` frees: each file's blocks, counted once, and only where every link to it is among
    them -- an environment's files are links into uv's own cache, which removing it does not free."""
    return sum(freed_by({"": paths}).values())


def freed_by(groups: Mapping[str, Iterable[Path]]) -> dict[str, int]:
    """``freed`` of every group's paths removed together, by group: a file is counted once, in the group it is found
    in first, so the groups' sum is what removing them all frees."""
    seen: dict[tuple, list[Any]] = {}
    for group, paths in groups.items():
        for path in paths:
            for parent, _folders_here, files in os.walk(path):
                for name in files:
                    try:
                        found = os.lstat(os.path.join(parent, name))
                    except OSError:
                        continue
                    key = (found.st_dev, found.st_ino) if found.st_ino else (parent, name)
                    blocks = getattr(found, "st_blocks", None)
                    entry = seen.setdefault(key, [found.st_nlink or 1, 0,
                                                  found.st_size if blocks is None else blocks * 512, group])
                    entry[1] += 1
    totals = dict.fromkeys(groups, 0)
    for links, count, disk, group in seen.values():
        if count >= links:
            totals[group] += disk
    return totals


def size(count: int) -> str:
    """A size at a glance: ``0 B``, ``8.6 KB``, ``412.0 MB``, ``1.2 GB``."""
    for unit, scale in (("GB", 2**30), ("MB", 2**20), ("KB", 2**10)):
        if count >= scale:
            return f"{count / scale:.1f} {unit}"
    return f"{count} B"


def _say(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _tidy(say) -> tuple[list[Path], str | None]:
    """Where no update is underway: on Windows, each ``cad.exe`` cad's update moved aside and could not remove then
    (``auto_update.tidy``), removed; and cad's own entries in uv's cache, where each past release stays unpacked
    (``auto_update.tidy_cache``: ``uv cache clean cad``), removed: only here, where a person asked, never by the
    server. Each said with ``say``. The ``cad.exe`` files removed, and what came of uv's cache (``CLEANED``, ``BUSY``,
    ``LINKED``; None where nothing was asked of it or uv failed)."""
    from cad._update import auto as auto_update

    if auto_update.underway() is not None:
        return [], None
    gone = [Path(path) for path in auto_update.tidy()]
    for path in gone:
        say(f"removed {path} (a cad command cad's update moved aside)")
    came = auto_update.tidy_cache()
    if came == auto_update.CLEANED:
        say("removed cad's releases from uv's cache (`uv cache clean cad`)")
    elif came == auto_update.BUSY:
        say("kept cad's releases in uv's cache: another uv process is running, and uv waits for it (run this again "
            "once it has ended, or `uv cache clean cad`)")
    elif came == auto_update.LINKED:
        say("kept cad's releases in uv's cache: cad's files are links into it (uv's link mode symlink)")
    return gone, came


def _remove(going: list[tuple[Path, str, str]], kept: list[tuple[Path, str, str]],
            over: list[tuple[Path, int]] | None = None, *, tidy: bool = False,
            said: bool = True, parts_over: list[tuple[Path, int]] | None = None) -> tuple[int, dict[str, Any]]:
    """``going`` removed, each said, then ``over``'s hulls, said in one line, and ``kept`` said; ``tidy``: then what
    cad's update moved aside and cad's releases in uv's cache (``_tidy``); then what that freed. Its exit status, 1 where one could not be removed, and what
    it did as ``prune --json`` answers it: by kind (``KINDS``) the paths removed and the disk that freed, the disk
    freed in all, what came of uv's cache (``uv``), and each path kept, of which kind and why, one that could not be
    removed among them (``"ok": false``, a ``failed`` failure's ``error`` and ``reason``). Not ``said``, it says
    nothing as it goes."""
    from cad._update import auto as auto_update
    from cad._envs import base

    say = _say if said else (lambda _line: None)
    kinds = list(dict.fromkeys([*KINDS, *(kind for _path, _what, kind in going)]))

    def by_kind(entries: Iterable[tuple[Path, str, str]]) -> dict[str, list[Path]]:
        listed = list(entries)
        return {kind: [path for path, _what, of in listed if of == kind] for kind in kinds}

    before = freed_by(by_kind(going))
    removed: dict[str, list[Path]] = {kind: [] for kind in kinds}
    failed: list[tuple[Path, str, str]] = []
    for path, what, kind in going:
        try:
            base._remove(path, what)
        except base.Refused as refused:
            say(f"kept {path}: {refused}")
            failed.append((path, str(refused), kind))
            continue
        except OSError as error:  # a document's folder this user may not change
            say(f"kept {path}: {error}")
            failed.append((path, str(error), kind))
            continue
        removed[kind].append(path)
        say(f"removed {path} ({what})")
    stayed = freed_by(by_kind(entry for entry in going if os.path.lexists(entry[0])))  # what stayed frees nothing
    space = {kind: before[kind] - stayed[kind] for kind in kinds}
    if over:
        used = {path: max(found.st_atime, found.st_mtime) for path, found in
                ((path, _stat(path)) for path, _disk in over) if found is not None}
        dropped = _drop_hulls(over)
        if dropped:
            disk = sum(taken for _path, taken in dropped)
            removed["hulls"] += [path for path, _taken in dropped]
            space["hulls"] += disk
            when = [used[path] for path, _taken in dropped if path in used]
            last = time.strftime("%Y-%m-%d", time.localtime(max(when))) if when else "long ago"
            say(f"removed {len(dropped)} {'hull' if len(dropped) == 1 else 'hulls'} last used {last} or before "
                f"({size(disk)}): the parts' hulls are held to {size(HULL_BYTES)}, the least recently used going first")
    if parts_over:
        dropped = _drop_hulls(parts_over)  # each a file, removed alike
        if dropped:
            disk = sum(taken for _path, taken in dropped)
            removed["parts"] += [path for path, _taken in dropped]
            space["parts"] += disk
            say(f"removed {len(dropped)} part mesh{'' if len(dropped) == 1 else 'es'} ({size(disk)}): the parts' "
                f"meshes the stills and the viewer's pages keep are held to {size(PARTS_BYTES)}, the least recently used going first")
    for path, why, _kind in kept:
        say(f"kept {path}: {why}")
    aside, came = _tidy(say) if tidy else ([], None)
    removed["aside"] += aside
    count = sum(len(paths) for paths in removed.values()) + (came == auto_update.CLEANED)
    total = max(0, sum(space.values()))
    say(f"{count} removed, {size(total)} freed" if count else "nothing removed")
    answer: dict[str, Any] = {
        "ok": not failed,
        "removed": {kind: {"paths": [str(path) for path in removed[kind]], "freed": max(0, space[kind])}
                    for kind in kinds},
        "freed": total,
        "uv": came,
        "kept": [{"path": str(path), "kind": kind, "why": why} for path, why, kind in [*failed, *kept]]}
    if failed:
        answer.update(error="could not remove " + ", ".join(str(path) for path, _why, _kind in failed),
                      reason="failed")
    return (1 if failed else 0), answer


def _clean() -> int:
    """All of the cache, and what ``prune`` removes, where no server runs (``client.connect``)."""
    from cad._engine import client
    from cad._envs import base
    from cad._compat.bridge import releases

    try:
        running = client.connect(start=False)
    except ConnectionError as error:  # a sandbox that refuses the runtime folder: whether one runs is unknown
        sys.stderr.write(f"cad cache clean: {error}\n")
        return 1
    if running is not None:
        running.close()
        sys.stderr.write("cad cache clean: the cad viewer is running, from cad's cache: run `cad stop` first\n")
        return 1
    root, envs = folder(), base.folder()
    found = [(env, f"an environment of cad {base.release_of(env) or 'no release it names'}", "environments")
             for env in _folders(envs)]
    found += [(root / name, f"cad's {name}", name) for name in OWN
              if name != base.BASE and os.path.lexists(root / name)]
    going, kept = _unused(found, [])
    pruned, also = prunable()  # its release folders of 0.11.11 and earlier: the environments are all above

    def outside(entries: list[tuple[Path, str, str]]) -> list[tuple[Path, str, str]]:
        return [entry for entry in entries if not releases.inside(entry[0], envs)]

    code, _answer = _remove(going + outside(pruned), kept + outside(also))
    with contextlib.suppress(OSError):
        for lock in envs.glob("*.lock"):  # each removed environment's lock beside it
            if not (envs / lock.stem).exists():
                lock.unlink()
        if not any(envs.iterdir()):
            envs.rmdir()
    return code


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    args = build_parser(prog).parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.command == "dir":
        _say(str(folder()))
        return 0
    if args.command == "prune":
        going, kept = prunable()
        gone = documents()
        meshes, over = parts()
        code, answer = _remove(going + gone + meshes, kept, hulls()[0], tidy=True, said=not args.json,
                               parts_over=over)
        if args.json:
            _say(json.dumps(answer, separators=(",", ":")))
        return code
    return _clean()


if __name__ == "__main__":
    raise SystemExit(main())
