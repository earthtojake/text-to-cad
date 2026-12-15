"""The two services of the one API, each called in process the same way: a computer's viewer service
(``cad._viewer.http_app.CadApp``, ``Local``) and the hosted service (``cad_fun.app.HostedApp``, ``Hosted``), behind one
``call(method, path, query=, body=, headers=, guard=)`` that answers an ``Answer`` (its status, its headers and its
bytes). ``test_conformance`` asks both the same things and holds their answers to each other.

What a case needs of a service beside its routes is here too, each done the way that service does it: a document of
some bytes (``document``: a file on the computer, read by its path; a commit of the account's), the bytes an answer
leads to (``bytes_of``: the answer's own, or those its link reads), what makes a document's pieces standing still or
refusing it (``making_slowly``, ``refused_by_its_reader``), a failure of the service's own (``settings_failing``),
and, of the hosted service alone, who asks (``who``).
"""

from __future__ import annotations

import base64
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlparse

from tests.python.hosted.aws_tasks import TaskService
from tests.python.support.router import router
from tests.python.support.tmp_root import temporary_directory

from cad._viewer import making
from cad._viewer.response import VERSION_HEADER, Captured, Request, Response
from cad._viewer.url_norm import request_pathname, request_query

GUARD = "x-cad-viewer"
CHANGING = ("POST", "PUT", "PATCH", "DELETE")
#: An id of a document's shape that names none, on either service.
NO_DOCUMENT = "00000000-0000-4000-8000-00000000ffff"


@dataclass(frozen=True)
class Answer:
    """One answer: its ``status``, its ``headers`` (names lower-case) and its ``body``."""

    status: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        assert self.headers.get("content-type", "").startswith("application/json"), (self.status, self.headers)
        return json.loads(self.body)


@dataclass(frozen=True)
class Found:
    """The bytes an answer leads a page to: ``data``, the ``version`` the answer says they are, their
    ``content_type`` and the name they are to be saved by, where one is said (``saved_as``: a
    ``content-disposition``)."""

    data: bytes
    version: str | None
    content_type: str | None
    saved_as: str | None


@dataclass(frozen=True)
class Document:
    """A document a case made on a service: its ``id``, its own file's ``name`` and ``version``, and its ``read``."""

    id: str
    name: str
    version: str
    read: dict[str, Any]


def _sent(method: str, headers: dict[str, str] | None, guard: bool | None) -> dict[str, str]:
    """The headers of a request: ``headers``, with the guard header a page sends with every change (``guard`` None), or
    as ``guard`` says."""
    sent = {name.lower(): value for name, value in (headers or {}).items()}
    if guard if guard is not None else method in CHANGING:
        sent.setdefault(GUARD, "1")
    return sent


def _target(path: str, query: Iterable[tuple[str, str]] | dict[str, str] | None) -> str:
    pairs = list(query.items()) if isinstance(query, dict) else list(query or ())
    return f"{path}?{urlencode(pairs)}" if pairs else path


class Local:
    """A computer's viewer service: its router over an engine's server of this process's own (``support.router``),
    its state, cache and record folders the test's. One person's: every request is theirs."""

    name = "local"

    def __init__(self, test) -> None:
        folder = temporary_directory(prefix="conformance-")
        test.addCleanup(folder.cleanup)
        self.folder = Path(os.path.realpath(folder.name))
        environment = mock.patch.dict(os.environ, {
            "CAD_RUNTIME_DIR": str(self.folder / "engine"), "CAD_STATE_DIR": str(self.folder / "state"),
            "CAD_CACHE_DIR": str(self.folder / "cache"), "XDG_RUNTIME_DIR": str(self.folder / "run"),
            "CAD_UPDATE_CHECK": "0"})
        environment.start()
        test.addCleanup(environment.stop)
        (self.folder / "files").mkdir()
        self.app = router(start=str(self.folder / "files"))

    def call(self, method: str, path: str, *, query: Any = None, body: bytes | None = None,
             headers: dict[str, str] | None = None, guard: bool | None = None) -> Answer:
        target = _target(path, query)
        sent = _sent(method, headers, guard)
        if body is not None:
            sent["content-length"] = str(len(body))
        request = Request(raw_method=method, path=request_pathname(target), query=request_query(target), headers=sent,
                          read_body=lambda: body or b"")
        captured = Captured()
        self.app.handle(request, Response(captured, head_only=request.is_head))
        return Answer(captured.status, dict(captured.headers), captured.wfile.getvalue())

    def document(self, name: str, data: bytes) -> Document:
        """A file of ``data`` named ``name`` on this computer, read by its path: the document it is."""
        path = self.folder / "files" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        answered = self.call("GET", "/api/documents", query={"path": str(path)})
        assert answered.status == 200, answered
        return _document(answered.json())

    def bytes_of(self, answered: Answer) -> Found:
        """The bytes ``answered`` leads a page to: the answer's own."""
        assert answered.status == 200, answered
        return Found(answered.body, answered.headers.get(VERSION_HEADER), answered.headers.get("content-type"),
                     answered.headers.get("content-disposition"))

    def making_slowly(self, test) -> None:
        """What makes a document's pieces here (its reader) answers nothing until the test ends."""
        release = threading.Event()
        test.addCleanup(release.set)

        def asking(_path, _request, _told):
            release.wait(30)
            return None

        self.app.pieces.maker = making.Maker(asking)

    def refused_by_its_reader(self, document: Document, *, error: str, hint: str) -> None:
        """What makes a document's pieces here refuses every file, as a reader refuses one it cannot read."""
        assert hint == "fix the file, or build its model again", hint  # what a reader's refusal is said with
        self.app.pieces.maker = making.Maker(lambda _path, _request, _told: ({"failed": error, "code": "refused"}, b""))

    def settings_failing(self, error: Exception):
        """While it is entered, the settings' read fails with ``error``: a mistake of the service's own."""
        return mock.patch.object(self.app, "settings", side_effect=error)


class Hosted:
    """The hosted service, with its tasks (``aws_tasks.TaskService``): its function called as its URL calls it. An
    account's: a request is its owner's (``who`` "owner", the default: a personal token with both scopes), another
    account's ("other"), a credential's that only reads ("reader"), or no one's (None)."""

    name = "hosted"

    def __init__(self, test) -> None:
        self.service = TaskService()
        self.owner = self.service.account("owner")
        self.other = self.service.account("other")
        self.tokens: dict[str | None, str | None] = {
            None: None, "owner": self.service.token(self.owner), "other": self.service.token(self.other),
            "reader": self.service.token(self.owner, ["cad:read"])}

    def call(self, method: str, path: str, *, query: Any = None, body: bytes | None = None,
             headers: dict[str, str] | None = None, guard: bool | None = None, who: str | None = "owner") -> Answer:
        pairs = list(query.items()) if isinstance(query, dict) else list(query or ())
        answered = self.service.call(method, path, token=self.tokens[who], query=pairs,
                                     headers=_sent(method, headers, guard), body=body)
        data = answered.get("body") or ""
        raw = base64.b64decode(data) if answered.get("isBase64Encoded") else data.encode("utf-8")
        return Answer(answered["statusCode"], dict(answered["headers"]), raw)

    def document(self, name: str, data: bytes, *, shared: bool = False) -> Document:
        """A document of the owner's, committed as a push commits it: its own file ``name``, of ``data``."""
        sha = self.service.store.put_blob(self.owner, data)
        commit = {"name": name, "kind": name.rsplit(".", 1)[1], "files": [{"name": name.rsplit("/", 1)[-1], "sha256": sha}]}
        answered = self.call("POST", "/api/documents", body=json.dumps(commit).encode())
        assert answered.status in (200, 201), answered
        found = _document(answered.json())
        if shared:
            shared_as = self.call("POST", f"/api/documents/{found.id}/share", body=b'{"shared": true}')
            assert shared_as.status == 200, shared_as
        return found

    def bytes_of(self, answered: Answer) -> Found:
        """The bytes ``answered`` leads a page to: those its link reads, as the link has them answered."""
        assert answered.status == 307, answered
        link = answered.headers["location"]
        data, content_type = self.service.s3.fetch(link)
        saved = parse_qs(urlparse(link).query).get("response-content-disposition", [None])[0]
        return Found(data, answered.headers.get(VERSION_HEADER), content_type, saved)

    def making_slowly(self, test) -> None:
        """What makes a document's pieces here (the ``read`` function) runs nothing: no making a commit or a read
        starts is run until a test runs it."""

    def refused_by_its_reader(self, document: Document, *, error: str, hint: str) -> None:
        """Each making the document's commit started ended as the ``read`` function ends one whose file it cannot
        read."""
        for _function, account, sent in self.service.making:
            if sent["request"]["arguments"]["version"] == document.version:
                self.service.left(account, sent["task"], "failed",
                                  error={"reason": "unreadable", "json": {"error": error, "hint": hint}})

    def settings_failing(self, error: Exception):
        """While it is entered, the settings' read fails with ``error``: a mistake of the service's own."""
        return mock.patch.object(self.service.app.preferences, "read", side_effect=error)

    def suspend(self, reason: str = "Breaks the rules") -> None:
        """The owner's account suspended by an operator."""
        self.service.moderation.suspend("t-accounts", self.owner, reason, "operator@cad.example")


def _document(read: dict[str, Any]) -> Document:
    own = read["files"][0]
    return Document(read["id"], own["name"], own["version"], read)
