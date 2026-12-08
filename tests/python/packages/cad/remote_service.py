"""The hosted service itself as a test's remote: its own code (``apps/hosted/aws/service``), in this process, on the
stand-ins for its clients (``tests.python.hosted.aws_service``, ``aws_fakes``), behind two small HTTP servers on this
computer -- its API's, each request handed to the function as the HTTP API hands it one, and one standing in for the
store its signed links name, at another origin (another port), as the real one is. So ``cad push``, ``cad clone``,
``cad list --remote``, ``cad delete LINK`` and ``cad login`` are held to what the service answers, not to a copy of
it.

Both servers keep every request they saw, with its headers (``seen``, ``stored``): a test reads there that the
account's bearer never reached the store. ``fault`` makes the next matching request answer as a test says, once: a
429, a 409 the service would give only in a race, a link whose time ran out. ``listed`` answers for a document no
commit of the service's makes (a kind it does not keep), as whoever answers for a remote may: what a clone judges for
itself. The standard library and cad alone.
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import uuid
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from tests.python.hosted import aws_service

FORM = "application/x-www-form-urlencoded"
#: A fault's answer: its status, its headers and its body.
Answer = tuple[int, dict[str, str], bytes]


def refusal(status: int, error: str, hint: str = "", headers: dict[str, str] | None = None, **more: Any) -> Answer:
    """A refusal as the service words one."""
    body = json.dumps({"error": error, **({"hint": hint} if hint else {}), **more}).encode()
    return status, {"content-type": "application/json; charset=utf-8", **(headers or {})}, body


def _xml(code: str, message: str) -> bytes:
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<Error><Code>{code}</Code><Message>{message}</Message></Error>'.encode()


class _Http:
    """One HTTP server on 127.0.0.1, each request given to ``answer(method, target, headers, body)``."""

    def __init__(self, answer: Callable[[str, str, dict[str, str], bytes], Answer]) -> None:
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:
                pass

            def _any(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                status, headers, data = answer(self.command, self.path,
                                               {name.lower(): value for name, value in self.headers.items()}, body)
                self.send_response(status)
                for name, value in headers.items():
                    if name.lower() not in ("content-length", "connection", "date", "server"):
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
                self.close_connection = True

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _any  # noqa: N815

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self) -> None:
        self.http.shutdown()
        self.http.server_close()


class Remote:
    """The service (``service``: ``aws_service.Service``, its origin this remote's ``url``) and the store its links
    name (``store_url``), each behind a server of this computer's."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        #: The API's requests, in order: ``(method, path with its query, headers)``.
        self.seen: list[tuple[str, str, dict[str, str]]] = []
        #: The store's: ``(method, path, headers)``.
        self.stored: list[tuple[str, str, dict[str, str]]] = []
        #: The API's requests again, each with the body it was sent: ``(method, path, body)``.
        self.sent: list[tuple[str, str, bytes]] = []
        self._faults: list[tuple[str, str, str, Answer]] = []
        self._listed: dict[str, dict[str, Any]] = {}
        self._api = _Http(self._answer)
        self._store = _Http(self._stored)
        self.url, self.store_url = self._api.url, self._store.url
        self.service = aws_service.Service(origin=self.url)
        signed = self.service.s3.generate_presigned_url

        def presigned(operation: str, **given: Any) -> str:
            # The stand-in's link, at this computer's store: its bucket the first folder of its path.
            parts = urlsplit(signed(operation, **given))
            return f"{self.store_url}/{parts.hostname.split('.')[0]}{parts.path}?{parts.query}"

        self.service.s3.generate_presigned_url = presigned  # type: ignore[method-assign]

    def close(self) -> None:
        self._api.close()
        self._store.close()

    # -- what a test sets up ---------------------------------------------------------------------------------------

    def account(self, name: str = "ada") -> tuple[str, str]:
        """An account, and a personal token of it (``CAD_TOKEN``'s)."""
        account = self.service.account(name)
        return account, self.service.token(account)

    def allow(self, user_code: str, account: str, decision: str = "allow") -> None:
        """The person of ``account`` answers the device page for ``user_code``, in a browser signed in to it."""
        answered = self.service.call("POST", "/device", cookies=[self.service.session(account)],
                                     headers={"content-type": FORM, "origin": aws_service.ORIGIN},
                                     body=urlencode({"code": user_code, "decision": decision}).encode())
        assert answered["statusCode"] == 200, answered

    def listed(self, files: list[tuple[str, bytes]], source: list[tuple[str, bytes]] = ()) -> str:
        """A document the service keeps none of, answered for as its remote would answer anyone with its link: its
        read lists ``files`` (its own first) and ``source``, each by its path, and its file route redirects to the
        store, which holds their bytes. Its link."""
        ident = str(uuid.uuid4())
        entry = lambda path, data: {"name": path, "size": len(data),  # noqa: E731
                                    "version": hashlib.sha256(data).hexdigest()}
        with self.lock:
            self._listed[ident] = {
                "read": {"id": ident, "kind": files[0][0].rsplit(".", 1)[-1], "name": files[0][0].rsplit("/", 1)[-1],
                         "version": "1", "files": [entry(*each) for each in files],
                         "source": [entry(*each) for each in source]},
                "bytes": dict([*files, *source])}
        return f"{self.url}/p/{ident}"

    def clear(self) -> None:
        """Nothing seen yet, and no fault waiting."""
        with self.lock:
            self.seen.clear()
            self.stored.clear()
            self.sent.clear()
            self._faults.clear()

    def fault(self, where: str, method: str, path: str, answer: Answer) -> None:
        """The next ``method`` request of ``where`` (``api`` or ``store``) whose path starts with ``path`` answers
        ``answer``, once, and reaches nothing."""
        with self.lock:
            self._faults.append((where, method, path, answer))

    def _fault(self, where: str, method: str, path: str) -> Answer | None:
        with self.lock:
            for at, (place, verb, start, answer) in enumerate(self._faults):
                if place == where and verb == method and path.startswith(start):
                    del self._faults[at]
                    return answer
        return None

    # -- what a test reads -----------------------------------------------------------------------------------------

    def paths(self, where: str = "api") -> list[tuple[str, str]]:
        with self.lock:
            return [(method, path.split("?")[0]) for method, path, _headers in
                    (self.seen if where == "api" else self.stored)]

    def documents(self, account: str) -> list[dict[str, Any]]:
        """The account's documents, as its home lists them."""
        token = self.service.token(account)
        return aws_service.payload(self.service.call("GET", "/api/home", token=token, query={"place": "recents"}))["rows"]

    def read(self, ident: str, token: str | None = None) -> dict[str, Any]:
        """A document's read, as ``token`` (or anyone) reads it; ``{"status": ...}`` where it is refused."""
        answered = self.service.call("GET", f"/api/documents/{ident}", token=token)
        return aws_service.payload(answered) if answered["statusCode"] == 200 else {"status": answered["statusCode"]}

    def blob(self, sha256: str) -> bytes | None:
        """The bytes the store holds of that SHA-256, in any account."""
        return next((held["Body"] for (_bucket, key), held in self.service.s3.objects.items()
                     if key.endswith(sha256)), None)

    # -- the two servers -------------------------------------------------------------------------------------------

    def _answer(self, method: str, target: str, headers: dict[str, str], body: bytes) -> Answer:
        with self.lock:
            self.seen.append((method, target, headers))
            self.sent.append((method, target.split("?")[0], body))
        found = self._fault("api", method, target)
        if found is not None:
            return found
        parts = urlsplit(target)
        ident = parts.path.removeprefix("/api/documents/").split("/")[0]
        if method == "GET" and ident in self._listed:
            if parts.path.endswith("/file"):
                name = (parse_qs(parts.query).get("name") or [""])[0]
                return 307, {"location": f"{self.store_url}/listed/{ident}/{quote(name)}"}, b""
            return 200, {"content-type": "application/json"}, json.dumps(self._listed[ident]["read"]).encode()
        sent = {**{name: value for name, value in headers.items() if name not in ("host", "cookie")},
                "x-forwarded-host": aws_service.HOST, "host": "abc.execute-api.us-east-2.amazonaws.com",
                "x-viewer-address": "203.0.113.7", "x-cad-origin-secret": aws_service.VOUCH}
        event: dict[str, Any] = {
            "version": "2.0", "rawPath": unquote(parts.path), "rawQueryString": parts.query, "headers": sent,
            "requestContext": {"http": {"method": method, "path": unquote(parts.path), "sourceIp": "198.51.100.1"}},
            "isBase64Encoded": bool(body), "body": base64.b64encode(body).decode() if body else None}
        if headers.get("cookie"):
            event["cookies"] = [each.strip() for each in headers["cookie"].split(";")]
        with self.lock:  # one request at a time, as an instance of the function answers
            answered = aws_service.answer(self.service.app, event)
        data = answered.get("body") or ""
        raw = base64.b64decode(data) if answered.get("isBase64Encoded") else data.encode("utf-8")
        return answered.get("statusCode", 200), dict(answered.get("headers") or {}), raw

    def _stored(self, method: str, target: str, headers: dict[str, str], body: bytes) -> Answer:
        with self.lock:
            self.stored.append((method, target, headers))
        found = self._fault("store", method, target)
        if found is not None:
            return found
        parts = urlsplit(target)
        bucket, _, key = parts.path.lstrip("/").partition("/")
        xml = {"content-type": "application/xml"}
        if bucket == "listed" and method == "GET":
            ident, _, name = unquote(key).partition("/")
            data = self._listed.get(ident, {}).get("bytes", {}).get(name)
            return (404, xml, _xml("NoSuchKey", "The specified key does not exist.")) if data is None else (
                200, {"content-type": "application/octet-stream"}, data)
        s3 = self.service.s3
        if method == "PUT":
            with self.lock:
                status = s3.put(f"https://{bucket}.s3.example/{key}?{parts.query}", body, headers)
            said = {403: ("AccessDenied", "Request has expired"), 400: ("BadDigest", "the body is not what was signed"),
                    412: ("PreconditionFailed", "At least one of the pre-conditions you specified did not hold")}
            return (200, {}, b"") if status == 200 else (status, xml, _xml(*said[status]))
        query = parse_qs(parts.query)
        if method != "GET" or "method" in query or float((query.get("expires-at") or ["0"])[0]) < time.time():
            return 403, xml, _xml("AccessDenied", "Request has expired")
        with self.lock:
            held = s3.objects.get((bucket, unquote(key)))
        if held is None:
            return 404, xml, _xml("NoSuchKey", "The specified key does not exist.")
        kind = (query.get("response-content-type") or [held["ContentType"]])[0]
        return 200, {"content-type": kind}, held["Body"]


def start(cleanup: Callable[..., Any]) -> Remote:
    """A remote, closed by ``cleanup`` (a test's ``addCleanup``)."""
    remote = Remote()
    cleanup(remote.close)
    return remote


__all__ = ["Remote", "refusal", "start"]
