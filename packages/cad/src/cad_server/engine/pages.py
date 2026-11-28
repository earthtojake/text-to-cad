"""The address of a page the engine hands out (``page_url``): a build's ``view:`` line and a handle's ``.url``
(``models.Models.url``), and a launch's pages (``cad_server.viewer.engine_app``: ``cad viewer``, its ``--json``, the
CAD app's ``cad_show`` and a card's page) -- each the engine's own origin and the page's path, with the link
(``?token=``).

Behind a proxy of a deployment's own, where the person is never on the engine's machine (a container, a remote IDE),
``CAD_VIEWER_URL`` names the address the proxy serves the viewer at, an http(s) origin with an optional path, read
from the engine's own environment as ``CAD_ENGINE_PORT`` is (``viewer_url``). Where it is set, every page address
handed out is at it and carries no link: the proxy admits the person by its own login and sends the engine the
credential itself (the token, as a Bearer header). Nothing else changes: the bind, the token and what the engine admits
are as they are without it, and an address a client of this machine reads the engine at stays the engine's own
(``public``). A value that is no such address is refused where the engine starts to serve (``daemon.bind``), as a
``CAD_ENGINE_PORT`` that names no port is.
"""
from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from urllib.parse import urlencode, urlsplit

VIEWER_URL = "CAD_VIEWER_URL"


def viewer_url(environ: Mapping[str, str] | None = None) -> str | None:
    """``CAD_VIEWER_URL`` without its trailing ``/``, or None where it is unset or empty. Raises ``ValueError``, in
    words, for a value that is no http(s) origin with an optional path."""
    given = str((os.environ if environ is None else environ).get(VIEWER_URL) or "").strip()
    if not given:
        return None

    def refused(why: str) -> ValueError:
        return ValueError(f"{VIEWER_URL}={given!r} is not an http(s) address with an optional path: {why}")

    try:
        parts = urlsplit(given)
        parts.port  # noqa: B018 - a port that is no number raises here
    except ValueError as error:
        raise refused(str(error)) from None
    if parts.scheme not in ("http", "https"):
        raise refused("it must start with http:// or https://")
    if not parts.hostname:
        raise refused("it names no host")
    if "@" in parts.netloc:
        raise refused("it may carry no user name or password")
    if any(character.isspace() for character in given):
        raise refused("it may hold no space")
    if "?" in given or "#" in given:
        raise refused("it may carry no query (?) or fragment (#): a page address adds its own")
    return given.rstrip("/")


def page_url(origin: str, link: str | None, path: str = "/", query: Iterable[tuple[str, str]] = (), *,
             public: bool = True) -> str:
    """The address of one of the engine's pages, ``path`` (``/`` the home, ``/<id>`` a document's) with ``query``
    (pairs): at ``origin``, the engine's own, with ``link`` (``?token=``, none where it is None) -- or, where
    ``CAD_VIEWER_URL`` is set, at that address and with no link (``viewer_url``), but for an address that is not
    ``public``: one a client of this machine reads the engine at (``Daemon``'s ``serve``)."""
    given = viewer_url() if public else None
    if given is not None:
        origin, link = given, None
    pairs = [*query, *([("token", link)] if link is not None else [])]
    return f"{origin}{path}" + (f"?{urlencode(pairs)}" if pairs else "")
