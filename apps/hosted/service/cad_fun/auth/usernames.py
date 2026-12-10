"""An account's username: what one is, and the ones an account is offered when it is made.

A username is 3 to 30 characters of ``a-z``, ``0-9`` and ``-``, beginning and ending with a letter or a digit, with no
two hyphens together, and none of the names the service keeps (``RESERVED``: its routes, the site's top-level pages,
and the words that would read as the service's own). Every account has one, unique: the identities table's item
``username:<name>`` names the account that holds it, written under a condition no other account's write can pass, in
the same transaction as the account's own ``username`` (``accounts.py``). It is made with no step of the person's: from
the GitHub login where GitHub made the account, else from the name, else from the address's part before the ``@``
(``candidates``); taken, it gains a suffix (``-2`` to ``-9``, then four random digits).
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from collections.abc import Iterator

__all__ = ["MAXIMUM", "MINIMUM", "RESERVED", "candidates", "normal_username", "slug", "valid_username"]

MINIMUM, MAXIMUM = 3, 30
_SHAPE = re.compile(r"[a-z0-9](?:[a-z0-9]|-(?=[a-z0-9]))*")

# The service's routes and the site's top-level pages (a username may one day be an address of the site's), and the
# words that would read as the service speaking.
RESERVED = frozenset("""
    about abuse acceptable-use account accounts admin administrator agent agents anonymous api app apps assets auth
    billing blog brand cad cad-fun cadfun callback connect contact dashboard default delete device docs docs-md download
    downloads edit email everyone explore favicon guide help hero home icon install landing legal llms login logout mail
    manage mcp me new news nobody null oauth official operator owner p pages pricing privacy privacy-policy profile
    public report root rules screenshots search security settings share shared shop signin signout signup site
    site-missing sitemap staff starred status support system team terms terms-of-service text-to-cad texttocad tokens
    undefined user username users v1 v2 well-known www
""".split())


def valid_username(name: str) -> bool:
    """Whether ``name`` may be a username: its shape, its length, and not one the service keeps."""
    return MINIMUM <= len(name) <= MAXIMUM and _SHAPE.fullmatch(name) is not None and name not in RESERVED


def normal_username(typed: str) -> str:
    """A username as a person types it, as it is kept: trimmed, a leading ``@`` dropped, lowercased."""
    return typed.strip().removeprefix("@").lower()


def slug(text: str) -> str:
    """``text`` in a username's alphabet: its letters without their accents, lowercased, every run of anything else
    one hyphen, none at either end, cut to the longest a username is."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:MAXIMUM].rstrip("-")


def _base(text: str) -> str | None:
    made = slug(text)
    return made if valid_username(made) else None


def candidates(*, login: str = "", name: str = "", email: str = "") -> Iterator[str]:
    """The usernames an account is offered, in order, until one is free: the first of its sources that makes a username
    (the GitHub login, the name, the address's part before the ``@`` and before any ``+``; else ``user``) as it is,
    then with ``-2`` to ``-9``, then with four random digits, for good."""
    local = email.partition("@")[0].partition("+")[0]
    base = _base(login) or _base(name) or _base(local) or "user"
    yield base
    for number in range(2, 10):
        yield f"{base[:MAXIMUM - 2].rstrip('-')}-{number}"
    while True:
        yield f"{base[:MAXIMUM - 5].rstrip('-')}-{secrets.randbelow(10_000):04d}"
