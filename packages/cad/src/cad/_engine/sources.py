"""What a model body is made of: the symbols its code reaches, and where a reference cannot
be followed, the bytes of the module it is in.

``Symbols(...).key(function)`` follows a body's function through what it references --
the global names its code (and the code nested in it) loads, read through module
attributes, its defaults and closure cells, and from there every first-party function,
class, model and value they reach -- and stops at what is not first-party (the standard
library, build123d, OCP, numpy: the engine's version covers those). Each symbol reached
counts by a hash of what it is: a function by its code -- the instructions with their
constants and names, its variables and flags -- and not by where it sits (its file, its
line, its docstring); a class by its bases and the hashes of its attributes; a value by a
canonical form of it. Each global binding the code reads counts as what it is bound to,
by the module that binds it, so rebinding a name is an edit. What each first-party module's
load does beyond its own names -- its top-level statements that set a seed, store a value on
a library, call a function for what it does (``effects``) -- is read as a function is and
counts in every body the load serves. The key is the sorted set of those pairs.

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


class _Literals(ast.NodeTransformer):
    """A statement with every literal one placeholder: a number (signed too), a string,
    a bytes, a constant of any kind."""

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        return ast.Constant(value=...)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        if isinstance(node.op, (ast.USub, ast.UAdd)) and isinstance(node.operand, ast.Constant):
            return ast.Constant(value=...)
        return self.generic_visit(node)


def _statement_tag(node: ast.AST) -> str:
    """The statement's skeleton -- its syntax tree with every literal masked -- as six
    letters: equal for two statements that differ only in their numbers and strings, so a
    dimension edit keeps it, and different for a statement of another shape."""
    masked = _Literals().visit(copy.deepcopy(node))
    text = ast.dump(masked, annotate_fields=False, include_attributes=False)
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

# Per file and digest of its bytes, the code of its top-level statements that act beyond the module's own
# names (``_acting``), compiled as that file's module's, or None where it has none (``effects``).
_EFFECTS: "OrderedDict[tuple[str, str], types.CodeType | None]" = OrderedDict()
# What a module's acting statements are called where a rebuild names what changed in it (``Symbols.symbols``).
EFFECTS = "its top-level statements"
# A file that no longer holds the bytes the script's load ran (``effects``).
CHANGED = object()
# What a list, dict or set display or comprehension makes: a container of the module's own.
_MADE = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)


def _plain_target(target: ast.AST) -> bool:
    if isinstance(target, ast.Starred):
        return _plain_target(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return all(_plain_target(each) for each in target.elts)
    return isinstance(target, ast.Name)


def _made(tree: ast.Module) -> frozenset[str]:
    """The names a module binds, wherever it binds them at its top level, only to a list, dict or set it makes
    there (a display or a comprehension): its own containers, whose every item a body that reads one counts by
    value. A name bound to anything else, imported, defined, a loop's or a ``with``'s target, or declared
    ``global`` in a function, is none; and none is, in a module that binds names its source does not spell (a
    ``from x import *``, ``globals()``, ``vars()``, ``exec``, ``eval``, ``setattr``)."""
    for node in ast.walk(tree):
        if (isinstance(node, ast.ImportFrom) and any(alias.name == "*" for alias in node.names)) or (
                isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("globals", "vars", "exec", "eval", "setattr", "__import__")):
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


def _root(node: ast.AST) -> ast.AST:
    """What an item is stored in, through its subscripts: ``TABLE[a][b]``'s ``TABLE``."""
    while isinstance(node, ast.Subscript):
        node = node.value
    return node


def _own(target: ast.AST, made: frozenset[str]) -> bool:
    """Whether a target stores into the module's own names alone: a name, or an item of a container the module
    made (``_made``)."""
    if isinstance(target, ast.Starred):
        return _own(target.value, made)
    if isinstance(target, (ast.Tuple, ast.List)):
        return all(_own(each, made) for each in target.elts)
    if isinstance(target, ast.Subscript):
        root = _root(target)
        return isinstance(root, ast.Name) and root.id in made
    return isinstance(target, ast.Name)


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


# What a call can name and change nothing: a builtin that computes, converts or checks (``print`` writes to the
# terminal, which no build reads), and the functions of a module of pure arithmetic, each while the module binds the
# name to nothing else (``_inert``).
_PURE_BUILTINS = frozenset({
    "abs", "all", "any", "bool", "chr", "complex", "dict", "divmod", "enumerate", "float", "format", "frozenset",
    "hash", "int", "isinstance", "issubclass", "len", "list", "max", "min", "ord", "pow", "print", "range", "repr",
    "reversed", "round", "set", "slice", "sorted", "str", "sum", "tuple", "type", "zip", "ArithmeticError",
    "AssertionError", "Exception", "IndexError", "KeyError", "NotImplementedError", "RuntimeError", "TypeError",
    "ValueError", "ZeroDivisionError"})
_PURE_MODULES = frozenset({"math", "cmath"})


class _Pure:
    """A module's names a call can be made through and change nothing (``_inert``): ``calls``, its functions and the
    builtins it does not bind; ``modules``, the names it binds to a module of pure arithmetic alone; ``objects``, the
    names it binds once, at its top level, to what a call made there (``parser``, bound to an ``argparse`` parser):
    a method called on one acts on the module's own object, which a body that reads it reaches."""

    __slots__ = ("calls", "modules", "objects")

    def __init__(self, calls: frozenset[str], modules: frozenset[str], objects: frozenset[str] = frozenset()) -> None:
        self.calls, self.modules, self.objects = calls, modules, objects

    def reads(self, node: ast.AST | None) -> bool:
        """Whether an expression only reads and computes: names, constants, items, attributes, operators and the
        displays and comprehensions of them, and calls of ``calls`` or of a function of ``modules``."""
        if node is None:
            return True
        if isinstance(node, ast.Call):
            func = node.func
            if not ((isinstance(func, ast.Name) and func.id in self.calls) or (
                    isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
                    and func.value.id in self.modules)):
                return False
            if any(keyword.arg == "file" for keyword in node.keywords):
                return False  # ``print(..., file=...)`` writes where a build may read
            return all(self.reads(each) for each in [*node.args, *(keyword.value for keyword in node.keywords)])
        if isinstance(node, (ast.Lambda, ast.NamedExpr, ast.Await, ast.Yield, ast.YieldFrom)):
            return False
        if isinstance(node, ast.comprehension):
            return _locals_only(node.target) and all(self.reads(each) for each in [node.iter, *node.ifs])
        if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Starred)) and not isinstance(
                node.ctx, ast.Load):
            return False
        return all(self.reads(child) for child in ast.iter_child_nodes(node)
                   if not isinstance(child, (ast.expr_context, ast.operator, ast.boolop, ast.cmpop, ast.unaryop)))

    def inert(self, body: list[ast.stmt]) -> bool:
        """Whether a function's statements only read and compute, bind its own locals and check (``assert``,
        ``raise``, ``return``): no ``global``, no store or ``del`` of an item or an attribute, no import, no ``with``,
        no function of its own, no call but those ``reads`` allows."""
        for node in body:
            if isinstance(node, (ast.Pass, ast.Break, ast.Continue)):
                continue
            if isinstance(node, (ast.Expr, ast.Return)):
                if not self.reads(node.value):
                    return False
            elif isinstance(node, ast.Assign):
                if not (all(_locals_only(target) for target in node.targets) and self.reads(node.value)):
                    return False
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                if not (_locals_only(node.target) and self.reads(node.value)):
                    return False
            elif isinstance(node, ast.Assert):
                if not (self.reads(node.test) and self.reads(node.msg)):
                    return False
            elif isinstance(node, ast.Raise):
                if not (self.reads(node.exc) and self.reads(node.cause)):
                    return False
            elif isinstance(node, (ast.If, ast.While)):
                if not (self.reads(node.test) and self.inert(node.body) and self.inert(node.orelse)):
                    return False
            elif isinstance(node, ast.For):
                if not (_locals_only(node.target) and self.reads(node.iter) and self.inert(node.body)
                        and self.inert(node.orelse)):
                    return False
            elif isinstance(node, ast.Try):
                if not (self.inert(node.body) and self.inert(node.orelse) and self.inert(node.finalbody) and all(
                        self.reads(handler.type) and self.inert(handler.body) for handler in node.handlers)):
                    return False
            else:
                return False
        return True


def _locals_only(target: ast.AST) -> bool:
    """Whether a target binds names alone: a function's locals, never an item or an attribute."""
    if isinstance(target, ast.Starred):
        return _locals_only(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return all(_locals_only(each) for each in target.elts)
    return isinstance(target, ast.Name)


def _inert(tree: ast.Module) -> _Pure:
    """What a module's top-level calls can name and change nothing (``_Pure``): a builtin of ``_PURE_BUILTINS`` the
    module binds no name of, a function of a module of ``_PURE_MODULES`` it binds by its import alone, and a function of
    its own whose body only reads and checks (``_Pure.inert``), defined by a plain ``def`` it binds that name by alone,
    calling only those: a check called as it loads (``check_spec()``) is no effect, as an ``assert`` is none. None in
    a module that binds names its source does not spell (``_made``)."""
    bound: dict[str, int] = {}
    modules: set[str] = set()
    functions: dict[str, ast.FunctionDef] = {}
    objects = {node.targets[0].id for node in tree.body if isinstance(node, ast.Assign) and len(node.targets) == 1
               and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Call)}

    def bind(name: str) -> None:
        bound[name] = bound.get(name, 0) + 1

    for node in ast.walk(tree):
        if (isinstance(node, ast.ImportFrom) and any(alias.name == "*" for alias in node.names)) or (
                isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("globals", "vars", "exec", "eval", "setattr", "__import__")):
            return _Pure(frozenset(), frozenset())
        if isinstance(node, ast.Global):
            for name in node.names:
                bind(name)
                bind(name)  # bound from a function: never the plain ``def``'s alone
    pending: list[ast.AST] = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bind(node.name)
            if isinstance(node, ast.FunctionDef) and not node.decorator_list:
                functions[node.name] = node
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                name = (alias.asname or alias.name).partition(".")[0]
                bind(name)
                if isinstance(node, ast.Import) and alias.name in _PURE_MODULES and "." not in alias.name:
                    modules.add(name)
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
    pure_modules = frozenset(name for name in modules if bound.get(name) == 1)
    builtins_here = frozenset(name for name in _PURE_BUILTINS if name not in bound)
    candidates = {name for name in functions if bound.get(name) == 1}
    # Each function's own names, its arguments among them: a call through one is no call of the module's.
    own = {name: frozenset(arg.arg for arg in ast.walk(functions[name].args) if isinstance(arg, ast.arg))
           | frozenset(node.id for node in ast.walk(functions[name])
                       if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load))
           for name in candidates}
    while True:
        calls = builtins_here | frozenset(candidates)
        kept = {name for name in candidates
                if _Pure(calls - own[name], pure_modules - own[name]).inert(functions[name].body)}
        if kept == candidates:
            return _Pure(calls, pure_modules, frozenset(name for name in objects if bound.get(name) == 1))
        candidates = kept


def _acting(body: list[ast.stmt], made: frozenset[str], pure: _Pure | None = None) -> list[ast.stmt]:
    """Of a module's top-level statements, those that act beyond the module's own names: a call made for what it
    does (``random.seed(2)``, ``sys.path.insert(...)``, a function of the module's own called as it loads), a value
    stored on what the module did not make (``library.TOLERANCE = 0.01``, ``os.environ["UNITS"] = "mm"``), a
    ``del`` of one. Left out is what a body's key already counts by value where the body reads it, and what
    changes nothing a build reads: a binding of the module's names (``WIDTH = 10``, whatever its right side
    calls), an item stored in, deleted from or a method called on a list, dict or set it made (``TABLE[k] = v``,
    ``PARTS.append(...)``: the container is the value a body reads), a method called on what a call made at the top
    level and the module binds its name to alone (``parser.add_argument(...)``, ``_Pure.objects``), a ``def`` or a
    ``class`` (its decorators
    make what it binds), an import, a docstring, an ``assert`` or a ``raise`` (each stops the load or changes
    nothing), a call that only reads and checks (``pure``: ``check_spec()``, ``print(...)``, ``_inert``), and the
    block under ``if __name__ == "__main__":``, the program's, which no build's load runs (its ``else`` does). A
    compound statement (``if``, ``for``, ``while``, ``with``, ``try``, ``match``) is kept, with its header, when a
    statement inside it is."""
    pure = pure if pure is not None else _Pure(frozenset(), frozenset())
    kept: list[ast.stmt] = []
    for node in body:
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                             ast.Pass, ast.Global, ast.Nonlocal, ast.Assert, ast.Raise)) \
                or type(node).__name__ == "TypeAlias":
            continue
        if isinstance(node, ast.Expr):
            value = node.value
            if isinstance(value, ast.Constant):
                continue
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) \
                    and isinstance(value.func.value, ast.Name) and (value.func.value.id in made
                                                                     or value.func.value.id in pure.objects):
                continue  # a method of a value the module made: it changes that value alone
            if isinstance(value, ast.Call) and pure.reads(value):
                continue  # a check, or a print: it changes nothing a build reads
            kept.append(node)
            continue
        if isinstance(node, ast.Assign):
            if not all(_own(target, made) for target in node.targets):
                kept.append(node)
            continue
        if isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            if not _own(node.target, made):
                kept.append(node)
            continue
        if isinstance(node, ast.Delete):
            if not all(_own(target, made) for target in node.targets):
                kept.append(node)
            continue
        blocks = [name for name in ("body", "orelse", "finalbody") if isinstance(getattr(node, name, None), list)]
        handlers = list(getattr(node, "handlers", ())) + list(getattr(node, "cases", ()))
        if not blocks and not handlers:
            kept.append(node)
            continue
        guard = _program_guard(node.test) if isinstance(node, ast.If) else None
        node = copy.copy(node)
        found = False
        for name in blocks:
            program = (name == "body" and guard is True) or (name == "orelse" and guard is False)
            inner = [] if program else _acting(getattr(node, name), made, pure)
            found = found or bool(inner)
            setattr(node, name, inner or ([ast.Pass()] if name == "body" else []))
        held = []
        for handler in handlers:
            handler = copy.copy(handler)
            inner = _acting(handler.body, made, pure)
            found = found or bool(inner)
            handler.body = inner or [ast.Pass()]
            held.append(handler)
        if hasattr(node, "handlers"):
            node.handlers = held
        if hasattr(node, "cases"):
            node.cases = held
        if found:
            kept.append(node)
    return kept


def effects(path: str | os.PathLike, compiled: str | None, data: bytes | None = None) -> Any:
    """The code of the module at ``path``'s top-level statements that act beyond its own names (``_acting``),
    compiled as a module's -- a name it reads is the module's, whatever binds it --, or None where it has none:
    what the walk reads as it reads a function (``Symbols._load``), so they count by their instructions and by
    what they reach, and a comment, a blank line or a moved line changes nothing. Of the bytes the script's load
    compiled the module from (``compiled``, their SHA-256: ``previous.compiled``), as the load handed them over
    (``data``, ``build._source_code``) or read again from the file; ``CHANGED`` where the file no longer holds
    them. None for a module of no source (a compiled extension's load is the author's to say). Once per file and
    digest: the code names the file it is of."""
    name = os.fspath(path)
    if not name.endswith((".py", ".pyw")):
        return None
    name = os.path.realpath(name)
    if compiled is not None and (name, compiled) in _EFFECTS:
        _EFFECTS.move_to_end((name, compiled))
        return _EFFECTS[(name, compiled)]
    if data is None:
        try:
            data = Path(name).read_bytes()
        except OSError:
            return CHANGED
    found_digest = hashlib.sha256(data).hexdigest()
    if compiled is not None and found_digest != compiled:
        return CHANGED
    if (name, found_digest) in _EFFECTS:
        return _EFFECTS[(name, found_digest)]
    found = None
    try:
        tree = ast.parse(data, filename=name)
        kept = _acting(tree.body, _made(tree), _inert(tree))
        if kept:
            found = compile(ast.fix_missing_locations(ast.Module(body=kept, type_ignores=[])), name, "exec",
                            dont_inherit=True)
    except (SyntaxError, ValueError, RecursionError):
        return CHANGED  # bytes the load ran that do not parse here: what they do is not known
    _EFFECTS[(name, found_digest)] = found
    while len(_EFFECTS) > _HELD:
        _EFFECTS.popitem(last=False)
    return found


# Per script, per file of a first-party module its loads in this process ran: the digest of the module's top-level
# statements that act beyond its own names, as a load here last ran them (``unsettled``). A module that has none is
# not here. A worker builds one script, so a script's are its process's.
_RAN: dict[str, dict[str, str]] = {}


def unsettled(script: str | os.PathLike, files: list[str]) -> str | None:
    """The file of a first-party module whose top-level statements that act beyond its own names (``_acting``) an
    earlier load of ``script`` in this process ran, and that this load -- of ``files``, each module it ran -- did not
    run as they were: edited, removed, or the module no longer imported. What one did may remain in the process (a
    value stored on a library, a library's option set), where a build in a fresh process would not find it, so no
    build here can say it makes what a build there would (``build.Unsettled``). None where this load ran each as an
    earlier one did, or none ran before. A statement run again as it was is taken to do again what it did
    (``random.seed(1)``, ``bd.LEAK = 7``)."""
    from cad._engine import previous

    now: dict[str, str | None] = {}
    for file in files:
        code = effects(file, previous.compiled(file))
        now[os.path.realpath(file)] = (None if code is None else f"changed {next(_UNKEYABLE)}" if code is CHANGED
                                       else _code(code).digest)
    ran = _RAN.setdefault(os.path.realpath(script), {})
    found = next((file for file, digest in ran.items() if now.get(file) != digest), None)
    for file, digest in now.items():
        if digest is not None:
            ran.setdefault(file, digest)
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
            # table chosen by a flag): those count with it, the program's own name aside, as a binding of the
            # body's own module.
            own = getattr(function, "__module__", None)
            pair = (f"{own}:sys.argv[1:]", _hash([repr([str(each) for each in sys.argv[1:]])]))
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
        the load imported, its top-level statements that act beyond its own names (``effects``), read as a
        function over the module's namespace -- ``EFFECTS`` of that module, so a rebuild names them so. A model
        one of them calls is not followed: its build is no effect on another body, and a body that calls it
        reaches it itself. A module whose file is no longer the bytes the load ran is a change no key can name:
        every body of the build runs. Once a build."""
        if self._load_reach is None:
            from cad._engine import previous

            roots: list[Any] = []
            models: set[int] = set()
            unkeyable: list[tuple[str, str]] = []
            for name in sorted(self.loaded):
                file = self._module_file(name)
                module = sys.modules.get(name)
                if file is None or module is None:
                    continue
                for value in list(vars(module).values()):
                    if getattr(value, "__xbf_model__", False) is True and isinstance(
                            getattr(value, "function", None), types.FunctionType):
                        models.add(id(value.function))
                code = effects(file, previous.compiled(file))
                if code is CHANGED:
                    unkeyable.append((name, f"{name}: {Path(file).name} changed after the script's load ran it"))
                elif code is not None:
                    function = types.FunctionType(code, vars(module), EFFECTS)
                    function.__module__, function.__qualname__ = name, EFFECTS
                    roots.append(function)
            self._held.extend(roots)
            pairs, owners, fallbacks, _dynamic = self._walk(roots, frozenset(models))
            for name, reason in unkeyable:
                pair = ("unkeyable", reason, next(_UNKEYABLE))
                pairs.add(pair)
                owners[pair] = name
            self._load_reach = (pairs, owners, fallbacks)
        return self._load_reach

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
        run's own (``build.build``'s ``argv``), counts as a binding of the module that reads it."""
        node.add((f"{owner}:sys.argv", _hash([repr([str(each) for each in sys.argv])])), owner)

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
