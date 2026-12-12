"""Send feedback: a person's report, from a page's feedback dialog to the API (``cad._state.services``: its
``/feedback``).

A page cannot reach the API itself (the CAD app's page is in a frame whose policy reaches only its service), so it
posts the report to the service that serves it (``POST /api/feedback``, every backend's route: ``app``), which
forwards it. The page sends what the person wrote and chose: the kind, the message, an email for a reply, the
screenshots they added (each made afresh in the page, so nothing of the file it came from goes with it), its
language and, for a bug, the error card it came from (its paths already written as the file's name). The service
adds what it knows and the page does not (``context``, from its backend: ``backend.Feedback.context``): where the
report comes from (``source``: the viewer's page or the CAD app's), and where it knows them the release it runs, the
platform and the agent app, which it answers at ``GET /api/feedback`` too, so the dialog shows it before the person
sends it. The person leaves those out with ``include_context: false``: then only ``source`` goes with what they
wrote.

Pressing Send is the person's consent: a report goes whatever the telemetry setting says, and nothing else goes
with it. It is the one request a page makes its service wait on the network for, a person's by name (law 17):
``TIMEOUT_SECONDS`` at most (``SCREENSHOTS_TIMEOUT_SECONDS`` with screenshots, or less where the backend is held to
less: ``backend.Feedback.seconds``), and the API's answer goes back to the page as it came (``201 {"id"}``,
``400 {"error"}``, ``413``, ``429`` with its ``Retry-After``, ``503``); no answer at all is ``502 {"error":
"unreachable"}``. Nothing is kept: a report that could not be sent is the page's to send again. It goes to the
API the backend names (``backend.Feedback.address``): a computer's is ours, or ``CAD_API_URL``'s (a test's
receiver); the hosted service's is its stack's setting, and without one it offers no feedback at all.

The standard library alone, beside the address of the API (``cad._state.services``), read as a report is sent.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from typing import Any

SCHEMA = 1
KINDS = frozenset({"bug", "idea", "other"})
# What a page sends. The rest of a report is the service's to say: a page that names it is refused.
PAGE_FIELDS = frozenset({"kind", "message", "email", "language", "alert", "screenshots", "include_context"})
ALERT_FIELDS = frozenset({"title", "message", "reason", "details", "file"})
# The person's own screenshots, any kind of report's: at most three, each an image of one of these types, its bytes
# standard base64 with no ``data:`` prefix.
SCREENSHOT_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
MAX_SCREENSHOTS = 3
# What can arrive, from the one ceiling a report meets on its way: on AWS a request reaches its function inside the
# invocation's event, at most 6 MB (Lambda's payload; the hosted service's function and the API's alike), a JSON body in
# it as text. The event's own wrapping (the request's headers, its address, the route's context) is given 64 KiB, and
# what this service adds to a report (``source``, ``version``, ``platform``, ``app``, ``schema``) 1 KiB, so the API
# takes whatever a service here sends on: a page's body is at most 6,000,000 - 65,536 - 1,024 = 5,933,440 bytes
# (``MAX_BODY_BYTES``), 413 past it in the service's own words, before anything is sent on. Of that, the text of a
# report at its longest is about 25,500 characters (a message of 5000, an alert's 20,455, an email's 254 and the short
# fields), 3 bytes each at most in UTF-8: 96 KiB is given it. The rest is screenshots, base64 being 4/3 of their bytes:
# (5,933,440 - 98,304) * 3 / 4 = 4,376,352 bytes decoded (``MAX_SCREENSHOT_BYTES``), which one may take whole, the
# body's ceiling holding them together. A page holds itself to less: 4 MiB together, a third of it each
# (``packages/ui/src/feedback/screenshots.ts``); the API's ceilings are these without this service's 1 KiB
# (``apps/api/src/feedback.mjs``).
LAMBDA_REQUEST_BYTES = 6_000_000
EVENT_BYTES = 64 * 1024
ADDED_BYTES = 1024
TEXT_BYTES = 96 * 1024
MAX_BODY_BYTES = LAMBDA_REQUEST_BYTES - EVENT_BYTES - ADDED_BYTES
MAX_SCREENSHOT_BYTES = (MAX_BODY_BYTES - TEXT_BYTES) * 3 // 4
# How long the API is waited on: longer for a report that carries screenshots up.
TIMEOUT_SECONDS = 10
SCREENSHOTS_TIMEOUT_SECONDS = 30
# An agent app as the API takes it, and as telemetry names it (``cad._telemetry.recorder``).
_APP = re.compile(r"[a-z0-9][a-z0-9._-]{0,39}")
_SHAPE = ('a report is {"kind": "bug" | "idea" | "other", "message" (optional where "alert" is given), "email"?, "language"?, "alert"? (a bug\'s: '
          '{"title", "message"?, "reason"?, "details"?, "file"?}), "screenshots"? (at most 3 {"type": "image/png" | '
          '"image/jpeg" | "image/webp", "data": base64}), "include_context": true or false}')


class TooLarge(ValueError):
    """A screenshot past ``MAX_SCREENSHOT_BYTES``: answered 413, before anything is sent on."""


def context(*, source: str, version: str = "", platform: str = "", app: str | None = None) -> dict[str, str]:
    """What a service adds to a report: ``source`` (``viewer``, the viewer's page, or ``app``, the CAD app's) and,
    where known, ``version``, ``platform`` and ``app``. An app detected as none (``unknown``), or one the API would
    not take, is not named."""
    found = {"source": source, "version": version, "platform": platform,
             "app": app if app and app != "unknown" and _APP.fullmatch(app) else ""}
    return {name: value for name, value in found.items() if value}


def report(payload: Any, added: dict[str, str]) -> dict[str, Any]:
    """The API's report from a page's ``payload``: its fields checked by kind and shape (``ValueError`` names what a
    report is; its message may be empty or left out only where it carries a bug's ``alert``, and is then sent as
    none), with what the service adds (``context``) beside them -- its ``source`` always, the rest unless the page
    left them out (``include_context: false``). Lengths are the API's to check: it answers a report too long with a
    400 the page shows."""
    if type(payload) is not dict or not set(payload) <= PAGE_FIELDS:
        raise ValueError(_SHAPE)
    kind, message, included = payload.get("kind"), payload.get("message"), payload.get("include_context")
    if kind not in KINDS or (message is not None and not isinstance(message, str)) or type(included) is not bool:
        raise ValueError(_SHAPE)
    # What the person wrote, required but where the report carries its error card, which is then the report: none,
    # or only spaces, then goes as no message at all.
    written = message if message and message.strip() else None
    if written is None and payload.get("alert") is None:
        raise ValueError(f"a report says something: its message, or a bug's alert. {_SHAPE}")
    sent: dict[str, Any] = {"schema": SCHEMA, "kind": kind, **({"message": written} if written else {}), "source": added["source"]}
    for name in ("email", "language"):
        value = payload.get(name)
        if value is not None and not isinstance(value, str):
            raise ValueError(_SHAPE)
        if value and value.strip():
            sent[name] = value.strip()
    alert = payload.get("alert")
    if alert is not None:
        if kind != "bug" or type(alert) is not dict or not set(alert) <= ALERT_FIELDS \
                or not isinstance(alert.get("title"), str) or not all(isinstance(value, str) for value in alert.values()):
            raise ValueError(_SHAPE)
        sent["alert"] = {name: value for name, value in alert.items() if value or name == "title"}
    screenshots = payload.get("screenshots")
    if screenshots is not None:
        sent["screenshots"] = _screenshots(screenshots)
    if included:
        sent.update({name: value for name, value in added.items() if name != "source"})
    return sent


def _screenshots(screenshots: Any) -> list[dict[str, str]]:
    """The page's screenshots, as they came, once each is checked: its type, that its data is base64, and its size
    (``TooLarge`` past ``MAX_SCREENSHOT_BYTES``). Nothing of an image is read or changed: the page made each one
    afresh from what the person added, which drops what the file said of where it was taken."""
    if type(screenshots) is not list or len(screenshots) > MAX_SCREENSHOTS:
        raise ValueError(_SHAPE)
    for shot in screenshots:
        if type(shot) is not dict or set(shot) != {"type", "data"} or shot["type"] not in SCREENSHOT_TYPES \
                or not isinstance(shot["data"], str) or not shot["data"]:
            raise ValueError(_SHAPE)
        # Its decoded size from its length, before anything is decoded: a screenshot too large is refused unread.
        if len(shot["data"]) // 4 * 3 - shot["data"].count("=", -2) > MAX_SCREENSHOT_BYTES:
            raise TooLarge(f"a screenshot is over {MAX_SCREENSHOT_BYTES} bytes")
        try:
            base64.b64decode(shot["data"], validate=True)
        except (ValueError, binascii.Error):
            raise ValueError(f"a screenshot's data is not base64: {_SHAPE}") from None
    return screenshots


def send(sent: dict[str, Any], most: float = SCREENSHOTS_TIMEOUT_SECONDS,
         to: str | None = None) -> tuple[int, dict[str, Any], list[tuple[str, str]]]:
    """``sent`` posted to the API whose base is ``to`` (a backend's ``Feedback.address``; None: ours, or
    ``CAD_API_URL``'s, ``cad._state.services``): its status, its JSON (``{"error": "HTTP <status>"}`` where it answered none)
    and the headers the page reads (``Retry-After``). Waits ``TIMEOUT_SECONDS`` at most, ``most`` for one with
    screenshots (``SCREENSHOTS_TIMEOUT_SECONDS``, or what the backend is held to), and never longer than ``most``;
    no answer is ``502 {"error": "unreachable"}``."""
    import urllib.error
    import urllib.request

    from cad._state.services import api_url

    data = json.dumps(sent, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    base = (to or api_url()).rstrip("/")
    request = urllib.request.Request(f"{base}/feedback", data=data, method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "cad"})
    try:
        try:
            wait = most if sent.get("screenshots") else min(TIMEOUT_SECONDS, most)
            with urllib.request.urlopen(request, timeout=wait) as response:  # noqa: S310 - http(s) only (`api_url`, a backend's address)
                return _answer(response.status, response.read(), response.headers)
        except urllib.error.HTTPError as refusal:
            with refusal:
                return _answer(refusal.code, refusal.read(), refusal.headers)
    except (OSError, ValueError):  # offline, refused, timed out, or an answer cut off
        return 502, {"error": "unreachable"}, []


def _answer(status: int, body: bytes, headers: Any) -> tuple[int, dict[str, Any], list[tuple[str, str]]]:
    try:
        payload = json.loads(body or b"null")
    except ValueError:
        payload = None
    if type(payload) is not dict:
        payload = {"error": f"HTTP {status}"}
    wait = headers.get("Retry-After") if headers is not None else None
    return status, payload, [("retry-after", str(wait))] if wait else []
