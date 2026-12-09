"""Putting documents in an account: what a client sends before a commit, and the commit (the routes' wire, checked).

**An upload** (``POST /api/uploads``): the client names the files it is about to commit, ``{"files": [{"sha256",
"size", "name"?}]}``, and is answered, for each one whose bytes the account does not hold, a link to PUT them to
(``Store.upload``: the headers it gives are the ones the link was signed with, and S3 takes only bytes of that size and
SHA-256, and only once: ``412`` to a PUT of bytes held since), and for those it holds, only their digests (``held``).
A link may be started for ``UPLOAD_SECONDS``.

**A commit** (``POST /api/documents``): a document's next version, of bytes the account holds, ``{"name", "kind",
"files", "source"?, "facts"?, "parameters"?, "shared"?, "expect"?}``. ``name`` is the account's name of the document,
a path (``parts/arm.xbf``): the account's document of that name is found, or made. ``kind`` is its type's id (or the
read's: ``3mf`` for ``threemf``), one of the kinds the service keeps (``KEPT``). ``files`` are what its page
draws: its own file first, of that kind's suffix, then the assets its viewing reads (``sharing.asset``); ``source``
(a model's alone) what a clone writes beside them to build it again, each a name a source takes
(``sharing.source_name``). Each file is ``{"name", "sha256", "size"?}``, its name its path among the document's files;
no two of them one file where a system compares names without their case (``sharing.collision_key``), and none that
would make a later command in a clone's folder read a version control's settings (``sharing.controlled``), as ``cad
push`` and ``cad clone`` judge them. ``expect``: the version the client read last (a commit of another is refused).
Every commit takes this one path (``commit``): the route's, the MCP server's ``cad_push`` and ``cad_clone``, and what
a task made (``tasks.py``: a build's document, an export's), so each is checked the same way, found by its name's
claim, and numbered in the account's feed, which its watchers hear.

**A source** (``named``) is how a caller names a document it reads: its id, its page's link (``<origin>/p/<id>``, this
service's or cad.fun's), or the account's name of it (``parts/arm.xbf``); the account's own, or a share's.
"""

from __future__ import annotations

import json
from typing import Any

from urllib.parse import urlsplit

from cad.hosted import PAGE_PREFIX, ApiError, document_types, is_id, sharing

from .auth.basics import said_length
from .storage import DOCUMENT_FILES, FILE_BYTES, UPLOAD_SECONDS, OverBudget, Store, _sha

__all__ = ["BODY_LIMIT", "HOSTS", "KEPT", "TYPES", "checked_commit", "commit", "named", "type_of", "uploads"]

# A request's body at most: a thousand files' names and digests, and a document's facts and parameters.
BODY_LIMIT = 4 * 1024 * 1024
# The document types the service keeps, each by its implementation: the hosted backend's row of the one table that
# says which backend keeps which type (``cad.registry.KEPT``).
KEPT = document_types.kept("hosted")
# Those kinds, by their types' ids, and the read's id of each (its own file's kind).
TYPES = {each.entry.id: each.entry.wire for each in KEPT}
# The hosts a document's link names beside the origin a request was asked at.
HOSTS = ("cad.fun", "www.cad.fun")


def body(request: Any, limit: int = BODY_LIMIT) -> Any:
    """The request's JSON body; 413 over ``limit`` bytes, as the local service refuses it."""
    said = said_length(request)
    if said is None:
        raise ApiError(400, "the request's Content-Length is not a number", "send the body's length in bytes")
    if said > limit or len(request.body() or b"") > limit:
        raise ApiError(413, f"the request's body is over {limit} bytes", "send less", [("connection", "close")])
    return json.loads(request.body() or b"{}")


def type_of(kind: Any) -> str:
    """A kind as a commit gives it (its type's id, or the read's) as its type's id; ``ValueError`` for one the service
    does not keep."""
    for type_id, wire in TYPES.items():
        if kind in (type_id, wire):
            return type_id
    raise ValueError(f"a document's kind is one of {', '.join(TYPES)}")


def _size(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= FILE_BYTES:
        raise ValueError(f"a file's size is a whole number of bytes, at most {FILE_BYTES}")
    return value


def uploads(store: Store, account: str, payload: Any) -> dict[str, Any]:
    """``POST /api/uploads``'s answer (the module)."""
    if type(payload) is not dict or not set(payload) <= {"files"} or type(payload.get("files")) is not list:
        raise ValueError("an upload is {\"files\": [{\"sha256\", \"size\", \"name\"?}]}")
    files = payload["files"]
    if len(files) > DOCUMENT_FILES:
        raise ApiError(413, f"an upload names at most {DOCUMENT_FILES} files", "send them in several")
    sizes: dict[str, int] = {}
    for each in files:
        if type(each) is not dict or not {"sha256", "size"} <= set(each) <= {"sha256", "size", "name"}:
            raise ValueError("an upload's file is {\"sha256\", \"size\", \"name\"?}")
        sha, size = _sha(each["sha256"]), _size(each["size"])
        if sizes.setdefault(sha, size) != size:
            raise ValueError(f"{sha} is named with two sizes")
    held = store.sizes(account, sizes)
    for sha, size in held.items():
        if size is not None and size != sizes[sha]:
            raise ValueError(f"the bytes of {sha} are {size} bytes, not {sizes[sha]}")
    try:
        store.signing(account, sum(sizes[sha] for sha, size in held.items() if size is None))
    except OverBudget as over:
        raise ApiError(413, str(over), "delete documents the account no longer needs, then send it again") from None
    links = [store.upload(account, sha, sizes[sha]) for sha, size in held.items() if size is None]
    if links:
        store.dirty(account)  # bytes the links write are named by nothing until a commit names them
    return {"uploads": links,
            "held": [sha for sha, size in held.items() if size is not None],
            "expires": int(store.clock()) + UPLOAD_SECONDS}


def _listed(entries: Any, what: str) -> list[tuple[str, str, int | None]]:
    if type(entries) is not list:
        raise ValueError(f"a commit's {what} is a list of {{\"name\", \"sha256\", \"size\"?}}")
    listed = []
    for each in entries:
        if type(each) is not dict or not {"name", "sha256"} <= set(each) <= {"name", "sha256", "size"}:
            raise ValueError(f"a commit's {what} is a list of {{\"name\", \"sha256\", \"size\"?}}")
        if not sharing.sharable(each["name"]):
            raise ValueError(f"{each['name']!r} is no file's name a document takes: a relative path, / between "
                             f"folders, printable, at most {sharing.PATH_BYTES} bytes, no part empty, . or ..")
        listed.append((each["name"], _sha(each["sha256"]), None if each.get("size") is None else _size(each["size"])))
    return listed


def checked_commit(payload: Any) -> dict[str, Any]:
    """A commit's body (the module) checked: the arguments of ``Store.commit`` it gives, with each file's ``size``
    where it was said (``sizes``), and its ``kind``'s type id; ``ValueError`` saying what is wrong."""
    takes = {"name", "kind", "files", "source", "facts", "parameters", "shared", "expect"}
    if type(payload) is not dict or not {"name", "kind", "files"} <= set(payload) <= takes:
        raise ValueError("a commit is {\"name\", \"kind\", \"files\", \"source\"?, \"facts\"?, \"parameters\"?, "
                         "\"shared\"?, \"expect\"?}")
    location = payload["name"]
    if not sharing.sharable(location):
        raise ValueError(f"{location!r} is no name a document takes: a relative path, / between folders, printable, "
                         f"at most {sharing.PATH_BYTES} bytes, no part empty, . or ..")
    kind = type_of(payload["kind"])
    files = _listed(payload["files"], "files")
    source = _listed(payload.get("source") or [], "source")
    if not files:
        raise ValueError("a document has at least one file: its own, first")
    own = files[0][0]
    if not own.lower().endswith(document_types.of(kind).entry.extensions):
        raise ValueError(f"{own} is no {kind} file: a document's own file is first among its files")
    for name, _sha256, _size in files:
        if not sharing.asset(kind, name):
            raise ValueError(f"{name} is no file {sharing.noun(kind)}'s page reads: a document's files are its "
                             "own and its assets, a model's source is sent as its source")
    if source and not sharing.sourced(kind):
        raise ValueError("only a model has a source")
    for name, _sha256, _size in source:
        if not sharing.source_name(name):
            raise ValueError(f"{name} is no file a source holds: never a hidden file, settings, or a file Python or a "
                             "loader runs unread")
    names = [name for name, _sha256, _size in files + source]
    if len(names) > DOCUMENT_FILES:
        raise ApiError(413, f"a document has at most {DOCUMENT_FILES} files, its source with them",
                       "commit a document of fewer files")
    seen: dict[str, str] = {}
    for name in names:
        key = sharing.collision_key(name)
        if key in seen:
            raise ValueError(f"{name} is named twice" if seen[key] == name else
                             f"{seen[key]} and {name} are one file where a system compares names without their case")
        seen[key] = name
    unsafe = sharing.controlled(names)
    if unsafe is not None:
        raise ValueError(f"{unsafe} would make a command in a clone's folder read a version control's settings")
    facts, parameters, shared, expect = (payload.get(key) for key in ("facts", "parameters", "shared", "expect"))
    if facts is not None and type(facts) is not dict:
        raise ValueError("a commit's facts are an object")
    if parameters is not None and (type(parameters) is not list or not all(type(each) is dict for each in parameters)):
        raise ValueError("a commit's parameters are a list of objects")
    if shared is not None and not isinstance(shared, bool):
        raise ValueError("a commit's shared is true or false")
    if expect is not None and not isinstance(expect, str):
        raise ValueError("a commit's expect is the version it read last")
    sizes = {sha: size for _name, sha, size in files + source if size is not None}
    return {"location": location, "kind": kind, "files": [(name, sha) for name, sha, _size in files],
            "source": [(name, sha) for name, sha, _size in source], "facts": facts, "parameters": parameters,
            "shared": shared, "expect": expect, "sizes": sizes}


def commit(store: Store, account: str, given: dict[str, Any]) -> dict[str, Any]:
    """A checked commit (``checked_commit``'s) committed as the account's: its record. The store's refusals are
    the caller's to word (``Missing``, ``Conflict``, ``TooLarge``). What follows every commit (``store.committed``,
    where the deployment has the CAD functions: the making of what the document's page draws, ``pieces.py``) is
    told of it."""
    record = store.commit(account, given["files"], location=given["location"], source=given["source"],
                          expect=given["expect"], facts=given["facts"], parameters=given["parameters"],
                          shared=given["shared"], said=given["sizes"])
    if store.committed is not None:
        store.committed(record)
    return record


def named(app: Any, account: str, source: str, origin: str, *, own: bool = False) -> dict[str, Any] | None:
    """The document ``source`` names that ``account`` reads (the module's **A source**), asked at ``origin``: its
    own, or, unless ``own``, a share whose account is not suspended. None for none, and for another account's that
    is not shared; ``ValueError`` for a link that is no document's."""
    ident: str | None
    if source.startswith(("http://", "https://")):
        parts = urlsplit(source)
        path = parts.path.rstrip("/")
        if parts.hostname not in {urlsplit(origin).hostname, *HOSTS} or not path.startswith(PAGE_PREFIX) \
                or "/" in path[len(PAGE_PREFIX):]:
            raise ValueError(f"{source} is no document's link: a cad.fun page, https://cad.fun/p/<id>")
        ident = path[len(PAGE_PREFIX):]
    elif is_id(source):
        ident = source
    else:
        location = source.strip().lstrip("/")
        ident = app.store.claimed(account, location) if sharing.sharable(location) else None
    record = app.store.document(ident) if ident and is_id(ident) else None
    if record is not None and record.get("account") != account and (own or not app._open_to_all(record)):
        return None
    return record
