"""Who a sign-in is: an identity (``github:<numeric id>``, ``google:<sub>``, ``email:<address>``) and the account it
signs in to. An identity seen before signs in to its account. A new one whose verified address is an account's joins
that account; otherwise it makes a new account: anyone may make one.

An account is the ``accounts`` table's item (``id``, 22 random characters): its ``email``, ``name``, ``created``, the
providers it signs in with (``identities``, in the order they were first used), the keys of its identities' items
(``keys``, which deleting it deletes), and ``suspended`` (the operator's line) where an operator suspended it.
``identities`` holds an identity's account (``identity:<provider>:<subject>``) and an address's (``address:<email>``):
an address is one account's.

An account asked to be deleted (``begin_deletion``) says when (``deleting``) and is queued for the sweeper, which
deletes everything of it (``sweeper.py``). From that moment it is no account: no credential of it is taken, and a
sign-in of its identity or its address makes a new account, as after it is gone (``sign_in``: the old one's identity
items are re-pointed under a condition the deletion respects).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..storage import SWEEP_QUEUE, item
from .basics import new_id, stamp
from .store import Table

__all__ = ["ABUSE_ADDRESS", "Accounts", "Identity", "normal_email", "plausible_email", "suspended_line"]

ABUSE_ADDRESS = "contact@cad.fun"


@dataclass(frozen=True)
class Identity:
    """What a provider vouches for: the identity, its verified address, and a name to show."""

    provider: str
    subject: str
    email: str
    name: str


def normal_email(email: str) -> str:
    """An address as accounts and identities keep it: trimmed and lowercased."""
    return email.strip().lower()


def plausible_email(email: str) -> bool:
    """Whether an address may be signed in with an email code or made an account by: one ``@``, a dotted domain, no
    space, at most 254 characters."""
    return len(email) <= 254 and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) is not None


def suspended_line(reason: str | None) -> str:
    """What a suspended account is told: why, in the operator's one line, and where to contest it."""
    return f"This account is suspended{': ' + reason if reason else ''}. To contest it, write to {ABUSE_ADDRESS}."


class Accounts:
    """Accounts and their identities."""

    def __init__(self, dynamodb: Any, accounts: str, identities: str, *,
                 clock: Callable[[], float] = time.time) -> None:
        self.dynamodb = dynamodb
        self.accounts, self.identities = Table(dynamodb, accounts), Table(dynamodb, identities)
        self.clock = clock

    def account(self, account: str) -> dict[str, Any] | None:
        """The account's item, or None where there is none (or it was deleted, or is being deleted)."""
        found = self.accounts.get(id=account)
        return found if found and found.get("email") and found.get("deleting") is None else None

    def standing(self, account: str) -> str | None:
        """How a credential of the account is taken: None for none (the account is being deleted: its item says so
        until its last trace is gone, after every credential of it), "" for one in good standing, else the line a
        suspended account is told."""
        found = self.accounts.get(id=account) or {}
        if found.get("deleting") is not None:
            return None
        return suspended_line(found.get("suspended_reason")) if found.get("suspended") else ""

    def withheld(self, account: str) -> bool:
        """Whether what the account shares is refused its visitors: it is suspended, or being deleted."""
        return self.standing(account) != ""

    def live(self, account: str) -> bool:
        """Whether the account may be given a grant or a token: it is not being deleted."""
        return self.standing(account) is not None

    def begin_deletion(self, account: str) -> bool:
        """Mark the account as being deleted, from now (no credential of it is taken), and queue it for the sweeper
        at once: False where it is none, or was being deleted already."""
        now = self.clock()
        return self.accounts.update(
            {"id": account}, "SET #deleting = :now, #queue = :queue, #due = :now",
            {"#deleting": "deleting", "#queue": "sweep_queue", "#due": "sweep_due", "#email": "email"},
            {":now": now, ":queue": SWEEP_QUEUE},
            condition="attribute_exists(#email) AND attribute_not_exists(#deleting)") is not None

    def suspension(self, account: str) -> str | None:
        """The line a suspended account is told; None for one that is not suspended."""
        found = self.accounts.get(id=account)
        return suspended_line(found.get("suspended_reason")) if found and found.get("suspended") else None

    def person(self, account: str) -> dict[str, str] | None:
        """Who an account is, as the pages that grant access in its name say it: its address and its name."""
        found = self.account(account)
        return {"email": found["email"], "name": found.get("name") or ""} if found else None

    def sign_in(self, identity: Identity) -> str:
        """The account ``identity`` signs in to, joined or made where needed (see the module)."""
        key = f"identity:{identity.provider}:{identity.subject}"
        email = normal_email(identity.email)
        now = stamp(self.clock())
        known = self.identities.get(id=key)
        if known and self.account(known["account"]):
            self.identities.update({"id": key}, "SET #used = :now, #email = :email", {"#used": "used", "#email": "email"},
                                   {":now": now, ":email": email})
            return known["account"]
        if known:  # its account was deleted: the identity is new again
            self.identities.delete({"id": key})
        account = self._account_of(email, identity.name, now)
        if self.identities.put({"id": key, "provider": identity.provider, "account": account, "email": email,
                                "created": now, "used": now}, "attribute_not_exists(#id)", {"#id": "id"}):
            self.accounts.update({"id": account}, "SET #identities = list_append(#identities, :one), "
                                 "#keys = list_append(if_not_exists(#keys, :none), :key)",
                                 {"#identities": "identities", "#keys": "keys"},
                                 {":one": [identity.provider], ":key": [key], ":none": []})
        self.accounts.update({"id": account}, "SET #name = :name", {"#name": "name"},
                             {":name": identity.name, ":none": ""}, condition="#name = :none")
        return self.identities.get(id=key)["account"]

    def _account_of(self, email: str, name: str, now: str) -> str:
        """The account whose address ``email`` is, made where there is none (two first sign-ins of one address at
        once make one account: the second's write fails, and it reads the first's)."""
        for _ in range(4):
            held = self.identities.get(id=f"address:{email}")
            if held and self.account(held["account"]):
                return held["account"]
            account = new_id()
            try:
                self.dynamodb.transact_write_items(TransactItems=[
                    {"Put": {"TableName": self.accounts.name, "Item": item({
                        "id": account, "email": email, "name": name, "created": now, "identities": []}),
                        "ConditionExpression": "attribute_not_exists(#id)", "ExpressionAttributeNames": {"#id": "id"}}},
                    {"Put": {"TableName": self.identities.name, "Item": item({"id": f"address:{email}",
                                                                                "account": account}),
                             **({"ConditionExpression": "#account = :gone", "ExpressionAttributeNames": {
                                 "#account": "account"}, "ExpressionAttributeValues": item({":gone": held["account"]})}
                                if held else {"ConditionExpression": "attribute_not_exists(#id)",
                                              "ExpressionAttributeNames": {"#id": "id"}})}},
                ])
                return account
            except Exception as error:  # noqa: BLE001 -- only a cancelled transaction is taken: read it again
                if getattr(error, "response", {}).get("Error", {}).get("Code") != "TransactionCanceledException":
                    raise
        raise RuntimeError(f"the account of {email} could not be made")
