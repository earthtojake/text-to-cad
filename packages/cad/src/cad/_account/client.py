"""The remote's ``/v1`` client: who a command is signed in as, and its requests.

- **The credential**: ``CAD_TOKEN`` where the environment holds one, never refreshed; else the sign-in kept for the
  remote (``tokens``), its access token refreshed first where it expires within ``MARGIN`` seconds, under the state
  folder's lock, the rotated pair written back. A refused refresh removes the sign-in; either way, with none the
  command fails ``signin_required`` (exit 2), naming ``cad login`` -- or, for a refused ``CAD_TOKEN``, the account page
  that makes a new one.
- **A request** (``call``): JSON, a form or bytes (a push's packs) out and JSON in, a 429 waited out by its
  ``Retry-After``, a connection that cannot be made ``Unreachable`` in one line naming the remote's host. A request a sign-in's access
  token is refused for (401) is made once more after a refresh.
- **``cad status``'s account** (``summary``): who is signed in, read from ``account.json`` alone, and the account's
  usage, asked of the remote within 2 seconds at most.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode, urlsplit

from cad._account import tokens as kept
from cad._cli.errors import Failure

# A 429's waits for one request: each its ``Retry-After`` (``WAIT`` where it names none), of ``LONGEST_WAIT`` at most.
WAITS = 10
WAIT = 5.0
LONGEST_WAIT = 120.0
# How long one request may take.
TIMEOUT_SECONDS = 30.0
# The most of an answer read: every answer of the routes this client asks is a small JSON object.
ANSWER_BYTES = 1024 * 1024
# An access token that expires within this many seconds is refreshed before it is used.
MARGIN = 60.0
# How long ``cad status`` waits on the remote.
STATUS_SECONDS = 2.0


class Unreachable(Exception):
    """The remote could not be reached, or something other than it answered: its one line."""


@dataclass(frozen=True)
class Answer:
    status: int
    body: dict[str, Any] | None
    headers: Any


def host(origin: str) -> str:
    """The remote's host as a person names it (``cad.fun``)."""
    return urlsplit(origin).netloc or origin


def _seconds(after: str | None) -> float:
    """A ``Retry-After``'s wait: its seconds, or until its HTTP date; ``WAIT`` where it names neither."""
    text = (after or "").strip()
    if text.isdigit():
        return float(text)
    from email.utils import parsedate_to_datetime

    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return WAIT
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def _once(origin: str, method: str, path: str, data: bytes | None, headers: dict[str, str],
          timeout: float) -> Answer:
    import http.client
    import urllib.error
    import urllib.request

    request = urllib.request.Request(origin + path, data=data, method=method, headers={"User-Agent": "cad", **headers})
    try:
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310 - http(s) only (``remote_url``)
                return Answer(answer.status, _parsed(answer.read(ANSWER_BYTES)), answer.headers)
        except urllib.error.HTTPError as refusal:
            return Answer(refusal.code, _parsed(refusal.read(ANSWER_BYTES)), refusal.headers)
    except TimeoutError:
        raise Unreachable(f"{host(origin)} did not answer within {timeout:g} seconds") from None
    except urllib.error.URLError as error:
        raise Unreachable(f"{host(origin)} could not be reached ({error.reason})") from None
    except (OSError, http.client.HTTPException) as error:
        raise Unreachable(f"{host(origin)} could not be reached ({type(error).__name__}: {error})") from None


def _parsed(raw: bytes) -> dict[str, Any] | None:
    try:
        found = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def call(origin: str, method: str, path: str, *, form: dict[str, str] | None = None, body: Any = None,
         data: bytes | None = None, headers: dict[str, str] | None = None, token: str | None = None,
         timeout: float | None = None, waits: int = WAITS, sleep: Callable[[float], None] = time.sleep) -> Answer:
    """One request of the remote, at ``<origin><path>``: a form (``form``), JSON (``body``) or bytes (``data``, with
    the ``headers`` that say them) sent, with ``token`` as its bearer; asked again after each 429's ``Retry-After``,
    ``waits`` times at most and never past ``LONGEST_WAIT``. A refusal whose answer is no JSON object, as a proxy's
    is, is ``Unreachable``."""
    headers = {"Accept": "application/json", **(headers or {})}
    if form is not None:
        data = urlencode(form).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body, separators=(",", ":")).encode("utf-8") if not isinstance(body, bytes) else body
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(waits + 1):
        answer = _once(origin, method, path, data, headers, TIMEOUT_SECONDS if timeout is None else timeout)
        wait = _seconds(answer.headers.get("Retry-After") if answer.headers is not None else None)
        if answer.status != 429 or attempt == waits or wait > LONGEST_WAIT:
            break
        sleep(wait)
    if answer.status >= 400 and answer.body is None:
        raise Unreachable(f"something other than the remote answered for {host(origin)} (HTTP {answer.status})")
    return answer


# ---- the credential --------------------------------------------------------------------------------------------


def signin_required(origin: str, words: str | None = None) -> Failure:
    """The failure of a command that needs the account and has none: exit 2, naming ``cad login``."""
    return Failure(words or f"sign in to {host(origin)} first: cad login", "signin_required",
                   next=["cad login"], user_action=True)


def token_refused(origin: str) -> Failure:
    return Failure(f"CAD_TOKEN was refused: make a new one at {origin}/account", "signin_required", user_action=True)


@dataclass(frozen=True)
class Credential:
    """What a request is made as: ``CAD_TOKEN`` (``kind`` ``"env"``) or a kept sign-in (its store)."""

    token: str
    kind: str


def _refreshed(origin: str, stale: str | None, timeout: float | None, now: Callable[[], float]) -> str:
    """The kept sign-in's access token, refreshed where it expires within ``MARGIN`` or is ``stale`` (one the remote
    refused), under the state folder's lock -- another process's refresh meanwhile is taken as it is. Raises the
    ``signin_required`` failure for no sign-in, or one whose refresh the remote refuses (it is removed)."""
    from cad._account import device
    from cad._state import file_lock

    folder = kept.folder()
    folder.mkdir(parents=True, exist_ok=True)
    with file_lock.state(folder):
        found = kept.load(origin)
        if found is None or found[2] is None:
            raise signin_required(origin)
        current = found[2]
        if current.access != stale and current.expires - MARGIN > now():
            return current.access
        fresh = device.refresh(origin, current.refresh, timeout=timeout, now=now)
        if fresh is None:
            kept.drop_tokens(origin)
            raise signin_required(origin, f"the sign-in to {host(origin)} has ended: cad login")
        try:
            kept.replace(origin, fresh)
        except OSError:
            pass  # used once all the same; the refresh token before it stays good until this pair's is used
        return fresh.access


def credential(origin: str, *, timeout: float | None = None, now: Callable[[], float] = time.time) -> Credential:
    """What a request to ``origin`` is made as (see the module)."""
    token = kept.env_token()
    if token:
        return Credential(token, "env")
    found = kept.load(origin)
    if found is None:
        raise signin_required(origin)
    return Credential(_refreshed(origin, None, timeout, now), found[1])


def request(method: str, path: str, *, origin: str | None = None, body: Any = None, data: bytes | None = None,
            headers: dict[str, str] | None = None, timeout: float | None = None,
            sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.time) -> Answer:
    """A request of the API as the signed-in account: ``path`` under ``<origin>/v1``, JSON (``body``) or bytes
    (``data``, with their ``headers``) sent (``call``)."""
    from cad._state.services import remote_url

    origin = origin or remote_url()
    given = credential(origin, timeout=timeout, now=now)
    sent = {"body": body, "data": data, "headers": headers, "timeout": timeout, "sleep": sleep}
    answer = call(origin, method, f"/v1{path}", token=given.token, **sent)
    if answer.status != 401:
        return answer
    if given.kind == "env":
        raise token_refused(origin)
    token = _refreshed(origin, given.token, timeout, now)
    answer = call(origin, method, f"/v1{path}", token=token, **sent)
    if answer.status == 401:
        kept.drop_tokens(origin)
        raise signin_required(origin, f"the sign-in to {host(origin)} has ended: cad login")
    return answer


def account(origin: str, token: str, *, timeout: float | None = None) -> dict[str, Any]:
    """``GET /v1/account`` as ``token``: the account and its usage. Raises ``Unreachable``, and the
    ``signin_required`` failure for a token the remote refuses."""
    answer = call(origin, "GET", "/v1/account", token=token, timeout=timeout)
    if answer.status == 401:
        raise token_refused(origin) if token == kept.env_token() else signin_required(origin)
    if answer.status != 200 or not isinstance((answer.body or {}).get("id"), str):
        raise Unreachable(f"{host(origin)} answered HTTP {answer.status} for the account")
    return answer.body  # type: ignore[return-value]


def via(found: dict[str, Any]) -> str | None:
    """How an account signs in, as ``GET /v1/account`` names it first."""
    identities = found.get("identities")
    return identities[0] if isinstance(identities, list) and identities and isinstance(identities[0], str) else None


# ---- cad status ------------------------------------------------------------------------------------------------


def summary(*, seconds: float = STATUS_SECONDS) -> tuple[dict[str, Any], str | None]:
    """``cad status``'s account: the remote, whether a sign-in is kept or ``CAD_TOKEN`` set, the account, its store,
    and its usage as the remote says it (``{"plan", "limits", "usage"}``; None where it was not read, beside why).
    Who is signed in is read from ``account.json``; the remote is asked within ``seconds`` at most, on a thread of its
    own, so a keychain or a network that hangs never holds the command. Never raises."""
    from cad._state.services import remote_url

    origin = remote_url()
    found: dict[str, Any] = {"remote": origin, "signedIn": False, "store": None, "usage": None}
    env = kept.env_token()
    if env:
        found.update(signedIn=True, store="env")
    else:
        record = kept.record(origin)
        person = record.get("account")
        if not isinstance(person, dict) or record.get("store") not in kept.STORES:
            return found, None
        found.update(signedIn=True, store=record["store"], id=person.get("id"), email=person.get("email"),
                     via=person.get("via"))
    asked: dict[str, Any] = {}
    started = time.monotonic()
    # The bound alone decides: each request's own timeout is well past it, so it never fires within the bound, and
    # an answer or a failure that came after the bound is said as no answer within it, however the threads ran.
    timeout = 2 * seconds + 1

    def ask() -> None:
        try:
            given = credential(origin, timeout=timeout)
            asked["account"] = account(origin, given.token, timeout=timeout)
        except Failure as failure:
            asked["why"] = str(failure)
        except Exception as error:  # noqa: BLE001 - said as usage not read, never as a failure of the command
            asked["why"] = str(error) or type(error).__name__
        asked["seconds"] = time.monotonic() - started

    thread = threading.Thread(target=ask, name="cad-status-account", daemon=True)
    thread.start()
    thread.join(seconds)
    took = asked.get("seconds")
    if took is None or took > seconds:
        return found, f"no answer in {seconds:g} s"
    if "account" not in asked:
        return found, asked["why"]
    remote = asked["account"]
    if env:
        found.update(id=remote.get("id"), email=remote.get("email"), via=via(remote))
    found["usage"] = {"plan": remote.get("plan"), "limits": remote.get("limits"), "usage": remote.get("usage")}
    return found, None
