"""Who is asking: the one question every route but the public ones asks of a request, ``ask(request)``.

What answers it is the deployment's (``Who``): on this computer the viewer service's own token admits one person; here
an account's credential does. ``Tokens`` is the one built so far, a bearer token (``Authorization: Bearer <token>``)
looked up in the tokens table by its SHA-256, never kept itself. Sign-in adds the others behind the same question:
a session's cookie for the page, the tokens ``cad login`` and an agent app are given, and a public share's link read
by anyone (``docs/design/hosted.md``).
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from .storage import item, plain

__all__ = ["Asker", "Tokens", "Who", "digest"]


@dataclass(frozen=True)
class Asker:
    """Who a request comes from: the ``account`` it acts as, and the credential that said so (``via``)."""

    account: str
    via: str


class Who(Protocol):
    """Answers who is asking: an ``Asker``, or None for a request no credential admits."""

    def ask(self, request: Any) -> Asker | None: ...


def digest(token: str) -> str:
    """What the tokens table keeps of a token: its SHA-256, in hex."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def bearer(request: Any) -> str | None:
    """The bearer token a request carries (``Authorization: Bearer <token>``), or None."""
    scheme, _, token = (request.header("authorization") or "").strip().partition(" ")
    token = token.strip()
    return token if scheme.lower() == "bearer" and token else None


class Tokens:
    """A bearer token of the tokens table (``digest`` → ``{"account", "created", "expires"?}``), until it expires."""

    def __init__(self, dynamodb: Any, table: str, *, clock: Callable[[], float] = time.time) -> None:
        self.dynamodb, self.table, self.clock = dynamodb, table, clock

    def ask(self, request: Any) -> Asker | None:
        token = bearer(request)
        if token is None:
            return None
        found = plain(self.dynamodb.get_item(TableName=self.table, Key=item({"digest": digest(token)})).get("Item"))
        if not found or not isinstance(found.get("account"), str):
            return None
        if found.get("expires") is not None and found["expires"] <= self.clock():
            return None
        return Asker(found["account"], "token")

    def issue(self, account: str, token: str, *, expires: float | None = None) -> None:
        """Keep ``token`` for ``account`` (its digest alone), until ``expires`` where given."""
        self.dynamodb.put_item(TableName=self.table, Item=item({"digest": digest(token), "account": account,
                                                                "created": self.clock(),
                                                                "expires": None if expires is None else int(expires)}))
