"""The remote: the hosted service a ``cad`` signs in to, ``https://cad.fun`` unless the person's settings name another.
The choice is the ``remote`` section of the settings (``cad/_state/settings.py``), ``{"url": "<origin>"}``, absent
meaning the default; ``cad login URL`` writes it, and nothing else does. Which origin a command uses is
``services.remote_url()``: ``CAD_REMOTE_URL`` first, then this setting, then the default.
"""

from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import urlsplit

from cad._state.settings import read_section, update_section

LOG = logging.getLogger("cad._state.remote")

SECTION = "remote"  # this module's part of the settings file


def origin(url: str) -> str:
    """``url`` as an origin: its scheme, http or https, and its host and port, lowercased, nothing after them
    (``https://cad.fun``). Raises ``ValueError`` for anything else: no scheme of the two, no host, a user, a path
    other than ``/``, a query or a fragment."""
    text = str(url or "").strip()
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise ValueError(f"{text!r} is no origin: an origin is http(s)://HOST[:PORT]") from None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or parts.username or parts.password \
            or parts.path not in ("", "/") or parts.query or parts.fragment or "#" in text or "?" in text:
        raise ValueError(f"{text!r} is no origin: an origin is http(s)://HOST[:PORT]")
    host = parts.hostname.lower()
    if ":" in host:  # an IPv6 address
        host = f"[{host}]"
    return f"{parts.scheme.lower()}://{host}{'' if port is None else f':{port}'}"


def read(*, path: Path | None = None) -> dict[str, str | None]:
    """The remote the person chose (``{"url": "https://cad.fun"}``), or ``{"url": None}`` where none is kept. A
    settings file that cannot be read now, or a url that is no origin, reads as none kept."""
    try:
        kept = read_section(SECTION, path=path)
    except OSError:
        LOG.debug("could not read the remote in %s", path, exc_info=True)
        kept = {}
    try:
        return {"url": origin(kept["url"])} if isinstance(kept.get("url"), str) else {"url": None}
    except ValueError:
        return {"url": None}


def change(url: str, *, path: Path | None = None) -> dict[str, str | None]:
    """Keep ``url``'s origin as the person's remote, under the state folder's one lock, and answer it as it now is.
    Raises ``ValueError`` for a url that is no origin, and ``OSError`` when the settings cannot be written."""
    chosen = origin(url)
    update_section(SECTION, lambda kept: {**kept, "url": chosen}, path=path)
    return read(path=path)
