"""Who a sign-in is: an identity (``github:<numeric id>``, ``google:<sub>``, ``email:<address>``) and the account it
signs in to. One verified email address is one account, whichever way it signs in.

**Signing in** (``sign_in``). An identity seen before signs in to its account. A new one joins the account that holds
one of its verified addresses: its own (the provider's primary one, or the address a code was mailed to) first, then
its others (GitHub's other verified addresses) in alphabetical order, the first that an account holds deciding where
two accounts hold them. Holding none, it makes a new account: anyone may make one. Two accounts are never merged: an
address another account holds stays that account's. Each sign-in then claims for its account every verified address
of the identity that no account holds, so an email code to any of them signs in there too.

**Connecting** a method to the account signed in (``connect``): an identity seen before that signs in to another
account, or one with an address another account holds (where it would join that account), is refused, and nothing
changes; any other is joined to this account, as a sign-in would join it. **Removing** one (``remove``), never the
last: its identity item goes, and each address that it alone vouched for (no other method of the account does, and it
is not the account's own address, ``email``) is released. A method removed that vouches for an address the account
still holds joins it again at its next sign-in: one email, one account.

An account is the ``accounts`` table's item (``id``, 22 random characters): its ``email`` (the address it was made
with, which deleting it asks for), ``name`` (the provider's, until the person sets one: ``name_set``), ``username``,
``created``, the providers it signs in with (``identities``, in the order they were first used), the keys of the
identities table's items it holds (``keys``: its identities' and the addresses it claimed, which deleting it
deletes, with its ``address:<email>`` and ``username:<username>``), and ``suspended`` (the operator's line) where an
operator suspended it. ``identities`` holds an identity's item (``identity:<provider>:<subject>``: its account, its
``email``, its verified ``addresses``, GitHub's ``login``, ``created`` and ``used``), an address's
(``address:<email>``: an address is one account's) and a username's (``username:<name>``: ``usernames.py``). Each is
written under a condition that holds only where no live account holds it, in one transaction with the account's item.

An account asked to be deleted (``begin_deletion``) says when (``deleting``) and is queued for the sweeper, which
deletes everything of it (``sweeper.py``). From that moment it is no account: no credential of it is taken, and a
sign-in of its identity or its address makes a new account, as after it is gone (its items are taken over under a
condition the deletion respects), and its username is free.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..storage import SWEEP_QUEUE, error_code, item
from .basics import new_id, sha256, stamp
from .store import Table
from .usernames import RESERVED, candidates, normal_username, valid_username

__all__ = ["ABUSE_ADDRESS", "ADDRESSES", "NAME_LENGTH", "Accounts", "Identity", "method_id", "normal_email",
           "normal_name", "plausible_email", "suspended_line"]

ABUSE_ADDRESS = "contact@cad.fun"
# The most verified addresses of one identity an account is joined by or claims.
ADDRESSES = 10
NAME_LENGTH = 100
_LIVE = "attribute_exists(#email) AND attribute_not_exists(#deleting)"
_LIVE_NAMES = {"#email": "email", "#deleting": "deleting"}


@dataclass(frozen=True)
class Identity:
    """What a provider vouches for: the identity, its verified address (the primary one), a name to show, its other
    verified addresses, and GitHub's login."""

    provider: str
    subject: str
    email: str
    name: str
    others: tuple[str, ...] = ()
    login: str = ""

    def addresses(self) -> list[str]:
        """Its verified addresses as accounts keep them: its own first, then the others in alphabetical order, each
        once, at most ``ADDRESSES``."""
        own = normal_email(self.email)
        rest = sorted({normal_email(each) for each in self.others} - {own})
        return [own, *rest][:ADDRESSES]

    @property
    def key(self) -> str:
        return f"identity:{self.provider}:{self.subject}"


def normal_email(email: str) -> str:
    """An address as accounts and identities keep it: trimmed and lowercased."""
    return email.strip().lower()


def plausible_email(email: str) -> bool:
    """Whether an address may be signed in with an email code or made an account by: one ``@``, a dotted domain, no
    space, at most 254 characters."""
    return len(email) <= 254 and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) is not None


def normal_name(name: str) -> str | None:
    """A name as an account keeps it: every run of space one space, trimmed, nothing unprintable; None for one longer
    than ``NAME_LENGTH``."""
    kept = " ".join("".join(each for each in name if each.isprintable() or each.isspace()).split())
    return kept if len(kept) <= NAME_LENGTH else None


def suspended_line(reason: str | None) -> str:
    """What a suspended account is told: why, in the operator's one line, and where to contest it."""
    return f"This account is suspended{': ' + reason if reason else ''}. To contest it, write to {ABUSE_ADDRESS}."


def method_id(key: str) -> str:
    """How a page names a sign-in method: a digest of its identity's key, which names no address."""
    return sha256(key)[:20]


def _cancelled(error: BaseException) -> bool:
    return error_code(error) == "TransactionCanceledException"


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

    # --- writes the identities table holds to one live account ---------------------------------------------------

    def _holder(self, key: str) -> tuple[bool, str | None]:
        """Whether the identities table holds ``key`` for a live account, and the account the item names (None for no
        item)."""
        held = self.identities.get(id=key)
        if held is None:
            return False, None
        return self.account(held["account"]) is not None, held["account"]

    def _put(self, values: dict[str, Any], held: str | None) -> dict[str, Any]:
        """A transaction's write of an identities item over what it held (None: nothing), only while it still does."""
        if held is None:
            return {"Put": {"TableName": self.identities.name, "Item": item(values),
                            "ConditionExpression": "attribute_not_exists(#id)", "ExpressionAttributeNames": {"#id": "id"}}}
        return {"Put": {"TableName": self.identities.name, "Item": item(values),
                        "ConditionExpression": "#account = :held", "ExpressionAttributeNames": {"#account": "account"},
                        "ExpressionAttributeValues": item({":held": held})}}

    def _update(self, account: str, expression: str, names: dict[str, str], values: dict[str, Any] | None,
                condition: str = _LIVE) -> dict[str, Any]:
        """A transaction's change of the account's item, only while it is live (and ``condition`` holds)."""
        spec: dict[str, Any] = {"TableName": self.accounts.name, "Key": item({"id": account}),
                                "UpdateExpression": expression, "ConditionExpression": condition,
                                "ExpressionAttributeNames": {**_LIVE_NAMES, **names}}
        if values:
            spec["ExpressionAttributeValues"] = item(values)
        return {"Update": spec}

    def _transact(self, writes: list[dict[str, Any]]) -> bool:
        """Whether the writes were made, all of them; False where a condition failed (none was)."""
        try:
            self.dynamodb.transact_write_items(TransactItems=writes)
        except Exception as error:  # noqa: BLE001 -- only a cancelled transaction is an answer
            if _cancelled(error):
                return False
            raise
        return True

    # --- signing in ----------------------------------------------------------------------------------------------

    def sign_in(self, identity: Identity) -> str:
        """The account ``identity`` signs in to, joined or made where needed (see the module)."""
        key, addresses, now = identity.key, identity.addresses(), stamp(self.clock())
        for _ in range(6):
            known = self.identities.get(id=key)
            if known and self.account(known["account"]):
                account = known["account"]
                self._seen(key, account, identity, addresses, now)
                break
            if known:  # its account was deleted: the identity is new again
                self.identities.delete({"id": key}, "#account = :gone", {"#account": "account"},
                                       {":gone": known["account"]})
            account = self._account_of(identity, addresses, now)
            if self._join(account, identity, addresses, now):
                break
            # Another sign-in of this identity joined it first, or the account is being deleted: read it again.
        else:
            raise RuntimeError(f"{key} could not sign in")
        self._claim(account, addresses)
        self._named(account, identity.name)
        self.ensure_username(account)
        return account

    def _seen(self, key: str, account: str, identity: Identity, addresses: list[str], now: str) -> None:
        """An identity's item, as this sign-in found it: when it was used, and its addresses now."""
        names = {"#used": "used", "#email": "email", "#addresses": "addresses", "#account": "account"}
        values: dict[str, Any] = {":now": now, ":email": addresses[0], ":addresses": addresses,
                                  ":account": account}
        expression = "SET #used = :now, #email = :email, #addresses = :addresses"
        if identity.login:
            expression += ", #login = :login"
            names["#login"], values[":login"] = "login", identity.login
        self.identities.update({"id": key}, expression, names, values, condition="#account = :account")

    def _account_of(self, identity: Identity, addresses: list[str], now: str) -> str:
        """The account that holds the first of ``addresses`` an account holds, made where none does, with the first
        address and a username (two first sign-ins of one address at once make one account: the second's write
        fails, and it reads the first's)."""
        for _ in range(6):
            holders = [(address, *self._holder(f"address:{address}")) for address in addresses]
            for _address, live, held in holders:
                if live:
                    return held  # type: ignore[return-value]
            email, _live, held = holders[0]
            username, taken = self._free_username(login=identity.login if identity.provider == "github" else "",
                                                  name=identity.name, email=email)
            account = new_id()
            if self._transact([
                {"Put": {"TableName": self.accounts.name, "Item": item({
                    "id": account, "email": email, "name": normal_name(identity.name) or "", "username": username,
                    "created": now, "identities": [], "keys": []}),
                    "ConditionExpression": "attribute_not_exists(#id)", "ExpressionAttributeNames": {"#id": "id"}}},
                self._put({"id": f"address:{email}", "account": account}, held),
                self._put({"id": f"username:{username}", "account": account}, taken),
            ]):
                return account
        raise RuntimeError(f"the account of {addresses[0]} could not be made")

    def _join(self, account: str, identity: Identity, addresses: list[str], now: str) -> bool:
        """The identity's item, naming ``account``, and the account's note of it, in one write: False where the
        identity has an item already, or the account is being deleted."""
        record = {"id": identity.key, "provider": identity.provider, "account": account, "email": addresses[0],
                  "addresses": addresses, "created": now, "used": now}
        if identity.login:
            record["login"] = identity.login
        return self._transact([
            self._put(record, None),
            self._update(account, "SET #identities = list_append(if_not_exists(#identities, :none), :one), "
                                  "#keys = list_append(if_not_exists(#keys, :none), :key)",
                         {"#identities": "identities", "#keys": "keys"},
                         {":one": [identity.provider], ":key": [identity.key], ":none": []}),
        ])

    def _claim(self, account: str, addresses: list[str]) -> None:
        """Each of ``addresses`` that no live account holds, claimed for ``account``: an email code to it signs in
        there."""
        for address in addresses:
            live, held = self._holder(f"address:{address}")
            if live or held == account:
                continue
            self._transact([
                self._put({"id": f"address:{address}", "account": account}, held),
                self._update(account, "SET #keys = list_append(if_not_exists(#keys, :none), :key)", {"#keys": "keys"},
                             {":key": [f"address:{address}"], ":none": []}),
            ])

    def _named(self, account: str, name: str) -> None:
        """The provider's name, where the account has none and the person never set one."""
        kept = normal_name(name)
        if not kept:
            return
        self.accounts.update({"id": account}, "SET #name = :name", {"#name": "name", "#set": "name_set"},
                             {":name": kept, ":none": ""}, condition="#name = :none AND attribute_not_exists(#set)")

    # --- the username ----------------------------------------------------------------------------------------------

    def _free_username(self, *, login: str = "", name: str = "", email: str = "") -> tuple[str, str | None]:
        """The first username offered (``usernames.candidates``) that no live account holds, and the account its item
        names where one does (a deleted account's, taken over)."""
        for count, candidate in enumerate(candidates(login=login, name=name, email=email)):
            if count >= 24:
                break
            live, held = self._holder(f"username:{candidate}")
            if not live:
                return candidate, held
        raise RuntimeError("no username is free")

    def ensure_username(self, account: str) -> dict[str, Any] | None:
        """The account's item, given a username where it has none (an account made before usernames were): from its
        GitHub login, else its name, else its address. None where there is no account."""
        for _ in range(4):
            found = self.account(account)
            if not found or found.get("username"):
                return found
            login = ""
            for key in found.get("keys") or []:
                if key.startswith("identity:github:"):
                    login = (self.identities.get(id=key) or {}).get("login") or ""
                    break
            username, taken = self._free_username(login=login, name=found.get("name") or "", email=found["email"])
            self._transact([
                self._put({"id": f"username:{username}", "account": account}, taken),
                self._update(account, "SET #username = :username", {"#username": "username"},
                             {":username": username}, f"{_LIVE} AND attribute_not_exists(#username)"),
            ])
        return self.account(account)

    def set_username(self, account: str, typed: str) -> str:
        """The account's username changed to ``typed`` (``normal_username``), the one before released: ``changed``,
        ``same``, ``invalid`` (not a username's shape), ``reserved``, ``taken`` or ``gone`` (no account)."""
        new = normal_username(typed)
        if new in RESERVED:
            return "reserved"
        if not valid_username(new):
            return "invalid"
        for _ in range(4):
            found = self.ensure_username(account)
            if not found:
                return "gone"
            old = found["username"]
            if new == old:
                return "same"
            live, held = self._holder(f"username:{new}")
            if live and held != account:
                return "taken"
            if self._transact([
                self._put({"id": f"username:{new}", "account": account}, held),
                {"Delete": {"TableName": self.identities.name, "Key": item({"id": f"username:{old}"}),
                            "ConditionExpression": "#account = :me", "ExpressionAttributeNames": {"#account": "account"},
                            "ExpressionAttributeValues": item({":me": account})}},
                self._update(account, "SET #username = :new", {"#username": "username"}, {":new": new, ":old": old},
                             f"{_LIVE} AND #username = :old"),
            ]):
                return "changed"
        return "taken"

    def set_name(self, account: str, typed: str) -> str | None:
        """The account's name set by the person (a sign-in never changes it after): the name kept, or None where it is
        too long or there is no account."""
        kept = normal_name(typed)
        if kept is None:
            return None
        done = self.accounts.update({"id": account}, "SET #name = :name, #set = :yes",
                                    {"#name": "name", "#set": "name_set", **_LIVE_NAMES}, {":name": kept, ":yes": True},
                                    condition=_LIVE)
        return kept if done is not None else None

    # --- sign-in methods -----------------------------------------------------------------------------------------

    def methods(self, account: str) -> list[dict[str, Any]]:
        """The identities the account signs in with, in the order they were first used: each one's ``id``
        (``method_id``), ``key``, ``provider``, ``email``, ``addresses``, ``login``, ``created`` and ``used``."""
        found = self.account(account)
        if not found:
            return []
        listed = []
        for key in dict.fromkeys(found.get("keys") or []):
            if not key.startswith("identity:"):
                continue
            held = self.identities.get(id=key)
            if not held or held.get("account") != account:
                continue
            listed.append({"id": method_id(key), "key": key, "provider": held.get("provider") or key.split(":")[1],
                           "email": held.get("email") or "",
                           "addresses": held.get("addresses") or ([held["email"]] if held.get("email") else []),
                           "login": held.get("login") or "", "created": held.get("created") or "",
                           "used": held.get("used") or ""})
        return listed

    def addresses(self, account: str) -> list[str]:
        """The addresses the account holds: its own, then those its methods claimed."""
        found = self.account(account)
        if not found:
            return []
        claimed = [key[len("address:"):] for key in found.get("keys") or [] if key.startswith("address:")]
        return list(dict.fromkeys([found["email"], *claimed]))

    def connect(self, account: str, identity: Identity) -> tuple[str, str]:
        """``identity`` joined to ``account``, the account signed in, as a second way to sign in to it: ``connected``,
        ``already`` (it signs in here), ``elsewhere`` (it signs in to another account), ``address`` (an address of it,
        given beside, is another account's: a sign-in with it would join that one) or ``gone`` (no account). Nothing
        changes but where it says ``connected``."""
        addresses, now = identity.addresses(), stamp(self.clock())
        for _ in range(4):
            if not self.account(account):
                return "gone", ""
            known = self.identities.get(id=identity.key)
            if known and self.account(known["account"]):
                return ("already" if known["account"] == account else "elsewhere"), ""
            for address in addresses:
                live, held = self._holder(f"address:{address}")
                if live and held != account:
                    return "address", address
            if known:  # its account was deleted: the identity is new again
                self.identities.delete({"id": identity.key}, "#account = :gone", {"#account": "account"},
                                       {":gone": known["account"]})
            if self._join(account, identity, addresses, now):
                self._claim(account, addresses)
                self._named(account, identity.name)
                return "connected", ""
        return "gone", ""

    def removal(self, account: str, method: str) -> dict[str, Any] | None:
        """What removing the sign-in method ``method`` (``method_id``) would do: the ``method``, whether it is the
        account's ``last``, the addresses it alone vouched for that the account would let go of (``released``), and
        those it vouches for that the account keeps (``kept``: a sign-in with it joins this account again by them);
        None where the account has no such method."""
        found = self.account(account)
        listed = self.methods(account)
        chosen = next((each for each in listed if each["id"] == method), None)
        if not found or not chosen:
            return None
        vouched = {address for each in listed if each is not chosen for address in each["addresses"]}
        keys = list(found.get("keys") or [])
        released = [address for address in chosen["addresses"] if address != found["email"]
                    and address not in vouched and f"address:{address}" in keys]
        held = set(self.addresses(account))
        return {"method": chosen, "last": len(listed) < 2, "released": released, "keys": keys,
                "rest": [each for each in listed if each is not chosen],
                "kept": [address for address in chosen["addresses"] if address in held and address not in released]}

    def remove(self, account: str, method: str) -> tuple[str, list[str]]:
        """The sign-in method ``method`` (``method_id``) removed from ``account``, and the addresses that it alone
        vouched for released (see the module): ``removed`` with them, ``last`` (the account's one way to sign in is
        kept) or ``gone`` (no such method here)."""
        for _ in range(4):
            planned = self.removal(account, method)
            if planned is None:
                return "gone", []
            if planned["last"]:
                return "last", []
            keys, released = planned["keys"], planned["released"]
            gone = {planned["method"]["key"], *(f"address:{address}" for address in released)}
            providers = list(dict.fromkeys(each["provider"] for each in planned["rest"]))
            if not self._transact([
                self._update(account, "SET #keys = :keys, #identities = :providers",
                             {"#keys": "keys", "#identities": "identities"},
                             {":keys": [key for key in keys if key not in gone], ":providers": providers, ":old": keys},
                             f"{_LIVE} AND #keys = :old"),
                {"Delete": {"TableName": self.identities.name, "Key": item({"id": planned["method"]["key"]}),
                            "ConditionExpression": "#account = :me", "ExpressionAttributeNames": {"#account": "account"},
                            "ExpressionAttributeValues": item({":me": account})}},
            ]):
                continue  # the account changed meanwhile: plan again
            for address in released:
                self.identities.delete({"id": f"address:{address}"}, "#account = :me", {"#account": "account"},
                                       {":me": account})
            return "removed", released
        return "gone", []
