"""Personal tokens, for CI through ``CAD_TOKEN``: ``cad_pat_`` and 43 base64url characters (32 random bytes). The
``tokens`` table keeps each one's SHA-256 (its key), its id, name and scopes, when it was made, when it expires (never,
or after 30, 90 or 365 days: the table's TTL) and when it was last used. They are made, listed and revoked only by a
browser signed in to the account (``/v1/tokens`` and ``/account``): a token never makes another.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any

from ..who import PERSONAL as PREFIX
from ..who import SCOPES
from .basics import new_id, secret, sha256, stamp
from .store import Table

__all__ = ["DAYS", "MOST_TOKENS", "PREFIX", "SCOPES", "Refused", "Tokens"]

DAYS = (30, 90, 365)
# The most tokens an account holds.
MOST_TOKENS = 100
# A use is written down at most once in this many seconds.
_USED_SECONDS = 3600
INDEX = "account-created"


class Refused(Exception):
    """A token that is not made: the refusal's word, its hint, and what more it says."""

    def __init__(self, word: str, hint: str, more: dict[str, Any] | None = None) -> None:
        super().__init__(hint)
        self.word, self.hint, self.more = word, hint, more or {}


def _shown(found: dict[str, Any]) -> dict[str, Any]:
    """A token as the API shows it: never its secret, which only the answer that made it holds."""
    expires = found.get("expires")
    return {"id": found["id"], "name": found["name"], "scopes": list(found["scopes"]), "created": found["created"],
            "expires": None if expires is None else stamp(expires), "used": found.get("used")}


class Tokens:
    """The tokens table."""

    def __init__(self, dynamodb: Any, table: str, *, clock: Callable[[], float] = time.time) -> None:
        self.table, self.clock = Table(dynamodb, table), clock

    def caller(self, token: str) -> tuple[str, frozenset[str]] | None:
        """The account a personal token signs in, and its scopes; None for one that is unknown or has expired."""
        if not re.fullmatch(r"cad_pat_[A-Za-z0-9_-]{43}", token):
            return None
        now = self.clock()
        found = self.table.get(digest=sha256(token))
        if not found or not isinstance(found.get("scopes"), list):
            return None
        if found.get("expires") is not None and found["expires"] <= now:
            return None
        used = found.get("used")
        if not used or used < stamp(now - _USED_SECONDS):
            self.table.update({"digest": found["digest"]}, "SET #used = :now", {"#used": "used"}, {":now": stamp(now)})
        return found["account"], frozenset(scope for scope in SCOPES if scope in found["scopes"])

    def listed(self, account: str) -> list[dict[str, Any]]:
        """The account's tokens, newest first."""
        found = self.table.query("#account = :account", {"#account": "account"}, {":account": account},
                                 index=INDEX, forward=False)
        found.sort(key=lambda each: each["id"])
        found.sort(key=lambda each: each["created"], reverse=True)  # the newest first, then by id
        return [_shown(each) for each in found]

    def make(self, account: str, given: dict[str, Any]) -> dict[str, Any]:
        """A new token for ``account`` (``POST /v1/tokens``): its shown form and, this once, the token. Raises
        ``Refused`` for a request it refuses."""
        name = given.get("name").strip() if isinstance(given.get("name"), str) else ""
        if not name or len(name) > 100:
            raise Refused("bad_request", "A token's name is 1 to 100 characters.")
        days = given.get("days")
        if days is not None and (isinstance(days, bool) or days not in DAYS):
            raise Refused("bad_request", "A token's days are null (it never expires), 30, 90 or 365.")
        asked = given.get("scopes", list(SCOPES))
        if not isinstance(asked, list) or not asked or any(scope not in SCOPES for scope in asked):
            raise Refused("bad_request", f"A token's scopes are some of {', '.join(SCOPES)}.")
        held = len(self.table.query("#account = :account", {"#account": "account"}, {":account": account},
                                    index=INDEX))
        if held >= MOST_TOKENS:
            raise Refused("quota_exceeded", f"An account holds at most {MOST_TOKENS} tokens: revoke one first.",
                          {"limit": MOST_TOKENS, "used": held})
        token = PREFIX + secret()
        now = self.clock()
        record = {"digest": sha256(token), "id": new_id(), "account": account, "name": name,
                  "scopes": [scope for scope in SCOPES if scope in asked], "created": stamp(now),
                  "expires": None if days is None else int(now) + int(days) * 86400}
        self.table.put(record)
        return {**_shown(record), "token": token}

    def revoke(self, account: str, ident: str) -> bool:
        """Revokes the account's token ``ident``: whether it held one."""
        for each in self.table.query("#account = :account", {"#account": "account"}, {":account": account},
                                     index=INDEX):
            if each["id"] == ident:
                return self.table.delete({"digest": each["digest"]}) is not None
        return False

    def forget(self, account: str) -> None:
        """Deletes every token of the account."""
        for each in self.table.query("#account = :account", {"#account": "account"}, {":account": account},
                                     index=INDEX):
            self.table.delete({"digest": each["digest"]})
