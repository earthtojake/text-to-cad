"""The one rename every engine writer moves a finished file into place with.

Every file the engine writes is written beside its target first and renamed over it, so a reader
never sees half of one. It is written in a folder made beside the target for that one writer
(``staging``): a name no one can know first, closed to everyone else, so nothing another user put in
the target's folder is written through or moved into place. The folder is named by the target's
stem, or by a digest of a stem too long to leave its name room (``_staged_stem``). On Windows that
rename can be refused by a handle that is about to close: ``WinError 32`` (a sharing violation; on
an SMB share the redirector still holds the handle Python just closed) and ``WinError 5`` when
another process has the DESTINATION open -- two builds of one model, each reading back the document
the other is replacing. Both wait out a short bounded ladder; then the file is copied sideways under
a name the server has never seen, whose handle nothing holds, and the ladder runs once more on the
copy. Any other error, and a ``5`` with no file at the target, surfaces at once. Off Windows this is
``os.replace``.

It is cad's own policy (``cad._internal.atomic_replace``, whose docstring has the
measurements) kept in the engine because the engine imports nothing of cad outside itself.

A writer that is killed leaves its staging folder behind (nothing runs its ``finally``): the next
writer of that target removes it once it is an hour old (``_sweep``).

A declared or exported file is written through ``put``: moved into place only when the file there
does not hold its bytes already, so writing the same translation twice writes it once and an
unchanged file keeps its bytes and its time. A writer of several files tells a folder that takes no new
file before any of them lands (``refusing``).

A reader meets that rename from the other side: on Windows a file opened just as another process
renames over it is refused (``PermissionError``) for the milliseconds the rename takes. A file
another process replaces is opened through ``open_read``, which opens it again after each of
``READ_PAUSES`` (about a second in all) and only then lets the refusal through, so a read answers
the file before the rename or after it, never the refusal. Off Windows no rename refuses a reader:
a refusal there is a real denial, said at once.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import re
import shutil
import stat
import tempfile
import time
from pathlib import Path
from typing import BinaryIO, Callable, Iterator

WINDOWS = os.name == "nt"
WINDOWS_SHARING_VIOLATION = 32
WINDOWS_ACCESS_DENIED = 5
RETRY_DELAYS_SECONDS = (0.05, 0.1, 0.2, 0.4)
# What a read refused while its file is renamed over waits out (``open_read``), as cad's own reader does.
READ_PAUSES = (0.05, 0.1, 0.2, 0.3, 0.35)


def _held(error: OSError, target: Path | str) -> bool:
    """Whether a refused rename is a handle someone will let go of."""
    code = getattr(error, "winerror", None)
    if code == WINDOWS_SHARING_VIOLATION:
        return True
    return code == WINDOWS_ACCESS_DENIED and os.path.isfile(target)


def _ladder(source: Path | str, target: Path | str) -> OSError | None:
    """The bounded retry; the held-handle refusal it could not beat, or None."""
    for delay in (*RETRY_DELAYS_SECONDS, None):
        try:
            os.replace(source, target)
            return None
        except OSError as error:
            if not _held(error, target):
                raise
            if delay is None:
                return error
            time.sleep(delay)
    return None


# How long a staging folder is left alone: no writer holds one this long, so an older one is a
# killed writer's (a snapshot job holds its folders while it draws, minutes at most).
STALE_SECONDS = 3600.0


# The most bytes a file's name may have where cad writes (ext4, APFS and NTFS alike), and the bytes a staging
# folder's name adds to its target's stem: its dot, its dot, ``mkdtemp``'s eight random characters and ``.tmp``.
NAME_MAX = 255
STAGED_ADDS = 14


def _staged_stem(target: Path) -> str:
    """What ``target``'s staging folders are named by (``_stage``, ``_sweep``): its stem, or, where that leaves the
    folder's name no room (a stem of more than ``NAME_MAX - STAGED_ADDS`` bytes), ``cad-`` and 16 hex digits of the
    stem's SHA-256, so any file whose name is legal can be written."""
    stem = os.fsencode(target.stem)
    if len(stem) + STAGED_ADDS <= NAME_MAX:
        return target.stem
    return f"cad-{hashlib.sha256(stem).hexdigest()[:16]}"


def _stage(target: Path) -> Path:
    """A staging folder for ``target``, made beside it (``staging``), the ones a killed writer of
    that target left removed first (``_sweep``)."""
    _sweep(target)
    return Path(tempfile.mkdtemp(prefix=f".{_staged_stem(target)}.", suffix=".tmp", dir=target.parent))


def _sweep(target: Path) -> None:
    """Remove the staging folders of ``target`` that a killed writer left: the folders beside it of
    the name ``_stage`` gives, this user's own, untouched for ``STALE_SECONDS``. A link is never
    followed, and a folder that cannot be read or removed is left: sweeping fails no write."""
    left = re.compile(rf"\.{re.escape(_staged_stem(target))}\.[a-z0-9_]{{8}}\.tmp")
    try:
        with os.scandir(target.parent) as entries:
            found = [entry for entry in entries if left.fullmatch(entry.name)]
    except OSError:
        return
    for entry in found:
        try:
            status = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if not stat.S_ISDIR(status.st_mode) or time.time() - status.st_mtime < STALE_SECONDS:
            continue
        if hasattr(os, "getuid") and status.st_uid != os.getuid():
            continue
        shutil.rmtree(entry.path, ignore_errors=True)


@contextlib.contextmanager
def staging(target: Path | str) -> Iterator[Path]:
    """Where to write ``target`` before it is moved over it (``replace_atomic``): a path of the same
    name in a folder made beside it for this writer alone (``tempfile.mkdtemp``: a fresh random
    name, mode 0700, ``*.tmp`` so a checkout ignores it). Whatever is left in it goes with the
    folder when the block ends. A folder that cannot be made is said of ``target``, never by its own
    name: the target's folder takes no new file from this user (``FolderRefused``), or the system
    refused it (``WriteFailed``)."""
    target = Path(target)
    try:
        folder = _stage(target)
    except OSError as error:
        if _takes_no_file(target, error):
            raise FolderRefused(refused_folder(target)) from error
        raise _write_failed(target, error) from error
    try:
        yield folder / target.name
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# The refusals that say the target's folder takes no new file from this user.
_REFUSED = (errno.EACCES, errno.EPERM, errno.EROFS)


def _takes_no_file(target: Path, error: OSError) -> bool:
    """Whether the staging folder ``target``'s folder refused was refused because that folder takes no new file
    from this user: the system said so, or said something else of a folder this user may not write in (a
    ``/proc`` answers a new folder with "no such file")."""
    return error.errno in _REFUSED or not os.access(target.parent, os.W_OK | os.X_OK)


def put(target: Path | str, write: Callable[[Path], None], *, compare: bool = True,
        staged: str | None = None) -> tuple[bool, int]:
    """Write ``target`` with ``write(path)`` -- the new file made at ``path``, named ``staged`` (else
    the target's name) -- staged beside it and moved over it (``staging``, ``replace_atomic``). With
    ``compare``, a target that holds the new bytes already is left as it is, written to nothing.
    A folder that refuses the staging folder (read-only: one this user may not write in, whatever error its file
    system gives) is written to only when the bytes differ:
    they are made aside and compared, and a changed or missing target fails in one line naming the
    folder and its mode. A write the system refuses only as it is made (a full disk, a name it does not take) fails
    in one line naming the target and the system's reason (``WriteFailed``), never the staging file.
    A target replaced keeps its mode (``_keep_mode``). Returns whether the target was written,
    and its size."""
    target = Path(target)
    name = staged or target.name
    try:
        stage: Path | None = _stage(target)
    except OSError as error:
        if not _takes_no_file(target, error):
            raise _write_failed(target, error) from error
        stage = None
    try:
        with contextlib.ExitStack() as aside:
            folder = stage or Path(aside.enter_context(tempfile.TemporaryDirectory(prefix="cad-")))
            temporary = folder / name
            try:
                write(temporary)
                size = temporary.stat().st_size
            except OSError as error:
                if stage is not None and _of_the_write(error, stage):
                    raise _write_failed(target, error) from error
                raise
            if (compare or stage is None) and same_bytes(target, temporary):
                return False, size
            if stage is None:
                raise FolderRefused(refused_folder(target))
            try:
                _keep_mode(target, temporary)
                replace_atomic(temporary, target)
            except OSError as error:
                raise _write_failed(target, error) from error
            return True, size
    finally:
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)


class WriteFailed(OSError):
    """A file the system would not take where it was to go, found only as it was written (a full disk, a name the
    file system refuses): one line naming the file and the system's reason, never the staging file the write went
    through. The work's failure, not an input the call got wrong: nothing about the path said so before the write
    (what does is refused first, ``unwritable``, ``FolderRefused``)."""


def _write_failed(target: Path, error: OSError) -> WriteFailed:
    failed = WriteFailed(f"cannot write {target}: {error.strerror or error}")
    failed.errno = error.errno
    return failed


def _of_the_write(error: OSError, stage: Path) -> bool:
    """Whether an error raised while a file was made in ``stage`` is the system's refusal of that file: one that
    names a file there, or a system error that names none (a write past a full disk). An error that names another
    file is that file's (a source that cannot be read), and passes as it is."""
    named = [Path(os.fsdecode(name)) for name in (error.filename, error.filename2)
             if isinstance(name, (str, bytes, os.PathLike))]  # an open file's number names no path
    if not named:
        return error.errno is not None
    return any(stage == name or stage in name.parents for name in named)


class FolderRefused(PermissionError, ValueError):
    """A changed or new file in a folder that takes no new file (``refused_folder``): an input the call must change,
    as a ``ValueError`` is, so a command says it in its one line."""


def unwritable(target: Path | str) -> str | None:
    """Why no file can be written at ``target``, by what is there now, in one line naming it; None where one can
    be: a folder there, a file where one of the folders on its way must be, or a folder that is there but takes no
    new folder from this user where ``target``'s must be made in it. Checked before any work, so a refused path is
    refused at once and nothing is written. A read-only folder that holds ``target``'s folder already is ``put``'s
    to judge: an unchanged file is taken there, a changed one refused (``FolderRefused``)."""
    target = Path(os.path.abspath(target))
    if target.is_dir():
        return f"cannot write {target}: it is a folder"
    folder = target.parent
    while not os.path.lexists(folder) and folder.parent != folder:
        folder = folder.parent
    if not folder.is_dir():
        return f"cannot write {target}: {folder} is a file, not a folder"
    if folder != target.parent and not os.access(folder, os.W_OK | os.X_OK):
        try:
            mode = f"mode {stat.S_IMODE(os.stat(folder).st_mode):04o}"
        except OSError:
            mode = "its mode unreadable"
        return f"cannot write {target}: the folder {folder} is not writable by this user ({mode})"
    return None


def refusing(target: Path | str) -> bool:
    """Whether ``target``'s folder is there and takes no new file from this user (read-only): where ``put`` makes the
    bytes aside and compares them, refusing a changed or new file (``FolderRefused``), so a writer of several files can
    judge one there before any other lands. Asked of the system (``os.access``) where it says the folder takes one,
    off Windows; else -- Windows says nothing of a folder's access list that way -- a staging folder is made there and
    removed at once, as ``put``'s would be."""
    folder = Path(os.path.abspath(target)).parent
    if not folder.is_dir():
        return False  # made by the write, in a folder that takes one (``unwritable``)
    if os.name != "nt" and os.access(folder, os.W_OK | os.X_OK):
        return False
    try:
        made = tempfile.mkdtemp(prefix=f".{_staged_stem(Path(target))}.", suffix=".tmp", dir=folder)
    except OSError as error:
        return error.errno in _REFUSED
    with contextlib.suppress(OSError):
        os.rmdir(made)
    return False


def _keep_mode(target: Path, temporary: Path) -> None:
    """The file that replaces ``target`` given its mode, where there is one: a file cad rewrites keeps its mode, a
    read-only one too (the xbf's upgrade keeps it the same way, ``document._rewritten``)."""
    try:
        mode = stat.S_IMODE(os.stat(target).st_mode)
    except OSError:
        return  # a new file: the mode the system gives one
    os.chmod(temporary, mode)


def refused_folder(target: Path) -> str:
    """The one line a changed file in a folder that takes no new file says."""
    try:
        mode = f"mode {stat.S_IMODE(os.stat(target.parent).st_mode):04o}"
    except OSError:
        mode = "its mode unreadable"
    change = "changed" if target.exists() else "is new"
    return f"{target.name} {change} and cannot be written: its folder {target.parent} is read-only ({mode})"


def same_bytes(first: Path, second: Path) -> bool:
    """Whether the file ``first`` exists and holds the bytes of ``second``."""
    try:
        if os.stat(first).st_size != os.stat(second).st_size:
            return False
        with open(first, "rb") as one, open(second, "rb") as two:
            while True:
                a, b = one.read(1 << 22), two.read(1 << 22)
                if a != b:
                    return False
                if not a:
                    return True
    except OSError:
        return False


def replace_atomic(source: Path | str, target: Path | str) -> None:
    """``os.replace`` with a bounded retry, then one retry from a copy the server has not seen."""
    blocked = _ladder(source, target)
    if blocked is None:
        return
    source = Path(source)
    fresh = source.with_name(f"{source.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    try:
        shutil.copyfile(source, fresh)
    except OSError:
        raise blocked from None
    with contextlib.suppress(OSError):  # the handle that blocked the rename usually blocks this too
        source.unlink(missing_ok=True)
    try:
        if _ladder(fresh, target) is not None:
            raise blocked
    finally:
        with contextlib.suppress(OSError):
            fresh.unlink(missing_ok=True)


def open_read(path: Path | str) -> BinaryIO:
    """The file at ``path`` open to read its bytes; on Windows opened again after each of ``READ_PAUSES`` where it is
    refused (``PermissionError``: another process renaming over it at that moment), the last refusal raised. Any other
    error (no file there among them), and a refusal off Windows, at once."""
    for pause in READ_PAUSES if WINDOWS else ():
        try:
            return open(path, "rb")
        except PermissionError:
            time.sleep(pause)
    return open(path, "rb")
