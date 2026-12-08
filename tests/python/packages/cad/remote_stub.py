"""A stand-in for the remote's sign-in, on this computer, for a test that steers it: the device flow (``POST
/oauth/device``, the device grant of ``POST /oauth/token``), the refresh grant with its rotation (a refresh token used
once is refused after), ``POST /oauth/revoke`` and ``GET /v1/account``, which takes the account's bearer token. Any
other path is a 404. In memory, on a port of its own. What the account's commands speak to the service -- a push, a
clone, the account's list -- is tested against the service itself (``remote_service``), as is a sign-in once through.

A test steers it: ``allow``, ``deny`` or ``expire`` the latest flow (or ``allow_after`` asks, as a person who allows
it while the command waits); ``lifetime`` and ``interval`` are what a new flow's answer says, ``access_seconds`` how
long an access token lasts; ``slow_downs`` answers that many asks ``slow_down``; ``busy`` answers that many requests
429 first (``retry_after`` its seconds); ``slow`` holds ``GET /v1/account`` that many seconds; ``personal`` holds the
personal tokens it takes. ``log`` is every request, ``(method, path, form or bearer)``, and ``seen`` each with its
headers and when.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs

# The account as a remote that says its usage answers it: ``cad status`` says the plan and the usage where it does.
ACCOUNT = {"id": "acct_ada", "email": "ada@example.com", "name": "Ada", "identities": ["github"], "plan": "free",
           "limits": {"builder_seconds": 18000, "warm_builders": 1, "idle_seconds": 90, "build_seconds": 300,
                      "stored_bytes": 1073741824, "build_bytes": 268435456},
           "usage": {"month": "2026-12", "builder_seconds": 4320, "stored_bytes": 35651584}}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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
    account: dict[str, Any] = field(default_factory=lambda: dict(ACCOUNT))
    personal: set[str] = field(default_factory=set)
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

    def allow(self) -> None:
        self.flows[-1].state = "allowed"

    def deny(self) -> None:
        self.flows[-1].state = "denied"

    def expire(self) -> None:
        self.flows[-1].expires = time.time() - 1

    def paths(self) -> list[str]:
        return [path for _, path, _ in self.log]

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
            return 404, {"error": "not_found", "hint": f"Nothing is at {path}."}, {}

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
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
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
