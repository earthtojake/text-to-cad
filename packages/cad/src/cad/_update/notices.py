"""The project's notices: a line of words, and a link where there is one, that the project posts for every cad older
than a release (``/v1/notices``, read beside PyPI; checked again by ``updates.parse_notices``; posted without a
release, apps/api's README, "Posting a notice"), for
the computers a release cannot bring along. Read from what was last read (``updates.feed``, never fetched here), each
checked again, and only where this cad reads them at all (``updates.checking``: never with ``CAD_UPDATE_CHECK=0``,
in CI or for a development build, whose kept feed would never hear a notice taken down). Shown whatever automatic
updates are set to: a notice is the project's word to everyone it is for.

Three places say them, and with none posted, none says anything: a ``cad`` command, after its own output, one line on
stderr per notice at most once a day (``lines``, ``cad._cli``); ``cad doctor``, a line of its report each
(``applying``); and the viewer, a card each until the person dismisses it (the engine's ``notices``, which ``GET /api/server`` and
the ``engine`` event say: ``for_viewer``). The notices the person dismissed are the ``notices`` section of their settings (``cad/_state/settings.py``:
``settings.json`` in the state folder), ``{"dismissed": ["<id>", ...]}``, which the views read and add to through
``/api/settings`` (``dismissed``, ``dismiss``), so a dismissal in one view holds in every view of both apps. A
notice is only ever shown as text: nothing in it is run.

Nothing here raises but ``dismiss``, refusing what is no dismissal and saying when the settings cannot be written.
"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

LOG = logging.getLogger("cad._update.notices")

# In the state folder: when a command last said each notice, by its id. A file of its own, which no release before
# notices reads.
FILE = "notices.json"
DAY = 86400.0  # how long after a command said a notice the next one may say it again
SECTION = "notices"  # this module's part of the settings file: the notices the person dismissed
# A notice's id, as the feed names it (``updates._NOTICE_ID``), and how many dismissals are kept, the oldest let go.
_ID = re.compile(r"[a-z0-9-]{1,40}")
KEPT = 100


def applying() -> list[dict[str, str]]:
    """The notices for this cad, as the feed as last read carries them (``updates.notices_for``): ``{"id", "below",
    "text", "url"?}`` each, in the feed's order. None where this cad reads no feed (``updates.checking``), or where
    anything fails."""
    try:
        from cad import __version__
        from cad._update import newest as updates

        if not updates.checking():
            return []
        return updates.notices_for(__version__, updates.feed(fetch=False))
    except Exception:  # noqa: BLE001 - a notice never fails what it rides on
        LOG.debug("could not read the notices", exc_info=True)
        return []


def said(notice: dict[str, str]) -> str:
    """A notice in words: its text, and its link in brackets where it has one."""
    return notice["text"] + (f" ({notice['url']})" if notice.get("url") else "")


def for_viewer() -> list[dict[str, str]]:
    """The notices for this cad as the viewer shows them (the engine's ``notices``: ``GET /api/server``, the ``engine`` event): ``{"id", "text",
    "url"?}`` each; ``[]`` where there is none."""
    return [{key: notice[key] for key in ("id", "text", "url") if key in notice} for notice in applying()]


def lines(now: float | None = None, path: Path | None = None) -> list[str]:
    """The lines a ``cad`` command says on stderr after its own output: ``cad: <text>``, and `` (<url>)`` where there is
    one, for each notice that applies (``applying``) and that no command said within a ``DAY`` (a clock set back counts
    as long ago). Noted as said in ``FILE`` before they are said, the file read and written whole under the state
    folder's lock (commands that end at the same moment say a notice once between them), keeping only the notices
    that still apply: a file that cannot be written says nothing, so a notice can never be said on every command.
    Never raises."""
    try:
        found = applying()
        if not found:
            return []
        now = time.time() if now is None else now
        if path is None:
            from cad._state.places import state_dir

            path = state_dir() / FILE
        from cad._internal.atomic_replace import read_text_atomic

        def owed() -> tuple[dict[str, Any], list[dict[str, str]]]:
            """When each notice that applies was last said, as ``FILE`` holds it now, and the notices due."""
            try:
                kept = json.loads(read_text_atomic(path)).get("said")
            except (OSError, ValueError, AttributeError):
                kept = None
            kept = kept if isinstance(kept, dict) else {}
            last = {notice["id"]: kept.get(notice["id"]) for notice in found}
            return last, [notice for notice in found
                          if not (_time(last[notice["id"]]) and 0 <= now - last[notice["id"]] < DAY)]

        if not owed()[1]:
            return []
        from cad._internal.atomic_replace import write_bytes_atomic
        from cad._state.file_lock import state

        # Read again once the lock is held: of the commands that end at the same moment, one notes a notice as said
        # and says it, and the others find it said.
        path.parent.mkdir(parents=True, exist_ok=True)
        with state(path.parent):
            last, due = owed()
            if not due:
                return []
            record = {key: value for key, value in last.items() if _time(value)}
            record.update((notice["id"], now) for notice in due)
            write_bytes_atomic(path, json.dumps({"said": record}, sort_keys=True).encode("utf-8"))
        return [f"cad: {said(notice)}" for notice in due]
    except Exception:  # noqa: BLE001 - a line never fails the command it follows, and one not kept is not said
        LOG.debug("could not say the notices", exc_info=True)
        return []


def _time(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def dismissed_notices(value: Any) -> list[str]:
    """The ids a section names as dismissed: notice ids only, once each, in the order dismissed, the newest ``KEPT``."""
    found: list[str] = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, str) and _ID.fullmatch(item) and item not in found:
            found.append(item)
    return found[-KEPT:]


def dismissed(*, path: Path | None = None) -> dict[str, list[str]]:
    """The notices the person dismissed (``{"dismissed": ["<id>", ...]}``); none where the settings cannot be read."""
    from cad._state.settings import read_section

    try:
        kept = read_section(SECTION, path=path)
    except OSError:
        LOG.debug("could not read the dismissed notices in %s", path, exc_info=True)
        kept = {}
    return {"dismissed": dismissed_notices(kept.get("dismissed"))}


def check(choice: Any) -> None:
    """``ValueError`` for anything ``dismiss`` does not take, which it says: checked before any setting is written."""
    if not isinstance(choice, dict) or set(choice) != {"dismissed"} or not isinstance(choice["dismissed"], list) \
            or not all(isinstance(item, str) and _ID.fullmatch(item) for item in choice["dismissed"]):
        raise ValueError('a dismissal of notices is {"dismissed": ["<notice id>", ...]}')


def dismiss(choice: Any, *, path: Path | None = None) -> dict[str, list[str]]:
    """Keep the notices a view says the person dismissed (``{"dismissed": ["<id>", ...]}``) beside those kept, under
    the state folder's one lock -- a notice once dismissed stays dismissed, whichever view put back what -- and answer
    as ``dismissed``. Raises ``ValueError`` for anything else, and ``OSError`` when the settings cannot be written."""
    from cad._state.settings import update_section

    check(choice)
    update_section(SECTION, lambda kept: {**kept, "dismissed": dismissed_notices(dismissed_notices(kept.get("dismissed")) + choice["dismissed"])},
                   path=path)
    return dismissed(path=path)
