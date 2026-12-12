"""The sweeper: an account's deletion, and the sweep of the bytes no document names. One function, called two ways:
by the API without waiting for it, to delete an account just marked as being deleted (``{"delete": <account>}``), and
by its schedule (a rule, every hour), to take the accounts queued and due (the accounts table's index ``sweep-due``:
an account's item holds ``sweep_queue`` and ``sweep_due`` while it is queued). Nothing of it runs between its calls.
Every piece of work it does is bounded and done again from what is left: a call stops before its time does (its
``deadline``), and the next one goes on, called again at once by a deletion, or at the next hour by the schedule.

**An account's deletion** (``delete_account``). The API marks the account as being deleted (``deleting``, when it
was asked) and queues it, due at once (``Accounts.begin_deletion``); from that moment no credential of it is taken
(sessions, personal tokens, grants and their access tokens: ``Accounts.standing``), no grant or token is made for it
(``Provider.live``), and no change of its documents is written (every change's transaction is conditional on its
item not saying ``deleting``: ``Store._number``). Each call then deletes what is left of it, in this order, each part
read from where it is now and deleted in batches: its tasks (each one still going asked to stop, then its rows and
what it left under the temporary prefix: ``_tasks``), its event sockets (closed, then their rows), its sessions, personal
tokens, grants and access tokens (the ``oauth`` table's items under ``account:<id>``), its views, its documents and
their names, its feed, its bytes, and its identities, its addresses and its username (each where it still names
this account: a sign-in of the same address may have made a new account meanwhile, or another account taken the
username). Then its item is cut down to a tombstone (its id, ``deleting``, and the queue's fields): its email, name,
username, settings and identities go with the rest.

The tombstone is kept until a request that started before the mark can no longer write anything of the account: a
request of the API, the event socket or the MCP server ends within 30 seconds, and an upload's link signed before the
mark may write bytes until the grace has passed (``storage.SWEEP_GRACE``: the link's 15 minutes to start, and the time
one PUT may take). The tombstone is due then; the call that finds it due deletes everything once more (what such a
request wrote) and then the tombstone. A deletion asked of a stage with a short grace (its stack's
``SweepGraceSeconds``, at least a minute) ends that much sooner. A deletion that stops anywhere (its time, an error)
is taken up again by the schedule: the account stays queued, due, until its tombstone is gone.

**The sweep** (``sweep``) of an account takes the bytes no version of a current document names and that are older
than the grace: bytes uploaded and never committed, the versions a commit left behind, a deleted document's; and,
with them, what was made of such bytes for a page to draw (``pieces.py``: the objects under the account's
``derived/``, each named by the bytes it was made of), and what an earlier build of the service made of any. What
named them is read first: every document of the account, from the index ``account-updated``, at the time ``read``.
Then, a segment at a time, at most ``LISTED`` of its keys after the last one a segment reached (``sweep_after``):

1. the account's lease is taken, moving its generation on (``sweep_gen``, ``sweep_until``: ``LEASE_SECONDS``);
2. the feed's changes since ``read`` less ``TAIL_SECONDS`` are read (consistently, from the table itself), and each
   document they name read again (consistently): what the index did not show yet, or showed as it was;
3. the listed bytes no document named and older than the grace are deleted, a thousand a request, none sent later
   than ``DELETE_BY`` into the lease (the S3 client the sweeper is given sends each request once, and gives up on
   one that has not answered in fifteen seconds);
4. the lease is given back, once every delete answered: a segment whose delete did not answer (or a sweeper that
   stopped) leaves the lease to run out.

A pass that runs out of time keeps where it reached (``sweep_after``), the mark it began with (``sweep_from``) and
the oldest bytes it left as too young (``sweep_young``), and the next call goes on from there. A pass that reached
the end takes the account off the queue, unless it left bytes too young (due when they are old enough) or the
account's mark moved while it ran (due a grace from now: what queued it is that young at most).

**The count of what was made** (the account's ``made``, which a making is held to: ``storage.py``). A segment takes
off the bytes of the objects under ``derived/`` it deleted, once their delete answered. And a pass adds up those it
listed and left (``sweep_made``, kept with its place across calls); where it reached the end and the account's mark
is the one it began with, so nothing was kept or committed while it ran, the count is set to that sum, which puts
right whatever the adding and taking off got wrong (a delete that was done and never answered, a making counted
that kept nothing). A pass the mark moved under sets nothing: the next one does.

**Why a commit never names bytes the sweep takes.** A commit (``Store.commit``) reads the account's item, waits while
a lease is held, and keeps the generation it read; then it asks S3 which of its bytes are held; then it writes the
document, the change in the feed and the account's next number in one transaction, conditional on the generation
being the one it read. Take a segment that deletes bytes ``b``, with its lease taken at ``L``, its deletes all sent
before ``L + DELETE_BY``, and its lease given back only once they answered (else it runs out at ``L + LEASE_SECONDS``),
and a commit that names ``b``:

* its transaction was written before ``L``: the document is in the account's feed before ``L``, so step 2 (or the
  read before it) found it naming ``b``, and ``b`` was not deleted;
* it read the generation before ``L`` and wrote after: the lease moved the generation on, so its transaction is
  refused; its next turn reads the item again, after ``L``, as the next case;
* it read the item after ``L``: it waited for the lease to be given back (every delete answered) or to run out, so
  it asked S3 after the segment's deletes were done, and is told the truth: ``b`` missing (409: send it again).

So a commit either is seen by the segment or asks after its bytes after the segment's deletes. The argument rests on
four things: every write that names bytes is a commit (``Store.commit``: a push, a clone, the documents API; a star or
a share keeps the files it had); the index ``account-updated`` shows a commit within ``TAIL_SECONDS`` less the 30
seconds a request may take between stamping its change (``at``) and writing it (DynamoDB's own lag is well under a
second); a delete S3 was sent is done, or dropped, within the 30 seconds a lease outlives the last one sent and the
15 the client waits for it; and the functions' clocks (Lambda's, kept by AWS's time service) agree to well within
that. The grace keeps an upload from being taken before its client commits it, so a slow client need not send it
again; the race needs no grace at all.

Only a document's current version is kept: nothing reads a version a commit left behind, but a link to its bytes
signed before (a file's read link, five minutes), until the sweep takes them.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from . import pieces
from .storage import SWEEP_GRACE, SWEEP_QUEUE, Store, claim_key, error_code, item, plain
from .tasks import CANCEL, ENDED, temporary_key

__all__ = ["DELETE_BY", "LEASE_SECONDS", "LISTED", "Names", "SETTLE_SECONDS", "Sweeper", "TAIL_SECONDS", "handler"]

# How long a sweep's lease holds an account's commits off: past it, a commit goes on even if the sweeper stopped.
LEASE_SECONDS = 60.0
# How far into its lease a sweep may still send a delete: the rest of the lease is the most a delete takes to be done.
DELETE_BY = 30.0
# How far back of its read of the index a sweep reads the feed again: the most the index may lag its table.
TAIL_SECONDS = 300.0
# How many of an account's keys one segment of a sweep lists.
LISTED = 5000
# How long a request that began before an account was marked may still write something of it.
SETTLE_SECONDS = 60.0
# How many queued accounts one scheduled call reads at once.
_DUE_PAGE = 50
# How much time a piece of work needs left before it is started.
_MARGIN = 15.0
# BatchWriteItem's most.
_BATCH = 25
_GONE = ("GoneException", "NotFoundException")


@dataclass(frozen=True)
class Names:
    """The tables beside the store's (its accounts, documents, feed and tokens): sign-in's, the MCP server's views,
    the event socket's connections and the tasks ("" where a caller names none)."""

    identities: str
    sessions: str
    oauth: str
    views: str
    connections: str
    tasks: str = ""


class Sweeper:
    """Deletions and sweeps (the module) over ``store`` (its clients, bucket and tables; its S3 client sends each
    request once: ``sweeper_of_environment``), the tables ``names``, the WebSocket API's management client
    (``sockets``, which closes an account's sockets) and ``again(event)``, which calls the sweeper once more without
    waiting for it (a deletion that ran out of time)."""

    def __init__(self, store: Store, names: Names, *, sockets: Any = None,
                 again: Callable[[dict[str, Any]], None] | None = None, grace: float | None = None) -> None:
        self.store, self.names, self.sockets, self.again = store, names, sockets, again
        self.s3, self.dynamodb, self.bucket, self.tables = store.s3, store.dynamodb, store.bucket, store.tables
        self.clock = store.clock
        self.grace = store.grace if grace is None else grace

    # --- the calls -----------------------------------------------------------------------------------------------

    def run(self, event: dict[str, Any], deadline: float) -> dict[str, Any]:
        """One call: ``{"delete": <account>}`` from the API, anything else from the schedule."""
        if isinstance(event.get("delete"), str):
            account = event["delete"]
            said = self.delete_account(account, deadline)
            if said == "more" and self.again is not None:
                self.again({"delete": account})
            return {account: said}
        return self.scheduled(deadline)

    def scheduled(self, deadline: float) -> dict[str, Any]:
        """The accounts queued and due now, the soonest first, each deleted or swept until the time runs out."""
        said: dict[str, Any] = {}
        start = None
        while self.clock() < deadline - _MARGIN:
            more = {"ExclusiveStartKey": start} if start else {}
            page = self.dynamodb.query(
                TableName=self.tables.accounts, IndexName="sweep-due",
                KeyConditionExpression="#queue = :queue AND #due <= :now",
                ExpressionAttributeNames={"#queue": "sweep_queue", "#due": "sweep_due"},
                ExpressionAttributeValues=item({":queue": SWEEP_QUEUE, ":now": self.clock()}), Limit=_DUE_PAGE, **more)
            for each in page.get("Items", []):
                if self.clock() >= deadline - _MARGIN:
                    return said
                account = plain(each)["id"]
                try:
                    said[account] = self.sweep(account, deadline)
                except Exception as error:  # noqa: BLE001 -- logged; the account stays queued for the next call
                    traceback.print_exc(file=sys.stderr)
                    said[account] = f"failed: {type(error).__name__}"
            start = page.get("LastEvaluatedKey")
            if not start:
                break
        return said

    # --- reading and deleting, in batches ------------------------------------------------------------------------

    def _item(self, account: str) -> dict[str, Any] | None:
        return plain(self.dynamodb.get_item(TableName=self.tables.accounts, Key=item({"id": account}),
                                            ConsistentRead=True).get("Item"))

    def _pages(self, table: str, key: str, value: str, *, index: str | None = None,
               forward: bool = True) -> Iterator[list[dict[str, Any]]]:
        """The items whose ``key`` is ``value`` (in ``index``, else the table, read consistently), a page at a time."""
        start = None
        while True:
            spec: dict[str, Any] = {"TableName": table, "KeyConditionExpression": "#key = :value",
                                    "ExpressionAttributeNames": {"#key": key},
                                    "ExpressionAttributeValues": item({":value": value}), "ScanIndexForward": forward}
            if index:
                spec["IndexName"] = index
            else:
                spec["ConsistentRead"] = True
            if start is not None:
                spec["ExclusiveStartKey"] = start
            page = self.dynamodb.query(**spec)
            yield [plain(each) or {} for each in page.get("Items", [])]
            start = page.get("LastEvaluatedKey")
            if start is None:
                return

    def _delete_items(self, table: str, keys: list[dict[str, Any]]) -> None:
        """Delete the items of ``keys`` (each a key's plain values), ``_BATCH`` at a time, those not taken sent again."""
        for at in range(0, len(keys), _BATCH):
            asked = {table: [{"DeleteRequest": {"Key": item(key)}} for key in keys[at:at + _BATCH]]}
            for _try in range(8):
                left = self.dynamodb.batch_write_item(RequestItems=asked).get("UnprocessedItems") or {}
                if not left:
                    break
                asked = left
                self.store.sleep(0.05 * 2 ** _try)
            else:
                raise RuntimeError(f"{table} kept refusing a batch of deletes")

    def _emptied(self, table: str, key: str, value: str, keys: tuple[str, ...], deadline: float, *,
                 index: str | None = None, each: Callable[[dict[str, Any]], None] | None = None) -> bool:
        """Every item whose ``key`` is ``value`` deleted (``keys``: the table's key's names; ``each`` called with each
        item first): True where the read reached its end, False where the time ran out first."""
        for page in self._pages(table, key, value, index=index):
            if self.clock() >= deadline - _MARGIN:
                return False
            for found in page:
                if each is not None:
                    each(found)
            self._delete_items(table, [{name: found[name] for name in keys} for found in page])
        return True

    # --- an account's deletion -----------------------------------------------------------------------------------

    def delete_account(self, account: str, deadline: float) -> str:
        """Delete what is left of an account being deleted (the module): ``more`` where the time ran out,
        ``settling`` where all of it is gone but its tombstone, ``done`` where that is gone too, ``gone`` for an
        account with no item, ``kept`` for one not being deleted."""
        held = self._item(account)
        if held is None:
            return "gone"
        if held.get("deleting") is None:
            return "kept"
        last = self.clock() >= float(held["deleting"]) + max(self.grace, SETTLE_SECONDS)
        parts = (
            lambda: self._tasks(account, deadline, last),
            lambda: self._emptied(self.names.connections, "account", account, ("connection",), deadline,
                                  index="account", each=self._close),
            lambda: self._emptied(self.names.sessions, "account", account, ("digest",), deadline, index="account"),
            lambda: self._emptied(self.tables.tokens, "account", account, ("digest",), deadline,
                                  index="account-created"),
            lambda: self._emptied(self.names.oauth, "pk", f"account:{account}", ("pk", "sk"), deadline),
            lambda: self._emptied(self.names.views, "account", account, ("account", "key"), deadline),
            lambda: self._documents(account, deadline),
            lambda: self._emptied(self.tables.feed, "account", account, ("account", "seq"), deadline),
            lambda: self._blobs(account, deadline),
        )
        for part in parts:
            if not part():
                return "more"
        self._identities(account, held)
        settles = float(held["deleting"]) + max(self.grace, SETTLE_SECONDS)
        if self.clock() >= settles:
            try:
                self.dynamodb.delete_item(TableName=self.tables.accounts, Key=item({"id": account}),
                                          ConditionExpression="attribute_exists(#deleting)",
                                          ExpressionAttributeNames={"#deleting": "deleting"})
            except Exception as error:  # noqa: BLE001 -- only the condition's refusal is taken
                if error_code(error) != "ConditionalCheckFailedException":
                    raise
            return "done"
        # Its tombstone: nothing of who it was, due when nothing begun before the mark can write any more.
        self.dynamodb.put_item(TableName=self.tables.accounts,
                               Item=item({"id": account, "deleting": held["deleting"], "sweep_queue": SWEEP_QUEUE,
                                          "sweep_due": settles}),
                               ConditionExpression="attribute_exists(#deleting)",
                               ExpressionAttributeNames={"#deleting": "deleting"})
        return "settling"

    def _close(self, row: dict[str, Any]) -> None:
        """Close an event socket of the account (its row is deleted after)."""
        if self.sockets is None:
            return
        try:
            self.sockets.delete_connection(ConnectionId=row["connection"])
        except Exception as error:  # noqa: BLE001 -- a socket that closed already is what is wanted
            if error_code(error) not in _GONE:
                raise

    def _tasks(self, account: str, deadline: float, last: bool) -> bool:
        """The account's tasks gone (``tasks.py``): each one that has not ended asked to stop (its ``cancel`` mark,
        which the function running it reads within a second and kills what it started, and which one not yet begun
        reads before it begins), every item of the account's in the tasks table deleted, and what its tasks left
        under ``tmp/tasks/<account>/`` deleted: all but those marks, which a function may still have to read, until
        the tombstone is due (``last``), when they go too. First of the parts: what runs is stopped before what it
        reads is deleted."""
        if not self.names.tasks:
            return True
        for page in self._pages(self.names.tasks, "account", account):
            if self.clock() >= deadline - _MARGIN:
                return False
            for found in page:
                if found["sk"].startswith("task:") and found.get("state") not in ENDED:
                    self.s3.put_object(Bucket=self.bucket, Key=temporary_key(account, found["sk"][len("task:"):],
                                                                             CANCEL),
                                       Body=b"", ContentType="application/octet-stream")
            self._delete_items(self.names.tasks, [{"account": account, "sk": found["sk"]} for found in page])
        prefix, more = temporary_key(account, "", "")[:-1], {}
        while True:
            if self.clock() >= deadline - _MARGIN:
                return False
            page = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=prefix, MaxKeys=1000, **more)
            keys = [{"Key": each["Key"]} for each in page.get("Contents", [])
                    if last or not each["Key"].endswith("/" + CANCEL)]
            if keys:
                self.s3.delete_objects(Bucket=self.bucket, Delete={"Objects": keys, "Quiet": True})
            if not page.get("NextContinuationToken"):
                return True
            more = {"ContinuationToken": page["NextContinuationToken"]}

    def _documents(self, account: str, deadline: float) -> bool:
        """The account's documents and their names' claims deleted."""
        for page in self._pages(self.tables.documents, "account", account, index="account-updated"):
            if self.clock() >= deadline - _MARGIN:
                return False
            keys = [{"id": found["id"]} for found in page]
            keys += [{"id": claim_key(account, found["location"])} for found in page if found.get("location")]
            self._delete_items(self.tables.documents, keys)
        return True

    def _blobs(self, account: str, deadline: float) -> bool:
        """Every byte of the account deleted, a thousand keys at a time."""
        prefix = f"accounts/{account}/"
        while True:
            if self.clock() >= deadline - _MARGIN:
                return False
            page = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=prefix, MaxKeys=1000)
            keys = [{"Key": each["Key"]} for each in page.get("Contents", [])]
            if not keys:
                return True
            self.s3.delete_objects(Bucket=self.bucket, Delete={"Objects": keys, "Quiet": True})

    def _identities(self, account: str, held: dict[str, Any]) -> None:
        """The account's identities, its addresses and its username deleted, each where it still names this account."""
        keys = list(held.get("keys") or [])
        if held.get("email"):
            keys.append(f"address:{held['email']}")
        if held.get("username"):
            keys.append(f"username:{held['username']}")
        for key in keys:
            try:
                self.dynamodb.delete_item(TableName=self.names.identities, Key=item({"id": key}),
                                          ConditionExpression="#account = :account",
                                          ExpressionAttributeNames={"#account": "account"},
                                          ExpressionAttributeValues=item({":account": account}))
            except Exception as error:  # noqa: BLE001 -- one a new account holds now, or none: left
                if error_code(error) != "ConditionalCheckFailedException":
                    raise

    # --- the sweep -----------------------------------------------------------------------------------------------

    def sweep(self, account: str, deadline: float) -> str:
        """Sweep an account's bytes (the module), or go on with its deletion: ``more`` where the time ran out (or
        another sweep held its lease), ``swept`` where every key was reached."""
        held = self._item(account)
        if held is None:
            return "gone"
        if held.get("deleting") is not None:
            return self.delete_account(account, deadline)
        after = held.get("sweep_after")
        # A pass is the keys from the first to the last, across calls: what it began with is kept with its place.
        mark = held.get("sweep_from") if after is not None else held.get("sweep_mark")
        young = [float(held["sweep_young"])] if after is not None and held.get("sweep_young") is not None else []
        # What was made of the account's documents and is left, in bytes, by segment (the module's count): None
        # for a pass that began where nothing added it up.
        made: list[int] | None = [] if after is None else \
            [int(held["sweep_made"])] if held.get("sweep_made") is not None else None
        read = self.clock()
        named = self._named(account)
        while True:
            if self.clock() >= deadline - _MARGIN - LEASE_SECONDS:
                self._went_to(account, after, mark, young, made)
                return "more"
            listed, last, finished = self._listed(account, after)
            if listed and not self._segment(account, listed, named, read, young, made):
                self._went_to(account, after, mark, young, made)
                return "more"  # the lease was not taken: another sweep holds it, or the account is being deleted
            after = last
            if finished:
                break
        self._swept(account, mark, young, made)
        return "swept"

    def _named(self, account: str) -> set[str]:
        """The SHA-256 of every file and source of the account's documents, as its index shows them."""
        named: set[str] = set()
        for page in self._pages(self.tables.documents, "account", account, index="account-updated"):
            for record in page:
                named.update(_shas(record))
        return named

    def _listed(self, account: str, after: str | None) -> tuple[list[tuple[str, float, int]], str | None, bool]:
        """Up to ``LISTED`` of the account's objects after the key ``after`` (each by its key under the account's
        prefix, ``blobs/<sha256>`` or ``derived/...``, when it was written and its size), the last key listed, and
        whether the listing reached its end."""
        prefix = f"accounts/{account}/"
        listed: list[tuple[str, float, int]] = []
        last = after
        while len(listed) < LISTED:
            more = {"StartAfter": last} if last else {}
            page = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=prefix, MaxKeys=min(1000, LISTED - len(listed)),
                                           **more)
            for each in page.get("Contents", []):
                listed.append((each["Key"][len(prefix):], _seconds(each["LastModified"]), int(each.get("Size") or 0)))
                last = each["Key"]
            if not page.get("IsTruncated"):
                return listed, last, True
        return listed, last, False

    def _segment(self, account: str, listed: list[tuple[str, float, int]], named: set[str], read: float,
                 young: list[float], made: list[int] | None = None) -> bool:
        """One segment under the account's lease (the module's steps 1 to 4); False where the lease was not taken.
        A segment whose deletes did not all answer keeps its lease until it runs out: a delete sent may still be
        done after the sweeper gave up waiting for it. What it deleted of what was made of the account's documents
        is taken off the account's count, and what it left of that added to ``made`` (the module's count)."""
        taken = self._lease(account)
        if taken is None:
            return False
        generation, at = taken
        also = self._tail(account, read - TAIL_SECONDS)
        now = self.clock()
        doomed: list[tuple[str, int]] = []  # each key, and the bytes it holds of what was made
        left = 0
        for name, written, size in listed:
            # Bytes, by their SHA-256; or what was made of bytes for a page to draw (``pieces.kept``), which goes
            # with them, and where an earlier build of the service made it, which nothing reads.
            kind, _, rest = name.partition("/")
            piece = pieces.kept(rest) if kind == "derived" else None
            sha = rest if kind == "blobs" else piece[0] if piece is not None else None
            size = size if kind == "derived" else 0
            unnamed = sha is not None and not ((sha in named or sha in also) and (piece is None or piece[1]))
            if unnamed and written <= now - self.grace:
                doomed.append((f"accounts/{account}/{name}", size))
                continue
            left += size
            if unnamed:
                young.append(written)
        for start in range(0, len(doomed), 1000):
            batch = doomed[start:start + 1000]
            if self.clock() >= at + DELETE_BY:
                young.append(now - self.grace)  # too late in the lease to send another: the rest go in the next sweep
                left += sum(size for _key, size in doomed[start:])
                break
            self.s3.delete_objects(Bucket=self.bucket, Delete={"Objects": [{"Key": key} for key, _size in batch],
                                                               "Quiet": True})
            gone = sum(size for _key, size in batch)
            if gone:
                self.store.count_made(account, -gone, queue=False)
        if made is not None:
            made.append(left)
        self._release(account, generation)
        return True

    def _lease(self, account: str) -> tuple[int, float] | None:
        """The account's lease taken and its generation moved on (step 1): the generation and when; None where
        another sweep holds it, or the account is being deleted (or has no item)."""
        now = self.clock()
        free = "attribute_exists(#id) AND attribute_not_exists(#deleting)"
        try:
            done = self.dynamodb.update_item(
                TableName=self.tables.accounts, Key=item({"id": account}),
                UpdateExpression="SET #gen = if_not_exists(#gen, :zero) + :one, #until = :until",
                ConditionExpression=f"attribute_not_exists(#until) AND {free} OR #until < :now AND {free}",
                ExpressionAttributeNames={"#gen": "sweep_gen", "#until": "sweep_until", "#id": "id",
                                          "#deleting": "deleting"},
                ExpressionAttributeValues=item({":zero": 0, ":one": 1, ":until": now + LEASE_SECONDS, ":now": now}),
                ReturnValues="ALL_NEW")
        except Exception as error:  # noqa: BLE001 -- only the condition's refusal is taken
            if error_code(error) != "ConditionalCheckFailedException":
                raise
            return None
        return int(plain(done["Attributes"])["sweep_gen"]), now

    def _release(self, account: str, generation: int) -> None:
        """The lease given back (step 4), where it is still this segment's."""
        try:
            self.dynamodb.update_item(TableName=self.tables.accounts, Key=item({"id": account}),
                                      UpdateExpression="REMOVE #until", ConditionExpression="#gen = :gen",
                                      ExpressionAttributeNames={"#until": "sweep_until", "#gen": "sweep_gen"},
                                      ExpressionAttributeValues=item({":gen": generation}))
        except Exception as error:  # noqa: BLE001 -- another sweep's now: its own to give back
            if error_code(error) != "ConditionalCheckFailedException":
                raise

    def _tail(self, account: str, since: float) -> set[str]:
        """The SHA-256 of every file and source of each document the feed says changed at ``since`` or later, read
        again from the table (step 2)."""
        changed: set[str] = set()
        for page in self._pages(self.tables.feed, "account", account, forward=False):
            recent = [change for change in page if change.get("at", 0) >= since]
            changed.update(change["document"] for change in recent)
            if len(recent) < len(page):
                break
        named: set[str] = set()
        for ident in changed:
            record = self.store.document(ident)
            if record is not None and record.get("account") == account:
                named.update(_shas(record))
        return named

    def _went_to(self, account: str, after: str | None, mark: str | None, young: list[float],
                 made: list[int] | None = None) -> None:
        """Where the next sweep of the account goes on (after the key ``after``, due at once), with what this pass
        began with (``mark``), the oldest of the bytes it found too young to take, and what it has added up so far
        of what was made of the account's documents (``made``; none where it could not)."""
        if after is None:
            return
        clauses = ["#after = :after", "#due = :now"]
        names = {"#after": "sweep_after", "#due": "sweep_due", "#id": "id", "#deleting": "deleting"}
        values: dict[str, Any] = {":after": after, ":now": self.clock()}
        gone = []
        for name, attribute, value in (("#from", "sweep_from", mark), ("#young", "sweep_young",
                                                                       min(young) if young else None),
                                       ("#summed", "sweep_made", sum(made) if made is not None else None)):
            names[name] = attribute
            if value is None:
                gone.append(name)
            else:
                clauses.append(f"{name} = :{attribute}")
                values[f":{attribute}"] = value
        self._update(account, "SET " + ", ".join(clauses) + (" REMOVE " + ", ".join(gone) if gone else ""),
                     "attribute_exists(#id) AND attribute_not_exists(#deleting)", names, values)

    def _swept(self, account: str, mark: str | None, young: list[float], made: list[int] | None = None) -> None:
        """Every key reached: the account leaves the queue, unless bytes too young to take are left (due when the
        oldest of them is old enough) or something queued it again while the pass ran (its mark moved: due a grace
        from now at the latest, as what it left is that young at most). Where the mark is the one the pass began
        with, the account's count of what was made of its documents is set to what the pass added up (``made``)."""
        names = {"#after": "sweep_after", "#from": "sweep_from", "#young": "sweep_young", "#due": "sweep_due",
                 "#mark": "sweep_mark", "#deleting": "deleting", "#summed": "sweep_made"}
        values: dict[str, Any] = {}
        if mark is None:
            same = "attribute_not_exists(#mark)"
        else:
            same, values[":mark"] = "#mark = :mark", mark
        count = ""
        if made is not None:
            count, names["#made"], values[":made"] = "#made = :made", "made", sum(made)
        if young:
            values[":due"] = min(young) + self.grace
            done = self._update(account, "SET " + ", ".join(each for each in ("#due = :due", count) if each)
                                + " REMOVE #after, #from, #young, #summed",
                                f"{same} AND attribute_not_exists(#deleting)", names, values)
        else:
            done = self._update(account, (f"SET {count} " if count else "")
                                + "REMOVE #after, #from, #young, #summed, #due, #queue",
                                f"{same} AND attribute_not_exists(#deleting)", {**names, "#queue": "sweep_queue"},
                                values)
        if done:
            return
        due = self.clock() + self.grace
        names.pop("#made", None)
        self._update(account, "SET #due = :due, #queue = :queue REMOVE #after, #from, #young, #summed",
                     "attribute_exists(#mark) AND attribute_not_exists(#deleting)",
                     {**names, "#queue": "sweep_queue"},
                     {":due": min([due, *(each + self.grace for each in young)]), ":queue": SWEEP_QUEUE})

    def _update(self, account: str, expression: str, condition: str, names: dict[str, str],
                values: dict[str, Any]) -> bool:
        """An update of the account's item where ``condition`` holds: whether it did."""
        spec: dict[str, Any] = {"TableName": self.tables.accounts, "Key": item({"id": account}),
                                "UpdateExpression": expression, "ConditionExpression": condition,
                                "ExpressionAttributeNames": names}
        if values:
            spec["ExpressionAttributeValues"] = item(values)
        try:
            self.dynamodb.update_item(**spec)
        except Exception as error:  # noqa: BLE001 -- only the condition's refusal is taken
            if error_code(error) != "ConditionalCheckFailedException":
                raise
            return False
        return True


def _shas(record: dict[str, Any]) -> set[str]:
    return {entry["version"] for entry in (record.get("files") or []) + (record.get("source") or [])}


def _seconds(when: Any) -> float:
    """A listed key's ``LastModified`` (boto3's datetime) as a time."""
    return when.timestamp() if hasattr(when, "timestamp") else float(when)


# --- the function ----------------------------------------------------------------------------------------------------


def sweeper_of_environment(environ=os.environ) -> Sweeper:
    """The sweeper over the stack's bucket and tables, as the environment names them (the API function's, and
    ``CONNECTIONS_TABLE``, ``VIEWS_TABLE``, ``EVENTS_ENDPOINT``, ``SWEEP_GRACE_SECONDS``), with an S3 client that
    sends each request once and gives up on it after fifteen seconds (five to connect, ten for its answer: the
    sweep's deletes, the module)."""
    import boto3
    from botocore.config import Config

    from .storage import tables_of_environment

    region = environ.get("AWS_REGION")
    s3 = boto3.client("s3", region_name=region,
                      config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=10,
                                    retries={"max_attempts": 1, "mode": "standard"}))
    dynamodb = boto3.client("dynamodb", region_name=region)
    tables = tables_of_environment(environ)
    grace = float(environ.get("SWEEP_GRACE_SECONDS") or SWEEP_GRACE)
    store = Store(s3, dynamodb, environ["BUCKET"], tables, grace=grace)
    names = Names(environ["IDENTITIES_TABLE"], environ["SESSIONS_TABLE"], environ["OAUTH_TABLE"], environ["VIEWS_TABLE"],
                  environ["CONNECTIONS_TABLE"], environ.get("TASKS_TABLE", ""))
    sockets = boto3.client("apigatewaymanagementapi", region_name=region, endpoint_url=environ["EVENTS_ENDPOINT"])
    function = boto3.client("lambda", region_name=region)
    name = environ.get("AWS_LAMBDA_FUNCTION_NAME", "")

    def again(event: dict[str, Any]) -> None:
        function.invoke(FunctionName=name, InvocationType="Event", Payload=json.dumps(event).encode("utf-8"))

    return Sweeper(store, names, sockets=sockets, again=again if name else None)


_SWEEPER: Sweeper | None = None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """The sweeper function's entry: a deletion the API asked for, or its schedule's call."""
    global _SWEEPER
    if _SWEEPER is None:
        _SWEEPER = sweeper_of_environment()
    left = context.get_remaining_time_in_millis() / 1000 if context is not None else 60.0
    said = _SWEEPER.run(event if isinstance(event, dict) else {}, _SWEEPER.clock() + left)
    print(json.dumps({"said": said}))
    return said


if os.environ.get("_HANDLER", "").startswith(f"{__name__}."):
    _SWEEPER = sweeper_of_environment()  # made as the instance starts, before its first call
