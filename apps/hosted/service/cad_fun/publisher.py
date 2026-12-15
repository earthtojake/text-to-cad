"""The publisher: each change an account commits, said to the account's open event sockets that watch it.

The feed table's stream calls this module's function with the changes written since it last did (``Publisher.publish``:
the new rows of ``(account, seq)``, an account's in order). For each account it reads the account's connections
(``event_socket.Connections.of``) and says to each one that named the change's document or a place it moved a batch
of the socket's shape, ``{"events": [{"event", "data"}], "cursor"}``: each subject the changes touched once, as it is
now (``events.Reader.changed``: a document read once however many connections watch it, a place's revision once an
address), and the cursor of the last change, for what that connection names. A connection API Gateway says is gone
has its row deleted. An account with no connection costs one read of the index and nothing more.

A batch that could not be said to some connection is said again to every one, the stream giving the changes again (a
page hears a state it has as nothing new); after the stream's few tries it is dropped, and the page reads what it
missed when it next connects with its cursor.
"""

from __future__ import annotations

import os
import sys
import traceback
from typing import Any

from . import events
from .event_socket import Connections, messages, send, socket_of_environment
from .storage import plain

__all__ = ["Publisher", "handler"]


class Publisher:
    """The stream's reader (the module) over the route table ``app``, the connections table and the WebSocket API's
    management client (``api``)."""

    def __init__(self, app: Any, connections: Connections, api: Any) -> None:
        self.app, self.connections, self.api = app, connections, api

    def publish(self, records: list[dict[str, Any]]) -> int:
        """Say the changes ``records`` hold (a DynamoDB stream's, of the feed table) to the connections that watch
        them; how many batches were said."""
        changes: dict[str, list[dict[str, Any]]] = {}
        for record in records:
            image = (record.get("dynamodb") or {}).get("NewImage")
            if record.get("eventName") == "INSERT" and image:  # a change written: never one the table's TTL took
                change = plain(image) or {}
                changes.setdefault(change["account"], []).append(change)
        said, failed = 0, None
        for account, changed in changes.items():
            watching = [row for row in self.connections.of(account) if row.get("named")]
            if not watching:
                continue
            feed = self.app.store.feed(account)
            reader = events.Reader(self.app, account)
            last = max(change["seq"] for change in changed)
            for row in watching:
                found = reader.changed(row["origin"], row.get("documents") or (), row.get("places") or (), changed)
                if not found:
                    continue
                batch = {"events": found,
                         "cursor": events.cursor_of(self.app.facts.instance, feed, row["named"], last)}
                try:
                    said += send(self.api, self.connections, row["connection"], messages(batch))
                except Exception as error:  # noqa: BLE001 -- the others are said first, then the stream tries again
                    traceback.print_exc(file=sys.stderr)
                    failed = error
        if failed is not None:
            raise failed
        return said


_PUBLISHER: Publisher | None = None


def publisher_of_environment(environ=os.environ) -> Publisher:
    """The publisher over the stack's tables and its WebSocket API, as the environment names them (the event
    socket's: ``event_socket.socket_of_environment``)."""
    socket = socket_of_environment(environ)
    return Publisher(socket.app, socket.connections, socket.api)


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The publisher function's entry: one batch of the feed table's stream."""
    global _PUBLISHER
    if _PUBLISHER is None:
        _PUBLISHER = publisher_of_environment()
    return {"said": _PUBLISHER.publish(event.get("Records") or [])}


if os.environ.get("_HANDLER", "").startswith(f"{__name__}."):
    _PUBLISHER = publisher_of_environment()  # made as the instance starts, before its first batch
