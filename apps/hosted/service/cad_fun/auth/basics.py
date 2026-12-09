"""What every part of sign-in uses: random values and their digests, times as the tables keep them, the client a
request comes from, and the answers sign-in's routes give: JSON and its refusals (``{"error", "hint"}`` with the
word's status), redirects and pages, each with the headers every answer carries (``X-Robots-Tag``,
``Cache-Control: no-store`` unless it says otherwise).

Answers are written through the local service's ``Response`` (``cad/_viewer/response.py``), so sign-in's routes and
the API's share one adapter (``cad_fun.function``).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import ipaddress
import json
import re
import secrets
import string
import time
from collections.abc import Iterable
from typing import Any
from urllib.parse import parse_qsl, quote

__all__ = ["REFUSALS", "base64url", "challenge", "client_address", "client_key", "cookie", "escape", "fields",
           "form_pairs", "json_answer", "new_id", "next_path", "origin_of", "page", "random_string", "redirect",
           "refuse", "said_length", "same", "same_origin", "secret", "send", "sha256", "signing_in", "stamp", "url_encode"]

# --- random values and digests -------------------------------------------------------------------------------------

_ALPHABET = string.ascii_uppercase + string.ascii_lowercase + string.digits + "-_"


def base64url(data: bytes) -> str:
    """``data`` as base64url, without padding."""
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def secret(count: int = 32) -> str:
    """``count`` random bytes as base64url: 32 make a secret of 43 characters."""
    return base64url(secrets.token_bytes(count))


def new_id() -> str:
    """An id: 16 random bytes, base64url, 22 characters, never starting ``-`` (a command line reads it as an option)."""
    while True:
        made = secret(16)
        if not made.startswith("-"):
            return made


def random_string(length: int) -> str:
    """``length`` characters of ``A-Z a-z 0-9 - _``, each random: the authorization server's ids and secrets."""
    return "".join(_ALPHABET[byte % 64] for byte in secrets.token_bytes(length))


def sha256(text: str) -> str:
    """The lowercase hex SHA-256 of ``text``'s UTF-8: what is kept of a secret."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def challenge(text: str) -> str:
    """The base64url SHA-256 of ``text``: a PKCE challenge of a verifier (RFC 7636, S256)."""
    return base64url(hashlib.sha256(text.encode("utf-8")).digest())


def same(a: str, b: str) -> bool:
    """Whether two strings are equal, in a time that does not depend on where they first differ."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def stamp(at: float | None = None) -> str:
    """A time as the tables and answers keep it: ISO 8601 UTC to the second (``2026-12-04T09:00:00Z``)."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if at is None else at))


# --- the client a request comes from -------------------------------------------------------------------------------


def client_key(address: str) -> str:
    """The client an address counts as: an IPv4 address itself, an IPv6 one by its /64 (``2001:db8:1:2::/64``, the
    network one subscriber is handed), an IPv4-mapped IPv6 address its IPv4 one; ``unknown`` for none that parses."""
    text = address.strip()
    if not text or not re.fullmatch(r"[0-9A-Fa-f:.]+", text):
        return "unknown"
    try:
        found = ipaddress.ip_address(text)
    except ValueError:
        return "unknown"
    if isinstance(found, ipaddress.IPv4Address):
        return str(found)
    if found.ipv4_mapped is not None:
        return str(found.ipv4_mapped)
    groups = [int(part, 16) for part in found.exploded.split(":")]
    return ":".join(f"{group:x}" for group in groups[:4]) + "::/64"


def client_address(request: Any) -> str:
    """The client every limit counts a request against: the address CloudFront saw it come from
    (``x-viewer-address``, which its viewer-request function sets on every request it forwards, and the function's
    adapter keeps only where CloudFront's origin secret vouches for it), else the address the HTTP API saw
    (``x-cad-source-ip``, which the adapter sets from the request's context)."""
    return client_key(request.header("x-viewer-address") or request.header("x-cad-source-ip"))


def origin_of(request: Any) -> str:
    """The request's own origin: the host CloudFront was asked for (``x-forwarded-host``), else the request's."""
    return f"https://{request.header('x-forwarded-host') or request.header('host')}"


# The origin a bare ``cad login`` signs in to: the command's own remote, where it is told no other.
CAD_FUN = "https://cad.fun"


def signing_in(origin: str) -> tuple[str, str]:
    """What a client is told to sign in to the service at ``origin`` with: the service's name (cad.fun's, else its
    origin) and the command (``cad login``, naming the origin where it is not cad.fun's: a bare one signs in there)."""
    return ("cad.fun", "cad login") if origin == CAD_FUN else (origin, f"cad login {origin}")


def same_origin(request: Any) -> bool:
    """Whether ``request`` comes from the service's own pages: its ``Origin`` is its own."""
    return request.header("origin") == origin_of(request)


# --- what a request carries ----------------------------------------------------------------------------------------


def said_length(request: Any) -> int | None:
    """The length of the request's body as its ``Content-Length`` says it (0 where it says none), or None where what it
    says is not a number: a request no client sends, answered 400 by whoever reads it."""
    said = (request.header("content-length") or "0").strip()
    return int(said) if said.isascii() and said.isdigit() else None


def cookie(request: Any, name: str) -> str | None:
    """A request's cookie of ``name`` (the first), or None."""
    for part in request.header("cookie").split(";"):
        at = part.find("=")
        if at > 0 and part[:at].strip() == name:
            return part[at + 1:].strip()
    return None


def form_pairs(body: bytes) -> list[tuple[str, str]]:
    """A form's fields as ``URLSearchParams`` reads them: every pair, in order, ``+`` a space."""
    return parse_qsl(body.decode("utf-8", "replace"), keep_blank_values=True)


def fields(request: Any) -> dict[str, str]:
    """The fields of a form, or of a JSON object, a page posts (the last of a name a form repeats)."""
    if request.header("content-type").startswith("application/json"):
        try:
            found = json.loads(request.body() or b"null")
        except ValueError:
            return {}
        if not isinstance(found, dict):
            return {}
        return {key: value for key, value in found.items() if isinstance(value, str)}
    return dict(form_pairs(request.body()))


def next_path(value: str | None, fallback: str = "/account") -> str:
    """A page's ``next``: a path of this service, ``fallback`` for anything else (another site, ``//host``)."""
    if value and re.match(r"/(?![/\\])", value) and not re.search(r"[\x00-\x1f]", value):
        return value
    return fallback


def url_encode(pairs: Iterable[tuple[str, str]]) -> str:
    """Pairs as ``URLSearchParams`` writes them: each character but ``*-._`` and letters and digits escaped, a space
    ``+``."""
    return "&".join(f"{quote(name, safe='*').replace('%20', '+')}={quote(value, safe='*').replace('%20', '+')}"
                    .replace("~", "%7E") for name, value in pairs)


# --- answers -------------------------------------------------------------------------------------------------------

# The refusals' words, each with its status: a word is for a program, the hint beside it for a person.
REFUSALS = {"bad_request": 400, "unauthorized": 401, "forbidden": 403, "quota_exceeded": 403, "suspended": 403,
            "not_found": 404, "method_not_allowed": 405, "conflict": 409, "rate_limited": 429}
_ROBOTS = ("x-robots-tag", "noindex, nofollow")


def send(response: Any, status: int, body: bytes = b"", content_type: str = "",
         headers: Iterable[tuple[str, str]] = ()) -> None:
    """An answer: never indexed, and not kept by any cache unless ``headers`` says how itself (a ``set-cookie`` may
    come more than once)."""
    response.send_bytes(status, body, content_type, [_ROBOTS, *headers])


def json_answer(response: Any, status: int, payload: Any, headers: Iterable[tuple[str, str]] = (),
                content_type: str = "application/json; charset=utf-8") -> None:
    """A JSON answer, its bytes ``JSON.stringify``'s."""
    send(response, status, json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
         content_type, headers)


def refuse(response: Any, word: str, hint: str, more: dict[str, Any] | None = None,
           headers: Iterable[tuple[str, str]] = ()) -> None:
    """``{"error": word, "hint": hint, ...more}`` with the word's status."""
    json_answer(response, REFUSALS[word], {"error": word, "hint": hint, **(more or {})}, headers)


def redirect(response: Any, location: str, headers: Iterable[tuple[str, str]] = ()) -> None:
    """A redirect (302) to a path of the service or another address, keeping ``headers`` (cookies among them)."""
    send(response, 302, b"", "", [*headers, ("location", location)])


def escape(text: Any) -> str:
    """``text`` safe inside HTML, an attribute's value among it."""
    return html.escape(str(text), quote=True)


# A page's look: the card sign-in's pages are drawn as, plainly, under the project's logo, which leads home (the
# site's file, `/brand/`); the site's stylesheet is the site's.
_STYLE = """:root{color-scheme:light dark}body{margin:0;min-height:100vh;display:flex;align-items:center;
justify-content:center;font:16px/1.6 ui-sans-serif,system-ui,sans-serif;background:Canvas;color:CanvasText}
main{width:100%;max-width:28rem;padding:2rem 1.25rem}.home{display:block;width:max-content;margin:0 0 1.75rem}
.home img{display:block;width:auto;height:1.75rem}h1{font-size:1.5rem;line-height:1.3;margin:0 0 1rem}
form{margin:1rem 0;display:flex;flex-direction:column;gap:.5rem}input,select,button{font:inherit;padding:.5rem .75rem}
.btn{display:block;text-align:center;padding:.5rem 1rem;border:1px solid GrayText;border-radius:.5rem;
text-decoration:none;color:inherit;background:none;cursor:pointer}.notice{padding:.5rem .75rem;border-radius:.5rem;
border:1px solid GrayText}.bad{border-color:#d33}.muted,.fine{color:GrayText;font-size:.875rem}
.shown,.code{font:700 1.6rem/1.2 ui-monospace,monospace;letter-spacing:.15em}table{border-collapse:collapse}
td,th{text-align:left;padding:.25rem 1rem .25rem 0}ul.rows{padding:0;list-style:none}
ul.rows li{display:flex;justify-content:space-between;gap:1rem;border-bottom:1px solid GrayText;padding:.5rem 0}"""

# The project's logo, the word TEXTTOCAD, leading home, and the browser's icons: the site's own files.
_HOME = ('<a class="home" href="/" aria-label="text-to-cad home"><img src="/brand/logo-texttocad.svg" width="187" '
         'height="32" alt="text-to-cad"></a>\n')
_ICONS = ('<link rel="icon" href="/favicon.ico" type="image/x-icon"><link rel="icon" href="/favicon.png" '
          'type="image/png">')


def page(response: Any, title: str, body: str, *, status: int = 200, headers: Iterable[tuple[str, str]] = (),
         forms_leave: bool = False) -> None:
    """A whole page (``body`` already escaped where it holds values): never framed, never cached, sending no referrer
    to another site (a page's address can hold a code). Its referrer policy is ``same-origin``, not ``no-referrer``:
    a browser sends ``Origin: null`` with a form posted from a ``no-referrer`` page, and the session answers a change
    only where ``Origin`` is the service's own. Its forms post only to the service but where ``forms_leave`` (the
    consent page's answer leads to the app that asked)."""
    policy = ("default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'"
              + ("" if forms_leave else "; form-action 'self'"))
    fixed = {"content-security-policy", "x-frame-options", "referrer-policy", "x-content-type-options",
             "cache-control", "content-type"}
    kept = [(name, value) for name, value in headers if name.lower() not in fixed]
    document = (f'<!doctype html>\n<html lang="en"><meta charset="utf-8">'
                f'<meta name="viewport" content="width=device-width,initial-scale=1">'
                f"<title>{escape(title)} · cad.fun</title>{_ICONS}<style>{_STYLE}</style>\n<body><main>{_HOME}{body}</main></body></html>\n")
    send(response, status, document.encode("utf-8"), "text/html; charset=utf-8",
         [*kept, ("content-security-policy", policy), ("x-frame-options", "DENY"),
          ("referrer-policy", "same-origin"), ("x-content-type-options", "nosniff"), ("cache-control", "no-store")])
