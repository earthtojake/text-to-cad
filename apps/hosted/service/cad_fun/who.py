"""Who is asking: the one question every route but the public ones asks of a request, ``ask(request)``.

What answers it is the deployment's (``Who``): on this computer the viewer service's own token admits one person; here
an account's credential does (``Credentials``), one of three:

* ``Authorization: Bearer cad_pat_...``: a personal token, looked up in the tokens table by its SHA-256 (the token
  itself is never kept), with the scopes it was made with;
* ``Authorization: Bearer <any other>``: an access token of the authorization server, which must be the API's (its
  audience ``<ORIGIN>/v1``), with the scopes its grant allowed;
* no ``Authorization``: the browser's session cookie, with both scopes; a request that changes something is the
  session's only from the service's own pages (``Origin``, or ``Sec-Fetch-Site: same-origin``).

A request whose ``Authorization`` names a credential this service does not take is no caller: it never falls back to
the cookie. An account an operator suspended is a caller marked ``suspended`` (the line it is told), which every route
refuses; its session is none. A credential of an account that is gone, or being deleted, is none at all.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

__all__ = ["Asker", "Credentials", "PERSONAL", "SCOPES", "Who", "digest"]

# What a caller may do: cad:read lists, reads, inspects, snapshots, exports, checks, opens and shows; cad:build builds,
# uploads, pushes, clones, shares and deletes. Every route checks its own.
SCOPES = ("cad:read", "cad:build")
# What a personal token starts with: anything else after ``Bearer`` is the authorization server's.
PERSONAL = "cad_pat_"


@dataclass(frozen=True)
class Asker:
    """Who a request comes from: the ``account`` it acts as, the credential that said so (``via``: ``bearer`` or
    ``cookie``), the ``scopes`` that credential carries, and the line a ``suspended`` account is told."""

    account: str
    via: str
    scopes: frozenset[str] = field(default_factory=lambda: frozenset(SCOPES))
    suspended: str | None = None


class Who(Protocol):
    """Answers who is asking: an ``Asker``, or None for a request no credential admits."""

    def ask(self, request: Any) -> Asker | None: ...


def digest(token: str) -> str:
    """What a table keeps of a token: its SHA-256, in hex."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Credentials:
    """The three ways of asking (the module), over sign-in's parts: ``personal(token)`` → ``(account, scopes)`` or
    None (``auth.tokens.Tokens.caller``); ``access(request, token)`` → ``(account, scopes)`` or None, the access token
    for the API's resource; ``signed_in(request)`` → ``(account, session)`` or None (``auth.sessions.Sessions``, which
    signs in no account that is gone or being deleted); and ``standing(account)`` → None for an account that is gone or
    being deleted, "" for one in good standing, else the line a suspended one is told (``Accounts.standing``)."""

    def __init__(self, *, personal: Callable[[str], tuple[str, frozenset[str]] | None],
                 access: Callable[[Any, str], tuple[str, frozenset[str]] | None],
                 signed_in: Callable[[Any], tuple[str, str] | None],
                 standing: Callable[[str], str | None]) -> None:
        self.personal, self.access, self.signed_in, self.standing = personal, access, signed_in, standing

    def ask(self, request: Any) -> Asker | None:
        header = request.headers.get("authorization")
        if header is not None:
            found = re.fullmatch(r"Bearer +(\S+) *", header, re.IGNORECASE)
            if not found:
                return None
            token = found.group(1)
            held = self.personal(token) if token.startswith(PERSONAL) else self.access(request, token)
            if held is None:
                return None
            account, scopes = held
            standing = self.standing(account)
            if standing is None:
                return None
            return Asker(account, "bearer", frozenset(each for each in SCOPES if each in scopes), standing or None)
        session = self.signed_in(request)
        return Asker(session[0], "cookie") if session else None
