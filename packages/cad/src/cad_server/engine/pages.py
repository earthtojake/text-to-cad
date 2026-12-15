"""The address of a page the engine hands out.

A build's ``view:`` line and a handle's ``.url`` (``models.Models.url``), a ``cad serve`` page
(``daemon``'s ``serve`` answer), and a launch's pages (``cad_server.viewer.engine_app``: ``cad viewer``,
its ``--json``, the CAD app's ``cad_show`` and a card's page) are all built here: the engine's own
origin, the page's path, and the link that lets a browser in (``?token=``).

Behind a proxy of a deployment's own -- a container, a remote IDE, anywhere the person is never on the
engine's machine -- ``CAD_VIEWER_URL`` names the address that proxy serves the viewer at: an http(s)
origin with an optional path, read from the engine's own environment as ``CAD_ENGINE_PORT`` is
(``viewer_url``). Where it is set, every page address handed out is at it and carries no link, since the
proxy admits the person by its own login and sends the engine the credential itself. Nothing else
changes: the bind, the token and what the engine admits are as they are without it. An address a client
of this machine reads the engine at stays the engine's own (``public=False``). A value that is no such
address is refused where the engine starts to serve (``daemon.bind``), as a ``CAD_ENGINE_PORT`` that
names no port is.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from urllib.parse import urlencode, urlsplit

VIEWER_URL = "CAD_VIEWER_URL"


def viewer_url(environ: Mapping[str, str] | None = None) -> str | None:
    """``CAD_VIEWER_URL`` without its trailing ``/``, or None where it is unset or empty. Raises
    ``ValueError``, in words, for a value that is no http(s) origin with an optional path."""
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


def page_url(origin: str, link: str | None, path: str = "/", *, public: bool = True) -> str:
    """The address of one of the engine's pages: ``path`` (``/`` the home, ``/<id>`` a document's) at
    ``origin``, the engine's own, with ``link`` (``?token=``, none where it is None). Where
    ``CAD_VIEWER_URL`` is set and ``public``, at that address and with no link (``viewer_url``);
    ``public=False`` is an address a client of this machine reads the engine at, which stays the engine's."""
    given = viewer_url() if public else None
    if given is not None:
        origin, link = given, None
    return f"{origin}{path}" + (f"?{urlencode({'token': link})}" if link is not None else "")


def viewer_base(environ: Mapping[str, str] | None = None) -> str:
    """The path ``CAD_VIEWER_URL`` names, with its trailing ``/``, or ``/`` where it names none or the
    setting is unset: where the page's own client reaches this engine, which the page is told as its
    ``<base>``.

    A proxy that serves the viewer under a sub-path (``https://cad.example.com/cad-viewer``) forwards
    ``/cad-viewer/<id>`` to the engine's ``/<id>``, so the page's own client -- every ``/api/v1`` read and
    every asset it asks for -- has to name that prefix too, or the proxy has to rewrite the bundle."""
    given = viewer_url(environ)
    if given is None:
        return "/"
    path = urlsplit(given).path.rstrip("/")
    return f"{path}/" if path else "/"

