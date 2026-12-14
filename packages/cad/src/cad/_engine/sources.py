"""What a model body is made of: the symbols its code reaches, and where a reference cannot
be followed, the bytes of the module it is in.

``Symbols(...).key(function)`` follows a body's function through what it references --
the global names its code (and the code nested in it) loads, read through module
attributes, its defaults and closure cells, and from there every first-party function,
class, model and value they reach -- and stops at what is not first-party (the standard
library, build123d, nanocct, numpy: the engine's version covers those), but for a library's
function that wraps another (``functools.wraps``: a context manager's, a dispatcher's), which
counts by what it wraps, and a dispatcher made of a function of the model's own
(``functools.singledispatch``) by every function it holds, wherever it was registered. Each symbol reached
counts by a hash of what it is: a function by its code -- the instructions with their
constants and names, its variables and flags -- and not by where it sits (its file, its
line, its docstring); a class by its bases and the hashes of its attributes; a value by a
canonical form of it. Each global binding the code reads counts as what it is bound to,
by the module that binds it, so rebinding a name is an edit. What each first-party module's
load does beyond its own names -- its top-level statements that set a seed, store a value on
a library, make a call that does either, a binding's included (``effects``) -- is read as a
function is and counts in every body the load serves. The key is the sorted set of those pairs.

A reference that cannot be followed by its value -- a computed ``getattr``, ``globals()``,
``locals()``, ``vars()``, ``eval``/``exec``, ``__import__``, ``importlib`` or another module
that loads by name (``_LOADERS``) in reached code, a ``from x import *``, a first-party module held as a value or imported inside a
function that the script's load did not import, a value with no canonical form -- falls
back, per module, to the module's bytes: ``closure(path, module)``, a digest of every file
its code can come from: its file and, followed through their import statements -- every
``import`` and ``from ... import`` anywhere in a file, a function's own included -- each
first-party module and package they name, as the module search path finds it. A module
is first-party as the trace counts a frame (not the standard library, not an installed
package, not cad).

Source says nothing of code reached by a name computed when it runs. ``Symbols.dynamic`` says
which bodies can reach such code -- those whose reach holds one of the references above that
name what they reach only as they run -- and the build holds those to every first-party module
in memory, and to the code it hears them load (``model.BuildContext.loads``).

Reached source files are hashed from their bytes; their imports and dynamic spots are
parsed once per digest; a code object is read once per
value of it. All in this process's memory.
"""

from __future__ import annotations

import ast
import bisect
import builtins
import copy
import dis
import enum
import functools
import hashlib
import importlib.machinery
import importlib.util
import inspect
import os
import sys
import types
from collections import OrderedDict
from pathlib import Path, PurePath
from typing import Any

__all__ = ["Symbols", "assigned", "closure", "closure_files", "digest", "returning", "skeleton"]

_HELD = 4096
# Source digest -> its imports.
_IMPORTS: "OrderedDict[str, tuple]" = OrderedDict()


def digest(path: Path) -> str:
    """The bytes now: filesystem timestamps can collide even after an in-place source edit."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _imports(path: Path, file_digest: str) -> tuple:
    """Each import statement of a file: ``(level, module, names)``."""
    found = _IMPORTS.get(file_digest)
    if found is None:
        rows = []
        try:
            tree = ast.parse(Path(path).read_bytes(), filename=str(path))
        except SyntaxError:
            tree = ast.Module(body=[], type_ignores=[])
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                rows.extend((0, alias.name, ()) for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                rows.append((node.level, node.module or "", tuple(alias.name for alias in node.names)))
        found = _IMPORTS[file_digest] = tuple(rows)
        while len(_IMPORTS) > _HELD:
            _IMPORTS.popitem(last=False)
    return found


def _first_party(path: Path) -> bool:
    from cad._engine.kernel.trace import first_party_file

    return first_party_file(str(path))


def _files(name: str) -> list[tuple[str, Path]]:
    """The first-party files importing ``name`` runs, each with its module name: every
    package ``__init__`` on the way, then the module. Resolve through import hooks without
    executing packages just to discover their children. Nothing for non-first-party files."""
    from cad._engine.build import _FirstPartyFromSource

    parts = name.split(".")
    found, locations = [], None
    for depth in range(1, len(parts) + 1):
        dotted = ".".join(parts[:depth])
        spec = None
        for finder in tuple(sys.meta_path):
            if isinstance(finder, _FirstPartyFromSource):  # a loader adapter, not a resolver
                continue
            if finder is importlib.machinery.PathFinder:
                # find_spec wraps namespaces in _NamespacePath, which requires an imported
                # parent. The underlying path lookup needs no parent execution or fake modules.
                spec = finder._get_spec(dotted, sys.path if locations is None else locations)
                if spec.loader is None and not spec.submodule_search_locations:
                    spec = None
            else:
                method = getattr(finder, "find_spec", None)
                if method is None:
                    loader = finder.find_module(dotted, locations)
                    spec = importlib.util.spec_from_loader(dotted, loader) if loader else None
                else:
                    spec = method(dotted, locations, None)
            if spec is not None:
                break
        if spec is None:
            break
        if spec.origin and _first_party(Path(spec.origin)) and Path(spec.origin).is_file():
            found.append((dotted, Path(spec.origin).resolve()))
        locations = spec.submodule_search_locations
        if locations is None:
            break
    return found


def closure(path: Path, module: str, resolved: dict[str, list] | None = None) -> str:
    """The digest of a body's code: the file it is defined in (as module ``module``) and
    every first-party module it imports, transitively, by path and bytes. ``resolved``
    keeps what each module name resolved to, for the bodies of one build to share."""
    seen = closure_files(path, module, resolved)
    hasher = hashlib.sha256()
    for file in sorted(seen):
        hasher.update(f"{file}\0{seen[file]}\n".encode())
    return hasher.hexdigest()


def closure_files(path: Path, module: str, resolved: dict[str, list] | None = None) -> dict[Path, str]:
    """``closure``'s files, each with the digest of its bytes."""
    resolved = {} if resolved is None else resolved
    seen: dict[Path, str] = {}
    pending = [(module, Path(path).resolve())]
    while pending:
        name, file = pending.pop()
        if file in seen:
            continue
        seen[file] = file_digest = digest(file)
        package = name if file.name == "__init__.py" else name.rpartition(".")[0]
        for level, target, names in _imports(file, file_digest):
            if level:
                base = package.split(".") if package else []
                base = base[:len(base) - (level - 1)] if level > 1 else base
                target = ".".join([*base, target] if target else base)
            if not target:
                continue
            candidates = [target, *(f"{target}.{item}" for item in names if item != "*")]
            for candidate in candidates:
                found = resolved.get(candidate)
                if found is None:
                    found = resolved[candidate] = _files(candidate)
                pending.extend(found)
    return seen


# --- symbols -------------------------------------------------------------------------------

# Calls whose reach the walk cannot follow by value; the attribute builtins only with a
# name computed at run time.
_DYNAMIC_CALLS = frozenset({"eval", "exec", "globals", "locals", "vars", "__import__", "compile"})
_ATTRIBUTE_CALLS = frozenset({"getattr", "setattr", "delattr", "hasattr"})
# Modules that load code, or an object of it, by a name given when they run.
_LOADERS = frozenset({"importlib", "pkgutil", "runpy", "zipimport", "pkg_resources", "pickle", "marshal", "shelve"})
# file digest -> (its dynamic spots by (name, first line), the reason the module itself
# cannot be followed or None).
_FACTS: "OrderedDict[str, tuple[dict, str | None]]" = OrderedDict()


def _loads_by_name(value: Any) -> bool:
    """Whether ``value`` is one of the modules that load code by a name given when they run
    (``_LOADERS``), or a function or class of one."""
    name = value.__name__ if isinstance(value, types.ModuleType) else getattr(value, "__module__", None)
    if not isinstance(name, str):
        return False
    top = name.partition(".")[0].lstrip("_")
    return top in _LOADERS or top == "frozen_importlib"


# Modules that read the program's arguments for whoever calls them.
_ARGUMENT_READERS = frozenset({"argparse", "optparse", "getopt"})


def _reads_arguments(value: Any, rest: tuple) -> bool:
    """Whether a name a function reads is the program's arguments: ``sys.argv``, or a standard parser of
    them (one of ``_ARGUMENT_READERS``, or a function or class of one)."""
    if value is sys:
        return rest[:1] == ("argv",)
    name = value.__name__ if isinstance(value, types.ModuleType) else getattr(value, "__module__", None)
    return isinstance(name, str) and name.partition(".")[0] in _ARGUMENT_READERS


def _arguments_digest() -> str:
    """The program's arguments as a key holds them: ``sys.argv`` as it is now (in a worker, the run's), the program
    itself by the file it names -- its real path, where it names one -- so the same program spelled another way
    (``m.py``, its absolute path, ``../m.py`` from a folder below) is the same arguments, and another program is
    not; a program that names no file (``-c``) by its text."""
    argv = [str(each) for each in sys.argv]
    if argv and argv[0] and os.path.exists(argv[0]):
        argv[0] = os.path.normcase(os.path.realpath(argv[0]))
    return _hash([repr(argv)])


def _reads_dict(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "__dict__"


def _facts(path: Path, file_digest: str) -> tuple[dict, str | None, tuple, dict, tuple, str | None]:
    """What of a file the walk cannot follow by value: per function or lambda, keyed as its
    code object names it -- ``(name, first line)``, the line of its first decorator -- the
    first dynamic reference in it or in what it nests; and a ``from x import *`` at the
    module's top, which binds names the source does not spell. With them, from the same
    pass, the file's assignments (``_assignment_site``), what names a feature
    (``assigned``), each target named as ``_named_sites`` names it; per function, the
    skeleton of those names (``skeleton``); the spans of its ``return`` statements
    (``returning``); and the first dynamic reference anywhere in the file, its top level
    included, or None (``Symbols.dynamic``: what a file taken by its bytes can reach)."""
    found = _FACTS.get(file_digest)
    if found is None:
        try:
            tree = ast.parse(Path(path).read_bytes(), filename=str(path))
        except (SyntaxError, ValueError, OSError):
            tree = ast.Module(body=[], type_ignores=[])
        spots: dict[tuple[str, int], str] = {}
        star = None
        anywhere: list[tuple[int, str]] = []
        sites: list[tuple] = []
        returns: list[tuple] = []
        functions: set[str] = {"<module>"}
        pending: list[tuple[ast.AST, tuple]] = [(tree, ())]
        while pending:
            node, scopes = pending.pop()
            if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                site = _assignment_site(node)
                if site is not None:
                    sites.append((*site, scopes[-1][0] if scopes else "<module>", _statement_tag(node)))
            elif isinstance(node, ast.Return) and node.value is not None:
                returns.append(_span(node))
            reason = None
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                first = min([decorator.lineno for decorator in node.decorator_list] + [node.lineno])
                scopes = (*scopes, (node.name, first))
                functions.add(node.name)
            elif isinstance(node, ast.Lambda):
                scopes = (*scopes, ("<lambda>", node.lineno))
                functions.add("<lambda>")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                name = node.func.id
                if name in _DYNAMIC_CALLS:
                    reason = f"{name}()"
                elif name in _ATTRIBUTE_CALLS and len(node.args) >= 2 and not (
                        isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)):
                    reason = f"{name} with a computed name"
            elif isinstance(node, ast.Name) and node.id in _LOADERS:
                reason = node.id
            elif isinstance(node, ast.Attribute) and node.attr == "modules" and isinstance(node.value, ast.Name) \
                    and node.value.id == "sys":
                reason = "sys.modules"
            elif isinstance(node, ast.Subscript) and _reads_dict(node.value) and not isinstance(node.slice, ast.Constant):
                reason = "__dict__ with a computed name"
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and _reads_dict(node.func.value) \
                    and node.func.attr in ("get", "items", "keys", "values", "copy") and not (
                        node.args and isinstance(node.args[0], ast.Constant)):
                reason = f"__dict__.{node.func.attr}"
            elif isinstance(node, ast.Import) and any(alias.name.split(".")[0] in _LOADERS for alias in node.names):
                reason = next(alias.name.split(".")[0] for alias in node.names if alias.name.split(".")[0] in _LOADERS)
            elif isinstance(node, ast.ImportFrom):
                if (node.module or "").split(".")[0] in _LOADERS and not node.level:
                    reason = (node.module or "").split(".")[0]
                elif any(alias.name == "*" for alias in node.names) and not scopes and star is None:
                    star = f"from {'.' * node.level}{node.module or ''} import * (line {node.lineno})"
            if reason is not None:
                anywhere.append((node.lineno, reason))
                for scope in scopes:
                    spots.setdefault(scope, f"{reason} (line {node.lineno})")
            pending.extend((child, scopes) for child in ast.iter_child_nodes(node))
        sites = _named_sites(sorted(sites, key=lambda site: site[0]))
        returns.sort()
        # Per function name, what its features are named from: the targets of its
        # assignments in source order, as named (``skeleton``).
        targets: dict[str, list] = {name: [] for name in functions}
        for site in sites:
            targets.setdefault(site[4], []).append(site[2])
        skeleton = {name: hashlib.blake2b(repr(found).encode(), digest_size=8).hexdigest()
                    for name, found in targets.items()}
        first = min(anywhere, default=None)
        found = _FACTS[file_digest] = (spots, star, tuple(sites), skeleton, tuple(returns),
                                       None if first is None else f"{first[1]} (line {first[0]})")
        while len(_FACTS) > _HELD:
            _FACTS.popitem(last=False)
    return found


def skeleton(path: Path) -> dict[str, str]:
    """Per function name of a file (``<module>`` its top level), a digest of what its
    features' names are made of: the targets its assignments name, in order, as
    ``_named_sites`` names them. A part whose shape a warm build hands back unchanged keeps
    its names while the functions its names come from have the same skeleton; a renamed
    variable or function, an assignment added, a statement whose shape changed, is a new
    one (``build``)."""
    return _facts(Path(path), digest(Path(path)))[3]


# --- a statement's shape, its literals aside ---------------------------------------------

# The letters a statement's tag is spelled in: hex digits as letters, so the count a name
# takes after it (``target_<tag>2``) is never read as part of it.
_TAG_LETTERS = str.maketrans("0123456789abcdef", "abcdefghijklmnop")


# How deep a statement's tree may nest for ``ast.dump`` to spell it, a frame or two of the stack a level: past it, a
# sum of hundreds of terms, it is spelled by ``_shape``.
_TAG_DEPTH = 250


def _literal(node: ast.AST) -> bool:
    """Whether a node is a literal a statement's skeleton masks: a number (signed too), a string, a bytes, a constant
    of any kind."""
    return isinstance(node, ast.Constant) or (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd))
                                              and isinstance(node.operand, ast.Constant))


def _masked(node: ast.AST) -> tuple[ast.AST, int]:
    """A copy of a statement with every literal one placeholder (``_literal``), made with no recursion however deep
    it nests, and how deep that is."""
    copied = copy.copy(node)
    deepest = 1
    pending: list[tuple[ast.AST, int]] = [(copied, 1)]
    while pending:
        each, depth = pending.pop()
        deepest = max(deepest, depth)
        for field, value in ast.iter_fields(each):
            if isinstance(value, ast.AST):
                setattr(each, field, ast.Constant(value=...) if _literal(value) else copy.copy(value))
                if not _literal(value):
                    pending.append((getattr(each, field), depth + 1))
            elif isinstance(value, list):
                items = [ast.Constant(value=...) if isinstance(item, ast.AST) and _literal(item)
                         else copy.copy(item) if isinstance(item, ast.AST) else item for item in value]
                setattr(each, field, items)
                pending.extend((item, depth + 1) for item, old in zip(items, value)
                               if isinstance(old, ast.AST) and not _literal(old))
    return copied, deepest


def _shape(node: ast.AST) -> str:
    """A tree's nodes in breadth-first order, each by its class and what it holds that is no node: a statement's
    skeleton where it nests past what ``ast.dump`` spells (``_TAG_DEPTH``)."""
    rows = []
    for each in ast.walk(node):
        held = [[item for item in value if not isinstance(item, ast.AST)] if isinstance(value, list) else value
                for _field, value in ast.iter_fields(each) if not isinstance(value, ast.AST)]
        rows.append(f"{type(each).__name__}{held!r}")
    return " ".join(rows)


def _statement_tag(node: ast.AST) -> str:
    """The statement's skeleton -- its syntax tree with every literal masked -- as six
    letters: equal for two statements that differ only in their numbers and strings, so a
    dimension edit keeps it, and different for a statement of another shape. One that nests
    past ``_TAG_DEPTH`` is spelled by its nodes in order (``_shape``), as stable and as blind
    to its literals."""
    masked, depth = _masked(node)
    text = None
    if depth <= _TAG_DEPTH:
        try:
            text = ast.dump(masked, annotate_fields=False, include_attributes=False)
        except RecursionError:  # a stack already deep where it is asked
            text = None
    if text is None:
        text = _shape(masked)
    return hashlib.blake2b(text.encode(), digest_size=3).hexdigest().translate(_TAG_LETTERS)


def _named_sites(sites: list[tuple]) -> list[tuple]:
    """Each assignment site as ``assigned`` reads it, ``(start, end, names, elements,
    function)``, each name the author's name for the feature it stores: the first
    statement in a function to assign a target names it as it is (``relief``); every
    later one -- a reassignment -- by the target and its statement's tag
    (``relief_kdpgac``), so a reassignment is identified by its skeleton and counted
    (``trace``) only among the statements of that skeleton in the function. Inserting a
    statement of another shape renames none of them; two statements of one skeleton still
    count in order."""
    first: dict[tuple[str, str], tuple] = {}
    for start, _end, names, _elements, function, _tag in sites:
        for name in names:
            first.setdefault((function, name), start)
    named = []
    for start, end, names, elements, function, tag in sites:
        names = tuple(name if first[(function, name)] == start else f"{name}_{tag}" for name in names)
        named.append((start, end, names, elements, function))
    return named


# --- what a call's result is assigned to ---------------------------------------------------


def _target_name(node: ast.AST) -> str | None:
    """The author's name for what an assignment target holds: a variable's name, an
    attribute's (``self.body`` is ``body``), the container's for an item (``parts[i]`` is
    ``parts``), the starred name's."""
    while True:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        if isinstance(node, (ast.Subscript, ast.Starred)):
            node = node.value
            continue
        return None


def _span(node: ast.AST) -> tuple[tuple[int, int], tuple[int, int]]:
    return (node.lineno, node.col_offset), (node.end_lineno or node.lineno, node.end_col_offset or 0)


def _assignment_site(node: ast.AST) -> tuple | None:
    """An assignment as ``assigned`` reads it: ``(start, end, names, elements)`` -- its span
    as (line, column) pairs, the names its first target assigns (one, or a tuple target's
    each), and, where a tuple target is given a tuple of as many values, each value's span,
    so a call in one of them is named by its own target."""
    if isinstance(node, ast.Assign):
        target, value = node.targets[0], node.value
    elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        target, value = node.target, node.value
    else:
        return None
    if value is None:
        return None
    if isinstance(target, (ast.Tuple, ast.List)):
        names = tuple(_target_name(element) for element in target.elts)
        if not names or any(name is None for name in names):
            return None
        elements = None
        if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(names) \
                and not any(isinstance(element, ast.Starred) for element in value.elts):
            elements = tuple(_span(element) for element in value.elts)
        start, end = _span(node)
        return start, end, names, elements
    name = _target_name(target)
    if name is None:
        return None
    start, end = _span(node)
    return start, end, (name,), None


# id(code) -> (code, its instructions' positions, per instruction offset the names it assigns).
_SITES: "OrderedDict[int, tuple]" = OrderedDict()
_UNSEEN = object()


def assigned(code: types.CodeType, offset: int) -> tuple[tuple[int, int], tuple[str, ...]] | None:
    """The assignment running instruction ``offset`` (``frame.f_lasti``) of ``code``: where
    the statement starts, ``(line, column)``, and the names it assigns its value to --
    ``relief = cut(...)`` is ``("relief",)``, ``a, b = split(...)`` is ``("a", "b")``, a
    call in the second of ``a, b = box(), cylinder()`` is ``("b",)`` -- or None where it is
    no assignment (a return, an expression, a loop's header). Read from the file's source
    by the instruction's position, parsed once per digest (``_facts``) and looked up once
    per instruction."""
    held = _SITES.get(id(code))
    if held is None or held[0] is not code:
        held = _SITES[id(code)] = (code, [None], {})
        while len(_SITES) > _HELD * 4:
            _SITES.popitem(last=False)
    else:
        _SITES.move_to_end(id(code))
    found = held[2].get(offset, _UNSEEN)
    if found is _UNSEEN:
        found = held[2][offset] = _assigned(code, offset, held[1])
    return found


def _assigned(code: types.CodeType, offset: int, positions: list) -> tuple[tuple[int, int], tuple[str, ...]] | None:
    filename = code.co_filename
    if not filename or filename.startswith("<"):
        return None
    if positions[0] is None:
        positions[0] = list(code.co_positions())
    at = offset // 2
    if not 0 <= at < len(positions[0]):
        return None
    line, _end_line, column, _end_column = positions[0][at]
    if line is None:
        return None
    try:
        sites = _facts(Path(filename), digest(Path(filename)))[2]
    except OSError:
        return None
    point = (line, column if column is not None else 0)
    index = bisect.bisect_right(sites, point, key=lambda site: site[0]) - 1
    if index < 0:
        return None
    start, end, names, elements, _function = sites[index]
    if not start <= point <= end:
        return None
    if elements is not None:
        for name, (first, last) in zip(names, elements):
            if first <= point <= last:
                return start, (name,)
    return start, names


# id(code) -> (code, its instructions' positions, per instruction offset whether it returns).
_RETURNS: "OrderedDict[int, tuple]" = OrderedDict()


def returning(code: types.CodeType, offset: int) -> bool:
    """Whether instruction ``offset`` of ``code`` runs in a ``return`` statement's value: a
    helper handing back what it makes, unassigned (``return bd.Pos(...) * bd.Cylinder(...)``),
    whose calls its caller's assignment names (``trace``)."""
    held = _RETURNS.get(id(code))
    if held is None or held[0] is not code:
        held = _RETURNS[id(code)] = (code, [None], {})
        while len(_RETURNS) > _HELD * 4:
            _RETURNS.popitem(last=False)
    else:
        _RETURNS.move_to_end(id(code))
    found = held[2].get(offset)
    if found is None:
        found = held[2][offset] = _returning(code, offset, held[1])
    return found


def _returning(code: types.CodeType, offset: int, positions: list) -> bool:
    filename = code.co_filename
    if not filename or filename.startswith("<"):
        return False
    if positions[0] is None:
        positions[0] = list(code.co_positions())
    at = offset // 2
    if not 0 <= at < len(positions[0]):
        return False
    line, _end_line, column, _end_column = positions[0][at]
    if line is None:
        return False
    try:
        spans = _facts(Path(filename), digest(Path(filename)))[4]
    except OSError:
        return False
    point = (line, column if column is not None else 0)
    index = bisect.bisect_right(spans, (point, (1 << 62, 0))) - 1
    return index >= 0 and spans[index][0] <= point <= spans[index][1]


_HASCONST = frozenset(dis.hasconst)
_HASJUMP = frozenset(getattr(dis, "hasjump", ())) | frozenset(dis.hasjrel) | frozenset(dis.hasjabs)
_HASNAME = frozenset(dis.hasname) | frozenset(dis.haslocal) | frozenset(dis.hasfree)
# Instructions that do nothing (and the prefix that only widens the next one's argument,
# whose presence follows a constant's index in the table, not the code).
_SKIPPED_OPS = frozenset({"EXTENDED_ARG", "CACHE", "NOP"})
_DOCSTRING_FLAG = getattr(inspect, "CO_HAS_DOCSTRING", 0)
_CHAIN_OPS = frozenset({"LOAD_ATTR", "LOAD_METHOD"})
_GLOBAL_OPS = frozenset({"LOAD_GLOBAL", "LOAD_NAME"})
_STORE_OPS = frozenset({"STORE_FAST", "STORE_DEREF", "STORE_FAST_LOAD_FAST"})


class _Code:
    """What a code object is, apart from where it sits: the digest of its instructions;
    the global names it loads with the attributes read off them (``("parts", "GAP")``,
    ending ``"=name"`` when the global is stored in local ``name`` as it is); the imports
    it makes (``(level, module, names)``); each local's attribute reads, the locals used
    other than to read an attribute (``escapes``), and the locals an import is stored in
    (``stores``: ``(level, dotted)`` -> names); and each code object it is or nests as
    ``(name, first line)``, its own first. Locals of nested code count with their
    parent's, by name."""

    __slots__ = ("digest", "chains", "imports", "local_chains", "escapes", "stores", "codes")

    def __init__(self) -> None:
        self.digest = ""
        self.chains: Any = []
        self.imports: Any = []
        self.local_chains: dict[str, set[tuple]] = {}
        self.escapes: set[str] = set()
        self.stores: dict[tuple, set[str]] = {}
        self.codes: Any = []


# Per code object, compared by value (a module loaded again makes equal code objects).
_CODES: "OrderedDict[Any, _Code]" = OrderedDict()
_CODES_HELD = 1 << 16


def _code(code: types.CodeType) -> _Code:
    found = _CODES.get(code)
    if found is None:
        found = _Code()
        found.digest = _code_digest(code, found)
        found.chains = tuple(dict.fromkeys(found.chains))
        found.imports = tuple(dict.fromkeys(found.imports))
        found.codes = tuple(found.codes)
        _CODES[code] = found
        while len(_CODES) > _CODES_HELD:
            _CODES.popitem(last=False)
    return found


def _stored(instructions: list, at: int) -> str | None:
    """The local the next instruction stores what the one at ``at`` made in, if it does."""
    if at + 1 < len(instructions) and instructions[at + 1].opname in _STORE_OPS:
        name = instructions[at + 1].argval
        return name[0] if isinstance(name, tuple) else name
    return None


def _attributes(instructions: list, at: int) -> tuple:
    """The attribute names read in a row off what the instruction at ``at`` loads."""
    chain = []
    follow = at + 1
    while follow < len(instructions) and instructions[follow].opname in _CHAIN_OPS:
        chain.append(instructions[follow].argval)
        follow += 1
    return tuple(chain)


def _code_digest(code: types.CodeType, scan: _Code) -> str:
    """A code object's instructions, each by its operation and its argument read through
    the tables -- a constant by its value, a name by its name, a jump by the instruction
    it lands on -- with its exception table, signature, variables and flags. Not its file,
    its lines, its columns or its docstring (a constant no instruction loads)."""
    scan.codes.append((code.co_name, code.co_firstlineno))
    instructions = [ins for ins in dis.get_instructions(code) if ins.opname not in _SKIPPED_OPS]
    offsets = [ins.offset for ins in instructions]
    hasher = hashlib.sha256(repr((
        code.co_name, getattr(code, "co_qualname", code.co_name), code.co_argcount, code.co_posonlyargcount,
        code.co_kwonlyargcount, code.co_flags & ~_DOCSTRING_FLAG, code.co_varnames, code.co_freevars,
        code.co_cellvars)).encode())
    importing: tuple | None = None
    # A cell is loaded as a fast local only to hand it to a closure (``LOAD_CLOSURE``,
    # which is what 3.13 compiles it to): the nested code's own reads are scanned.
    cells = frozenset(code.co_cellvars) | frozenset(code.co_freevars)
    for at, ins in enumerate(instructions):
        op, name = ins.opcode, ins.opname
        if op in _HASCONST:
            argument: Any = _const(ins.argval, scan)
        elif op in _HASJUMP and isinstance(ins.argval, int):
            argument = bisect.bisect_left(offsets, ins.argval)
        elif op in _HASNAME:
            argument = ins.argrepr
        else:
            argument = (ins.arg, ins.argrepr)
        hasher.update(f"{name}\0{argument!r}\n".encode())
        if name in _GLOBAL_OPS:
            chain = (ins.argval, *_attributes(instructions, at))
            local = _stored(instructions, at) if len(chain) == 1 else None
            scan.chains.append(chain if local is None else (*chain, "=" + local))
        elif (name.startswith("LOAD_FAST") and name != "LOAD_FAST_AND_CLEAR") or name == "LOAD_DEREF":
            loaded = ins.argval if isinstance(ins.argval, tuple) else (ins.argval,)
            if name != "LOAD_DEREF" and cells.intersection(loaded):
                continue
            scan.escapes.update(loaded[:-1])
            chain = _attributes(instructions, at)
            if chain:
                scan.local_chains.setdefault(loaded[-1], set()).add(chain)
            else:
                scan.escapes.add(loaded[-1])
        elif name == "IMPORT_NAME":
            level = instructions[at - 2].argval if at >= 2 else 0
            names = instructions[at - 1].argval if at >= 1 else None
            level = level if isinstance(level, int) else 0
            names = tuple(names) if isinstance(names, tuple) else ()
            scan.imports.append((level, ins.argval, names))
            # ``from m import x`` takes x off m; ``import a.b`` binds a, and ``import a.b
            # as c`` takes b off it.
            importing = (level, ins.argval, bool(names), ins.argval if names else ins.argval.split(".")[0])
            local = _stored(instructions, at)
            if local is not None:
                scan.stores.setdefault((level, importing[3]), set()).add(local)
        elif name == "IMPORT_FROM" and importing is not None:
            level, module, listed, current = importing
            dotted = (f"{module}.{ins.argval}" if module else ins.argval) if listed else f"{current}.{ins.argval}"
            if not listed:
                importing = (level, module, listed, dotted)
            local = _stored(instructions, at)
            if local is not None:
                scan.stores.setdefault((level, dotted), set()).add(local)
    for entry in dis.Bytecode(code).exception_entries:
        hasher.update(f"X{bisect.bisect_left(offsets, entry.start)},{bisect.bisect_left(offsets, entry.end)},"
                      f"{bisect.bisect_left(offsets, entry.target)},{entry.depth},{entry.lasti}\n".encode())
    return hasher.hexdigest()


def _const(value: Any, scan: _Code) -> str:
    if isinstance(value, types.CodeType):
        return "code:" + _code_digest(value, scan)
    if isinstance(value, tuple):
        return "(" + ",".join(_const(item, scan) for item in value) + ")"
    if isinstance(value, frozenset):
        return "{" + ",".join(sorted(_const(item, scan) for item in value)) + "}"
    return f"{type(value).__name__}:{value!r}"


class _Unhashable(Exception):
    """A value with no canonical form."""


_MISSING = object()
_ATOMS = (bool, int, float, complex, str, bytes, type(None), type(Ellipsis), type(NotImplemented))
_BUILTIN_CALLABLES = (types.BuiltinFunctionType, types.WrapperDescriptorType, types.MethodDescriptorType,
                      types.ClassMethodDescriptorType, types.MethodWrapperType, types.MemberDescriptorType,
                      types.GetSetDescriptorType)
# Class attributes that say where a class is written or what its source annotates, not
# what it does (a dataclass's fields are its ``__dataclass_fields__``).
_CLASS_SKIPPED = frozenset({"__module__", "__qualname__", "__doc__", "__dict__", "__weakref__", "__annotations__",
                            "__firstlineno__", "__static_attributes__", "__orig_bases__", "__parameters__",
                            "__annotate__", "__annotate_func__", "__annotations_cache__"})
_DEPTH = 48
# A key no later build repeats: a body reaching what nothing can key always runs.
_UNKEYABLE = iter(range(1 << 62))


def _identity(obj: Any) -> str:
    return f"{getattr(obj, '__module__', None)}.{getattr(obj, '__qualname__', getattr(obj, '__name__', '?'))}"


# --- what a module's load does beyond its own names ------------------------------------------

# Per file and digest of its bytes, what its statements do (``_Reading``), or ``BYTES`` where they cannot be read.
_READINGS: "OrderedDict[tuple[str, str], Any]" = OrderedDict()
# Per file and digest of its bytes, its parse and its functions by name and first line, while its functions are read
# (``_Reading.function``): the last few parsed.
_TREES: "OrderedDict[tuple[str, str], tuple[ast.Module, dict | None]]" = OrderedDict()
_TREES_HELD = 16
# Per file, digest of its bytes and the numbers of its top-level statements that act, their code compiled as that
# file's module's, or ``BYTES`` where it does not compile here (``effects``).
_EFFECTS: "OrderedDict[tuple[str, str, frozenset[int]], Any]" = OrderedDict()
# What a module's acting statements are called where a rebuild names what changed in it (``Symbols.symbols``).
EFFECTS = "its top-level statements"
# Why a module whose top-level statements cannot be read one by one (``BYTES``) counts by its bytes.
_UNREAD = "its top-level statements nest past what can be read one by one"
# A file that no longer holds the bytes the script's load ran (``effects``).
CHANGED = object()
# A file that holds them, whose statements cannot be read one by one -- nested past what a parse or a compile of their
# tree reaches here --: what its module's load does counts by its bytes (``effects``).
BYTES = object()
# What a list, dict or set display or comprehension makes: a container of the module's own.
_MADE = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)
# A function's first parameter, where what the function does names it (``_Scope.first``): the object a method is
# called on, its own, or what a plain function was handed, its caller's (``_Resolver``).
_FIRST = "<first>"
# A method a function reaches through ``super()`` on its first parameter's object (``(_SUPER, "__init__")``): found
# in the classes of that object's method resolution order after the class the function is defined in (``_above``).
_SUPER = "<super>"
# A method called on a function's local bound only to what calls through one chain of names made
# (``(_MADE_BY, ("Gen",), "reseed")``): where the chain names a class, that class's, called on the object (``_made_by``).
_MADE_BY = "<made by>"
# What code does beyond its own names, as ``_doing`` reads it: True where it acts whatever its names are bound to,
# else the calls whose callees decide, each ``(chain, deed)`` -- the names the call is made through (``("setup",)``,
# ``("helpers", "setup")``, ``(_FIRST, "configure")``) and whether it is made for what it does (an expression
# statement, a value thrown away) rather than for its value. This one names no call: it does nothing beyond them.
_NOTHING: frozenset = frozenset()


def _with(verdict: Any, other: Any) -> Any:
    return True if verdict is True or other is True else verdict | other


def _unspelled(node: ast.AST) -> bool:
    """Whether a node binds names its source does not spell: a ``from x import *``, or a call of ``globals``,
    ``vars``, ``exec``, ``eval``, ``setattr`` or ``__import__`` by its name."""
    return (isinstance(node, ast.ImportFrom) and any(alias.name == "*" for alias in node.names)) or (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id in ("globals", "vars", "exec", "eval", "setattr", "__import__"))


def _made(tree: ast.Module) -> frozenset[str]:
    """The names a module binds, wherever it binds them at its top level, only to a list, dict or set it makes
    there (a display or a comprehension): its own containers, whose every item a body that reads one counts by
    value. A name bound to anything else, imported, defined, a loop's or a ``with``'s target, or declared
    ``global`` in a function, is none; and none is, in a module that binds names its source does not spell (a
    ``from x import *``, ``globals()``, ``vars()``, ``exec``, ``eval``, ``setattr``)."""
    if any(_unspelled(node) for node in ast.walk(tree)):
        return frozenset()
    made: set[str] = set()
    other: set[str] = set()

    def bind(target: ast.AST, value: ast.AST | None) -> None:
        if isinstance(target, ast.Name):
            (made if isinstance(value, _MADE) else other).add(target.id)
        elif isinstance(target, ast.Starred):
            bind(target.value, None)
        elif isinstance(target, (ast.Tuple, ast.List)):
            values: list = [None] * len(target.elts)
            if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts) \
                    and not any(isinstance(each, ast.Starred) for each in value.elts):
                values = list(value.elts)
            for each, given in zip(target.elts, values):
                bind(each, given)

    pending: list[ast.AST] = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            other.add(node.name)
            other.update(name for inner in ast.walk(node) if isinstance(inner, ast.Global) for name in inner.names)
            continue
        if isinstance(node, ast.Assign):
            for target in node.targets:
                bind(target, node.value)
        elif isinstance(node, ast.AnnAssign):
            bind(node.target, node.value)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            pass  # ``ITEMS += [...]`` extends the list in place
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            other.update((alias.asname or alias.name).partition(".")[0] for alias in node.names)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            bind(node.target, None)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    bind(item.optional_vars, None)
        elif isinstance(node, ast.NamedExpr) and isinstance(node.target, ast.Name):
            other.add(node.target.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            other.add(node.name)
        elif isinstance(node, ast.Delete):
            other.update(target.id for target in node.targets if isinstance(target, ast.Name))
        elif type(node).__name__ in ("MatchAs", "MatchStar", "MatchMapping", "TypeAlias"):
            bound = (getattr(node, "rest", None) if type(node).__name__ == "MatchMapping"
                     else getattr(node, "name", None))
            if isinstance(bound, ast.Name):
                bound = bound.id
            if isinstance(bound, str):
                other.add(bound)
        if not isinstance(node, ast.Lambda):
            pending.extend(ast.iter_child_nodes(node))
    return frozenset(made - other)


def _objects(tree: ast.Module) -> frozenset[str]:
    """The names a module binds once, at its top level, to what a call made there (``parser``, bound to an
    ``argparse`` parser), and to nothing else anywhere: a method called on one acts on the module's own object,
    which a body that reads it reaches. None in a module that binds names its source does not spell (``_made``)."""
    bound: dict[str, int] = {}

    def bind(name: str, times: int = 1) -> None:
        bound[name] = bound.get(name, 0) + times

    for node in ast.walk(tree):
        if _unspelled(node):
            return frozenset()
        if isinstance(node, ast.Global):
            for name in node.names:
                bind(name, 2)  # bound from a function: never by one statement alone
    pending: list[ast.AST] = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bind(node.name)
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bind((alias.asname or alias.name).partition(".")[0])
            continue
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            bind(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bind(node.name)
        elif type(node).__name__ in ("MatchAs", "MatchStar", "MatchMapping", "TypeAlias"):
            name = getattr(node, "rest", None) if type(node).__name__ == "MatchMapping" else getattr(node, "name", None)
            if isinstance(name, ast.Name):
                name = name.id
            if isinstance(name, str):
                bind(name)
        if not isinstance(node, ast.Lambda):
            pending.extend(ast.iter_child_nodes(node))
    return frozenset(node.targets[0].id for node in tree.body
                     if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                     and isinstance(node.value, ast.Call) and bound.get(node.targets[0].id) == 1)


def _program_guard(test: ast.AST) -> bool | None:
    """True for ``__name__ == "__main__"``, False for ``__name__ != "__main__"`` (either way round), None for any
    other test."""
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], (ast.Eq, ast.NotEq))):
        return None
    sides = [test.left, test.comparators[0]]
    if any(isinstance(side, ast.Name) and side.id == "__name__" for side in sides) and any(
            isinstance(side, ast.Constant) and side.value == "__main__" for side in sides):
        return isinstance(test.ops[0], ast.Eq)
    return None


def _parameters(args: ast.arguments) -> frozenset[str]:
    return frozenset(arg.arg for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
                     if arg is not None)


def _throwaway(target: ast.AST) -> bool:
    """Whether a target throws its value away: ``_`` (a name of underscores alone), or a tuple of such names."""
    pending = [target]
    while pending:
        target = pending.pop()
        if isinstance(target, ast.Starred):
            pending.append(target.value)
        elif isinstance(target, (ast.Tuple, ast.List)):
            pending.extend(target.elts)
        elif not (isinstance(target, ast.Name) and not target.id.strip("_")):
            return False
    return True


def _chain(node: ast.AST) -> tuple[str, ...] | None:
    """The names an expression of a name and its attributes reads (``bd.Box``: ``("bd", "Box")``), or None."""
    names: list[str] = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return (node.id, *reversed(names))


class _Scope:
    """Where statements run, for what they do (``_doing``): at a module's top level (``names`` None), where every
    name the module binds is its own and a call made through one is followed by what it is bound to
    (``_Resolver``), or in a function, whose own names -- its parameters, its locals, those of the functions it is
    in -- no resolution reaches. ``made``: names bound only to a list, dict or set made there, the module's among
    them; ``objects``: names bound only to what a call made there; ``first``: a function's first parameter;
    ``defs``: names bound only to a function or a class defined there, whose body counts where it is defined;
    ``outermost``: a function's defined at a module's or a class's level, in no other function, whose ``super()``
    is its first parameter's object's as the walk follows it (``_above``); ``makers``: of a function's ``objects``,
    those every call that binds them is made through one chain of names (``g = Gen()``: ``("Gen",)``), by it."""

    __slots__ = ("names", "made", "objects", "first", "defs", "outermost", "makers")

    def __init__(self, names: frozenset[str] | None, made: frozenset[str], objects: frozenset[str],
                 first: str | None = None, defs: frozenset[str] = frozenset(), outermost: bool = False,
                 makers: dict[str, tuple[str, ...]] | None = None) -> None:
        self.names, self.made, self.objects, self.first, self.defs = names, made, objects, first, defs
        self.outermost, self.makers = outermost, {} if makers is None else makers

    def local(self, name: str) -> bool:
        return self.names is not None and name in self.names


def _locals(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> tuple[Any, ...]:
    """A function's own names -- its parameters and each name its body binds, but one it declares ``global`` --
    and of them those bound only to a list, dict or set it makes, those bound only to what a call made, and those
    bound only by a ``def`` or a ``class`` in it; and of those bound only to what a call made, the ones every such
    call is made through one chain of names, by it (``_Scope.makers``)."""
    parameters = _parameters(node.args)
    kinds: dict[str, set[str]] = {}
    chains: dict[str, set[tuple[str, ...] | None]] = {}
    declared: set[str] = set()

    def bind(target: ast.AST | None, value: ast.AST | None) -> None:
        pending = [(target, value)]
        while pending:
            target, value = pending.pop()
            if isinstance(target, ast.Name):
                kinds.setdefault(target.id, set()).add(
                    "made" if isinstance(value, _MADE) else "call" if isinstance(value, ast.Call) else "other")
                if isinstance(value, ast.Call):
                    chains.setdefault(target.id, set()).add(_chain(value.func))
            elif isinstance(target, ast.Starred):
                pending.append((target.value, None))
            elif isinstance(target, (ast.Tuple, ast.List)):
                values: list = [None] * len(target.elts)
                if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts) \
                        and not any(isinstance(each, ast.Starred) for each in value.elts):
                    values = list(value.elts)
                pending.extend(zip(target.elts, values))

    pending: list[ast.AST] = list(node.body) if isinstance(node.body, list) else [node.body]
    while pending:
        each = pending.pop()
        if isinstance(each, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kinds.setdefault(each.name, set()).add("def")
            continue
        if isinstance(each, ast.Lambda):
            continue
        if isinstance(each, ast.Global):
            declared.update(each.names)
        elif isinstance(each, ast.Assign):
            for target in each.targets:
                bind(target, each.value)
        elif isinstance(each, ast.AnnAssign) and each.value is not None:
            bind(each.target, each.value)
        elif isinstance(each, (ast.For, ast.AsyncFor)):
            bind(each.target, None)
        elif isinstance(each, ast.withitem):
            bind(each.optional_vars, None)
        elif isinstance(each, ast.NamedExpr):
            bind(each.target, None)
        elif isinstance(each, (ast.Import, ast.ImportFrom)):
            for alias in each.names:
                kinds.setdefault((alias.asname or alias.name).partition(".")[0], set()).add("other")
        elif isinstance(each, ast.AugAssign) and isinstance(each.target, ast.Name):
            kinds.setdefault(each.target.id, set())  # ``rows += [...]`` extends the list in place
        elif isinstance(each, (ast.ExceptHandler, ast.Nonlocal, ast.Delete)) or type(each).__name__ in (
                "MatchAs", "MatchStar", "MatchMapping"):
            names = (each.names if isinstance(each, ast.Nonlocal) else
                     [target.id for target in each.targets if isinstance(target, ast.Name)]
                     if isinstance(each, ast.Delete) else
                     [getattr(each, "rest", None) if type(each).__name__ == "MatchMapping" else getattr(each, "name", None)])
            for name in names:
                if isinstance(name, str):
                    kinds.setdefault(name, set()).add("other")
        pending.extend(ast.iter_child_nodes(each))
    names = (frozenset(kinds) | parameters) - declared

    def only(kind: str) -> frozenset[str]:
        return frozenset(name for name, found in kinds.items() if found == {kind}) - parameters - declared

    objects = only("call")
    makers = {name: next(iter(chains[name])) for name in objects if len(chains[name]) == 1 and None not in chains[name]}
    return names, only("made"), objects, only("def"), makers


def _inner(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda, outer: _Scope) -> _Scope:
    """The scope of a function's body (``_locals``): its own names over those of the scope it is defined in."""
    names, made, objects, defs, makers = _locals(node)
    first = [*node.args.posonlyargs, *node.args.args]
    return _Scope(names if outer.names is None else names | outer.names, made | (outer.made - names),
                  objects | (outer.objects - names), first[0].arg if first else None, defs | (outer.defs - names),
                  outer.names is None, {**{name: chain for name, chain in outer.makers.items() if name not in names},
                                        **makers})


def _value(node: ast.AST | None, scope: _Scope, deed: bool = False, shadow: frozenset[str] = frozenset()) -> Any:
    """What evaluating an expression does beyond its value: each call in it (``_call``), made for its value or,
    ``deed``, for what it does (an expression statement's that is no call, a comprehension's thrown away); a
    lambda's body runs only when it is called, and is no part of it. ``shadow``: names a comprehension or a lambda
    binds."""
    found: set = set()
    pending = [(node, shadow)]
    while pending:
        node, shadow = pending.pop()
        if node is None:
            continue
        if isinstance(node, ast.Lambda):
            pending.extend((each, shadow) for each in [*node.args.defaults, *node.args.kw_defaults])
            continue
        if isinstance(node, _COMPREHENSIONS):
            inner = shadow | frozenset(name.id for generator in node.generators for name in ast.walk(generator.target)
                                       if isinstance(name, ast.Name))
            for index, generator in enumerate(node.generators):
                pending.append((generator.iter, inner if index else shadow))  # the first is evaluated outside it
                pending.extend((each, inner) for each in generator.ifs)
            parts = (node.key, node.value) if isinstance(node, ast.DictComp) else (node.elt,)
            pending.extend((each, inner) for each in parts)
            continue
        if isinstance(node, ast.Call):
            verdict = _call(node, scope, deed, shadow)
            if verdict is True:
                return True
            found.update(verdict)
            pending.append((node.func, shadow))
            pending.extend((each, shadow) for each in node.args)
            pending.extend((keyword.value, shadow) for keyword in node.keywords)
            continue
        pending.extend((child, shadow) for child in ast.iter_child_nodes(node))
    return frozenset(found)


def _call(node: ast.Call, scope: _Scope, deed: bool, shadow: frozenset[str] = frozenset()) -> Any:
    """What a call does beyond its value -- its arguments aside --, made for its value or, ``deed``, for what it
    does: nothing, where it is made on what the code made (``ITEMS.append(...)``, ``parser.add_argument(...)``, a
    method of what ``self`` holds) -- but a method of a local every call that binds it makes through one chain of
    names, which ``_made_by`` follows where the chain names a class -- or through a function or a class it defines,
    whose body counts where it is
    defined; its callee's (``(chain, deed)``), where it is made through a name the code does not bind (``setup()``,
    ``random.seed(1)``, ``helpers.setup()``) or a method of an object the module made, which ``_Resolver`` follows;
    and where the code cannot name its callee (a method of what a call returned, a function it was handed),
    nothing for a value and acting for a deed. A method reached through ``super()`` in a function with a first
    parameter, defined in no other function, is one of that parameter's object, the class's after the function's
    own (``(_SUPER, name)``). A ``print`` to a file writes where a build may read: it acts."""
    func = node.func
    if isinstance(func, ast.Lambda):  # made and called on the spot: its body runs
        return _value(func.body, scope, deed, shadow | _parameters(func.args))
    if isinstance(func, ast.Name) and func.id == "print" and any(keyword.arg == "file" for keyword in node.keywords):
        return True
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Call) and scope.first is not None \
            and scope.outermost:
        above = func.value
        if isinstance(above.func, ast.Name) and above.func.id == "super" and not above.args \
                and not above.keywords and "super" not in shadow and not scope.local("super"):
            return frozenset({((_SUPER, func.attr), deed)})
    unnamed = True if deed else _NOTHING
    root, through = func, False
    while isinstance(root, (ast.Attribute, ast.Subscript)):
        through = through or isinstance(root, ast.Subscript)
        root = root.value
    if not isinstance(root, ast.Name) or root.id in shadow:
        return unnamed
    name = root.id
    method = isinstance(func, ast.Attribute) and func.value is root
    if name == scope.first:
        if func is root:
            return unnamed
        if method:
            return frozenset({((_FIRST, func.attr), deed)})
        return frozenset({((_FIRST,), True)}) if deed else _NOTHING  # on what it holds: its object's
    if name in scope.made:
        return _NOTHING
    if name in scope.objects:
        if scope.local(name):
            maker = scope.makers.get(name)
            if method and maker is not None and not scope.local(maker[0]) and maker[0] != scope.first:
                return frozenset({((_MADE_BY, maker, func.attr), deed)})  # a method of what a class it names made
            return _NOTHING if func is not root else unnamed
        if func is root or method:
            return frozenset({((name,) if func is root else (name, func.attr), deed if func is root else False)})
        return _NOTHING
    if name in scope.defs:
        return _NOTHING
    if scope.local(name) or through:
        return unnamed
    return frozenset({(_chain(func), deed)})


def _store(target: ast.AST, scope: _Scope) -> Any:
    """What a store does beyond the code's own names: nothing for a name or an item of a list, dict or set the code
    made (``TABLE[key] = value``), its first parameter's object for one stored on what that holds
    (``self.width = 10``); acting for any other item or attribute (``bd.LEAK = 7``, ``os.environ["UNITS"] =
    "mm"``). Its subscripts are values."""
    found: set = set()
    pending = [target]
    while pending:
        target = pending.pop()
        if isinstance(target, ast.Starred):
            pending.append(target.value)
            continue
        if isinstance(target, (ast.Tuple, ast.List)):
            pending.extend(target.elts)
            continue
        if not isinstance(target, (ast.Attribute, ast.Subscript)):
            continue
        root, attribute = target, False
        while isinstance(root, (ast.Attribute, ast.Subscript)):
            if isinstance(root, ast.Subscript):
                verdict = _value(root.slice, scope)
                if verdict is True:
                    return True
                found.update(verdict)
            else:
                attribute = True
            root = root.value
        if isinstance(root, ast.Name) and root.id == scope.first:
            found.add(((_FIRST,), True))
        elif not (isinstance(root, ast.Name) and not attribute and root.id in scope.made):
            return True
    return frozenset(found)


def _defined(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef, scope: _Scope) -> Any:
    """What defining a function or a class does: its decorators, each called on what it defines; a function's
    defaults; a class's bases and keywords, each base's ``__init_subclass__`` and its metaclass called on it, and
    its body, which runs as it is defined. In a function, a function's body too: one defined there runs by names no
    resolution reaches, so it counts where it is defined."""
    verdict: Any = _NOTHING
    for decorator in node.decorator_list:
        verdict = _with(verdict, _value(decorator, scope))
        verdict = _with(verdict, _call(ast.Call(func=decorator, args=[], keywords=[]), scope, False))
    if isinstance(node, ast.ClassDef):
        for base in node.bases:
            verdict = _with(verdict, _value(base, scope))
            chain = _chain(base)
            if chain is not None and not scope.local(chain[0]):
                verdict = _with(verdict, frozenset({((*chain, "__init_subclass__"), False)}))
        for keyword in node.keywords:
            verdict = _with(verdict, _value(keyword.value, scope))
            if keyword.arg == "metaclass":
                verdict = _with(verdict, _call(ast.Call(func=keyword.value, args=[], keywords=[]), scope, False))
        return _with(verdict, _doing(node.body, scope, False)[0])
    for default in [*node.args.defaults, *node.args.kw_defaults]:
        verdict = _with(verdict, _value(default, scope))
    if scope.names is not None:
        verdict = _with(verdict, _function(node, scope))
    return verdict


def _function(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda, outer: _Scope) -> Any:
    """What a call of a function does beyond its own names: its body's statements (``_doing``) in its scope
    (``_inner``)."""
    scope = _inner(node, outer)
    if isinstance(node, ast.Lambda):
        return _value(node.body, scope)
    return _doing(node.body, scope, False)[0]


def _parts(node: ast.stmt, scope: _Scope, top: bool) -> tuple[Any, list[tuple[ast.AST, str]]]:
    """What a statement does apart from the statements it holds, and where those are (``(holder, field)``): a
    value it computes, a call it makes for what it does -- an expression statement's, a value thrown away (``_ =
    random.seed(1)``) --, a target it stores in, a header's test, iterable or context, a handler's type, a match's
    subject and guards; an import, a ``global``, ``pass``, ``break`` or ``continue`` nothing. At a module's top
    level (``top``), the block under ``if __name__ == "__main__":`` is the program's, which no build's load runs
    (its ``else`` does)."""
    values: list = []
    deeds: list = []
    stores: list = []
    blocks: list[tuple[ast.AST, str]] = []
    verdict: Any = _NOTHING
    if isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.Pass, ast.Break, ast.Continue)) \
            or type(node).__name__ == "TypeAlias":
        return _NOTHING, []
    if isinstance(node, ast.Expr):
        if isinstance(node.value, (ast.Yield, ast.YieldFrom, ast.Await, ast.NamedExpr)):
            values.append(node.value)  # what it hands on, or binds
        elif not isinstance(node.value, ast.Constant):
            deeds.append(node.value)
    elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        stores.extend(targets)
        if node.value is not None:
            thrown = not isinstance(node, ast.AugAssign) and all(_throwaway(target) for target in targets)
            (deeds if thrown else values).append(node.value)
    elif isinstance(node, ast.Delete):
        stores.extend(node.targets)
    elif isinstance(node, ast.Return):
        values.append(node.value)
    elif isinstance(node, ast.Raise):
        values += [node.exc, node.cause]
    elif isinstance(node, ast.Assert):
        values += [node.test, node.msg]
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        verdict = _defined(node, scope)
    elif isinstance(node, ast.If):
        values.append(node.test)
        guard = _program_guard(node.test) if top else None
        blocks += [(node, field) for field, program in (("body", True), ("orelse", False)) if guard is not program]
    elif isinstance(node, ast.While):
        values.append(node.test)
        blocks += [(node, "body"), (node, "orelse")]
    elif isinstance(node, (ast.For, ast.AsyncFor)):
        values.append(node.iter)
        stores.append(node.target)
        blocks += [(node, "body"), (node, "orelse")]
    elif isinstance(node, (ast.With, ast.AsyncWith)):
        for item in node.items:
            values.append(item.context_expr)
            if item.optional_vars is not None:
                stores.append(item.optional_vars)
        blocks.append((node, "body"))
    elif isinstance(node, ast.Try) or type(node).__name__ == "TryStar":
        blocks += [(node, "body"), (node, "orelse"), (node, "finalbody")]
        for handler in node.handlers:
            values.append(handler.type)
            blocks.append((handler, "body"))
    elif type(node).__name__ == "Match":
        values.append(node.subject)
        for case in node.cases:
            values.append(case.guard)
            blocks.append((case, "body"))
    else:
        return True, []
    for each in values:
        verdict = _with(verdict, _value(each, scope))
    for each in deeds:
        if isinstance(each, ast.Call):
            verdict = _with(verdict, _call(each, scope, True))
            for part in [each.func, *each.args, *(keyword.value for keyword in each.keywords)]:
                verdict = _with(verdict, _value(part, scope))
        else:
            verdict = _with(verdict, _value(each, scope, True))
    for each in stores:
        verdict = _with(verdict, _store(each, scope))
    return verdict, blocks


def _doing(body: list[ast.stmt], scope: _Scope, top: bool, counter: list[int] | None = None) -> tuple[Any, list]:
    """What statements do beyond their own names (``_parts``): the verdict of them all, and, numbered in order
    where ``counter`` is given, per statement that can act ``(number, statement, its own verdict, [(holder, field,
    what those statements do)])``."""
    verdict: Any = _NOTHING
    entries: list = []
    for node in body:
        number = -1
        if counter is not None:
            number = counter[0]
            counter[0] += 1
        own, blocks = _parts(node, scope, top)
        verdict = _with(verdict, own)
        inner = []
        for holder, field in blocks:
            held, found = _doing(getattr(holder, field), scope, top, counter)
            verdict = _with(verdict, held)
            if found:
                inner.append((holder, field, found))
        if counter is not None and (own or inner):
            entries.append((number, node, own, inner))
        if verdict is True and counter is None:
            return True, []
    return verdict, entries


def _kept(entries: list, acting: frozenset[int]) -> list[ast.stmt]:
    """The statements of ``entries`` that act (``acting``, their numbers): a simple one, a ``def`` or a ``class``
    whole, a compound one with its header and, of the statements it holds, those that act -- a ``pass`` where none
    of a body's does, at that body's place: every node has the place it had, and none is walked to set one."""
    kept: list[ast.stmt] = []
    for number, node, _own, inner in entries:
        held: dict[tuple[int, str], list[ast.stmt]] = {}
        for holder, field, found in inner:
            statements = _kept(found, acting)
            if statements:
                held[(id(holder), field)] = statements
        if number not in acting and not held:
            continue
        fields = [field for field in ("body", "orelse", "finalbody") if isinstance(getattr(node, field, None), list)]
        handlers = list(getattr(node, "handlers", ())) + list(getattr(node, "cases", ()))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) or not (fields or handlers):
            kept.append(node)
            continue
        pruned = copy.copy(node)
        for field in fields:
            setattr(pruned, field, held.get((id(node), field))
                    or ([ast.copy_location(ast.Pass(), node.body[0])] if field == "body" else []))
        each_pruned = []
        for handler in handlers:
            each = copy.copy(handler)
            each.body = held.get((id(handler), "body")) or [ast.copy_location(ast.Pass(), handler.body[0])]
            each_pruned.append(each)
        if hasattr(node, "handlers"):
            pruned.handlers = each_pruned
        if hasattr(node, "cases"):
            pruned.cases = each_pruned
        kept.append(pruned)
    return kept


class _Reading:
    """A file's statements, read for what they do beyond their own names, once per digest of its bytes: per
    top-level statement that can act, what it does (``_doing``), and per function the file defines, by its name and
    first line (its code's ``co_name`` and ``co_firstlineno``), what a call of it does, read when first asked."""

    __slots__ = ("name", "digest", "made", "objects", "entries", "functions")

    def __init__(self, name: str, file_digest: str, tree: ast.Module) -> None:
        self.name, self.digest = name, file_digest
        self.made, self.objects = _made(tree), _objects(tree)
        self.entries = _doing(tree.body, _Scope(None, self.made, self.objects), True, [0])[1]
        self.functions: dict[tuple[str, int], Any] = {}
        _TREES[(name, file_digest)] = (tree, None)
        while len(_TREES) > _TREES_HELD:
            _TREES.popitem(last=False)

    def verdicts(self) -> list[tuple[int, Any]]:
        """Each top-level statement's own verdict, by its number."""
        found = []
        pending = list(self.entries)
        while pending:
            number, _node, own, inner = pending.pop()
            if own:
                found.append((number, own))
            for _holder, _field, entries in inner:
                pending.extend(entries)
        return found

    def function(self, code: types.CodeType) -> Any:
        """What a call of the function whose code is ``code`` does (``_function``); True where the file no longer
        holds these bytes, or holds no such function."""
        key = (code.co_name, code.co_firstlineno)
        found = self.functions.get(key)
        if found is None:
            found = self.functions[key] = self._function(key)
        return found

    def _function(self, key: tuple[str, int]) -> Any:
        held = _TREES.get((self.name, self.digest))
        if held is None:
            try:
                data = Path(self.name).read_bytes()
                if hashlib.sha256(data).hexdigest() != self.digest:
                    return True
                held = (ast.parse(data, filename=self.name), None)
            except (OSError, SyntaxError, ValueError, RecursionError, MemoryError):
                return True
        tree, index = held
        if index is None:
            index = {}
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    first = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
                    index.setdefault((node.name, first), []).append(node)
                elif isinstance(node, ast.Lambda):
                    index.setdefault(("<lambda>", node.lineno), []).append(node)
        _TREES[(self.name, self.digest)] = (tree, index)
        _TREES.move_to_end((self.name, self.digest))
        while len(_TREES) > _TREES_HELD:
            _TREES.popitem(last=False)
        nodes = index.get(key)
        if not nodes:
            return True
        module = _Scope(None, self.made, self.objects)
        verdict: Any = _NOTHING
        for node in nodes:
            verdict = _with(verdict, _function(node, module))
        return verdict


def _reading(path: str | os.PathLike, compiled: str | None, data: bytes | None = None) -> Any:
    """What the statements of the module at ``path`` do (``_Reading``), of the bytes the script's load compiled it
    from (``compiled``, their SHA-256: ``previous.compiled``), as the load handed them over (``data``,
    ``build._source_code``) or read again from the file; ``CHANGED`` where the file no longer holds them, or, with
    no digest to hold them to, does not parse; ``BYTES`` where they are those bytes and nest past what a parse here
    reaches; None for a module of no source (a compiled extension's load is the author's to say)."""
    name = os.fspath(path)
    if not name.endswith((".py", ".pyw")):
        return None
    name = os.path.realpath(name)
    if compiled is not None and (name, compiled) in _READINGS:
        _READINGS.move_to_end((name, compiled))
        return _READINGS[(name, compiled)]
    if data is None:
        try:
            data = Path(name).read_bytes()
        except OSError:
            return CHANGED
    found_digest = hashlib.sha256(data).hexdigest()
    if compiled is not None and found_digest != compiled:
        return CHANGED
    found = _READINGS.get((name, found_digest))
    if found is None:
        try:
            found = _Reading(name, found_digest, ast.parse(data, filename=name))
        except (SyntaxError, ValueError):
            if compiled is None:
                return CHANGED  # bytes that do not parse are not those the module ran from
            found = BYTES  # the load compiled them: a parse here that refuses them is no change
        except (RecursionError, MemoryError):
            found = BYTES
        _READINGS[(name, found_digest)] = found
        while len(_READINGS) > _HELD:
            _READINGS.popitem(last=False)
    return found


# What a call can name and change nothing, made for its value or for what it does (``_classified``): a builtin that
# computes, converts or checks (``print`` writes to the terminal, which no build reads), and the functions of a module
# of pure arithmetic.
_PURE_BUILTINS = frozenset({
    "abs", "all", "any", "bool", "chr", "complex", "dict", "divmod", "enumerate", "float", "format", "frozenset",
    "hash", "int", "isinstance", "issubclass", "len", "list", "max", "min", "ord", "pow", "print", "range", "repr",
    "reversed", "round", "set", "slice", "sorted", "str", "sum", "tuple", "type", "zip", "ArithmeticError",
    "AssertionError", "Exception", "IndexError", "KeyError", "NotImplementedError", "RuntimeError", "TypeError",
    "ValueError", "ZeroDivisionError"})
_PURE_MODULES = frozenset({"math", "cmath"})
# What a call made through one of these does nothing beyond its value, made for either: a builtin of
# ``_PURE_BUILTINS``; and what one made through these acts on what it names, made for either.
_QUIET = frozenset(id(getattr(builtins, name)) for name in _PURE_BUILTINS if hasattr(builtins, name))
_ACTING = frozenset(id(getattr(builtins, name)) for name in ("setattr", "delattr", "exec", "eval", "__import__"))
_TYPE_MRO = type.__dict__["__mro__"]
_TYPE_DICT = type.__dict__["__dict__"]


def _mro(klass: Any, name: str) -> Any:
    """``name`` as ``klass`` or a class it derives from defines it, read without running anything; ``_MISSING``."""
    try:
        bases = _TYPE_MRO.__get__(klass)
    except TypeError:
        return _MISSING
    for base in bases:
        namespace = _TYPE_DICT.__get__(base)
        if name in namespace:
            return namespace[name]
    return _MISSING


def _own_dict(obj: Any) -> dict:
    try:
        found = object.__getattribute__(obj, "__dict__")
    except Exception:  # noqa: BLE001 - no ``__dict__``: none of its own
        return {}
    return found if type(found) is dict else {}


def _attribute(obj: Any, name: str, instance: bool) -> tuple[Any, bool, Any]:
    """``obj.name`` as the code that runs it would find it, read without running anything -- a module's binding,
    a class's attribute through its bases, an instance's own or its class's (``instance``: ``obj`` is a class that
    stands for an instance of it) -- with whether it is a method called on its object (``selfish``) and of which
    class."""
    if not instance:
        if issubclass(type(obj), types.ModuleType):
            return _own_dict(obj).get(name, _MISSING), False, None
        if not issubclass(type(obj), type):
            own = _own_dict(obj)
            if name in own:
                return own[name], False, None
            obj, instance = type(obj), True
    found = _mro(obj, name)
    if issubclass(type(found), staticmethod):
        return found.__func__, False, None
    if issubclass(type(found), classmethod):
        return found.__func__, True, obj
    if instance and issubclass(type(found), types.FunctionType):
        return found, True, obj
    return found, False, None


def _first_party_class(klass: Any) -> bool:
    from cad._engine.kernel.trace import first_party_file

    module = sys.modules.get(_TYPE_DICT.__get__(klass).get("__module__"))
    file = _own_dict(module).get("__file__") if module is not None else None
    return isinstance(file, str) and first_party_file(file)


def _callees(chain: tuple[str, ...], deed: bool, context: tuple[dict, dict, Any]) -> list[Any]:
    """What a call made through ``chain`` runs, as ``context`` -- the namespace, closure cells and class (for
    ``_FIRST``) of the code that makes it -- binds the names (``_classified``)."""
    namespace, cells, owner = context
    head = chain[0]
    if head == _SUPER:
        return _above(chain[1], deed, context)
    if head == _MADE_BY:
        return _made_by(chain[1], chain[2], context)
    if head == _FIRST:
        if owner is None:
            return [True] if deed else []
        obj, instance = owner, True
    else:
        obj = cells.get(head, namespace.get(head, vars(builtins).get(head, _MISSING)))
        instance = False
    selfish, where = False, None
    for name in chain[1:]:
        if obj is _MISSING:
            break
        obj, selfish, where = _attribute(obj, name, instance)
        instance = False
    if obj is _MISSING or instance:
        return [True] if deed else []
    return _classified(obj, deed, selfish, where)


def _above(name: str, deed: bool, context: tuple[dict, dict, Any]) -> list[Any]:
    """What ``super().name(...)`` runs in a method called on its object (``context``'s class, which stands for it):
    ``name`` as the first class after the method's own (its ``__class__`` cell) in that object's method resolution
    order defines it, read without running anything, and called on the same object (``_classified``)."""
    namespace, cells, owner = context
    unnamed = [True] if deed else []
    klass = cells.get("__class__", _MISSING)
    if owner is None or namespace.get("super", builtins.super) is not builtins.super:
        return unnamed
    try:
        bases = _TYPE_MRO.__get__(owner)
    except TypeError:
        return unnamed
    after = next((index for index, base in enumerate(bases) if base is klass), None)
    if after is None:
        return unnamed
    for base in bases[after + 1:]:
        held = _TYPE_DICT.__get__(base)
        if name in held:
            found = held[name]
            break
    else:
        return unnamed
    if issubclass(type(found), staticmethod):
        return _classified(found.__func__, deed, False, None)
    if issubclass(type(found), (classmethod, types.FunctionType)):
        return _classified(getattr(found, "__func__", found), deed, True, owner)
    return _classified(found, deed, False, None)


def _made_by(maker: tuple[str, ...], name: str, context: tuple[dict, dict, Any]) -> list[Any]:
    """What ``obj.name(...)`` runs on a function's local object bound only to what calls through ``maker`` made: where
    ``maker`` names a class (as ``context`` binds its names), ``name`` as the class finds it for an instance, called on
    that object, its own (``_classified``, made for its value); else nothing, the code's own object. Not where a
    first-party ``__new__`` or metaclass makes the class's objects, which may be another's."""
    from cad._engine.kernel.trace import first_party_file

    namespace, cells, _owner = context
    klass = cells.get(maker[0], namespace.get(maker[0], vars(builtins).get(maker[0], _MISSING)))
    for part in maker[1:]:
        if klass is _MISSING:
            return []
        klass = _attribute(klass, part, False)[0]
    if not issubclass(type(klass), type) or _first_party_class(type(klass)):
        return []
    new = _mro(klass, "__new__")
    if issubclass(type(new), staticmethod):
        new = new.__func__
    if issubclass(type(new), types.FunctionType) and first_party_file(new.__code__.co_filename):
        return []
    found, selfish, where = _attribute(klass, name, True)
    return [] if found is _MISSING else _classified(found, False, selfish, where)


# What build123d makes as it builds: its objects (a ``Box``, a ``Circle``, a ``Line``) and its operations (``extrude``,
# ``fillet``, ``add``, a sheet's ``flange`` or ``jog``), each of which, made for what it does, adds what it makes to the
# builder that is active where it is made (``_builds``) -- and not ``Text``, which registers fonts with OCCT's font
# manager, for the process.
_BUILDING = frozenset({"build123d.objects_part", "build123d.objects_sketch", "build123d.objects_curve",
                       "build123d.operations_generic", "build123d.operations_part", "build123d.operations_sketch",
                       "build123d.operations_sheet"})
_NOT_BUILDING = frozenset({("build123d.objects_sketch", "Text")})
_TYPE_QUALNAME = type.__dict__["__qualname__"]


def _builds(obj: Any, selfish: bool) -> bool:
    """Whether calling ``obj`` makes one of build123d's objects or runs one of its operations (``_BUILDING``),
    a class or a function defined at its module's level and not called on an object: made for what it does, it
    adds what it makes to the builder active where it is made, which a ``with`` the load ran made -- one whose value
    a body counts where it reads it -- or none, and changes nothing else a build reads."""
    if selfish:
        return False
    if issubclass(type(obj), type):
        module, name = _TYPE_DICT.__get__(obj).get("__module__"), _TYPE_QUALNAME.__get__(obj)
    elif issubclass(type(obj), types.FunctionType):
        module, name = obj.__module__, obj.__qualname__
    else:
        return False
    return module in _BUILDING and isinstance(name, str) and "." not in name and (module, name) not in _NOT_BUILDING


def _classified(obj: Any, deed: bool, selfish: bool, where: Any) -> list[Any]:
    """What calling ``obj`` runs: ``(function, selfish, class)`` for a function of a first-party module, whose body
    decides -- itself, a method's (called on its object: ``selfish``), a class's ``__new__``, ``__init__`` and
    ``__post_init__`` (a dataclass's made ones by its fields' default factories), a callable object's ``__call__``,
    unwrapped through a method, a ``functools.partial`` or a wrapper's ``__wrapped__``, and each function a
    dispatcher made of one holds (``_dispatched``) --; nothing for a builtin of
    ``_PURE_BUILTINS`` or a function of ``_PURE_MODULES``; True (it acts) for ``setattr``, ``delattr``, ``exec``,
    ``eval``, ``__import__``, a class a first-party metaclass makes, or a function whose code no file holds; and
    for anything else -- a library's, a model, whose build is no effect on another body -- nothing for a value and
    True for a deed, but nothing for either where it is one of build123d's objects or operations (``_builds``)."""
    from cad._engine.kernel.trace import first_party_file

    unnamed = [True] if deed else []
    for _ in range(_DEPTH):
        kind = type(obj)
        if issubclass(kind, functools.partial):
            obj = obj.func
        elif issubclass(kind, (staticmethod, classmethod)):
            obj = obj.__func__
        elif issubclass(kind, types.MethodType):
            bound = obj.__self__
            obj, selfish, where = obj.__func__, True, bound if issubclass(type(bound), type) else type(bound)
        elif id(obj) in _QUIET or (issubclass(kind, types.BuiltinFunctionType)
                                   and getattr(obj, "__module__", None) in _PURE_MODULES):
            return []
        elif id(obj) in _ACTING:
            return [True]
        elif issubclass(kind, types.FunctionType):
            if first_party_file(obj.__code__.co_filename):
                return [(obj, selfish, where)]
            wrapped = _own_dict(obj).get("__wrapped__", _MISSING)
            if wrapped is _MISSING:
                return [] if _builds(obj, selfish) else unnamed
            made_of = wrapped.__func__ if issubclass(type(wrapped), (staticmethod, classmethod)) else wrapped
            held = _dispatched(obj) if (issubclass(type(made_of), types.FunctionType)
                                        and first_party_file(made_of.__code__.co_filename)) else None
            if held is not None:
                # A dispatcher made of the model's own function: a call runs one of those it holds.
                found = []
                for _cls, each in held:
                    found += _classified(each, deed, False, None)
                return found
            obj, selfish, where = wrapped, False, None
        elif issubclass(kind, type):
            if not _first_party_class(obj):
                return [] if _builds(obj, selfish) else unnamed
            if _first_party_class(kind):
                return [True]
            found: list[Any] = []
            for name in ("__new__", "__init__", "__post_init__"):
                member = _mro(obj, name)
                if issubclass(type(member), (staticmethod, classmethod)):
                    member = member.__func__
                if not issubclass(type(member), types.FunctionType):
                    continue
                if first_party_file(member.__code__.co_filename):
                    found.append((member, True, obj))
                elif member.__code__.co_filename.startswith("<"):
                    for field in _own_dict(obj).get("__dataclass_fields__", {}).values():
                        factory = getattr(field, "default_factory", None)
                        if callable(factory):
                            found += _classified(factory, False, False, None)
            return found
        else:
            own = _own_dict(obj)
            if own.get("__xbf_model__") is True:
                return unnamed
            if issubclass(kind, functools.singledispatchmethod) and "dispatcher" in own:
                obj, selfish, where = own["dispatcher"], False, None
                continue
            call = _mro(kind, "__call__")
            if issubclass(type(call), types.FunctionType) and first_party_file(call.__code__.co_filename):
                return [(call, True, kind)]
            if "__wrapped__" not in own:
                return unnamed
            obj, selfish, where = own["__wrapped__"], False, None
    return [True]


def _dispatched(function: Any) -> list[tuple[Any, Any]] | None:
    """Each type a dispatcher holds with the function it runs for it (``functools.singledispatch``'s
    ``registry``, which ``register`` adds to wherever it is called), where ``function`` is one; else None."""
    own = _own_dict(function)
    registry = own.get("registry")
    if not isinstance(registry, (dict, types.MappingProxyType)) or not callable(own.get("dispatch")):
        return None
    return list(registry.items())


def _cells(function: types.FunctionType) -> dict[str, Any]:
    found = {}
    for name, cell in zip(function.__code__.co_freevars, function.__closure__ or ()):
        try:
            found[name] = cell.cell_contents
        except ValueError:  # a cell nothing has filled yet
            pass
    return found


def _acts(verdict: Any, namespace: dict | None) -> bool:
    """Whether code whose verdict is ``verdict`` (``_doing``) acts beyond its own names, its calls followed by what
    ``namespace`` binds their names to (``_callees``), and from a first-party function by what its body does
    (``_Reading.function``) -- its first parameter's object its own where it is a method called on it, what
    ``super()`` reaches in it called on that object (``_above``), its caller's where it is not."""
    from cad._engine import previous

    if verdict is True:
        return True
    pending = [(chain, deed, (namespace or {}, {}, None)) for chain, deed in verdict]
    seen: set[tuple[int, bool, int]] = set()
    while pending:
        chain, deed, context = pending.pop()
        for target in _callees(chain, deed, context):
            if target is True:
                return True
            function, selfish, owner = target
            if (id(function), selfish, id(owner)) in seen:
                continue
            seen.add((id(function), selfish, id(owner)))
            code = function.__code__
            reading = _reading(code.co_filename, previous.compiled(code.co_filename))
            body = reading.function(code) if isinstance(reading, _Reading) else True
            if body is True:
                return True
            inner = (function.__globals__, _cells(function), owner if selfish else None)
            for called, made_for_deed in body:
                if called[0] in (_FIRST, _SUPER) and not selfish:
                    if made_for_deed:
                        return True  # on what it was handed: its caller's
                    continue
                if called == (_FIRST,):
                    continue  # on its own object
                pending.append((called, made_for_deed and called[0] not in (_FIRST, _SUPER), inner))
    return False


def effects(path: str | os.PathLike, compiled: str | None, data: bytes | None = None,
            namespace: dict | None = None) -> Any:
    """The code of the module at ``path``'s top-level statements that act beyond its own names, compiled as a
    module's -- a name it reads is the module's, whatever binds it --, or None where it has none: what the walk
    reads as it reads a function (``Symbols._load``), so they count by their instructions and by what they reach,
    and a comment, a blank line or a moved line changes nothing. A statement acts where it stores on what the
    module did not make, or makes a call that acts (``_doing``): one made for what it does, through a library -- but
    one of build123d's objects or operations, which adds to the builder a ``with`` of the load made (``_builds``) --
    or a name no source binds; or one made for its value, a binding's included, whose callee's body acts, the callee
    found by what ``namespace`` -- the module's, after its load -- binds the call's names to (``_acts``); with no
    ``namespace``, a call made for its value is taken to do nothing beyond it. Of the bytes the script's load
    compiled the module from (``_reading``); ``CHANGED`` where the file no longer holds them. Once per file, digest
    and statements that act: the code names the file it is of. ``BYTES`` where the statements are the bytes the load
    ran and cannot be read here one by one (nested past what a parse or a compile reaches): the module counts by its
    bytes, the same answer for the same bytes."""
    reading = _reading(path, compiled, data)
    if not isinstance(reading, _Reading):
        return reading
    try:
        acting = frozenset(number for number, verdict in reading.verdicts() if _acts(verdict, namespace))
    except (RecursionError, MemoryError):
        return BYTES
    if not acting:
        return None
    key = (reading.name, reading.digest, acting)
    found = _EFFECTS.get(key)
    if found is not None:
        _EFFECTS.move_to_end(key)
        return found
    try:
        found = compile(ast.Module(body=_kept(reading.entries, acting), type_ignores=[]), reading.name, "exec",
                        dont_inherit=True)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        found = BYTES  # bytes the load ran that do not compile here: what they do is known by the bytes alone
    _EFFECTS[key] = found
    while len(_EFFECTS) > _HELD:
        _EFFECTS.popitem(last=False)
    return found


# Per script, per file of a first-party module its loads in this process ran: a digest of what the module's top-level
# statements that act beyond its own names reach, as a load here last ran them (``unsettled``). A module that has
# none is not here. A worker builds one script, so a script's are its process's.
_RAN: dict[str, dict[str, str]] = {}


def unsettled(script: str | os.PathLike, modules: list[str]) -> str | None:
    """The file of a first-party module whose top-level statements that act beyond its own names (``effects``) an
    earlier load of ``script`` in this process ran, and that this load -- of ``modules``, each first-party module it
    imported -- did not run as they were: edited, a function they call edited, a value they read changed, removed,
    or the module no longer imported (``Symbols.ran``: what they reach, as a body's key holds it). What one did may
    remain in the process (a value stored on a library, a library's option set), where a build in a fresh process
    would not find it, so no build here can say it makes what a build there would (``build.Unsettled``). None where
    this load ran each as an earlier one did, or none ran before. A statement run again as it was is taken to do
    again what it did (``random.seed(1)``, ``bd.LEAK = 7``)."""
    now = Symbols(loaded=set(modules)).ran()
    ran = _RAN.setdefault(os.path.realpath(script), {})
    found = next((file for file, ran_digest in ran.items() if now.get(file) != ran_digest), None)
    for file, now_digest in now.items():
        ran.setdefault(file, now_digest)
    if found is not None:
        ran[found] = ""  # what both loads ran stays in the process: no later load of it here is settled either
    return found


def _hash(parts: list[str]) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:32]


class _Node:
    """One function or class reached: the ``(symbol, hash)`` pairs it contributes (its own
    and each global binding its code reads), the functions and classes it reaches, and the
    modules that fall back to their bytes, each with the reason."""

    __slots__ = ("pairs", "children", "fallbacks", "content", "owners", "dynamic")

    def __init__(self) -> None:
        self.pairs: set[tuple] = set()
        self.children: list[Any] = []
        self.fallbacks: list[tuple[tuple[str, Path], str]] = []
        self.content = ""
        # The first reference in it that names what it reaches only when it runs (``Symbols.dynamic``).
        self.dynamic: str | None = None
        # Per pair, the module whose binding or code it is: what a build closure lists it under.
        self.owners: dict[tuple, str | None] = {}

    def add(self, pair: tuple, owner: str | None) -> None:
        self.pairs.add(pair)
        self.owners.setdefault(pair, owner)


class Symbols:
    """One build's resolution of body keys, shared by the build's bodies: what each object
    reached hashes to is worked out once a build, against the namespaces as they are when
    the first body asks. ``loaded`` names the first-party modules the script's load
    imported: a module a function imports inside itself is followed by value only if the
    load imported it (otherwise whether it is in memory would depend on which bodies ran)."""

    def __init__(self, resolved: dict[str, list] | None = None, loaded: set[str] | None = None,
                 base: Path | None = None) -> None:
        self.resolved = {} if resolved is None else resolved
        # The build's folder (the script's): a path value inside it counts relative to it, so
        # a model moved with its folder keeps its key.
        self.base = None if base is None else str(Path(base).resolve())
        self.loaded = set(sys.modules) if loaded is None else loaded
        self._nodes: dict[int, _Node] = {}
        self._held: list[Any] = []
        self._building: set[int] = set()
        self._first_party_modules: dict[str, bool] = {}
        self._closures: dict[tuple[str, Path], str] = {}
        self._stars: dict[str, str | None] = {}
        self._reached: dict[int, tuple] = {}
        self._files: dict[str, str | None] = {}  # per module name, ``_module_file``
        self._closure_files: dict[tuple[str, Path], dict[Path, str]] = {}
        self._dynamic: dict[int, tuple[str | None, frozenset[str]]] = {}
        self._real: dict[Path, str] = {}
        # What the load's own statements reach beyond its modules' names (``_load``), and per body function
        # what its own code reaches without them (``bindings``).
        self._load_reach: tuple[set[tuple], dict[tuple, str | None], dict[tuple[str, Path], str]] | None = None
        self._own: dict[int, frozenset] = {}
        # The modules the load imported whose top-level statements cannot be read one by one (``_effects``).
        self._unread: list[tuple[str, Path]] = []

    # --- the key -------------------------------------------------------------------------

    def _walk(self, roots: list[Any], skipped: frozenset[int] = frozenset()) -> tuple[
            set[tuple], dict[tuple, str | None], dict[tuple[str, Path], str], list[str]]:
        """What ``roots`` reach, followed from each through the functions, classes and models it
        holds (``skipped`` not followed): its ``(symbol, hash)`` pairs, the module each pair is
        owned by, the modules that fall back to their bytes with why, and each reference met that
        names what it reaches only when it runs."""
        pairs: set[tuple] = set()
        owners: dict[tuple, str | None] = {}
        fallbacks: dict[tuple[str, Path], str] = {}
        dynamic: list[str] = []
        seen: set[int] = set()
        pending = list(roots)
        while pending:
            obj = pending.pop()
            if id(obj) in seen or id(obj) in skipped:
                continue
            seen.add(id(obj))
            node = self._node(obj)
            pairs |= node.pairs
            for pair, owner in node.owners.items():
                owners.setdefault(pair, owner)
            for target, reason in node.fallbacks:
                fallbacks.setdefault(target, reason)
            if node.dynamic is not None:
                dynamic.append(node.dynamic)
            pending.extend(node.children)
        return pairs, owners, fallbacks, dynamic

    def _reach(self, function: Any) -> tuple[set[tuple], dict[tuple, str | None], dict[tuple[str, Path], str]]:
        """What a body's function reaches: its ``(symbol, hash)`` pairs, the module each
        pair is owned by, and the modules that fall back to their bytes, with why -- its own
        code's, and what the script's load did beyond its modules' names (``_load``), which
        every body the load serves is made of. Once a build per function."""
        found = self._reached.get(id(function))
        if found is not None:
            return found
        pairs, owners, fallbacks, dynamic = self._walk([function])
        self._own[id(function)] = frozenset(pairs)
        own_fallbacks = set(fallbacks)
        load_pairs, load_owners, load_fallbacks = self._load()
        pairs |= load_pairs
        for pair, owner in load_owners.items():
            owners.setdefault(pair, owner)
        for target, reason in load_fallbacks.items():
            fallbacks.setdefault(target, reason)
        if fallbacks:
            # A module's bytes say nothing of what its load made of the run's arguments (a parsed namespace, a
            # table chosen by a flag): those count with it, as a function that reads them counts them
            # (``_arguments_digest``), as a binding of the body's own module.
            own = getattr(function, "__module__", None)
            pair = (f"{own}:sys.argv", _arguments_digest())
            pairs.add(pair)
            owners.setdefault(pair, own)
        self._held.append(function)
        found = self._reached[id(function)] = (pairs, owners, fallbacks)
        # The files the key takes by their bytes, and the first reference that reaches code by a name
        # no source spells: in the code walked, or anywhere in a file the body's own reach takes by its
        # bytes, which is not walked. What the load ran reached what it reached as it loaded: every module
        # that loaded is the load's, followed by value where a body reads it.
        covered: set[str] = set()
        for target in sorted(fallbacks):
            for file, file_digest in self._bytes(target).items():
                real = self._real.get(file)
                if real is None:
                    real = self._real[file] = os.path.normcase(os.path.realpath(file))
                covered.add(real)
                spot = _facts(file, file_digest)[5] if target in own_fallbacks else None
                if spot is not None:
                    dynamic.append(f"{target[0]}: {file.name}: {spot}")
        self._dynamic[id(function)] = (min(dynamic, default=None), frozenset(covered))
        return found

    def _load(self) -> tuple[set[tuple], dict[tuple, str | None], dict[tuple[str, Path], str]]:
        """What the script's load did beyond its modules' names, as ``_walk`` gives it: per first-party module
        the load imported, its top-level statements that act beyond its own names (``_effects``), read as a
        function over the module's namespace -- ``EFFECTS`` of that module, so a rebuild names them so. A model
        one of them calls is not followed: its build is no effect on another body, and a body that calls it
        reaches it itself. A module whose file is no longer the bytes the load ran is a change no key can name:
        every body of the build runs. One whose statements cannot be read one by one counts by its bytes
        (``BYTES``). Once a build."""
        if self._load_reach is None:
            roots, unkeyable, models = self._effects()
            pairs, owners, fallbacks, _dynamic = self._walk([function for _name, _file, function in roots], models)
            for name, file in unkeyable:
                pair = ("unkeyable", f"{name}: {Path(file).name} changed after the script's load ran it",
                        next(_UNKEYABLE))
                pairs.add(pair)
                owners[pair] = name
            for target in self._unread:
                fallbacks.setdefault(target, _UNREAD)
            self._load_reach = (pairs, owners, fallbacks)
        return self._load_reach

    def _effects(self) -> tuple[list[tuple[str, str, Any]], list[tuple[str, str]], frozenset[int]]:
        """Per first-party module the script's load imported, its top-level statements that act beyond its own
        names (``effects``, their calls followed through the module's namespace as the load left it) as a function
        over that namespace, ``(name, file, function)``; the modules whose file is no longer the bytes the load ran,
        ``(name, file)``; and the functions of the models the modules define, which the walk does not follow. The
        modules whose statements cannot be read one by one (``BYTES``) are ``_unread``, each as a module that falls
        back to its bytes is named."""
        from cad._engine import previous

        roots: list[tuple[str, str, Any]] = []
        models: set[int] = set()
        unkeyable: list[tuple[str, str]] = []
        self._unread = []
        for name in sorted(self.loaded):
            file = self._module_file(name)
            module = sys.modules.get(name)
            if file is None or module is None:
                continue
            for value in list(vars(module).values()):
                if getattr(value, "__xbf_model__", False) is True and isinstance(
                        getattr(value, "function", None), types.FunctionType):
                    models.add(id(value.function))
            code = effects(file, previous.compiled(file), namespace=vars(module))
            if code is CHANGED:
                unkeyable.append((name, file))
            elif code is BYTES:
                target = self._module_target(name, file)
                if target is None:
                    unkeyable.append((name, file))
                else:
                    self._unread.append(target)
            elif code is not None:
                function = types.FunctionType(code, vars(module), EFFECTS)
                function.__module__, function.__qualname__ = name, EFFECTS
                roots.append((name, file, function))
        self._held.extend(function for _name, _file, function in roots)
        return roots, unkeyable, frozenset(models)

    def ran(self) -> dict[str, str]:
        """Per file of a first-party module the script's load imported whose top-level statements act beyond its
        own names (``_effects``), a digest of what they reach as a body's key holds it -- their code, the code of
        what they call, the values they read, the bytes of a module that falls back --; of a module whose statements
        cannot be read one by one, its bytes; where the file is no longer the bytes the load ran, one no other load
        repeats (``unsettled``)."""
        roots, unkeyable, models = self._effects()
        found: dict[str, str] = {}
        for target in self._unread:
            rows = sorted(f"bytes {each} {each_digest}" for each, each_digest in self._bytes(target).items())
            found[os.path.realpath(target[1])] = hashlib.sha256("\n".join(rows).encode()).hexdigest()
        for _name, file, function in roots:
            pairs, _owners, fallbacks, _dynamic = self._walk([function], models)
            rows = sorted(repr(pair[:2] if pair[0] == "unkeyable" else pair) for pair in pairs)
            for target in sorted(fallbacks):
                rows += sorted(f"bytes {each} {each_digest}" for each, each_digest in self._bytes(target).items())
            found[os.path.realpath(file)] = hashlib.sha256("\n".join(rows).encode()).hexdigest()
        for _name, file in unkeyable:
            found[os.path.realpath(file)] = f"changed {next(_UNKEYABLE)}"
        return found

    def _bytes(self, target: tuple[str, Path]) -> dict[Path, str]:
        """``closure_files`` of a module that falls back to its bytes, once a build."""
        found = self._closure_files.get(target)
        if found is None:
            found = self._closure_files[target] = closure_files(target[1], target[0], self.resolved)
        return found

    def dynamic(self, function: Any) -> tuple[str | None, frozenset[str]]:
        """Whether a body can reach code by a name no source spells -- a computed ``getattr``,
        ``globals()``, ``eval``, ``exec``, ``__import__``, ``importlib``, ``sys.modules``, a module's
        ``__getattr__`` or a module held as a value, in code the walk reads or anywhere in a file its
        key takes by its bytes -- as the first such reference, or None; and the files its key takes by
        their bytes (each as ``os.path.normcase`` of its real path). The import statements of such
        a body say nothing of what it loads: its key holds every module in memory by its bytes
        (``model.BuildContext.loads``)."""
        self._reach(function)
        return self._dynamic[id(function)]

    def bindings(self, function: Any) -> set[str]:
        """The names of its own module's top level that a body's own code reaches reads."""
        prefix = f"{getattr(function, '__module__', None)}:"
        self._reach(function)
        return {pair[0][len(prefix):] for pair in self._own[id(function)]
                if isinstance(pair[0], str) and pair[0].startswith(prefix)}

    def key(self, function: Any) -> tuple[str, list[str]]:
        """A body's key and, sorted, the reasons any module of its reach fell back to its
        bytes (or, where no module holds what cannot be keyed, why it always runs)."""
        pairs, _owners, fallbacks = self._reach(function)
        rows = sorted(repr(pair) for pair in pairs)
        for target in sorted(fallbacks):
            found = self._closures.get(target)
            if found is None:
                hasher = hashlib.sha256()
                for file, file_digest in sorted(self._bytes(target).items()):
                    hasher.update(f"{file}\0{file_digest}\n".encode())
                found = self._closures[target] = hasher.hexdigest()
            rows.append(f"bytes {target[0]} {found}")
        reasons = sorted(f"{target[0]}: {reason}" for target, reason in fallbacks.items())
        reasons += sorted(f"always runs: {pair[1]}" for pair in pairs if pair[0] == "unkeyable")
        return hashlib.sha256("\n".join(rows).encode()).hexdigest(), reasons

    def modules(self, function: Any, *, aliases: dict[str, str] | None = None) -> tuple[dict[str, str], bool]:
        """A body's closure by file: per first-party module file the script's load imported
        or the body reaches, a digest of what the body reaches in it -- its functions' code
        objects (no lines, no docstrings), its classes, the values its bindings hold -- and,
        for a module that falls back, each file of its import closure by its bytes. A module
        the load imported and the body does not reach holds nothing (the empty digest). And
        whether anything the body reaches cannot be keyed (it always runs). The files
        partition the key (``key``): the key is the same exactly when every file's digest is."""
        from cad._engine.kernel.trace import first_party_file

        pairs, owners, fallbacks = self._reach(function)
        root = self._module_file(getattr(function, "__module__", None)) or str(
            Path(function.__code__.co_filename).resolve())
        buckets: dict[str, list[str]] = {}
        for name in self.loaded:
            file = self._module_file(name)
            if file is not None:
                buckets.setdefault(file, [])
        unkeyable = False
        for pair in pairs:
            if pair[0] == "unkeyable":
                unkeyable = True
            file = self._module_file(owners.get(pair)) or root
            # A script renamed after its exact bytes matched its record: compare the symbol's
            # module qualifier under its former spelling. Values and code digests stay exact.
            symbol = pair[0]
            for current, former in (aliases or {}).items():
                if symbol.startswith((current + ":", current + ".")):
                    symbol = former + symbol[len(current):]
                    break
            buckets.setdefault(file, []).append(repr((symbol, *pair[1:])))
        for target in sorted(fallbacks):
            for file, file_digest in self._bytes(target).items():
                buckets.setdefault(str(file), []).append(f"bytes {file_digest}")
        found = {}
        for file, rows in buckets.items():
            if not first_party_file(file):
                continue
            found[file] = hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()[:32]
        return found, unkeyable

    def symbols(self, function: Any) -> dict[str, dict[str, str]]:
        """What ``modules`` digests per file, by name: each binding the body reaches
        (``_CACHE``, a value or what it is bound to) and each function and class of its code
        (``plate``), a short digest of each -- what a build's closure names when a file changed
        (``previous.again``)."""
        from cad._engine.kernel.trace import first_party_file

        pairs, owners, _fallbacks = self._reach(function)
        root = self._module_file(getattr(function, "__module__", None)) or str(
            Path(function.__code__.co_filename).resolve())
        # A name is every pair it stands for: a model's binding (``kit:peg``) and its code
        # (``kit.peg``) are one ``peg``, digested together, in an order no hash seed sets.
        rows: dict[str, dict[str, list[str]]] = {}
        for pair in pairs:
            if pair[0] == "unkeyable":
                continue
            owner = owners.get(pair)
            file = self._module_file(owner) or root
            if not first_party_file(file):
                continue
            name = str(pair[0])
            for prefix in ((f"{owner}:", f"{owner}.") if owner else ()):
                if name.startswith(prefix):
                    name = name[len(prefix):]
                    break
            rows.setdefault(file, {}).setdefault(name, []).append(repr(pair))
        return {file: {name: hashlib.sha256("\n".join(sorted(found)).encode()).hexdigest()[:12]
                       for name, found in named.items()} for file, named in rows.items()}

    def _module_file(self, name: str | None) -> str | None:
        """The file a first-party module was loaded from, or None; once per name (a resolution
        is made against one load)."""
        if not name:
            return None
        if name in self._files:
            return self._files[name]
        found = None
        if self._first_party_module(name):
            file = getattr(sys.modules.get(name), "__file__", None)
            found = str(Path(file).resolve()) if file else None
        self._files[name] = found
        return found

    # --- what is first-party ---------------------------------------------------------------

    def _first_party_module(self, name: str | None) -> bool:
        if not name:
            return False
        found = self._first_party_modules.get(name)
        if found is None:
            from cad._engine.kernel.trace import first_party_file

            module = sys.modules.get(name)
            found = self._first_party_modules[name] = bool(
                module is not None and first_party_file(getattr(module, "__file__", None) or ""))
        return found

    def _walkable(self, function: types.FunctionType) -> bool:
        """A function whose code is the model's: written in a first-party file, or made at
        run time (a dataclass's ``__init__``) in a first-party module."""
        from cad._engine.kernel.trace import first_party_file

        filename = function.__code__.co_filename
        if first_party_file(filename):
            return True
        return filename.startswith("<") and self._first_party_module(function.__module__)

    def _module_target(self, name: str | None, filename: str | None = None) -> tuple[str, Path] | None:
        from cad._engine.kernel.trace import first_party_file

        if name:
            module = sys.modules.get(name)
            file = getattr(module, "__file__", None)
            if file and first_party_file(file):
                return name, Path(file).resolve()
            found = self.resolved.get(name)
            if found is None:
                found = self.resolved[name] = _files(name)
            if found:
                return found[-1]
        if filename and first_party_file(filename):
            return name or Path(filename).stem, Path(filename).resolve()
        return None

    def _fallback(self, node: _Node, module: str | None, reason: str, filename: str | None = None,
                  dynamic: bool = False) -> None:
        """Module ``module`` counts by its bytes for ``node``, with why; ``dynamic``: the reference
        names what it reaches only when it runs (``dynamic``)."""
        if dynamic and node.dynamic is None:
            node.dynamic = f"{module}: {reason}"
        target = self._module_target(module, filename)
        if target is None:
            node.add(("unkeyable", f"{module}: {reason}", next(_UNKEYABLE)), module)
        else:
            node.fallbacks.append((target, reason))

    def _star(self, module: str) -> str | None:
        if module not in self._stars:
            target = self._module_target(module)
            self._stars[module] = None if target is None else _facts(target[1], digest(target[1]))[1]
        return self._stars[module]

    # --- nodes ---------------------------------------------------------------------------

    def _node(self, obj: Any) -> _Node:
        found = self._nodes.get(id(obj))
        if found is not None:
            return found
        self._held.append(obj)  # its id stays its own while the build holds this
        node = _Node()
        self._building.add(id(obj))
        try:
            if isinstance(obj, types.FunctionType):
                self._function(obj, node)
            else:
                self._class(obj, node)
        finally:
            self._building.discard(id(obj))
        self._nodes[id(obj)] = node
        return node

    def _function(self, function: types.FunctionType, node: _Node) -> None:
        from cad._engine.kernel.trace import first_party_file

        code = function.__code__
        info = _code(code)
        module = function.__module__
        where = _identity(function)
        parts = [info.digest]
        for label, value in (("defaults", function.__defaults__), ("keyword defaults", function.__kwdefaults__),
                             ("attributes", dict(function.__dict__))):
            parts.append(self._value(value, node, module, f"{where}: {label}", code.co_filename))
        for name, cell in zip(code.co_freevars, function.__closure__ or ()):
            try:
                value = cell.cell_contents
            except ValueError:
                value = _MISSING
            parts.append(name + "=" + self._value(value, node, module, f"{where}: closure variable {name}",
                                                  code.co_filename))
        node.content = _hash(parts)
        node.add((where, node.content), module)
        if first_party_file(code.co_filename):
            path = Path(code.co_filename)
            spots = _facts(path, digest(path))[0]
            for scope in info.codes:
                reason = spots.get(scope)
                if reason is not None:
                    self._fallback(node, module, f"{where}: {reason}", code.co_filename, dynamic=True)
                    break
        namespace = function.__globals__
        for chain in info.chains:
            self._bind(namespace, chain, node, where, info)
        for level, name, names in info.imports:
            self._import(namespace, level, name, names, node, where, info)

    def _class(self, cls: type, node: _Node) -> None:
        where = _identity(cls)
        parts = [self._value(base, node, cls.__module__, f"{where}: a base") for base in cls.__bases__]
        if type(cls) is not type:
            parts.append("meta " + self._value(type(cls), node, cls.__module__, f"{where}: its metaclass"))
        for name, value in cls.__dict__.items():
            if name not in _CLASS_SKIPPED:
                parts.append(f"{name}=" + self._value(value, node, cls.__module__, f"{where}.{name}"))
        node.content = _hash(parts)
        node.add((where, node.content), cls.__module__)

    # --- bindings --------------------------------------------------------------------------

    def _bind(self, namespace: dict, chain: tuple, node: _Node, where: str, info: _Code | None = None) -> None:
        """A global name a function's code loads and the attributes it reads off it, while
        what it names is a first-party module: the binding it lands on, by the module that
        holds it, as what it is bound to."""
        local = None
        if chain[-1].startswith("="):
            local, chain = chain[-1][1:], chain[:-1]
        holder = namespace.get("__name__")
        name = chain[0]
        if name in namespace:
            value = namespace[name]
            if name == "__file__" and isinstance(value, str):
                value = Path(value)  # the module's own file: a path, relative to the build's folder as any is
        else:
            holder, value = "builtins", getattr(builtins, name, _MISSING)
        path = f"{holder}:{name}"
        rest = chain[1:]
        while rest and isinstance(value, types.ModuleType) and self._first_party_module(value.__name__):
            holder, attribute, rest = value.__name__, rest[0], rest[1:]
            path = f"{holder}:{attribute}"
            found = value.__dict__.get(attribute, _MISSING)
            if found is _MISSING and "__getattr__" in value.__dict__:
                self._fallback(node, holder, f"{where} reads {path} through the module's __getattr__", dynamic=True)
            value = found
        if holder != "builtins" and holder is not None:
            star = self._star(holder)
            if star is not None:
                self._fallback(node, holder, star)
        if isinstance(value, types.ModuleType) and self._first_party_module(value.__name__):
            # The module itself, not an attribute read off it.
            self._module_value(value, path, node, where, info, {local} if local else set())
            return
        if _reads_arguments(value, rest):
            self._arguments(node, namespace.get("__name__"))
        if _loads_by_name(value) and namespace.get("__name__"):
            # ``from importlib import import_module``, ``load = pickle.load``: the loader under another name.
            self._fallback(node, namespace["__name__"], f"{where} reads {path}, which loads code by a name given "
                                                        "when it runs", dynamic=True)
        node.add((path, self._value(value, node, holder, f"{where} reads {path}")),
                 namespace.get("__name__") if holder == "builtins" else holder)

    def _arguments(self, node: _Node, owner: str | None) -> None:
        """A function that reads the program's arguments is made of them: ``sys.argv`` as it is now, the
        run's own (``build.build``'s ``argv``), the program by the file it names (``_arguments_digest``), counts as
        a binding of the module that reads it."""
        node.add((f"{owner}:sys.argv", _arguments_digest()), owner)

    def _module_value(self, module: types.ModuleType, path: str, node: _Node, where: str, info: _Code | None,
                      locals_: set[str]) -> None:
        """A first-party module a function holds itself, stored in ``locals_``: followed by
        the attributes the code reads off those locals when that is all it does with them;
        else what is read of it is not seen, and the module falls back."""
        if info is not None and locals_ and not locals_ & info.escapes:
            for local in sorted(locals_):
                for chain in sorted(info.local_chains.get(local, ())):
                    self._bind(module.__dict__, chain, node, where)
        else:
            self._fallback(node, module.__name__, f"{where} holds module {module.__name__} as a value", dynamic=True)
        node.add((path, "module:" + module.__name__), module.__name__)

    def _loaded(self, name: str) -> types.ModuleType | None:
        """A module the script's load imported (what a function imports when it runs is in
        memory, for the key, only if it is one)."""
        return sys.modules.get(name) if name in self.loaded else None

    def _import(self, namespace: dict, level: int, name: str, names: tuple, node: _Node, where: str,
                info: _Code) -> None:
        """An import a function makes when it runs: a module the script's load imported is
        followed by the names taken from it, or by the attributes read off the local it is
        stored in; any other first-party one falls back."""
        def absolute(dotted: str) -> str:
            if not level:
                return dotted
            package = namespace.get("__package__") or str(namespace.get("__name__") or "").rpartition(".")[0]
            base = package.split(".") if package else []
            base = base[:len(base) - (level - 1)] if level > 1 else base
            return ".".join([*base, dotted] if dotted else base)

        target = absolute(name)
        if not level and name.partition(".")[0] in _ARGUMENT_READERS:
            self._arguments(node, namespace.get("__name__"))
        elif not level and name == "sys":
            # ``from sys import argv``, or ``import sys`` and ``argv`` read off the local it is stored in.
            held = {local for (_level, dotted), locals_ in info.stores.items() if dotted == "sys" for local in locals_}
            read = {chain[:1] for local in held for chain in info.local_chains.get(local, ())}
            if "argv" in names or ("argv",) in read or held & info.escapes:
                self._arguments(node, namespace.get("__name__"))
        if not target or self._module_target(target) is None:
            return
        module = self._loaded(target)
        if "*" in names:
            self._fallback(node, target, f"{where} imports * from {target}")
        elif module is None:
            self._fallback(node, target, f"{where} imports {target} inside a function, and the script's load does not")
        elif names:
            for item in names:
                value = module.__dict__.get(item, _MISSING)
                dotted = f"{name}.{item}" if name else item
                if value is _MISSING and self._module_target(f"{target}.{item}") is not None:
                    self._fallback(node, f"{target}.{item}", f"{where} imports {target}.{item} inside a function, "
                                                             "and the script's load does not")
                elif isinstance(value, types.ModuleType) and self._first_party_module(value.__name__):
                    if self._loaded(value.__name__) is None:
                        self._fallback(node, value.__name__, f"{where} imports {value.__name__} inside a function, "
                                                             "and the script's load does not")
                    else:
                        self._module_value(value, f"{target}:{item}", node, where, info,
                                           info.stores.get((level, dotted), set()))
                else:
                    self._bind(module.__dict__, (item,), node, where)
        else:
            # ``import a.b`` stores a, ``import a.b as c`` stores a.b: each by what is read off it.
            stored = [(dotted, locals_) for (at_level, dotted), locals_ in info.stores.items()
                      if at_level == level and (dotted == name or name.startswith(dotted + "."))]
            if not stored:
                self._fallback(node, target, f"{where} imports {target} inside a function")
            for dotted, locals_ in stored:
                held = self._loaded(absolute(dotted))
                if held is None:
                    self._fallback(node, absolute(dotted), f"{where} imports {target} inside a function, "
                                                           "and the script's load does not")
                else:
                    self._module_value(held, f"import:{held.__name__}", node, where, info, locals_)

    # --- values ----------------------------------------------------------------------------

    def _value(self, value: Any, node: _Node, module: str | None, where: str, filename: str | None = None) -> str:
        """A value's canonical form; one that has none falls its holder's module back."""
        try:
            return self._canonical(value, node, where, 0)
        except _Unhashable as error:
            self._fallback(node, module, f"{where}: {error}", filename)
        except Exception as error:  # noqa: BLE001 - a value that cannot be read is one that cannot be keyed
            self._fallback(node, module, f"{where}: {type(error).__name__} reading it", filename)
        return "?"

    def _canonical(self, value: Any, node: _Node, where: str, depth: int) -> str:
        kind = type(value)
        if kind in _ATOMS:
            return f"{kind.__name__}:{value!r}"
        if value is _MISSING:
            return "missing"
        if depth > _DEPTH:
            raise _Unhashable("nested too deeply")
        depth += 1
        if kind is tuple or kind is list:
            return kind.__name__ + "(" + ",".join(self._canonical(item, node, where, depth) for item in value) + ")"
        if kind is set or kind is frozenset:
            # Sorted: a set's order is its members' hashes', and a string's hash is another in
            # each process, so a key read in another process (``previous``) would differ.
            return kind.__name__ + "{" + ",".join(sorted(self._canonical(item, node, where, depth)
                                                        for item in value)) + "}"
        if kind is dict:
            return "dict{" + ",".join(self._canonical(k, node, where, depth) + ":" + self._canonical(v, node, where, depth)
                                      for k, v in value.items()) + "}"
        if isinstance(value, enum.Enum):
            self._reach_class(kind, node)
            return f"enum:{_identity(kind)}.{value._name_}=" + self._canonical(value._value_, node, where, depth)
        if kind is types.FunctionType:
            if "__wrapped__" in value.__dict__ and not self._walkable(value):
                return self._wrapper(value, node, where, depth)
            return self._function_token(value, node)
        if isinstance(value, type):
            return ("class:" if self._reach_class(value, node) else "ext:") + _identity(value)
        if isinstance(value, types.ModuleType):  # a document type (``cad.xbf``, ``cad.step``) is a module too
            if self._first_party_module(value.__name__):
                self._fallback(node, value.__name__, f"{where} holds module {value.__name__} as a value", dynamic=True)
            return "module:" + value.__name__
        if getattr(value, "__xbf_model__", False) is True and isinstance(getattr(value, "function", None),
                                                                          types.FunctionType):
            node.children.append(value.function)
            return "model:" + _identity(value.function)
        if isinstance(value, _BUILTIN_CALLABLES) or kind is types.BuiltinMethodType:
            owner = getattr(value, "__self__", None)
            if owner is None or isinstance(owner, (types.ModuleType, type)):
                return "ext:" + _identity(value)
            return f"bound:{_identity(value)}@" + self._canonical(owner, node, where, depth)
        if kind is types.MethodType:
            return ("method:" + self._canonical(value.__func__, node, where, depth) + "@"
                    + self._canonical(value.__self__, node, where, depth))
        if kind is functools.partial:
            return "partial:" + self._canonical((value.func, value.args, value.keywords), node, where, depth)
        if isinstance(value, (staticmethod, classmethod)):
            return kind.__name__ + ":" + self._canonical(value.__func__, node, where, depth)
        if isinstance(value, property):
            return "property:" + self._canonical((value.fget, value.fset, value.fdel), node, where, depth)
        if isinstance(value, functools.cached_property):
            return "cached_property:" + self._canonical(value.func, node, where, depth)
        if isinstance(value, functools.singledispatchmethod):
            return "singledispatchmethod:" + self._canonical(value.dispatcher, node, where, depth)
        module = getattr(kind, "__module__", "") or ""
        if module == "dataclasses":
            if kind.__name__ == "Field":
                return "field:" + self._canonical(
                    (value.name, value.default, value.default_factory, value.init, value.repr, value.hash,
                     value.compare, getattr(value, "kw_only", None), str(getattr(value, "_field_type", None))),
                    node, where, depth)
            if kind.__name__ == "_DataclassParams":
                return f"dataclasses:{value!r}"
            if not getattr(value, "__dict__", None) and not callable(value):
                return "dataclasses:" + kind.__name__  # a sentinel (MISSING, a default factory's mark)
        if callable(value) and "__wrapped__" in getattr(value, "__dict__", {}) and not self._first_party_class(kind):
            # A library's wrapper of a function (``functools.cache``): what it wraps.
            return f"wrapped:{_identity(kind)}:" + self._canonical(value.__wrapped__, node, where, depth)
        if isinstance(value, PurePath):
            text = str(value)
            if self.base is not None and value.is_absolute() and (text + os.sep).startswith(self.base + os.sep):
                text = "@" + text[len(self.base):].replace(os.sep, "/")
            return f"path:{kind.__name__}:{text}"
        if kind is types.SimpleNamespace:
            return "namespace:" + self._canonical(dict(vars(value)), node, where, depth)
        top = module.split(".")[0]
        if top == "typing" or kind in (types.GenericAlias, types.UnionType):
            return f"typing:{value!r}"
        if top == "build123d":
            return "build123d:" + _build123d(value)
        if module == "bd_materials.finished" and kind.__name__ == "FinishedMaterial":
            from cad._engine.document import material_key

            return "material:" + material_key(value)
        if top == "numpy":
            return "numpy:" + _numpy(value)
        if self._reach_class(kind, node):
            return f"obj:{_identity(kind)}:" + self._state(value, kind, node, where, depth)
        if top in getattr(sys, "stdlib_module_names", ()) or top == "builtins":
            reduced = value.__reduce_ex__(4)
            if isinstance(reduced, tuple) and 2 <= len(reduced) <= 3:
                return "reduce:" + self._canonical(tuple(reduced), node, where, depth)
        raise _Unhashable(f"a {_identity(kind)}")

    def _state(self, value: Any, kind: type, node: _Node, where: str, depth: int) -> str:
        """An instance of a first-party class: what a built-in base holds (a named tuple's
        items), its attributes and its slots."""
        parts = []
        for base in kind.__mro__[1:]:
            if base is object or self._first_party_class(base):
                continue
            if base in (tuple, list, dict, set, frozenset, int, float, complex, str, bytes):
                parts.append(self._canonical(base(value), node, where, depth))
                break
            raise _Unhashable(f"a {_identity(kind)}, which is a {_identity(base)}")
        attributes = getattr(value, "__dict__", None)
        if attributes:
            parts.append(self._canonical(dict(attributes), node, where, depth))
        for cls in kind.__mro__:
            slots = cls.__dict__.get("__slots__", ())
            for slot in ((slots,) if isinstance(slots, str) else slots):
                if slot not in ("__dict__", "__weakref__"):
                    parts.append(slot + "=" + self._canonical(getattr(value, slot, _MISSING), node, where, depth))
        return "(" + ",".join(parts) + ")"

    def _first_party_class(self, cls: type) -> bool:
        return self._first_party_module(getattr(cls, "__module__", None))

    def _reach_class(self, cls: type, node: _Node) -> bool:
        if self._first_party_class(cls):
            node.children.append(cls)
            return True
        return False

    def _function_token(self, function: types.FunctionType, node: _Node) -> str:
        identity = _identity(function)
        if not self._walkable(function):
            return "ext:" + identity
        node.children.append(function)
        if "<locals>" in identity or "<lambda>" in identity:
            # A name more than one function can have (a factory's): by what it is, too.
            if id(function) in self._building:
                return "fn:" + identity
            return f"fn:{identity}#{self._node(function).content}"
        return "fn:" + identity

    def _wrapper(self, function: types.FunctionType, node: _Node, where: str, depth: int) -> str:
        """A library's function that wraps another (``functools.wraps``: ``contextlib.contextmanager``'s,
        ``functools.singledispatch``'s): its own code, by name, and what it wraps; and a dispatcher made of a
        function of the model's own (a class method or a static method among them), each type it holds with the
        function it runs for it, wherever that was registered (``_dispatched``). A library's own dispatcher is the
        library's, as its other state is."""
        code = function.__code__
        wrapped = function.__dict__["__wrapped__"]
        token = (f"wrapped:{function.__globals__.get('__name__')}.{code.co_qualname}:"
                 + self._canonical(wrapped, node, where, depth))
        made_of = wrapped.__func__ if isinstance(wrapped, (staticmethod, classmethod)) else wrapped
        held = _dispatched(function) if type(made_of) is types.FunctionType and self._walkable(made_of) else None
        if held is not None:
            # By type, in no order: a dispatcher picks by the argument's classes, not by when each was registered.
            token += ":dispatch{" + ",".join(sorted(self._canonical(cls, node, where, depth) + "="
                                                    + self._canonical(each, node, where, depth)
                                                    for cls, each in held)) + "}"
        return token


def _build123d(value: Any) -> str:
    """A build123d value that is a few numbers; a shape (or anything else) has no
    canonical form."""
    name = type(value).__name__
    if name in ("Vector", "Color"):
        return f"{name}{tuple(value)!r}"
    if name == "Location":
        matrix = value.wrapped.Transformation()
        return f"Location{tuple(matrix.Value(row, column) for row in (1, 2, 3) for column in (1, 2, 3, 4))!r}"
    if name == "Axis":
        return f"Axis{(tuple(value.position), tuple(value.direction))!r}"
    if name == "Plane":
        return f"Plane{(tuple(value.origin), tuple(value.x_dir), tuple(value.z_dir))!r}"
    raise _Unhashable(f"a build123d {name}")


def _numpy(value: Any) -> str:
    name = type(value).__name__
    if name == "ndarray" and not value.dtype.hasobject:
        return f"ndarray:{value.dtype.str}:{value.shape}:{hashlib.sha256(value.tobytes()).hexdigest()}"
    if getattr(value, "shape", None) == () and hasattr(value, "dtype"):
        return f"{name}:{value!r}"
    raise _Unhashable(f"a numpy {name}")
