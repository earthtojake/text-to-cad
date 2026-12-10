"""The browser's session: the cookie ``cad_session`` (HttpOnly, Secure, SameSite=Lax), 32 random bytes whose SHA-256
the ``sessions`` table keeps. It lives 30 days from its last use: a use renews it, at most once an hour, the item and
the browser's cookie together, as that use is answered (``Sessions.renewal``).

A session answers for a request that reads (GET, HEAD) from anywhere, and for one that changes something only where
the request comes from the service's own pages: its ``Origin`` is the request's own. SameSite=Lax already keeps the
cookie off another site's form; the origin keeps it off another page of the same site. A session of an account that
is gone, or suspended, signs in no one (kept, it signs in again once the suspension is lifted).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any

from .accounts import Accounts
from .basics import cookie, same_origin, secret, sha256
from .store import Table

__all__ = ["COOKIE", "SESSION_SECONDS", "Sessions", "connect_proof", "session_cookie"]

COOKIE = "cad_session"
SESSION_SECONDS = 30 * 24 * 3600
# A use renews a session only where its last renewal is older than this.
_RENEW_SECONDS = 3600
_SAFE = ("GET", "HEAD")


def session_cookie(token: str | None) -> str:
    """The ``Set-Cookie`` of a session's token, or of none (which ends it in the browser)."""
    if token is None:
        return f"{COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0"
    return f"{COOKIE}={token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age={SESSION_SECONDS}"


def connect_proof(token: str) -> str:
    """What the account page of the session ``token`` puts in its links that connect a sign-in method, and what starting
    one asks for (``signin.Signin.binding``): a digest of the token, for this use alone. Only a page read with the
    session's cookie holds it, so another site's link starts no connection; it tells nothing of the token."""
    return sha256(f"connect\n{token}")


class Sessions:
    """The sessions table, and the requests whose session is due its renewal (one request at a time: a function
    instance answers one at once)."""

    def __init__(self, dynamodb: Any, table: str, accounts: Accounts, *,
                 clock: Callable[[], float] = time.time) -> None:
        self.table, self.accounts, self.clock = Table(dynamodb, table), accounts, clock
        self._due: dict[int, str] = {}

    def start(self, account: str) -> str:
        """A new session for ``account``: its token, which only the cookie holds."""
        token = secret()
        now = self.clock()
        self.table.put({"digest": sha256(token), "account": account, "created": now, "used": now,
                        "expires": int(now + SESSION_SECONDS)})
        return token

    def account(self, token: str) -> tuple[str, bool] | None:
        """The account a session's token signs in, and whether the session is due its renewal; None for one that is
        unknown or expired, or whose account is gone or suspended."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return None
        now = self.clock()
        found = self.table.get(digest=sha256(token))
        if not found or found["expires"] <= now:
            return None
        held = self.accounts.account(found["account"])
        if not held or held.get("suspended"):
            return None
        return found["account"], found["used"] < now - _RENEW_SECONDS

    def end(self, token: str) -> None:
        self.table.delete({"digest": sha256(token)})

    def signed_in(self, request: Any) -> tuple[str, str] | None:
        """The account the request's session signs in, and its token, where the session may answer for this request
        (see the module). A session due its renewal is noted, and the request's answer renews it (``renewal``)."""
        token = cookie(request, COOKIE)
        if not token:
            return None
        if request.method not in _SAFE and not same_origin(request):
            return None
        found = self.account(token)
        if found is None:
            return None
        if found[1]:
            self._due[id(request)] = token
        return found[0], token

    def renewal(self, request: Any, headers: dict[str, str], cookies: list[str]) -> str | None:
        """The cookie that renews the session ``request`` found due, where its answer is one to set it on; its item
        renewed with it. Two answers are left as they are: one that sets the cookie itself (a sign-in's, a
        sign-out's), and one a cache may give again without asking (no ``no-store`` or ``no-cache``), which is no
        place for one browser's cookie: the session is still due at its next use."""
        token = self._due.pop(id(request), None)
        if token is None:
            return None
        if any(line.startswith(f"{COOKIE}=") for line in cookies):
            return None
        if not re.search(r"\bno-(store|cache)\b", headers.get("cache-control", "")):
            return None
        now = self.clock()
        kept = self.table.update({"digest": sha256(token)}, "SET #used = :now, #expires = :until",
                                 {"#used": "used", "#expires": "expires", "#digest": "digest"},
                                 {":now": now, ":until": int(now + SESSION_SECONDS)},
                                 condition="attribute_exists(#digest)")
        return session_cookie(token) if kept is not None else None

    def forget_requests(self) -> None:
        """Forgets every request's due renewal: called as each request ends."""
        self._due.clear()
