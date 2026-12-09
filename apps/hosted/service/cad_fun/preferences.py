"""An account's settings: ``GET`` and ``PUT /api/settings``, the local service's wire (``CadApp.settings`` and
``_change_settings``), kept per account rather than per computer.

They are the ``settings`` map of the account's item (the accounts table), one section a setting, as the local
settings file keeps them (``cad/_state/settings.py``), and read and checked by the local modules' own rules: the
``background``, ``community``, ``grid``, ``language``, ``navigation`` and ``theme`` each by its module's choices and
``check``; the
releases whose What's new was seen (``whats_new``) and the notices dismissed (``notices``) added to what is kept,
never taken from it. What only a computer does answers as the local service answers where it cannot: ``telemetry``
null (no usage stats are kept) and ``auto_update`` null (a deployment is what changes the service), a change of
either refused as there (409). ``share`` is null too: the local switch is whether a computer pushes at all, and here
each document is shared by its own (``POST /api/documents/<id>/share``), so a change of it is refused the same way.

What's new: an account with no section yet is a new person's, who has seen everything up to the release the service
answers as; the first read keeps that, so the next release's notes show.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from cad.hosted import (ApiError, background, community, dismissed_notices, grid, language, navigation, notices,
                        seen_releases, theme, whats_new)

from .auth.basics import said_length
from .storage import Store, error_code, item, plain

__all__ = ["BODY_LIMIT", "SECTIONS", "Preferences"]

# The local service's ceiling of a settings change, and the sections it takes.
BODY_LIMIT = 4096
SECTIONS = ("background", "community", "grid", "language", "navigation", "theme", "telemetry", "auto_update", "share",
            "whats_new", "notices")
_SHAPE = ("a settings change is {\"background\"?: {\"mode\"}, \"community\"?: {\"donate\"?, \"discord\"?}, "
          "\"grid\"?: {\"show\"}, \"language\"?: {\"locale\"}, "
          "\"navigation\"?: {\"gizmo\"}, \"theme\"?: {\"mode\"}, \"telemetry\"?: {\"share\"}, \"auto_update\"?: "
          "{\"on\"}, \"share\"?: {\"on\"}, \"whats_new\"?: {\"seen\"}, \"notices\"?: {\"dismissed\"}}")
# How many times a change is made again where another one of the account's settings came between its read and write.
_TURNS = 8


class Preferences:
    """The settings of each account (the module), kept in ``store``'s accounts table; ``release``: the release of
    cad the service answers as, What's new's."""

    def __init__(self, store: Store, release: Callable[[], str]) -> None:
        self.store, self.release = store, release

    def _kept(self, account: str) -> dict[str, Any] | None:
        found = plain(self.store.dynamodb.get_item(TableName=self.store.tables.accounts, Key=item({"id": account}),
                                                   ConsistentRead=True).get("Item")) or {}
        return found.get("settings") if isinstance(found.get("settings"), dict) else None

    def _keep(self, account: str, prior: dict[str, Any] | None, kept: dict[str, Any]) -> bool:
        """Write ``kept`` where the account's settings are still ``prior`` (and it is not being deleted); False where
        they moved meanwhile."""
        condition = ("attribute_not_exists(#settings)" if prior is None else "#settings = :prior") \
            + " AND attribute_not_exists(#deleting)"
        values = {":kept": kept, **({":prior": prior} if prior is not None else {})}
        try:
            self.store.dynamodb.update_item(
                TableName=self.store.tables.accounts, Key=item({"id": account}), UpdateExpression="SET #settings = :kept",
                ConditionExpression=condition, ExpressionAttributeNames={"#settings": "settings", "#deleting": "deleting"},
                ExpressionAttributeValues=item(values))
        except Exception as error:  # noqa: BLE001 -- only a condition that failed is taken
            if error_code(error) != "ConditionalCheckFailedException":
                raise
            return False
        return True

    def _change(self, account: str, change: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
        """The account's settings as ``change`` leaves them, written where they moved (and read again where another
        change came between)."""
        for _turn in range(_TURNS):
            prior = self._kept(account)
            kept = change(dict(prior or {}))
            if kept == prior or self._keep(account, prior, kept):
                return kept
        raise ApiError(409, "the account's settings changed while this change was made", "make it again")

    def _release(self) -> str | None:
        return whats_new.minor(self.release())

    def read(self, account: str) -> dict[str, Any]:
        """``GET /api/settings``: the local answer's shape, of the account's settings (the module)."""
        kept = self._kept(account) or {}
        release = self._release()
        seen_kept = (kept.get("whats_new") or {}).get("seen") if isinstance(kept.get("whats_new"), dict) else None
        if release is not None and not isinstance(seen_kept, list):  # a new person's: decided once and kept
            kept = self._change(account, lambda now: now if isinstance((now.get("whats_new") or {}).get("seen"), list)
                                else {**now, "whats_new": {"seen": [release]}})
        return answer(kept, release)

    def change(self, account: str, request: Any) -> dict[str, Any]:
        """``PUT /api/settings`` with part of the settings: checked whole before anything is kept, as the local
        service checks it, then kept; the settings as they are now."""
        said = said_length(request)
        if said is None:
            raise ApiError(400, "the request's Content-Length is not a number", "send the body's length in bytes")
        if said > BODY_LIMIT or len(request.body() or b"") > BODY_LIMIT:
            raise ApiError(413, f"the request's body is over {BODY_LIMIT} bytes", "send less", [("connection", "close")])
        payload = json.loads(request.body() or b"{}")
        if type(payload) is not dict or not set(payload) <= set(SECTIONS):
            raise ValueError(_SHAPE)
        for name in ("auto_update", "share"):
            if payload.get(name) is not None:
                value = payload[name]
                if type(value) is not dict or set(value) != {"on"} or not isinstance(value["on"], bool):
                    raise ValueError(f"a{'n' if name == 'auto_update' else ''} {name} change is {{\"on\": true or false}}")
        chosen = payload.get("theme")
        if chosen is not None and not (type(chosen) is dict and set(chosen) == {"mode"}
                                       and (chosen["mode"] is None or chosen["mode"] in theme.MODES)):
            raise ValueError(f"a theme change is {{\"mode\": one of {', '.join(theme.MODES)}}}")
        if payload.get("auto_update") is not None:
            raise ApiError(409, "this cad does not update itself", "it is updated the way it was installed")
        if payload.get("share") is not None:
            raise ApiError(409, "this service shares each document by its own switch",
                           "share a document with POST /api/documents/<id>/share {\"shared\": true}")
        for name, check in (("background", background.check), ("community", community.check),
                            ("language", language.check), ("navigation", navigation.check), ("grid", grid.check),
                            ("whats_new", whats_new.check), ("notices", notices.check)):
            if name in payload:
                check(payload[name])
        if payload.get("telemetry") is not None:
            telemetry = payload["telemetry"]
            if type(telemetry) is not dict or not isinstance(telemetry.get("share"), bool) \
                    or not set(telemetry) <= {"share", "reason", "policy", "saved"}:
                raise ValueError("a telemetry change is {\"share\": true or false}")
            raise ApiError(409, "this viewer keeps no usage stats", "change it in Settings on CAD's page in your browser")

        def changed(kept: dict[str, Any]) -> dict[str, Any]:
            if chosen is not None and chosen["mode"] is not None:
                kept["theme"] = {"mode": chosen["mode"]}
            for name in ("background", "navigation", "grid"):
                if name in payload:
                    kept[name] = dict(payload[name])
            if "community" in payload:
                kept["community"] = {**section_of(kept, "community"), **payload["community"]}
            if "language" in payload:
                kept["language"] = {"locale": payload["language"]["locale"]}
            if "whats_new" in payload:
                before = (kept.get("whats_new") or {}).get("seen") if isinstance(kept.get("whats_new"), dict) else None
                kept["whats_new"] = {"seen": seen_releases(seen_releases(before) + payload["whats_new"]["seen"])}
            if "notices" in payload:
                before = (kept.get("notices") or {}).get("dismissed") if isinstance(kept.get("notices"), dict) else None
                dismissed = dismissed_notices(before) + payload["notices"]["dismissed"]
                kept["notices"] = {"dismissed": dismissed_notices(dismissed)}
            return kept

        self._change(account, changed)
        return self.read(account)


def section_of(kept: dict[str, Any], name: str) -> dict[str, Any]:
    """The section ``name`` of an account's settings as kept, or an empty one where it holds none."""
    found = kept.get(name)
    return dict(found) if isinstance(found, dict) else {}


def answer(kept: dict[str, Any], release: str | None) -> dict[str, Any]:
    """The settings ``kept`` (the account's map) as ``GET /api/settings`` answers them, each section by its local
    module's rule for what it holds."""

    def section(name: str) -> dict[str, Any]:
        found = kept.get(name)
        return found if isinstance(found, dict) else {}

    mode = section("background").get("mode")
    locale = section("language").get("locale")
    gizmo = section("navigation").get("gizmo")
    chosen = section("theme").get("mode")
    seen = section("whats_new").get("seen")
    return {"background": {"mode": mode if mode in background.MODES else "system"},
            "community": {button: section("community").get(button) is not False for button in community.BUTTONS},
            "grid": {"show": section("grid").get("show") is not False},
            "language": {"locale": locale if locale in language.LOCALES else None},
            "navigation": {"gizmo": gizmo if gizmo in navigation.GIZMOS else navigation.GIZMOS[0]},
            "theme": {"mode": chosen if chosen in theme.MODES else None},
            "telemetry": None, "auto_update": None, "share": None,
            "whats_new": {"seen": seen_releases(seen) if isinstance(seen, list) else ([release] if release else []),
                          "release": release},
            "notices": {"dismissed": dismissed_notices(section("notices").get("dismissed"))}}
