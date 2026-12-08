"""Stand-ins for the S3 and DynamoDB clients the hosted service's function is given (``cad_fun.storage``), in memory.

Each takes the calls the service makes as boto3's low-level clients take them, with their arguments' names and
shapes, and answers or refuses as AWS does, an error carrying botocore's ``response`` (its ``Error`` ``Code``, and a
cancelled transaction's ``CancellationReasons``). Only what the service uses is here: S3's ``put_object`` (with
``IfNoneMatch`` and ``ChecksumSHA256``), ``head_object``, ``get_object`` and ``generate_presigned_url`` (a link this
stand-in reads back, ``fetch``); DynamoDB's ``get_item``, ``put_item``, ``query`` (a table's key or an index's, in
either order, a page at a time) and ``transact_write_items`` of puts, with the conditions the service writes
(``attribute_not_exists``, ``=``, joined by ``AND`` and ``OR``). The standard library alone: the function's package
is run with it in a process of its own.

For the event socket: DynamoDB's ``delete_item`` and ``batch_get_item``, and a table's stream (``FakeDynamoDB.stream``: the records a
function the stream calls is given, each write's new image); and ``FakeSockets``, the WebSocket API's management
client (``post_to_connection``, ``delete_connection``), which keeps what each open connection was told.
"""

from __future__ import annotations

import base64
import hashlib
import io
import re
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

__all__ = ["ClientError", "FakeDynamoDB", "FakeS3", "FakeSockets", "MESSAGE_BYTES", "TABLES"]

# The stack's tables (apps/hosted/aws/template.yaml): each one's key, and its indexes' keys.
TABLES = {
    "accounts": {"key": ("id", None)},
    "documents": {"key": ("id", None), "indexes": {"account-updated": ("account", "updated")}},
    "feed": {"key": ("account", "seq"), "stream": "NEW_IMAGE"},
    "tokens": {"key": ("digest", None)},
    "connections": {"key": ("connection", None), "indexes": {"account": ("account", None)}},
}
# How many items this stand-in reads in one ``batch_get_item``: fewer than it is asked for at once, so the rest come
# back to be asked again, as DynamoDB gives back what did not fit its answer.
BATCH_READ = 40
# The most a message of an API Gateway WebSocket API holds, either way.
MESSAGE_BYTES = 128 * 1024


class ClientError(Exception):
    """An AWS client's refusal, as botocore's carries it (``response``)."""

    def __init__(self, code: str, message: str = "", **extra: Any) -> None:
        super().__init__(f"{code}: {message}")
        self.response = {"Error": {"Code": code, "Message": message}, **extra}


class _Body:
    def __init__(self, data: bytes) -> None:
        self._data = io.BytesIO(data)

    def read(self) -> bytes:
        return self._data.read()


class FakeS3:
    """One account's worth of buckets, in memory."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict[str, Any]] = {}
        self.puts = 0

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str = "binary/octet-stream",
                   IfNoneMatch: str | None = None, ChecksumSHA256: str | None = None) -> dict[str, Any]:
        if ChecksumSHA256 is not None and base64.b64encode(hashlib.sha256(Body).digest()).decode() != ChecksumSHA256:
            raise ClientError("BadDigest", "the body is not the checksum it was sent with")
        if IfNoneMatch == "*" and (Bucket, Key) in self.objects:
            raise ClientError("PreconditionFailed", "At least one of the pre-conditions you specified did not hold")
        self.puts += 1
        self.objects[(Bucket, Key)] = {"Body": bytes(Body), "ContentType": ContentType}
        return {"ETag": '"' + hashlib.md5(Body).hexdigest() + '"'}

    def _object(self, bucket: str, key: str, code: str) -> dict[str, Any]:
        found = self.objects.get((bucket, key))
        if found is None:
            raise ClientError(code, "Not Found")
        return found

    def head_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        found = self._object(Bucket, Key, "404")
        return {"ContentLength": len(found["Body"]), "ContentType": found["ContentType"]}

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        found = self._object(Bucket, Key, "NoSuchKey")
        return {"Body": _Body(found["Body"]), "ContentLength": len(found["Body"]), "ContentType": found["ContentType"]}

    def generate_presigned_url(self, operation: str, *, Params: dict[str, Any], ExpiresIn: int) -> str:
        assert operation == "get_object", operation
        query = f"X-Amz-Expires={ExpiresIn}&expires-at={time.time() + ExpiresIn}"
        if "ResponseContentType" in Params:
            query += "&response-content-type=" + quote(Params["ResponseContentType"], safe="")
        return f"https://{Params['Bucket']}.s3.example/{quote(Params['Key'])}?{query}"

    def fetch(self, url: str) -> tuple[bytes, str]:
        """What a link this stand-in gave reads now: the bytes and the type they are answered as."""
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        if float(query["expires-at"][0]) < time.time():
            raise ClientError("AccessDenied", "Request has expired")
        found = self._object(parsed.hostname.split(".")[0], parsed.path.lstrip("/"), "NoSuchKey")
        return found["Body"], query.get("response-content-type", [found["ContentType"]])[0]


_CONDITION = re.compile(r"attribute_not_exists\((#\w+)\)|attribute_exists\((#\w+)\)|(#\w+)\s*(=|>|<)\s*(:\w+)")


def _number(typed: dict[str, Any]) -> float:
    return float(typed["N"])


class FakeDynamoDB:
    """The stack's tables (``TABLES``, by the names given for them), in memory."""

    def __init__(self, names: dict[str, str]) -> None:
        # names: the table's role in ``TABLES`` -> the name the service calls it by.
        self.schemas = {names[role]: TABLES[role] for role in names}
        self.items: dict[str, dict[tuple, dict[str, Any]]] = {name: {} for name in self.schemas}
        # Called before each transaction is checked, with its items: a test's other commit, made in between.
        self.before_transaction = None
        # Each table's stream, where it has one: the records not yet read (``stream``).
        self.streams: dict[str, list[dict[str, Any]]] = {name: [] for name, schema in self.schemas.items()
                                                         if schema.get("stream")}
        self._written = 0

    def table(self, role: str, name: str) -> None:
        """One more of the stack's tables (``TABLES``'s ``role``), called ``name``."""
        self.schemas[name] = TABLES[role]
        self.items[name] = {}
        if TABLES[role].get("stream"):
            self.streams[name] = []

    def _write(self, table: str, key: tuple, item: dict[str, Any] | None) -> None:
        """Write ``item`` at ``key`` (None: delete it), and say so in the table's stream where it has one."""
        before = self.items[table].get(key)
        if item is None:
            self.items[table].pop(key, None)
        else:
            self.items[table][key] = dict(item)
        if table in self.streams and (item is not None or before is not None):
            self._written += 1
            names = [name for name in self.schemas[table]["key"] if name]
            record: dict[str, Any] = {"Keys": {name: (item or before)[name] for name in names},
                                      "SequenceNumber": str(self._written), "StreamViewType": "NEW_IMAGE"}
            if item is not None:
                record["NewImage"] = dict(item)
            self.streams[table].append({"eventID": str(self._written), "eventSource": "aws:dynamodb",
                                        "eventName": "REMOVE" if item is None else "MODIFY" if before else "INSERT",
                                        "dynamodb": record})

    def stream(self, table: str) -> list[dict[str, Any]]:
        """The records of ``table``'s stream since it was last read, in order: what its function is called with."""
        records, self.streams[table] = self.streams[table], []
        return records

    def _key(self, table: str, values: dict[str, Any]) -> tuple:
        hash_key, range_key = self.schemas[table]["key"]
        key = (repr(values[hash_key]),)
        return key + ((repr(values[range_key]),) if range_key else ())

    def _holds(self, item: dict[str, Any] | None, expression: str | None, names: dict[str, str],
               values: dict[str, Any]) -> bool:
        """Whether ``item`` (None for none) meets a condition the service writes."""
        if not expression:
            return True
        item = item or {}
        for alternative in expression.split(" OR "):
            if all(self._meets(item, part.strip(), names, values) for part in alternative.split(" AND ")):
                return True
        return False

    def _meets(self, item: dict[str, Any], part: str, names: dict[str, str], values: dict[str, Any]) -> bool:
        match = _CONDITION.fullmatch(part)
        assert match, f"a condition this stand-in does not read: {part}"
        if match.group(1):
            return names[match.group(1)] not in item
        if match.group(2):
            return names[match.group(2)] in item
        have, want = item.get(names[match.group(3)]), values[match.group(5)]
        if have is None:
            return False
        if match.group(4) == "=":
            return have == want
        return _number(have) > _number(want) if match.group(4) == ">" else _number(have) < _number(want)

    def get_item(self, *, TableName: str, Key: dict[str, Any], ConsistentRead: bool = False) -> dict[str, Any]:
        found = self.items[TableName].get(self._key(TableName, Key))
        return {"Item": dict(found)} if found is not None else {}

    def batch_get_item(self, *, RequestItems: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """Up to ``BATCH_READ`` of the keys asked for, any order; the rest are ``UnprocessedKeys``, to ask again."""
        (table, asked), = RequestItems.items()
        keys = asked["Keys"]
        assert 0 < len(keys) <= 100 and len({self._key(table, key) for key in keys}) == len(keys), len(keys)
        found = [dict(self.items[table][self._key(table, key)]) for key in keys[:BATCH_READ]
                 if self._key(table, key) in self.items[table]]
        answer: dict[str, Any] = {"Responses": {table: found[::-1]}, "UnprocessedKeys": {}}
        if len(keys) > BATCH_READ:
            answer["UnprocessedKeys"] = {table: {"Keys": keys[BATCH_READ:], "ConsistentRead": asked.get("ConsistentRead", False)}}
        return answer

    def put_item(self, *, TableName: str, Item: dict[str, Any], ConditionExpression: str | None = None,
                 ExpressionAttributeNames: dict[str, str] | None = None,
                 ExpressionAttributeValues: dict[str, Any] | None = None) -> dict[str, Any]:
        key = self._key(TableName, Item)
        if not self._holds(self.items[TableName].get(key), ConditionExpression, ExpressionAttributeNames or {},
                           ExpressionAttributeValues or {}):
            raise ClientError("ConditionalCheckFailedException", "The conditional request failed")
        self._write(TableName, key, Item)
        return {}

    def delete_item(self, *, TableName: str, Key: dict[str, Any]) -> dict[str, Any]:
        self._write(TableName, self._key(TableName, Key), None)
        return {}

    def transact_write_items(self, *, TransactItems: list[dict[str, Any]]) -> dict[str, Any]:
        if self.before_transaction is not None:
            hook, self.before_transaction = self.before_transaction, None
            hook(TransactItems)
        reasons, writes = [], []
        for each in TransactItems:
            (operation, spec), = each.items()
            assert operation == "Put", operation
            table, item = spec["TableName"], spec["Item"]
            key = self._key(table, item)
            ok = self._holds(self.items[table].get(key), spec.get("ConditionExpression"),
                             spec.get("ExpressionAttributeNames") or {}, spec.get("ExpressionAttributeValues") or {})
            reasons.append({"Code": "None" if ok else "ConditionalCheckFailed"})
            writes.append((table, key, item))
        if any(reason["Code"] != "None" for reason in reasons):
            raise ClientError("TransactionCanceledException", "Transaction cancelled", CancellationReasons=reasons)
        for table, key, item in writes:
            self._write(table, key, item)
        return {}

    def query(self, *, TableName: str, KeyConditionExpression: str, ExpressionAttributeNames: dict[str, str],
              ExpressionAttributeValues: dict[str, Any], IndexName: str | None = None, ScanIndexForward: bool = True,
              Limit: int | None = None, ExclusiveStartKey: dict[str, Any] | None = None,
              ConsistentRead: bool = False) -> dict[str, Any]:
        schema = self.schemas[TableName]
        hash_key, range_key = schema["indexes"][IndexName] if IndexName else schema["key"]
        parts = KeyConditionExpression.split(" AND ")
        assert ExpressionAttributeNames[parts[0].split()[0]] == hash_key, KeyConditionExpression
        found = [item for item in self.items[TableName].values()
                 if hash_key in item and self._holds(item, parts[0], ExpressionAttributeNames, ExpressionAttributeValues)
                 and all(self._meets(item, part, ExpressionAttributeNames, ExpressionAttributeValues) for part in parts[1:])]
        if range_key:
            found = [item for item in found if range_key in item]
            found.sort(key=lambda item: _number(item[range_key]) if "N" in item[range_key] else item[range_key]["S"],
                       reverse=not ScanIndexForward)
        if ExclusiveStartKey is not None:
            table_key = self._key(TableName, ExclusiveStartKey)
            at = next(index for index, item in enumerate(found) if self._key(TableName, item) == table_key)
            found = found[at + 1:]
        answer: dict[str, Any] = {"Items": [dict(item) for item in found[:Limit]]}
        if Limit is not None and len(found) > Limit:
            last = found[Limit - 1]
            keys = {name for name in (*schema["key"], hash_key, range_key) if name}
            answer["LastEvaluatedKey"] = {name: last[name] for name in keys}
        answer["Count"] = len(answer["Items"])
        return answer


class FakeSockets:
    """A WebSocket API's management client: the connections open now (``open``, which a test's handshake adds to) and
    what each was told, in order (``sent``), as text."""

    def __init__(self) -> None:
        self.open: set[str] = set()
        self.sent: dict[str, list[str]] = {}
        self.closed: list[str] = []
        # Called before each message is said, with the connection and the message: a test's refusal, raised.
        self.before_post = None

    def _held(self, connection: str) -> None:
        if connection not in self.open:
            raise ClientError("GoneException", f"the connection {connection} is gone")

    def post_to_connection(self, *, ConnectionId: str, Data: bytes) -> dict[str, Any]:
        if len(Data) > MESSAGE_BYTES:
            raise ClientError("PayloadTooLargeException", "the message is over 128 KB")
        self._held(ConnectionId)
        if self.before_post is not None:
            self.before_post(ConnectionId, Data)
        self.sent.setdefault(ConnectionId, []).append(Data.decode("utf-8"))
        return {}

    def delete_connection(self, *, ConnectionId: str) -> dict[str, Any]:
        self._held(ConnectionId)
        self.open.discard(ConnectionId)
        self.closed.append(ConnectionId)
        return {}
