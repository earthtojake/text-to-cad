"""The CAD views an account's agents show documents in, and the agent's requests waiting for each one: the local
registry's (``cad/_mcp/views.py``) with its rules, kept in the views table, since no two calls of the MCP server need
reach the same function instance.

A view is live while it keeps syncing (``cad_sync``); one that has not synced for ``LIVE_SECONDS`` is gone. A view no
one can see says so on its last sync (``seen: false``) and syncs again only when someone does: it stays live for
``HIDDEN_SECONDS``, its requests kept for when it is seen again. A show goes to the view an agent names, else to the
one a person touched last of those in sight, and only where none is, to one no one sees (``Views.target``). The views
are an account's, not a session's (the server keeps none): a thread's, where the call says its thread (the local
``threadId`` of a call's ``_meta``), are those of that thread and those that said none.

The table's items, under the account (``account``, ``key``):

* ``view:<id>``: ``surface``, ``thread``, ``model`` (what it shows: a document's id), ``seen`` and ``focused`` (epoch
  seconds: its last sync, and the last time a person touched it), ``hidden`` (its last sync said no one sees it), the
  ``requests`` waiting for it (each ``{"seq", "type", "launch"}``) and ``expires``, DynamoDB's time to live;
* ``opened``: when ``cad_open`` last answered (``at``), and the show ``cad_show`` held for the tab it opened while that
  tab was still opening (``pending``: ``{"model", "launch", "asked"}``), which the first view of the ``agent`` surface
  to sync takes, within ``OPENED_WITHIN`` of the show.

Every item expires (``expires``) an hour after the view could last be live, so an account deleted leaves none for
longer than that and DynamoDB's sweep.

Each sync is one write (``Views.sync``): it says the view, and takes the requests waiting for it in the same update,
so a request posted between two syncs is handed over by exactly one of them. A request is posted onto the view's item
alone, where it is live.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .storage import error_code, item, plain

__all__ = ["HIDDEN_SECONDS", "LIVE_SECONDS", "OPENED_WITHIN", "POLL_SECONDS", "View", "Views"]

# How often a view syncs (``cad_sync``'s ``nextSyncMs``): this service's pace, every two seconds, as the Worker's was
# (each sync is a call of the function and a write of the table; the local server's is a second).
POLL_SECONDS = 2.0
# A view that has not synced for this long is gone; one that said no one sees it is gone after HIDDEN_SECONDS. The
# local registry's.
LIVE_SECONDS = 75.0
HIDDEN_SECONDS = 30 * 60.0
# How long after cad_open a show that finds no view takes the tab it opened to be still opening (the local server's
# ``_OPENED_WITHIN``).
OPENED_WITHIN = 60.0
# How long an item outlives the view it says: DynamoDB deletes it then, within a day or two (each read checks the
# times itself).
_KEPT = 3600
_VIEW = "view:"


@dataclass
class View:
    id: str
    surface: str
    thread_id: str | None = None
    model: str | None = None
    seen: float = 0.0
    focused: float = 0.0
    hidden: bool = False
    requests: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def of(cls, found: dict[str, Any]) -> View:
        return cls(id=found["key"][len(_VIEW):], surface=found.get("surface", ""), thread_id=found.get("thread"),
                   model=found.get("model"), seen=float(found.get("seen", 0)), focused=float(found.get("focused", 0)),
                   hidden=bool(found.get("hidden")), requests=list(found.get("requests") or []))

    def live(self, now: float) -> bool:
        return self.seen >= now - (HIDDEN_SECONDS if self.hidden else LIVE_SECONDS)


class Views:
    """The views table (the module), over ``dynamodb`` (boto3's low-level client)."""

    def __init__(self, dynamodb: Any, table: str, *, clock: Callable[[], float] = time.time) -> None:
        self.dynamodb, self.table, self.clock = dynamodb, table, clock

    def _key(self, account: str, key: str) -> dict[str, Any]:
        return item({"account": account, "key": key})

    # -- views ---------------------------------------------------------------------------------------------------

    def sync(self, account: str, view_id: str, *, surface: str, thread_id: str | None, model: str | None,
             focused: bool, hidden: bool) -> tuple[bool, list[dict[str, Any]]]:
        """A view's sync (the module): it is live now, showing ``model`` where it says one, the view a show goes to
        where a person just touched it (``focused``, and as it first syncs), unseen from now where ``hidden``; and the
        requests waiting for it, taken. Answers whether it is new (no item of it was there) and those requests."""
        now = self.clock()
        values = {":surface": surface, ":now": now, ":hidden": hidden,
                  ":expires": int(now + HIDDEN_SECONDS + _KEPT)}
        sets = ["#surface = :surface", "#seen = :now", "#hidden = :hidden", "#expires = :expires",
                "#focused = :now" if focused else "#focused = if_not_exists(#focused, :now)"]
        names = {"#surface": "surface", "#seen": "seen", "#hidden": "hidden", "#expires": "expires",
                 "#focused": "focused", "#requests": "requests"}
        if model is not None:
            sets.append("#model = :model")
            names["#model"], values[":model"] = "model", model
        if thread_id is not None:
            sets.append("#thread = if_not_exists(#thread, :thread)")
            names["#thread"], values[":thread"] = "thread", thread_id
        answer = self.dynamodb.update_item(
            TableName=self.table, Key=self._key(account, _VIEW + view_id),
            UpdateExpression=f"SET {', '.join(sets)} REMOVE #requests", ExpressionAttributeNames=names,
            ExpressionAttributeValues=item(values), ReturnValues="ALL_OLD")
        before = plain(answer.get("Attributes")) if answer.get("Attributes") else None
        fresh = before is None or not View.of(before).live(now)
        return fresh, list((before or {}).get("requests") or [])

    def live(self, account: str, thread_id: str | None = None) -> list[View]:
        """The account's live views (of ``thread_id``'s thread, where it says one: its own and those that said none),
        the one a person touched last first."""
        now = self.clock()
        found: list[View] = []
        start: dict[str, Any] | None = None
        while True:
            asked: dict[str, Any] = {
                "TableName": self.table, "KeyConditionExpression": "#account = :account AND begins_with(#key, :view)",
                "ExpressionAttributeNames": {"#account": "account", "#key": "key"},
                "ExpressionAttributeValues": item({":account": account, ":view": _VIEW}), "ConsistentRead": True}
            if start is not None:
                asked["ExclusiveStartKey"] = start
            page = self.dynamodb.query(**asked)
            found.extend(View.of(plain(each)) for each in page.get("Items", []))
            start = page.get("LastEvaluatedKey")
            if not start:
                break
        views = [view for view in found if view.live(now) and (thread_id is None or view.thread_id in (None, thread_id))]
        return sorted(views, key=lambda view: view.focused, reverse=True)

    def target(self, account: str, thread_id: str | None, view_id: str | None) -> View | None:
        """The view a show means (the local ``_target``): the one named, seen or not; else, of the thread's tabs (never
        a host's own view of a file), the one a person touched last of those in sight, and only where none is, one no
        one sees; None for none."""
        own = self.live(account, thread_id)
        if not view_id:
            tabs = [view for view in own if view.surface != "file"]
            return next((view for view in tabs if not view.hidden), next(iter(tabs), None))
        return next((view for view in own if view.id == view_id), None)

    def post(self, account: str, view_id: str, request: dict[str, Any]) -> bool:
        """Queue ``request`` for the view, where it is live; whether it took it."""
        now = self.clock()
        queued = {"seq": int(now * 1_000_000), **request}
        try:
            self.dynamodb.update_item(
                TableName=self.table, Key=self._key(account, _VIEW + view_id),
                UpdateExpression="SET #requests = list_append(if_not_exists(#requests, :none), :request)",
                ConditionExpression="attribute_exists(#seen)",
                ExpressionAttributeNames={"#requests": "requests", "#seen": "seen"},
                ExpressionAttributeValues=item({":none": [], ":request": [queued]}))
        except Exception as error:
            if error_code(error) != "ConditionalCheckFailedException":
                raise
            return False
        return True

    # -- what cad_open opened ------------------------------------------------------------------------------------

    def opened(self, account: str) -> None:
        """``cad_open`` answered now: a show that finds no view within ``OPENED_WITHIN`` waits for the tab it opened."""
        now = self.clock()
        self.dynamodb.update_item(
            TableName=self.table, Key=self._key(account, "opened"), UpdateExpression="SET #at = :now, #expires = :expires",
            ExpressionAttributeNames={"#at": "at", "#expires": "expires"},
            ExpressionAttributeValues=item({":now": now, ":expires": int(now + OPENED_WITHIN + _KEPT)}))

    def opening(self, account: str) -> bool:
        """Whether the tab ``cad_open`` last opened may be opening still."""
        found = self.dynamodb.get_item(TableName=self.table, Key=self._key(account, "opened"), ConsistentRead=True)
        held = plain(found.get("Item")) if found.get("Item") else None
        return held is not None and self.clock() - float(held.get("at", 0)) < OPENED_WITHIN

    def hold(self, account: str, model: str, launch: dict[str, Any]) -> None:
        """A show for the tab ``cad_open`` opened, which is still opening: the first view of it to sync takes it."""
        self.dynamodb.update_item(
            TableName=self.table, Key=self._key(account, "opened"), UpdateExpression="SET #pending = :pending",
            ExpressionAttributeNames={"#pending": "pending"},
            ExpressionAttributeValues=item({":pending": {"model": model, "launch": launch, "asked": self.clock()}}))

    def take(self, account: str) -> dict[str, Any] | None:
        """The show held for the tab ``cad_open`` opened, taken, where it was held within ``OPENED_WITHIN``."""
        try:
            answer = self.dynamodb.update_item(
                TableName=self.table, Key=self._key(account, "opened"), UpdateExpression="REMOVE #pending",
                ConditionExpression="attribute_exists(#pending)", ExpressionAttributeNames={"#pending": "pending"},
                ReturnValues="ALL_OLD")
        except Exception as error:
            if error_code(error) != "ConditionalCheckFailedException":
                raise
            return None
        pending = (plain(answer.get("Attributes")) or {}).get("pending")
        if not isinstance(pending, dict) or self.clock() - float(pending.get("asked", 0)) >= OPENED_WITHIN:
            return None
        return pending
