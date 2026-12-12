"""Sign-in's tables, and the few ways it reads and writes them.

* ``identities`` (``id``): ``identity:<provider>:<subject>`` → the account a sign-in of that identity signs in to,
  ``address:<email>`` → the account that holds that address (an address is one account's), and ``username:<name>`` →
  the account whose username it is (``accounts.py``);
* ``sessions`` (``digest``, a session token's SHA-256) → its account, until it ``expires`` (the table's TTL);
* ``codes`` (``id``): ``code:<id>`` → an email code (its HMAC, never the code), and ``count:<what>:<digest>`` → a
  count within its window: both until they ``expire``;
* ``oauth`` (``pk``, ``sk``): a key-value store, each record JSON in ``data`` until it ``expires``: the
  authorization server's clients (``client:<id>``), an account's grants and access tokens (``account:<account>``,
  ``grant:<grant>`` and ``token:<grant>:<digest>``), consent transactions, device flows, a provider's sign-in round
  trips, and the refresh tokens used once.

Personal tokens are the stack's ``tokens`` table (``digest`` → ``id``, ``account``, ``name``, ``scopes``,
``created``, ``expires``, ``used``; its index ``account-created`` lists an account's), and an account is the stack's
``accounts`` table's (``email``, ``name``, ``name_set``, ``username``, ``identities``, ``keys``, ``created``,
``suspended``), beside the feed's number.
DynamoDB deletes an item its TTL has passed within a day or two, not at once: every read checks ``expires`` itself.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..storage import error_code, item, plain

__all__ = ["AuthTables", "Kv", "Table", "count", "peek"]


@dataclass(frozen=True)
class AuthTables:
    """Sign-in's tables, by their names in the stack."""

    identities: str
    sessions: str
    codes: str
    oauth: str


class Table:
    """One table, by plain values: an item read consistently, written or deleted under a condition (False, or None,
    where the condition failed), changed in place, or a key's items queried."""

    def __init__(self, dynamodb: Any, name: str) -> None:
        self.dynamodb, self.name = dynamodb, name

    def get(self, **key: Any) -> dict[str, Any] | None:
        return plain(self.dynamodb.get_item(TableName=self.name, Key=item(key), ConsistentRead=True).get("Item"))

    @staticmethod
    def _condition(condition: str | None, names: dict[str, str] | None, values: dict[str, Any] | None) -> dict:
        spec: dict[str, Any] = {}
        if condition:
            spec["ConditionExpression"] = condition
        if names:
            spec["ExpressionAttributeNames"] = names
        if values:
            spec["ExpressionAttributeValues"] = item(values)
        return spec

    def put(self, values: dict[str, Any], condition: str | None = None, names: dict[str, str] | None = None,
            values_of: dict[str, Any] | None = None) -> bool:
        try:
            self.dynamodb.put_item(TableName=self.name, Item=item(values),
                                   **self._condition(condition, names, values_of))
        except Exception as error:  # noqa: BLE001 -- only a condition that failed is an answer
            if error_code(error) == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def delete(self, key: dict[str, Any], condition: str | None = None, names: dict[str, str] | None = None,
               values_of: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """The item deleted (its values before), or None where there was none or the condition failed."""
        try:
            done = self.dynamodb.delete_item(TableName=self.name, Key=item(key), ReturnValues="ALL_OLD",
                                             **self._condition(condition, names, values_of))
        except Exception as error:  # noqa: BLE001
            if error_code(error) == "ConditionalCheckFailedException":
                return None
            raise
        return plain(done.get("Attributes"))

    def update(self, key: dict[str, Any], expression: str, names: dict[str, str], values_of: dict[str, Any] | None,
               condition: str | None = None) -> dict[str, Any] | None:
        """The item as the change left it, or None where the condition failed."""
        try:
            done = self.dynamodb.update_item(TableName=self.name, Key=item(key), UpdateExpression=expression,
                                             ReturnValues="ALL_NEW", **self._condition(condition, names, values_of))
        except Exception as error:  # noqa: BLE001
            if error_code(error) == "ConditionalCheckFailedException":
                return None
            raise
        return plain(done.get("Attributes"))

    def query(self, condition: str, names: dict[str, str], values_of: dict[str, Any], *, index: str | None = None,
              forward: bool = True, most: int | None = None) -> list[dict[str, Any]]:
        """Every item a key condition names (``most`` at most), in the key's order or its reverse."""
        found: list[dict[str, Any]] = []
        start = None
        while True:
            spec: dict[str, Any] = {"TableName": self.name, "KeyConditionExpression": condition,
                                    "ExpressionAttributeNames": names, "ExpressionAttributeValues": item(values_of),
                                    "ScanIndexForward": forward}
            if index:
                spec["IndexName"] = index
            else:
                spec["ConsistentRead"] = True
            if most is not None:
                spec["Limit"] = most - len(found)
            if start is not None:
                spec["ExclusiveStartKey"] = start
            page = self.dynamodb.query(**spec)
            found.extend(plain(each) for each in page.get("Items", []))
            start = page.get("LastEvaluatedKey")
            if start is None or (most is not None and len(found) >= most):
                return found


class Kv:
    """The ``oauth`` table as a key-value store: a record (JSON) under a key (``pk``, and ``sk`` where one key holds
    several), each until it expires."""

    def __init__(self, table: Table, clock: Callable[[], float] = time.time) -> None:
        self.table, self.clock = table, clock

    def get(self, pk: str, sk: str = "-") -> Any:
        found = self.table.get(pk=pk, sk=sk)
        if found is None or (found.get("expires") is not None and found["expires"] <= self.clock()):
            return None
        return json.loads(found["data"])

    def put(self, pk: str, record: Any, *, ttl: float | None = None, until: float | None = None,
            sk: str = "-") -> None:
        """Keep ``record`` for ``ttl`` seconds, or until the time ``until``, or for good."""
        expires = until if until is not None else (self.clock() + ttl if ttl is not None else None)
        self.table.put({"pk": pk, "sk": sk, "data": json.dumps(record, separators=(",", ":")),
                        "expires": None if expires is None else int(expires)})

    def delete(self, pk: str, sk: str = "-") -> None:
        self.table.delete({"pk": pk, "sk": sk})

    def put_if(self, pk: str, record: dict[str, Any], held: str | None, *, until: float, sk: str = "-") -> bool:
        """Keep ``record`` until ``until``, its ``state`` kept beside it where a condition reads it, only where the
        record kept now is in the state ``held`` (None: where there is none): whether it was kept."""
        condition, values = ("attribute_not_exists(#pk)", None) if held is None else ("#state = :held", {":held": held})
        return self.table.put({"pk": pk, "sk": sk, "data": json.dumps(record, separators=(",", ":")),
                               "state": record["state"], "expires": int(until)},
                              condition, {"#pk": "pk"} if held is None else {"#state": "state"}, values)

    def delete_if(self, pk: str, held: str, sk: str = "-") -> bool:
        """Delete the record of ``pk`` only where it is in the state ``held``: whether this deleted it."""
        return self.table.delete({"pk": pk, "sk": sk}, "#state = :held", {"#state": "state"},
                                 {":held": held}) is not None

    def under(self, pk: str, prefix: str) -> list[tuple[str, Any]]:
        """The records of ``pk`` whose ``sk`` begins with ``prefix``, each with its ``sk``: those not expired."""
        found = self.table.query("#pk = :pk AND begins_with(#sk, :prefix)", {"#pk": "pk", "#sk": "sk"},
                                 {":pk": pk, ":prefix": prefix})
        now = self.clock()
        return [(each["sk"], json.loads(each["data"])) for each in found
                if each.get("expires") is None or each["expires"] > now]


def count(table: Table, key: str, seconds: int, now: float) -> int:
    """One more counted against ``key`` in its window of ``seconds``: the count now. A count whose window has passed
    starts again at 1."""
    for _ in range(4):
        counted = table.update({"id": key}, "SET #count = #count + :one", {"#count": "count", "#until": "until"},
                               {":one": 1, ":now": now}, condition="#until > :now")
        if counted is not None:
            return int(counted["count"])
        if table.put({"id": key, "count": 1, "until": now + seconds, "expires": int(now + seconds) + 1},
                     condition="attribute_not_exists(#id) OR #until <= :now", names={"#id": "id", "#until": "until"},
                     values_of={":now": now}):
            return 1
    return 1 << 30  # a key fought over this hard counts as past any allowance


def peek(table: Table, key: str, now: float) -> int:
    """``key``'s count within its window, counting nothing."""
    found = table.get(id=key)
    return int(found["count"]) if found and found.get("until", 0) > now else 0
