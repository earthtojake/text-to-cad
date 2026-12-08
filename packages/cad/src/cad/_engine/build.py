"""A build: a script's models run, their results made documents, and the files they
declare written -- in this process, with the memo this process holds.

``build(script, functions)`` loads the script afresh (its own first-party modules
too: an edit anywhere in the model's code is read; one run's later calls reuse a load
whose files stand, ``_Load``), runs each model named, or every
model the script defines, in one memo run, and then, outside the run, makes each
result a document (``document.collect``), names its parts' elements from the run's
history, and writes its declared files in order, each exactly an export of the document
(``_outputs``): translated, compared with the file, and written only where it differs or is
missing -- those files and nothing else. Every model that ran writes its files: each target, and
then each child model its run ran, from the child's own document (its result as its body
returned it, its closure its own script's), once a build, its report under the target's
(``child_models``). A model whose body raises reports the error with the model's own
frames and leaves its files as they were: whatever it raises but its exit and an interrupt of the
process (``_own``).

What this process remembers between builds is in memory only: per part ``TShape``,
its element names and its geometry key, libcad's (``document.part_key``); per model, the bytes
of the document it last saved. A part a warm build hands back unchanged (the memo's hit is the
same object) is neither named nor keyed again, nor written for libcad again; a document whose
every part, placement, name and colour is what the last one held is not saved again; and any
other document is saved by libcad of its description (``document.saved_bytes``), which keeps the
model's document from its last save and patches it, only its changed prototypes made again.

Before a model's body runs or is replayed, its document is asked (``_previous``): one holding
the key the model has now is what the body would make, and the body is neither run nor
replayed. A warm worker asks its own record of the document it built or took; a fresh one, the
model's ``.xbf`` while it is the file the engine wrote -- every model alike, whatever other files it declares,
which play no part: a model taken still writes them, from the document taken (``_taken_outputs``).
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import json
import os
import signal
import sys
import threading
import time
import traceback
import warnings
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from typing import Any, Callable, Iterator

from cad._engine.ids import canonical, file_id

__all__ = ["BuildError", "Unsettled", "build", "import_script", "load_script"]

# What the library's aliases say of an earlier spelling (``cad.read_step is deprecated; use cad.step.read``,
# ``cadgen is deprecated; use cad``).
_DEPRECATED = r"cad(gen)?(\.[\w.]+)? is deprecated; use "

# The library's import names: its own, and ``cadgen``, its earlier one (an alias of it). A model's module
# is never named so (``load_script``).
LIBRARY_NAMES = frozenset({"cad", "cadgen"})


class BuildError(Exception):
    """A request the build cannot run: no such script, no such model."""


class Unsettled(BuildError):
    """A build its worker gives way on: an earlier load of the script there ran a top-level statement of one of its
    modules that acts beyond the module's names, and this load did not run it as it was (``sources.unsettled``). What
    it did -- a value stored on a library, a library's option set -- may remain in the worker, where a fresh process
    would not find it, so no model is built or taken there: the worker retires, the run builds in its own process,
    and the next run starts a fresh worker."""


class Unreadable(ValueError):
    """Bytes handed over as a document -- a shape's, an ``.xbf``'s the engine read -- that do not read as one
    (``held_source``): answered by this type."""


@dataclass
class _Written:
    signature: tuple
    # The xbf the model declares, if any: the path a source of its document names (``export.Source``).
    declared: Path | None
    # The document's bytes as libcad saved them of the build (``document.saved_bytes``), declared file or none: what its
    # exports are translated from (``held``).
    made: bytes | None = None
    # The build closure the file holds (``previous.manifest``, as text), or None.
    record: str | None = None
    # The tree the document was saved from.
    tree: Any = None
    # The document's bytes as taken from its ``.xbf`` (``_previous``): what it answers with.
    data: bytes | None = None
    # A model declaring an xbf: the document's xbf bytes as its build made them, before any export
    # (a mesh export leaves the shapes meshed, which a later serialisation would write too): what
    # its xbf is written from on every run.
    xbf: bytes | None = None
    # The parameters the document records (``parameters.record``, as text), or None: a model whose script
    # declares others now is built again, though its key stands (``_taken``).
    parameters: str | None = None
    # The description libcad saved ``made`` of (``document.saved_bytes``), its JSON, and the keys of the parts it names:
    # what the file's reader opens the same document of (``giving``). None for a document taken from its ``.xbf``.
    description: tuple[bytes, list[str]] | None = None


@dataclass
class _Named:
    """What a build made of one part ``TShape``: its element names, its geometry key, the
    shape the document holds of it; the functions its names come from, each with its
    skeleton then (``sources.skeleton``); a number that changes whenever its names do;
    the provenance of each feature its names hold; and the record of them its document's
    label holds, made once per folder the document is in (``provenance.record``)."""

    names: Any
    key: str
    shape: Any
    refs: dict[tuple[str, str], str | None]
    token: int
    features: dict[str, dict[str, Any]]
    recorded: tuple[str, str | None] | None = None


# Per part TShape, what a build made of it (``_Named``), the most recently used last.
_PARTS: "OrderedDict[Any, _Named]" = OrderedDict()
_PARTS_HELD = 1 << 16
_TOKENS = __import__("itertools").count(1)
# Per model: the document this process last wrote, kept to be patched by the next build,
# and each declared file as it left it.
_WRITTEN: dict[str, _Written] = {}
# Per model, the functions its last run in this process ran or replayed, apart from their
# arguments: a model calling one a verification found impure is not taken from its file.
_FAMILIES: dict[str, frozenset[str]] = {}


def _first_party_modules() -> list[str]:
    """The modules of the model's own a build loaded: each by its file, and a namespace package
    (a folder with no ``__init__.py``, which has no file) by its folders. Forgetting the package
    too is what imports its modules again: ``from lib import empennage`` takes the attribute a
    package still holds before it imports anything."""
    from cad._engine.kernel.trace import first_party_file

    return [name for name, module in list(sys.modules.items())
            if name != "__main__" and (first_party_file(getattr(module, "__file__", None) or "")
                                       or _first_party_namespace(module))]


def _uncached_said(call: str, count: int) -> str:
    """What a call a body ran uncached does to it, and the remedy (``retention.fallbacks``)."""
    times = f"{count} call{'' if count == 1 else 's'}"
    if call.startswith("OCCT's "):
        return (f"runs {call} uncached ({times}): it is never retained; use build123d's operation for it, "
                "or an engine reader (step.read, xbf.read, stl.read)")
    return (f"runs {call} uncached ({times}) on a shape no keyed call made (OCCT called past build123d, say): it is "
            "never retained; make that shape with build123d's operation, read it with an engine reader, or make it in "
            "a @memo function of values that returns it as made")


def _first_party_namespace(module: Any) -> bool:
    """Whether ``module`` is a namespace package of the model's own: a folder of it is under no
    library root (``trace._library_roots``), and none that is holds a module. A library's folder
    of none gives the package nothing to import: netgen's Linux wheel installs top-level ``lib/``
    and ``include/`` of CMake files and headers into site-packages, which a model's ``lib/`` spans."""
    if getattr(module, "__file__", None) is not None:
        return False
    try:
        folders = [Path(folder).resolve() for folder in getattr(module, "__path__", None) or ()]
    except (OSError, RuntimeError, TypeError):
        return False
    from cad._engine.kernel.trace import _library_roots

    roots = _library_roots()
    library = [folder for folder in folders if any(root == folder or root in folder.parents for root in roots)]
    return len(library) < len(folders) and not any(_holds_module(folder) for folder in library)


def _holds_module(folder: Path) -> bool:
    """Whether any file under ``folder`` is one Python imports (``importlib.machinery.all_suffixes``)."""
    suffixes = tuple(importlib.machinery.all_suffixes())
    return any(name.endswith(suffixes) for _here, _folders, names in os.walk(folder) for name in names)


def _source_code(loader: Any, fullname: str) -> Any:
    """A first-party module's code, compiled from the bytes on disk: what a closure names is the bytes
    compiled, not the file as it is later (``previous.loaded``), and a body that loads it while it runs is
    held to them (``memo.loaded_code``)."""
    from cad._engine import sources
    from cad._engine.previous import loaded

    path = loader.get_filename(fullname)
    data = loader.get_data(path)
    sources.effects(path, loaded(path, data), data)  # what its load does beyond its names, of the bytes it runs
    memo = sys.modules.get("cad._engine.kernel.memo")
    if memo is not None:
        memo.loaded_code(path)
    return compile(data, path, "exec", dont_inherit=True)


class _SourceOnlyLoader(importlib.machinery.SourceFileLoader):
    """A first-party module compiled from the bytes on disk, never from a ``.pyc``: CPython
    takes a ``__pycache__`` file as current by the source's whole-second mtime and its size,
    so two same-length edits inside one second -- an agent's edit loop -- would run the first
    edit's bytecode while the closure keys the second's source."""

    def get_code(self, fullname: str) -> Any:
        return _source_code(self, fullname)


def _every_loader_from_source() -> None:
    """A first-party module is compiled from its source however it is loaded: by the import system
    (``_FirstPartyFromSource``), and by a loader the model makes itself
    (``importlib.util.spec_from_file_location``, ``SourceFileLoader(...)``), which no finder sees and which
    would read a ``.pyc`` nobody can hold to its bytes. Python's own source loader is given that one rule,
    once a process; a library's module is loaded as ever."""
    loader = importlib.machinery.SourceFileLoader
    if getattr(loader.get_code, "__first_party_from_source__", False):
        return
    from cad._engine.kernel.trace import _library_roots, first_party_file

    _library_roots()  # the classifier's own imports, before any import asks it
    original = loader.get_code

    def get_code(self: Any, fullname: str) -> Any:
        try:
            first_party = first_party_file(self.get_filename(fullname))
        except Exception:  # noqa: BLE001 - a loader that cannot name its file is Python's to run
            first_party = False
        return _source_code(self, fullname) if first_party else original(self, fullname)

    get_code.__first_party_from_source__ = True  # type: ignore[attr-defined]
    loader.get_code = get_code  # type: ignore[method-assign]


class _FirstPartyFromSource(importlib.abc.MetaPathFinder):
    """Every first-party module (``trace.first_party_file``) through ``_SourceOnlyLoader``.
    Ask the remaining finders in their original order, including editable import hooks;
    returning their first spec also leaves library and native loader semantics intact."""

    def __init__(self) -> None:
        from cad._engine.kernel.trace import _library_roots, first_party_file

        _library_roots()  # finish classifier imports before this finder intercepts them
        self._first_party_file = first_party_file
        self._finding = threading.local()

    def find_spec(self, fullname: str, path: Any, target: Any = None) -> Any:
        finding = getattr(self._finding, "names", None)
        if finding is None:
            finding = self._finding.names = set()
        if fullname in finding:  # a finder that delegates through the import machinery again
            return None
        finding.add(fullname)
        try:
            finders = iter(tuple(sys.meta_path))
            for finder in finders:
                if finder is self:
                    break
            for finder in finders:
                method = getattr(finder, "find_spec", None)
                if method is None:  # Python 3.11 also admits legacy import finders
                    loader = finder.find_module(fullname, path)
                    spec = importlib.util.spec_from_loader(fullname, loader) if loader else None
                else:
                    spec = method(fullname, path, target)
                if spec is None:
                    continue
                if type(spec.loader) is importlib.machinery.SourceFileLoader and spec.origin:
                    if self._first_party_file(spec.origin):
                        spec.loader = _SourceOnlyLoader(spec.loader.name, spec.loader.path)
                return spec
            return None
        finally:
            finding.remove(fullname)


def _from_source() -> None:
    """The model's code runs from its source: no bytecode read or written for a first-party
    module (a library's is the interpreter's to cache: a worker's under the engine's own folder,
    ``places.bytecode``). One finder per process, ahead of the current import hooks."""
    _every_loader_from_source()
    finder = next((finder for finder in sys.meta_path if isinstance(finder, _FirstPartyFromSource)), None)
    if finder is None:
        sys.meta_path.insert(0, _FirstPartyFromSource())
    elif sys.meta_path[0] is not finder:
        sys.meta_path.remove(finder)
        sys.meta_path.insert(0, finder)


def _say(stage: str, *args: Any) -> None:
    """Say a stage of this process's build (``progress``: ``Progress.plan``, ``body``, ``named``,
    ``stage``, ``writing``) where it begins; nothing outside a build, and never a failure."""
    from cad._engine import progress

    said = progress.current()
    if said is None:
        return
    try:
        getattr(said, stage)(*args)
    except Exception:  # noqa: BLE001 - saying where a build is never fails it
        pass


def _plan_said(model: Any, plan: list) -> None:
    _say("plan", model, [str(target.path) for target in plan])


# What a loose script whose stem names another module is loaded as, before its stem (``load_script``).
SCRIPTS = "__cad_script__"


def _names_another(name: str, script: Path | None = None) -> bool:
    """Whether a loose script's stem names a module that is no model's: one imported still, once every module of
    the model's own is forgotten (the standard library's, an installed package's, one built into the interpreter),
    one of the standard library, or one the import system finds that is no ``.py`` file of a model's
    (``trace.first_party_file``: the script itself, whose folder is last on the search path, ``model.seat``, is one).
    A stem with a dot (``json.v2``) is asked by its first name, which no finding imports. Given the ``script``, a
    module found is another unless it is that file (``import_script``'s: no module of the kernel is imported to tell)."""
    top = name.partition(".")[0]
    if name in sys.modules or top in sys.modules or top in sys.builtin_module_names or top in sys.stdlib_module_names:
        return True
    try:
        spec = importlib.util.find_spec(top)
    except (ImportError, ValueError):
        return False
    origin = spec.origin if spec is not None and spec.has_location and spec.origin else ""
    if script is not None:
        return spec is not None and (not origin or Path(origin).resolve() != Path(script).resolve())
    from cad._engine.kernel.trace import first_party_file

    return spec is not None and not first_party_file(origin)


def load_script(script: Path) -> Any:
    """The script as a fresh module, after every first-party module a previous build loaded is
    forgotten: the model's code as it is on disk now, imported as Python imports it. Its
    folder is on the module search path, last (``model.seat``). A script inside a package
    (``model.module_of``) is imported by its dotted name (``proj.parts.model``), as ``python -m``
    imports it: its packages first, from their root, which the search path holds after it, so a
    relative import, a module beside it by its own name and the package by its name all
    resolve. A loose script is the module its stem names, unless that names another module -- the
    standard library's, an installed package's (``platform.py``, ``json.py``, ``build123d.py``) --,
    which it would stand for in this process: then it is ``SCRIPTS`` + its stem, and the module is the
    library's for every import, as in ``cad run``'s program. Every module of the model's own is
    compiled from its source on disk (``_from_source``): no bytecode is written or read. A script
    whose module would bear the library's own name (``cad.py``, a package folder named ``cad``) is
    refused: importing it would replace the library in the worker."""
    from cad._engine import previous

    _from_source()
    for name in _first_party_modules():
        sys.modules.pop(name, None)
    previous.forget_loaded()
    importlib.invalidate_caches()
    return _imported(script, source_only=True)


def import_script(script: Path) -> Any:
    """The script imported once, as ``load_script`` names it, by a program that calls its models and builds none
    itself (``cad build``'s: ``cad._internal.program``): its top level runs, and the block under ``if __name__ ==
    "__main__":`` does not, for it is no program's main module. Nothing is forgotten first and no module of the
    CAD kernel is imported to name it: the build loads the script again, in its worker (``load_script``)."""
    return _imported(script, source_only=False)


def _imported(script: Path, *, source_only: bool) -> Any:
    """The script's module, named and imported as ``load_script`` says; ``source_only``: compiled from its bytes on
    disk, as a build compiles every module of the model's own."""
    from cad._engine.model import module_of, seat

    name, package, root = module_of(script)
    if name.partition(".")[0] in LIBRARY_NAMES:
        top = name.partition(".")[0]
        raise BuildError(f"{script} would be imported as {name}, under the library's own name {top!r}: "
                         f"rename the {'folder ' + str(root / top) if package else 'script'}")
    seat(script, root)
    if package is not None:
        module = importlib.import_module(name)
        found = getattr(module, "__file__", None)
        if not found or Path(found).resolve() != Path(script).resolve():
            raise BuildError(f"{script} is module {name} of its package, but importing {name} finds {found}")
        return module
    if _names_another(name, None if source_only else script):
        # ``platform.py``, ``json.py``, ``build123d.py``: under its stem it would stand for that module in this
        # process, for every import of it after; ``cad run``'s program finds the script's folder last, so the
        # module is the library's there too.
        name = f"{SCRIPTS}.{name}"
    loader = _SourceOnlyLoader(name, str(script)) if source_only else None
    spec = importlib.util.spec_from_file_location(name, script, loader=loader)
    if spec is None or spec.loader is None:
        raise BuildError(f"cannot load {script}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


# The script a build is loading: its top level is the program's own, which the program's process ran as
# ``__main__``, where Python said its deprecations; its load here says them no second time (``_deprecations``).
_LOADING: list[Path] = []


def _loaded(script: Path) -> Any:
    """``load_script``, the script named as the one loading (``_LOADING``)."""
    _LOADING.append(script)
    try:
        return load_script(script)
    finally:
        _LOADING.pop()


@contextlib.contextmanager
def _deprecations() -> Iterator[None]:
    """A build or preview with each ``DeprecationWarning`` raised at a line of the model's own code -- a library's
    earlier spelling it calls (build123d's ``connect_to``, ``SortBy.LENGTH``) -- said on stderr once a build at that
    line, its file named as the library's own earlier spellings name it (``cad._compat.aliases``): Python says one
    only from ``__main__``, which the model's modules are not here. One raised at a library's line stays unsaid, as
    Python leaves it, and the filters the process was started with (``-W``, ``PYTHONWARNINGS``) decide alone."""
    if sys.warnoptions:
        yield
        return
    import linecache

    from cad._engine.kernel.trace import first_party_file

    said: set[tuple[str, int, str]] = set()
    with warnings.catch_warnings():
        show = warnings.showwarning

        def heard(message: Any, category: Any, filename: str, lineno: int, file: Any = None,
                  line: str | None = None) -> None:
            if not issubclass(category, DeprecationWarning):
                show(message, category, filename, lineno, file, line)
                return
            key = (filename, lineno, str(message))
            loading = bool(_LOADING) and Path(filename).resolve() == _LOADING[-1]
            if key in said or loading or not first_party_file(filename):
                return
            said.add(key)
            show(message, category, filename, lineno, file, linecache.getline(filename, lineno))

        warnings.showwarning = heard
        warnings.filterwarnings("always", category=DeprecationWarning)
        yield


# --- one load per run ---------------------------------------------------------------------------
#
# ``python model.py`` calling its models one after another sends one request per call, each loading
# the script again. Within one run (``run``: the calling process's token, ``api._run``) the worker
# serves the later calls from the load it kept, as the calling process itself loaded the script
# once: only a load that made no kernel call (its module holds no shape a run made) and started no
# program, connected to no process (what it took from one may be other at the next call), and only after
# a build that ran nothing (each model taken from its key: no body ran, so the module is as its
# import left it), while every file the load read -- each first-party module and its folder, and
# each file or folder the import opened or listed -- stands as the load found it, and the call comes
# in the environment the load ran in (a run is its caller's environment, ``worker.adopt``: a program
# that changes its own between two calls changes what an import of its script reads). Anything else
# loads again, as every build did: a later run, an edit, a verification, a build that ran a body.


@dataclass
class _Load:
    """A script's load kept for its run's later calls: the module and the models it defined, the
    first-party modules it imported, the parameters it declared (``parameters.recording``), every file it
    read by its bytes and every folder by its names (``_stands``), the environment it ran in, and the
    build's key resolution (``sources.Symbols``), made against that module."""

    key: tuple
    stats: dict[str, tuple | None]
    environment: dict[str, str]
    module: Any
    models: dict[str, Any]
    loaded: set[str]
    declared: list
    symbols: Any = None
    resolved: dict | None = None
    others: dict | None = None
    opened: dict | None = None
    opened_in: str | None = None
    listed: dict | None = None
    started: list | None = None


_LOAD: list[_Load] = []  # the one kept, if any
# The files a load opens or lists, heard while ``_HEARD`` is a list (``_heard``).
_HEARD: list[Any] = [None]
# Those of them the script's own code opened to read (``_opened``), and the thread that loads.
_OPENED: list[list[str]] = [[]]
_HEARD_BY: list[int] = [0]
_HEARING = ("open", "os.listdir", "os.scandir")
# The bits of an ``os.open`` flag that say how it opens its file: ``O_ACCMODE`` where the system names it (POSIX),
# the three modes' own where it does not (Windows, whose ``os`` has none).
_ACCESS = getattr(os, "O_ACCMODE", os.O_RDONLY | os.O_WRONLY | os.O_RDWR)
_HOOKED: list[bool] = []


def _heard(event: str, args: tuple) -> None:
    heard = _HEARD[0]
    if heard is None or event not in _HEARING or threading.get_ident() != _HEARD_BY[0]:
        return  # nothing loads, or another thread's own business (the worker's state, a page's read)
    path = args[0] if args else None
    if path is None:
        path = "."
    if isinstance(path, (str, bytes, os.PathLike)):
        try:
            heard.append(os.path.abspath(os.fsdecode(path)))
            if event == "open" and _reading(args):
                from cad._engine.kernel import memo

                if memo._model_asked():  # the script's own read, not the engine's of its sources
                    _OPENED[0].append(heard[-1])
                    if not memo._anchored(os.fsdecode(path)):
                        memo.load_relative()
        except (TypeError, ValueError):
            pass


def _reading(args: tuple) -> bool:
    """Whether an ``open`` audit event opens its file to read it."""
    mode = args[1] if len(args) > 1 else None
    if mode is None:
        flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
        return flags & _ACCESS != os.O_WRONLY
    return isinstance(mode, str) and ("r" in mode or "+" in mode)


def _opened(run: Any) -> dict[str, str | None]:
    """The files the load just made read, each with the SHA-256 of its bytes: those its own code opened (not a
    library's, not a ``.pyc``, not what is no regular file) and those it read through the engine or past it
    (``memo._Run.loading``). A value the load made of one is keyed by what it is where it has a canonical form (a
    parsed JSON); where it has none (a shape read from a STEP, a table), the body that reads it is held to the
    file (``model.BuildContext.loads``)."""
    from cad._engine import previous
    from cad._engine.kernel.trace import _library_roots

    roots = tuple(str(root) + os.sep for root in _library_roots())
    found: dict[str, str | None] = dict(run.loading)
    for path in dict.fromkeys(_OPENED[0]):
        if path in found or path.startswith(roots) or path.endswith(".pyc"):
            continue
        digest = previous.bytes_digest(path)
        if digest is not None:
            found[path] = digest
    return found


def _hear() -> None:
    """Hear what a load opens and lists (``_heard``): once a process, an audit hook that does
    nothing while no load is heard."""
    if not _HOOKED:
        sys.addaudithook(_heard)
        _HOOKED.append(True)


def _loaded_files(script: Path, heard: list[str]) -> list[str]:
    """Every file a load read: the script, each first-party module it imported and that
    module's folder (a module added beside it is a load's change), each namespace package's
    folders, and what it opened or listed."""
    files = {str(script), str(script.parent)}
    for name in _first_party_modules():
        module = sys.modules.get(name)
        file = getattr(module, "__file__", None)
        if file:
            files.update((file, os.path.dirname(file)))
        files.update(str(folder) for folder in getattr(module, "__path__", None) or ())
    # A library's files are not the model's: a load never imports a library again (it stays in
    # ``sys.modules``), so what one reads at its import is no change a load would see.
    from cad._engine.kernel.trace import _library_roots

    roots = tuple(str(root) + os.sep for root in _library_roots())
    files.update(path for path in heard if not path.startswith(roots) and "__pycache__" not in path)
    return sorted(files)


def _made(run: Any) -> tuple:
    """What a run has made so far: its calls and its trace's features."""
    return (tuple(run.tally.values()), len(run.trace.features), len(run.registered), len(run.transient))


def _kept_load(key: tuple) -> _Load | None:
    """The load kept for ``key``'s run, when every file it read stands as it found it and the
    environment is the one it ran in; taken, so a build that does not end as ``_keep_load`` keeps
    it leaves none kept."""
    if not _LOAD:
        return None
    kept = _LOAD.pop()
    if (kept.key != key or kept.environment != dict(os.environ)
            or any(_stands(path) != state for path, state in kept.stats.items())):
        return None
    return kept


def _model_traceback(error: BaseException) -> str:
    """The error with the model's own frames: those of its first-party files."""
    from cad._engine.kernel.trace import first_party_file

    frames = [frame for frame in traceback.extract_tb(error.__traceback__) if first_party_file(frame.filename)]
    lines = ["Traceback (the model's frames):\n"] + traceback.format_list(frames) if frames else []
    lines += traceback.format_exception_only(type(error), error)
    return "".join(lines).rstrip()


# The innermost frames a failed report keeps of its error (``_raised``): enough to find whose code raised it.
RAISED_FRAMES = 64


def _raised(error: BaseException) -> dict[str, Any]:
    """``raised``: a failed report's error as facts -- its type's name (a built-in's, or ``module.Name``) and its
    whole traceback's frames, innermost last (each ``{file, line, function}``, the file as Python has it). The
    error text keeps the model's frames alone (``_model_traceback``); these are every frame, the library's
    included, so whoever reads the report can tell a mistake in the library's code from the model's own
    (the server's ``analytics.told_signature``, which decides both a crash report and a page's Report Issue)."""
    kind = type(error)
    frames = [{"file": frame.filename, "line": int(frame.lineno or 0), "function": frame.name}
              for frame in traceback.extract_tb(error.__traceback__)]
    return {"type": kind.__qualname__ if kind.__module__ == "builtins" else f"{kind.__module__}.{kind.__qualname__}",
            "frames": frames[-RAISED_FRAMES:]}


# The interrupts (SIGINT) the process was sent while a build or preview ran on its main thread (``_hearing``).
_INTERRUPTED: list[int] = []


@contextlib.contextmanager
def _hearing() -> Iterator[None]:
    """A build or preview on the main thread with each interrupt (SIGINT) the process is sent noted
    (``_INTERRUPTED``) and handed on to the handler it had -- Python's raises the ``KeyboardInterrupt`` -- so
    ``_own`` tells an interrupt from a model's own ``raise KeyboardInterrupt``. Off the main thread no signal
    lands, and a handler that is no function (the signal ignored) raises nothing: there is nothing to hear."""
    before = signal.getsignal(signal.SIGINT) if threading.current_thread() is threading.main_thread() else None
    if not callable(before):
        yield
        return

    def heard(number: int, frame: Any) -> None:
        _INTERRUPTED.append(number)
        before(number, frame)

    _INTERRUPTED.clear()
    signal.signal(signal.SIGINT, heard)
    try:
        yield
    finally:
        _INTERRUPTED.clear()
        if signal.getsignal(signal.SIGINT) is heard:  # a handler the model's code set is left as it set it
            signal.signal(signal.SIGINT, before)


def _own(error: BaseException) -> bool:
    """Whether what the model's code raised -- its script's load, its body -- is its own error, which its report
    says with its frames (``_failed``) as ``python SCRIPT`` would: anything but its exit (``SystemExit``, carried to
    the run as its status) and an interrupt the process was sent as it ran (``_hearing``), which stops the build as
    it stops ``python SCRIPT``. A ``KeyboardInterrupt`` the code raised itself, or a ``BaseException``, is its own."""
    if isinstance(error, SystemExit):
        return False
    return not (isinstance(error, KeyboardInterrupt) and _INTERRUPTED
                and threading.current_thread() is threading.main_thread())


def _failed(error: BaseException) -> dict[str, Any]:
    """A failed report's error: the model's frames (``_model_traceback``), the error as facts (``_raised``) and
    the kernel call it was refused at (``_refused``)."""
    return {"error": _model_traceback(error), "raised": _raised(error), **_refused(error)}


def _output_failed(report: dict[str, Any], error: BaseException) -> None:
    """A file that cannot be written: the report's error, as facts (``_raised``) and its trace."""
    from cad._engine.atomic_replace import FolderRefused, WriteFailed
    from cad._engine.export import ExportRefused

    report["ok"] = False
    # A path refused by name (``atomic_replace``: ``unwritable``, ``FolderRefused``), and a write the system refused
    # as it was made (``WriteFailed``), is its one line; anything else is said with its type.
    report["error"] = (str(error) if isinstance(error, (ExportRefused, FolderRefused, WriteFailed))
                       else "".join(traceback.format_exception_only(type(error), error)).rstrip())
    report["raised"] = _raised(error)
    report["trace"] = traceback.format_exc()


def _refused(error: BaseException) -> dict[str, str]:
    """``failedAt``: the kernel call an OCCT exception was raised in (``memo.refused_call``),
    which the failure line names; nothing for any other error."""
    from cad._engine.kernel.memo import refused_call

    found = refused_call(error)
    return {"failedAt": found} if found else {}


@contextlib.contextmanager
def _as_the_run(argv: Any, umask: Any) -> Iterator[None]:
    """A build in a worker runs as its calling run would have run it: ``sys.argv`` is the run's (``argv``), never
    the worker's own command line, and files are made under the run's file mode mask (``umask``); both are the
    worker's again after. With neither (a build in the calling process itself) nothing is touched: they are the
    run's already."""
    before, mask = sys.argv, None
    if isinstance(argv, (list, tuple)) and all(isinstance(each, str) for each in argv):
        sys.argv = list(argv)
    if isinstance(umask, int) and not isinstance(umask, bool) and 0 <= umask <= 0o777:
        mask = os.umask(umask)
    try:
        yield
    finally:
        sys.argv = before
        if mask is not None:
            os.umask(mask)


def build(script: Path, functions: list[str] | None = None, *, log: Callable[[str], None] = lambda _line: None,
          cwd: Path | None = None, verify: bool = False, profile: bool = False,
          run: str | None = None, take: bool = False, argv: list[str] | None = None,
          umask: int | None = None) -> list[dict[str, Any]]:
    """Run a build, optionally profiling this execution in its worker (or explicit cold caller).

    The profile covers the whole request, including child models and output processing.
    Each top-level report carries that same request-wide profile, never a cached profile.
    ``run`` names the calling process's run: its later calls may be served from this one's load
    (``_Load``); None loads the script afresh. ``take``: the engine's build, whose fresh worker takes a model
    from its ``.xbf`` when the file is the one the engine wrote and holds the key the model has now (``_previous``).
    ``argv`` and ``umask``: the calling run's, where the build runs in another process (``_as_the_run``).
    """
    with _as_the_run(argv, umask), _hearing(), _deprecations():
        if not profile:
            return _build(script, functions, log=log, cwd=cwd, verify=verify, run_token=run, take=take)
        from cad._engine.profiling import Profile

        with Profile(project=Path(script).parent) as measured:
            reports = _build(script, functions, log=log, cwd=cwd, verify=verify, run_token=run, take=take)
        summary = measured.report()
        for report in reports:
            report["profile"] = summary
        return reports


def _build(script: Path, functions: list[str] | None = None, *, log: Callable[[str], None] = lambda _line: None,
          cwd: Path | None = None, verify: bool = False, run_token: str | None = None,
          take: bool = False) -> list[dict[str, Any]]:
    """Build the script's models (``functions``, or every model it defines); one report
    per model, holding those of the child models its run ran, each of which wrote its own
    files (``child_models``). Raises BuildError for a script or function that is not there;
    a body that raises is its model's report (``ok`` false, ``error`` the model's traceback).

    A script's models write what their decorators declare (``Model.plan``) and nothing else:
    a script takes no file flags (law 11). Every file shows the model as its joints place it: a
    pose or a part is the ``export`` verb's, never a build's.

    ``verify``: every body the memo would replay -- a model's, a ``@memo`` call's -- runs
    instead, and its fresh result is compared with the logged one; the report's
    ``verify`` names each body checked and how it went, and a function whose result
    differs runs on every call for the worker's life (``memo.always``)."""
    from cad._engine import parameters, previous
    from cad._engine.kernel import memo
    from cad._engine.model import _MODELS, BuildContext, models_in

    script = Path(script).resolve()
    if not script.is_file():
        raise BuildError(f"no script {script}")
    memo.install()
    shown = _shown(script, cwd)
    from cad._engine.kernel.trace import _library_roots

    # The deepest that holds it: on Windows a venv's site-packages lies inside its standard library's folder.
    library = max((root for root in _library_roots() if root in script.parents), key=lambda root: len(root.parts), default=None)
    if library is not None:
        # Never right for a model's own script: its edits, and its modules', would rebuild nothing.
        log(f"cad: {script} lies in a library folder, {library}: edits to it and to what it imports "
            "rebuild nothing; keep the project outside the interpreter's library folders")
    reports: list[dict[str, Any]] = []
    started = time.perf_counter()
    # Per target: the model, its result (None: it wrote nothing), its body's seconds, and the
    # models that ran as its children whose files the build writes, each with its result.
    results: list[tuple[Any, Any, float, list]] = []
    from cad._engine import reader

    # One reader process for the build's STEP reads (``reader``), gone when the build is.
    with memo.run(script, program=run_token, model=tuple(functions or ())) as run, BuildContext() as context, \
            reader.session():
        run.verify = verify
        _MODELS.clear()  # the models this build defines, known by name to what its replays ran
        load_key = (run_token, str(script), str(cwd), tuple(sys.argv))
        kept = _kept_load(load_key) if run_token and not verify else None
        fresh = None
        if kept is not None:
            from cad._engine.model import module_of, seat

            module = kept.module
            _MODELS.update(kept.models)
            seat(script, module_of(script)[2])
            context.loaded, context.symbols = kept.loaded, kept.symbols
            context.resolved, context.others = kept.resolved, kept.others
            context.declared, context.opened = kept.declared, kept.opened or {}
            context.opened_in, context.listed = kept.opened_in, kept.listed or {}
            context.started = kept.started or []
        else:
            _LOAD.clear()  # this load replaces the modules any kept one held
            made, heard = _made(run), []
            environment = dict(os.environ)  # the one the load runs in, before its import changes any
            _hear()
            _HEARD[0], _OPENED[0], _HEARD_BY[0] = heard, [], threading.get_ident()
            try:
                with warnings.catch_warnings():
                    if run_token:
                        # The program's own process imported this script and said each earlier spelling of the
                        # library's it spells (``cad._compat.aliases``): once a run, never again here, where
                        # each still counts as said.
                        warnings.filterwarnings("ignore", message=_DEPRECATED, category=FutureWarning)
                    from cad._engine.kernel.trace import first_party_file

                    # Each parameter the load declares, recorded with where its default is spelled
                    # (``parameters.param``): forgotten with the models, declared again by this load.
                    with parameters.recording(first_party_file) as declared_now:
                        module = _loaded(script)
                    context.declared = declared_now
            except BuildError:
                raise
            except BaseException as error:  # noqa: BLE001 - the model's own error, reported
                if not _own(error):
                    raise
                return [{"ok": False, "model": f"{shown}", **_failed(error)}]
            finally:
                _HEARD[0] = None
            context.loaded = set(_first_party_modules())
            if take:
                from cad._engine import sources

                left = sources.unsettled(script, sorted(context.loaded))
                if left is not None:
                    raise Unsettled(f"its worker ran top-level statements of {left} that this load does "
                                    "not run as they were, and what they did may remain there: the next run starts "
                                    "a fresh one")
            context.opened, context.opened_in, context.listed = _opened(run), run.loaded_in, dict(run.listing)
            context.started = list(run.starting)
            if run_token and not verify and _made(run) == made and not context.started:
                stats = {path: _stands(path) for path in _loaded_files(script, heard)}
                sources = [getattr(sys.modules.get(name), "__file__", None) for name in context.loaded]
                # A module edited while it loaded: the file is no longer the bytes the load compiled, so the
                # load is not kept.
                if all(stats.get(file) == ("file", previous.built_digest(file)) for file in sources if file):
                    fresh = _Load(load_key, stats, environment, module, dict(_MODELS), context.loaded,
                                  context.declared, opened=context.opened, opened_in=context.opened_in,
                                  listed=context.listed, started=context.started)
        loaded = time.perf_counter()
        context.base = script.parent
        context.script = script
        models = models_in(vars(module), script)
        if functions:
            by_name = {model.name: model for model in models}
            missing = [name for name in functions if name not in by_name]
            if missing:
                raise BuildError(f"{script} defines no model {', '.join(missing)}"
                                 + (f"; it defines {', '.join(by_name)}" if by_name else "; it defines none"))
            models = [by_name[name] for name in functions]
        elif not models:
            from cad._engine.model import Memo

            marked = [value.name for value in vars(module).values()
                      if isinstance(value, Memo) and value.script == script]
            raise BuildError(f"{script} defines no model" + (
                f"; {', '.join(marked)} {'is a @memo function' if len(marked) == 1 else 'are @memo functions'}: "
                "a model calls it, and it writes no file" if marked else ""))
        # Every model that runs writes its files once a build: a target its own, and a child
        # those of the first target whose run ran it.
        written = {f"{model.script}::{model.name}" for model in models}

        def ran(model: Any, before: set[str]) -> list:
            found = []
            for child, made in context.children(model, run, before):
                if f"{child.script}::{child.name}" not in written:
                    written.add(f"{child.script}::{child.name}")
                    found.append((child, made))
            return found

        for model in models:
            body_started = time.perf_counter()
            tally = dict(run.tally)
            keys_before = context.key_seconds
            run.reads.clear()
            run.unread.clear()
            run.unsourced.clear()
            run.started.clear()
            run.bypassed.clear()
            try:
                if verify:
                    verdict, previous_report = {"used": False, "reason": "verifying"}, None
                else:
                    verdict, previous_report = _previous(model, context, shown, take)
            except Exception as error:  # noqa: BLE001 - a take never fails a build: the body runs
                verdict, previous_report = {"used": False, "reason": f"the take failed: {error}"}, None
            if previous_report is not None:
                timings = previous_report["timings"]
                timings["load"] = round(loaded - started, 4)
                timings["total"] = round(sum(value for name, value in timings.items() if name != "total"), 4)
                reports.append(previous_report)
                results.append((model, None, 0.0, []))
                continue
            verdict["seconds"] = round(time.perf_counter() - body_started, 4)
            body_started = time.perf_counter()
            before = set(run.statuses)
            context.called = {}
            _plan_said(model, model.plan())
            _say("body", model)
            try:
                result = context.root(model)
            except BaseException as error:  # noqa: BLE001 - the model's own error, reported
                if not _own(error):
                    raise
                reports.append({"ok": False, "model": f"{shown}::{model.name}", "id": model.id, **_failed(error)})
                # A child that ran before the error writes its files all the same.
                results.append((model, None, 0.0, ran(model, before)))
                continue
            body = time.perf_counter() - body_started
            calls = {name: run.tally[name] - tally.get(name, 0) for name in run.tally}
            results.append((model, result, body, ran(model, before)))
            # What the bodies' keys cost (inside ``body``) and the modules each body's key
            # took by their bytes, with why.
            retention = {"keys": round(context.key_seconds - keys_before, 4),
                         "fallbacks": {name: list(reasons) for name, reasons in context.fallbacks.items()
                                       if name == model.identity or name in context.timings}}
            # The files each body this model ran or replayed read itself, its inputs by their
            # bytes; and one it read that is no regular file, which keeps it running: say which.
            retention["reads"] = {}
            for table, into in ((run.reads, None), (run.unread, "fallbacks")):
                for body_name, paths in table.items():
                    body_script, _, function = body_name.rpartition("::")
                    identity = f"{Path(body_script).name}::{function}"
                    shown_paths = [os.path.abspath(path) for path in paths]
                    if into is None:
                        retention["reads"][identity] = shown_paths
                    else:
                        retention["fallbacks"].setdefault(identity, []).extend(
                            f"reads {path}, not a regular file: it runs on every build" for path in shown_paths)
            # Code a body ran from bytes nobody read as it ran (``memo._hold_code``): no key holds it.
            for body_name, paths in run.unsourced.items():
                body_script, _, function = body_name.rpartition("::")
                retention["fallbacks"].setdefault(f"{Path(body_script).name}::{function}", []).extend(
                    f"runs code of {os.path.abspath(path)}, compiled from bytes that were "
                    "not read as it ran: it has no key, and runs on every build" for path in paths)
            # A process a body, or the load it is held to, started or connected to (``memo._start_heard``), or what a
            # thread it started took in (``memo._took``): no key holds it. Each is said with why.
            for body_name, said in run.started.items():
                body_script, _, function = body_name.rpartition("::")
                retention["fallbacks"].setdefault(f"{Path(body_script).name}::{function}", []).extend(
                    f"{what}, so it runs on every build" for what in said)
            # A file read past the engine's readers (``memo._bypassed``): the call, which keeps
            # the body running, and the reader that would key it.
            for body_name, reads in run.bypassed.items():
                body_script, _, function = body_name.rpartition("::")
                retention["fallbacks"].setdefault(f"{Path(body_script).name}::{function}", []).extend(
                    f"reads {os.path.abspath(path) if path else 'a file'} through {call}: "
                    "its body is never retained (any edit runs it whole); use step.read/xbf.read/stl.read" for call, path in reads)
            # Each call a body ran uncached (``memo._ran_uncached``), which keeps it from being retained:
            # an OCCT maker no key names, or a build123d call given what no keyed call made.
            for body_name, counts in run.uncached.items():
                body_script, _, function = body_name.rpartition("::")
                retention["fallbacks"].setdefault(f"{Path(body_script).name}::{function}", []).extend(
                    _uncached_said(call, count) for call, count in sorted(counts.items()))
            reports.append({"ok": True, "model": f"{shown}::{model.name}", "memo": calls, "retention": retention,
                            "children": {name: round(seconds, 4) for name, seconds in context.timings.items()
                                         if name != model.identity},
                            "bodies": _statuses(run, f"{model.script}::{model.name}"), "cache": verdict})
            if verify:
                reports[-1]["verify"] = _verified(run, f"{model.script}::{model.name}")
            _FAMILIES[f"{model.script}::{model.name}"] = frozenset(
                _family(body) for body in previous.closure(run.keys, f"{model.script}::{model.name}"))
            context.timings.clear()
    load_seconds = loaded - started
    for report, (model, result, body, children) in zip(reports, results):
        report["id"] = model.id
        report["source"] = model.source
        if result is not None:
            report["timings"] = {"load": round(load_seconds, 4), "body": round(body, 4)}
            _written(model, result, run, report, log, model.plan(), context)
        elif report.get("ok") and (report.get("cache") or {}).get("used"):
            # Taken from its key, nothing run: its declared files are exports of the document taken.
            _unsaved(model, report)
            try:
                _taken_outputs(model, report, log)
            except Exception as error:  # noqa: BLE001 - a file that cannot be written is the build's error
                _output_failed(report, error)
        # Each child that ran writes the files it declares, from its own document, after its
        # target's: its report is the target's, under its identity (``child_models``).
        for child, made in children:
            identity = f"{_shown(child.script, cwd)}::{child.name}"
            row = report.setdefault("child_models", {})[identity] = {"ok": True, "timings": {}}
            _written(child, made, run, row, log, child.plan(), context)
            if not row["ok"]:
                report["ok"] = False
                report.setdefault("error", f"{identity}: {row['error']}")
                if "raised" in row:
                    report.setdefault("raised", row["raised"])
    _keep_load(kept or fresh, reports, context)
    return reports


def preview(script: Path, name: str, values: dict[str, Any], *, cwd: Path | None = None,
            digest: str | None = None, argv: list[str] | None = None, umask: int | None = None,
            described: list[tuple[bytes, list[str]]] | None = None) -> tuple[dict[str, Any], bytes]:
    """``_preview`` as the run that last built the model would have run it (``_as_the_run``)."""
    with _as_the_run(argv, umask), _hearing(), _deprecations():
        return _preview(script, name, values, cwd=cwd, digest=digest, described=described)


def _preview(script: Path, name: str, values: dict[str, Any], *, cwd: Path | None = None,
             digest: str | None = None,
             described: list[tuple[bytes, list[str]]] | None = None) -> tuple[dict[str, Any], bytes]:
    """Model ``name`` of ``script`` at other values of the parameters its script declares (``values``, which the
    daemon checked against its last run's declarations): a page's preview. The script is loaded as a build
    loads it, but with ``param`` returning those values in place of the defaults (``parameters.recording``'s
    ``values``), from bytes of the digest the last run recorded (``digest``: else ``script_changed``), and the
    one model is built in a run of the worker's memo (``memo.run``): every kernel call keyed by its inputs, so
    a value tried before, and every stage the values do not reach, is a hit. Nothing a build keeps is touched:
    no file is written (no declared xbf, no export), no document is kept (``_WRITTEN``), no load
    is kept for a run (``_LOAD`` is dropped, as any fresh load drops it), no closure is made and nothing is
    taken from an ``.xbf``; the report is the answer alone. Answered ``{"ok", "structure", "xbf", "timings",
    "memo"}`` with the previewed document as an ``.xbf``'s bytes after the line (``xbf``: their size), which its
    page reads -- saved as a build saves its own (``document.saved_bytes``), never written -- or
    ``{"ok": false, "error", ...}``, the model's own error at those values, and no bytes. ``described``, where given,
    is told the description the ``.xbf`` was saved of and the keys of the parts it names (``saved_bytes``)."""
    from cad._engine import document, parameters, reader
    from cad._engine.export import structure_of
    from cad._engine.kernel import memo
    from cad._engine.kernel.trace import first_party_file
    from cad._engine.model import _MODELS, BuildContext, models_in

    script = Path(script).resolve()
    if not script.is_file():
        raise BuildError(f"no script {script}")
    memo.install()
    shown = _shown(script, cwd)
    started = time.perf_counter()
    with memo.run(script, model=("preview", name)) as run, BuildContext() as context, reader.session():
        _MODELS.clear()
        _LOAD.clear()  # its modules are about to be replaced: a run's next call loads again
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message=_DEPRECATED, category=FutureWarning)
                with parameters.recording(first_party_file, values=values, script=canonical(script)) as declared:
                    module = _loaded(script)
        except BuildError:
            raise
        except BaseException as error:  # noqa: BLE001 - the model's own error at those values, answered
            if not _own(error):
                raise
            return {"ok": False, "model": shown, **_failed(error)}, b""
        parameters.previewed(declared, values, canonical(script), digest)
        context.declared = declared
        context.loaded = set(_first_party_modules())
        context.base, context.script = script.parent, script
        context.preview = json.dumps(sorted(values.items()), separators=(",", ":"))
        loaded = time.perf_counter()
        model = next((found for found in models_in(vars(module), script) if found.name == name), None)
        if model is None:
            raise BuildError(f"{script} defines no model {name}")
        try:
            result = context.root(model)
        except BaseException as error:  # noqa: BLE001 - the model's own error at those values, answered
            if not _own(error):
                raise
            return {"ok": False, "model": f"{shown}::{model.name}", **_failed(error)}, b""
        body = time.perf_counter()
        report: dict[str, Any] = {"timings": {"load": round(loaded - started, 4), "body": round(body - loaded, 4)}}
        tree, _tokens = _tree(model, result, run, report, context, None, closure=False)
        structure = structure_of(tree, None)
        clock = time.perf_counter()
        made = document.saved_bytes(tree, f"{model.name} (preview)", described=described)
        report["timings"]["xbf"] = round(time.perf_counter() - clock, 4)
        report["timings"]["total"] = round(time.perf_counter() - started, 4)
        return {"ok": True, "model": f"{shown}::{model.name}", "structure": structure, "xbf": len(made),
                "timings": report["timings"], "memo": dict(run.tally)}, made


def _keep_load(load: _Load | None, reports: list[dict[str, Any]], context: Any) -> None:
    """Keep the build's load for its run's next call when the build ran nothing: every model
    taken from its key (``_previous``), so no body touched the module (``_Load``)."""
    _LOAD.clear()
    if load is None or not reports or not all(
            report.get("ok") and (report.get("cache") or {}).get("used") for report in reports):
        return
    load.symbols, load.resolved, load.others = context.symbols, context.resolved, context.others
    _LOAD.append(load)


def _unsaved(model: Any, report: dict[str, Any]) -> None:
    """A function with file decorators alone saves no ``.xbf``: its report says so once a build (``warnings``), as its
    run's lines do (``said.describe``), since no restart of the engine finds its document."""
    if model.xbf is None:
        report.setdefault("warnings", []).append(
            f"{model.name} saves no .xbf (no @xbf): once its worker is gone, its next run builds it again "
            "from scratch; add @xbf to save it")


def _written(model: Any, result: Any, run: Any, report: dict[str, Any], log: Callable[[str], None], plan: list,
             context: Any) -> None:
    """``_finish``, a file that cannot be written its model's error."""
    _unsaved(model, report)
    try:
        _finish(model, result, run, report, log, plan, context)
    except Exception as error:  # noqa: BLE001 - a file that cannot be written is the build's error
        _output_failed(report, error)


def _shown(script: Path, cwd: Path | None) -> str:
    """A path relative to ``cwd`` (the working folder by default), with ``/`` on every platform as
    the closure spells one, or whole where none can be: on Windows, a path on another drive than
    the folder's."""
    try:
        return Path(os.path.relpath(script, cwd or Path.cwd())).as_posix()
    except ValueError:
        return str(script)


def _finish(model: Any, result: Any, run: Any, report: dict[str, Any], log: Callable[[str], None],
            plan: list | None = None, context: Any = None) -> None:
    timings = report["timings"]
    plan = plan if plan is not None else model.plan()
    targets = [(target.kind, target.path) for target in plan]
    _plan_said(model, plan)
    xbf = next((path for kind, path in targets if kind == "xbf"), None)
    tree, tokens = _tree(model, result, run, report, context, xbf)
    signature = (_signature(tree), tuple(tokens), tree.closure, tree.parameters)
    # What the tree holds at a glance, which the daemon says against the last build (``delta``).
    clock = time.perf_counter()
    from cad._engine.delta import facts

    report["facts"] = facts(tree, f"{model.script}::{model.name}", signature)
    timings["facts"] = round(time.perf_counter() - clock, 4)
    _write(model, plan, tree, signature, report, log)
    timings["total"] = round(sum(value for name, value in timings.items() if name != "total"), 4)


def _tree(model: Any, result: Any, run: Any, report: dict[str, Any], context: Any, xbf: Any,
          closure: bool = True) -> tuple[Any, list]:
    """A model's result as the document's tree (``document.collect``): its joints harvested (kept beside the
    body's run), its closure (``closure``: a preview's tree has none) and the parameters its script declares
    recorded, every part named and keyed (``_PARTS``) and given the record of what made its elements
    (``provenance.record``: a preview's parts have none), and parts of one geometry merged. The tree and each
    part's naming token."""
    from cad._engine import document

    timings = report["timings"]
    _say("named", model.name)
    clock = time.perf_counter()
    from cad._engine.kernel import memo

    # The files the motions' functions open while they are sampled (``memo.listened``) are the
    # model's inputs, as its bodies' are: its closure holds them, so an edit of one is a change
    # the document's key sees.
    name = f"{model.script}::{model.name}"
    made_of: list = []

    def harvested(signature: tuple) -> Any:
        # The harvest made of this very result before (a replay of the body's run whose harvest
        # was kept, and the files its functions read unchanged): not sampled again.
        made_of.append(signature)
        found = memo.harvest_of(run, name, signature)
        if found is None:
            return None
        made_of.append(found[1])
        return found[0]

    with memo.motion_reads() as reads:
        tree = document.collect(result, model.name, harvested)
    checks, keyed = (made_of[1], True) if tree.reused else (reads.checks, reads.keyed)
    if not tree.reused and made_of:
        memo.keep_harvest(run, name, made_of[0], tree.harvest, checks, keyed)
    if tree.mechanism is not None or tree.animations is not None:
        report["harvest"] = "reused" if tree.reused else "run"
        cache = report.get("cache")
        if tree.reused and isinstance(cache, dict) and cache.get("reason"):
            cache["reason"] += "; the harvest reused"
    if checks or not keyed:
        found = run.keys.get(name)
        if found is not None:
            run.keys[name] = (found[0], [*found[1], *checks], found[2] and keyed, found[3])
    if context is not None and closure:
        from cad._engine import previous

        modules, unkeyable = context.modules(model)
        folder = Path(xbf).parent if xbf is not None else model.script.parent
        made = previous.manifest(run.keys, f"{model.script}::{model.name}", folder, model, modules, unkeyable,
                                 context.named(model))
        tree.closure = previous.text(made)
        report["closure"] = previous.located(made, folder)
        report["bound"] = context.bound(model)
    if context is not None:
        # The parameters its script declares (``parameters``): the document records what they are, the
        # report says where each is in the code, which the engine keeps in memory and never writes.
        from cad._engine import parameters

        report["parameters"] = context.parameters(model)
        tree.parameters = parameters.record(report["parameters"])
    timings["collect"] = round(time.perf_counter() - clock, 4)
    # What the joints' harvest found inconsistent: said, and the document written all the same.
    if tree.mechanism is not None and tree.mechanism.warnings:
        report["kinematics"] = {"warnings": list(tree.mechanism.warnings)}
    clock = time.perf_counter()
    named = 0
    skeletons: dict[str, dict[str, str]] = {}
    tokens = []
    from cad._engine import provenance

    folder = (Path(xbf).parent if xbf is not None else model.script.parent).resolve()
    for part in tree.parts:
        tshape = part.shape.TShape()
        cached = _PARTS.get(tshape)
        if cached is None:
            names, features, refs = _names(run, part)
            written_shape = document.direct(part.shape)
            cached = _PARTS[tshape] = _Named(names, document.part_key(written_shape), written_shape, refs,
                                              next(_TOKENS), features)
            named += 1
            while len(_PARTS) > _PARTS_HELD:
                _PARTS.popitem(last=False)
        else:
            _PARTS.move_to_end(tshape)
            if not _current(cached.refs, skeletons):
                # The same shape, but the code its names come from now names it otherwise
                # (a variable or a function renamed, an assignment added): named again.
                names, features, refs = _names(run, part)
                if names != cached.names:
                    cached.names, cached.token = names, next(_TOKENS)
                cached.refs, cached.features, cached.recorded = refs, features, None
                named += 1
        part.names, part.key, part.shape = cached.names, cached.key, cached.shape
        if closure:
            # What made its elements, beside their names: made again only for a part named again, or a
            # document in another folder (its files are relative to the document's).
            if cached.recorded is None or cached.recorded[0] != str(folder):
                cached.recorded = (str(folder), provenance.record(
                    cached.key, cached.features, (cached.names or {}).get("table") or {}, folder))
            part.provenance = cached.recorded[1]
        tokens.append(cached.token)
    document.merge(tree)
    timings["names"] = round(time.perf_counter() - clock, 4)
    report["parts"] = len(tree.parts)
    report["named"] = named
    return tree, tokens


def _write(model: Any, plan: list, tree: Any, signature: tuple, report: dict[str, Any],
           log: Callable[[str], None]) -> None:
    """The model's document, saved by libcad of the build's description and parts (``document.saved_bytes``) -- saved
    again only when it changed: a build always leaves its document's bytes in memory, for the exports asked of it
    later -- then its declared files, each an export of it (``_outputs``). libcad keeps the parts this process still
    names, and lets go of the rest (``document.keep_parts``)."""
    from cad._engine import document, previous

    timings = report["timings"]
    key = f"{model.script}::{model.name}"
    remembered = _WRITTEN.get(key)
    xbf = next((target.path for target in plan if target.kind == "xbf"), None)
    if remembered is not None and remembered.signature == signature and remembered.made is not None:
        data, made_from, described = remembered.made, remembered.tree, remembered.description
    else:
        clock = time.perf_counter()
        _say("stage", "document")
        remade: list[int] = []
        said: list[tuple[bytes, list[str]]] = []
        data = document.saved_bytes(tree, Path(xbf).stem if xbf is not None else model.name, remade, said)
        data = previous.sealed(data)  # what a take of its file checks first (``_taken``)
        described = said[0]
        timings["document"] = round(time.perf_counter() - clock, 4)
        # How many prototypes' labels libcad made: every one where it made the document whole (``patched`` false).
        report["converted"] = {"prototypes": len(tree.order), "converted": remade[0], "patched": remade[0] < len(tree.order)}
        made_from = tree
    sources: list[Any] = []

    def source() -> Any:
        if not sources:
            from cad._engine.export import Held

            sources.append(Held(data, model.name))  # read by the kernel only for a file libcad does not write
        return sources[0]

    _outputs(plan, report, log, lambda path: document.write_bytes(path, data, made_from), source)
    _WRITTEN[key] = _Written(signature, xbf, data, tree.closure, made_from, xbf=data if xbf is not None else None,
                             parameters=tree.parameters, description=described)
    document.keep_parts(part.key for written in _WRITTEN.values() if written.tree is not None
                        for part in written.tree.parts if part.key)
    report["id"] = model.id
    report["source"] = model.source


def _outputs(plan: list, report: dict[str, Any], log: Callable[[str], None],
             save: Callable[[Path], tuple[bool, int]], source: Callable[[], Any]) -> None:
    """A model's declared files, each exactly an export of its document appended to the run: the xbf
    first (``save``: the document's own bytes), then each derived file translated from the document (``source``:
    ``export.translate``) -- every one landed only where the file does not hold its bytes already
    (``atomic_replace.put``), as ``cad export`` writes. Nothing remembers what was written: every
    run that reaches a declared file translates it and compares, so a file someone deleted or edited
    is written again from the document, and one nobody touched keeps its bytes and its time. The
    report's ``files``: each file's kind, whether it was written, the seconds and its bytes -- what the run
    says of each, once, under its model's line (``said.files``), so ``log`` hears no file of a model that
    is written whole. A model whose writing fails has no such report: ``log`` then hears each file that
    landed, which is on the disk whatever the run says after.

    No file lands before each folder is known to take its file: a path no file can be written at is refused first
    (``unwritable``), and a derived file in a folder that takes no new one (read-only, ``refusing``) is made aside and
    compared first, so one that would change there, or is new, fails the build with every file as it was. A derived
    file that fails as it is written lets the others land, then fails the build."""
    import tempfile

    from cad._engine import export
    from cad._engine.atomic_replace import FolderRefused, refused_folder, refusing, same_bytes, unwritable

    for target in plan:  # a path no file can be written at, refused before any file lands
        why = unwritable(target.path)
        if why:
            raise export.ExportRefused(why)
    order = sorted(plan, key=lambda target: target.kind != "xbf")
    judged: dict[str, tuple[bool, int, float]] = {}  # each file in a folder that takes no new one: its bytes there
    for target in order:
        if not refusing(target.path):
            continue
        clock = time.perf_counter()
        if target.kind == "xbf":
            fresh, size = save(target.path)  # compared there, never written: a changed one refused (``put``)
        else:
            with tempfile.TemporaryDirectory(prefix="cad-") as aside:
                made = Path(aside) / Path(target.path).name
                size = export.translate(source(), target.kind, made, target.tolerance, log, target.angle)
                if not same_bytes(Path(target.path), made):
                    raise FolderRefused(refused_folder(Path(target.path)))
            fresh = False
        judged[str(target.path)] = (fresh, size, time.perf_counter() - clock)
    timings = report.setdefault("timings", {})
    written: dict[str, Any] = {}
    failed: Exception | None = None
    try:
        for target in order:
            clock = time.perf_counter()
            before = _stat(target.path)
            _say("writing", target.path)
            if str(target.path) in judged:
                fresh, size, spent = judged[str(target.path)]
                clock -= spent
            elif target.kind == "xbf":
                fresh, size = save(target.path)
            else:
                try:
                    size = export.translate(source(), target.kind, target.path, target.tolerance, log, target.angle)
                except Exception as error:  # noqa: BLE001 - its model's other files land all the same, then it fails
                    failed = failed or error
                    continue
                fresh = _stat(target.path) != before
            seconds = time.perf_counter() - clock
            timings[target.kind] = round(seconds, 4)
            written[str(target.path)] = {"kind": target.kind, "written": fresh, "seconds": round(seconds, 4),
                                         "bytes": size}
        if failed is not None:
            raise failed
    except BaseException:
        from cad._engine.said import size as said

        for path, row in written.items():
            if row["written"]:
                log(f"wrote {path} ({said(row['bytes'])}) in {row['seconds']:.2f}s")
        raise
    report["files"] = {str(target.path): written[str(target.path)] for target in plan}


def _taken_outputs(model: Any, report: dict[str, Any], log: Callable[[str], None]) -> None:
    """A model taken from its key (``_previous``) writes its declared files as an export of the
    document taken, its body not run (``_outputs``): from the document this worker holds, or the
    bytes its ``.xbf`` gave it (that file those bytes themselves, kept)."""
    from cad._engine import document

    plan = model.plan()
    name = f"{model.script}::{model.name}"
    written = _WRITTEN[name]
    data = written.xbf if written.xbf is not None else written.data or b""
    held_bytes: list[Any] = []

    def source() -> Any:
        if not held_bytes:
            from cad._engine.export import Held

            held_bytes.append(Held(written.data if written.data is not None else written.made, model.name))
        return held_bytes[0]

    _outputs(plan, report, log, lambda path: document.write_bytes(path, data, written.tree), source)


def handed(xbf: str | os.PathLike) -> tuple[bytes, list[str], str | None] | None:
    """What this process last saved the ``.xbf`` at ``xbf`` of, as a build's worker hands it to the file's reader
    (``giving``): the description libcad saved it of (its JSON), the geometry keys of the parts it names and the build
    closure it records. None where no build of this process saved that file (a model taken whole from it holds no
    description)."""
    where = Path(xbf).resolve()
    for written in _WRITTEN.values():
        if written.declared is not None and written.description is not None and written.made is not None \
                and Path(written.declared).resolve() == where:
            text, keys = written.description
            return text, keys, written.record
    return None


def held(script: Path | None = None, name: str | None = None) -> Any:
    """The document this process last built, as an ``export.Source``: model ``name`` of
    ``script`` (any of its models when ``name`` is None and it has one). None when it holds none.
    Never looked up by a file: a declared file is an export, read as a file. Its bytes are read in memory
    (``held_source``), as an ``.xbf``'s are."""
    found = []
    for key, written in _WRITTEN.items():
        model_script, _sep, function = key.rpartition("::")
        if script is not None and (model_script != canonical(script) or (name is not None and function != name)):
            continue
        found.append((written, function))  # each holds its document's bytes: as built, or as its .xbf held them
    if len(found) != 1:
        return None
    written, function = found[0]
    return held_source(written.data if written.data is not None else written.made, function)


# The held documents this process read last, by their bytes' digest and name: an export, a snapshot
# and an inspection of one document after another read its bytes once, as a file's read is held.
_HELD_KEPT = 4
_HELD: "dict[tuple[str, str, str], Any]" = {}


def held_source(payload: bytes, name: str, origin: dict[str, Any] | None = None) -> Any:
    """A document's xbf bytes -- an ``.xbf``'s, a shape's handed over, a model's as its worker made them -- as an
    ``export.Source``, read in memory as an on-disk xbf is (``document.read_bytes``): its mechanism,
    its assemblies' placements and its animations' record with it, named as the document is
    (``name``). The source has no path: it is no file. The last few read are kept (``_HELD``)."""
    import hashlib

    from cad._engine.document import DocumentCompatibilityError

    key = (hashlib.blake2b(payload, digest_size=20).hexdigest(), name,
           json.dumps(origin, sort_keys=True, separators=(",", ":")))
    found = _HELD.pop(key, None)
    if found is None:
        try:
            found = _read_held(payload, name, (origin or {}).get("path"))
        except DocumentCompatibilityError:
            # A document of another format is refused as it is; only unreadable bytes take the cache-eviction path.
            raise
        except Exception as error:  # noqa: BLE001 - bytes that do not read are said so, by their type
            from cad._engine import document, previous

            writer, _closure = previous._head(payload[:previous._HEAD_BYTES])
            version = document.written_format(writer)
            if version is not None and version not in (previous.FORMAT, previous.EARLIER):
                # The binary reader can fail before the format is checked: a document of a format not read is refused
                # for its format, never called damaged.
                raise DocumentCompatibilityError(document.unsupported(f"{name}.xbf", writer)) from error
            raise Unreadable(str(error)) from error
    _HELD[key] = found  # the most recent last
    while len(_HELD) > _HELD_KEPT:
        _HELD.pop(next(iter(_HELD)))
    return found


def _read_held(payload: bytes, name: str, path: str | None = None) -> Any:
    """``held_source``'s read of ``payload``; ``path``, the ``.xbf`` its bytes are, where they are a file's."""
    import tempfile

    from cad._engine import document, export

    loaded = document.Loaded(Path(tempfile.gettempdir()) / f"{held_stem(name)}.xbf", document.read_bytes(payload, path))
    structure = {**loaded.structure(), "path": ""}
    return export.Source(structure, {p.key: p.shape for p in loaded.prototypes},
                         xcaf=loaded.doc, world=lambda occurrence: loaded.worlds.get(occurrence),
                         local=lambda occurrence: loaded.locals.get(occurrence),
                         mechanism=loaded.mechanism, foreign=False, path=None, animations=loaded.animations,
                         loaded=loaded, data=payload)


def held_stem(name: str) -> str:
    """The stem a document held as bytes is read under (``_read_held``): ``name`` as a file's stem, where a document
    whose file does not name it (an unnamed root, several roots) takes its name from."""
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name).strip(".") or "document"


def _statuses(run: Any, name: str) -> dict[str, str]:
    """How each body of a model went in this build, by its identity: ``run``, ``replayed``."""
    from cad._engine import previous

    return {_identity(body): run.statuses.get(body, "run") for body in previous.closure(run.keys, name)}


def _verified(run: Any, name: str) -> dict[str, Any]:
    """A verifying build's finding for one model: each body of it the memo would have
    replayed, ``same``, ``differs: why``, or ``follows`` the bodies it called that differ;
    the mismatches (those that differ themselves); every function marked to run always."""
    from cad._engine import previous
    from cad._engine.kernel import memo

    checked = {_identity(body): run.verified[body] for body in previous.closure(run.keys, name)
               if body in run.verified}
    return {"checked": checked,
            "mismatches": sorted(body for body, found in checked.items() if found.startswith("differs")),
            "always_run": sorted(_identity(body) for body in memo.always())}


def _family(name: str) -> str:
    """A body's function, apart from the arguments a ``@memo`` call's name holds."""
    script, _, function = name.rpartition("::")
    return f"{script}::{function.partition('(')[0]}"


def _identity(name: str) -> str:
    script, _, function = name.rpartition("::")
    return f"{Path(script).name}::{function}"


def _previous(model: Any, context: Any, shown: str, take: bool = False) -> tuple[dict, dict | None]:
    """The model's previous document asked before its body runs (``previous``): the verdict, and
    the model's report where the document is what the body would make -- the key the model has now
    is the one the document holds -- so the body is neither run nor replayed. The key alone decides,
    asked of this worker's own record of the document it last built or took (``"from": "memory"``),
    else, in the engine's build (``take``), of the model's ``.xbf`` (``"from": "xbf"``), whoever wrote it last
    -- the one take-up of every model, warm and after a restart.
    Its other declared files play no part: they are written after it, from the document taken, as an
    export of it is (``_taken_outputs``).

    A worker whose own record holds another key asks the ``.xbf`` too: its script's worker of another
    environment (a check with another header) may have built this very state since, and the file it
    wrote is this model's whoever built it. Where the file holds another key as well, the verdict
    is the one against this worker's record: what changed since it last built. And one whose record
    holds the key the model has now asks the file first where it is no longer the bytes this worker
    wrote or took (``_replaced``): another builder of the same state wrote it since (the calling
    process, ``CAD_WORKER=0``), and its document is the model's, taken from the file, never written
    over with this worker's."""
    name = f"{model.script}::{model.name}"
    remembered = _WRITTEN.get(name)
    if remembered is None and not take:
        return {"used": False, "reason": "no document of it is held"}, None
    verdict, report = _taken(model, context, shown, remembered)
    if report is None and remembered is not None and take and verdict.get("changed"):
        other, report = _taken(model, context, shown, None)
        if report is not None:
            return other, report
    elif report is not None and remembered is not None and take and _replaced(model, remembered):
        other, found = _taken(model, context, shown, None)
        if found is not None:
            return other, found
    return verdict, report


def _replaced(model: Any, remembered: _Written) -> bool:
    """Whether the model's ``.xbf`` is a file that does not hold the bytes this worker last wrote or took for it
    (``_Written``): another process wrote it since, or it was edited. A file gone is no other document."""
    from cad._engine import document

    held = remembered.xbf if remembered.xbf is not None else remembered.data
    xbf = model.xbf
    if xbf is None or held is None or not xbf.is_file():
        return False
    return document._holding(xbf, held) is None


def _taken(model: Any, context: Any, shown: str, remembered: Any) -> tuple[dict, dict | None]:
    """``_previous`` asked of one holder: this worker's record of the model (``remembered``), else,
    with None, the model's ``.xbf``."""
    from cad._engine import document, previous
    from cad._engine.kernel import memo

    xbf = model.xbf
    name = f"{model.script}::{model.name}"
    if not memo.enabled() or os.environ.get("CAD_ENGINE_BODIES", "1").strip() == "0":
        return {"used": False, "reason": "retention is off"}, None
    folder = xbf.parent if xbf is not None else model.script.parent  # what the closure's paths are relative to
    clock = time.perf_counter()
    always = memo.always()
    impure = sorted(_identity(family) for family in _FAMILIES.get(name, ()) if family in always)
    if impure:
        return {"used": False, "reason": f"it calls {', '.join(impure)}, which a verification found impure"}, None
    from_file = remembered is None
    if remembered is not None:
        where = "memory"  # the document this process last built or took: its record is in memory
        text = remembered.record
        if text is None:
            return {"used": False, "reason": "its last build wrote no key"}, None
    else:
        where = "xbf"
        if xbf is None:
            return {"used": False, "reason": "it saves no .xbf (no @xbf)"}, None
        if not xbf.is_file():
            return {"used": False, "reason": "it has no .xbf"}, None
        writer, text = previous.scan(xbf)
        if document.written_format(writer) != previous.FORMAT:
            return {"used": False, "reason": f"its .xbf was written by {writer or 'another program'}"}, None
        if text is None:
            return {"used": False, "reason": "its .xbf holds no key"}, None
    found = json.loads(text)
    if found.get("key") is None:
        return {"used": False, "reason": "its .xbf holds no key" if from_file else "its last build wrote no key"}, None
    modules, _unkeyable = context.modules(model)
    now, changes = previous.again(found, model, folder, modules, context.named(model))
    keyed = time.perf_counter()
    if now != found["key"]:
        changes = changes or ["its closure changed"]
        shown_changes = changes[:3] + ([f"{len(changes) - 3} more"] if len(changes) > 3 else [])
        return {"used": False, "reason": ", ".join(shown_changes), "changed": changes}, None
    # The parameters the script declares now against those the document records: a declaration the
    # model's key does not reach (another model's, an unused one) changes its document all the same.
    from cad._engine import parameters

    declared = context.parameters(model)
    wanted = parameters.record(declared)
    if not from_file and remembered.parameters != wanted:
        return {"used": False, "reason": "its parameters changed", "changed": ["its parameters changed"]}, None
    timings = {"key": round(keyed - clock, 4)}
    if from_file:
        # Taken read whole, and kept as its bytes: a document read is never written again (the
        # class's note), so what is asked of it is answered from them (``held``).
        try:
            data = xbf.read_bytes()
            # Its seal before any reader opens it: a byte changed on disk reads as other geometry, or ends the
            # process in the kernel's reader, under a head that still says the model's key (``previous.unsealed``).
            damaged = previous.unsealed(data)
            if damaged is not None:  # a file damaged since its build is said, as a change is
                reason = f"its .xbf {damaged}"
                return {"used": False, "reason": reason,
                        **({"changed": [reason]} if damaged == previous.DAMAGED else {})}, None
            doc = document.read_bytes(data, str(xbf))
            held = previous.read_record(doc)
        except Exception as error:  # noqa: BLE001 - a file that does not read is built again, and written
            return {"used": False, "reason": f"its .xbf does not read: {error}"}, None
        recorded = document._label_text(doc.Main(), document.PARAMETERS_GUID)
        del doc
        if document.written_format(held[0]) != previous.FORMAT or held[1] != text:
            return {"used": False, "reason": "its .xbf does not hold the closure its head shows"}, None
        if recorded != wanted:
            return {"used": False, "reason": "its parameters changed", "changed": ["its parameters changed"]}, None
        timings["read"] = round(time.perf_counter() - keyed, 4)
        _WRITTEN[name] = _Written(("loaded", found["key"]), xbf, None, text, data=data, parameters=recorded)
    else:
        # What the bodies made stays the memo's, as a replay would keep it: an edit after
        # any number of these builds replays all it leaves alone.
        memo.keep(name)
    # Said once, by the run line its report makes (``cli._describe``): ``took ... nothing ran``.
    report = {"ok": True, "model": f"{shown}::{model.name}",
              "memo": {"hits": 0, "misses": 0, "uncached": 0, "bodies_run": 0, "bodies_skipped": 0,
                       "bodies_loaded": found["bodies"]},
              "retention": {"keys": round(context.key_seconds, 4),
                            "fallbacks": {key: list(reasons) for key, reasons in context.fallbacks.items()
                                          if key == model.identity},
                            "reads": {}},
              "children": {}, "bodies": {model.identity: "loaded"}, "cache": {"used": True, "from": where},
              "timings": timings, "files": {}, "parameters": declared}
    report["closure"] = previous.located(found, folder)
    report["bound"] = context.bound(model)
    return report["cache"], report


def _names(run: Any, part: Any) -> tuple[Any, dict[str, dict[str, Any]], dict[tuple[str, str], str | None]]:
    """A part's element names, from the run's history (None for a part no feature named);
    per feature name they hold, its operation and the function, file and line of its
    call; and the functions those names come from, each with its skeleton now. A part
    read from a file is named by its own product's elements."""
    try:
        lineage, features = run.account(part.shape)
    except Exception:  # noqa: BLE001 - naming never fails a build
        return None, {}, {}
    if lineage is None:
        return None, {}, {}
    trace = run.trace
    provenance = {}
    refs: dict[tuple[str, str], str | None] = {}
    skeletons: dict[str, dict[str, str]] = {}
    for name, index in features.items():
        feature = trace.features[index]
        ref = (trace.path_of(feature.file), feature.function)
        provenance[name] = {"operation": feature.op, "function": feature.function, "file": ref[0],
                            "line": feature.line}
        if ref not in refs:
            refs[ref] = _skeleton(ref, skeletons)
        if feature.assigner is not None:
            # Named by its caller's assignment (a helper returned it): that function too.
            caller = (trace.path_of(feature.assigner[0]), feature.assigner[1])
            if caller not in refs:
                refs[caller] = _skeleton(caller, skeletons)
    return {"faces": lineage.get("faces") or [], "edges": lineage.get("edges") or [],
            "vertices": lineage.get("vertices") or [], "table": lineage.get("table") or {}}, provenance, refs


def _skeleton(ref: tuple[str, str], skeletons: dict[str, dict[str, str]]) -> str | None:
    """The skeleton (``sources.skeleton``) of function ``ref[1]`` of file ``ref[0]`` now,
    each file read once a build (``skeletons``); None for a file or function not there."""
    from cad._engine.sources import skeleton

    path, function = ref
    found = skeletons.get(path)
    if found is None:
        try:
            found = skeletons[path] = skeleton(Path(path))
        except OSError:
            found = skeletons[path] = {}
    return found.get(function)


def _current(refs: dict[tuple[str, str], str | None], skeletons: dict[str, dict[str, str]]) -> bool:
    """Whether every function a part's names come from has the skeleton it had then."""
    return all(_skeleton(ref, skeletons) == digest for ref, digest in refs.items())


def _signature(tree: Any) -> tuple:
    return (tree.signature, tuple((part.shape.TShape(), part.name, part.color, part.key) for part in tree.parts))


def _stat(path: Path) -> tuple | None:
    """A declared file's state, to say whether an export wrote it (``_outputs``): never what decides a build."""
    try:
        stat = os.stat(path)
        return (stat.st_mtime_ns, stat.st_size, stat.st_dev, stat.st_ino, stat.st_ctime_ns)
    except OSError:
        return None


def _stands(path: str) -> tuple | None:
    """What a kept load holds a path it read to (``_Load.stats``): a file by the SHA-256 of its bytes, a folder by
    the names in it -- never by a size or a time, which two saves of one length inside one tick of a coarse
    filesystem clock share -- anything else by its kind, and None for a path that is not there."""
    from cad._engine.previous import bytes_digest

    try:
        mode = os.stat(path).st_mode
        if S_ISREG(mode):
            return ("file", bytes_digest(path))
        if S_ISDIR(mode):
            return ("folder", tuple(sorted(os.listdir(path))))
        return ("other", mode)
    except OSError:
        return None
