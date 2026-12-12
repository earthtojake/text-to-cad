"""The device flow (RFC 8628), which ``cad login`` signs in by.

* ``POST /oauth/device`` (``client_id=cad-cli``, ``scope``): a flow, kept for its 10 minutes under its device code's
  SHA-256 (the code itself only the computer holds), and its user code's record pointing at it. Beside them, for those
  10 minutes alone (``device-asked:<user code>``, deleted with the answer), what the page shows of the computer that
  asked: the name it gave itself and its program's (``device_name`` and ``client``, both optional, each cut to 64
  characters), and the address the request came from.
* ``GET /device[?code=...]``, behind the session: the code, that computer, how long ago it asked, and "Sign in to
  the CLI? Approve / Cancel", over the account it would sign in; ``POST /device`` records the answer.
* The device grant of ``POST /oauth/token``: ``authorization_pending`` until the person answers, ``slow_down`` for an
  ask sooner than the interval (which grows by 5 seconds), ``access_denied``, ``expired_token``; once allowed, the
  tokens, made at that ask and never kept: a new grant of ``cad-cli`` and its first pair, the code grant's answer, for
  the API's resource. A flow answers with tokens once. Each computer signed in keeps a grant of its own.

Every write of a flow is conditional on the state it was read in (``Kv.put_if``, its ``state`` kept beside it): a
poll that read "pending" just before the person answered writes nothing over the answer (it reads the flow again),
an answer is written only over a flow still pending, and of two polls that read "allowed" only the one whose
conditional delete takes the flow issues tokens.
"""

from __future__ import annotations

import math
import re
import secrets
import time
import unicodedata
from collections.abc import Callable
from typing import Any

from .basics import client_key, secret, sha256
from .provider import CLI, Provider, Site, scopes_of
from .store import Kv

__all__ = ["DEVICE_SECONDS", "INTERVAL_SECONDS", "Devices", "normal_code"]

DEVICE_SECONDS = 600
INTERVAL_SECONDS = 5
# What a slow_down adds to the interval (RFC 8628 3.5).
_SLOWER_SECONDS = 5
# The letters of a user code: consonants of no confusable shape, so a code spells no word (RFC 8628 6.1).
_LETTERS = "BCDFGHJKLMNPQRSTVWXZ"
# The most of a text a computer sends that is kept and shown.
SHOWN_CHARACTERS = 64


def _shown(text: str | None) -> str | None:
    """A text a computer sent, as it is kept and shown: one line, its control and formatting characters (those that
    could break or reorder the page's line) taken out, ``SHOWN_CHARACTERS`` at most; None for none."""
    line = "".join(" " if unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp") else char for char in text or "")
    line = re.sub(r"\s+", " ", line).strip()
    return line[:SHOWN_CHARACTERS].strip() or None


def _user_code() -> str:
    letters = [_LETTERS[byte % len(_LETTERS)] for byte in secrets.token_bytes(8)]
    return f"{''.join(letters[:4])}-{''.join(letters[4:])}"


def normal_code(typed: str) -> str | None:
    """A code as a person typed it, in the form the service writes it (``WDJB-MJHT``); None for what is none."""
    letters = re.sub(r"[^A-Z]", "", typed.upper())
    if len(letters) != 8 or any(letter not in _LETTERS for letter in letters):
        return None
    return f"{letters[:4]}-{letters[4:]}"


class Devices:
    """The device flows, kept beside the authorization server's records (``Kv``)."""

    def __init__(self, kv: Kv, provider: Provider, *, clock: Callable[[], float] = time.time) -> None:
        self.kv, self.provider, self.clock = kv, provider, clock

    def _keep(self, digest: str, flow: dict[str, Any], held: str | None) -> bool:
        """Keeps a flow until a while after it expires, so an ask past its end is told so rather than that it is
        unknown, only over the flow in the state ``held`` (None: a new one): whether it was kept."""
        return self.kv.put_if(f"device:{digest}", flow, held, until=math.ceil(flow["expires"] / 1000) + 300)

    def start(self, site: Site, request: Any, form: dict[str, str]) -> tuple[int, dict[str, Any]]:
        """``POST /oauth/device``, once the client and the rate are allowed: the flow's answer."""
        scope = scopes_of(form.get("scope"))
        code, user_code = secret(), _user_code()
        digest = sha256(code)
        now = self.clock() * 1000
        self._keep(digest, {"user_code": user_code, "scope": scope, "expires": now + DEVICE_SECONDS * 1000,
                            "asked": 0, "interval": INTERVAL_SECONDS, "state": "pending"}, None)
        self.kv.put(f"device-user:{user_code}", digest, ttl=DEVICE_SECONDS)
        address = (request.header("x-viewer-address") or request.header("x-cad-source-ip")).strip()
        asked = {"machine": _shown(form.get("device_name")), "program": _shown(form.get("client")),
                 "from": address if client_key(address) != "unknown" else None}
        self.kv.put(f"device-asked:{user_code}", {key: value for key, value in asked.items() if value},
                    ttl=DEVICE_SECONDS)
        return 200, {"device_code": code, "user_code": user_code, "verification_uri": f"{site.origin}/device",
                     "verification_uri_complete": f"{site.origin}/device?code={user_code}",
                     "expires_in": DEVICE_SECONDS, "interval": INTERVAL_SECONDS}

    def poll(self, site: Site, form: dict[str, str]) -> tuple[int, dict[str, Any]]:
        """The device grant of ``POST /oauth/token``: the status and the answer."""
        if form.get("client_id") != CLI:
            return 401, _error("invalid_client", f"Only {CLI} signs in by a device code.")
        code = form.get("device_code") or ""
        digest = sha256(code)
        for _turn in range(3):
            flow = self.kv.get(f"device:{digest}") if code else None
            if not flow:
                return 400, _error("invalid_grant", "No sign-in has this device code.")
            now = self.clock() * 1000
            if flow["expires"] <= now:
                self.kv.delete(f"device:{digest}")
                return 400, _error("expired_token", "The code expired before it was allowed: sign in again.")
            if flow["state"] == "denied":
                self.kv.delete(f"device:{digest}")
                return 400, _error("access_denied", "The sign-in was denied.")
            if flow["state"] != "pending":
                break
            # A second of slack: two asks an interval apart may arrive a little closer.
            soon = now - flow["asked"] < (flow["interval"] - 1) * 1000
            slower = {**flow, "asked": now, "interval": flow["interval"] + (_SLOWER_SECONDS if soon else 0)}
            if not self._keep(digest, slower, "pending"):
                continue  # answered since it was read: read it again
            if soon:
                return 400, _error("slow_down", f"Ask at most every {flow['interval'] + _SLOWER_SECONDS} seconds.")
            return 400, _error("authorization_pending", "The sign-in waits for its person.")
        else:
            return 400, _error("authorization_pending", "The sign-in waits for its person.")
        # Allowed: the flow answers once, with tokens made now (none for an account deleted since it was allowed),
        # by the one ask whose delete takes it.
        if not self.kv.delete_if(f"device:{digest}", "allowed"):
            return 400, _error("invalid_grant", "No sign-in has this device code.")
        if not self.provider.live(flow["account"]):
            return 400, _error("access_denied", "The account no longer exists: sign in again.")
        return 200, self.provider.issue(site, CLI, flow["account"], flow["scope"], site.api_resource,
                                        {"via": "device"})

    def waiting(self, typed: str) -> tuple[str, dict[str, Any]] | None:
        """The flow a user code names, still waiting for its person: its key and itself."""
        code = normal_code(typed)
        digest = self.kv.get(f"device-user:{code}") if code else None
        flow = self.kv.get(f"device:{digest}") if digest else None
        if digest and flow and flow["state"] == "pending" and flow["expires"] > self.clock() * 1000:
            return digest, flow
        return None

    def asked(self, user_code: str) -> dict[str, str]:
        return self.kv.get(f"device-asked:{user_code}") or {}

    def answer(self, digest: str, flow: dict[str, Any], account: str | None) -> bool:
        """The person's answer: allowed for ``account``, or denied (None), written only over the flow still pending;
        whether it was."""
        kept = self._keep(digest, {**flow, "state": "allowed" if account else "denied",
                                   **({"account": account} if account else {})}, "pending")
        self.kv.delete(f"device-user:{flow['user_code']}")
        self.kv.delete(f"device-asked:{flow['user_code']}")
        return kept


def _error(code: str, description: str) -> dict[str, str]:
    """The OAuth error answer of the token endpoint."""
    return {"error": code, "error_description": description}
