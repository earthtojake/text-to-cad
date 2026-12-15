"""The viewer's page as this service serves it (``app.py``'s ``/home`` and ``/p/<id>``): its security headers, where a
browser signed in to no one is sent from it, and the one page that shows nothing.

The page is the one a computer's viewer serves (``apps/web``), speaking the local wire to this origin; it is the
static site's ``index.html``, read by the function so that each answer carries what the static site's own policy
(CloudFront's, ``template.yaml``) cannot: a content security policy that allows the page's inline scripts by their
hashes, never by ``'unsafe-inline'``, and the bucket's address, where a document's bytes are read from (a file's
``307``). The page reads and changes nothing but this origin and those bytes; it runs WebAssembly
(``'wasm-unsafe-eval'``: its mesh decoders) and workers of its own files; it is never framed, never kept by a shared
cache, and sends no referrer to another site (an address can hold what is the person's alone). Its referrer policy
is ``same-origin``, not ``no-referrer``: a browser sends ``Origin: null`` with a change a ``no-referrer`` page makes,
and the session takes a change from the service's own origin alone (``auth/sessions.py``).
"""

from __future__ import annotations

import base64
import hashlib
import re
from typing import Any
from urllib.parse import quote

from .auth.basics import escape, page, redirect
from .auth.sessions import session_cookie

__all__ = ["FRONT", "HOME", "headers", "nothing_here", "policy", "to_front"]

# The account's home: the page's, at the address a computer's page has its own (``/``) taken by the service's front
# page.
HOME = "/home"
# The site's front page, which a browser signed in to no one is shown (CloudFront sends one that carries a session's
# cookie on to the home: ``template.yaml``'s SiteRequest).
FRONT = "/"

_SCRIPT = re.compile(rb"<script\b([^>]*)>(.*?)</script\s*>", re.IGNORECASE | re.DOTALL)
_SOURCED = re.compile(rb"\bsrc\s*=", re.IGNORECASE)
_DATA = re.compile(rb"\btype\s*=\s*[\"']?application/(?:ld\+)?json", re.IGNORECASE)


def policy(page_html: bytes, origin: str, bucket: str) -> str:
    """The page's content security policy: its own origin's files, its event socket (``wss://`` of its host, which
    ``'self'`` covers in some browsers alone), the bucket's links to a document's bytes, and each inline script of
    ``page_html`` by its SHA-256 (a script with a source, or one that is data, is allowed by nothing of its own)."""
    hashes = []
    for attributes, text in _SCRIPT.findall(page_html):
        if _SOURCED.search(attributes) or _DATA.search(attributes) or not text:
            continue
        hashes.append(f"'sha256-{base64.b64encode(hashlib.sha256(text).digest()).decode('ascii')}'")
    socket = "wss://" + origin.split("://", 1)[-1]
    directives = {
        "default-src": ["'self'"],
        "script-src": ["'self'", "'wasm-unsafe-eval'", *hashes],
        "style-src": ["'self'", "'unsafe-inline'"],
        "img-src": ["'self'", "data:", "blob:", bucket],
        "font-src": ["'self'", "data:"],
        "connect-src": ["'self'", socket, "data:", "blob:", bucket],
        "worker-src": ["'self'", "blob:"],
        "frame-ancestors": ["'none'"],
        "base-uri": ["'self'"],
        "form-action": ["'none'"],
    }
    return "; ".join(f"{name} {' '.join(value for value in values if value)}" for name, values in directives.items())


def headers(page_html: bytes, origin: str, bucket: str) -> list[tuple[str, str]]:
    """The page's answer's headers beside its type: its policy (``policy``), never framed or sniffed, no referrer to
    another site, and kept by the browser alone, for the cookie it was answered to (whether the page is shown is the
    session's)."""
    return [("content-security-policy", policy(page_html, origin, bucket)), ("x-frame-options", "DENY"),
            ("referrer-policy", "same-origin"), ("x-content-type-options", "nosniff"),
            ("cache-control", "private, no-cache"), ("vary", "Cookie")]


def signin_address(back: str) -> str:
    """The sign-in page, which comes back to ``back`` (a path of this service)."""
    return f"/signin?next={quote(back, safe='')}"


def to_front(response: Any) -> None:
    """A browser signed in to no one, at the home: sent to the site's front page, its session's cookie ended with the
    answer. A cookie whose session is over would have CloudFront send it from there to the home again; without one
    the front page is shown, so the two never send a browser round."""
    redirect(response, FRONT, [("set-cookie", session_cookie(None)), ("cache-control", "no-store")])


def nothing_here(response: Any, back: str, *, signed_in: bool) -> None:
    """``404``: the page of a link that shows nothing to this browser, the same for every id; to a browser signed in to
    no one, with the way to sign in and come back, which a document's owner takes."""
    if signed_in:
        body = ("<h1>Nothing is here</h1><p class=\"lead\">No shared document has this link, and no document of "
                "your account.</p><div class=\"ways\"><a class=\"btn\" href=\"/home\">Your models</a></div>")
    else:
        body = ("<h1>Nothing is here</h1><p class=\"lead\">No shared document has this link. If it is your own "
                f"document's, <a href=\"{escape(signin_address(back))}\">sign in</a> to see it.</p>")
    page(response, "Not found", body, status=404, header="member" if signed_in else "visitor")
