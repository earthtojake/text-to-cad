"""A model's build closure, on its xbf's main label: what made the document, as pointers and
digests, and the key a restart compares.

When a build writes a model's xbf, the document's main label carries its closure
(``manifest``, schema ``cadgen.engine closure/4``):

- ``engine``: the keyed xbf format (``FORMAT``); as information only, the release that wrote it
  (``cadgen <VERSION>``, the version declared beside this very code: ``version``) and a digest of
  the engine's own code;
- ``libs``: the versions of build123d and nanocct (the kernel binding: OCCT's release leads its version),
  which decide the geometry; a closure written on build123d 0.14 names ``OCP``, the binding it ran on, and
  so is rebuilt once, as any other kernel's would be;
- ``platform``: the keyed system and architecture (``platform.system()``, ``platform.machine()``):
  an arm64 kernel and an x86-64 one write other bytes of one model; the Python version is recorded
  as information only;
- ``source``: ``{"kind": "script", "path", "function", "sha256"}`` -- the script relative to the
  document's folder, the model's function and the SHA-256 of the script's bytes;
- ``modules``: ``[path, digest, sha256]`` per first-party module the script's load imported or
  the model reaches: a digest of what the model reaches in it (its functions' code objects with
  no line tables, its classes, the values its bindings hold: ``sources.Symbols.modules``), which a
  comment or a blank line changes none of, and the SHA-256 of its bytes, which every edit changes:
  what a tree of source is checked against without running it;
- ``environment``: what the environment that built it held beside the release's own packages, as that
  environment is named by it (``environment``); ``null`` for the base;
- ``inputs``: ``[kind, path, digest]`` per file a body read -- through the engine
  (``file``: ``read_step``, ``read_xbf``, the importers) or itself (``read``) -- by its path
  relative to the document's folder, its digest the SHA-256 of its bytes (``null``: a file it
  found missing), and a text's font (``font``); a ``read`` too is each file of code a body
  loaded when it ran, by a name no source spells, with every first-party module in memory then
  (``model.BuildContext.loads``); ``[list, path, digest]`` per folder a body listed (or the load it is held to
  did), its digest the SHA-256 of its names, each with what it names (``memo._listing``; ``null``: a folder it
  found missing); and ``[folder, path]``, the working folder relative to the document's,
  where a body or the load it is held to named a file by a relative path, which names another file from
  another folder (``memo._relative_named``);
- ``dependencies``: ``[path, sha256]`` per file that says what the script's environment is
  made of (``DEPENDENCY_FILES``: a ``pyproject.toml``, a ``uv.lock``, a ``uv.toml``, a
  ``requirements.txt``), in the script's folder and each folder over it up to its project's
  (``dependencies``);
- ``bodies``: how many bodies the model is;
- ``key``: one digest over the format, the libraries, the system and the architecture, and the
  code: the source (its path and function), the modules (their digests) and the inputs; ``null``
  where the closure cannot say all the model is made of (a body read a pipe, ran code compiled
  from bytes nobody read, or reaches what cannot be keyed). Not the byte SHA-256s nor the dependencies: a comment or a lock edited
  builds nothing again.
  Not the engine's code digest: an engine edit that leaves the document alone keeps every xbf
  current. ``FORMAT`` is what moves when the written document, or what the key covers, changes
  (``xbf/1`` to ``xbf/2``), and every xbf then builds once, cleanly. A cadgen release or Python
  version change alone leaves the key current.

No source text, no line, no input's contents, and no name of the code's bindings
(**the file is the document**, **names are the durable tie to code**): what a build reaches by
name in a module (``sources.Symbols.symbols``, which a rebuild's reason names: ``lib/geometry.py:
_CACHE changed``) is kept in this process's memory alone (``_NAMED``), never written, as a short
digest of a small constant could be guessed.

A build asks the document before it runs a model's body (``build._previous``): the closure
made again now -- the script loaded, its modules digested, each input hashed again -- against
the one the document holds. The same key, in a document this engine wrote that reads whole, and
the body is not run: the document on disk is what it would make, and it is not written.
Otherwise the build runs, and its report names what changed (``changes``): ``../src/lib/arm.py
changed``, ``../STEP/gripper.step is missing``, ``arm64 became x86_64``.

A build's ``.xbf`` ends in its seal (``sealed``): a line after the document, which no reader reads,
naming the SHA-256 of the bytes before it. A file is taken only where its bytes are the ones its
seal names (``unsealed``), checked before any reader opens it: one byte changed on disk -- a bad
sync, a disk, a merge tool -- reads as other geometry with nothing amiss, or ends the process in
the kernel's reader, and the closure in its head would still say the model's key. Such a file,
or one with no seal, is built again and written whole.

Only the whole document is taken, never a part of it. OCCT's BinXCAF reader does not
give back the doubles it was given: it builds each direction and placement anew, and a
direction made again is normalized again, a rotation orthogonalized again, a unit in the
last place apart (a document read and saved is other bytes, and read and saved again,
other bytes again). A document holding a body's result read back would so drift from the
cold build's bytes, build after build. So what is written is always made from what bodies
made in this process, and a document read is never written: an edit after a restart runs
the model.

An explicit build with an older format in its closure is rebuilt from source. A saved document is read in
``FORMAT``: one of ``EARLIER`` is made that format, its closure the one it holds and its conversion recorded
(``document.upgraded``), and its file is rewritten so on its first read by the kernel, the one document a read writes
(``document.opened``); a file that cannot be written is left as it is, made that format in memory on each read. One
of any other format is refused. Its model's script writes either again, since the closure it holds names its format.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

SCHEMA = "cadgen.engine closure/4"
# Bumped deliberately, never by a release: when the document an engine writes, or what the
# key covers, changes. A document of another format is built again once (``build._previous``).
# xbf/2: the key covers the format alone of the engine, and no numpy; the closure holds no commit.
# xbf/3: the kinematics are AP242's alone: couplings as its couplers, motions' interpolation, no
# cadgen-only attribute, no gear pair.
# xbf/4: a function motion's samples are checked at every eighth of a step and held to half the tolerance there.
# xbf/5: files read by motion functions join the closure.
# xbf/6: the closure counts the build's animations, and a document with any is not taken.
# xbf/7: the build's animations are a record on the main label (``animations.record``); the closure counts none.
# xbf/8: the closure names the toolchain that built it (closure/2): the system and architecture join the key.
# xbf/9: native bd_materials physics and PbrProperties replace the cadgen material schema.
# closure/4: the inputs hold the code a body loads when it runs and the files the script's load read; a file
# counts by its bytes, whatever its size and times; a relative path holds the working folder it resolved against;
# a folder listed counts by its names.
# xbf/10: a part's key is libcad's canonical key, which no read moves, and libcad saves the file of the build's
# description and parts (packages/libcad/README.md, "Two rules for a part's key"); the build's file ends in its seal.
FORMAT = "xbf/10"
# The format before, which releases 0.8.1 to 0.11 wrote: the same document, its parts keyed by the rule of one read.
# A kernel's read makes one ``FORMAT`` (``document.upgraded``) and writes it over its file where it can
# (``document.opened``); libcad reads it as it is.
EARLIER = "xbf/9"
# The libraries a key covers: what decides the geometry and native material payload.
KEYED_LIBRARIES = ("build123d", "nanocct", "bd_materials", "threejs_materials")
# The keyed platform fields; the closure also records Python as information only.
KEYED_PLATFORM = ("system", "arch")
# The start of a closure's text: the schema first, so a head scan finds it.
_PREFIX = f'{{"schema":"{SCHEMA}",'.encode()
# How far into a document its main label's attributes are: right after the header.
_HEAD_BYTES = 1 << 20
# What a build's .xbf ends in (``sealed``): this, the SHA-256 of the bytes before it in hex, and a line's end.
SEAL = b"\ncadgen.engine sha256 "
SEALED = len(SEAL) + 64 + 1
# What ``unsealed`` says of a file whose seal does not name the bytes before it.
DAMAGED = "is damaged: its bytes are not those its build wrote"
# The library's distribution, whose release this code is.
DISTRIBUTION = "cad"
# The files that say what a script's environment is made of, as ``cad run`` reads them: a uv project's (its
# ``pyproject.toml``, its lock and its configuration) and a requirements file.
DEPENDENCY_FILES = ("pyproject.toml", "uv.lock", "uv.toml", "requirements.txt")
# What a build reaches by name in each module, by the key of the closure it is of (``manifest``): this process's
# alone, so a rebuild here names what changed in a module (``again``), and never written.
_NAMED: dict[str, dict[str, dict[str, str]]] = {}
_NAMED_HELD = 256


@functools.cache
def version() -> str:
    """The release declared beside this very code -- the library's (``cad``, the server's own
    release too: one release is one product) -- its source tree's ``pyproject.toml`` (stamped from
    ``VERSION`` by the release), else the ``.dist-info`` installed beside the package -- never the first
    ``cad`` metadata on the path, which can be another install's. ``0+unknown`` with neither.
    (``cad._internal.version`` says it so for every package; the engine imports nothing but itself.)"""
    import tomllib

    package = Path(__file__).resolve().parent.parent
    try:
        with (package.parent.parent / "pyproject.toml").open("rb") as handle:
            project = tomllib.load(handle).get("project") or {}
        if project.get("name") == DISTRIBUTION and project.get("version"):
            return str(project["version"])
    except (OSError, ValueError):
        pass
    found = []
    for metadata in package.parent.glob(f"{DISTRIBUTION}-*.dist-info"):
        try:
            found.append((metadata.stat().st_mtime_ns, metadata.name))
        except OSError:
            continue
    return max(found)[1][len(DISTRIBUTION) + 1:-len(".dist-info")] if found else "0+unknown"


@functools.cache
def _libraries() -> dict[str, str]:
    """The versions of what a model's body runs on beyond its own code and the engine's."""
    from importlib import metadata

    found = {}
    for shown, name in (("build123d", "build123d"), ("nanocct", "nanocct"), ("bd_materials", "bd_materials"),
                        ("threejs_materials", "threejs-materials")):
        try:
            found[shown] = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    return found


@functools.cache
def _engine() -> dict[str, str]:
    from cad._engine.model import _engine_version

    return {"release": f"cadgen {version()}", "format": FORMAT,
            "digest": hashlib.sha256(_engine_version().encode()).hexdigest()[:32]}


@functools.cache
def _platform() -> dict[str, str]:
    """The Python a body runs on and the machine it runs on: the system (``Darwin``, ``Linux``,
    ``Windows``) and the architecture (``arm64``, ``x86_64``, ``AMD64``), as ``platform`` names
    them. A worker runs the engine's own interpreter, so the engine and its workers say the same."""
    import platform

    return {"python": platform.python_version(), "system": platform.system(), "arch": platform.machine()}


def _digest(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    return hashlib.blake2b(text.encode(), digest_size=16).hexdigest()


def closure(keys: dict[str, tuple], name: str) -> list[str]:
    """The bodies a body is: itself and every body it called, once each, in order."""
    found: list[str] = []
    pending = [name]
    while pending:
        current = pending.pop()
        if current in found or current not in keys:
            continue
        found.append(current)
        pending.extend(reversed(keys[current][3]))
    return found


def _relative(path: str | None, folder: Path) -> str | None:
    if path is None:
        return None
    try:
        return Path(os.path.relpath(path, folder)).as_posix()
    except ValueError:  # another drive
        return Path(path).as_posix()


def absolute(path: str | None, folder: Path) -> str | None:
    """A closure's path as a file: relative to the document's folder."""
    return None if path is None else os.path.normpath(os.path.join(folder, path))


def bytes_digest(path: str | os.PathLike | None) -> str | None:
    """The SHA-256 of the bytes of the regular file at ``path``, or None where none can be read: opened without waiting
    (``O_NONBLOCK``: a pipe opens at once) and read only where the opened file is a regular one (never a pipe, a
    device such as ``/dev/zero``, a socket or a folder)."""
    import stat

    if path is None:
        return None
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        descriptor = os.open(path, flags)
    except (OSError, ValueError):
        return None
    found = hashlib.sha256()
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            return None
        if getattr(os, "O_NONBLOCK", 0) and hasattr(os, "set_blocking"):
            os.set_blocking(descriptor, True)
        while chunk := os.read(descriptor, 1 << 20):
            found.update(chunk)
    except OSError:
        return None
    finally:
        os.close(descriptor)
    return found.hexdigest()


def recorded_path(recorded: object, folder: Path | str) -> str | None:
    """A path a build record names, relative to ``folder`` (the document's), as an absolute path, judged on its text
    alone, never the disk: None for anything but a relative path of ``/`` separated segments -- one that is not text
    or is empty, holds a NUL, a ``\\`` or a ``:``, or begins with a ``/`` (an absolute path, a UNC ``//host/share``,
    a device ``//./``), whatever system wrote it. A record of this engine's names every file by such a path, a file on
    another drive by an absolute one, which no reader of a record takes."""
    if not isinstance(recorded, str) or not recorded or any(character in recorded for character in "\x00\\:") \
            or recorded.startswith("/"):
        return None
    return os.path.normpath(os.path.join(os.path.abspath(folder), *recorded.split("/")))


def contained(recorded: object, folder: Path | str, within: Path | str) -> str | None:
    """A path a build record names (``recorded_path``, relative to ``folder``) where it lies in the folder ``within`` (or is
    it), as this system compares paths, judged on its text alone; else None. What reads a record another computer
    wrote (a clone, ``cad inspect``, ``cad push``) touches no file of it before it is judged so: a record can name
    any path, ``/dev/zero`` or a file of the person's beside the project among them."""
    path = recorded_path(recorded, folder)
    if path is None:
        return None
    top = os.path.normcase(os.path.normpath(os.path.abspath(within)))
    try:
        return path if os.path.commonpath([os.path.normcase(path), top]) == top else None
    except ValueError:  # another drive
        return None


# The SHA-256 of the bytes each first-party module of this process was last compiled from, by its real path
# (``build._SourceOnlyLoader``, ``loaded``): a closure names the code that built, never the file as it is when the
# closure is written -- an edit saved while a build runs is the next build's.
_LOADED: dict[str, str] = {}


def loaded(path: str | os.PathLike, data: bytes) -> str:
    """The module at ``path`` compiled from ``data``: its digest, kept for the closures its builds write."""
    found = _LOADED[os.path.realpath(path)] = hashlib.sha256(data).hexdigest()
    return found


def compiled(path: str | os.PathLike, real: str | None = None) -> str | None:
    """The SHA-256 of the bytes the module at ``path`` was compiled from since the script was last loaded
    (``loaded``), or None where this process compiled none of it: the code a build holds in memory, by its bytes.
    ``real`` is ``path``'s real path, where the caller has it."""
    return _LOADED.get(os.path.realpath(path) if real is None else real)


def forget_loaded() -> None:
    """A script is about to be loaded afresh, its modules forgotten (``build.load_script``): so is what they were
    compiled from."""
    _LOADED.clear()


def built_digest(path: str | os.PathLike | None) -> str | None:
    """The SHA-256 of the bytes the module at ``path`` was compiled from in this process (``loaded``); of the file as
    it is now (``bytes_digest``) where it was not."""
    if path is None:
        return None
    return _LOADED.get(os.path.realpath(path)) or bytes_digest(path)


def _source(model: Any, folder: Path) -> dict[str, Any]:
    return {"kind": "script", "path": _relative(str(model.script), folder), "function": model.name,
            "sha256": built_digest(model.script)}


def dependencies(script: Path) -> list[Path]:
    """The files that say what ``script``'s environment is made of (``DEPENDENCY_FILES``), in its folder and each
    folder over it, up to the first that holds a ``pyproject.toml`` (its project's, as ``cad run`` finds one) or a
    ``.git`` (a checkout's root), never past the home folder or a disk's root."""
    home = Path(os.path.expanduser("~")).resolve()
    found: list[Path] = []
    at = Path(script).resolve().parent
    while True:
        found += [at / name for name in DEPENDENCY_FILES if (at / name).is_file()]
        if (at / "pyproject.toml").is_file() or (at / ".git").exists() or at == home or at.parent == at:
            return found
        at = at.parent


def _input(recipe: tuple, value: Any, folder: Path) -> list:
    """One input as the closure lists it: its kind, its path, the digest of what it held (a folder listed, of its
    names); the working folder a relative path resolved against, by its path."""
    kind = recipe[0]
    if kind == "folder":
        return [kind, _relative(value, folder)]
    if kind in ("file", "read", "list"):
        return [kind, _relative(recipe[1], folder), _value(kind, value)]
    return [kind, recipe[1], _relative(recipe[2], folder), recipe[3], _value(kind, value)]


def _value(kind: str, value: Any) -> str | None:
    if value is None:
        return None
    if kind == "file":
        return value[1]
    if kind == "font":
        return f"{value[1]}:{value[2][1]}"
    return value


def _recipe(row: list, folder: Path) -> tuple:
    kind = row[0]
    if kind == "folder":
        return (kind,)
    if kind in ("file", "read", "list"):
        return (kind, absolute(row[1], folder))
    return (kind, row[1], absolute(row[2], folder), row[3])


def manifest(keys: dict[str, tuple], name: str, folder: Path, model: Any, modules: dict[str, str],
             unkeyable: bool, symbols: dict[str, dict[str, str]] | None = None) -> dict[str, Any]:
    """The closure a model's document carries (see the module), its paths relative to
    ``folder``, the document's: ``keys`` the run's bodies (``memo``), ``name`` the model's
    body, ``modules`` and ``unkeyable`` its closure by file (``sources.Symbols.modules``);
    ``symbols``, what it reaches in each by name, is kept in memory by the record's key
    (``_NAMED``), never in the record."""
    from cad._engine.kernel import memo

    found = keys.get(name)
    keyed = found is not None and bool(found[2]) and not unkeyable
    inputs: list | None = None
    if found is not None:
        inputs = []
        for check, expected in found[1]:
            recipe = memo.recipe(check)
            if recipe is None:
                keyed = False  # bytes handed to an importer: no path a fresh process reads again
                continue
            row = _input(recipe, expected, folder)
            if row not in inputs:  # a child placed again holds its reads again
                inputs.append(row)
    record: dict[str, Any] = {
        "schema": SCHEMA, "engine": _engine(), "libs": _libraries(), "platform": _platform(),
        "environment": environment(), "source": _source(model, folder),
        "modules": sorted([_relative(path, folder), digest, built_digest(path)] for path, digest in modules.items()),
        "inputs": inputs,
        "dependencies": [[_relative(str(path), folder), bytes_digest(path)] for path in dependencies(model.script)],
        "bodies": len(closure(keys, name)) if found is not None else None}
    record["key"] = key(record) if keyed else None
    if record["key"] is not None:
        _NAMED[record["key"]] = _named(symbols or {}, folder)
        while len(_NAMED) > _NAMED_HELD:
            del _NAMED[next(iter(_NAMED))]
    return record


def _named(symbols: dict[str, dict[str, str]], folder: Path) -> dict[str, dict[str, str]]:
    """``symbols`` by each module's path relative to ``folder``, in order."""
    return {_relative(path, folder): dict(sorted(found.items()))
            for path, found in sorted(symbols.items(), key=lambda item: _relative(item[0], folder))}


def key(record: dict[str, Any]) -> str:
    """The digest a restart compares: the format, the libraries, the system and the architecture, what the
    environment holds beside the release's own packages (``environment``), and the code: the source's path
    and function, the modules' digests and the inputs. The release, Python version, engine's code digest, the
    byte SHA-256s and the dependencies are recorded but not keyed; the format moves when what an engine
    writes does."""
    libs = {name: record["libs"].get(name) for name in KEYED_LIBRARIES}
    platform = {name: record["platform"].get(name) for name in KEYED_PLATFORM}
    source = {name: record["source"].get(name) for name in ("kind", "path", "function")}
    return _digest([SCHEMA, record["engine"]["format"], libs, platform, record.get("environment"), source,
                    [list(row[:2]) for row in record["modules"]], record["inputs"]])


_ENVIRONMENT: list[str | None] = []
_REQUIRED = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")


def environment() -> str | None:
    """What this process's environment holds beside the release's own packages, by what the environment itself
    is named by (``cad._envs.extras.key``, less the release and what else names its base): a digest of its
    marker's ``spec`` -- the integrations, the requirements a run asked for (``--with``, a script's header,
    a project's lock), uv's options -- and ``local`` -- what each local package, requirements file and lock
    among them was when it was made --, with the version installed of each requirement the spec names. A
    package the model's code imports from it is no first-party code, so no walk reads it: an edit to a local
    one, or another version asked for, is another environment, and so another key. None for the base, and for
    an environment cad did not make (a person's own, whose packages are theirs to say). Read once a process:
    an environment is never changed once made."""
    if not _ENVIRONMENT:
        _ENVIRONMENT.append(_environment(_marker()))
    return _ENVIRONMENT[0]


def _marker() -> dict[str, Any] | None:
    """The marker of the environment this process runs in (``cad._state.places``), or None."""
    from cad._state import places

    return places._marker()


def _environment(marker: dict[str, Any] | None) -> str | None:
    spec = (marker or {}).get("spec")
    if not isinstance(spec, dict):
        return None
    from importlib import metadata

    versions: dict[str, str | None] = {}
    for requirement in spec.get("requirements") or ():
        named = _REQUIRED.match(str(requirement))
        if named is None or named.end() < len(str(requirement)) and str(requirement)[named.end()] in "/\\:":
            continue  # a path or a URL: its fingerprint says what it is
        try:
            versions[named.group()] = metadata.version(named.group())
        except Exception:  # noqa: BLE001 - a name that is no distribution here says nothing more
            versions[named.group()] = None
    text = json.dumps([spec, (marker or {}).get("local"), versions], ensure_ascii=True, sort_keys=True)
    return hashlib.blake2b(text.encode(), digest_size=8).hexdigest()


def text(record: dict[str, Any]) -> str:
    """A closure as the main label holds it: ASCII JSON, the schema first."""
    return json.dumps(record, ensure_ascii=True, separators=(",", ":"))


def again(record: dict[str, Any], model: Any, folder: Path, modules: dict[str, str],
          symbols: dict[str, dict[str, str]] | None = None) -> tuple[str, list[str]]:
    """The closure ``record`` names, made again now: its key, and what differs from the
    record, each said by name and its file by its absolute path (``/work/src/arm.py: WIDTH, plate changed``,
    ``/work/STEP/gripper.step is missing``). ``modules`` is the model's closure by file now, ``symbols`` what it reaches in
    each by name (a changed module names what changed in it where this process holds the names the
    record's build reached, ``_NAMED``; else the module alone)."""
    from cad._engine.kernel import memo

    now = {"schema": SCHEMA, "engine": _engine(), "libs": _libraries(), "platform": _platform(),
           "environment": environment(), "source": _source(model, folder),
           "modules": sorted([_relative(path, folder), digest] for path, digest in modules.items())}
    told = {name: record["source"].get(name) for name in ("kind", "path", "function")}
    changes: list[str] = []
    if record.get("schema") != SCHEMA:
        changes.append(f"what a model's key covers changed ({str(record.get('schema')).rpartition(' ')[2]} to "
                       f"{SCHEMA.rpartition(' ')[2]})")
    if now["engine"]["format"] != record["engine"].get("format"):
        changes.append(f"the xbf format changed ({record['engine'].get('format')} to {now['engine']['format']})")
    libs = {"was": dict(record["libs"]), "now": dict(now["libs"])}
    if "OCP" in libs["was"] and "nanocct" in libs["now"] and "nanocct" not in libs["was"]:
        changes.append(f"the kernel binding OCP {libs['was'].pop('OCP')} became nanocct {libs['now'].pop('nanocct')}")
    for name in sorted(set(libs["now"]) | set(libs["was"])):
        if libs["now"].get(name) != libs["was"].get(name):
            changes.append(f"{name} {libs['was'].get(name)} became {libs['now'].get(name)}")
    held_platform = record.get("platform") or {}
    for name in KEYED_PLATFORM:
        if now["platform"][name] != held_platform.get(name):
            changes.append(f"{held_platform.get(name)} became {now['platform'][name]}")
    if now["environment"] != record.get("environment"):
        changes.append("the packages of its environment changed")
    if {name: now["source"][name] for name in ("kind", "path", "function")} != told:
        source = now["source"]
        changes.append(f"the model is now {absolute(source['path'], folder)}::{source['function']}")
    held, current = {row[0]: row[1] for row in record["modules"]}, dict(map(tuple, now["modules"]))
    named, previously = _named(symbols or {}, folder), _NAMED.get(str(record.get("key")), {})
    for path in sorted(set(held) | set(current)):
        if path not in current:
            changes.append(f"{absolute(path, folder)} is no longer imported")
        elif path not in held:
            changes.append(f"{absolute(path, folder)} is new")
        elif held[path] != current[path]:
            was, now_named = previously.get(path), named.get(path, {})
            differ = [] if was is None else sorted(name for name in set(was) | set(now_named)
                                                   if was.get(name) != now_named.get(name))
            changes.append(f"{absolute(path, folder)}: {', '.join(differ)} changed" if differ
                           else f"{absolute(path, folder)} changed")
    inputs = []
    for row in record["inputs"] or []:
        if row[0] == "folder":  # where a relative path it named resolves now
            now_in = _relative(memo.recheck(("folder",)), folder)
            if now_in != row[1]:
                changes.append(f"the working folder its relative paths resolve in is {absolute(now_in, folder)}, "
                               f"not {absolute(row[1], folder)}")
            inputs.append([row[0], now_in])
            continue
        recipe = _recipe(row, folder)
        try:
            value = _value(row[0], memo.recheck(recipe))
        except Exception:  # noqa: BLE001 - a file it read that reads no more: missing
            value = None
        shown = (f"font {row[1]}" if row[0] == "font" else f"the folder {absolute(row[1], folder)}" if row[0] == "list"
                 else absolute(row[1], folder))
        if value != row[-1]:
            changes.append(f"{shown} is missing" if value is None else f"{shown} changed")
        inputs.append([*row[:-1], value])
    now["inputs"] = inputs if record["inputs"] is not None else None
    return key(now), changes


def recipe(record: dict[str, Any], folder: Path, within: Path | str | None = None) -> dict[str, Any] | None:
    """How to build again the document whose closure is ``record`` (its paths relative to ``folder``, the
    document's): its script and function, every file the record names -- the script, its modules, the files its build
    read and its dependency files -- each by its path here with the SHA-256 of its bytes as the build recorded it (None
    where the record holds none, as an earlier schema's does), and the command that builds it (``build``: ``cad build
    SCRIPT::MODEL``, its model the function the record names), quoted for this system's shell. Each path once as the
    record spells it, on every system alike: where names are compared without their case, two spellings of one file
    are two, for the reader to judge, never one taken for the other.
    Only what lies in ``within`` (``folder`` where none is given), by its text alone
    (``contained``); every other path it names is ``outside``, never touched: ``recorded``, as the record spells it,
    and ``path``, absolute where ``recorded_path`` makes one of it, else None; its script among them where it lies
    outside, ``script`` and ``build`` None then. None for a record of no script (a shape handed over).
    Nothing here reads a file."""
    import shlex
    import subprocess

    within = folder if within is None else within
    source = record.get("source") if isinstance(record.get("source"), dict) else {}
    if source.get("kind") != "script" or not isinstance(source.get("path"), str):
        return None
    script = contained(source["path"], folder, within)
    named: list[tuple[object, object]] = [(source["path"], source.get("sha256"))]
    for row in record.get("modules") or []:
        if isinstance(row, list) and row:
            named.append((row[0], row[2] if len(row) > 2 else None))
    for row in record.get("inputs") or []:
        if isinstance(row, list) and len(row) > 2 and row[0] in ("file", "read") and row[-1] is not None:
            named.append((row[1], row[2]))
    for row in record.get("dependencies") or []:
        if isinstance(row, list) and len(row) > 1:
            named.append((row[0], row[1]))
    files: list[dict[str, Any]] = []
    outside: list[dict[str, Any]] = []
    seen: set[str] = set()
    for recorded, sha256 in named:
        path = contained(recorded, folder, within)
        if path is None:
            shown = recorded if isinstance(recorded, str) else repr(recorded)
            if all(row["recorded"] != shown for row in outside):
                outside.append({"recorded": shown, "path": recorded_path(recorded, folder)})
        elif path not in seen:  # a file named twice, once; two spellings of one file are two (they collide)
            seen.add(path)
            files.append({"path": path, "sha256": sha256 if isinstance(sha256, str) else None})
    if script is None:
        return {"script": None, "function": source.get("function"), "files": files, "outside": outside, "build": None}
    function = source.get("function")
    target = f"{script}::{function}" if isinstance(function, str) and function else script
    quoted = subprocess.list2cmdline([target]) if os.name == "nt" else shlex.quote(target)
    return {"script": script, "function": function, "files": files, "outside": outside,
            "build": f"cad build {quoted}"}


def located(record: dict[str, Any], folder: Path) -> dict[str, Any]:
    """What a build's report says of its closure (``record``, its paths relative to ``folder``):
    its key, and its modules and inputs by absolute path -- what the engine's registry records."""
    inputs = []
    for row in record.get("inputs") or []:
        row = list(row)
        at = 1 if row[0] in ("file", "read", "list", "folder") else 2
        row[at] = absolute(row[at], folder)
        inputs.append(row)
    return {"key": record.get("key"), "modules": [[absolute(row[0], folder), row[1]] for row in record.get("modules") or []],
            "inputs": inputs}


def scan(path: Path) -> tuple[str | None, str | None]:
    """What wrote the document at ``path`` and the closure its main label holds, read from
    its head, where the main label's attributes are: ``(writer, closure text)``, each None
    where the head holds none. A first look only: a document is taken once it reads whole. The
    closure of whichever schema it holds -- an earlier engine's is what that document holds -- for
    a build takes only a document of this engine's format (``build._previous``)."""
    with open(path, "rb") as handle:
        return _head(handle.read(_HEAD_BYTES))


def _head(head: bytes, schema: str | None = None) -> tuple[str | None, str | None]:
    """``scan`` of a document's first bytes: its writer, and its closure, of ``schema`` where one
    is named."""
    import re

    writer = re.search(rb"cadgen\.engine xbf/[0-9]+ \(cadgen [ -~]{1,64}?\)", head)
    found = None
    schemas = "cadgen.engine closure/"  # every closure's schema starts so
    at = head.find(f'{{"schema":"{schema}",'.encode() if schema else f'{{"schema":"{schemas}'.encode())
    if at >= 0:
        end = head.find(b"\x00", at)  # an ASCII string's bytes end before the next attribute's
        tail = head[at:end if end >= 0 else len(head)].decode("ascii", "replace")
        try:
            value, length = json.JSONDecoder().raw_decode(tail)
            held = value.get("schema") if isinstance(value, dict) else None
            if held == schema or (schema is None and str(held).startswith(schemas)):
                found = tail[:length]
        except ValueError:
            found = None
    return (writer.group(0).decode() if writer else None, found)


def read_record(doc: Any) -> tuple[str | None, str | None]:
    """The writer and the closure a document read whole holds on its main label."""
    from cad._engine.document import CLOSURE_GUID, WRITER_GUID, _label_text

    return _label_text(doc.Main(), WRITER_GUID), _label_text(doc.Main(), CLOSURE_GUID)


def sealed(data: bytes) -> bytes:
    """A document's bytes as a build writes them: followed by its seal, the SHA-256 of the bytes before it."""
    return data + SEAL + hashlib.sha256(data).hexdigest().encode() + b"\n"


def unsealed(data: bytes) -> str | None:
    """Why ``data``, a file's bytes, are no document as a build sealed it (``sealed``): no seal ends them, or the
    bytes before the seal are not those it names. None where they are."""
    tail = data[-SEALED:]
    if len(data) <= SEALED or not tail.startswith(SEAL) or not tail.endswith(b"\n"):
        return "holds no seal of its bytes"
    if hashlib.sha256(memoryview(data)[:-SEALED]).hexdigest().encode() != tail[len(SEAL):-1]:
        return DAMAGED
    return None


def of(path: Path) -> dict[str, Any] | None:
    """The closure the xbf at ``path`` holds, or None."""
    _writer, found = scan(Path(path))
    return None if found is None else json.loads(found)
