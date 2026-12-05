"""The one act of its own a ``cad_show`` that shows no view (a ``codex exec`` turn's) asks of this process: opening
the person's browser.

The server runs in the environment of whatever started it (another agent's shell, another ``BROWSER``, no
display), so it never opens a browser itself: this process, which the host started in the person's own
environment, does. It says at initialize that it opens one for its host, and whether it can
(``transport_browser``); the server's answer then carries the page to open in its result's ``_meta``
(``OPEN``), which this process opens and strips before the host sees the result (``deliver``), and before
that it tells the server on its session whether the page opened (``OPENED``): the server counts a page as
open in the person's browser only once told it opened, so after a failed open the next ``cad_show`` opens
it again.

The page's URL carries a link, a credential that lasts until the viewer's token is rotated, and a browser
(or the launcher that starts it) is given its URL as an argument, which other local users may read in the
process list. So the browser is given a file instead, as ``cad viewer`` gives it one (``cad._viewer.browser_open``):
a page of one redirect to the URL, written owner-only (0600) in the runtime folder, which is this user's alone
(``places.folder_refusal``), and removed ten seconds after (``browser_open.KEEP_SECONDS``) by a process of its own,
however soon this process ends after it, as a ``codex exec`` turn's does as soon as its answer is out.
"""
from __future__ import annotations

import webbrowser
from typing import Any, Callable

from cad._mcp.browser import OPEN, OPENED
from cad._viewer.browser_open import CannotOpen, display_refusal, open_page

__all__ = ["OPEN", "OPENED", "deliver", "open_page", "transport_browser"]


def transport_browser() -> dict[str, Any]:
    """What this process says of its browser at initialize: that it opens one for its host, and
    ``refusal``, why none can be opened from its environment, or None."""
    return {"refusal": display_refusal()}


def deliver(result: Any, opener: Callable[[str], bool] | None = None,
            tell: Callable[[str, bool], None] = lambda url, opened: None) -> Any:
    """``result`` as the host is given it: a page the server asked this process to open (``OPEN``) opened
    here (``open_page``) by ``opener`` (``webbrowser.open``, which reads this process's ``BROWSER``), and the
    request removed; where no browser opens, the sentence that said it did replaced by the one that says why
    not. Whether it opened is told, ``tell(url, opened)`` (the server, ``OPENED``), before the result is
    returned."""
    meta = result.get("_meta") if isinstance(result, dict) else None
    if not isinstance(meta, dict) or OPEN not in meta:
        return result
    asked = meta.pop(OPEN)
    if not meta:
        del result["_meta"]
    if not isinstance(asked, dict):
        return result
    url, said, failed = asked.get("url"), asked.get("said"), asked.get("failed")
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return result  # only a page the server serves is opened, never a file or a program
    try:
        open_page(url, opener=opener or webbrowser.open)
    except CannotOpen as failure:
        tell(url, False)
        if isinstance(said, str) and isinstance(failed, str):
            instead = failed.replace("{reason}", str(failure))
            for item in result.get("content") or []:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    item["text"] = item["text"].replace(said, instead, 1)
    else:
        tell(url, True)
    return result
