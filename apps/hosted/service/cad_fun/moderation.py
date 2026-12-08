"""What the acceptable use rules promise, kept: reports, a document taken down and restored, an account suspended and
its suspension lifted, and the record of who did each (``apps/hosted/ABUSE.md``).

The moderation table (``pk``, ``sk``; DynamoDB's TTL on ``expires``) holds:

* ``("report", <id>)``: a report, as the form took it: the ``link`` reported, the ``document`` its id names (None
  where the link names none), the ``reason`` (one of ``REASONS``), the reporter's ``words`` and their ``address``
  (where given), and when (``at``). Its id begins with its time, so the newest are the last. Kept a year
  (``KEPT``).
* ``("takedown", <document>)``: a document taken down: its ``account``, the ``digests`` of its files (its own and its
  assets: what a page draws), the ``reason`` and the ``report`` it answers (where one), whether it was ``shared``,
  when and by whom (``at``, ``by``); a restore adds ``restored`` and ``restored_by``. Kept while it is in force, and a
  year after it is lifted. Deleting the document, or its account, deletes none of it.
* ``("blocked", <sha256>)``: bytes no document is shared with, by the takedown that blocked them (``document``):
  every file of a document taken down, for any account, until it is restored.
* ``("action", <time>-<random>)``: what an operator did (``what``: ``takedown``, ``restore``, ``suspend``,
  ``unsuspend``), to what (``target``), why (``reason``), when (``at``) and who (``by``: the AWS identity that ran the
  command). Kept a year.

A document taken down is unshared and marked ``taken_down`` (``{"reason", "at"}``) in one change numbered in its
account's feed (``Store.change``), so a page that shows it hears it: its link stops working for everyone but its
owner, whose home's row says so and why (``app.row``). Where the law asks that what was taken down be preserved
(``HOLDS``: ``csam``, which 18 U.S.C. 2258A(h) asks a year of, and ``illegal``), its files are copied under
``held/<document>/`` first, kept however the account changes (the bucket keeps them a year), and deleted by a
restore; for any other reason nothing is held, as the terms promise that deleted content is gone but what the law
asks to keep: a restore never reads the copies (it shares the owner's own document again), and the record's digests
are what block. The files are those of the document as it was marked (``Store.change``'s record), with any a commit
between the read and the mark added to the first. Sharing a document
is refused (``Withheld``) where it is taken down, or where any of its files is bytes a takedown blocked
(``check_share``, which every store given the moderation table asks itself: ``Tables.moderation``).

The operator's half (``takedown``, ``restore``, ``suspend``, ``unsuspend``, ``reports``, ``report``, ``actions``) is
run by the deploy script's commands, on the AWS credentials of whoever runs them: no route of the service reaches it.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable, Iterable
from typing import Any

from .storage import Store, Withheld, blob_key, error_code, item, plain

__all__ = ["HELD", "HOLDS", "KEPT", "REASONS", "Moderation", "Withheld", "held_key"]

# Why a document is reported or taken down: the rules' own list (site/pages/rules.ts, site/pages/report.ts), each with
# the words its owner is told.
REASONS = {
    "illegal": "it is illegal, or helps someone break the law",
    "copyright": "it infringes someone else's copyright, trademark or other rights",
    "malware": "it is malware, phishing, or made to deceive or harm whoever opens it",
    "harassment": "it is harassment or a threat, or someone's personal data shared without their consent",
    "csam": "it is child sexual abuse material, or sexualises a minor",
    "other": "it breaks the acceptable use rules",
}
# How long a report, an action and a takedown lifted are kept: a year.
KEPT = 365 * 24 * 3600
# Where a document taken down keeps its files: held/<document>/<sha256> (the bucket's lifecycle keeps them a year).
HELD = "held/"
# The reasons a takedown holds its files for: where the law asks the provider to preserve what it took down. Any
# other holds nothing (the terms: deleted content is gone but what the law asks to keep); widening this is a change
# of the terms first.
HOLDS = ("csam", "illegal")
# The most of a report's own words, of its address and of its link.
WORDS = 2000
ADDRESS = 254
LINK = 500
_BATCH = 100  # the most keys one BatchGetItem asks for


def _files(record: dict[str, Any], *, source: bool = False) -> set[str]:
    """The digests of a document's files (what its page draws, which a takedown blocks), and of its source too."""
    return {each["version"] for each in [*record["files"], *((record.get("source") or ()) if source else ())]}


def held_key(document: str, sha: str) -> str:
    """Where a document taken down keeps a file's bytes."""
    return f"{HELD}{document}/{sha}"


def _stamp(now: float) -> str:
    """A sortable id beginning with ``now`` to the millisecond: ``20261208T101500123Z-<8 hex>``."""
    return f"{time.strftime('%Y%m%dT%H%M%S', time.gmtime(now))}{int(now * 1000) % 1000:03d}Z-{secrets.token_hex(4)}"


class Moderation:
    """The moderation table (the module), with the store whose documents it acts on, and the accounts table."""

    def __init__(self, dynamodb: Any, table: str, store: Store | None = None, *,
                 clock: Callable[[], float] = time.time) -> None:
        self.dynamodb, self.table, self.store, self.clock = dynamodb, table, store, clock

    # --- reading and writing the table ---------------------------------------------------------------------------

    def _get(self, pk: str, sk: str) -> dict[str, Any] | None:
        found = self.dynamodb.get_item(TableName=self.table, Key=item({"pk": pk, "sk": sk}), ConsistentRead=True)
        return plain(found.get("Item"))

    def _put(self, values: dict[str, Any]) -> None:
        self.dynamodb.put_item(TableName=self.table, Item=item(values))

    def _query(self, pk: str, most: int) -> list[dict[str, Any]]:
        """``pk``'s items, the newest (the last ``sk``) first, ``most`` at most."""
        found: list[dict[str, Any]] = []
        start = None
        while len(found) < most:
            spec: dict[str, Any] = {"TableName": self.table, "KeyConditionExpression": "#pk = :pk",
                                    "ExpressionAttributeNames": {"#pk": "pk"},
                                    "ExpressionAttributeValues": item({":pk": pk}), "ScanIndexForward": False,
                                    "Limit": most - len(found)}
            if start is not None:
                spec["ExclusiveStartKey"] = start
            page = self.dynamodb.query(**spec)
            found.extend(plain(each) for each in page.get("Items", []))
            start = page.get("LastEvaluatedKey")
            if start is None:
                break
        return found

    # --- reports -------------------------------------------------------------------------------------------------

    def report(self, *, link: str, document: str | None, reason: str, words: str, address: str | None) -> str:
        """Keep a report (the module); its id."""
        if reason not in REASONS:
            raise ValueError(f"a report's reason is one of {', '.join(REASONS)}")
        now = self.clock()
        ident = _stamp(now)
        self._put({"pk": "report", "sk": ident, "link": link[:LINK], "document": document, "reason": reason,
                   "words": words[:WORDS], "address": address, "at": now, "expires": int(now + KEPT)})
        return ident

    def reports(self, most: int = 50) -> list[dict[str, Any]]:
        """The newest reports first, ``most`` at most."""
        return [self._shown(each) for each in self._query("report", most)]

    def report_of(self, ident: str) -> dict[str, Any] | None:
        found = self._get("report", ident)
        return self._shown(found) if found else None

    def actions(self, most: int = 50) -> list[dict[str, Any]]:
        """What operators did, the newest first."""
        return [self._shown(each) for each in self._query("action", most)]

    def takedown_of(self, document: str) -> dict[str, Any] | None:
        found = self._get("takedown", document)
        return self._shown(found) if found else None

    @staticmethod
    def _shown(found: dict[str, Any]) -> dict[str, Any]:
        shown = {key: value for key, value in found.items() if key not in ("pk", "expires")}
        shown["id"] = shown.pop("sk")
        return shown

    def _act(self, by: str, what: str, target: str, reason: str | None) -> None:
        now = self.clock()
        self._put({"pk": "action", "sk": _stamp(now), "by": by, "what": what, "target": target, "reason": reason,
                   "at": now, "expires": int(now + KEPT)})

    # --- what a share is held to ---------------------------------------------------------------------------------

    def blocked(self, shas: Iterable[str]) -> set[str]:
        """Which of ``shas`` a takedown blocked."""
        asked = sorted(set(shas))
        found: set[str] = set()
        for at in range(0, len(asked), _BATCH):
            keys = [item({"pk": "blocked", "sk": sha}) for sha in asked[at:at + _BATCH]]
            while keys:
                answer = self.dynamodb.batch_get_item(RequestItems={self.table: {"Keys": keys, "ConsistentRead": True}})
                found.update(plain(each)["sk"] for each in answer.get("Responses", {}).get(self.table, []))
                keys = answer.get("UnprocessedKeys", {}).get(self.table, {}).get("Keys", [])
        return found

    def check_share(self, record: dict[str, Any]) -> None:
        """Refuse (``Withheld``) to share ``record``, the document as it would be written, where it was taken down,
        or where any of its files is bytes a takedown blocked."""
        if record.get("taken_down"):
            raise Withheld("this document was taken down for breaking cad.fun's acceptable use rules, and is not "
                           "shared again; to contest it, write to contact@cad.fun from the account's address")
        if self.blocked(each["version"] for each in record.get("files") or ()):
            raise Withheld("these files were taken down from cad.fun for breaking its acceptable use rules, and are "
                           "not shared again; to contest it, write to contact@cad.fun")

    # --- the operator's -----------------------------------------------------------------------------------------

    def _document(self, document: str) -> dict[str, Any]:
        record = self.store.document(document) if self.store is not None else None
        if record is None or "account" not in record or "version" not in record:
            raise LookupError(f"no document {document}")
        return record

    @staticmethod
    def _places(record: dict[str, Any]) -> list[str]:
        return ["recents", "starred"] if record.get("starred") else ["recents"]

    def takedown(self, document: str, reason: str, by: str, report: str | None = None) -> dict[str, Any]:
        """Take ``document`` down (the module): its files held, its share ended and marked taken down, its bytes
        blocked; the takedown's record."""
        if reason not in REASONS:
            raise ValueError(f"a takedown's reason is one of {', '.join(REASONS)}")
        found = self._get("takedown", document)
        if found and not found.get("restored"):
            raise ValueError(f"{document} is taken down already")
        record = self._document(document)
        account, now = record["account"], self.clock()
        holding = reason in HOLDS
        held: set[str] = set()

        def hold(version: dict[str, Any]) -> None:
            for sha in sorted(_files(version, source=True) - held) if holding else ():
                self.store.s3.copy_object(Bucket=self.store.bucket, Key=held_key(document, sha),
                                          CopySource={"Bucket": self.store.bucket, "Key": blob_key(account, sha)})
                held.add(sha)

        hold(record)  # preserved first, whatever the account does next
        marked = self.store.change(account, document, {"shared": False, "taken_down": {"reason": reason, "at": now}},
                                   self._places(record))
        hold(marked)  # a commit between the read and the mark: its files too
        digests = sorted(_files(record) | _files(marked))
        taken = {"pk": "takedown", "sk": document, "account": account, "digests": digests, "held": sorted(held),
                 "reason": reason, "report": report, "shared": bool(record.get("shared")), "at": now, "by": by}
        self._put(taken)
        for sha in digests:
            self._put({"pk": "blocked", "sk": sha, "document": document, "at": now})
        self._act(by, "takedown", document, reason)
        return self._shown(taken)

    def restore(self, document: str, by: str) -> dict[str, Any]:
        """Undo ``document``'s takedown: its bytes no longer blocked, its held copies deleted, and the document,
        where it is still there, unmarked and shared again as it was; the takedown's record, marked restored."""
        found = self._get("takedown", document)
        if not found or found.get("restored"):
            raise LookupError(f"{document} is not taken down")
        now = self.clock()
        for sha in found.get("digests") or ():
            try:
                self.dynamodb.delete_item(TableName=self.table, Key=item({"pk": "blocked", "sk": sha}),
                                          ConditionExpression="#document = :document",
                                          ExpressionAttributeNames={"#document": "document"},
                                          ExpressionAttributeValues=item({":document": document}))
            except Exception as error:  # noqa: BLE001 -- blocked by another takedown too: left as it is
                if error_code(error) != "ConditionalCheckFailedException":
                    raise
        record = self.store.document(document) if self.store is not None else None
        if record is not None and record.get("account") == found["account"]:
            self.store.change(found["account"], document,
                              {"shared": bool(found.get("shared")), "taken_down": False}, self._places(record))
        held = [{"Key": held_key(document, sha)} for sha in found.get("held") or ()]
        for at in range(0, len(held) if self.store is not None else 0, 1000):
            self.store.s3.delete_objects(Bucket=self.store.bucket, Delete={"Objects": held[at:at + 1000], "Quiet": True})
        restored = {**found, "restored": now, "restored_by": by, "expires": int(now + KEPT)}
        self._put(restored)
        self._act(by, "restore", document, None)
        return self._shown(restored)

    def suspend(self, accounts_table: str, account: str, reason: str, by: str) -> None:
        """Suspend ``account``: every credential of it refused with ``reason``, the line it is told (200 characters
        at most), until it is lifted."""
        reason = " ".join(str(reason).split())
        if not reason or len(reason) > 200:
            raise ValueError("a suspension's reason is one line of at most 200 characters")
        self._standing(accounts_table, account, "SET #suspended = :now, #reason = :reason",
                       {":now": self.clock(), ":reason": reason})
        self._act(by, "suspend", account, reason)

    def unsuspend(self, accounts_table: str, account: str, by: str) -> None:
        """Lift ``account``'s suspension."""
        self._standing(accounts_table, account, "REMOVE #suspended, #reason", None)
        self._act(by, "unsuspend", account, None)

    def _standing(self, accounts_table: str, account: str, expression: str, values: dict[str, Any] | None) -> None:
        try:
            self.dynamodb.update_item(TableName=accounts_table, Key=item({"id": account}), UpdateExpression=expression,
                                      ConditionExpression="attribute_exists(#email)",
                                      ExpressionAttributeNames={"#email": "email", "#suspended": "suspended",
                                                                "#reason": "suspended_reason"},
                                      **({"ExpressionAttributeValues": item(values)} if values else {}))
        except Exception as error:  # noqa: BLE001
            if error_code(error) == "ConditionalCheckFailedException":
                raise LookupError(f"no account {account}") from None
            raise
