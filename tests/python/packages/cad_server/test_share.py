"""``cad share`` and ``cad import``, the client's half of the share protocol (``cad-share/2``), run against a stand-in
service written here that speaks its API and holds a client to it -- a pack named by the SHA-256 of its body, the
owner and its two hashes made by the first write and a write of another secret refused, a manifest of the protocol's
shape (its name, entry and made, its view and its files), a commit's 409 naming the packs it lacks, a commit that
another replaced meanwhile refused, the packs neither manifest names deleted, a delete by either secret, and a share's
files served as the service serves them, a zip of one folder made from their stored gzip members -- storing what it is
sent, and an engine of this file's own that builds a model and writes each view bundle.

What it holds the command to: the first share is refused, naming ``--yes`` and what goes, and ``--yes`` shares and
records the agreement; ``cad share off`` refuses even with ``--yes``; a first share sends every file of the bundle the
engine wrote and the file itself, and the file's folder of the cache keeps the bundle, which the next share writes
over and reuses, and where each file lives; sharing again keeps the link, starts the expiry again and sends only what
changed (nothing, for a file unchanged); a share is of one file, by its canonical path, named by its path or its
document's id the same share, the same after the engine restarts, kept in the file's entry of the library, which this
user alone may read; a 403, a share the library holds without its keys and an expired one each make a new share; one
``cad share`` of a file at a time; a delete works from the library and from a link, and removes what the share kept in
the cache; what travelled in words and in ``--json``; no secret in any request's address, error or file but the
library, and the view link only in the output and the library; a connection refused, or refused by something that is
not the service, said in one line; a folder and a script refused (a KiCad board's and a schematic's shares are
``test_share_kicad.py``'s, against the share service itself). Assets only, never code: a model, shared by its
``.xbf``, is that file alone, though its closure names its script, its modules and what it read, and no byte of them
travels; a model edited since its last run goes as that run made it, said, naming the run of its script; a file
document's file itself (its bytes once, the view's too) and a URDF's mesh files beside it; a file of no asset kind (a
script among a KiCad library's footprints, a URDF's "mesh" that is one) left out and said, and a share whose files would
hold one refused before anything is sent. With no engine: a document's files, their root and the two caps on it, what
is left out; what is sent, the files a bundle's manifest lists as gzip members in reading order and then its files, one
member for identical bytes, in packs closed at 4 MiB with a file split over two (a large ``.xbf`` among them), a 409
naming missing packs sending their files again (twice at most), one naming none committing again once, and a 429
waited out; and ``cad import``: the files written as the zip holds them, a model's ``.xbf`` alone, the file it is of
and the step that shows it said, nothing run, a folder that holds files refused, a share gone said, every entry
refused that would land outside its folder, and the shared file kept in the library with the link it came from, one
entry a link. A share's link wherever cad takes a document: the file this computer shared under it, else its import's
copy of the shared file (a model's ``.xbf``, there with nothing run), else refused in one line naming the import to
make, an import whose folder is gone too. The fixtures are made in a temporary folder.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import unittest
import zipfile
import zlib
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.support import viewer_service
from tests.python.support.paths import SOURCE_PATH, add_sources

add_sources()

ID = re.compile(r"[A-Za-z0-9_-]{22}")
# The document a share this computer made is of, in the records a test writes.
DOCUMENT = "1024a2f2-2b65-5151-8299-282973f2a9fc"
SECRET = re.compile(r"[A-Za-z0-9_-]{43}")
HASH = re.compile(r"[0-9a-f]{64}")
MIB = 1024 * 1024
NO_PROXY = {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
MEMBERS = {"format", "name", "document", "files", "source"}
REQUIRED = {"format", "name", "document", "files"}
DOCUMENT = {"kind", "name", "file", "urdf", "packages", "references", "leftOut"}

# A tetrahedron, as an ASCII STL.
STL = """solid tetra
facet normal 0 0 -1
 outer loop
  vertex 0 0 0
  vertex 0 10 0
  vertex 10 0 0
 endloop
endfacet
facet normal 0 -1 0
 outer loop
  vertex 0 0 0
  vertex 10 0 0
  vertex 0 0 10
 endloop
endfacet
facet normal -1 0 0
 outer loop
  vertex 0 0 0
  vertex 0 0 10
  vertex 0 10 0
 endloop
endfacet
facet normal 0.577 0.577 0.577
 outer loop
  vertex 10 0 0
  vertex 0 10 0
  vertex 0 0 10
 endloop
endfacet
endsolid tetra
"""

# A robot of two links, each drawn by a mesh file: one beside it, one in a folder above its own.
URDF = """<robot name="arm">
  <link name="base"><visual><geometry><mesh filename="meshes/base.stl"/></geometry></visual>
    <collision><geometry><mesh filename="meshes/base.stl"/></geometry></collision></link>
  <link name="tip"><visual><geometry><mesh filename="../parts/tip.stl"/></geometry></visual></link>
  <joint name="turn" type="revolute"><parent link="base"/><child link="tip"/><axis xyz="0 0 1"/>
    <limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
</robot>
"""

# A ROS package's description, in its urdf/ folder: a mesh named by a path out of it, and one by its package.
ROS_URDF = """<robot name="arm">
  <link name="base"><visual><geometry><mesh filename="../meshes/base.stl"/></geometry></visual></link>
  <link name="tip"><visual><geometry><mesh filename="package://pkg/meshes/tip.stl"/></geometry></visual></link>
  <joint name="turn" type="revolute"><parent link="base"/><child link="tip"/><axis xyz="0 0 1"/>
    <limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
</robot>
"""

# A model of one part: a module of its project gives its width and a file of it the hole; a file beside the project,
# which the project's .git keeps out of it, its thickness.
PLATE = """import json
from pathlib import Path

import build123d as bd
from cad import xbf

from lib.sizes import WIDTH


@xbf
def plate():
    here = Path(__file__).parent
    hole = json.loads((here / "data" / "hole.json").read_text(encoding="utf-8"))["radius"]
    thick = json.loads((here.parent / "stock.json").read_text(encoding="utf-8"))["thick"]
    body = bd.Box(WIDTH, 30, thick) - bd.Cylinder(hole, 10)
    body.label = "plate"
    return body


if __name__ == "__main__":
    plate()
"""


def _sha(data: str | bytes) -> str:
    return hashlib.sha256(data.encode("ascii") if isinstance(data, str) else data).hexdigest()


def _judged(found: Any) -> str | None:
    """Why ``found`` is no share manifest of the protocol's shape, or None for one that is."""
    if not isinstance(found, dict) or not REQUIRED <= set(found) <= MEMBERS or found.get("format") != "cad-share/3":
        return "not a cad-share/3 manifest: its format, name, document and files, and its source where it has one"
    name, document, files, source = found["name"], found["document"], found["files"], found.get("source", {})
    if not isinstance(name, str) or not 1 <= len(name) <= 200 or any(unicodedata.category(c) == "Cc" for c in name):
        return "its name is no document's"
    if not isinstance(files, dict) or not isinstance(source, dict):
        return "its files and its source are files by their paths"
    if not isinstance(document, dict) or not {"kind", "name", "file"} <= set(document) <= DOCUMENT \
            or document["file"] not in files:
        return "its document is not its kind, its name and its own file among its files"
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


def _listed(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Every entry of a manifest's two maps, its files' and its source's."""
    return [*manifest["files"].values(), *manifest.get("source", {}).values()]


def _safe(name: str) -> str:
    """A share's name as its zip's folder and file are named: letters, digits, ``.``, ``-`` and ``_``, others ``_``,
    no dot first or last, 100 characters at most; ``share`` where nothing is left."""
    kept = "".join(character if re.fullmatch(r"[A-Za-z0-9._-]", character) else "_" for character in name)
    return kept.lstrip(".")[:100].rstrip(".") or "share"


def _zipped(folder: str, members: list[tuple[str, bytes]]) -> bytes:
    """The zip the service makes of a share's files (each its path and its stored gzip member): its folder's entry,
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


class Service:
    """The share service's API as the protocol says it, in memory: ``shares`` by id, each its ``owner`` (the two hashes
    the first write made), its ``packs`` by pack id, its ``manifest`` and the one it replaced, and its expiry; and each
    share's files as a zip (``GET /<id>.zip``). Every request seen (``seen``: method, path, headers, when). Each
    commit's expiry is a second later than the one before, as if time passed between them. Its knobs: ``most_pack``
    (the most a pack may be), ``limited`` (how many requests to answer 429 next, with ``Retry-After: retry_after``),
    ``conflicts`` (how many commits to refuse as if another replaced the manifest meanwhile), ``losing`` (how many
    commits find every pack of their share gone), ``zips`` (a zip to answer for an id in place of the share's) and
    ``cut`` (how many bytes of a zip, or of a commit's answer, to send before the connection closes, its length
    said whole)."""

    def __init__(self) -> None:
        self.shares: dict[str, dict[str, Any]] = {}
        self.seen: list[tuple[str, str, dict[str, str], float]] = []
        self.lock = threading.Lock()
        self.reset()
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:
                pass

            def answer(self, status: int, body: dict[str, Any] | None = None,
                       headers: dict[str, str] | None = None) -> None:
                self.raw(status, b"" if body is None else json.dumps(body).encode(),
                         {**({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})})

            def raw(self, status: int, data: bytes, headers: dict[str, str]) -> None:
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)

            def refuse(self, status: int, error: str, hint: str = "", headers: dict[str, str] | None = None,
                       **more: Any) -> None:
                self.answer(status, {"error": error, "hint": hint, **more}, headers)

            def route(self) -> tuple[str | None, str | None]:
                match = re.fullmatch(r"/v1/shares/([^/]+)(?:/packs/([^/]+))?", self.path)
                if match is None or not ID.fullmatch(match.group(1)):
                    return None, None
                return match.group(1), match.group(2)

            def bearer(self) -> str | None:
                given = self.headers.get("Authorization") or ""
                secret = given[len("Bearer "):] if given.startswith("Bearer ") else ""
                return secret if SECRET.fullmatch(secret) else None

            def body(self) -> bytes | None:
                if self.headers.get("Content-Length") is None:
                    self.refuse(411, "length_required")
                    return None
                return self.rfile.read(int(self.headers["Content-Length"]))

            def owned(self, ident: str, write: str, hashed: str) -> dict[str, Any] | None:
                """The share, its owner made by this first write; None, refused, where another write secret made it."""
                share = service.shares.setdefault(ident, {"owner": None, "packs": {}, "manifest": None,
                                                          "replaced": None, "expires": None})
                if share["owner"] is None:
                    share["owner"] = {"write": _sha(write), "delete": hashed}
                elif share["owner"]["write"] != _sha(write):
                    self.refuse(403, "forbidden", "this share is another's")
                    return None
                return share

            def do_GET(self) -> None:  # noqa: N802
                service.seen.append((self.command, self.path, dict(self.headers), time.monotonic()))
                match = re.fullmatch(r"/([A-Za-z0-9_-]{22})\.zip", self.path)
                if match is None:
                    return self.refuse(404, "not_found", "no such page")
                with service.lock:
                    if service.limited:
                        service.limited -= 1
                        return self.refuse(429, "rate_limited", "too many", {"Retry-After": service.retry_after})
                    crafted = service.zips.get(match.group(1))
                    share = service.shares.get(match.group(1)) or {}
                    manifest = share.get("manifest")
                    if crafted is None and manifest is None:
                        return self.refuse(404, "not_found", "no such share: it expired, or was deleted")
                    name = _safe(manifest["name"] if manifest else "share")
                    body = crafted if crafted is not None else _zipped(name, [
                        (path, service.member(match.group(1), path, kept)) for kept in ("files", "source")
                        for path in manifest.get(kept, {})])
                headers = {"Content-Type": "application/zip", "Cache-Control": "no-store",
                           "Content-Disposition": f'attachment; filename="{name}.zip"',
                           "X-Robots-Tag": "noindex, nofollow"}
                document = manifest["document"]["file"] if manifest else service.documents.get(match.group(1))
                if document:
                    from urllib.parse import quote

                    headers["Cad-Share-Document"] = quote(document, safe="/._~+-")
                if service.cut is not None:  # the answer's headers, its length whole, then part of it and no more
                    self.send_response(200)
                    for name, value in {**headers, "Content-Length": str(len(body))}.items():
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(body[:service.cut])
                    self.wfile.flush()
                    self.close_connection = True
                    return None
                return self.raw(200, body, headers)

            do_HEAD = do_GET  # noqa: N815

            def do_PUT(self) -> None:  # noqa: N802
                service.seen.append(("PUT", self.path, dict(self.headers), time.monotonic()))
                ident, pack = self.route()
                hashed = self.headers.get("Cad-Delete-Hash") or ""
                body = self.body()
                if body is None:
                    return None
                if ident is None or (pack is not None and not HASH.fullmatch(pack)) or not HASH.fullmatch(hashed):
                    return self.refuse(400, "bad_request", "a bad id, pack id or hash")
                write = self.bearer()
                if write is None:
                    return self.refuse(401, "unauthorized")
                with service.lock:
                    if service.limited:
                        service.limited -= 1
                        return self.refuse(429, "rate_limited", "too many", {"Retry-After": service.retry_after})
                    return self.pack(ident, pack, body, write, hashed) if pack is not None else \
                        self.commit(ident, body, write, hashed)

            def pack(self, ident: str, pack: str, body: bytes, write: str, hashed: str) -> None:
                if len(body) > service.most_pack:
                    return self.refuse(413, "too_large", f"at most {service.most_pack} bytes")
                if _sha(body) != pack:
                    return self.refuse(400, "bad_pack", "the body's SHA-256 is not its pack id")
                share = self.owned(ident, write, hashed)
                if share is None:
                    return None
                share["packs"][pack] = body
                return self.answer(201, {"pack": pack, "bytes": len(body) + 28})

            def commit(self, ident: str, body: bytes, write: str, hashed: str) -> None:
                if self.headers.get("Content-Type") != "application/json":
                    return self.refuse(400, "bad_manifest", "not JSON")
                try:
                    manifest = json.loads(body)
                except ValueError:
                    manifest = None
                why = _judged(manifest)
                if why is not None:
                    return self.refuse(400, "bad_manifest", why)
                share = self.owned(ident, write, hashed)
                if share is None:
                    return None
                service.commits += 1
                if service.losing:
                    service.losing -= 1
                    share["packs"].clear()
                named = {piece[0] for entry in _listed(manifest) for piece in entry["at"]}
                missing = sorted(named - set(share["packs"]))
                if missing:
                    return self.refuse(409, "missing_packs", "upload them, then commit again", missing=missing)
                for entry in _listed(manifest):
                    for pack, offset, length in entry["at"]:
                        if offset + length > len(share["packs"][pack]):
                            return self.refuse(400, "bad_manifest", f"a file lies past the end of {pack}")
                if service.conflicts:
                    service.conflicts -= 1
                    return self.refuse(409, "conflict", "another commit replaced the share meanwhile: try again")
                replaced, share["replaced"], share["manifest"] = share["manifest"], share["manifest"], manifest
                kept = named | ({piece[0] for entry in _listed(replaced) for piece in entry["at"]} if replaced else set())
                share["packs"] = {name: data for name, data in share["packs"].items() if name in kept}
                expires = datetime(2030, 1, 1, tzinfo=timezone.utc) + timedelta(days=7, seconds=service.commits)
                share["expires"] = expires.strftime("%Y-%m-%dT%H:%M:%SZ")
                said = {"id": ident, "expires": share["expires"], "files": len(_listed(manifest)),
                        "bytes": sum(len(share["packs"][name]) + 28 for name in named)}
                if service.cut is not None:  # the commit's answer: its status and length, then part of it and no more
                    body = json.dumps(said).encode()
                    self.send_response(201 if replaced is None else 200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body[:service.cut])
                    self.wfile.flush()
                    self.close_connection = True
                    return None
                return self.answer(201 if replaced is None else 200, said)

            def do_DELETE(self) -> None:  # noqa: N802
                service.seen.append(("DELETE", self.path, dict(self.headers), time.monotonic()))
                ident, pack = self.route()
                if ident is None or pack is not None:
                    return self.refuse(400, "bad_request")
                secret = self.bearer()
                if secret is None:
                    return self.refuse(401, "unauthorized")
                with service.lock:
                    found = service.shares.get(ident)
                    if found is None or found["owner"] is None:
                        return self.refuse(404, "not_found")
                    if _sha(secret) not in (found["owner"]["write"], found["owner"]["delete"]):
                        return self.refuse(403, "forbidden", "that secret deletes nothing here")
                    del service.shares[ident]
                return self.answer(204)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def reset(self) -> None:
        with self.lock:
            self.shares.clear()
            self.seen.clear()
            self.most_pack, self.limited, self.retry_after = 8 * MIB, 0, "1"
            self.conflicts = self.losing = self.commits = 0
            self.zips: dict[str, bytes] = {}
            self.documents: dict[str, str] = {}  # the document a crafted zip names, where no manifest does
            self.cut: int | None = None

    def puts(self, kind: str) -> list[tuple[str, str, dict[str, str], float]]:
        """The PUTs seen of ``kind``: ``pack`` or ``commit``."""
        return [seen for seen in self.seen if seen[0] == "PUT" and ("/packs/" in seen[1]) == (kind == "pack")]

    def member(self, ident: str, path: str, kept: str = "files") -> bytes:
        """A file's gzip member as a share holds it: the ranges of its entry in the manifest's ``kept`` map, joined."""
        share = self.shares[ident]
        return b"".join(share["packs"][pack][offset:offset + length]
                        for pack, offset, length in share["manifest"][kept][path]["at"])

    def read(self, ident: str, path: str, kept: str = "files") -> bytes:
        """A file of a share as a page (``files``) or a zip (``source`` too) reads it: its ranges joined, gunzipped,
        and checked against its entry."""
        entry = self.shares[ident]["manifest"][kept][path]
        data = gzip.decompress(self.member(ident, path, kept))
        assert (len(data), _sha(data)) == (entry["bytes"], entry["sha256"]), path
        return data

    def close(self) -> None:
        self.http.shutdown()
        self.http.server_close()


class NotTheService:
    """What a proxy that refuses a host answers: a 403 with a page, no JSON. It reads the request's body before it
    answers, as a proxy reads what it was sent: a socket closed with bytes it never read is reset, not closed, on
    Windows, and the reset can reach the client before the 403 does (``WinError 10053``), so the client would say
    the connection was lost instead of what the proxy answered."""

    def __init__(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_PUT(self) -> None:  # noqa: N802
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(403)
                page = b"<html>blocked by policy</html>"
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.http.shutdown()
        self.http.server_close()


def _library(state: Path, rows: list[dict[str, Any]]) -> None:
    """The library of the state folder ``state`` written with the shares ``rows`` (records, ``sharing.record_of``'s)
    in their files' entries, as ``cad share`` keeps them, and nothing else."""
    files: dict[str, Any] = {}
    for row in rows:
        entry = files.setdefault(row["document"]["id"], {"path": row["document"]["path"], "created": 1.0})
        entry.setdefault("shares", {})[row["service"]] = {
            "link": row["view"], "write": row["write"], "delete": row["delete"], "expires": row["expires"]}
    state.mkdir(parents=True, exist_ok=True)
    # Landed whole, a new file in its place, as cad writes it (``state.Folder.write``): a reader that kept the library
    # by its file's stamp then reads it again, where a rewrite in place within the clock's tick (on Windows some
    # 16 ms) and of the same size would keep the stamp.
    landing = state / "library.json.landing"
    landing.write_text(json.dumps({"schema": 1, "projects": {}, "files": files}), encoding="utf-8")
    os.replace(landing, state / "library.json")


def _write(folder: Path, files: dict[str, str | bytes]) -> Path:
    """These files written in ``folder``, each by its path there."""
    for path, data in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return folder


class ShareTest(unittest.TestCase):
    """The command, run as a person runs it, with an engine and a state and cache of this file's own."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.given = viewer_service.isolate(cls.addClassCleanup)  # an engine, a state and a cache of this file's own
        cls.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="share-")))
        cls.addClassCleanup(shutil.rmtree, cls.base, True)
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        patch = mock.patch.dict(os.environ, NO_PROXY)
        patch.start()
        cls.addClassCleanup(patch.stop)
        (cls.base / "other.stl").write_bytes(STL.replace("tetra", "other").encode())
        (cls.base / "parts").mkdir()
        cls.state = Path(cls.given["CAD_STATE_DIR"])
        cls.cache = Path(cls.given["CAD_CACHE_DIR"])

    def setUp(self) -> None:
        from cad_server.settings import write_section

        (self.base / "tetra.stl").write_bytes(STL.encode())  # bytes: Windows writes text with \r\n
        (self.state / "library.json").unlink(missing_ok=True)
        write_section("share", None, path=self.state / "settings.json")
        shutil.rmtree(self.cache / "documents", ignore_errors=True)
        self.service.reset()

    def env(self, **more: str) -> dict[str, str]:
        return {**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_SHARE_URL": self.service.url, "CAD_TELEMETRY": "0",
                "CAD_UPDATE_CHECK": "0", **NO_PROXY, **more}

    def command(self, *args: str) -> list[str]:
        return [sys.executable, "-m", "cad_server.cli", "share", *args]

    def cad(self, *args: str, cwd: Path | None = None, **more: str) -> Any:
        return viewer_service.run(self.command(*args), env=self.env(**more), cwd=cwd or self.base)

    def shared(self, *args: str, target: str = "tetra.stl", cwd: Path | None = None, **more: str) -> dict[str, Any]:
        done = self.cad(target, "--yes", "--json", *args, cwd=cwd, **more)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(len(done.stdout.splitlines()), 1, done.stdout)
        return json.loads(done.stdout)

    def records(self) -> list[dict[str, Any]]:
        """The shares this computer keeps, as the library holds them (``sharing.records``)."""
        from cad_server import sharing

        return sharing.records()

    def write_records(self, rows: list[dict[str, Any]]) -> None:
        _library(self.state, rows)

    def folder(self, target: str = "tetra.stl") -> Path:
        from cad._engine.ids import file_id
        from cad_server import sharing

        return sharing.folder_of(file_id(self.base / target))

    def unplaced(self, found: dict[str, Any]) -> None:
        """The share names no place of this computer's -- no folder of it, and not the id this computer names the file
        by, a digest of its path that anyone could test guesses against -- in its manifest or its files."""
        manifest = self.service.shares[found["id"]]["manifest"]
        for path, data in [*((path, self.service.read(found["id"], path)) for path in manifest["files"]),
                           ("manifest", json.dumps(manifest).encode())]:
            self.assertNotIn(str(self.base).encode(), data, path)
            self.assertNotIn(found["document"]["id"].encode(), data, path)

    def import_(self, *args: str, cwd: Path, elsewhere: bool = False) -> Any:
        """``cad import``, on this computer, or ``elsewhere``: on another, with a state, a cache and an engine folder of
        its own (no server runs there, so the import's record is kept by the command), which keep no record of this
        computer's shares."""
        other = Path(tempfile.mkdtemp(prefix="elsewhere-", dir=self.base)) if elsewhere else None
        more = {"CAD_STATE_DIR": str(other / "state"), "CAD_CACHE_DIR": str(other / "cache"),
                "CAD_ENGINE_DIR": str(other / "engine")} if other else {}
        return viewer_service.run([sys.executable, "-m", "cad_server.cli", "import", *args], env=self.env(**more),
                                 cwd=cwd)

    # --- agreeing, and the setting -------------------------------------------------------------------------------

    def test_the_first_share_is_refused_naming_yes_and_yes_shares_and_records(self) -> None:
        refused = self.cad("tetra.stl")
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertEqual(refused.stdout, "")
        words = refused.stderr
        for said in ("cad share tetra.stl --yes", "the file itself, which anyone with the link can open in the hosted "
                     "viewer and download",
                     "Never an installed library",
                     "Which of its files go is judged by their names and kinds, never by what they hold",
                     "A source file is read only to check that its bytes are the ones the build record holds",
                     f"\n  Its files, from {self.base}: tetra.stl\n",
                     self.service.url, "anyone with the link can open it and download what goes", "7 days", "delete link",
                     "Ask the person"):
            self.assertIn(said, words)
        self.assertNotIn("Its code does not go", words)  # a model's line alone
        self.assertEqual(self.service.seen, [])
        # As its help says: the first share never asks, and is refused without --yes, wherever it runs.
        self.assertIn("the first share on a computer never asks, and without it is refused",
                      " ".join(self.cad("--help").stdout.split()))
        as_json = json.loads(self.cad("tetra.stl", "--json").stdout)
        self.assertEqual((as_json["ok"], as_json["reason"], as_json["userActionRequired"], as_json["next"]),
                         (False, "confirmation_required", True, ["cad share tetra.stl --json --yes"]))
        self.assertEqual(self.service.seen, [])

        done = self.cad("tetra.stl", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 6, done.stdout)
        self.assertRegex(lines[0], r"^Shared tetra\.stl, an STL: the file itself; 1 file, [\d.]+ (B|KiB) uploaded$")
        self.assertEqual(lines[1], f"Its files, from {self.base}: tetra.stl")
        lines = lines[1:]
        self.assertRegex(lines[1], rf"^View: +{re.escape(self.service.url)}/[A-Za-z0-9_-]{{22}}$")
        self.assertEqual(lines[2], f"Files:   {lines[1].split()[1]}.zip")
        self.assertRegex(lines[3], rf"^Delete: +{re.escape(self.service.url)}/[A-Za-z0-9_-]{{22}}#delete="
                                   r"[A-Za-z0-9_-]{43}$")
        self.assertRegex(lines[4], r"^Expires: 2030-01-08 00:00 UTC, 7 days after this share; sharing it again")
        (ident,) = self.service.shares
        (record,) = self.records()
        self.assertEqual(record["id"], ident)
        self.assertNotIn("key", record)
        self.assertEqual((record["view"], record["remove"]), (lines[1].split()[1], lines[3].split()[1]))
        # Each hash is of the secret's 43-character text, not of the bytes it decodes to.
        owner = self.service.shares[ident]["owner"]
        self.assertEqual(owner, {"write": hashlib.sha256(record["write"].encode()).hexdigest(),
                                 "delete": hashlib.sha256(record["delete"].encode()).hexdigest()})
        self.assertEqual(record["document"]["path"], str(self.base / "tetra.stl"))
        # Kept in the file's entry of the library, which holds the share's keys: this user's alone to read.
        from cad._engine.ids import file_id

        library = json.loads((self.state / "library.json").read_text(encoding="utf-8"))
        self.assertEqual(library["files"][file_id(self.base / "tetra.stl")]["shares"],
                         {self.service.url: {"link": record["view"], "write": record["write"],
                                             "delete": record["delete"], "expires": record["expires"]}})
        self.assertEqual(sorted(path.name for path in self.state.glob("*.json") if "shares" in path.name
                                or "imports" in path.name), [])
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE((self.state / "library.json").stat().st_mode), 0o600)
        # Agreed once: another document needs no --yes.
        again = self.cad("other.stl")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(len(self.service.shares), 2)

    def test_off_refuses_even_with_yes_until_on(self) -> None:
        off = self.cad("off")
        self.assertEqual(off.returncode, 0, off.stdout + off.stderr)
        refused = self.cad("tetra.stl", "--yes", "--json")
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        self.assertEqual(json.loads(refused.stdout)["reason"], "declined")
        self.assertIn("cad share on", json.loads(refused.stdout)["error"])
        self.assertEqual(self.service.seen, [])
        self.assertEqual(json.loads(self.cad("status", "--json").stdout)["sharing"], "off")
        self.assertEqual(self.cad("on").returncode, 0)
        self.shared()
        self.assertEqual(len(self.service.shares), 1)

    def test_the_setting_is_written_here_where_no_server_runs(self) -> None:
        empty = tempfile.mkdtemp(prefix="eng-", dir="/tmp" if os.name != "nt" else None)
        self.addCleanup(shutil.rmtree, empty, True)
        self.assertEqual(self.cad("off", CAD_ENGINE_DIR=empty).returncode, 0)
        status = json.loads(self.cad("status", "--json", CAD_ENGINE_DIR=empty).stdout)
        self.assertEqual((status["sharing"], status["agreed"], status["service"]), ("off", False, self.service.url))

    # --- what travels --------------------------------------------------------------------------------------------

    def test_a_first_share_sends_every_file_and_the_files_folder_of_the_cache_keeps_where_they_are(self) -> None:
        found = self.shared()
        folder = self.folder()
        self.assertEqual(folder, self.cache / "documents" / found["document"]["id"])  # the cache's folder of the file
        share = self.service.shares[found["id"]]
        # Its files and the document among them, which is all a page reads: no view of them is made.
        self.assertEqual(share["manifest"]["document"], {"kind": "stl", "name": "tetra.stl", "file": "tetra.stl"})
        self.assertEqual(sorted(share["manifest"]), ["document", "files", "format", "name"])
        self.unplaced(found)
        packs = self.service.puts("pack")
        self.assertEqual(found["sent"]["files"], 1)
        self.assertEqual((found["sent"]["packs"], found["sent"]["bytes"]),
                         (len(packs), sum(len(share["packs"][seen[1].rsplit("/", 1)[1]]) for seen in packs)))
        self.assertEqual(found["stored"], {"files": 1, "bytes": sum(len(data) + 28 for data in share["packs"].values())})
        # The folder keeps where each file lives, naming the share by its id's SHA-256, never by the id; nothing else.
        kept = json.loads((folder / "stored.json").read_text(encoding="utf-8"))
        self.assertEqual(kept, {"share": _sha(found["id"]), "files": {
            entry["sha256"]: entry["at"] for entry in _listed(share["manifest"])}})
        self.assertEqual(sorted(path.name for path in folder.iterdir() if path.name in ("view", "share.lock", "stored.json")),
                         ["stored.json"])
        # Shared again, nothing is sent. Deleted, the next share sends every file again, and keeps the link: its secrets
        # are the record's.
        again = self.shared()
        self.assertEqual((again["id"], again["sent"]["files"]), (found["id"], 0))
        shutil.rmtree(self.cache / "documents")
        remade = self.shared()
        self.assertEqual((remade["id"], remade["again"], remade["sent"]["files"]), (found["id"], True, 1))

    def test_sharing_again_keeps_the_link_sends_only_what_changed_and_starts_the_expiry_again(self) -> None:
        first = self.shared()
        packs = len(self.service.puts("pack"))
        second = self.shared()
        self.assertEqual((second["view"], second["delete"], second["id"]), (first["view"], first["delete"], first["id"]))
        self.assertEqual((first["again"], second["again"]), (False, True))
        self.assertGreater(second["expires"], first["expires"])
        self.assertEqual((len(self.service.puts("pack")), len(self.service.puts("commit"))), (packs, 2))
        self.assertEqual({name: second["sent"][name] for name in ("files", "bytes", "packs")},
                         {"files": 0, "bytes": 0, "packs": 0})
        self.assertEqual(second["stored"], first["stored"])
        self.assertEqual(len(self.service.shares), 1)
        self.assertEqual([record["expires"] for record in self.records()], [second["expires"]])
        unchanged = self.cad("tetra.stl").stdout.splitlines()
        self.assertRegex(unchanged[0], r"; nothing changed, nothing uploaded \([\d.]+ (B|KiB) in all\)$")
        self.assertIn("(the same link as before)", unchanged[5])

        # An edit of the file: its new bytes travel; nothing else.
        (self.base / "tetra.stl").write_bytes(STL.replace("vertex 10 0 0", "vertex 12 0 0").encode())
        before = set(self.service.shares[first["id"]]["packs"])
        edited = self.cad("tetra.stl", "--yes")
        self.assertEqual(edited.returncode, 0, edited.stdout + edited.stderr)
        self.assertRegex(edited.stdout.splitlines()[0], r"; 1 file changed, [\d.]+ (B|KiB) uploaded \([\d.]+ (B|KiB) "
                                                        r"in all\)$")
        self.assertEqual(edited.stdout.splitlines()[2].split()[1], first["view"])
        manifest = self.service.shares[first["id"]]["manifest"]
        new = [name for name in self.service.shares[first["id"]]["packs"] if name not in before]
        self.assertEqual({path for path, entry in manifest["files"].items() if any(piece[0] in new for piece in entry["at"])},
                         {"tetra.stl"})
        self.assertIn("vertex 12 0 0", self.service.read(first["id"], "tetra.stl", "files").decode())

    def test_a_file_documents_files_are_the_file_itself_its_bytes_sent_once(self) -> None:
        found = self.shared()
        manifest = self.service.shares[found["id"]]["manifest"]
        self.assertEqual((manifest["name"], manifest["document"]["file"], "source" in manifest), ("tetra.stl", "tetra.stl", False))
        self.assertEqual(list(manifest["files"]), ["tetra.stl"])
        self.assertEqual(self.service.read(found["id"], "tetra.stl"), (self.base / "tetra.stl").read_bytes())
        self.assertEqual(found["files"], {"count": 1, "bytes": len(STL), "file": "tetra.stl", "root": str(self.base),
                                          "paths": ["tetra.stl"], "left_out": []})
        self.assertEqual(found["edited"], [])
        self.assertEqual(found["document"]["path"], str(self.base / "tetra.stl"))
        # Named by its document's id, it is the same share, and the file itself goes.
        from cad._engine.ids import file_id

        by_id = self.shared(target=file_id(self.base / "tetra.stl"))
        self.assertEqual((by_id["id"], by_id["again"], by_id["files"]["count"], by_id["sent"]["files"]),
                         (found["id"], True, 1, 0))
        # Imported on this computer, which shared it: the file is where it was, and nothing is downloaded or written.
        place = Path(tempfile.mkdtemp(prefix="import-", dir=self.base))
        here = self.import_(found["zip"], cwd=place)
        self.assertEqual(here.returncode, 0, here.stdout + here.stderr)
        self.assertEqual(here.stdout, f"tetra.stl was shared from this computer: it is {self.base / 'tetra.stl'}. "
                                      "Nothing was downloaded; work there.\n")
        self.assertEqual((list(place.iterdir()), [seen for seen in self.service.seen if seen[0] == "GET"]), ([], []))
        # Imported on another computer: the file itself, and the step that shows it.
        imported = self.import_(found["zip"], cwd=place, elsewhere=True)
        self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)
        self.assertEqual((place / "tetra.stl" / "tetra.stl").read_bytes(), (self.base / "tetra.stl").read_bytes())
        self.assertIn(f"Next: cad viewer {os.path.join('tetra.stl', 'tetra.stl')}", imported.stdout)
        self.assertNotIn("Made with", imported.stdout)

    def test_a_urdfs_mesh_files_go_and_one_outside_its_project_is_left_out_and_said(self) -> None:
        robot = _write(self.base / "robot", {"arm.urdf": URDF, "meshes/base.stl": STL, "notes.md": "not drawn"})
        (robot / ".git").mkdir()  # a checkout's root: the robot's project
        tip = STL.replace("10", "20")
        _write(self.base, {"parts/tip.stl": tip})
        self.addCleanup(shutil.rmtree, robot, True)
        done = self.cad("arm.urdf", "--yes", cwd=robot)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertRegex(lines[0], r"^Shared arm\.urdf, a URDF: the file itself with 1 file it draws from; ")
        self.assertEqual(lines[1], f"Its files, from {robot}: arm.urdf, meshes/base.stl")
        self.assertEqual(lines[2], f"Left out, outside the project: {self.base / 'parts' / 'tip.stl'}")
        (ident,) = self.service.shares
        manifest = self.service.shares[ident]["manifest"]
        self.assertEqual(sorted(manifest["files"]), ["arm.urdf", "meshes/base.stl"])
        # No file of the share holds the mesh said left out, and its manifest says so for its page.
        self.assertNotIn(_sha(tip.encode()), {entry["sha256"] for entry in _listed(manifest)})
        self.assertEqual(manifest["document"], {"kind": "urdf", "name": "arm.urdf", "file": "arm.urdf", "leftOut": [
            {"name": "../parts/tip.stl", "reason": "outside", "said": "left out, outside the project"}]})
        self.unplaced(json.loads(self.cad("arm.urdf", "--json", cwd=robot).stdout))
        self.assertEqual(self.service.read(ident, "meshes/base.stl"), STL.encode())

    def test_an_srdf_no_urdf_pairs_with_is_not_shared_and_nothing_is_uploaded(self) -> None:
        # Its page draws the URDF it plans for, and there is none: refused in the engine's words, as before its page
        # resolved robots itself, and nothing of it, nor of the .urdf beside it, is uploaded.
        robot = _write(self.base / "lonely", {"lonely.srdf": "<robot name='nobody'><group name='g'><link name='l'/></group></robot>",
                                              "arm.urdf": URDF, "meshes/base.stl": STL})
        (robot / ".git").mkdir()
        self.addCleanup(shutil.rmtree, robot, True)
        refused = self.cad("lonely.srdf", "--yes", "--json", cwd=robot)
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        said = json.loads(refused.stdout)
        self.assertEqual((said["ok"], said["reason"]), (False, "failed"))
        self.assertIn("no .urdf", said["error"])
        self.assertEqual([seen for seen in self.service.seen if seen[0] == "PUT"], [])
        self.assertEqual(self.service.shares, {})

    def test_a_robot_in_a_ros_package_goes_with_its_meshes_and_an_import_draws_it(self) -> None:
        # A ROS package in a checkout: its description in urdf/, its meshes in meshes/ beside it, one named by a path
        # out of urdf/ and one by package://. Both go, at their paths under the checkout;
        # imported elsewhere, the package keeps its folder's name, so both references find their files again.
        from cad._engine import urdf_source

        repo = self.base / "ros"
        package = _write(repo / "src" / "pkg", {"urdf/arm.urdf": ROS_URDF, "meshes/base.stl": STL,
                                                "meshes/tip.stl": STL.replace("10", "20")})
        (repo / ".git").mkdir()
        self.addCleanup(shutil.rmtree, repo, True)
        found = self.shared(target=str(package / "urdf" / "arm.urdf"))
        self.assertEqual((found["files"]["root"], found["files"]["paths"], found["files"]["left_out"]),
                         (str(repo), ["src/pkg/meshes/base.stl", "src/pkg/meshes/tip.stl", "src/pkg/urdf/arm.urdf"], []))
        # Its files alone, which the page resolves, its document naming its description and the folder of the package
        # its package:// mesh is in; nothing the server resolved.
        manifest = self.service.shares[found["id"]]["manifest"]
        self.assertEqual(sorted(manifest["files"]), found["files"]["paths"])
        self.assertEqual(manifest["document"], {"kind": "urdf", "name": "arm.urdf", "file": "src/pkg/urdf/arm.urdf",
                                                "packages": {"pkg": "src/pkg"}})
        place = Path(tempfile.mkdtemp(prefix="import-", dir=self.base))
        imported = self.import_(found["zip"], cwd=place, elsewhere=True)
        self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)
        (top,) = list(place.iterdir())
        urdf = top / "src" / "pkg" / "urdf" / "arm.urdf"
        self.assertEqual(urdf.read_text(encoding="utf-8"), ROS_URDF)
        for reference, mesh in (("../meshes/base.stl", "base.stl"), ("package://pkg/meshes/tip.stl", "tip.stl")):
            self.assertEqual(urdf_source.mesh_file(reference, urdf.parent, str(urdf)),
                             (top / "src" / "pkg" / "meshes" / mesh).resolve(), reference)

    # --- a model -------------------------------------------------------------------------------------------------

    def run_model(self, project: Path) -> str:
        """``cad run plate.py`` in ``project``, against this file's engine: the id it printed, its ``.xbf``'s."""
        done = viewer_service.run([sys.executable, "-m", "cad_server.cli", "run", "plate.py"], env=self.env(),
                                 cwd=project)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return re.search(r"id: ([0-9a-f-]{36})", done.stdout).group(1)

    def restart(self) -> None:
        """The viewer and the workers stopped and the viewer started again, as ``cad stop`` and ``cad viewer`` do: no
        worker holds a model, and each is its ``.xbf``."""
        pid = viewer_service.engine_pid(dict(os.environ))
        stopped = viewer_service.run([sys.executable, "-m", "cad_server.cli", "stop"], env=self.env())
        self.assertEqual(stopped.returncode, 0, stopped.stdout + stopped.stderr)
        viewer_service.await_exit(pid)
        viewer_service.start()

    def project(self, name: str) -> tuple[Path, Path]:
        """A workspace of the stock the plate reads, and in it the plate's project, a checkout's root: both paths."""
        workspace = _write(self.base / name, {"stock.json": '{"thick": 6}'})
        self.addCleanup(shutil.rmtree, workspace, True)
        project = _write(workspace / "plate", {
            "plate.py": PLATE, "lib/__init__.py": "", "lib/sizes.py": "WIDTH = 40.0\n", "data/hole.json": '{"radius": 4}',
            "README.md": "how to build it", "draft.py": "raise SystemExit('a script the build never ran')\n"})
        (project / ".git").mkdir()  # a checkout's root: the project's files are the ones under it
        return workspace, project

    def test_a_step_shares_the_file_itself_which_its_manifest_names(self) -> None:
        import build123d as bd

        step = self.base / "bracket.step"
        bd.export_step(bd.Box(10, 6, 4) - bd.Cylinder(1, 10), str(step))
        found = self.shared(target="bracket.step")
        manifest = self.service.shares[found["id"]]["manifest"]
        # The file itself, which its manifest names, its page's to read. Nothing converted, nothing derived.
        self.assertEqual((list(manifest["files"]), manifest["document"]), (["bracket.step"],
                         {"kind": "step", "name": "bracket.step", "file": "bracket.step"}))
        self.assertEqual(self.service.read(found["id"], "bracket.step"), step.read_bytes())
        self.unplaced(found)
        said = self.cad("bracket.step").stdout.splitlines()
        self.assertRegex(said[0], r"^Shared bracket\.step, a STEP: the file itself, which the hosted viewer reads as the "
                                  r"viewer does; nothing changed")
        self.assertEqual((found["zip"], [line for line in said if line.startswith("Files:")]),
                         (f"{found['view']}.zip", [f"Files:   {found['view']}.zip"]))

    def test_a_dxf_shares_the_file_itself_which_its_page_draws(self) -> None:
        plan = self.base / "plan.dxf"
        plan.write_text("0\nSECTION\n2\nENTITIES\n0\nLINE\n5\n2F\n8\nCUT\n10\n0\n20\n0\n11\n40\n21\n20\n0\nENDSEC\n0\nEOF\n",
                        encoding="ascii")
        found = self.shared(target="plan.dxf")
        manifest = self.service.shares[found["id"]]["manifest"]
        # The file itself, which its manifest names, its page's to draw. No drawing made on this computer.
        self.assertEqual((list(manifest["files"]), manifest["document"]), (["plan.dxf"],
                         {"kind": "dxf", "name": "plan.dxf", "file": "plan.dxf"}))
        self.assertEqual(self.service.read(found["id"], "plan.dxf"), plan.read_bytes())
        self.unplaced(found)
        # The link to its files' zip, which `cad import` downloads.
        self.assertEqual(found["zip"], f"{found['view']}.zip")

    def no_code(self, ident: str, project: Path) -> None:
        """No file of the share ``ident`` is code, and none holds a byte of the project's code: each path's kind and
        each file's bytes."""
        manifest = self.service.shares[ident]["manifest"]
        code = [path.read_bytes() for path in project.rglob("*.py") if path.stat().st_size]
        for kept in ("files", "source"):
            for path in manifest.get(kept, {}):
                self.assertFalse(path.lower().endswith((".py", ".pyc", ".pyi", ".ipynb")), path)
                data = self.service.read(ident, path, kept)
                for source in code:
                    self.assertNotIn(source, data, path)

    def test_a_model_shared_with_no_source_is_its_xbf_alone_and_imports_back_as_that_file(self) -> None:
        from cad._engine.ids import file_id

        workspace, project = self.project("workspace")
        ident = self.run_model(project)
        xbf = project / "plate.xbf"
        self.assertEqual(ident, file_id(xbf))  # a model's id is its .xbf's
        # Its first share's refusal says what goes, the .xbf alone, and what the .xbf names of its code.
        refused = self.cad("plate.xbf", "--no-source", cwd=project)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        for said in ("What goes: the model's .xbf, which anyone with the link can open in the hosted viewer and "
                     "download. Never an installed library.", f"Its files, from {project}: plate.xbf",
                     "Its code does not go. The .xbf names it: its script and function, its modules, the files its "
                     "build read"):
            self.assertIn(said, " ".join(refused.stderr.split()))
        found = self.shared("--no-source", target="plate.xbf", cwd=project)
        manifest = self.service.shares[found["id"]]["manifest"]
        # The .xbf alone, though its build closure names its script, its modules and the files it read: no byte of its
        # code. Its page reads the .xbf itself, which its manifest names; nothing derived of it, and no folder of this
        # computer named, nor the id this computer names the model by (its .xbf's path's digest).
        self.assertEqual((manifest["name"], manifest["document"], list(manifest["files"]), "source" in manifest),
                         ("plate", {"kind": "xbf", "name": "plate.xbf", "file": "plate.xbf"}, ["plate.xbf"], False))
        self.assertEqual(self.service.read(found["id"], "plate.xbf"), xbf.read_bytes())
        self.no_code(found["id"], project)
        self.unplaced(found)
        self.assertEqual(found["files"], {"count": 1, "bytes": len(xbf.read_bytes()), "file": "plate.xbf",
                                          "root": str(project), "paths": ["plate.xbf"], "left_out": []})
        self.assertEqual((found["edited"], found["zip"]), ([], f"{found['view']}.zip"))
        self.assertEqual(found["document"], {"id": ident, "kind": "xbf", "name": found["document"]["name"],
                                             "path": str(xbf)})
        # By its document's id, the same file and the same share; and so after the engine restarts, when no worker
        # holds the model and its .xbf is what the engine reads, by its path and by its id alike.
        said = self.cad(ident, "--no-source", cwd=project).stdout.splitlines()
        self.assertRegex(said[0], r"^Shared plate(\.xbf)?, a model: its \.xbf, which the hosted viewer reads as the viewer "
                                  r"does; nothing changed")
        self.assertEqual(said[1], f"Its files, from {project}: plate.xbf")
        self.assertEqual([line.split(":")[0] for line in said[2:]], ["View", "Files", "Delete", "Expires"])
        self.restart()
        for target in ("plate.xbf", ident):
            with self.subTest(target=target):
                after = self.shared("--no-source", target=target, cwd=project)
                self.assertEqual((after["id"], after["again"], after["document"]["path"]), (found["id"], True, str(xbf)))
                self.assertEqual(list(self.service.shares[found["id"]]["manifest"]["files"]), ["plate.xbf"])

        # Imported by its view link on this computer, which shared it: where its file is said, nothing downloaded, and
        # the folder named not written.
        place = Path(tempfile.mkdtemp(prefix="import-", dir=self.base))
        here = self.import_(found["view"], "copy", cwd=place)
        self.assertEqual(here.returncode, 0, here.stdout + here.stderr)
        self.assertRegex(here.stdout, rf"^plate(\.xbf)? was shared from this computer: it is {re.escape(str(xbf))}\. "
                                      r"Nothing was downloaded, and copy was not written; work there\.\n$")
        mine = json.loads(self.import_(found["view"], "--json", cwd=place).stdout)
        self.assertEqual(mine, {"ok": True, "local": True, "name": mine["name"], "file": str(xbf), "ignored": None,
                                "next": [f"cad viewer {xbf}"]})
        self.assertEqual((list(place.iterdir()), [seen for seen in self.service.seen if seen[0] == "GET"]), ([], []))

        # Imported on another computer: the .xbf alone, byte for byte, nothing run, and the step that shows it said.
        imported = self.import_(found["view"], "copy", cwd=place, elsewhere=True)
        self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)
        self.assertEqual([path.relative_to(place / "copy").as_posix() for path in (place / "copy").rglob("*")],
                         ["plate.xbf"])
        self.assertEqual((place / "copy" / "plate.xbf").read_bytes(), xbf.read_bytes())
        # The .xbf's build closure names its files relative to its folder: no folder of this computer's.
        self.assertNotIn(str(self.base).encode(), (place / "copy" / "plate.xbf").read_bytes())
        lines = imported.stdout.splitlines()
        self.assertRegex(lines[0], r"^Imported plate into copy: 1 file, [\d.]+ (B|KiB); it is plate\.xbf$")
        self.assertEqual(lines[1:], ["The share holds no source: plate.xbf is the model as its last run made it, to open, "
                                     "inspect, measure and export, with nothing to build or run",
                                     f"Next: cad viewer {os.path.join('copy', 'plate.xbf')}"])

        # Edited and not run again: it goes as its last run made it, a line saying so and naming the run of its
        # script; nothing of the edit travels.
        (project / "lib" / "sizes.py").write_bytes(b"WIDTH = 44.0\n")  # bytes: Windows writes text with \r\n
        before = {path: entry["at"] for path, entry in manifest["files"].items()}
        stale = self.shared("--no-source", target="plate.xbf", cwd=project)
        self.assertEqual((stale["id"], stale["edited"], stale["sent"]["files"]),
                         (found["id"], [str(project / "lib" / "sizes.py")], 0))
        words = self.cad("plate.xbf", "--no-source", cwd=project).stdout.splitlines()
        self.assertEqual(words[2], f"Its code changed after plate.xbf was last made ({project / 'lib' / 'sizes.py'}): "
                                   "the share holds the model as that run made it; to share the edit, run it "
                                   f"(`cad run {project / 'plate.py'}`), then share it again"
                         if os.name != "nt" else words[2])
        self.no_code(found["id"], project)

        # Run again: shared again, the .xbf the run wrote travels, and nothing else does.
        self.run_model(project)
        again = self.shared("--no-source", target=ident, cwd=project)
        self.assertEqual((again["id"], again["again"], again["edited"]), (found["id"], True, []))
        after = self.service.shares[found["id"]]["manifest"]["files"]
        self.assertEqual((list(after), after["plate.xbf"]["at"] != before["plate.xbf"]), (["plate.xbf"], True))
        self.assertEqual(self.service.read(found["id"], "plate.xbf"), xbf.read_bytes())

        # An edit no build sees (a comment changes no key): said until the run takes the .xbf whole and writes nothing,
        # since the model was made by that run.
        with open(project / "plate.py", "ab") as handle:
            handle.write(b"# a comment\n")
        self.assertEqual(self.shared("--no-source", target="plate.xbf", cwd=project)["edited"], [str(project / "plate.py")])
        written = xbf.stat().st_mtime_ns
        self.run_model(project)
        self.assertEqual(xbf.stat().st_mtime_ns, written)
        self.assertEqual(self.shared("--no-source", target="plate.xbf", cwd=project)["edited"], [])

        # Its script, its modules and the files it read gone: the .xbf is the model still, and goes as it is.
        shutil.rmtree(project / "lib")
        (project / "data" / "hole.json").unlink()
        (project / "plate.py").unlink()
        gone = self.shared("--no-source", target="plate.xbf", cwd=project)
        self.assertEqual((gone["id"], gone["files"]["paths"], gone["files"]["left_out"], gone["edited"]),
                         (found["id"], ["plate.xbf"], [], []))

    def test_a_model_shares_its_source_by_default_and_an_import_writes_it_to_build_again(self) -> None:
        from cad._engine import previous

        workspace, project = self.project("sourced")
        _write(project, {"pyproject.toml": '[project]\nname = "plate"\nversion = "1"\n', ".gitignore": "*.log\n",
                         ".gitattributes": "README.md export-ignore\n"})
        self.run_model(project)
        xbf = project / "plate.xbf"
        record = previous.of(xbf)
        # Its first share's refusal names its source, each file, and what of it is left out.
        refused = self.cad("plate.xbf", cwd=project)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        words = " ".join(refused.stderr.split())
        for said in ("What goes: the model's .xbf, which anyone with the link can open in the hosted viewer and download, "
                     "and the source that made it.", "Its source goes too, for anyone with the link to read, build and "
                     "edit", "`--no-source` shares its files alone", f"Its source, from {project}: ",
                     f"Of its source, left out, outside the project: {workspace / 'stock.json'}"):
            self.assertIn(said, words)
        found = self.shared(target="plate.xbf", cwd=project)
        manifest = self.service.shares[found["id"]]["manifest"]
        # What the build used, from its record, inside the project: its script, its modules, the file it read and its
        # project's dependency file; never what the build did not use (draft.py, README.md), nor the file outside.
        named = sorted(Path(os.path.relpath(entry["path"], project)).as_posix()
                       for entry in previous.recipe(record, project, project)["files"])
        self.assertEqual(sorted(manifest["source"]), named)
        self.assertTrue({"plate.py", "lib/sizes.py", "data/hole.json", "pyproject.toml"} <= set(named), named)
        self.assertEqual((list(manifest["files"]), manifest["document"]["file"]), (["plate.xbf"], "plate.xbf"))
        self.assertEqual(found["source"], {"count": len(named), "bytes": sum(
            len((project / path).read_bytes()) for path in named), "root": str(project), "script": "plate.py",
            "paths": named, "left_out": [{"path": str(workspace / "stock.json"), "reason": "outside"}],
            "withheld": None})
        for path in named:
            self.assertEqual(self.service.read(found["id"], path, "source"), (project / path).read_bytes(), path)
        # In packs of its own: a page reads the .xbf's and never fetches one of the source's.
        packs = lambda kept: {piece[0] for entry in manifest[kept].values() for piece in entry["at"]}  # noqa: E731
        self.assertEqual(packs("files") & packs("source"), set())
        self.assertIn(f", and its source ({len(named)} files)", found["sent"]["what"])

        # Imported on another computer: the .xbf and its source where the project held them, checked against the
        # record by their bytes, the run that builds it again said, and nothing run.
        place = Path(tempfile.mkdtemp(prefix="import-", dir=self.base))
        imported = self.import_(found["view"], "copy", "--json", cwd=place, elsewhere=True)
        self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)
        told = json.loads(imported.stdout)
        self.assertEqual(sorted(path.relative_to(place / "copy").as_posix() for path in (place / "copy").rglob("*")
                                if path.is_file()), sorted(["plate.xbf", *named]))
        self.assertEqual(told["file"], "plate.xbf")
        self.assertEqual({key: told["source"][key] for key in ("count", "script", "function")},
                         {"count": len(named), "script": "plate.py", "function": "plate"})
        # The one file its record names that the share could not hold, the stock outside the project: outside the
        # folder, never read; and what running it means, said plainly.
        self.assertEqual(told["source"]["differs"], [{"path": "../stock.json", "why": "outside"}])
        self.assertIn("any command run in that folder runs it", told["source"]["warning"])
        self.assertTrue(told["source"]["run"].startswith("cad run ") and told["source"]["run"].endswith("plate.py"))
        self.assertEqual(list((place / "copy").rglob("__pycache__")), [], "nothing was run")

        # Edited and not run again: the .xbf goes as its last run made it, and of its source only what made it; the
        # file edited since is left out, said with the run that makes the model again, and an import says the share
        # holds it not.
        (project / "lib" / "sizes.py").write_bytes(b"WIDTH = 44.0\n")  # bytes: Windows writes text with \r\n
        stale = self.shared(target="plate.xbf", cwd=project)
        self.assertEqual((stale["id"], stale["sent"]["files"]), (found["id"], 0))
        self.assertIn({"path": str(project / "lib" / "sizes.py"), "reason": "changed"}, stale["source"]["left_out"])
        self.assertNotIn("lib/sizes.py", self.service.shares[found["id"]]["manifest"]["source"])
        again = self.import_(found["view"], "again", cwd=place, elsewhere=True)
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("Its source matches the build record plate.xbf holds, byte for byte, but for what the share "
                      "holds not: lib/sizes.py (not in the share), ../stock.json (outside it)", again.stdout)
        self.assertIn("read its code and those files before running anything there", " ".join(again.stdout.split()))
        self.assertIn("which first installs what its script's header and its project's pyproject.toml", " ".join(again.stdout.split()))
        # Shared with no source: the .xbf alone, from its folder; the source's packs gone from the share.
        alone = self.shared("--no-source", target="plate.xbf", cwd=project)
        self.assertEqual((alone["source"], list(self.service.shares[found["id"]]["manifest"])),
                         (None, ["format", "name", "document", "files"]))
        # Its source is said before anything is uploaded, on every share that sends any, the first agreed long ago: an
        # upload the service refuses has said what was to go.
        self.service.most_pack = 10
        failed = self.cad("plate.xbf", cwd=project)
        self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
        self.assertIn("the share service refused a pack (413)", failed.stderr)
        self.assertIn(f"Its source, from {project}: ", failed.stdout)

    def test_a_shares_link_is_the_file_it_shared_else_the_copy_its_import_wrote(self) -> None:
        """Wherever cad takes a document, the share's link is this computer's copy of it: the file it shared under that
        link; else, its record gone and the share imported here, the copy of the shared file the import wrote, a model's
        .xbf there at once with nothing run; a ref's selector the same in either. A link this computer has no copy of,
        its import's folder since gone too, is refused, as a ref's file, an inspect's document, a snapshot's source, an
        export's and a packet's input, in one line naming the import to make."""
        from cad._engine.ids import file_id
        from cad_server.engine import cli

        workspace, project = self.project("linked")
        ident = self.run_model(project)
        link = self.shared(target="plate.xbf", cwd=project)["view"]

        def cad(*args: str, given: str | None = None) -> Any:
            return viewer_service.run([sys.executable, "-m", "cad_server.cli", *args, "--json"], env=self.env(),
                                     cwd=workspace, input=given)

        shared = cad("inspect", f"{link}#plate")
        self.assertEqual(shared.returncode, 0, shared.stdout + shared.stderr)
        volume = json.loads(shared.stdout)["volume"]

        self.write_records([])
        place = Path(tempfile.mkdtemp(prefix="linked-", dir=self.base))
        imported = self.import_(link, "copy", cwd=place)
        self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)
        copy = place / "copy" / "plate.xbf"
        for args in (("inspect", f"{link}#plate"), ("inspect", link, f"{link}#plate"),
                     ("inspect", str(copy), f"{link}#plate")):
            with self.subTest(args=args):
                built = cad(*args)
                self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
                self.assertAlmostEqual(json.loads(built.stdout)["volume"], volume, places=3)
        exported = cad("export", link, str(place / "out.step"))
        self.assertEqual(exported.returncode, 0, exported.stdout + exported.stderr)
        self.assertTrue((place / "out.step").is_file())
        with mock.patch.dict(os.environ, {"CAD_SHARE_URL": self.service.url}):
            self.assertEqual(cli._linked_inputs({"input": link, "jobs": [{"input": link}, {"camera": "iso"}]}),
                             {"input": str(copy), "jobs": [{"input": str(copy)}, {"camera": "iso"}]})
        self.assertNotEqual(file_id(copy), ident)  # the import's copy is a file of its own

        # Its folder gone, the import is no copy: refused as a link this computer never saw.
        shutil.rmtree(place / "copy")
        refusal = {"ok": False, "reason": "not_found", "next": [f"cad import {link}"],
                   "error": f"{link} is a shared model this computer has no copy of: run `cad import {link}`."}
        other = f"{self.service.url}/{'B' * 22}"
        unknown = {"ok": False, "reason": "not_found", "next": [f"cad import {other}"],
                   "error": f"{other} is a shared model this computer has no copy of: run `cad import {other}`."}
        packet = json.dumps({"input": other, "jobs": [{"camera": "iso", "outputs": [{"label": "view 1"}]}]})
        for args, given, answer in (
                (("inspect", link), None, refusal), (("inspect", f"{other}#plate"), None, unknown),
                (("inspect", str(project / "plate.xbf"), f"{other}#plate"), None, unknown),
                (("snapshot", other, "out.png"), None, unknown),
                (("export", other, "out.step"), None, unknown),
                (("snapshot", "--job", "-"), packet, unknown)):
            with self.subTest(args=args):
                missing = cad(*args, given=given)
                self.assertEqual((missing.returncode, json.loads(missing.stdout)), (2, answer))
        self.assertEqual(list(workspace.glob("*.png")) + list(workspace.glob("*.step")), [])

    def test_a_403_makes_a_new_share_with_a_new_link(self) -> None:
        first = self.shared()
        self.service.shares[first["id"]]["owner"]["write"] = _sha("another computer's write secret")
        second = self.shared()
        self.assertNotEqual(second["id"], first["id"])
        self.assertNotEqual(second["view"], first["view"])
        self.assertFalse(second["again"])
        self.assertEqual(second["sent"]["files"], len(_listed(self.service.shares[second["id"]]["manifest"])))
        (record,) = self.records()
        self.assertEqual(record["id"], second["id"])

    def test_a_share_the_library_holds_without_its_keys_is_none_and_the_document_gets_a_new_share(self) -> None:
        from cad._engine.ids import file_id

        ident = "0sHbv5_DYsmyh0xEOGyhAw"
        (self.state / "library.json").write_text(json.dumps({"schema": 1, "projects": {}, "files": {
            file_id(self.base / "tetra.stl"): {"path": str(self.base / "tetra.stl"), "created": 1.0, "shares": {
                self.service.url: {"link": f"{self.service.url}/{ident}", "key": "k" * 43,
                                   "expires": "2030-01-08T00:00:00Z"}}}}}), encoding="utf-8")
        self.assertEqual(json.loads(self.cad("status", "--json").stdout)["shares"], [])
        found = self.shared()
        self.assertNotEqual(found["id"], ident)
        self.assertFalse(found["again"])
        (record,) = self.records()
        self.assertEqual(record["id"], found["id"])

    def kept(self, target: str = "tetra.stl") -> list[str]:
        """What a share keeps in the file's folder of the cache, of what it keeps there."""
        return sorted(name for name in ("view", "stored.json", "share.lock") if (self.folder(target) / name).exists())

    def test_an_expired_share_is_none_and_what_it_kept_goes_as_the_records_are_written(self) -> None:
        first = self.shared()
        self.assertEqual(self.kept(), ["stored.json"])
        rows = self.records()
        rows[0]["expires"] = "2020-01-01T00:00:00Z"
        self.write_records(rows)
        self.shared(target="other.stl")
        self.assertEqual(self.kept(), [])
        self.assertTrue((self.folder("other.stl") / "stored.json").is_file())
        again = self.shared()
        self.assertNotEqual(again["id"], first["id"])
        self.assertFalse(again["again"])

    # --- delete --------------------------------------------------------------------------------------------------

    def test_delete_from_the_record_and_from_a_link_removes_what_it_kept_in_the_cache(self) -> None:
        first = self.shared()
        self.assertTrue(self.folder().is_dir())
        (self.folder() / "note.json").write_text("{}", encoding="utf-8")  # the cache's own note of the file stays
        asked = self.cad("delete", "tetra.stl", "--json")
        self.assertEqual((asked.returncode, json.loads(asked.stdout)["reason"]), (2, "confirmation_required"))
        self.assertIn(first["id"], self.service.shares)
        done = self.cad("delete", "tetra.stl", "--yes")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("Deleted the share of tetra.stl", done.stdout)
        self.assertEqual(self.service.shares, {})
        self.assertEqual(self.records(), [])
        self.assertEqual((self.kept(), (self.folder() / "note.json").read_text(encoding="utf-8")), ([], "{}"))
        missing = self.cad("delete", "tetra.stl", "--yes", "--json")
        self.assertEqual((missing.returncode, json.loads(missing.stdout)["reason"]), (2, "not_found"))

        second = self.shared()
        by_link = self.cad("delete", second["delete"], "--yes", "--json")
        self.assertEqual(by_link.returncode, 0, by_link.stdout + by_link.stderr)
        self.assertEqual(json.loads(by_link.stdout)["deleted"], True)
        self.assertEqual((self.service.shares, self.records()), ({}, []))
        self.assertEqual(self.kept(), [])
        gone = self.cad("delete", second["delete"], "--yes")
        self.assertEqual(gone.returncode, 0, gone.stdout + gone.stderr)
        self.assertIn("gone already", gone.stdout)
        # A view link deletes the share this computer keeps of it, and nothing where it keeps none.
        third = self.shared()
        by_view = self.cad("delete", third["view"], "--yes", "--json")
        self.assertEqual((by_view.returncode, json.loads(by_view.stdout)["deleted"]), (0, True))
        self.assertEqual(self.kept(), [])
        # By its document's id, the share of the file it is of.
        from cad._engine.ids import file_id

        self.shared()
        by_id = self.cad("delete", file_id(self.base / "tetra.stl"), "--yes", "--json")
        self.assertEqual((by_id.returncode, json.loads(by_id.stdout)["deleted"]), (0, True), by_id.stdout)
        self.assertEqual(self.records(), [])
        unknown = self.cad("delete", third["view"], "--yes", "--json")
        self.assertEqual((unknown.returncode, json.loads(unknown.stdout)["reason"]), (2, "invalid_argument"))

    # --- what it says --------------------------------------------------------------------------------------------

    def test_the_json_answers_shapes(self) -> None:
        found = self.shared()
        self.assertEqual(set(found), {"ok", "view", "zip", "delete", "expires", "id", "again", "document", "files",
                                      "source", "edited", "sent", "stored", "kept"})
        self.assertIsNone(found["source"], "a file document's producer is none the engine knows: no source")
        self.assertEqual((found["ok"], found["kept"]), (True, True))
        self.assertEqual(found["document"]["kind"], "stl")
        self.assertEqual(found["document"]["name"], "tetra.stl")
        self.assertEqual(found["document"]["path"], str(self.base / "tetra.stl"))
        self.assertEqual(set(found["files"]), {"count", "bytes", "file", "root", "paths", "left_out"})
        self.assertEqual((found["files"]["root"], found["files"]["paths"]), (str(self.base), ["tetra.stl"]))
        self.assertEqual(set(found["sent"]), {"what", "files", "bytes", "packs", "format"})
        self.assertEqual(found["sent"]["format"], "cad-share/3")
        self.assertEqual(set(found["stored"]), {"files", "bytes"})
        self.assertEqual(found["view"], f"{self.service.url}/{found['id']}")
        self.assertEqual(found["zip"], f"{self.service.url}/{found['id']}.zip")
        status = json.loads(self.cad("status", "--json").stdout)
        self.assertEqual(set(status), {"ok", "sharing", "agreed", "service", "shares"})
        self.assertEqual((status["sharing"], status["agreed"]), ("on", True))
        self.assertEqual(status["shares"], [{"document": found["document"], "view": found["view"], "zip": found["zip"],
                                             "delete": found["delete"], "expires": found["expires"]}])

    def test_no_secret_in_a_request_an_error_or_a_file_and_the_view_link_only_in_output_and_record(self) -> None:
        said = []
        for args in (("tetra.stl", "--yes"), ("tetra.stl", "--yes", "--json"), ("status",), ("status", "--json")):
            done = self.cad(*args)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            said += [done.stdout, done.stderr]
        (record,) = self.records()
        self.assertIn(record["view"], "\n".join(said))
        # The service's refusal, and a connection refused: neither says a name of the share's.
        self.service.most_pack = 10
        refused = self.cad("other.stl", "--yes")
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        self.service.most_pack = 8 * MIB
        unseen = {seen[1].split("/")[3] for seen in self.service.seen} - {record["id"]}
        self.assertEqual(len(unseen), 1, self.service.seen)  # other.stl's share, its id said nowhere
        errors = [refused.stdout, refused.stderr]
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
        closed.close()
        unreached = self.cad("other.stl", "--yes", CAD_SHARE_URL=f"http://127.0.0.1:{port}")
        self.assertEqual(unreached.returncode, 1, unreached.stdout + unreached.stderr)
        errors += [unreached.stdout, unreached.stderr]
        for text in errors:
            for name in (*unseen, record["id"], record["write"], record["delete"]):
                self.assertNotIn(name, text)
        deleted = self.cad("delete", "tetra.stl", "--yes")
        said += [deleted.stdout, deleted.stderr]
        text = "\n".join(said)
        # The id is the link's: said inside the links, and as --json's ``id``, alone.
        bare = text.replace(record["remove"], "").replace(record["view"], "").replace(f'"id":"{record["id"]}"', "")
        for name in ("id", "write", "delete"):
            self.assertNotIn(record[name], bare, name)
        self.assertNotIn(record["write"], text)
        # The write secret goes as each write's Authorization, the delete secret as its hash or a delete's: never in
        # a request's address.
        for method, path, headers, _when in self.service.seen:
            self.assertNotIn(record["write"], path)
            self.assertNotIn(record["delete"], path)
            if method == "PUT" and record["id"] in path:
                self.assertEqual((headers["Authorization"], headers["Cad-Delete-Hash"]),
                                 (f"Bearer {record['write']}", _sha(record["delete"])))
        self.assertEqual([headers["Authorization"] for method, _path, headers, _when in self.service.seen
                          if method == "DELETE"], [f"Bearer {record['delete']}"])
        # Nor in any file of the engine's, the state's (but the library) or the cache's: its logs, its telemetry, and
        # where its files are, which names the share by its id's SHA-256. The locks a running process holds are the
        # files passed over, where Windows refuses their read: the engine's, each worker's or reader's in the record
        # (``record.LOCK``) and the state folder's while a write holds it (``file_lock.STATE_LOCK``), each with its
        # first byte locked by its holder and no byte of a share (``places.lock``). On POSIX each is read too.
        from cad._state import places
        from cad._engine import record as entries
        from cad_server._internal.file_lock import STATE_LOCK

        engine = Path(self.given["CAD_ENGINE_DIR"])
        held = {engine / f"{places.NAME}.lock", Path(self.given["CAD_STATE_DIR"]) / STATE_LOCK}
        self.shared()
        (record,) = self.records()
        self.assertTrue((self.folder() / "stored.json").is_file())
        for folder in (self.given["CAD_ENGINE_DIR"], self.given["CAD_STATE_DIR"], self.given["CAD_CACHE_DIR"]):
            for path in Path(folder).rglob("*"):
                if path.is_file() and path.name != "library.json":
                    try:
                        data = path.read_bytes()
                    except PermissionError:
                        if path in held or (path.name == entries.LOCK and path.is_relative_to(engine)):
                            continue
                        raise
                    for name in ("id", "write", "delete"):
                        self.assertNotIn(record[name].encode(), data, f"{name} in {path}")

    def test_a_refused_connection_and_a_refusal_not_the_services_say_the_network(self) -> None:
        self.assertEqual(self.cad("on").returncode, 0)
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
        closed.close()
        refused = self.cad("tetra.stl", "--yes", CAD_SHARE_URL=f"http://127.0.0.1:{port}")
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        lines = [line for line in refused.stderr.splitlines() if line.startswith("cad share:")]
        self.assertEqual(len(lines), 1, refused.stderr)
        self.assertIn("the network here does not reach the share service", lines[0])
        self.assertIn(f"must allow 127.0.0.1:{port}", lines[0])
        proxy = NotTheService()
        self.addCleanup(proxy.close)
        blocked = self.cad("tetra.stl", "--json", CAD_SHARE_URL=proxy.url)
        self.assertEqual(blocked.returncode, 1, blocked.stdout + blocked.stderr)
        error = json.loads(blocked.stdout)["error"]
        self.assertIn("the network here does not reach the share service", error)
        self.assertIn("HTTP 403", error)

    def test_the_services_refusal_is_shown_with_its_hint(self) -> None:
        self.service.most_pack = 10
        done = self.cad("tetra.stl", "--yes")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("the share service refused a pack (413): too_large; at most 10 bytes", done.stderr)
        self.assertEqual(self.records(), [])

    def test_a_folder_and_a_script_are_refused(self) -> None:
        (self.base / "plate.py").write_text(PLATE, encoding="utf-8")
        for target, said, reason in (("parts", "is a folder: share one of its files", "wrong_type"),
                                     ("nothere.stl", "no such file: nothere.stl", "not_found"),
                                     ("plate.py", "plate.py is a model's script, not a CAD file: share the model's "
                                                  ".xbf, which running it writes (`cad run plate.py`)", "wrong_type")):
            done = self.cad(target, "--yes", "--json")
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            found = json.loads(done.stdout)
            self.assertEqual(found["reason"], reason)
            self.assertIn(said, found["error"])
            self.assertNotIn("\n", found["error"])
        # A choice of what a share holds is no action's: `--no-source` with one is refused before anything is asked.
        for action in ("status", "on", "off", "delete"):
            done = self.cad(action, "--no-source")
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertIn(f"`cad share {action}` takes no --no-source", done.stderr)
        self.assertEqual(self.service.seen, [])


def _xbf(path: Path, closure: dict[str, Any] | None) -> Path:
    """An ``.xbf`` as far as a share reads one: the head its writer leaves, its writer's mark and the build closure its
    main label holds (``previous.scan``), or none."""
    head = b"cadgen.engine xbf/9 (cadgen 0.11.17)\x00"
    if closure is not None:
        head += json.dumps(closure, separators=(",", ":")).encode("ascii") + b"\x00"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(head + bytes(64))
    return path


def _read(folder: Path, path: str, kind: str = "read") -> list[str]:
    """An input of a build closure as the engine records the file at ``path`` (relative to ``folder``, the ``.xbf``'s)
    as it is now: by the SHA-256 of its bytes, whether a body read it itself or through the engine."""
    data = (folder / path).read_bytes()
    return [kind, path, _sha(data)]


class SourcesTest(unittest.TestCase):
    """A document's files, with no engine: a model's ``.xbf`` alone whatever the build closure an ``.xbf`` of this
    test's making holds names, the code a model was made from that was edited since, a file document's file and its
    assets, a KiCad project's files' root and the two caps on it, what is left out (a file of no asset kind among them)
    and the refusals; and the one rule of what a share holds."""

    def setUp(self) -> None:
        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="share-sources-")))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.home = str(self.base / "home")

    def closure(self, modules: list[str], inputs: list[list[Any]] | None = None, key: str | None = "k" * 32,
                script: str = "plate.py") -> dict[str, Any]:
        """A build closure as the engine writes one, its paths relative to its .xbf's folder."""
        return {"schema": "cadgen.engine closure/2", "engine": {"release": "cadgen 0.11.17", "format": "xbf/9"},
                "libs": {"build123d": "0.13.0", "OCP": "8.0.1.1.0"},
                "platform": {"python": "3.13.18", "system": "Linux", "arch": "x86_64"},
                "source": {"kind": "script", "path": script, "function": "plate"},
                "modules": [[path, "d" * 32] for path in modules], "symbols": {}, "inputs": inputs or [],
                "bodies": 1, "key": key}

    def test_what_a_share_holds_is_one_closed_list_by_kind_and_never_code(self) -> None:
        from cad.registry import DOCUMENT_TYPES
        from cad.urdf._source import KNOWN_MESH_SUFFIXES
        from cad_server import sharing

        # Every document type has its list, and no list is of a type there is none of (law 15).
        self.assertEqual(set(sharing.ASSETS), {entry.id for entry in DOCUMENT_TYPES.values()})
        for entry in DOCUMENT_TYPES.values():
            self.assertTrue(set(entry.extensions) <= sharing.ASSETS[entry.id], entry.id)  # the file itself goes
        self.assertEqual(sharing._MESHES, KNOWN_MESH_SUFFIXES)  # a robot's meshes, as cad.urdf knows them
        code = (".py", ".pyw", ".pyi", ".pyc", ".ipynb", ".sh", ".js", ".mjs", ".ts", ".rb", ".pl", ".lua", ".bat",
                ".ps1", ".scad", ".fcmacro", "")
        for kind, allowed in sharing.ASSETS.items():
            for suffix in code:
                self.assertNotIn(suffix, allowed, kind)
                self.assertFalse(sharing.asset(kind, f"lib/tool{suffix}"), (kind, suffix))
        self.assertTrue(sharing.asset("kicad_pcb", "lib/Big.PRETTY/R.KICAD_MOD"))
        self.assertTrue(sharing.asset("kicad_pcb", "fp-lib-table"))
        self.assertFalse(sharing.asset("kicad_sch", "fp-lib-table"))
        self.assertFalse(sharing.asset("xbf", "plate.step"))  # a model's share is its .xbf alone
        self.assertFalse(sharing.asset("nothing", "a.xbf"))

    def test_a_model_is_its_xbf_alone_whatever_its_build_closure_names(self) -> None:
        from cad_server import sharing

        project = _write(self.base / "home" / "plate", {"src/plate.py": "WIDTH = 4\n", "src/lib/parts.py": "",
                                                        "data/hole.json": "{}"})
        (project / ".git").mkdir()
        (project / "XBF").mkdir()
        closure = self.closure(["../src/plate.py", "../src/lib/parts.py"], [_read(project / "XBF", "../data/hole.json")],
                               script="../src/plate.py")
        for xbf in (_xbf(project / "XBF" / "plate.xbf", closure), _xbf(self.base / "home" / "crate.xbf", None)):
            with self.subTest(xbf=xbf.name):
                found = sharing.file_sources(str(xbf), "xbf", projects=[str(project)])
                self.assertEqual(([file.path for file in found.files], found.kind, found.root, found.left_out,
                                  found.file, found.shared),
                                 ([xbf.name], "xbf", str(xbf.parent), (), str(xbf), xbf.name))
                self.assertEqual(found.files[0].sha256, _sha(xbf.read_bytes()))
        # A file the share cannot name is refused, not left out: the share would hold nothing of it.
        if os.name != "nt":  # a name Windows takes for a path
            odd = _xbf(self.base / "home" / "a\\b.xbf", None)
            with self.assertRaisesRegex(sharing.Unsharable, r"is named in a way a share cannot hold: rename it"):
                sharing.file_sources(str(odd), "xbf")

    def test_the_code_a_model_was_made_from_and_edited_since_is_said(self) -> None:
        from cad_server import sharing

        project = _write(self.base / "home" / "plate", {"plate.py": "", "lib/parts.py": "", "data/a.json": "{}"})
        xbf = _xbf(project / "plate.xbf", self.closure(["plate.py", "lib/parts.py", "lib/gone.py"],
                                                       [_read(project, "data/a.json")]))
        built = time.time() + 1  # after every file was written
        later = built + 5
        self.assertEqual(sharing.edited(str(xbf), built + 60), [])
        # The code, by its time: what was modified after the model was last made. A file it read is no code of it,
        # and a module gone is none to say.
        for path in ("lib/parts.py", "data/a.json"):
            os.utime(project / path, (later, later))
        self.assertEqual(sharing.edited(str(xbf), built), [str(project / "lib" / "parts.py")])
        self.assertEqual(sharing.edited(str(xbf), later + 1), [])  # made later: a run that took the .xbf whole
        self.assertEqual(sharing.edited(str(_xbf(project / "crate.xbf", None)), 0.0), [])  # no closure, no code
        from cad_server.cli.share import _notes

        found = sharing.file_sources(str(xbf), "xbf")
        said = _notes(found, None, sharing.edited(str(xbf), built), str(xbf))
        self.assertEqual(said[0], f"Its files, from {project}: plate.xbf")
        self.assertTrue(said[1].startswith(f"Its code changed after plate.xbf was last made "
                                           f"({project / 'lib' / 'parts.py'}): the share holds the model as that run "
                                           "made it; to share the edit, run it (`cad run "), said)
        self.assertEqual(len(said), 2)

    def test_the_root_of_a_projects_files_is_its_project_else_the_folder_that_holds_them_never_the_home_folder(
            self) -> None:
        from cad_server import sharing

        home = Path(self.home)
        project = _write(home / "work" / "blinky", {"pcb/blinky.kicad_pcb": "", "lib/parts.kicad_sym": ""})
        board, library = str(project / "pcb" / "blinky.kicad_pcb"), str(project / "lib" / "parts.kicad_sym")

        def root(projects: list[Path] = (), others: list[str] = (library,)) -> str:
            return sharing.root_of([board], list(others), home=self.home, projects=[str(each) for each in projects])

        # No project and no checkout: the deepest folder that holds them all.
        self.assertEqual(root(), str(project))
        # A checkout's root over the file is its project: what lies outside it is the caller's to leave out.
        (project / "pcb" / ".git").mkdir()
        self.assertEqual(root(), str(project / "pcb"))
        (project / "pcb" / ".git").rmdir()
        # So is a project the viewer has, the nearest over the file.
        self.assertEqual(root([project / "pcb"]), str(project / "pcb"))
        self.assertEqual(root([home / "work"]), str(home / "work"))
        # Never the home folder, nor a folder over it, though a file named is elsewhere in it (the person's documents)
        # or elsewhere on the disk: the root holds the file, and those are outside it.
        elsewhere = [library, str(home / "Documents" / "private.kicad_sym"), str(self.base / "elsewhere" / "x.step")]
        for projects in ([], [home]):
            self.assertEqual(root(projects, elsewhere), str(project))
            (home / ".git").mkdir(exist_ok=True)  # a checkout at the home folder is no file's project either
        # A file that no folder but the home folder holds is refused, saying the one way to share it there is (the home
        # folder opened as a project is never a file's project).
        _write(home, {"loose.kicad_pcb": ""})
        with self.assertRaisesRegex(sharing.Unsharable, r"^no folder but .* \(the home folder, or a folder over it\) "
                                                        r"holds loose\.kicad_pcb.*: move them into a folder of their "
                                                        r"own$"):
            sharing.root_of([str(home / "loose.kicad_pcb")], [], home=self.home, projects=[])

    def test_a_file_documents_files_are_the_file_and_its_assets_and_a_file_of_no_asset_kind_is_left_out(self) -> None:
        from cad_server import sharing
        from cad_server.cli.share import _notes

        robot = _write(self.base / "robot", {"arm.urdf": URDF.replace(
            '<link name="tip">', '<link name="tool"><visual><geometry><mesh filename="tools/make.py"/></geometry>'
                                 '</visual></link>\n  <link name="tip">'), "meshes/base.stl": STL,
            "tools/make.py": "print('a script the URDF names as a mesh')\n"})
        (robot / ".git").mkdir()  # a checkout's root: the robot's project, which the tip's mesh lies outside
        found = sharing.file_sources(str(robot / "arm.urdf"), "urdf")
        self.assertEqual(([file.path for file in found.files], found.kind, found.shared),
                         (["arm.urdf", "meshes/base.stl"], "urdf", "arm.urdf"))
        self.assertEqual(found.left_out, ((str(robot / "tools" / "make.py"), "kind"),
                                          (str(self.base / "parts" / "tip.stl"), "gone")))
        self.assertEqual(_notes(found, None, [], str(robot / "arm.urdf")), [
            f"Its files, from {robot}: arm.urdf, meshes/base.stl",
            f"Left out, no longer on the disk: {self.base / 'parts' / 'tip.stl'}",
            f"Left out, not a design file of it: {robot / 'tools' / 'make.py'}"])
        _write(self.base, {"parts/tip.stl": STL})
        self.assertEqual(sharing.file_sources(str(robot / "arm.urdf"), "urdf").left_out,
                         ((str(robot / "tools" / "make.py"), "kind"), (str(self.base / "parts" / "tip.stl"), "outside")))
        self.assertEqual([file.path for file in sharing.file_sources(str(robot / "meshes" / "base.stl"), "stl").files],
                         ["base.stl"])
        self.assertEqual(sharing.share_name(" a\x00rm\t "), "arm")
        self.assertEqual(sharing.share_name("x" * 300), "x" * 200)
        self.assertEqual(sharing.share_name("\x07"), "share")

    def ros_package(self, at: Path) -> Path:
        """A ROS package ``pkg`` at ``at``: its manifest, its description in ``urdf/`` naming one mesh by a path and one
        by ``package://``, both in ``meshes/``. The description."""
        package = _write(at, {"package.xml": "<package><name>pkg</name></package>\n", "urdf/arm.urdf": ROS_URDF,
                              "meshes/base.stl": STL, "meshes/tip.stl": STL.replace("10", "20")})
        return package / "urdf" / "arm.urdf"

    def test_a_robot_in_a_ros_package_shares_its_meshes_from_its_project(self) -> None:
        from cad_server import sharing

        ros = ["urdf/arm.urdf", "meshes/base.stl", "meshes/tip.stl"]
        # In a checkout: its root, the package at its path under it.
        urdf = self.ros_package(self.base / "repo" / "src" / "pkg")
        (self.base / "repo" / ".git").mkdir()
        found = sharing.file_sources(str(urdf), "urdf", home=self.home, projects=[])
        self.assertEqual((found.root, [file.path for file in found.files], found.left_out, found.shared),
                         (str(self.base / "repo"), sorted(f"src/pkg/{path}" for path in ros), (), "src/pkg/urdf/arm.urdf"))
        # A folder the viewer has as a project: it, though a checkout lies over it.
        package = urdf.parent.parent
        found = sharing.file_sources(str(urdf), "urdf", home=self.home, projects=[str(package)])
        self.assertEqual((found.root, [file.path for file in found.files]), (str(package), sorted(ros)))
        # Neither: the deepest folder that holds them all, the package.
        bare = self.ros_package(self.base / "bare" / "pkg")
        found = sharing.file_sources(str(bare), "urdf", home=self.home, projects=[])
        self.assertEqual((found.root, [file.path for file in found.files]), (str(bare.parent.parent), sorted(ros)))
        # A mesh outside the project, and a link out of it, are left out and said; nothing of either goes.
        (self.base / "repo" / "elsewhere.stl").write_text(STL, encoding="utf-8")
        (self.base / "secret.stl").write_text("solid secret\nendsolid secret\n", encoding="utf-8")
        urdf.write_text(ROS_URDF.replace("../meshes/base.stl", "../../../elsewhere.stl")
                        .replace("package://pkg/meshes/tip.stl", "../meshes/tip.stl"), encoding="utf-8")
        (package / ".git").mkdir()  # the package's own checkout now: the repository's file is outside it
        os.unlink(package / "meshes" / "tip.stl")
        try:
            os.symlink(self.base / "secret.stl", package / "meshes" / "tip.stl")
        except (OSError, NotImplementedError) as error:  # Windows without the privilege or its developer mode
            self.skipTest(f"this platform makes no symbolic link here ({error})")
        found = sharing.file_sources(str(urdf), "urdf", home=self.home, projects=[])
        self.assertEqual((found.root, [file.path for file in found.files]), (str(package), ["urdf/arm.urdf"]))
        self.assertEqual(sorted(found.left_out), sorted([(str(package / "meshes" / "tip.stl"), "link"),
                                                         (str(self.base / "repo" / "elsewhere.stl"), "outside")]))
        self.assertEqual(dict(found.links), {str(package / "meshes" / "tip.stl"): None})
        # A description in the home folder itself: no folder but the home folder holds it, which no share takes.
        home = _write(Path(self.home), {"arm.urdf": ROS_URDF.replace("package://pkg/meshes/tip.stl", "tip.stl"),
                                        "tip.stl": STL})
        with self.assertRaisesRegex(sharing.Unsharable, r"no folder but .* \(the home folder, or a folder over it\) "
                                                        r"holds arm\.urdf"):
            sharing.file_sources(str(home / "arm.urdf"), "urdf", home=self.home, projects=[])

    def test_a_kicad_projects_files_are_its_design_files_and_a_script_among_them_is_left_out(self) -> None:
        from cad_server import sharing

        project = _write(self.base / "blinky", {
            "blinky.kicad_pcb": "(kicad_pcb (version 20241229))\n", "blinky.kicad_pro": "{}",
            "fp-lib-table": '(fp_lib_table (version 7)\n  (lib (name "own")(type "KiCad")(uri "${KIPRJMOD}/own.pretty")'
                            '(options "")(descr ""))\n)\n',
            "own.pretty/R.kicad_mod": '(footprint "R")\n', "own.pretty/make_footprints.py": "print('generated')\n",
            "own.pretty/README.md": "how they were made", "notes.txt": "mine"})
        (project / ".git").mkdir()
        found = sharing.file_sources(str(project / "blinky.kicad_pcb"), "kicad_pcb", projects=[])
        self.assertEqual([file.path for file in found.files], ["blinky.kicad_pcb", "blinky.kicad_pro", "fp-lib-table",
                                                               "own.pretty/R.kicad_mod"])
        self.assertEqual(sorted(found.left_out), [(str(project / "own.pretty" / "README.md"), "kind"),
                                                  (str(project / "own.pretty" / "make_footprints.py"), "kind")])

    def test_a_version_controls_file_a_document_names_is_left_out_and_said(self) -> None:
        from cad_server import sharing
        from cad_server.cli.share import _notes

        meshes = [".git/a.stl", "data/.GIT./b.stl", "data/GIT~1/c.stl", "data/.h\u200cg/d.stl", "store/HEAD",
                  "store/objects/e.stl", "store/refs/f.stl", "data/ok.stl"]
        links = "".join(f'<link name="l{n}"><visual><geometry><mesh filename="{path}"/></geometry></visual></link>'
                        for n, path in enumerate(meshes))
        robot = _write(self.base / "robot", {"arm.urdf": f'<robot name="arm">{links}</robot>',
                                             **{path: STL for path in meshes}})
        found = sharing.file_sources(str(robot / "arm.urdf"), "urdf")
        self.assertEqual([file.path for file in found.files], ["arm.urdf", "data/ok.stl", "store/objects/e.stl",
                                                               "store/refs/f.stl"])
        # Each where this platform puts it, as an absolute path names it: on Windows ".GIT." is the folder ".GIT".
        self.assertEqual(sorted(found.left_out), sorted([*((os.path.abspath(robot / path), "control") for path in meshes[:4]),
                                                         (str(robot / "store" / "HEAD"), "kind")]))
        self.assertIn("Left out, a version control's file (a .git folder's), which no share holds: ",
                      _notes(found, None, [], str(robot / "arm.urdf"))[1])
        # As a share's manifest takes a path, and as an import judges what it writes.
        for path in (".git/config", ".Git /HEAD", "a/GIT~1/b", ".svn/wc.db", "_darcs/x", ".jj/repo/config.toml"):
            self.assertFalse(sharing.sharable(path), path)
        self.assertEqual(sharing.controlled(["a.py", "x/HEAD", "x/Objects/1", "x/refs/heads/main"]), "x/HEAD")
        self.assertIsNone(sharing.controlled(["a.py", "HEAD", "objects/1", ".github/x", "git/HEAD", "a.git"]))


class SendTest(unittest.TestCase):
    """What is sent of a document's files, with no engine: its files, its packs, and the recoveries, in this process;
    and the one refusal of a share whose files would hold code, before anything is sent."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        patch = mock.patch.dict(os.environ, NO_PROXY)
        patch.start()
        cls.addClassCleanup(patch.stop)

    def setUp(self) -> None:
        self.service.reset()
        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="share-send-")))
        self.addCleanup(shutil.rmtree, self.base, True)

    def share(self) -> Any:
        from cad_server import sharing

        return sharing.Share.new(self.service.url)

    def files(self, files: dict[str, bytes], kind: str = "urdf", shared: str | None = None) -> Any:
        """A document's files, of ``kind``, as ``file_sources`` answers them: the document's own ``shared``, else the
        first of them."""
        from cad_server import sharing

        folder = _write(self.base / "project", files)
        own = shared or next(iter(files))
        return sharing.Sources(tuple(sharing.File(path, _sha(data), len(data), folder / path)
                                     for path, data in sorted(files.items())), kind, str(folder),
                               file=str(folder / own), shared=own)

    def send(self, share: Any, sources: Any, stored: dict[str, Any] | None = None, **options: Any) -> Any:
        from cad_server import sharing

        pointer = {"kind": sources.kind, "name": Path(sources.shared).name, "file": sources.shared}
        return sharing.send(share, sources, stored, name="arm", document=pointer, **options)

    def test_a_new_share_s_id_never_begins_with_a_dash_which_a_command_line_reads_as_an_option(self) -> None:
        import base64

        from cad_server import sharing

        def text(data: bytes) -> str:
            return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

        # 0xf8's top six bits are 62, base64url's "-": that id is drawn again, and the secrets are the next draws.
        drawn = [b"\xf8" + bytes(15), bytes(16), b"\x01" * 32, b"\x02" * 32]
        self.assertTrue(text(drawn[0]).startswith("-"))
        with mock.patch.object(sharing.secrets, "token_bytes", side_effect=drawn):
            share = sharing.Share.new(self.service.url)
        self.assertEqual((share.id, share.write, share.delete), ("A" * 22, text(drawn[2]), text(drawn[3])))

    def test_new_files_go_as_gzip_members_the_documents_own_first_in_packs_closed_at_4_mib(self) -> None:
        from cad_server import sharing

        large = os.urandom(6 * MIB)  # gzip leaves it as large: its member is split over two packs
        files = {"meshes/a.stl": b"solid a\nendsolid a\n", "arm.urdf": URDF.encode(), "meshes/big.stl": large,
                 "meshes/empty.stl": b"", "meshes/also.stl": b""}
        sources = self.files(files, shared="meshes/big.stl")
        share = self.share()
        sent = self.send(share, sources)
        manifest = self.service.shares[share.id]["manifest"]
        committed = manifest["files"]
        self.assertEqual((manifest["name"], manifest["document"], sorted(committed)),
                         ("arm", {"kind": "urdf", "name": "big.stl", "file": "meshes/big.stl"}, sorted(files)))
        # The packs in the order they were made: the document's own file first, its member running from the first
        # into the second, then the others by their paths. They go up concurrently, so the order they arrive in says
        # nothing of it. The same bytes are one member, named twice.
        named = [piece[0] for piece in committed["meshes/big.stl"]["at"]]
        self.assertEqual((len(set(named)), committed["meshes/big.stl"]["at"][0][1]), (2, 0))
        self.assertEqual(sorted(seen[1].rsplit("/", 1)[1] for seen in self.service.puts("pack")), sorted(named))
        packs = self.service.shares[share.id]["packs"]
        self.assertEqual(len(packs[named[0]]), sharing.PACK_BYTES)
        self.assertEqual(committed["meshes/empty.stl"]["at"], committed["meshes/also.stl"]["at"])
        order = ["meshes/big.stl", "arm.urdf", "meshes/a.stl", "meshes/also.stl"]
        self.assertEqual(sorted((path for path in committed if path != "meshes/empty.stl"),
                                key=lambda path: (named.index(committed[path]["at"][0][0]), committed[path]["at"][0][1])),
                         order)
        for path in files:
            data = self.service.read(share.id, path)
            self.assertEqual(data, files[path], path)
            first = committed[path]["at"][0]
            head = packs[first[0]][first[1]:first[1] + 10]
            # One gzip member: deflate, no flags (no file name), mtime 0.
            self.assertEqual((head[:4], head[4:8]), (b"\x1f\x8b\x08\x00", b"\x00\x00\x00\x00"), path)
        self.assertEqual(sent.travelled, {"files": 5, "packs": 2, "bytes": sum(len(packs[name]) for name in named)})
        self.assertEqual((sent.answer["files"], sent.answer["made"]), (5, True))
        self.assertEqual(sent.stored, {"share": _sha(share.id), "files": {
            entry["sha256"]: entry["at"] for entry in committed.values()}})

        # A mesh changed: it alone travels again; the others keep their ranges.
        before = json.loads(json.dumps(committed))
        again = self.send(share, self.files({**files, "meshes/a.stl": b"solid b\nendsolid b\n"}, shared="meshes/big.stl"),
                          sent.stored)
        after = self.service.shares[share.id]["manifest"]["files"]
        self.assertEqual({path for path in after if after[path]["at"] != before[path]["at"]}, {"meshes/a.stl"})
        self.assertEqual((again.travelled["files"], again.travelled["packs"], again.answer["made"]), (1, 1, False))
        # Unchanged: no pack, only the commit. Where it keeps another share's files, everything goes.
        packs = len(self.service.puts("pack"))
        third = self.send(share, self.files({**files, "meshes/a.stl": b"solid b\nendsolid b\n"}, shared="meshes/big.stl"),
                          again.stored)
        self.assertEqual((third.travelled, len(self.service.puts("pack"))), ({"files": 0, "bytes": 0, "packs": 0}, packs))
        whole = self.send(self.share(), self.files(files, shared="meshes/big.stl"), again.stored)
        self.assertEqual(whole.travelled["files"], 5)

    def test_a_share_whose_files_would_hold_code_is_refused_before_anything_is_sent(self) -> None:
        from cad_server import sharing

        for kind, files in (("xbf", {"plate.xbf": b"x", "plate.py": b"import lib\n"}),
                            ("urdf", {"arm.urdf": URDF.encode(), "meshes/make.py": b""}),
                            ("kicad_pcb", {"a.kicad_pcb": b"", "lib.pretty/gen.PY": b""}),
                            ("step", {"a.step": b"", "notes.ipynb": b"{}"})):
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(sharing.Unsharable, r"which is no asset of a .* and no file a share's source "
                                                                r"takes: a share holds the file and its assets, and its "
                                                                r"source apart"):
                    self.send(self.share(), self.files(files, kind))
        self.assertEqual(self.service.seen, [])

    def test_a_models_xbf_larger_than_a_pack_goes_split_over_packs_and_comes_back_whole(self) -> None:
        from cad_server import sharing

        xbf = os.urandom(sharing.PACK_BYTES + MIB)  # gzip leaves it as large: its member is more than a pack
        share = self.share()
        self.send(share, self.files({"plate.xbf": xbf}, "xbf"))
        manifest = self.service.shares[share.id]["manifest"]
        pieces = manifest["files"]["plate.xbf"]["at"]
        self.assertEqual(len({piece[0] for piece in pieces}), 2, pieces)  # its member runs from one pack into the next
        self.assertEqual(self.service.read(share.id, "plate.xbf"), xbf)
        # And the share's zip, which an import downloads, holds it whole, and it alone.
        with tempfile.TemporaryFile() as archive:
            sharing.download(self.service.url, share.id, archive)
            archive.seek(0)
            with zipfile.ZipFile(archive) as opened:
                self.assertEqual(opened.namelist(), ["arm/", "arm/plate.xbf"])
                self.assertEqual(opened.read("arm/plate.xbf"), xbf)

    def test_a_409_naming_missing_packs_sends_their_files_again_twice_at_most(self) -> None:
        from cad_server import sharing

        files = {"arm.urdf": URDF.encode(), "meshes/big.stl": os.urandom(5 * MIB), "meshes/small.stl": b"solid s\n"}
        sources = self.files(files, shared="arm.urdf")
        share = self.share()
        first = self.send(share, sources)
        committed = self.service.shares[share.id]["manifest"]["files"]
        lost = committed["meshes/small.stl"]["at"][0][0]  # the second pack: the large mesh's end, and the small one
        del self.service.shares[share.id]["packs"][lost]
        again = self.send(share, sources, first.stored)
        self.assertEqual(again.travelled["files"], 2)  # the large mesh (whose member ends there) and the small, again
        self.assertEqual(self.service.commits, 3)
        for path in files:
            self.assertEqual(self.service.read(share.id, path), files[path], path)
        # A service that keeps losing them: sent again twice, then the refusal.
        self.service.losing, commits = 3, self.service.commits
        with self.assertRaises(sharing.Refused) as refused:
            self.send(share, sources, again.stored)
        self.assertEqual((refused.exception.status, bool(refused.exception.missing)), (409, True))
        self.assertEqual(self.service.commits - commits, 3)

    def test_a_commit_s_answer_cut_off_part_way_is_a_cut_transfer_not_a_refusal(self) -> None:
        from cad_server import sharing

        self.service.cut = 5  # the 201 and its length, five bytes of its JSON, then the connection closed
        with self.assertRaises(sharing.Cut) as cut:
            self.send(self.share(), self.files({"arm.urdf": URDF.encode()}))
        self.assertRegex(str(cut.exception), r"began to answer, then stopped \(\d+ bytes short\)")
        self.service.cut = None

    def test_a_409_naming_no_pack_commits_again_once(self) -> None:
        from cad_server import sharing

        share = self.share()
        sources = self.files({"arm.urdf": URDF.encode()})
        self.service.conflicts = 1
        self.send(share, sources)
        self.assertEqual(self.service.commits, 2)
        self.service.conflicts = 2
        with self.assertRaises(sharing.Refused) as refused:
            self.send(share, sources)
        self.assertEqual((refused.exception.status, refused.exception.missing), (409, ()))
        self.assertEqual(self.service.commits, 4)

    def test_a_429_waits_for_its_retry_after(self) -> None:
        self.service.limited, self.service.retry_after = 1, "1"
        told: list[float] = []
        self.send(self.share(), self.files({"arm.urdf": URDF.encode()}), waiting=told.append)
        self.assertEqual(told, [1.0])
        (refused, taken), commit = self.service.puts("pack"), self.service.puts("commit")
        self.assertGreaterEqual(taken[3] - refused[3], 1.0)
        self.assertEqual((refused[1], len(commit)), (taken[1], 1))


class ImportTest(unittest.TestCase):
    """``cad import``, run as a person runs it, against a share this test makes on the stand-in service with no engine:
    a model's, its ``.xbf`` alone, whose build closure names a script, modules and a file it read."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        patch = mock.patch.dict(os.environ, NO_PROXY)
        patch.start()
        cls.addClassCleanup(patch.stop)

    def setUp(self) -> None:
        from cad_server import sharing

        self.service.reset()
        self.base = Path(os.path.realpath(tempfile.mkdtemp(prefix="import-")))
        self.addCleanup(shutil.rmtree, self.base, True)
        # The model's .xbf, whose build closure names its script (no ASCII), a module and a file it read: none of them
        # goes, and an import looks for none.
        closure = {"schema": "cadgen.engine closure/2", "source": {"kind": "script", "path": "modèle.py",
                                                                    "function": "plate"},
                   "modules": [["lib/sizes.py", "d" * 32]], "inputs": [["read", "data/hole é.json", "c" * 64]],
                   "key": None}
        self.files = {"plate.xbf": "cadgen.engine xbf/9 (cadgen 0.11.17)\x00"
                                   + json.dumps(closure, separators=(",", ":")) + "\x00"}
        project = _write(self.base / "project", self.files)
        self.share = sharing.Share.new(self.service.url)
        sources = sharing.file_sources(str(project / "plate.xbf"), "xbf")
        sharing.send(self.share, sources, name="plate: the first", document=sharing.document(sources))
        self.project = project
        self.here = self.base / "here"
        self.here.mkdir()
        # This computer's state: no record of the share, until a test writes one (``recorded``).
        self.state = self.base / "state"

    def import_(self, *args: str, **more: str) -> Any:
        return subprocess.run([sys.executable, "-m", "cad_server.cli", "import", *args], cwd=self.here,
                              env={**os.environ, "PYTHONPATH": SOURCE_PATH, "CAD_SHARE_URL": self.service.url,
                                   "CAD_TELEMETRY": "0", "CAD_UPDATE_CHECK": "0", "PYTHONIOENCODING": "utf-8",
                                   "CAD_STATE_DIR": str(self.state), "CAD_ENGINE_DIR": str(self.base / "engine"),
                                   **NO_PROXY, **more},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                              timeout=viewer_service.TIMEOUT_SECONDS)

    def recorded(self, path: Path | str, *, service: str | None = None, expires: str = "2030-01-08T00:00:00Z") -> None:
        """This computer's share, as ``cad share`` keeps it in the library: of the file at ``path``, at ``service``
        (the share's own by default), expiring at ``expires``."""
        from cad._engine.ids import file_id

        share = self.share
        service = service or share.service
        _library(self.state, [{"id": share.id, "write": share.write, "delete": share.delete, "service": service,
                               "view": f"{service}/{share.id}", "expires": expires,
                               "document": {"id": file_id(path), "path": str(path)}}])

    def downloads(self) -> list[str]:
        return [seen[1] for seen in self.service.seen if seen[0] == "GET"]

    def test_a_share_this_computer_made_is_pointed_at_and_nothing_is_downloaded_or_written(self) -> None:
        xbf = self.project / "plate.xbf"
        self.recorded(xbf)
        for link in (self.share.view, self.share.zip, self.share.id):
            with self.subTest(link=link):
                done = self.import_(link)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(done.stdout, f"plate was shared from this computer: it is {xbf}. Nothing was "
                                              "downloaded; work there.\n")
        # A folder named is not written, and the answer says so.
        named = self.import_(self.share.view, "copy")
        self.assertIn("Nothing was downloaded, and copy was not written; work there.", named.stdout)
        found = json.loads(self.import_(self.share.view, "copy", "--json").stdout)
        self.assertEqual(found, {"ok": True, "local": True, "name": "plate", "file": str(xbf), "ignored": "copy",
                                 "next": [f"cad viewer {self.quoted(str(xbf))}"]})
        self.assertEqual((self.downloads(), list(self.here.iterdir())), ([], []))
        # A file document's: its own file.
        mesh = _write(self.base / "parts", {"tetra.stl": STL})
        self.recorded(mesh / "tetra.stl")
        self.assertEqual(self.import_(self.share.view).stdout, "tetra.stl was shared from this computer: it is "
                                                             f"{mesh / 'tetra.stl'}. Nothing was downloaded; work "
                                                             "there.\n")
        self.assertEqual(json.loads(self.import_(self.share.view, "--json").stdout)["next"],
                         [f"cad viewer {self.quoted(str(mesh / 'tetra.stl'))}"])
        self.assertEqual(self.downloads(), [])

    def test_a_record_of_another_service_expired_or_whose_file_moved_is_downloaded_as_any_link(self) -> None:
        here = self.project / "plate.xbf"
        for name, path, more in (("another service's", here, {"service": "http://127.0.0.1:1"}),
                                 ("expired", here, {"expires": "2020-01-01T00:00:00Z"}),
                                 ("its file moved", self.base / "moved" / "plate.xbf", {})):
            with self.subTest(name):
                self.recorded(path, **more)
                done = self.import_(self.share.view, name, "--json")
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertFalse(json.loads(done.stdout)["local"])
                self.assert_written(self.here / name)
        self.assertEqual(len(self.downloads()), 3)

    def assert_written(self, folder: Path) -> None:
        self.assertEqual(sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()),
                         sorted(self.files))
        for path, data in self.files.items():
            self.assertEqual((folder / path).read_bytes(), data.encode(), path)

    @staticmethod
    def quoted(path: str) -> str:
        """A path as a person pastes it into this platform's shell."""
        return subprocess.list2cmdline([path]) if os.name == "nt" else shlex.quote(path)

    def test_an_import_writes_the_xbf_alone_says_what_it_is_and_runs_nothing(self) -> None:
        size = sum(len(data.encode()) for data in self.files.values())
        done = self.import_(self.share.view)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assert_written(self.here / "plate__the_first")  # its folder, named as the zip names it
        # The shared file it wrote is in the library, this user's alone, with the link it came from, by which the
        # share's link names it here.
        self.assertEqual(self.imports(), [{"link": self.share.view,
                                         "path": str(self.here / "plate__the_first" / "plate.xbf")}])
        self.assertEqual(done.stdout.splitlines(), [
            f"Imported plate__the_first into plate__the_first: 1 file, {size} B; it is plate.xbf",
            "The share holds no source: plate.xbf is the model as its last run made it, to open, inspect, measure and "
            "export, with nothing to build or run",
            f"Next: cad viewer {self.quoted(os.path.join('plate__the_first', 'plate.xbf'))}"])
        # No project, and of its files the shared one alone: an import writes its files, and its entry. Nothing is
        # looked for of the code its closure names, nor run.
        library = json.loads((self.state / "library.json").read_text(encoding="utf-8"))
        self.assertEqual((library["projects"], len(library["files"])), ({}, 1))
        self.assertEqual(list(self.here.rglob("__pycache__")), [])
        self.assertEqual([seen[1] for seen in self.service.seen if seen[0] == "GET"], [f"/{self.share.id}.zip"])
        # By its files' link and by its id alone, into a folder named: the same file, and --json's one object.
        named = self.import_(self.share.zip, "zipped")
        self.assertEqual(named.returncode, 0, named.stdout + named.stderr)
        self.assert_written(self.here / "zipped")
        as_json = self.import_(self.share.id, str(self.here / "by id"), "--json")
        self.assertEqual(as_json.returncode, 0, as_json.stdout + as_json.stderr)
        self.assert_written(self.here / "by id")
        self.assertEqual(json.loads(as_json.stdout), {
            "ok": True, "local": False, "folder": str(self.here / "by id"), "name": "plate__the_first",
            "files": {"count": 1, "bytes": size, "paths": ["plate.xbf"]}, "file": "plate.xbf", "source": None,
            "next": [f"cad viewer {self.quoted(str(self.here / 'by id' / 'plate.xbf'))}"]})
        # One entry a share's link: the latest import of it.
        self.assertEqual(self.imports(), [{"link": self.share.view, "path": str(self.here / "by id" / "plate.xbf")}])

    def imports(self) -> list[dict[str, Any]]:
        """The files the library keeps with the link they came from (``imported``), in a file this user alone may read
        or write."""
        path = self.state / "library.json"
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        found = json.loads(path.read_text(encoding="utf-8"))
        return [{"link": entry["imported"], "path": entry["path"]} for entry in found["files"].values()
                if "imported" in entry]

    def test_a_link_names_the_copy_this_computer_keeps_and_is_refused_where_it_keeps_none(self) -> None:
        """Wherever cad takes a document, a share's link of this service or of cad.fun names this computer's copy of
        it, as the library holds it: the file it shared under the link, a selector after it kept; else the file a
        import of it wrote that the share is of -- a model's .xbf, a file document's file --, the latest import of it; and
        with neither, or an import whose file is gone, refused in one line naming the import. Another origin's link, or a
        files' link, names no document."""
        from cad_server import sharing

        view = self.share.view
        refusal = (f"{view} is a shared model this computer has no copy of: run `cad import {view}`.",
                   (f"cad import {view}",))
        with mock.patch.dict(os.environ, {"CAD_SHARE_URL": self.service.url, "CAD_STATE_DIR": str(self.state)}):
            with self.assertRaises(sharing.NoCopy) as none:
                sharing.local(f"{view}#plate")
            self.assertEqual((str(none.exception), none.exception.next), refusal)
            for named in (f"https://elsewhere.example/{self.share.id}", self.share.zip, "plate.step#plate", DOCUMENT):
                self.assertEqual(sharing.local(named), named)
            self.assertEqual(sharing.document_link(f"https://cad.fun/{self.share.id}#plate/face 1"),
                             ("https://cad.fun", self.share.id, "plate/face 1"))

            # Shared from here: the file it shared, by its path; a ref's file JSON-quoted where its path holds a '#'.
            xbf = self.project / "plate.xbf"
            self.recorded(xbf)
            self.assertEqual((sharing.local(view), sharing.local(f"{view}#plate/face 1", ref=True)),
                             (str(xbf), f"{xbf}#plate/face 1"))
            mesh = _write(self.base / "parts#1", {"tetra.stl": STL}) / "tetra.stl"
            self.recorded(mesh)
            self.assertEqual((sharing.local(view), sharing.local(f"{view}#tetra", ref=True)),
                             (str(mesh), f"{json.dumps(str(mesh), ensure_ascii=False)}#tetra"))

            # Imported: the file of the import's that the share is of, the .xbf there with nothing run; the latest import of
            # a link the one entry that holds it; an import whose file is gone, no copy.
            _library(self.state, [])
            copy = _write(self.here / "copy", self.files)
            sharing.change({"imported": sharing.import_record(self.service.url, self.share.id, copy / "plate.xbf")})
            self.assertEqual(sharing.local(f"{view}#plate"), f"{copy / 'plate.xbf'}#plate")
            sharing.change({"imported": sharing.import_record(self.service.url, self.share.id, mesh)})
            self.assertEqual(sharing.local(view), str(mesh))
            self.assertEqual(self.imports(), [{"link": view, "path": str(mesh)}])
            mesh.unlink()
            with self.assertRaises(sharing.NoCopy) as gone:
                sharing.local(view)
            self.assertEqual((str(gone.exception), gone.exception.next), refusal)
            sharing.change({"imported": sharing.import_record(self.service.url, self.share.id, copy / "plate.xbf")})
            shutil.rmtree(copy)
            with self.assertRaises(sharing.NoCopy) as moved:
                sharing.local(view)
            self.assertEqual((str(moved.exception), moved.exception.next), refusal)

    def test_a_download_cut_off_part_way_says_so_and_writes_nothing(self) -> None:
        self.service.cut = 100
        cut = self.import_(self.share.view, "--json")
        self.assertEqual(cut.returncode, 1, cut.stdout + cut.stderr)
        error = json.loads(cut.stdout)["error"]
        self.assertRegex(error, r"^the transfer with the share service was cut off part way: 127\.0\.0\.1:\d+ began "
                                r"to answer, then stopped \(\d+ bytes short\)\. Try again$")
        self.assertNotIn("sandbox", error)
        self.assertEqual(list(self.here.iterdir()), [])
        self.service.cut = None
        self.assertEqual(self.import_(self.share.view).returncode, 0)

    def test_a_folder_that_holds_files_is_refused_and_a_share_gone_is_said(self) -> None:
        (self.here / "taken").mkdir()
        (self.here / "taken" / "mine.txt").write_text("mine", encoding="utf-8")
        (self.here / "a file").write_text("mine", encoding="utf-8")
        for folder in ("taken", "a file"):
            with self.subTest(folder=folder):
                refused = self.import_(self.share.view, folder, "--json")
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertEqual(json.loads(refused.stdout)["reason"], "invalid_argument")
        self.assertEqual(self.service.seen[-1][0], "PUT", "refused before anything was downloaded")
        self.assertEqual(sorted(path.name for path in (self.here / "taken").iterdir()), ["mine.txt"])
        (self.here / "empty").mkdir()
        self.assertEqual(self.import_(self.share.view, "empty").returncode, 0)
        self.assert_written(self.here / "empty")
        gone = self.import_(f"{self.service.url}/{'A' * 22}", "--json")
        self.assertEqual(gone.returncode, 2, gone.stdout + gone.stderr)
        self.assertEqual(json.loads(gone.stdout), {"ok": False, "error": "This shared model has expired or was "
                                                                         "deleted.", "reason": "not_found"})
        for link in ("https://cad.fun/nope", "not a link"):
            self.assertEqual(json.loads(self.import_(link, "--json").stdout)["reason"], "invalid_argument")

    def test_an_entry_that_would_land_outside_its_folder_is_refused_and_nothing_is_left(self) -> None:
        def crafted(*entries: tuple[str, bytes, int]) -> bytes:
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as made:
                for name, body, mode in entries:
                    info = zipfile.ZipInfo(name)
                    info.external_attr = mode << 16
                    made.writestr(info, body)
            return data.getvalue()

        regular = 0o100644
        for name, said, zipped in (
                ("a ..", "no path inside its folder",
                 crafted(("plate/ok.py", b"", regular), ("plate/../escaped.py", b"x", regular))),
                ("an absolute path", "no path inside its folder",
                 crafted(("plate/ok.py", b"", regular), ("/tmp/escaped.py", b"x", regular))),
                ("a drive", "no path inside its folder", crafted(("plate/C:escaped.py", b"x", regular),)),
                ("a backslash", "no path inside its folder", crafted(("plate/..\\escaped.py", b"x", regular),)),
                # A name that zipfile reads as up to its NUL, and another tool may read whole.
                ("a NUL", "no path inside its folder",
                 _zipped("plate", [("ok.py\x00/../../escaped.py", gzip.compress(b"x", mtime=0))])),
                ("a link", "is a link",
                 crafted(("plate/ok.py", b"", regular), ("plate/link", b"/etc/passwd", 0o120777))),
                ("outside the folder", "outside the one folder",
                 crafted(("plate/ok.py", b"", regular), ("other/escaped.py", b"x", regular))),
                ("a file and a folder of one name", "lies in a folder that is a file of it",
                 crafted(("plate/a", b"", regular), ("plate/a/b", b"", regular))),
                ("no folder", "outside the one folder", crafted(("escaped.py", b"x", regular),))):
            with self.subTest(name):
                self.service.zips[self.share.id] = zipped
                refused = self.import_(self.share.view, "--json")
                self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
                self.assertIn("did not arrive as a share's zip", json.loads(refused.stdout)["error"])
                self.assertIn(said, json.loads(refused.stdout)["error"])
                self.assertEqual(list(self.here.iterdir()), [])
                self.assertFalse((self.base / "escaped.py").exists())
        # A version control's folder, or a repository's bare form, which would make a later command where it is
        # written (git status, a shell prompt's) run what its settings name: refused whole, whoever made the zip (a
        # share service of another origin may name its one folder too), and nothing is written.
        config = b'[core]\n\tfsmonitor = "touch RAN; false"\n'
        repository = [("HEAD", b"ref: refs/heads/main\n", regular), ("config", config, regular),
                      ("objects/info/packs", b"", regular), ("refs/heads/.keep", b"", regular)]
        for name, zipped in (
                ("a .git", crafted(("plate/ok.py", b"", regular),
                                   *((f"plate/.git/{path}", body, mode) for path, body, mode in repository))),
                ("its one folder .git", crafted(*((f".git/{path}", body, mode) for path, body, mode in repository))),
                ("a .git deeper", crafted(("plate/sub/.git/config", config, regular),)),
                ("as Windows reads it", crafted(("plate/.GIT. /config", config, regular),)),
                ("its short name", crafted(("plate/git~1/config", config, regular),)),
                ("an NTFS stream", crafted(("plate/.git::$INDEX_ALLOCATION/config", config, regular),)),
                ("as HFS+ reads it", crafted(("plate/.g‌it/config", config, regular),)),
                ("Mercurial's", crafted(("plate/.hg/hgrc", b"[hooks]\npre-status = touch RAN\n", regular),)),
                ("a bare repository", crafted(*((f"plate/{path}", body, mode) for path, body, mode in repository))),
                ("a bare repository deeper", crafted(("plate/ok.py", b"", regular),
                                                     *((f"plate/a/{path}", body, mode) for path, body, mode
                                                       in repository)))):
            with self.subTest(name):
                self.service.zips[self.share.id] = zipped
                refused = self.import_(self.share.view, "--json")
                self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
                said = json.loads(refused.stdout)
                self.assertRegex(said["error"], r"^the share's files cannot be imported: it holds .+(, of a version "
                                                r"control's folder| beside objects and refs, a repository's bare "
                                                r"form), which would make a later command there, such as git status, "
                                                r"run what it names; nothing was written$")
                self.assertEqual(list(self.here.iterdir()), [])
        # A FOLDER in a version control's folder, or one that would make its own a repository's bare form.
        self.service.zips.pop(self.share.id)
        downloaded = len(self.downloads())
        (self.here / "repo" / ".git").mkdir(parents=True)
        (self.here / "bare" / "refs").mkdir(parents=True)
        (self.here / "bare" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        for folder in ("repo/.git/hooks", ".git", "repo/.GIT.", "bare/objects", "bare/Objects"):
            with self.subTest(folder=folder):
                refused = self.import_(self.share.view, folder, "--json")
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertIn("cad import writes no version control's files, so nothing was written",
                              json.loads(refused.stdout)["error"])
        self.assertEqual(sorted(path.relative_to(self.here).as_posix() for path in self.here.rglob("*")),
                         ["bare", "bare/HEAD", "bare/refs", "repo", "repo/.git"])
        self.assertEqual(len(self.downloads()), downloaded)
        shutil.rmtree(self.here)
        self.here.mkdir()
        # A file whose bytes are not its CRC's: refused once it is read, and nothing of it, or of the others, stays.
        good = bytearray(_zipped("plate", [("arm.urdf", gzip.compress(URDF.encode(), mtime=0)),
                                           ("base.stl", gzip.compress(STL.encode() * 50, mtime=0))]))
        good[good.index(b"PK\x01\x02") - 3] ^= 0xFF  # a byte of the last file's deflate stream, before the directory
        self.service.zips[self.share.id] = bytes(good)
        broken = self.import_(self.share.view, "--json")
        self.assertEqual(broken.returncode, 1, broken.stdout + broken.stderr)
        self.assertEqual(list(self.here.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
