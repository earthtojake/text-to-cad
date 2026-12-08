"""Stand-ins for the clients the hosted service's function is given (``cad_fun.storage``, ``cad_fun.auth``), in
memory.

Each takes the calls the service makes as boto3's low-level clients take them, with their arguments' names and
shapes, and answers or refuses as AWS does, an error carrying botocore's ``response`` (its ``Error`` ``Code``, and a
cancelled transaction's ``CancellationReasons``). Only what the service uses is here: S3's ``put_object`` (with
``IfNoneMatch`` and ``ChecksumSHA256``), ``head_object``, ``get_object``, ``list_objects_v2``, ``delete_objects`` and
``generate_presigned_url`` (a link this stand-in reads back, ``fetch``); DynamoDB's ``get_item``, ``put_item``,
``update_item`` (``SET`` of a value, a sum, ``if_not_exists`` and ``list_append``), ``delete_item``, ``query`` (a
table's key or an index's, in either order, a page at a time, ``begins_with`` among its key's conditions) and
``transact_write_items`` of puts and updates, with the conditions the service writes (``attribute_exists``,
``attribute_not_exists``, a comparison with a value or another attribute, joined by ``AND`` and ``OR``); SSM's
``get_parameters_by_path``; SES's ``send_email``, kept (``FakeSes.sent``); and an ``Http`` whose answers a test
gives (``FakeHttp``). The standard library alone: the function's package is run with it in a process of its own.
"""

from __future__ import annotations

import base64
import hashlib
import io
import re
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

__all__ = ["ClientError", "FakeDynamoDB", "FakeHttp", "FakeS3", "FakeSes", "FakeSsm", "TABLES"]

# The stack's tables (apps/hosted/aws/template.yaml): each one's key, and its indexes' keys.
TABLES = {
    "accounts": {"key": ("id", None)},
    "documents": {"key": ("id", None), "indexes": {"account-updated": ("account", "updated")}},
    "feed": {"key": ("account", "seq")},
    "tokens": {"key": ("digest", None), "indexes": {"account-created": ("account", "created")}},
    "identities": {"key": ("id", None)},
    "sessions": {"key": ("digest", None)},
    "codes": {"key": ("id", None)},
    "oauth": {"key": ("pk", "sk")},
}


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

    def list_objects_v2(self, *, Bucket: str, Prefix: str = "", ContinuationToken: str | None = None,
                        MaxKeys: int = 1000) -> dict[str, Any]:
        keys = sorted(key for bucket, key in self.objects if bucket == Bucket and key.startswith(Prefix))
        if ContinuationToken is not None:
            keys = [key for key in keys if key > ContinuationToken]
        page = keys[:MaxKeys]
        answer: dict[str, Any] = {"KeyCount": len(page), "IsTruncated": len(keys) > MaxKeys}
        if page:
            answer["Contents"] = [{"Key": key, "Size": len(self.objects[(Bucket, key)]["Body"])} for key in page]
        if len(keys) > MaxKeys:
            answer["NextContinuationToken"] = page[-1]
        return answer

    def delete_objects(self, *, Bucket: str, Delete: dict[str, Any]) -> dict[str, Any]:
        assert len(Delete["Objects"]) <= 1000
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

    def put_item(self, *, TableName: str, Item: dict[str, Any], ConditionExpression: str | None = None,
                 ExpressionAttributeNames: dict[str, str] | None = None,
                 ExpressionAttributeValues: dict[str, Any] | None = None) -> dict[str, Any]:
        key = self._key(TableName, Item)
        if not self._holds(self.items[TableName].get(key), ConditionExpression, ExpressionAttributeNames or {},
                           ExpressionAttributeValues or {}):
            raise ClientError("ConditionalCheckFailedException", "The conditional request failed")
        self.items[TableName][key] = dict(Item)
        return {}

    def update_item(self, *, TableName: str, Key: dict[str, Any], UpdateExpression: str,
                    ConditionExpression: str | None = None, ExpressionAttributeNames: dict[str, str] | None = None,
                    ExpressionAttributeValues: dict[str, Any] | None = None,
                    ReturnValues: str = "NONE") -> dict[str, Any]:
        key = self._key(TableName, Key)
        names, values = ExpressionAttributeNames or {}, ExpressionAttributeValues or {}
        held = self.items[TableName].get(key)
        if not self._holds(held, ConditionExpression, names, values):
            raise ClientError("ConditionalCheckFailedException", "The conditional request failed")
        new = self._updated(held, Key, UpdateExpression, names, values)
        self.items[TableName][key] = new
        assert ReturnValues in ("NONE", "ALL_NEW"), ReturnValues
        return {"Attributes": dict(new)} if ReturnValues == "ALL_NEW" else {}

    def delete_item(self, *, TableName: str, Key: dict[str, Any], ConditionExpression: str | None = None,
                    ExpressionAttributeNames: dict[str, str] | None = None,
                    ExpressionAttributeValues: dict[str, Any] | None = None,
                    ReturnValues: str = "NONE") -> dict[str, Any]:
        key = self._key(TableName, Key)
        held = self.items[TableName].get(key)
        if not self._holds(held, ConditionExpression, ExpressionAttributeNames or {}, ExpressionAttributeValues or {}):
            raise ClientError("ConditionalCheckFailedException", "The conditional request failed")
        self.items[TableName].pop(key, None)
        return {"Attributes": dict(held)} if ReturnValues == "ALL_OLD" and held is not None else {}

    def transact_write_items(self, *, TransactItems: list[dict[str, Any]]) -> dict[str, Any]:
        if self.before_transaction is not None:
            hook, self.before_transaction = self.before_transaction, None
            hook(TransactItems)
        reasons, writes = [], []
        for each in TransactItems:
            (operation, spec), = each.items()
            assert operation in ("Put", "Update"), operation
            table = spec["TableName"]
            names, values = spec.get("ExpressionAttributeNames") or {}, spec.get("ExpressionAttributeValues") or {}
            key = self._key(table, spec["Item"] if operation == "Put" else spec["Key"])
            held = self.items[table].get(key)
            ok = self._holds(held, spec.get("ConditionExpression"), names, values)
            reasons.append({"Code": "None" if ok else "ConditionalCheckFailed"})
            item = spec["Item"] if operation == "Put" else (
                self._updated(held, spec["Key"], spec["UpdateExpression"], names, values) if ok else {})
            writes.append((table, key, item))
        if any(reason["Code"] != "None" for reason in reasons):
            raise ClientError("TransactionCanceledException", "Transaction cancelled", CancellationReasons=reasons)
        for table, key, item in writes:
            self.items[table][key] = dict(item)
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
            found.sort(key=lambda item: _order(item[range_key]), reverse=not ScanIndexForward)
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


class FakeHttp:
    """``cad_fun.auth.settings.Http``: each request kept (``asked``), answered by the first of ``answers`` whose
    method and address match (``(method, url) -> (status, headers, body)``, or a callable of the request)."""

    def __init__(self) -> None:
        self.answers: dict[tuple[str, str], Any] = {}
        self.asked: list[dict[str, Any]] = []

    def request(self, method: str, url: str, headers: Any, body: bytes | None = None, *, timeout: float = 10,
                limit: int = 1 << 20) -> tuple[int, dict[str, str], bytes | None]:
        self.asked.append({"method": method, "url": url, "headers": dict(headers), "body": body})
        found = self.answers.get((method, url))
        if found is None:
            raise OSError(f"no answer for {method} {url}")
        status, answered, data = found(body) if callable(found) else found
        return status, dict(answered), None if data is not None and len(data) > limit else data
