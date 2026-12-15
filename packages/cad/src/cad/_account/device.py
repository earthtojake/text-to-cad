"""The device flow (RFC 8628), which ``cad login`` signs in by, and the token endpoint's other two grants.

``start`` asks the remote for a code (``POST /oauth/device``), saying which computer and which cad ask, so the page
that approves the sign-in can show the person what they would sign in; the person opens that page, signs in and
allows it; the command asks for the tokens (``POST /oauth/token``, the device grant) every ``interval`` seconds, five more after each
``slow_down``, until they come, the person denies it (``Denied``) or the code expires (``Expired``). ``refresh``
trades a refresh token for a new pair (``invalid_grant``: None); ``revoke`` ends one (RFC 7009). The client is
``cad-cli``, the remote's registered public client.
"""

from __future__ import annotations

import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from cad._account.client import Answer, Unreachable, call
from cad._account.tokens import Tokens, seconds, stamp

CLIENT = "cad-cli"
SCOPE = "cad:read cad:build"
GRANT = "urn:ietf:params:oauth:grant-type:device_code"
# The seconds a ``slow_down`` adds to the interval between asks.
SLOW_DOWN = 5.0
# The most characters of this computer's name a sign-in sends.
NAMED = 64


class Denied(Exception):
    """The person denied the sign-in on the remote's page."""


class Expired(Exception):
    """The code expired before the person allowed it."""


class Refused(Exception):
    """The remote answered the flow with something it does not say: its words."""


@dataclass(frozen=True)
class Pending:
    """A device flow started: the code the remote waits on, what the person enters and where, and until when."""

    device_code: str
    user_code: str
    url: str
    complete: str
    expires: float
    interval: float

    def kept(self) -> dict[str, Any]:
        return {"device_code": self.device_code, "user_code": self.user_code, "url": self.url,
                "complete": self.complete, "expires": stamp(self.expires), "interval": self.interval}

    @classmethod
    def read(cls, value: Any) -> Pending | None:
        if not isinstance(value, dict):
            return None
        expires = seconds(value.get("expires"))
        texts = [value.get(key) for key in ("device_code", "user_code", "url", "complete")]
        interval = value.get("interval")
        if expires is None or not all(isinstance(text, str) and text for text in texts) \
                or not isinstance(interval, (int, float)) or isinstance(interval, bool):
            return None
        return cls(*texts, expires=expires, interval=float(interval))  # type: ignore[arg-type]

    def said(self) -> dict[str, str]:
        """What a person needs: the page to open with the code in it, the code, and when it expires."""
        return {"url": self.complete, "code": self.user_code, "expires": stamp(self.expires)}


def _refused(answer: Answer, what: str) -> Refused:
    body = answer.body or {}
    words = body.get("error_description") or body.get("hint") or body.get("error") or f"HTTP {answer.status}"
    return Refused(f"the remote refused {what}: {words}")


def asking() -> dict[str, str]:
    """What a sign-in says of who asks, for the page that approves it to show: this computer's name
    (``device_name``, left out where the system gives none) and this program (``client``: ``cad`` and its version).
    The remote keeps both only while the code waits."""
    import cad

    said = {"client": f"cad {cad.__version__}"}
    try:
        name = " ".join(socket.gethostname().split())[:NAMED]
    except (OSError, UnicodeError):
        name = ""
    if name:
        said["device_name"] = name
    return said


def start(origin: str, *, now: Callable[[], float] = time.time) -> Pending:
    """A new device flow: its code, from the remote."""
    answer = call(origin, "POST", "/oauth/device", form={"client_id": CLIENT, "scope": SCOPE, **asking()})
    body = answer.body or {}
    if answer.status != 200:
        raise _refused(answer, "to start a sign-in")
    try:
        lifetime = float(body["expires_in"])
        interval = float(body.get("interval", 5))
        found = Pending(str(body["device_code"]), str(body["user_code"]), str(body["verification_uri"]),
                        str(body.get("verification_uri_complete") or body["verification_uri"]),
                        now() + lifetime, max(0.0, interval))
    except (KeyError, TypeError, ValueError):
        raise Refused("the remote's answer to a sign-in names no code") from None
    return found


def _tokens(body: dict[str, Any] | None, now: float) -> Tokens:
    try:
        return Tokens(str(body["access_token"]), now + float(body["expires_in"]),  # type: ignore[index]
                      str(body["refresh_token"]))  # type: ignore[index]
    except (KeyError, TypeError, ValueError):
        raise Refused("the remote's tokens came without an access token, its lifetime or a refresh token") from None


def poll(origin: str, flow: Pending, *, now: Callable[[], float] = time.time) -> Tokens | str:
    """One ask for the tokens of ``flow``: the tokens, or ``"authorization_pending"`` or ``"slow_down"``. Raises
    ``Denied`` or ``Expired``."""
    answer = call(origin, "POST", "/oauth/token",
                  form={"grant_type": GRANT, "device_code": flow.device_code, "client_id": CLIENT})
    if answer.status == 200:
        return _tokens(answer.body, now())
    error = (answer.body or {}).get("error")
    if answer.status == 400 and error in ("authorization_pending", "slow_down"):
        return str(error)
    if answer.status == 400 and error == "access_denied":
        raise Denied()
    if answer.status == 400 and error == "expired_token":
        raise Expired()
    raise _refused(answer, "the sign-in")


def wait(origin: str, flow: Pending, *, sleep: Callable[[float], None] = time.sleep,
         now: Callable[[], float] = time.time) -> Tokens:
    """Ask for ``flow``'s tokens until they come: every ``interval`` seconds, ``SLOW_DOWN`` more after each
    ``slow_down``. Raises ``Denied``, or ``Expired`` once the code's time is out."""
    interval = flow.interval
    while True:
        if now() >= flow.expires:
            raise Expired()
        found = poll(origin, flow, now=now)
        if isinstance(found, Tokens):
            return found
        if found == "slow_down":
            interval += SLOW_DOWN
        sleep(min(interval, max(0.0, flow.expires - now())))


def refresh(origin: str, token: str, *, timeout: float | None = None,
            now: Callable[[], float] = time.time) -> Tokens | None:
    """A new pair for a refresh token; None where the remote no longer takes it (revoked, or expired)."""
    answer = call(origin, "POST", "/oauth/token", timeout=timeout,
                  form={"grant_type": "refresh_token", "refresh_token": token, "client_id": CLIENT})
    if answer.status == 200:
        return _tokens(answer.body, now())
    if answer.status in (400, 401) and (answer.body or {}).get("error") in ("invalid_grant", "invalid_token",
                                                                            "unauthorized"):
        return None
    raise _refused(answer, "to refresh the sign-in")


def revoke(origin: str, token: str) -> bool:
    """End a refresh token on the remote: whether it answered."""
    try:
        return call(origin, "POST", "/oauth/revoke", form={"token": token, "client_id": CLIENT}).status == 200
    except Unreachable:
        return False
