"""The event socket: ``/api/events`` as a WebSocket, the local service's (``cad/_viewer/http_app.py``'s event
socket), carried by an API Gateway WebSocket API instead of a connection this service holds.

The messages are the local ones. A page says what it watches and where it is, ``{"watch": {"documents": [<id>],
"places": [<place>]}, "cursor": <the last answer's, or null>}``, as it connects and again, whole, whenever that
changes, and ``{"keepalive": true}`` now and then. Each is answered with a batch, ``{"events": [{"event", "data"}],
"cursor", "refused"?}``: a watch with what each thing it names is now, or what changed of it since the cursor
(``events.since``); a keepalive with an empty batch; a message that is neither with its refusal (``{"kind": "watch",
"error"}``), which changes nothing. Then, as each change is committed, a batch of the same shape comes by itself
(``publisher.py``).

API Gateway holds the connection and calls this module's function once for each thing that happens on it
(``EventSocket.route``, by the API's route):

* ``$connect``, the handshake, held to every route's gates and the socket's own (``admit``): who is asking, as every
  route asks it (``HostedApp._asker``: 401 for no one, 403 for a suspended account or a credential without
  ``cad:read``), an address that names nothing but the ``token`` every route takes (400), and a browser's ``Origin``,
  which must be the service's own (403, ``same_origin``: no browser holds a WebSocket to the same-origin policy). A
  refused handshake never becomes a connection. An admitted one is kept in the connections table: whose it is, the address it asked,
  and until when (``LIFE``).
* ``$default``, a message: the connection's row is read (it says the account: a message carries no credential), and
  the message answered as above. A watch is kept in the row, whole, before the state it is answered with is read, so
  a change committed after that state was read finds the row and is said.
* ``$disconnect``: the row is deleted.

**Who is asking** is the route table's one question (``who.Credentials``), asked of the handshake: a program sends
``Authorization: Bearer <token>`` (a personal token, or an access token for the API); a browser cannot set a header
on a WebSocket's handshake, so the token is also read from the address, ``?token=<token>``, as the local socket reads
its own; and a page of the service's own sends its session's cookie, which a browser sends with a WebSocket's
handshake to the page's own origin (``_bearer``). A cookie admits only a handshake whose ``Origin`` is the service's
(``same_origin``, which every handshake that names an ``Origin`` is held to). The handshake renews no session: the
page's other requests do.

**What CloudFront adds.** A handshake through CloudFront carries the host the viewer asked for
(``x-forwarded-host``), which a page's ``Origin`` is held to and the links the socket's events name are made from,
and the stage's origin secret (the events origin's custom header), and no viewer's address: the socket counts no
limit by address. A handshake without the secret did not come through CloudFront (the WebSocket API's own
``execute-api`` address) and is refused, ``403``, before any other gate (``function.through_cloudfront``); the
secret and any viewer's address are then dropped, and read no further.

**Limits.** API Gateway carries text alone (it closes a connection that sends a binary message, 1003, before this
module is asked) of at most 128 KiB a message, either way (1009 past it); it drops a connection that said and heard
nothing for 10 minutes (the page's keepalive, every four, keeps it) and ends any connection after 2 hours. A page
then connects again with its cursor and is told what changed since, so nothing is missed. A batch over
``MESSAGE_BYTES`` is said in several (``messages``): the events in order, each batch whole, the cursor on the last
alone (a page that leaves in between asks again from the cursor it had); a document whose own event is over it
cannot be said at all and is refused by its name, as one the socket cannot watch.

**A failure** of this module's while it answers a message ends the connection (``EventSocket.end``; the page sees
it closed, 1000), as the local socket's ends: the page connects again and is told what it then asks.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from collections import deque
from typing import Any, Callable
from urllib.parse import urlsplit

from cad._viewer.http_app import ApiError
from cad._viewer.response import Captured, Request, Response
from cad._viewer.url_norm import Query

from . import events
from .auth.basics import origin_of
from .storage import error_code, item, plain
from .who import Asker

__all__ = ["Connections", "EventSocket", "LIFE", "MESSAGE_BYTES", "admit", "handler", "messages", "not_upgraded",
           "same_origin"]

# How long a connection's row is kept: API Gateway ends every connection after 2 hours, and a row whose
# ``$disconnect`` never came goes a little after (the table's TTL, and no reader takes one past its time).
LIFE = 2 * 3600 + 600
# The most one message this service sends holds, in bytes: under API Gateway's 128 KiB, with room to spare.
MESSAGE_BYTES = 120_000
# What a page may say on its event socket: the local service's words for a message it cannot read.
SOCKET_SAYS = 'a message is {"watch": {"documents": [<id>], "places": [<place>]}, "cursor": <string or null>} or {"keepalive": true}'
_UPGRADE_HINT = "open it as a WebSocket of version 13 (RFC 6455)"
# What a handshake's headers may carry that the socket never reads (the module's **What CloudFront adds**).
_UNREAD = ("x-viewer-address", "x-cad-origin-secret")


def same_origin(request: Any) -> bool:
    """Whether a handshake comes from this service's own page, by the local socket's rule: no ``Origin`` (no
    browser's page: a program, held to the credential alone), or one whose host and port are the request's own
    ``Host``, or the first ``X-Forwarded-Host`` (CloudFront's function says the host a viewer asked there). A page can
    set neither header on a WebSocket's handshake."""
    origin = request.header("origin").strip()
    if not origin:
        return True

    def authority(scheme: str, netloc: str) -> tuple[str, int | None] | None:
        try:
            parts = urlsplit(f"{scheme}://{netloc.strip()}")
            port = parts.port or {"http": 80, "https": 443}.get(scheme)
        except ValueError:
            return None
        return (parts.hostname or "", port) if parts.hostname else None

    try:
        said = urlsplit(origin)
    except ValueError:
        return False
    if said.scheme not in ("http", "https") or said.path or said.query:
        return False
    page = authority(said.scheme, said.netloc)
    asked = [request.header("host"), request.header("x-forwarded-host").split(",")[0]]
    return page is not None and any(authority(said.scheme, host) == page for host in asked if host.strip())


def not_upgraded(asker: Asker) -> None:
    """``GET /api/events`` asked of the API function, which upgrades nothing: the local 426 (to someone the
    service knows: ``asker``)."""
    raise ApiError(426, "the service's events are a WebSocket: GET /api/events, upgraded", _UPGRADE_HINT,
                   [("upgrade", "websocket"), ("connection", "Upgrade")])


def _bearer(request: Request) -> Request:
    """The handshake as ``who`` is asked: with the address's ``token`` as its bearer token where it sent no
    ``Authorization`` (a browser's cannot); else as it came, its ``cookie`` header among its headers, which
    ``who.Credentials`` reads a page's session from where no ``Authorization`` came. A browser sends that cookie with
    any page's WebSocket to this origin, so ``admit`` holds every handshake to ``same_origin`` after it."""
    token = request.query.get("token")
    if not token or request.header("authorization"):
        return request
    return Request(raw_method=request.raw_method, path=request.path, query=request.query,
                   headers={**request.headers, "authorization": f"Bearer {token}"}, read_body=lambda: b"")


def admit(app: Any, request: Request) -> Asker:
    """Who a handshake comes from, where every gate admits it (the module's ``$connect``); else the gate's refusal
    (``ApiError``), in the local order: the credential (the route table's own gate, ``HostedApp._asker``: 401, or 403
    for a suspended account or a credential without ``cad:read``), the address, the origin."""
    asker = app._asker(_bearer(request))
    unknown = sorted({name for name, _value in request.query if name != "token"})
    if unknown:
        raise ApiError(400, f"the event socket names what it watches in its messages, not in {', '.join(unknown)}",
                       'send {"watch": {"documents": [...], "places": [...]}, "cursor": null} once it opens')
    if not same_origin(request):
        raise ApiError(403, f"a page of {request.header('origin')} may not open this service's event socket",
                       "open it from the service's own page")
    return asker


def _text(value: Any) -> str:
    """A batch, or a part of one, as the local socket writes it."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _size(value: Any) -> int:
    return len(_text(value).encode("utf-8"))


def messages(batch: dict[str, Any], most: int = MESSAGE_BYTES) -> list[str]:
    """``batch`` as the messages that say it (the module's **Limits**): one where it fits ``most`` bytes, else its
    events and then what it refused, in order, over several, each a batch of its own, the cursor on the last alone.
    An event that is over a message by itself is refused instead, by its name, and a refusal that is, without it."""
    whole = _text(batch)
    if len(whole.encode("utf-8")) <= most:
        return [whole]
    cursor = batch.get("cursor")
    room = most - _size({"events": [], "cursor": cursor, "refused": []})
    waiting = deque([("events", each) for each in batch["events"]] +
                    [("refused", each) for each in batch.get("refused") or ()])
    parts: list[dict[str, list]] = [{"events": [], "refused": []}]
    used = 0
    while waiting:
        key, each = waiting.popleft()
        length = _size(each) + 1
        if length > room:
            if key == "events":
                kind, name = ("document", "id") if each["event"] == "document" else ("place", "place")
                waiting.append(("refused", {"kind": kind, "name": each["data"].get(name), "error":
                                            f"what it is now is more than one message of this socket carries ({most} bytes)"}))
            else:
                waiting.append(("refused", {"kind": "watch", "error":
                                            f"a name of {len(str(each.get('name')))} characters is more than one "
                                            f"message of this socket carries ({most} bytes)"}))
            continue
        if used + length > room:
            parts.append({"events": [], "refused": []})
            used = 0
        parts[-1][key].append(each)
        used += length
    said = []
    for index, part in enumerate(parts):
        one: dict[str, Any] = {"events": part["events"], "cursor": cursor if index == len(parts) - 1 else None}
        if part["refused"]:
            one["refused"] = part["refused"]
        said.append(_text(one))
    return said


class Connections:
    """The connections table: ``connection`` (API Gateway's id of it) → its ``account`` and the credential that
    admitted it (``via``), the address it asked (``origin``), when it opened (``connected``) and until when it is
    kept (``expires``); and, once it said a watch, the ``documents`` and ``places`` it names, their digest
    (``named``) and the ``cursor`` of the feed as it was then, which a keepalive is answered with. The index
    ``account`` lists an account's."""

    def __init__(self, dynamodb: Any, table: str, *, clock: Callable[[], float] = time.time) -> None:
        self.dynamodb, self.table, self.clock = dynamodb, table, clock

    def open(self, connection: str, asker: Asker, origin: str) -> None:
        now = self.clock()
        self.dynamodb.put_item(TableName=self.table, Item=item({
            "connection": connection, "account": asker.account, "via": asker.via, "origin": origin,
            "connected": now, "expires": int(now) + LIFE}))

    def get(self, connection: str) -> dict[str, Any] | None:
        """The connection's row, or None for one that is not kept (any more)."""
        found = plain(self.dynamodb.get_item(TableName=self.table, Key=item({"connection": connection}),
                                             ConsistentRead=True).get("Item"))
        return found if found is not None and found["expires"] > self.clock() else None

    def watch(self, held: dict[str, Any], names: events.Names, cursor: str) -> bool:
        """Keep what the connection ``held`` (its row) watches now, in place of what it watched; False where its
        row went meanwhile (it closed)."""
        row = {**held, "documents": list(names.documents), "places": list(names.places), "named": names.named,
               "cursor": cursor}
        try:
            self.dynamodb.put_item(TableName=self.table, Item=item(row),
                                   ConditionExpression="attribute_exists(#connection)",
                                   ExpressionAttributeNames={"#connection": "connection"})
        except Exception as error:  # noqa: BLE001 -- only a row that went is taken
            if error_code(error) != "ConditionalCheckFailedException":
                raise
            return False
        held.update(row)
        return True

    def close(self, connection: str) -> None:
        self.dynamodb.delete_item(TableName=self.table, Key=item({"connection": connection}))

    def of(self, account: str) -> list[dict[str, Any]]:
        """The account's connections that are kept now."""
        found, start, now = [], None, self.clock()
        while True:
            more = {"ExclusiveStartKey": start} if start else {}
            page = self.dynamodb.query(
                TableName=self.table, IndexName="account", KeyConditionExpression="#account = :account",
                ExpressionAttributeNames={"#account": "account"},
                ExpressionAttributeValues=item({":account": account}), **more)
            found += [row for row in (plain(each) or {} for each in page.get("Items", [])) if row["expires"] > now]
            start = page.get("LastEvaluatedKey")
            if not start:
                return found


def send(api: Any, connections: Connections, connection: str, texts: list[str]) -> bool:
    """Say ``texts`` to a connection, in order, through the WebSocket API's management client (``api``); False for
    one that is gone, whose row is then deleted."""
    for text in texts:
        try:
            api.post_to_connection(ConnectionId=connection, Data=text.encode("utf-8"))
        except Exception as error:  # noqa: BLE001 -- only API Gateway's word for a connection that ended is taken
            if error_code(error) != "GoneException":
                raise
            connections.close(connection)
            return False
    return True


class EventSocket:
    """The WebSocket API's routes (the module) over the route table ``app``, the connections table and the API's
    management client (``api``: boto3's ``apigatewaymanagementapi``, which says a message to a connection)."""

    def __init__(self, app: Any, connections: Connections, api: Any) -> None:
        self.app, self.connections, self.api = app, connections, api

    def route(self, event: dict[str, Any]) -> dict[str, Any]:
        """Answer one call of the API's: a handshake, a message or a connection's end."""
        context = event.get("requestContext") or {}
        connection, route = context.get("connectionId"), context.get("routeKey")
        if route == "$connect":
            return self.connect(connection, event)
        if route == "$disconnect":
            self.connections.close(connection)
            return {"statusCode": 200}
        try:
            return self.message(connection, event)
        except Exception:  # noqa: BLE001 -- a mistake of ours, or a backend's refusal: logged whole, and the
            # connection ended, as the local socket's ends: its page connects again and is told what it then asks
            traceback.print_exc(file=sys.stderr)
            self.end(connection)
            return {"statusCode": 500}

    def end(self, connection: str) -> None:
        """End a connection from this side, and forget it."""
        try:
            self.api.delete_connection(ConnectionId=connection)
        except Exception as error:  # noqa: BLE001 -- only API Gateway's word for one that ended already is taken
            if error_code(error) != "GoneException":
                raise
        self.connections.close(connection)

    def connect(self, connection: str, event: dict[str, Any]) -> dict[str, Any]:
        """``$connect``: 200 for a handshake every gate admits, which API Gateway then answers as the upgrade; else
        the gate's refusal, its status the handshake's answer. A handshake that did not come through CloudFront (no
        origin secret: the WebSocket API's own address) is refused first, as the API function refuses such a request."""
        from .function import refused_direct, through_cloudfront  # the API function's own gate

        auth = getattr(self.app, "auth", None)
        secret = auth.origin_secret if auth is not None else None
        try:
            through = through_cloudfront(event.get("headers"), secret)
        except Exception:  # noqa: BLE001 -- logged whole; no handshake is admitted unchecked
            traceback.print_exc(file=sys.stderr)
            return refused_direct(None)
        if not through:
            return refused_direct(auth.origin if auth is not None else "")
        headers = {str(name).lower(): str(value) for name, value in (event.get("headers") or {}).items()
                   if str(name).lower() not in _UNREAD}
        query = [(str(name), str(value)) for name, values in (event.get("multiValueQueryStringParameters") or {}).items()
                 for value in values or ()]
        request = Request(raw_method="GET", path="/api/events", query=Query(query), headers=headers,
                          read_body=lambda: b"")
        captured = Captured()
        try:
            asker = admit(self.app, request)
            self.connections.open(connection, asker, origin_of(request))
            return {"statusCode": 200}
        except ApiError as refusal:
            refusal.send(Response(captured))
        except Exception as error:  # noqa: BLE001 -- a mistake of ours: logged whole, said by its kind alone
            traceback.print_exc(file=sys.stderr)
            ApiError(500, f"the hosted service failed to answer ({type(error).__name__})",
                     "this is a bug in the hosted service: report it with the request").send(Response(captured))
        finally:
            self.app.renewal(request, {}, [])  # a handshake's answer renews no session: forget it was due
        answered = dict(captured.headers)
        answered.pop("date", None)
        return {"statusCode": captured.status, "headers": answered, "body": captured.wfile.getvalue().decode("utf-8")}

    def message(self, connection: str, event: dict[str, Any]) -> dict[str, Any]:
        """``$default``: the batch a page's message is answered with, as the route's response; one that is several
        messages is said through the management client but for its last."""
        held = self.connections.get(connection)
        if held is None:  # a connection this service does not know (its row's time passed): ended, so it comes again
            self.end(connection)
            return {"statusCode": 410}
        body = event.get("body")
        # API Gateway hands a binary message over as base64: the socket speaks text alone.
        texts = messages(self.answer(held, None if event.get("isBase64Encoded") else body))
        if len(texts) > 1 and not send(self.api, self.connections, connection, texts[:-1]):
            return {"statusCode": 410}
        return {"statusCode": 200, "body": texts[-1]}

    def answer(self, held: dict[str, Any], message: Any) -> dict[str, Any]:
        """The batch a page's ``message`` is answered with: a watch's, a keepalive's empty one, or a refusal, read as
        the local socket reads it."""
        try:
            said = json.loads(message) if isinstance(message, str) else None
        except ValueError:
            said = None
        if isinstance(said, dict) and set(said) == {"keepalive"}:
            return {"events": [], "cursor": held.get("cursor")}
        watch = said.get("watch") if isinstance(said, dict) and set(said) <= {"watch", "cursor"} else None
        named = None
        if isinstance(watch, dict) and set(watch) <= {"documents", "places"}:
            named = [watch.get(key, []) for key in ("documents", "places")]
            if not all(isinstance(listed, list) and all(isinstance(each, str) for each in listed) for listed in named):
                named = None
        cursor = said.get("cursor") if isinstance(said, dict) else None
        if named is None or not (cursor is None or isinstance(cursor, str)):
            return {"events": [], "cursor": held.get("cursor"), "refused": [{"kind": "watch", "error": SOCKET_SAYS}]}
        names = events.Names.of(*named)
        account = held["account"]
        # The feed's number first, then the watch kept, then the state: a change after the number is said again by
        # the answer or, committed after the state was read, finds the watch and is said by the publisher.
        feed = self.app.store.feed(account)
        self.connections.watch(held, names, events.cursor_of(self.app.facts.instance, feed, names.named))
        return events.since(self.app, account, held["origin"], names, cursor, feed=feed)


def socket_of_environment(environ=os.environ) -> EventSocket:
    """The routes over the stack's tables and its WebSocket API, as the environment names them: the API function's
    own (``function.app_of_environment``), and ``CONNECTIONS_TABLE`` and ``EVENTS_ENDPOINT`` (the API's stage's
    address, which its management client is asked at)."""
    import boto3

    from . import function

    # The API function's module makes its route table as an instance starts: that one, in a function of the stack.
    app = function._APP if function._APP is not None and environ is os.environ else function.app_of_environment(environ)
    return EventSocket(app, Connections(app.store.dynamodb, environ["CONNECTIONS_TABLE"]),
                       boto3.client("apigatewaymanagementapi", region_name=environ.get("AWS_REGION"),
                                    endpoint_url=environ["EVENTS_ENDPOINT"]))


_SOCKET: EventSocket | None = None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The events function's entry: one call of the WebSocket API's."""
    global _SOCKET
    if _SOCKET is None:
        _SOCKET = socket_of_environment()
    return _SOCKET.route(event)


if os.environ.get("_HANDLER", "").startswith(f"{__name__}."):
    _SOCKET = socket_of_environment()  # made as the instance starts, before its first call
