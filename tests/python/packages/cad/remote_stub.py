"""A stand-in for the remote, on this computer, for a test: its sign-in and account routes -- the device flow
(``POST /oauth/device``, the device grant of ``POST /oauth/token``), the refresh grant with its rotation (a refresh
token used once is refused after), ``POST /oauth/revoke`` and ``GET /v1/account`` -- and the routes a push and a clone
speak, each answered as ``apps/hosted/src/api`` answers it: ``POST /v1/packs/missing``, ``PUT /v1/packs/<pack id>`` (a
pack named by its bytes' SHA-256), ``PUT /v1/files/<name>`` (a ``cad-file/1`` manifest of the name's kind: ``201`` a
new file, ``200`` its next revision, ``409 missing_packs`` naming the packs the account lacks, ``409 conflict``),
``GET /v1/files`` (a page at a time, its cursor the last name's base64url), ``POST`` and ``GET /v1/shares``, a share's
zip (``/p/<id>.zip``, ``/v1/shares/<id>/zip``: its pinned revision, its source only where it was shared with it), a
document's (``/v1/documents/<id>/zip``, its owner's, and its manifest, ``/v1/documents/<id>/manifest``, naming
the file in ``Cad-File-Name``) and an earlier share service's (``/<id>.zip``, ``legacy``), each
a zip of one folder made from the stored gzip members, naming its document's file in ``Cad-Share-Document``. Every
``/v1`` route but the account's own takes the account's bearer token alone. In memory, on a port of its own.

A test steers it: ``allow``, ``deny`` or ``expire`` the latest flow (or ``allow_after`` asks, as a person who allows
it while the command waits); ``lifetime`` and ``interval`` are what a new flow's answer says, ``access_seconds`` how
long an access token lasts; ``busy`` answers that many requests 429 first (``retry_after`` its seconds); ``slow``
holds ``GET /v1/account`` that many seconds; ``personal`` holds the personal tokens it takes; ``most_pack`` is the
most a pack may be; ``conflicts`` refuses that many commits as if another won meanwhile; ``losing`` makes that many
commits find every pack gone, as if the sweep took them; ``zips`` answers a share's zip with the bytes it holds for
its id (``documents`` the file its header names, where no share does); ``cut`` sends that many bytes of a zip, its
length said whole, then closes the connection. ``log`` is every request, ``(method, path, form or bearer)``,
and ``seen`` each with its headers and when.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import re
import secrets
import struct
import threading
import time
import unicodedata
import zlib
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

ACCOUNT = {"id": "acct_ada", "email": "ada@example.com", "name": "Ada", "identities": ["github"], "plan": "free",
           "limits": {"builder_seconds": 18000, "warm_builders": 1, "idle_seconds": 90, "build_seconds": 300,
                      "stored_bytes": 1073741824, "build_bytes": 268435456},
           "usage": {"month": "2026-12", "builder_seconds": 4320, "stored_bytes": 35651584}}


ID = re.compile(r"[A-Za-z0-9_-]{22}")
HASH = re.compile(r"[0-9a-f]{64}")
# The kinds of file an account keeps, by their suffixes (``apps/hosted/src/api/names.ts``), as a manifest's document
# names them (``3mf`` is ``threemf`` there).
KINDS = {".xbf": "xbf", ".step": "step", ".stp": "step", ".stl": "stl", ".3mf": "threemf", ".glb": "glb", ".dxf": "dxf"}
MEMBERS = {"format", "name", "document", "files", "source"}
REQUIRED = {"format", "name", "document", "files"}
DOCUMENT = {"kind", "name", "file", "urdf", "packages", "references", "leftOut"}
PAGE = 200
GONE = "No share has this id: it expired, was deleted, or never existed."


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def judged(found: Any, kind: str) -> str | None:
    """Why ``found`` is no ``cad-file/1`` manifest of a file of ``kind``, or None for one that is."""
    if not isinstance(found, dict) or not REQUIRED <= set(found) <= MEMBERS or found.get("format") != "cad-file/1":
        return "not a cad-file/1 manifest: its format, name, document and files, and its source where it has one"
    name, document, files, source = found["name"], found["document"], found["files"], found.get("source", {})
    if not isinstance(name, str) or not 1 <= len(name) <= 200 or any(unicodedata.category(c) == "Cc" for c in name):
        return "its name is no document's"
    if not isinstance(files, dict) or not isinstance(source, dict):
        return "its files and its source are files by their paths"
    if not isinstance(document, dict) or not {"kind", "name", "file"} <= set(document) <= DOCUMENT \
            or document["file"] not in files:
        return "its document is not its kind, its name and its own file among its files"
    if document["kind"] != kind:
        return f"a {kind} file's document is a {kind}"
    if source and kind != "xbf":
        return "a manifest holds a source only beside a model's .xbf"
    if len(files) + len(source) > 200_000 or set(files) & set(source):
        return "its files and its source are at most 200,000, never a path of both"
    for path, listed in (*files.items(), *source.items()):
        if not path or len(path.encode("utf-8")) > 1024 or any(part in ("", ".", "..") for part in path.split("/")) \
                or "\\" in path or path.startswith("/"):
            return f"{path!r} is no path"
        if not isinstance(listed, dict) or set(listed) != {"sha256", "bytes", "at"} \
                or not HASH.fullmatch(str(listed["sha256"])) or type(listed["bytes"]) is not int or listed["bytes"] < 0:
            return f"{path}: not its sha256, bytes and at"
        at = listed["at"]
        if not isinstance(at, list) or not at or not all(
                isinstance(piece, list) and len(piece) == 3 and HASH.fullmatch(str(piece[0]))
                and type(piece[1]) is int and type(piece[2]) is int and piece[1] >= 0 and piece[2] > 0
                for piece in at):
            return f"{path}: at is not [[pack, offset, length], ...]"
    return None


def listed(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Every entry of a manifest's two maps, its files' and its source's."""
    return [*manifest["files"].values(), *manifest.get("source", {}).values()]


def safe(name: str) -> str:
    """A manifest's name as its zip's folder and file are named: letters, digits, ``.``, ``-`` and ``_``, others
    ``_``, no dot first or last, 100 characters at most; ``share`` where nothing is left."""
    kept = "".join(character if re.fullmatch(r"[A-Za-z0-9._-]", character) else "_" for character in name)
    return kept.lstrip(".")[:100].rstrip(".") or "share"


def zipped(folder: str, members: list[tuple[str, bytes]]) -> bytes:
    """The zip the remote makes of a document's files (each its path and its stored gzip member): its folder's entry,
    then each file sorted by its path's bytes, the member's deflate stream as it is with its trailer's CRC-32 and size
    (method 8) -- one not of the plain form gunzipped and stored (method 0) --, named in UTF-8, dated 1980-01-01 00:00;
    then the central directory."""
    data, central, count = bytearray(), bytearray(), 0

    def add(name: bytes, method: int, crc: int, body: bytes, size: int, attributes: int) -> None:
        nonlocal count
        offset = len(data)
        data.extend(struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0x0800, method, 0, 0x21, crc, len(body), size,
                                len(name), 0) + name + body)
        central.extend(struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, (3 << 8) | 20, 20, 0x0800, method, 0, 0x21, crc,
                                   len(body), size, len(name), 0, 0, 0, 0, attributes, offset) + name)
        count += 1

    add(f"{folder}/".encode(), 0, 0, b"", 0, (0o40755 << 16) | 0x10)
    for path, member in sorted(members, key=lambda item: item[0].encode("utf-8")):
        name = f"{folder}/{path}".encode()
        if member[:4] == b"\x1f\x8b\x08\x00":
            crc, size = struct.unpack("<II", member[-8:])
            add(name, 8, crc, member[10:-8], size, 0o100644 << 16)
        else:
            plain = gzip.decompress(member)
            add(name, 0, zlib.crc32(plain), plain, len(plain), 0o100644 << 16)
    return bytes(data + central + struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, count, count, len(central), len(data), 0))


def refusal(status: int, error: str, hint: str = "", headers: dict[str, str] | None = None,
            **more: Any) -> tuple[int, Any, dict]:
    return status, {"error": error, "hint": hint, **more}, headers or {}


@dataclass
class Flow:
    device_code: str
    user_code: str
    expires: float
    state: str = "pending"  # pending, allowed, denied
    asked: int = 0


@dataclass
class Remote:
    lifetime: float = 600.0
    interval: float = 0.0
    access_seconds: float = 3600.0
    allow_after: int | None = None
    slow_downs: int = 0
    busy: int = 0
    retry_after: str = "0"
    slow: float = 0.0
    most_pack: int = 8 * 1024 * 1024
    conflicts: int = 0
    losing: int = 0
    commits: int = 0
    account: dict[str, Any] = field(default_factory=lambda: dict(ACCOUNT))
    personal: set[str] = field(default_factory=set)
    packs: dict[str, bytes] = field(default_factory=dict)  # the account's, by pack id
    files: dict[str, dict[str, Any]] = field(default_factory=dict)  # by name: id, kind, revision, manifests
    shares: dict[str, dict[str, Any]] = field(default_factory=dict)  # by id: file, revision, with_source
    legacy: dict[str, tuple[bytes, str]] = field(default_factory=dict)  # an earlier share's zip and document, by id
    zips: dict[str, bytes] = field(default_factory=dict)  # a crafted zip in a share's place, by its id
    documents: dict[str, str] = field(default_factory=dict)  # the file a crafted zip names, by the share's id
    cut: int | None = None
    seen: list[tuple[str, str, dict[str, str], float]] = field(default_factory=list)
    flows: list[Flow] = field(default_factory=list)
    access: dict[str, float] = field(default_factory=dict)  # access token: when it expires
    refresh: set[str] = field(default_factory=set)  # refresh tokens it takes
    revoked: list[str] = field(default_factory=list)
    log: list[tuple[str, str, Any]] = field(default_factory=list)
    issued: int = 0
    url: str = ""
    _lock: threading.Lock = field(default_factory=threading.Lock)

    # ---- steering ----

    def reset(self) -> None:
        """What a push, a share and a clone left, and every knob of theirs, gone: an account that holds nothing."""
        with self._lock:
            for kept in (self.packs, self.files, self.shares, self.legacy, self.zips, self.documents):
                kept.clear()
            self.log.clear()
            self.seen.clear()
            self.busy, self.retry_after, self.most_pack = 0, "0", 8 * 1024 * 1024
            self.conflicts = self.losing = self.commits = 0
            self.cut = None

    def allow(self) -> None:
        self.flows[-1].state = "allowed"

    def deny(self) -> None:
        self.flows[-1].state = "denied"

    def expire(self) -> None:
        self.flows[-1].expires = time.time() - 1

    def paths(self) -> list[str]:
        return [path for _, path, _ in self.log]

    def puts(self, kind: str) -> list[tuple[str, str, dict[str, str], float]]:
        """The PUTs seen of ``kind``: ``pack`` or ``commit`` (a file's manifest)."""
        return [seen for seen in self.seen if seen[0] == "PUT" and seen[1].startswith(f"/v1/{kind.replace('commit', 'file')}s/")]

    def file_of(self, ident: str) -> dict[str, Any] | None:
        return next((row for row in self.files.values() if row["id"] == ident), None)

    def manifest(self, name: str, revision: int | None = None) -> dict[str, Any]:
        """The manifest of the file ``name``: its current revision's, or ``revision``'s."""
        row = self.files[name]
        return row["manifests"][revision or row["revision"]]

    def member(self, manifest: dict[str, Any], path: str, kept: str = "files") -> bytes:
        """A file's gzip member as the account holds it: the ranges of its entry in ``manifest``'s ``kept`` map, joined."""
        return b"".join(self.packs[pack][offset:offset + length] for pack, offset, length in manifest[kept][path]["at"])

    def read(self, name: str, path: str, kept: str = "files") -> bytes:
        """A file of the file ``name``'s current revision as a page (``files``) or a zip (``source`` too) reads it: its
        ranges joined, gunzipped, and checked against its entry."""
        manifest = self.manifest(name)
        entry = manifest[kept][path]
        data = gzip.decompress(self.member(manifest, path, kept))
        assert (len(data), sha(data)) == (entry["bytes"], entry["sha256"]), path
        return data

    def zip_of(self, manifest: dict[str, Any], with_source: bool = True) -> tuple[bytes, dict[str, str]]:
        """``manifest``'s zip, with its source where ``with_source``, and the headers it goes with."""
        folder = safe(manifest["name"])
        body = zipped(folder, [(path, self.member(manifest, path, kept)) for kept in ("files", "source")
                               if kept == "files" or with_source for path in manifest.get(kept, {})])
        return body, {"Content-Type": "application/zip", "Content-Disposition": f'attachment; filename="{folder}.zip"',
                      "Cache-Control": "no-store", "Cad-Share-Document": quote(manifest["document"]["file"],
                                                                               safe="/._~+-")}

    def entry(self, row: dict[str, Any]) -> dict[str, Any]:
        """A file's entry, as the API answers it."""
        share = next((found for found in self.shares.values() if found["file"] == row["id"]), None)
        return {"id": row["id"], "name": row["name"], "kind": row["kind"], "bytes": row["bytes"],
                "revision": row["revision"], "created": row["created"], "updated": row["updated"],
                "link": f"{self.url}/p/{row['id']}",
                "share": None if share is None else {"id": share["id"], "link": f"{self.url}/p/{share['id']}",
                                                     "revision": share["revision"]},
                "made_by": None}

    # ---- answers ----

    def _pair(self) -> dict[str, Any]:
        self.issued += 1
        access, refresh = f"at_{self.issued}", f"rt_{self.issued}"
        self.access[access] = time.time() + self.access_seconds
        self.refresh.add(refresh)
        return {"access_token": access, "token_type": "Bearer", "expires_in": self.access_seconds,
                "refresh_token": refresh, "scope": "cad:read cad:build"}

    def signed(self, bearer: str | None) -> bool:
        return bearer in self.personal or (bearer in self.access and self.access[bearer] > time.time())

    def answer(self, method: str, path: str, form: dict[str, str], bearer: str | None, data: bytes = b"",
               headers: dict[str, str] | None = None) -> tuple[int, Any, dict]:
        with self._lock:
            self.log.append((method, path, form or bearer))
            self.seen.append((method, path, dict(headers or {}), time.monotonic()))
            if self.busy:
                self.busy -= 1
                return 429, {"error": "rate_limited", "hint": "too many requests"}, {"Retry-After": self.retry_after}
            if (method, path) == ("POST", "/oauth/device"):
                if form.get("client_id") != "cad-cli":
                    return 400, {"error": "invalid_client"}, {}
                number = len(self.flows) + 1
                flow = Flow(f"dc_{number}", f"WDJB-MJH{number}", time.time() + self.lifetime)
                self.flows.append(flow)
                return 200, {"device_code": flow.device_code, "user_code": flow.user_code,
                             "verification_uri": f"{self.url}/device",
                             "verification_uri_complete": f"{self.url}/device?code={flow.user_code}",
                             "expires_in": self.lifetime, "interval": self.interval}, {}
            if (method, path) == ("POST", "/oauth/token"):
                return self._token(form)
            if (method, path) == ("POST", "/oauth/revoke"):
                token = form.get("token", "")
                self.refresh.discard(token)
                self.revoked.append(token)
                return 200, {}, {}
            if (method, path) == ("GET", "/v1/account"):
                if not self.signed(bearer):
                    return 401, {"error": "unauthorized", "hint": "sign in"}, {"WWW-Authenticate": "Bearer"}
                return 200, self.account, {}
            return self._storage(method, path, bearer, data)

    # ---- a push's and a clone's routes ----

    def _storage(self, method: str, address: str, bearer: str | None, data: bytes) -> tuple[int, Any, dict]:
        parts = urlsplit(address)
        path, query = parts.path, {key: values[0] for key, values in parse_qs(parts.query).items()}
        public = re.fullmatch(r"/p/([A-Za-z0-9_-]{22})\.zip|/v1/shares/([A-Za-z0-9_-]{22})/zip", path)
        if public and method == "GET":
            ident = public.group(1) or public.group(2)
            share = self.shares.get(ident)
            if ident in self.zips:
                document = self.documents.get(ident) or (
                    self.file_of(share["file"])["manifests"][share["revision"]]["document"]["file"] if share else "")
                return 200, self.zips[ident], {"Content-Type": "application/zip", **(
                    {"Cad-Share-Document": quote(document, safe="/._~+-")} if document else {})}
            if share is None:
                return refusal(404, "not_found", "No share of this id.")
            row = self.file_of(share["file"])
            return 200, *self.zip_of(row["manifests"][share["revision"]], share["with_source"])
        earlier = re.fullmatch(r"/([A-Za-z0-9_-]{22})\.zip", path)
        if earlier and method == "GET":
            if earlier.group(1) not in self.legacy:
                return refusal(404, "not_found", GONE)
            body, document = self.legacy[earlier.group(1)]
            return 200, body, {"Content-Type": "application/zip", **(
                {"Cad-Share-Document": quote(document, safe="/._~+-")} if document else {})}
        if not path.startswith("/v1/"):
            return refusal(404, "not_found", f"Nothing is at {path}.")
        if not self.signed(bearer):
            return refusal(401, "unauthorized", "Sign in: cad login.", {"WWW-Authenticate": "Bearer"})
        if (method, path) == ("POST", "/v1/packs/missing"):
            try:
                packs = json.loads(data)["packs"]
            except (ValueError, KeyError, TypeError):
                packs = None
            if not isinstance(packs, list) or len(packs) > 10_000 or not all(
                    isinstance(pack, str) and HASH.fullmatch(pack) for pack in packs):
                return refusal(400, "bad_request", 'The body is {"packs": [...]}.')
            return 200, {"missing": sorted({pack for pack in packs if pack not in self.packs})}, {}
        found = re.fullmatch(r"/v1/packs/([^/]+)", path)
        if found and method == "PUT":
            if not HASH.fullmatch(found.group(1)):
                return refusal(400, "bad_request", "A pack id is the lowercase hex SHA-256 of the pack's bytes.")
            if len(data) > self.most_pack:
                return refusal(413, "too_large", f"A pack is at most {self.most_pack} bytes.")
            if sha(data) != found.group(1):
                return refusal(400, "bad_pack", "The body's SHA-256 is not its pack id.")
            self.packs[found.group(1)] = data
            return 201, {"pack": found.group(1), "bytes": len(data)}, {}
        found = re.fullmatch(r"/v1/files/(.+)", path)
        if found and method == "PUT":
            return self._commit(unquote(found.group(1)), data)
        if (method, path) == ("GET", "/v1/files"):
            names = sorted(self.files)
            after = base64.urlsafe_b64decode(query["cursor"] + "=" * (-len(query["cursor"]) % 4)).decode() \
                if query.get("cursor") else None
            limit = int(query.get("limit") or PAGE)
            if not 1 <= limit <= PAGE:
                return refusal(400, "bad_request", f"limit is 1 to {PAGE}.")
            rest = [name for name in names if after is None or name > after]
            page, more = rest[:limit], len(rest) > limit
            return 200, {"files": [self.entry(self.files[name]) for name in page],
                         "next": base64.urlsafe_b64encode(page[-1].encode()).rstrip(b"=").decode() if more else None}, {}
        if (method, path) == ("POST", "/v1/shares"):
            try:
                body = json.loads(data)
            except ValueError:
                body = None
            source, with_source = (body or {}).get("source"), (body or {}).get("with_source", True)
            if not isinstance(source, str) or not isinstance(with_source, bool):
                return refusal(400, "bad_request", 'The body is {"source": "<a document\'s name or id>", '
                                                   '"with_source": true or false}.')
            linked = re.fullmatch(r"https?://[^/]+/p/([A-Za-z0-9_-]{22})", source)
            ident = linked.group(1) if linked else source if ID.fullmatch(source) else None
            row = self.file_of(ident) if ident is not None else self.files.get(source)
            if row is None:
                return refusal(404, "not_found", f"You have no document {json.dumps(source)}.")
            share = next((found for found in self.shares.values() if found["file"] == row["id"]), None)
            made = share is None
            if made:
                share = {"id": _new_id(), "file": row["id"], "created": time.time()}
                self.shares[share["id"]] = share
            share.update(revision=row["revision"], with_source=with_source, updated=time.time())
            return 201 if made else 200, {"id": share["id"], "link": f"{self.url}/p/{share['id']}",
                                          "zip": f"{self.url}/p/{share['id']}.zip", "document": row["id"],
                                          "revision": share["revision"]}, {}
        if (method, path) == ("GET", "/v1/shares"):
            return 200, {"shares": [{"id": share["id"], "link": f"{self.url}/p/{share['id']}", "document": share["file"],
                                     "name": self.file_of(share["file"])["name"], "revision": share["revision"],
                                     "created": share["created"], "updated": share["updated"]}
                                    for share in sorted(self.shares.values(), key=lambda share: -share["updated"])]}, {}
        found = re.fullmatch(r"/v1/documents/([A-Za-z0-9_-]{22})/manifest", path)
        if found and method == "GET":
            row = self.file_of(found.group(1))
            if row is None:
                return refusal(404, "not_found", "You have no document of this id.")
            return 200, row["manifests"][row["revision"]], {
                "ETag": f'"{row["revision"]}"', "Cad-Revision": str(row["revision"]),
                "Cad-File-Name": quote(row["name"], safe="/._~+-")}
        found = re.fullmatch(r"/v1/documents/([A-Za-z0-9_-]{22})/zip", path)
        if found and method == "GET":
            row = self.file_of(found.group(1))
            if row is None:
                return refusal(404, "not_found", "You have no document of this id.")
            return 200, *self.zip_of(row["manifests"][row["revision"]])
        return refusal(404, "not_found", f"Nothing is at {path}.")

    def _commit(self, name: str, data: bytes) -> tuple[int, Any, dict]:
        suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if suffix not in KINDS or any(part in ("", ".", "..") for part in name.split("/")):
            return refusal(400, "bad_request", f"{json.dumps(name)} is no file's name.")
        try:
            manifest = json.loads(data)
        except ValueError:
            return refusal(400, "bad_request", "The body is not JSON in UTF-8.")
        why = judged(manifest, KINDS[suffix])
        if why is not None:
            return refusal(400, "bad_request", why)
        self.commits += 1
        if self.losing:
            self.losing -= 1
            self.packs.clear()
        named = {piece[0] for entry in listed(manifest) for piece in entry["at"]}
        missing = sorted(named - set(self.packs))
        if missing:
            return refusal(409, "missing_packs", "This account holds no pack of these ids: upload them, then commit "
                                                 "again.", missing=missing)
        for entry in listed(manifest):
            for pack, offset, length in entry["at"]:
                if offset + length > len(self.packs[pack]):
                    return refusal(400, "bad_request", f"A range runs past the end of pack {pack}.")
        if self.conflicts:
            self.conflicts -= 1
            return refusal(409, "conflict", "Another commit changed this file. Read it and commit again.")
        row = self.files.get(name)
        made = row is None
        if made:
            row = self.files[name] = {"id": _new_id(), "name": name, "kind": KINDS[suffix], "revision": 0,
                                      "created": time.time(), "manifests": {}}
        row["revision"] += 1
        row["manifests"][row["revision"]] = manifest
        row.update(updated=time.time(), bytes=sum(entry["bytes"] for entry in manifest["files"].values()))
        entry = self.entry(row)
        return 201 if made else 200, entry, {"ETag": f'"{row["revision"]}"'}

    def _token(self, form: dict[str, str]) -> tuple[int, Any, dict]:
        grant = form.get("grant_type")
        if grant == "refresh_token":
            token = form.get("refresh_token", "")
            if token not in self.refresh:
                return 400, {"error": "invalid_grant"}, {}
            self.refresh.discard(token)
            return 200, self._pair(), {}
        if grant != "urn:ietf:params:oauth:grant-type:device_code":
            return 400, {"error": "unsupported_grant_type"}, {}
        flow = next((flow for flow in self.flows if flow.device_code == form.get("device_code")), None)
        if flow is None:
            return 400, {"error": "invalid_grant"}, {}
        flow.asked += 1
        if flow.expires <= time.time():
            return 400, {"error": "expired_token"}, {}
        if self.slow_downs:
            self.slow_downs -= 1
            return 400, {"error": "slow_down"}, {}
        if self.allow_after is not None and flow.asked >= self.allow_after and flow.state == "pending":
            flow.state = "allowed"
        if flow.state == "denied":
            return 400, {"error": "access_denied"}, {}
        if flow.state == "pending":
            return 400, {"error": "authorization_pending"}, {}
        flow.state = "used"
        return 200, self._pair(), {}


def _new_id() -> str:
    """A new id: 22 characters of base64url, never a dash first, as the remote draws them."""
    while True:
        drawn = base64.urlsafe_b64encode(secrets.token_bytes(16)).rstrip(b"=").decode("ascii")
        if not drawn.startswith("-"):
            return drawn


def start(cleanup: Any, **given: Any) -> Remote:
    """The stand-in started on a free port of 127.0.0.1 until ``cleanup`` (a test's ``addCleanup``) stops it."""
    remote = Remote(**given)

    class Handler(BaseHTTPRequestHandler):
        def _serve(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            form = {key: values[0] for key, values in parse_qs(raw.decode("utf-8", "replace")).items()} \
                if self.headers.get("Content-Type") == "application/x-www-form-urlencoded" else {}
            sent = self.headers.get("Authorization") or ""
            bearer = sent[len("Bearer "):] if sent.startswith("Bearer ") else None
            if self.path == "/v1/account" and remote.slow:
                time.sleep(remote.slow)
            status, body, headers = remote.answer(self.command, self.path, form, bearer, raw, dict(self.headers))
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            if isinstance(body, bytes) and remote.cut is not None:  # its length whole, then part of it and no more
                self.send_response(status)
                for name, value in {**headers, "Content-Length": str(len(data))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data[:remote.cut])
                self.wfile.flush()
                self.close_connection = True
                return
            self.send_response(status)
            if not isinstance(body, bytes):
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = _serve

        def log_message(self, *_: Any) -> None:
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    http.daemon_threads = True
    remote.url = f"http://127.0.0.1:{http.server_address[1]}"
    thread = threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()

    def stop() -> None:
        http.shutdown()
        http.server_close()

    cleanup(stop)
    return remote
