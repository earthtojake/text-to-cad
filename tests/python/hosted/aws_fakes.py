"""Stand-ins for the clients the hosted service's function is given (``cad_fun.storage``, ``cad_fun.auth``), in
memory.

Each takes the calls the service makes as boto3's low-level clients take them, with their arguments' names and
shapes, and answers or refuses as AWS does, an error carrying botocore's ``response`` (its ``Error`` ``Code``, and a
cancelled transaction's ``CancellationReasons``). Only what the service uses is here: S3's ``put_object`` (with
``IfNoneMatch`` and ``ChecksumSHA256``), ``head_object``, ``get_object`` (whole, or a ``Range``), ``copy_object``,
``list_objects_v2``, ``delete_objects`` and
``generate_presigned_url`` (a link this stand-in reads back, ``fetch``); DynamoDB's ``get_item``, ``put_item``,
``update_item`` (``SET`` of a value, a sum, ``if_not_exists`` and ``list_append``; ``REMOVE``; the item before
or after it), ``delete_item``, ``query`` (a
table's key or an index's, in either order, a page at a time, ``begins_with`` among its key's conditions) and
``transact_write_items`` of puts and updates, with the conditions the service writes (``attribute_exists``,
``attribute_not_exists``, a comparison with a value or another attribute, joined by ``AND`` and ``OR``); SSM's
``get_parameters_by_path``; SES's ``send_email``, kept (``FakeSes.sent``); and an ``Http`` whose answers a test
gives (``FakeHttp``). The standard library alone: the function's package is run with it in a process of its own.

For the event socket: a table's stream (``FakeDynamoDB.stream``: the records a function the stream calls is given,
each write's new image), DynamoDB's ``batch_get_item``, and ``FakeSockets``, the WebSocket API's management client
(``post_to_connection``, ``delete_connection``), which keeps what each open connection was told.

For moderation: the moderation table, and SNS's ``publish`` (``FakeSns``), which keeps each message.

For the sweeper: each object's ``LastModified`` (by the clock given) and a listing's ``StartAfter``; DynamoDB's
``batch_write_item``, a query's pages as small as a test asks (``page_items``), and its refusal of a name or value no
expression uses; and ``FakeLambda``, which keeps each function called without waiting for it.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import io
import json
import re
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

__all__ = ["ClientError", "FakeDynamoDB", "FakeHttp", "FakeLambda", "FakeS3", "FakeSes", "FakeSns", "FakeSockets",
           "FakeSsm", "MESSAGE_BYTES", "TABLES"]

# The stack's tables (apps/hosted/template.yaml): each one's key, and its indexes' keys.
TABLES = {
    "accounts": {"key": ("id", None), "indexes": {"sweep-due": ("sweep_queue", "sweep_due")}},
    "documents": {"key": ("id", None), "indexes": {"account-updated": ("account", "updated")}},
    "feed": {"key": ("account", "seq"), "stream": "NEW_IMAGE"},
    "tokens": {"key": ("digest", None), "indexes": {"account-created": ("account", "created")}},
    "identities": {"key": ("id", None)},
    "sessions": {"key": ("digest", None), "indexes": {"account": ("account", None)}},
    "codes": {"key": ("id", None)},
    "oauth": {"key": ("pk", "sk")},
    "connections": {"key": ("connection", None), "indexes": {"account": ("account", None)}},
    "views": {"key": ("account", "key")},
    "moderation": {"key": ("pk", "sk")},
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


def _etag(body: bytes) -> str:
    return '"' + hashlib.md5(body).hexdigest() + '"'


class FakeS3:
    """One account's worth of buckets, in memory."""

    def __init__(self, clock: Any = time.time) -> None:
        self.objects: dict[tuple[str, str], dict[str, Any]] = {}
        self.puts = 0
        # What each object's ``LastModified`` is read from (a test's clock).
        self.clock = clock
        # Called before each ``delete_objects``, with its keys: a test's commit, made in between.
        self.before_delete = None

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str = "binary/octet-stream",
                   IfNoneMatch: str | None = None, ChecksumSHA256: str | None = None) -> dict[str, Any]:
        if ChecksumSHA256 is not None and base64.b64encode(hashlib.sha256(Body).digest()).decode() != ChecksumSHA256:
            raise ClientError("BadDigest", "the body is not the checksum it was sent with")
        if IfNoneMatch == "*" and (Bucket, Key) in self.objects:
            raise ClientError("PreconditionFailed", "At least one of the pre-conditions you specified did not hold")
        self.puts += 1
        self.objects[(Bucket, Key)] = {"Body": bytes(Body), "ContentType": ContentType, "LastModified": self.clock()}
        return {"ETag": '"' + hashlib.md5(Body).hexdigest() + '"'}

    def _object(self, bucket: str, key: str, code: str) -> dict[str, Any]:
        found = self.objects.get((bucket, key))
        if found is None:
            raise ClientError(code, "Not Found")
        return found

    def head_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        found = self._object(Bucket, Key, "404")
        return {"ContentLength": len(found["Body"]), "ContentType": found["ContentType"], "ETag": _etag(found["Body"])}

    def get_object(self, *, Bucket: str, Key: str, Range: str | None = None) -> dict[str, Any]:
        """The object, or the part ``Range`` (``bytes=<first>-<last>``) asks for, as S3 answers it: ``ContentRange``,
        its last byte clamped to the object; ``InvalidRange`` for a first byte past its end."""
        found = self._object(Bucket, Key, "NoSuchKey")
        body = found["Body"]
        answer = {"ContentType": found["ContentType"], "ETag": _etag(body)}
        if Range is None:
            return {**answer, "Body": _Body(body), "ContentLength": len(body)}
        first, last = (int(each) for each in re.fullmatch(r"bytes=(\d+)-(\d+)", Range).groups())
        if first >= len(body):
            raise ClientError("InvalidRange", "The requested range is not satisfiable")
        last = min(last, len(body) - 1)
        return {**answer, "Body": _Body(body[first:last + 1]), "ContentLength": last - first + 1,
                "ContentRange": f"bytes {first}-{last}/{len(body)}"}

    def copy_object(self, *, Bucket: str, Key: str, CopySource: dict[str, str], ContentType: str = "",
                    MetadataDirective: str = "COPY") -> dict[str, Any]:
        found = self._object(CopySource["Bucket"], CopySource["Key"], "NoSuchKey")
        self.objects[(Bucket, Key)] = {"Body": found["Body"], "ContentType": ContentType or found["ContentType"],
                                       "LastModified": self.clock()}
        return {"CopyObjectResult": {"ETag": _etag(found["Body"])}}

    def generate_presigned_url(self, operation: str, *, Params: dict[str, Any], ExpiresIn: int) -> str:
        assert operation in ("get_object", "put_object"), operation
        query = f"X-Amz-Expires={ExpiresIn}&expires-at={time.time() + ExpiresIn}"
        if "ResponseContentType" in Params:
            query += "&response-content-type=" + quote(Params["ResponseContentType"], safe="")
        if "ResponseContentDisposition" in Params:
            query += "&response-content-disposition=" + quote(Params["ResponseContentDisposition"], safe="")
        if operation == "put_object":
            # What a signature binds: the headers the PUT must be sent with, and their values.
            signed = {"content-length": str(Params["ContentLength"]), "content-type": Params["ContentType"],
                      "x-amz-checksum-sha256": Params["ChecksumSHA256"], "if-none-match": Params["IfNoneMatch"]}
            query += "&method=PUT&signed=" + quote(json.dumps(signed, sort_keys=True), safe="")
        return f"https://{Params['Bucket']}.s3.example/{quote(Params['Key'])}?{query}"

    def put(self, url: str, body: bytes, headers: dict[str, str]) -> int:
        """A PUT of ``body`` with ``headers`` to a link this stand-in gave: S3's status (``200``, ``403`` for a
        header that is not the one signed or a link expired, ``400`` for bytes that are not their checksum or length,
        ``412`` for a key that holds bytes already)."""
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        if query.get("method") != ["PUT"] or float(query["expires-at"][0]) < time.time():
            return 403
        signed = json.loads(query["signed"][0])
        given = {key.lower(): value for key, value in headers.items()}
        if any(given.get(key) != value for key, value in signed.items()):
            return 403
        if int(signed["content-length"]) != len(body):
            return 400
        try:
            self.put_object(Bucket=parsed.hostname.split(".")[0], Key=parsed.path.lstrip("/"), Body=body,
                            ContentType=signed["content-type"], IfNoneMatch=signed["if-none-match"],
                            ChecksumSHA256=signed["x-amz-checksum-sha256"])
        except ClientError as error:
            return 412 if error.response["Error"]["Code"] == "PreconditionFailed" else 400
        return 200

    def list_objects_v2(self, *, Bucket: str, Prefix: str = "", ContinuationToken: str | None = None,
                        StartAfter: str | None = None, MaxKeys: int = 1000) -> dict[str, Any]:
        keys = sorted(key for bucket, key in self.objects if bucket == Bucket and key.startswith(Prefix))
        for after in (ContinuationToken, StartAfter):
            if after is not None:
                keys = [key for key in keys if key > after]
        page = keys[:MaxKeys]
        answer: dict[str, Any] = {"KeyCount": len(page), "IsTruncated": len(keys) > MaxKeys}
        if page:
            answer["Contents"] = [{"Key": key, "Size": len(self.objects[(Bucket, key)]["Body"]),
                                   "LastModified": datetime.datetime.fromtimestamp(
                                       self.objects[(Bucket, key)]["LastModified"], datetime.timezone.utc)}
                                  for key in page]
        if len(keys) > MaxKeys:
            answer["NextContinuationToken"] = page[-1]
        return answer

    def delete_objects(self, *, Bucket: str, Delete: dict[str, Any]) -> dict[str, Any]:
        assert len(Delete["Objects"]) <= 1000
        if self.before_delete is not None:
            hook, self.before_delete = self.before_delete, None
            hook([each["Key"] for each in Delete["Objects"]])
        for each in Delete["Objects"]:
            self.objects.pop((Bucket, each["Key"]), None)
        return {} if Delete.get("Quiet") else {"Deleted": [{"Key": each["Key"]} for each in Delete["Objects"]]}

    def fetch(self, url: str) -> tuple[bytes, str]:
        """What a link this stand-in gave reads now: the bytes and the type they are answered as."""
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        if float(query["expires-at"][0]) < time.time():
            raise ClientError("AccessDenied", "Request has expired")
        found = self._object(parsed.hostname.split(".")[0], parsed.path.lstrip("/"), "NoSuchKey")
        return found["Body"], query.get("response-content-type", [found["ContentType"]])[0]


_CONDITION = re.compile(r"attribute_not_exists\((#\w+)\)|attribute_exists\((#\w+)\)|begins_with\((#\w+),\s*(:\w+)\)"
                        r"|(#\w+)\s*(<=|>=|=|>|<)\s*([:#]\w+)")


def _number(typed: dict[str, Any]) -> float:
    return float(typed["N"])


def _order(typed: dict[str, Any]) -> Any:
    return _number(typed) if "N" in typed else typed["S"]


def _top(text: str, separator: str = ",") -> list[str]:
    """``text`` split at each ``separator`` outside parentheses."""
    parts, depth, start = [], 0, 0
    for at, character in enumerate(text):
        depth += character == "("
        depth -= character == ")"
        if character == separator and depth == 0:
            parts.append(text[start:at].strip())
            start = at + 1
    return [*parts, text[start:].strip()]


def _used(names: dict[str, str] | None, values: dict[str, Any] | None, *expressions: str | None) -> None:
    """Refuse a name or value given and no expression uses, as DynamoDB does (a ValidationException)."""
    said = set(re.findall(r"[#:]\w+", " ".join(each for each in expressions if each)))
    unused = [key for key in (*(names or {}), *(values or {})) if key not in said]
    if unused:
        raise ClientError("ValidationException", f"Value provided in ExpressionAttribute* unused in expressions: {unused}")


def _sum(a: dict[str, Any], b: dict[str, Any], sign: int) -> dict[str, Any]:
    total = _number(a) + sign * _number(b)
    return {"N": str(int(total)) if total == int(total) else repr(total)}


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
        # The most items one ``query`` answers before its ``LastEvaluatedKey`` (DynamoDB's is a megabyte of them).
        self.page_items: int | None = None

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
        if match.group(3):
            have = item.get(names[match.group(3)])
            return have is not None and "S" in have and have["S"].startswith(values[match.group(4)]["S"])
        other = match.group(7)
        have = item.get(names[match.group(5)])
        want = item.get(names[other]) if other.startswith("#") else values[other]
        if have is None or want is None:
            return False
        operator = match.group(6)
        if operator == "=":
            return have == want
        a, b = _order(have), _order(want)
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[operator]

    def _operand(self, item: dict[str, Any], text: str, names: dict[str, str], values: dict[str, Any]) -> Any:
        text = text.strip()
        if text.startswith("if_not_exists(") and text.endswith(")"):
            name, fallback = _top(text[len("if_not_exists("):-1])
            return item.get(names[name]) or self._operand(item, fallback, names, values)
        if text.startswith("list_append(") and text.endswith(")"):
            a, b = (self._operand(item, each, names, values) for each in _top(text[len("list_append("):-1]))
            assert a is not None and b is not None, f"list_append of nothing: {text}"
            return {"L": [*a["L"], *b["L"]]}
        if text.startswith("#"):
            return item.get(names[text])
        return values[text]

    def _value(self, item: dict[str, Any], text: str, names: dict[str, str], values: dict[str, Any]) -> Any:
        for sign, operator in ((1, "+"), (-1, "-")):
            parts = _top(text, operator)
            if len(parts) == 2:
                a, b = (self._operand(item, each, names, values) for each in parts)
                assert a is not None, f"an attribute that is not there, in a sum: {text}"
                return _sum(a, b, sign)
        found = self._operand(item, text, names, values)
        assert found is not None, f"an attribute that is not there: {text}"
        return found

    def _updated(self, item: dict[str, Any] | None, key: dict[str, Any], expression: str, names: dict[str, str],
                 values: dict[str, Any]) -> dict[str, Any]:
        """``item`` (None: a new one, of ``key``) as an update expression the service writes leaves it."""
        new = dict(item) if item is not None else dict(key)
        clauses = re.split(r"\b(SET|REMOVE)\s+", expression.strip())
        assert clauses[0] == "", f"an update this stand-in does not read: {expression}"
        for action, body in zip(clauses[1::2], clauses[2::2], strict=True):
            for each in _top(body):
                if action == "REMOVE":
                    new.pop(names[each], None)
                    continue
                name, value = each.split("=", 1)
                new[names[name.strip()]] = self._value(item or {}, value, names, values)
        return new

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
        _used(ExpressionAttributeNames, ExpressionAttributeValues, ConditionExpression)
        key = self._key(TableName, Item)
        if not self._holds(self.items[TableName].get(key), ConditionExpression, ExpressionAttributeNames or {},
                           ExpressionAttributeValues or {}):
            raise ClientError("ConditionalCheckFailedException", "The conditional request failed")
        self._write(TableName, key, Item)
        return {}

    def update_item(self, *, TableName: str, Key: dict[str, Any], UpdateExpression: str,
                    ConditionExpression: str | None = None, ExpressionAttributeNames: dict[str, str] | None = None,
                    ExpressionAttributeValues: dict[str, Any] | None = None,
                    ReturnValues: str = "NONE") -> dict[str, Any]:
        _used(ExpressionAttributeNames, ExpressionAttributeValues, UpdateExpression, ConditionExpression)
        key = self._key(TableName, Key)
        names, values = ExpressionAttributeNames or {}, ExpressionAttributeValues or {}
        held = self.items[TableName].get(key)
        if not self._holds(held, ConditionExpression, names, values):
            raise ClientError("ConditionalCheckFailedException", "The conditional request failed")
        new = self._updated(held, Key, UpdateExpression, names, values)
        self._write(TableName, key, new)
        assert ReturnValues in ("NONE", "ALL_NEW", "ALL_OLD"), ReturnValues
        if ReturnValues == "ALL_OLD":
            return {"Attributes": dict(held)} if held is not None else {}
        return {"Attributes": dict(new)} if ReturnValues == "ALL_NEW" else {}

    def delete_item(self, *, TableName: str, Key: dict[str, Any], ConditionExpression: str | None = None,
                    ExpressionAttributeNames: dict[str, str] | None = None,
                    ExpressionAttributeValues: dict[str, Any] | None = None,
                    ReturnValues: str = "NONE") -> dict[str, Any]:
        _used(ExpressionAttributeNames, ExpressionAttributeValues, ConditionExpression)
        key = self._key(TableName, Key)
        held = self.items[TableName].get(key)
        if not self._holds(held, ConditionExpression, ExpressionAttributeNames or {}, ExpressionAttributeValues or {}):
            raise ClientError("ConditionalCheckFailedException", "The conditional request failed")
        self._write(TableName, key, None)
        return {"Attributes": dict(held)} if ReturnValues == "ALL_OLD" and held is not None else {}

    def transact_write_items(self, *, TransactItems: list[dict[str, Any]]) -> dict[str, Any]:
        if self.before_transaction is not None:
            hook, self.before_transaction = self.before_transaction, None
            hook(TransactItems)
        reasons, writes, touched = [], [], set()
        for each in TransactItems:
            (operation, spec), = each.items()
            assert operation in ("Put", "Update", "Delete", "ConditionCheck"), operation
            table = spec["TableName"]
            names, values = spec.get("ExpressionAttributeNames") or {}, spec.get("ExpressionAttributeValues") or {}
            _used(names, values, spec.get("UpdateExpression"), spec.get("ConditionExpression"))
            key = self._key(table, spec["Item"] if operation == "Put" else spec["Key"])
            # DynamoDB refuses a transaction that names one item twice (a ValidationException).
            assert (table, key) not in touched, f"a transaction names {table} {key} twice"
            touched.add((table, key))
            held = self.items[table].get(key)
            ok = self._holds(held, spec.get("ConditionExpression"), names, values)
            reasons.append({"Code": "None" if ok else "ConditionalCheckFailed"})
            if operation == "ConditionCheck":
                continue
            item = spec["Item"] if operation == "Put" else None if operation == "Delete" else (
                self._updated(held, spec["Key"], spec["UpdateExpression"], names, values) if ok else {})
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
        _used(ExpressionAttributeNames, ExpressionAttributeValues, KeyConditionExpression)
        assert not (IndexName and ConsistentRead), "an index is never read consistently"
        schema = self.schemas[TableName]
        hash_key, range_key = schema["indexes"][IndexName] if IndexName else schema["key"]
        if self.page_items is not None:
            Limit = min(Limit or self.page_items, self.page_items)
        parts = KeyConditionExpression.split(" AND ")
        assert ExpressionAttributeNames[parts[0].split()[0]] == hash_key, KeyConditionExpression
        found = [item for item in self.items[TableName].values()
                 if hash_key in item and self._holds(item, parts[0], ExpressionAttributeNames, ExpressionAttributeValues)
                 and all(self._meets(item, part, ExpressionAttributeNames, ExpressionAttributeValues) for part in parts[1:])]
        # In the order of the range key, else of the table's key (DynamoDB's own, for an index of no range key).
        def place(item: dict[str, Any]) -> tuple:
            return (_order(item[range_key]) if range_key else 0, self._key(TableName, item))

        if range_key:
            found = [item for item in found if range_key in item]
        found.sort(key=place, reverse=not ScanIndexForward)
        if ExclusiveStartKey is not None:
            # After the page before's last item, though it may be gone since: DynamoDB starts after its key.
            start = place(ExclusiveStartKey)
            found = [item for item in found if (place(item) > start if ScanIndexForward else place(item) < start)]
        answer: dict[str, Any] = {"Items": [dict(item) for item in found[:Limit]]}
        if Limit is not None and len(found) > Limit:
            last = found[Limit - 1]
            keys = {name for name in (*schema["key"], hash_key, range_key) if name}
            answer["LastEvaluatedKey"] = {name: last[name] for name in keys}
        answer["Count"] = len(answer["Items"])
        return answer


    def batch_write_item(self, *, RequestItems: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
        """Each put or delete asked for (25 at most, no item twice), none of them left to ask again."""
        asked = [(table, each) for table, writes in RequestItems.items() for each in writes]
        assert 0 < len(asked) <= 25, len(asked)
        keys = set()
        for table, each in asked:
            (operation, spec), = each.items()
            key = self._key(table, spec["Item"] if operation == "PutRequest" else spec["Key"])
            assert (table, key) not in keys, f"a batch names {table} {key} twice"
            keys.add((table, key))
            self._write(table, key, spec["Item"] if operation == "PutRequest" else None)
        return {"UnprocessedItems": {}}


class FakeLambda:
    """Lambda: each function called without waiting for it (``InvocationType`` ``Event``), kept (``invoked``: its
    name and its event)."""

    def __init__(self) -> None:
        self.invoked: list[tuple[str, dict[str, Any]]] = []

    def invoke(self, *, FunctionName: str, InvocationType: str, Payload: bytes) -> dict[str, Any]:
        assert InvocationType == "Event", InvocationType
        self.invoked.append((FunctionName, json.loads(Payload)))
        return {"StatusCode": 202}


class FakeSsm:
    """Parameter Store's parameters, by name (``parameters``), each a SecureString read decrypted."""

    def __init__(self, parameters: dict[str, str] | None = None) -> None:
        self.parameters = dict(parameters or {})
        self.reads = 0

    def get_parameters_by_path(self, *, Path: str, WithDecryption: bool = False, Recursive: bool = False,
                               NextToken: str | None = None) -> dict[str, Any]:
        assert WithDecryption
        self.reads += 1
        under = Path.rstrip("/") + "/"
        names = sorted(name for name in self.parameters
                       if name.startswith(under) and (Recursive or "/" not in name[len(under):]))
        start = int(NextToken or 0)
        page = names[start:start + 10]
        answer: dict[str, Any] = {"Parameters": [{"Name": name, "Type": "SecureString", "Value": self.parameters[name]}
                                                 for name in page]}
        if start + 10 < len(names):
            answer["NextToken"] = str(start + 10)
        return answer


class FakeSes:
    """SES (``sesv2``): each mail sent, kept (``sent``)."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send_email(self, **mail: Any) -> dict[str, Any]:
        self.sent.append(mail)
        return {"MessageId": f"m{len(self.sent)}"}


class FakeSns:
    """SNS's ``publish``: each message kept (``sent``), to a topic a test names; ``fails`` refuses them all."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.fails = False

    def publish(self, *, TopicArn: str, Message: str, Subject: str | None = None) -> dict[str, Any]:
        if self.fails:
            raise ClientError("InternalError", "the topic refused the message")
        assert len(Message.encode()) <= 256 * 1024 and (Subject is None or len(Subject) <= 100), "SNS refuses it"
        self.sent.append({"topic": TopicArn, "subject": Subject, "message": Message})
        return {"MessageId": str(len(self.sent))}


class FakeHttp:
    """``cad_fun.auth.settings.Http``: each request kept (``asked``), answered by the first of ``answers`` whose
    method and address match (``(method, url) -> (status, headers, body)``, or a callable of the request)."""

    def __init__(self) -> None:
        self.answers: dict[tuple[str, str], Any] = {}
        self.asked: list[dict[str, Any]] = []

    def request(self, method: str, url: str, headers: Any, body: bytes | None = None, *, timeout: float = 10,
                limit: int = 1 << 20) -> tuple[int, dict[str, str], bytes | None]:
        self.asked.append({"method": method, "url": url, "headers": dict(headers), "body": body, "timeout": timeout})
        found = self.answers.get((method, url))
        if found is None:
            raise OSError(f"no answer for {method} {url}")
        status, answered, data = found(body) if callable(found) else found
        return status, dict(answered), None if data is not None and len(data) > limit else data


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


def with_forms(s3: Any) -> None:
    """The stand-in bucket given what a task's links and their settling ask of S3 beside the rest: a form signed
    (``generate_presigned_post``), an object's checksum where it was written with one, and a copy."""
    head = s3.head_object

    def generate_presigned_post(*, Bucket: str, Key: str, Fields: dict[str, str], Conditions: list[Any],
                                ExpiresIn: int) -> dict[str, Any]:
        assert Key.endswith("${filename}"), Key
        policy = {"expires-at": time.time() + ExpiresIn,
                  "conditions": [*Conditions, {"bucket": Bucket}, ["starts-with", "$key", Key[:-len("${filename}")]]]}
        return {"url": f"https://{Bucket}.s3.example/", "fields": {**Fields, "key": Key, "policy": json.dumps(policy)}}

    def head_object(*, Bucket: str, Key: str, ChecksumMode: str | None = None) -> dict[str, Any]:
        found = head(Bucket=Bucket, Key=Key)
        held = s3.objects[(Bucket, Key)]
        if ChecksumMode == "ENABLED" and held.get("Checksum"):
            found.update({"ChecksumSHA256": held["Checksum"], "ChecksumType": "FULL_OBJECT"})
        return found

    def copy_object(*, Bucket: str, Key: str, CopySource: dict[str, str], ContentType: str, MetadataDirective: str,
                    CopySourceIfMatch: str | None = None, ChecksumAlgorithm: str | None = None) -> dict[str, Any]:
        assert MetadataDirective == "REPLACE" and ChecksumAlgorithm in (None, "SHA256")
        source = s3._object(CopySource["Bucket"], CopySource["Key"], "NoSuchKey")
        # What a task's form can write (``tmp/tasks/<account>/<task>/...``) is copied as it was when it was read,
        # which S3 holds a copy to by the ETag it is told.
        if re.match(r"tmp/tasks/[^/]+/[^/.]+/", CopySource["Key"]):
            assert CopySourceIfMatch, "a file a form can write is copied by the ETag it was read with"
        if CopySourceIfMatch is not None and CopySourceIfMatch != head(Bucket=CopySource["Bucket"],
                                                                         Key=CopySource["Key"])["ETag"]:
            raise ClientError("PreconditionFailed", "At least one of the pre-conditions you specified did not hold")
        body = source["Body"]
        s3.objects[(Bucket, Key)] = {"Body": body, "ContentType": ContentType, "LastModified": s3.clock()}
        answer = {"ETag": head(Bucket=Bucket, Key=Key)["ETag"]}
        if ChecksumAlgorithm or source.get("Checksum"):  # S3's own SHA-256 of the copy, as it answers one
            checksum = base64.b64encode(hashlib.sha256(body).digest()).decode()
            s3.objects[(Bucket, Key)]["Checksum"] = checksum
            answer.update({"ChecksumSHA256": checksum, "ChecksumType": "FULL_OBJECT"})
        return {"CopyObjectResult": answer}

    # An object written in parts, as a read's long answer is (``cad_fun.pieces``): a part copied out of another
    # object, by its range, must be 5 MiB at least unless it is the last, as S3 has it.
    uploads: dict[str, dict[str, Any]] = {}

    def create_multipart_upload(*, Bucket: str, Key: str, ContentType: str) -> dict[str, Any]:
        ident = f"upload-{len(uploads) + 1}"
        uploads[ident] = {"at": (Bucket, Key), "type": ContentType, "parts": {}}
        return {"UploadId": ident}

    def upload_part_copy(*, Bucket: str, Key: str, UploadId: str, PartNumber: int, CopySource: dict[str, str],
                         CopySourceRange: str) -> dict[str, Any]:
        first, last = (int(each) for each in CopySourceRange.removeprefix("bytes=").split("-"))
        body = s3._object(CopySource["Bucket"], CopySource["Key"], "NoSuchKey")["Body"]
        assert last < len(body), (last, len(body))
        uploads[UploadId]["parts"][PartNumber] = body[first:last + 1]
        return {"CopyPartResult": {"ETag": f'"part-{PartNumber}"'}}

    def upload_part(*, Bucket: str, Key: str, UploadId: str, PartNumber: int, Body: bytes) -> dict[str, Any]:
        uploads[UploadId]["parts"][PartNumber] = bytes(Body)
        return {"ETag": f'"part-{PartNumber}"'}

    def complete_multipart_upload(*, Bucket: str, Key: str, UploadId: str,
                                  MultipartUpload: dict[str, Any]) -> dict[str, Any]:
        held = uploads.pop(UploadId)
        numbers = [each["PartNumber"] for each in MultipartUpload["Parts"]]
        assert numbers == sorted(held["parts"]) and held["at"] == (Bucket, Key), (numbers, held["at"])
        if any(len(held["parts"][number]) < 5 * 2**20 for number in numbers[:-1]):
            raise ClientError("EntityTooSmall", "Your proposed upload is smaller than the minimum allowed size")
        s3.objects[(Bucket, Key)] = {"Body": b"".join(held["parts"][number] for number in numbers),
                                     "ContentType": held["type"], "LastModified": s3.clock()}
        return {}

    def abort_multipart_upload(*, Bucket: str, Key: str, UploadId: str) -> dict[str, Any]:
        uploads.pop(UploadId, None)
        return {}

    s3.generate_presigned_post, s3.head_object, s3.copy_object = generate_presigned_post, head_object, copy_object
    s3.create_multipart_upload, s3.upload_part_copy, s3.upload_part = create_multipart_upload, upload_part_copy, upload_part
    s3.complete_multipart_upload, s3.abort_multipart_upload = complete_multipart_upload, abort_multipart_upload
    s3.uploads = uploads
