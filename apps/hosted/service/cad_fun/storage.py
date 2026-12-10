"""What an account holds and every change to it: its files' bytes in S3, its documents and its change feed in DynamoDB.

**Bytes.** A file's bytes are kept once an account, by their SHA-256, at ``accounts/<account>/blobs/<sha256>``:
written once (``If-None-Match: *``, S3 checking the digest as it takes them) and never changed, so a key names the
same bytes for good. Nothing is shared between accounts.

**A document** is one item of the documents table, by its id (a random UUID, the shape of a local document's id, so
the page reads both alike): its ``account``, ``kind`` and ``name`` (its own file's, as a local read names it),
``files`` (``{"name", "size", "version"}`` each, its own first, then the assets its viewing reads, a file's name its
path among them and its version the SHA-256 of its bytes), ``source`` (a model's source, the same way, never a page's
to read), its ``version`` (its files and its source together, by the local service's formula,
``cad.hosted.files_version``), what a page needs beside the files (``facts``) and the parameters the document records
(``parameters``), the account's name of it (``location``, ``parts/arm.xbf``: a folder and a name), whether anyone
with its link reads it (``shared``), whether an operator took it down (``taken_down``, ``moderation.py``: a document
taken down is shared no more, and a store given the moderation table, ``Tables.moderation``, refuses to share it or its
bytes, ``Withheld``, whoever commits or shares), when it was made and last changed (``created``, ``updated``), whether
its owner starred it (``starred``), what its row of the home says of its own file's bytes once the service has drawn
them (``pictured``, ``parts``: ``pieces.noted``, each naming the bytes it is of) and the number of the change that
last changed it in the account's feed (``seq``).
Only its current version is kept. The account's documents, the last changed first, are the table's index
``account-updated``. A document the account names (``location``) has a second item beside it, its name's claim
(``name:<account>:<the name's SHA-256>`` → ``document``), which a commit of that name finds the document by, and which
makes one name one document however many commits of it come at once (it has no ``updated``, so the index never lists
it).

**The change feed.** Every change to a document or to what an account's home lists is numbered in that account's
feed: the accounts table holds the last number (``seq``) and the feed's ``epoch`` (a random token of the account's,
which a cursor of the feed names, as a local cursor names its watcher); the feed table holds each change by
``(account, seq)``: the ``document`` it changed, its ``version`` then, and the home's ``places`` whose lists moved.
A change is kept ``FEED_DAYS`` (the table's TTL, ``expires``): a reader whose cursor is older reads the current state
again, as a local reader of a cursor it was not given does.

**A commit** (``commit``) is one transaction: the account's number moved on by one (conditional on the number read),
the document written (a new one conditional on no document of its id, a changed one on the version it was read at)
and the change written at that number. Two commits of one account at once take turns: the one whose number was taken
reads it again. Every file it names must be held already (``put_blob``): ``Missing`` names those that are not. It
changes the account's item only where it numbers the feed: who the account is is sign-in's.

A change that is no commit -- a document starred, shared, deleted (``change``, ``delete``) -- is numbered the same
way, so a page watching the document or a place it is listed in hears it. A deleted document's change names it with
no version (``gone``). Its bytes are left where they are: another document of the account may name them; the sweep
(``sweeper.py``) takes the bytes no document names once they are older than the grace (``SWEEP_GRACE``).

**The sweep's marks.** What may leave bytes no document names -- an upload's link, bytes written or copied, a commit
(which may leave its last version's), a delete -- queues the account for the sweep (``dirty``): the account's item's
``sweep_queue`` (the index ``sweep-due`` lists the accounts it holds), ``sweep_due`` (when it is due: the grace on,
kept where it was already due sooner) and ``sweep_mark`` (a token each of them writes anew, by which the sweep knows
whether any happened while it ran). A sweep holds the account's bytes a moment, under a lease on its item
(``sweep_until``) that moves its generation (``sweep_gen``) on; a commit reads the generation before it asks which
bytes are held, waits while a lease is held, and is written only where the generation is still the one it read
(``commit``): a commit whose bytes a sweep could have taken after it asked is refused, and asks again. The sweeper's
module says why that is enough.

**An account being deleted** (``deleting`` on its item) changes no more: every change's transaction is conditional on
its item not saying so.

**An account's budget** (``account_bytes``, the stack's ``AccountBytes``): none by default, so nothing below is
checked; a deployment that sets one holds each account to it. What its documents hold is
counted on the account's item (``stored``: each document's files and source, its current version's, together), so
no request lists anything to know it. A commit sets it in its own transaction (the account's number already guards
the item it read), and is refused (``OverBudget``, 413 with the numbers) where it would take the account past the
budget; a delete gives its document's bytes back the same way, and the sweep frees the bytes themselves within its
grace. Bytes are counted by document, not deduplicated: the same file in two documents counts twice, never less
than the bucket holds of them. Upload links (``signing``) are held to what is left of the budget, and to one budget's
worth signed a day (``signed``, ``signed_day`` on the item), which bounds the bytes uploaded and never committed:
those live the grace and are counted by nothing, so an account holds at most its budget committed and two days'
signing (two budgets) uncommitted, the most an upload past the budget costs.

**What is made of its documents** (``pieces.py``: what a page draws of a version, and a version written as another
file) is counted apart, on the same item (``made``), and held to a budget of the same size: a making is not started
where the account's are past it, and what one left is not kept where it would take them past it (``making``,
``OverMade``). The count is approximate, and the sweep's to put right: each thing kept adds its bytes
(``count_made``, which queues the account as ``dirty`` does), the sweep takes off what it deletes, and a pass of the
sweep that reached every key while nothing was kept sets the count to what it listed (``sweeper.py``). Makings that
end together are each checked against the count before any of them is added, so the account's makings at once
(``tasks.ACCOUNT_MAKINGS``) are the most it goes past its budget by.

**Uploads** (``upload``): a short-lived link that PUTs one file's bytes at their key, which S3 takes only with the
SHA-256 and the length it was made for, and only where the key holds nothing yet: one PUT, which S3 takes up to
5 GB and whose whole bytes it checks against the digest (a multipart upload's checksum is its parts', never the
file's digest), for files of at most ``FILE_BYTES``.

The clients are boto3's low-level ``s3`` and ``dynamodb`` clients, given, so a test gives its own.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from cad.hosted import files_version, ids, kinds

__all__ = ["ACCOUNT_BYTES", "Conflict", "DOCUMENT_FILES", "FEED_DAYS", "FILE_BYTES", "Missing", "OverBudget",
           "OverMade", "RECORD_BYTES", "SWEEP_GRACE", "SWEEP_QUEUE", "Store", "Tables", "TooLarge", "UPLOAD_SECONDS",
           "Withheld", "blob_key", "blobs_prefix", "claim_key", "tables_of_environment"]

# How long the feed keeps a change: a cursor older than this reads the current state again.
FEED_DAYS = 30
# How many times a commit takes its turn again when another commit of its account took its number first.
_TURNS = 8
# A short-lived link to a file's bytes: long enough to start reading them, no longer.
LINK_SECONDS = 300
# Where the page's own files are kept: the static site (CloudFront's default origin).
SITE = "site/"
# The ceilings, technical ones, no quota: a file's bytes and a document's together (what a push sends at most, under
# the 5 GB one PUT takes); a document's files and source together, and its item, its names, facts and parameters with
# it (one item of the table, which holds 400 KB at most); and how long an upload's link may be started.
FILE_BYTES = 4 * 1024 ** 3
# What an account's documents may hold together by default (the module's **An account's budget**): none, no
# ceiling. The stack's AccountBytes, given the functions as ACCOUNT_BYTES, sets one (0 there is none).
ACCOUNT_BYTES: int | None = None
DOCUMENT_FILES = 1000
RECORD_BYTES = 300_000
UPLOAD_SECONDS = 15 * 60
# How many of the account's bytes are asked after at once (one HEAD each).
_ASKED_TOGETHER = 16
# How old bytes no document names must be before the sweep takes them: past the last moment an upload's link could
# still be writing them and its client commit them. A link is started within UPLOAD_SECONDS; one PUT is at most
# FILE_BYTES, which at 64 KiB a second takes about 18 hours: a day covers both, with room for the commit that follows.
# A stage may shorten it (its stack's SweepGraceSeconds, for a test of the sweep); a commit stays safe at any grace (the
# sweeper's module): the grace only keeps a slow client's upload from having to be sent again.
SWEEP_GRACE = 24 * 3600
# The one key of the index of accounts due a sweep (sweep-due): its entries are the accounts whose item holds it.
SWEEP_QUEUE = "due"
# How long a commit waits for a sweep's lease on its account to end before it is refused (Conflict: commit again).
_SWEEP_WAIT = 10.0


class Missing(Exception):
    """A commit named bytes the account does not hold: ``shas``, each once, to send first."""

    def __init__(self, shas: list[str]) -> None:
        super().__init__(f"{len(shas)} file{'s' if len(shas) != 1 else ''} not sent yet")
        self.shas = shas


class Conflict(Exception):
    """A commit of a document that changed since it was read, or that is not the account's."""


class Withheld(Exception):
    """A share refused: the document, or bytes of it, were taken down (``moderation.Moderation.check_share``)."""


class TooLarge(ValueError):
    """A document past a ceiling (``DOCUMENT_FILES``, ``RECORD_BYTES``, ``FILE_BYTES``)."""


class OverBudget(TooLarge):
    """A commit or an upload that would take the account past its budget (the module): its words say the numbers."""

    def __init__(self, stored: int, more: int, budget: int, what: str = "this") -> None:
        super().__init__(f"the account's documents hold {_amount(stored)} of its {_amount(budget)}, and {what} needs "
                         f"{_amount(more)} more: delete documents it no longer needs to make room")
        self.stored, self.more, self.budget = stored, more, budget


class OverMade(TooLarge):
    """A making not started, or not kept, because what is kept of what was made of the account's documents is past
    its budget, or would be (the module): its words say the numbers."""

    def __init__(self, made: int, more: int, budget: int, what: str) -> None:
        needs = f", and {what} needs {_amount(more)} more" if more else f", so {what} is not made"
        super().__init__(f"what was made of the account's documents for their pages holds {_amount(made)} of its "
                         f"{_amount(budget)}{needs}: delete documents it no longer needs to make room")
        self.made, self.more, self.budget = made, more, budget


def _amount(size: int) -> str:
    for unit, scale in (("GiB", 1024 ** 3), ("MiB", 1024 ** 2), ("KiB", 1024)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}"
    return f"{size} bytes"


def _held_bytes(record: dict[str, Any] | None) -> int:
    """What a document's current version holds: its files' and its source's sizes together (0 for none)."""
    if not record:
        return 0
    return sum(int(each.get("size") or 0) for each in [*(record.get("files") or ()), *(record.get("source") or ())])


# ``Store._number``'s generation when a change names no bytes, and so has no sweep to keep out.
_ANY = object()


def claim_key(account: str, location: str) -> str:
    """The id of the item that holds which document the account names ``location``."""
    return f"name:{account}:{hashlib.sha256(location.encode('utf-8')).hexdigest()}"


@dataclass(frozen=True)
class Tables:
    """The tables' names, as the stack named them; ``moderation`` where the stack has it, which every share the store
    makes is held to (``Store``)."""

    accounts: str
    documents: str
    feed: str
    tokens: str
    moderation: str = ""


def tables_of_environment(environ: Any) -> Tables:
    """The tables as a function's environment names them (``ACCOUNTS_TABLE``, ``DOCUMENTS_TABLE``, ``FEED_TABLE``,
    ``TOKENS_TABLE`` and, where the stack gives it, ``MODERATION_TABLE``): every function's store is made of this,
    so none shares what a takedown withholds."""
    return Tables(environ["ACCOUNTS_TABLE"], environ["DOCUMENTS_TABLE"], environ["FEED_TABLE"], environ["TOKENS_TABLE"],
                  environ.get("MODERATION_TABLE", ""))


def blob_key(account: str, sha: str) -> str:
    """Where an account keeps the bytes of SHA-256 ``sha``."""
    return f"accounts/{account}/blobs/{sha}"


def blobs_prefix(account: str) -> str:
    """The prefix of every key of an account's bytes."""
    return f"accounts/{account}/blobs/"


def _sha(value: Any) -> str:
    """``value`` as a SHA-256 in lower-case hex, else ``ValueError``."""
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError(f"{value!r} is no SHA-256 (64 lower-case hex digits)")
    return value


def _name(value: Any) -> str:
    """A file's name in a document: a relative path, ``/`` between folders, none of its parts empty, ``.`` or ``..``,
    and not beginning with ``-``, which a command given the name (a pulled copy's own tools) would read as an option."""
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value or value.startswith(("/", "-")) \
            or any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError(f"{value!r} is no file's name: a relative path, / between folders, no part empty, . or .., "
                         "not beginning with -")
    return value


# --- DynamoDB's typed values, both ways ----------------------------------------------------------------------------


def _typed(value: Any) -> dict[str, Any]:
    if value is None:
        return {"NULL": True}
    if isinstance(value, bool):
        return {"BOOL": value}
    if isinstance(value, (int, float)):
        return {"N": repr(value)}
    if isinstance(value, str):
        return {"S": value}
    if isinstance(value, (list, tuple)):
        return {"L": [_typed(each) for each in value]}
    if isinstance(value, dict):
        return {"M": {str(key): _typed(each) for key, each in value.items()}}
    raise TypeError(f"{type(value).__name__} is no value a table keeps")


def _plain(typed: dict[str, Any]) -> Any:
    (kind, value), = typed.items()
    if kind == "NULL":
        return None
    if kind in ("S", "BOOL"):
        return value
    if kind == "N":
        return float(value) if any(c in value for c in ".eE") else int(value)
    if kind == "L":
        return [_plain(each) for each in value]
    if kind == "M":
        return {key: _plain(each) for key, each in value.items()}
    raise TypeError(f"a table's {kind} value is none this service writes")


def item(values: dict[str, Any]) -> dict[str, Any]:
    """A table's item of plain ``values`` (None values left out)."""
    return {key: _typed(value) for key, value in values.items() if value is not None}


def plain(typed: dict[str, Any] | None) -> dict[str, Any] | None:
    """The plain values of a table's item, or None."""
    return None if typed is None else {key: _plain(value) for key, value in typed.items()}


def error_code(error: BaseException) -> str | None:
    """The service's code of an AWS client's error (botocore's ``ClientError.response``), else None."""
    response = getattr(error, "response", None)
    return ((response or {}).get("Error") or {}).get("Code") if isinstance(response, dict) else None


class Store:
    """An account's documents, their bytes and its change feed (the module), over the clients given."""

    def __init__(self, s3: Any, dynamodb: Any, bucket: str, tables: Tables, *,
                 clock: Callable[[], float] = time.time, new_id: Callable[[], str] = lambda: str(uuid.uuid4()),
                 grace: float = SWEEP_GRACE, sleep: Callable[[float], None] = time.sleep,
                 account_bytes: int | None = None) -> None:
        self.s3, self.dynamodb, self.bucket, self.tables = s3, dynamodb, bucket, tables
        self.clock, self.new_id, self.grace, self.sleep = clock, new_id, grace, sleep
        # What follows every commit, told its record (``documents.commit``): none, until a deployment with the CAD
        # functions gives the making of what the document's page draws (``pieces.committed``).
        self.committed: Callable[[dict[str, Any]], None] | None = None
        # The budget: given, else the function's (``ACCOUNT_BYTES``, the stack's AccountBytes; 0 is none), else the
        # default; every function's store that commits reads the same one. None: no budget, and nothing is checked.
        self.account_bytes: int | None = account_bytes if account_bytes is not None else \
            (int(os.environ.get("ACCOUNT_BYTES") or 0) or ACCOUNT_BYTES)
        # What a document about to be shared is held to: the takedowns of the moderation table, where the tables name
        # it (``moderation.Moderation.check_share``, which raises ``Withheld``), whoever commits or shares through
        # this store. None: every document may be.
        self.share_check: Callable[[dict[str, Any]], None] | None = None
        if tables.moderation:
            from .moderation import Moderation  # it reads documents through a store: imported here, not above

            self.share_check = Moderation(dynamodb, tables.moderation, self, clock=clock).check_share

    # --- the sweep's marks ---------------------------------------------------------------------------------------

    def _marks(self, now: float) -> tuple[str, dict[str, str], dict[str, Any]]:
        """The update that queues the account for the sweep (the module): its clauses, names and values."""
        return ("#queue = :queue, #due = if_not_exists(#due, :due), #mark = :mark",
                {"#queue": "sweep_queue", "#due": "sweep_due", "#mark": "sweep_mark"},
                {":queue": SWEEP_QUEUE, ":due": now + self.grace, ":mark": secrets.token_hex(8)})

    def dirty(self, account: str) -> None:
        """Queue the account for the sweep: something may have left bytes no document names (the module). An account
        with no item, or one being deleted, is left as it is (its deletion takes every byte of it)."""
        clauses, names, values = self._marks(self.clock())
        try:
            self.dynamodb.update_item(
                TableName=self.tables.accounts, Key=item({"id": account}), UpdateExpression="SET " + clauses,
                ConditionExpression="attribute_exists(#id) AND attribute_not_exists(#deleting)",
                ExpressionAttributeNames={**names, "#id": "id", "#deleting": "deleting"},
                ExpressionAttributeValues=item(values))
        except Exception as error:  # noqa: BLE001 -- only the condition's refusal is taken
            if error_code(error) != "ConditionalCheckFailedException":
                raise

    def _account(self, account: str) -> dict[str, Any]:
        """The account's item, read consistently ({} for none)."""
        return plain(self.dynamodb.get_item(TableName=self.tables.accounts, Key=item({"id": account}),
                                            ConsistentRead=True).get("Item")) or {}

    def _ready(self, account: str) -> dict[str, Any]:
        """The account's item as a commit starts: waited for while a sweep holds its lease on it (``Conflict`` past
        ``_SWEEP_WAIT``); ``Conflict`` for an account being deleted."""
        waited = 0.0
        while True:
            held = self._account(account)
            if held.get("deleting") is not None:
                raise Conflict("this account is being deleted")
            until, now = held.get("sweep_until"), self.clock()
            if until is None or until <= now:
                return held
            if waited >= _SWEEP_WAIT:
                raise Conflict("the account's files are being tidied: commit again in a moment")
            pause = min(0.25, until - now)
            self.sleep(pause)
            waited += pause

    # --- bytes ---------------------------------------------------------------------------------------------------

    def put_blob(self, account: str, data: bytes) -> str:
        """Keep ``data`` among ``account``'s bytes; its SHA-256. Bytes held already are not written again."""
        digest = hashlib.sha256(data).digest()
        sha = digest.hex()
        try:
            self.s3.put_object(Bucket=self.bucket, Key=blob_key(account, sha), Body=data,
                               ContentType="application/octet-stream", IfNoneMatch="*",
                               ChecksumSHA256=base64.b64encode(digest).decode("ascii"))
        except Exception as error:  # noqa: BLE001 -- only S3's word for bytes held already is taken
            if error_code(error) not in ("PreconditionFailed", "ConditionalRequestConflict"):
                raise
            return sha
        self.dirty(account)  # bytes no document names yet
        return sha

    def held(self, account: str, sha: str) -> int | None:
        """The size of the bytes of ``sha`` the account holds, or None for none."""
        try:
            found = self.s3.head_object(Bucket=self.bucket, Key=blob_key(account, _sha(sha)))
        except Exception as error:  # noqa: BLE001
            if error_code(error) in ("404", "NoSuchKey", "NotFound"):
                return None
            raise
        return int(found["ContentLength"])

    def sizes(self, account: str, shas: Iterable[str]) -> dict[str, int | None]:
        """The size of each of ``shas`` the account holds (None for one it does not), each asked once, together."""
        wanted = list(dict.fromkeys(shas))
        if len(wanted) <= 1:
            return {sha: self.held(account, sha) for sha in wanted}
        with ThreadPoolExecutor(max_workers=min(_ASKED_TOGETHER, len(wanted))) as pool:
            return dict(zip(wanted, pool.map(lambda sha: self.held(account, sha), wanted), strict=True))

    def missing(self, account: str, shas: Iterable[str]) -> list[str]:
        """Which of ``shas`` the account does not hold, each once, in the order given."""
        return [sha for sha, size in self.sizes(account, shas).items() if size is None]

    def upload(self, account: str, sha: str, size: int, seconds: int = UPLOAD_SECONDS) -> dict[str, Any]:
        """A link that PUTs the bytes of ``sha`` (``size`` bytes) among the account's for ``seconds``, and the headers
        it must be sent with: S3 takes the bytes only of that length and digest, and only where it holds none at the
        key yet (``412`` then: they are held)."""
        if type(size) is not int or not 0 <= size <= FILE_BYTES:
            raise TooLarge(f"a file is at most {FILE_BYTES} bytes")
        checksum = base64.b64encode(bytes.fromhex(_sha(sha))).decode("ascii")
        headers = {"content-type": "application/octet-stream", "content-length": str(size),
                   "x-amz-checksum-sha256": checksum, "if-none-match": "*"}
        url = self.s3.generate_presigned_url(
            "put_object", Params={"Bucket": self.bucket, "Key": blob_key(account, sha), "ContentLength": size,
                                  "ContentType": headers["content-type"], "ChecksumSHA256": checksum,
                                  "IfNoneMatch": "*"},
            ExpiresIn=seconds)
        return {"sha256": sha, "url": url, "method": "PUT", "headers": headers}

    def signing(self, account: str, more: int) -> None:
        """Upload links for ``more`` bytes about to be signed (the module's budget): ``OverBudget`` where the account's
        documents and these would be past its budget, or where the day's links would be past one budget's worth;
        else counted among the day's. With no budget nothing is checked, and nothing counted."""
        if more <= 0 or self.account_bytes is None:
            return
        held = self._account(account)
        stored = int(held.get("stored") or 0)
        if stored + more > self.account_bytes:
            raise OverBudget(stored, more, self.account_bytes, "this upload")
        day = int(self.clock() // 86400)
        room = self.account_bytes - more
        same_day = {"ConditionExpression": "#day = :day AND #signed <= :room",
                    "UpdateExpression": "SET #signed = #signed + :more"}
        new_day = {"ConditionExpression": "attribute_not_exists(#day) OR #day < :day",
                   "UpdateExpression": "SET #signed = :more, #day = :day"}
        for spec in (same_day, new_day, same_day):  # a new day's first, raced: counted as the same day's after all
            try:
                self.dynamodb.update_item(TableName=self.tables.accounts, Key=item({"id": account}), **spec,
                                          ExpressionAttributeNames={"#day": "signed_day", "#signed": "signed"},
                                          ExpressionAttributeValues=item({":day": day, ":more": more, ":room": room}
                                                                         if "room" in spec["ConditionExpression"]
                                                                         else {":day": day, ":more": more}))
                return
            except Exception as error:  # noqa: BLE001 -- only a condition that failed is an answer
                if error_code(error) != "ConditionalCheckFailedException":
                    raise
        raise OverBudget(stored, more, self.account_bytes, "this upload, past the day's uploads,")

    # --- what is made of an account's documents (the module) -------------------------------------------------------

    def made(self, account: str) -> int:
        """What is kept of what was made of the account's documents, in bytes, as its item counts it."""
        return max(0, int(self._account(account).get("made") or 0))

    def making(self, account: str, more: int, what: str) -> None:
        """``more`` bytes of ``what`` about to be kept of what was made of the account's documents, or, with none, a
        making of it about to start: ``OverMade`` where they would take the account past its budget, or where it is
        there already. With no budget nothing is checked."""
        if self.account_bytes is None:
            return
        made = self.made(account)
        if made + more > self.account_bytes or (not more and made >= self.account_bytes):
            raise OverMade(made, more, self.account_bytes, what)

    def count_made(self, account: str, more: int, *, queue: bool = True) -> None:
        """``more`` bytes counted among what is kept of what was made of the account's documents (fewer, where it is
        negative: what a sweep took); ``queue``: the account queued for the sweep as well, as ``dirty`` queues it,
        since what was kept is named by bytes a later commit may leave behind. An account with no item, or one being
        deleted, is left as it is."""
        clauses, names, values = "#made = if_not_exists(#made, :none) + :more", {"#made": "made"}, {":none": 0,
                                                                                                   ":more": more}
        if queue:
            marks, marked, marking = self._marks(self.clock())
            clauses, names, values = f"{clauses}, {marks}", {**names, **marked}, {**values, **marking}
        try:
            self.dynamodb.update_item(
                TableName=self.tables.accounts, Key=item({"id": account}), UpdateExpression="SET " + clauses,
                ConditionExpression="attribute_exists(#id) AND attribute_not_exists(#deleting)",
                ExpressionAttributeNames={**names, "#id": "id", "#deleting": "deleting"},
                ExpressionAttributeValues=item(values))
        except Exception as error:  # noqa: BLE001 -- only the condition's refusal is taken
            if error_code(error) != "ConditionalCheckFailedException":
                raise

    def copy_blob(self, source: str, account: str, sha: str) -> None:
        """The bytes of ``sha`` that the account ``source`` holds, copied among ``account``'s (a clone of a share),
        where it holds none of them yet."""
        if self.held(account, sha) is not None:
            return
        self.s3.copy_object(Bucket=self.bucket, Key=blob_key(account, _sha(sha)),
                            CopySource={"Bucket": self.bucket, "Key": blob_key(source, _sha(sha))},
                            ContentType="application/octet-stream", MetadataDirective="REPLACE")
        self.dirty(account)

    def link(self, account: str, sha: str, content_type: str, seconds: int = LINK_SECONDS) -> str:
        """A link that reads the bytes of ``sha`` for ``seconds``, answered as ``content_type``."""
        return self.s3.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": blob_key(account, _sha(sha)),
                                  "ResponseContentType": content_type},
            ExpiresIn=seconds)

    def bucket_origin(self) -> str:
        """The origin a link to the bucket's bytes (``link``) is at, which a page reads them from: made as a link is,
        so it is the address the links name."""
        made = self.s3.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": SITE}, ExpiresIn=1)
        scheme, _, rest = made.partition("://")
        return f"{scheme}://{rest.split('/', 1)[0]}"

    def site_file(self, name: str) -> bytes | None:
        """One of the static site's files (``SITE``), or None where it has none."""
        try:
            found = self.s3.get_object(Bucket=self.bucket, Key=SITE + name)
        except Exception as error:  # noqa: BLE001
            if error_code(error) in ("404", "NoSuchKey", "NotFound"):
                return None
            raise
        return found["Body"].read()

    def part(self, key: str, span: tuple[int, int] | None = None, *, head: bool = False) -> dict[str, Any] | None:
        """The bytes the bucket holds at ``key`` (an account's, ``blob_key``, or the static site's, ``SITE``), or the
        part of them ``span`` (``(first, last)``, inclusive) asks for, read as that part alone; with ``head``, none
        of them. ``{"body", "first", "last", "total", "etag"}``, ``body`` None where ``span`` starts past their end
        (or with ``head``); None where there are none."""
        try:
            if head:
                found = self.s3.head_object(Bucket=self.bucket, Key=key)
                total = int(found["ContentLength"])
                return {"body": None, "first": 0, "last": total - 1, "total": total, "etag": found.get("ETag")}
            asked = {"Range": f"bytes={span[0]}-{span[1]}"} if span is not None else {}
            found = self.s3.get_object(Bucket=self.bucket, Key=key, **asked)
        except Exception as error:  # noqa: BLE001
            code = error_code(error)
            if code in ("404", "NoSuchKey", "NotFound"):
                return None
            if code == "InvalidRange":
                return self.part(key, head=True)
            raise
        body = found["Body"].read()
        ranged = found.get("ContentRange")  # bytes <first>-<last>/<total>
        if ranged:
            first, last, total = (int(each) for each in ranged.split(" ", 1)[1].replace("/", "-").split("-"))
        else:
            first, last, total = 0, len(body) - 1, len(body)
        return {"body": body, "first": first, "last": last, "total": total, "etag": found.get("ETag")}

    # --- documents -----------------------------------------------------------------------------------------------

    def document(self, ident: str) -> dict[str, Any] | None:
        """The document of id ``ident``, any account's, or None."""
        if not ids.is_id(ident):
            return None
        found = self.dynamodb.get_item(TableName=self.tables.documents, Key=item({"id": ident}), ConsistentRead=True)
        return plain(found.get("Item"))

    def documents(self, account: str, most: int) -> tuple[list[dict[str, Any]], bool]:
        """Up to ``most`` of the account's documents, the last changed first, and whether it has more."""
        rows: list[dict[str, Any]] = []
        start = None
        while len(rows) <= most:
            more = {"ExclusiveStartKey": start} if start else {}
            page = self.dynamodb.query(
                TableName=self.tables.documents, IndexName="account-updated",
                KeyConditionExpression="#account = :account", ExpressionAttributeNames={"#account": "account"},
                ExpressionAttributeValues=item({":account": account}), ScanIndexForward=False,
                Limit=most + 1 - len(rows), **more)
            rows += [plain(each) or {} for each in page.get("Items", [])]
            start = page.get("LastEvaluatedKey")
            if not start:
                break
        return rows[:most], len(rows) > most

    def claimed(self, account: str, location: str) -> str | None:
        """The id of the account's document named ``location``, or None."""
        found = plain(self.dynamodb.get_item(TableName=self.tables.documents, Key=item({"id": claim_key(account, location)}),
                                             ConsistentRead=True).get("Item"))
        return found["document"] if found else None

    def _number(self, account: str, held: dict[str, Any] | None = None, *, generation: Any = _ANY,
                dirty: bool = False, stored: int | None = None) -> tuple[int, float, dict[str, Any]]:
        """The account's next number in its feed, now, and the transaction's update that takes it: conditional on
        the number read (``held``, the account's item, read here where not given: none, before its first change), on
        the account not being deleted, and, where ``generation`` is given, on the sweep's generation still being it
        (None: no sweep ever held it). ``dirty`` queues the account for the sweep too (the module). The rest of the
        account (who it is, sign-in's) is left."""
        held = held if held is not None else self._account(account)
        seq = held.get("seq", 0) + 1
        now = self.clock()
        clauses = "#seq = :seq, #epoch = if_not_exists(#epoch, :epoch), #created = if_not_exists(#created, :now)"
        names = {"#seq": "seq", "#epoch": "epoch", "#created": "created", "#deleting": "deleting"}
        values: dict[str, Any] = {":seq": seq, ":prior": seq - 1, ":epoch": secrets.token_hex(8), ":now": now}
        if dirty:
            marks, more_names, more_values = self._marks(now)
            clauses += ", " + marks
            names.update(more_names)
            values.update(more_values)
        if stored is not None:  # what the account's documents hold after this change (the module's budget)
            clauses += ", #stored = :stored"
            names["#stored"] = "stored"
            values[":stored"] = max(0, stored)
        held_too = ["attribute_not_exists(#deleting)"]
        if generation is not _ANY:
            names["#gen"] = "sweep_gen"
            if generation is None:
                held_too.append("attribute_not_exists(#gen)")
            else:
                held_too.append("#gen = :gen")
                values[":gen"] = generation
        # (no number yet OR the number read) AND the rest, as DynamoDB reads AND before OR.
        condition = " OR ".join(" AND ".join([first, *held_too]) for first in ("attribute_not_exists(#seq)",
                                                                                "#seq = :prior"))
        return seq, now, {"Update": {
            "TableName": self.tables.accounts, "Key": item({"id": account}), "UpdateExpression": "SET " + clauses,
            "ConditionExpression": condition, "ExpressionAttributeNames": names,
            "ExpressionAttributeValues": item(values)}}

    def _change(self, account: str, seq: int, now: float, ident: str, version: str | None,
                places: list[str]) -> dict[str, Any]:
        """The transaction's write of the change numbered ``seq`` (``version`` None: the document is gone)."""
        change = {"account": account, "seq": seq, "document": ident, "version": version, "places": places,
                  "at": now, "expires": int(now) + FEED_DAYS * 86400}
        return {"Put": {"TableName": self.tables.feed, "ConditionExpression": "attribute_not_exists(#seq)",
                        "ExpressionAttributeNames": {"#seq": "seq"}, "Item": item(change)}}

    def _transact(self, writes: list[dict[str, Any]]) -> list[str | None] | None:
        """Write ``writes`` together; None where they were, else why each was refused (a condition's
        ``ConditionalCheckFailed``, ``None`` for one that was not)."""
        try:
            self.dynamodb.transact_write_items(TransactItems=writes)
        except Exception as error:  # noqa: BLE001 -- only a transaction a condition cancelled is taken
            if error_code(error) != "TransactionCanceledException":
                raise
            reasons = getattr(error, "response", {}).get("CancellationReasons") or []
            said = [reason.get("Code") if reason.get("Code") not in (None, "None") else None for reason in reasons]
            return said + [None] * (len(writes) - len(said))
        return None

    def commit(self, account: str, files: Iterable[tuple[str, str]], *, document: str | None = None,
               location: str | None = None, source: Iterable[tuple[str, str]] = (), expect: str | None = None,
               facts: dict[str, Any] | None = None, parameters: list[dict[str, Any]] | None = None,
               shared: bool | None = None, said: dict[str, int] | None = None) -> dict[str, Any]:
        """A version of a document: ``files`` (``(name, sha256)`` each, the document's own file first, then the
        assets its viewing reads) and its ``source`` (the same way), every one's bytes held by the account already.
        The account's document of id ``document``; else the one it names ``location``, a new one where it names none;
        else (neither) a new one. Refused (``Conflict``) where its version is not ``expect`` (where given) or moved
        while this commit was made. ``shared`` None keeps the document's (a new one's is not). ``said``: the size the
        client said of each of some files' bytes, refused (``ValueError``) where the bytes held are of another. Its
        record as written, its change numbered in the account's feed."""
        listed = [(_name(name), _sha(sha)) for name, sha in files]
        sourced = [(_name(name), _sha(sha)) for name, sha in source]
        if not listed:
            raise ValueError("a document has at least one file: its own")
        named = [name for name, _ in listed + sourced]
        if len(set(named)) != len(named):
            raise ValueError("a document names each of its files once")
        if len(named) > DOCUMENT_FILES:
            raise TooLarge(f"a document has at most {DOCUMENT_FILES} files, its source with them")
        kind = kinds.file_kind(listed[0][0])
        if kind is None:
            raise ValueError(f"{listed[0][0]} is no document CAD opens")
        if location is not None:
            _name(location)
        version = files_version([(name, None, sha) for name, sha in listed + sourced])
        for _turn in range(_TURNS):
            # The sweep's generation is read before the bytes are asked after, and the commit is written only where
            # it is still that one: no sweep took bytes between the asking and the writing (the module).
            account_item = self._ready(account)
            generation = account_item.get("sweep_gen")
            sizes = self.sizes(account, (sha for _, sha in listed + sourced))
            missing = [sha for sha, size in sizes.items() if size is None]
            if missing:
                raise Missing(missing)
            for sha, size in (said or {}).items():
                if sizes.get(sha, size) != size:
                    raise ValueError(f"the bytes of {sha} are {sizes[sha]} bytes, not {size}")
            if sum(sizes[sha] for _, sha in listed + sourced) > FILE_BYTES:
                raise TooLarge(f"a document's files are at most {FILE_BYTES} bytes together")
            entries = [{"name": name, "size": sizes[sha], "version": sha} for name, sha in listed]
            kept_source = [{"name": name, "size": sizes[sha], "version": sha} for name, sha in sourced]
            prior, ident = None, document
            if ident is None and location is not None:
                ident = self.claimed(account, location)
            if ident is not None:
                prior = self.document(ident)
                if prior is None or prior["account"] != account:
                    if document is None:
                        continue  # a name whose document went as it was read: read it again
                    raise LookupError(f"no document {document}")
                if expect is not None and prior["version"] != expect:
                    raise Conflict(f"{ident} is at {prior['version']} now, not {expect}")
            if prior is not None and prior["version"] == version and prior.get("facts") == (facts or None) \
                    and prior.get("parameters") == parameters and shared in (None, bool(prior.get("shared"))):
                return prior  # this version, committed already (a commit sent again): nothing changes
            before, after = _held_bytes(prior), sum(each["size"] for each in entries + kept_source)
            stored = int(account_item.get("stored") or 0) - before + after
            if self.account_bytes is not None and after > before and stored > self.account_bytes:
                raise OverBudget(stored - after + before, after - before, self.account_bytes, "this commit")
            seq, now, number = self._number(account, account_item, generation=generation, dirty=True, stored=stored)
            ident = prior["id"] if prior else self.new_id()
            where = prior.get("location") if prior else location
            record = {"id": ident, "account": account, "kind": kind, "name": listed[0][0].rsplit("/", 1)[-1],
                      "location": where, "version": version, "files": entries, "source": kept_source or None,
                      "facts": facts or None, "parameters": parameters,
                      "shared": bool(prior and prior.get("shared")) if shared is None else bool(shared),
                      "created": prior["created"] if prior else now, "updated": now,
                      "starred": bool(prior and prior.get("starred")), "seq": seq,
                      "taken_down": prior.get("taken_down") or None if prior else None,
                      # What its row says of its own file's bytes stays said while they are the same bytes.
                      **{key: prior[key] for key in ("pictured", "parts")
                         if prior and (prior.get(key) or {}).get("version") == entries[0]["version"]}}
            if record["shared"] and self.share_check is not None:
                self.share_check(record)
            if len(json.dumps(record, separators=(",", ":"))) > RECORD_BYTES:
                raise TooLarge(f"a document's names, facts and parameters are at most {RECORD_BYTES} bytes together")
            places = ["recents", "starred"] if record["starred"] else ["recents"]
            if prior is None:
                document_put = {"ConditionExpression": "attribute_not_exists(#id)", "ExpressionAttributeNames": {"#id": "id"}}
            else:
                document_put = {"ConditionExpression": "#account = :account AND #version = :version",
                                "ExpressionAttributeNames": {"#account": "account", "#version": "version"},
                                "ExpressionAttributeValues": item({":account": account, ":version": prior["version"]})}
            writes = [number, {"Put": {"TableName": self.tables.documents, **document_put, "Item": item(record)}},
                      self._change(account, seq, now, ident, version, places)]
            if prior is None and where is not None:
                writes.append({"Put": {"TableName": self.tables.documents, "ConditionExpression": "attribute_not_exists(#id)",
                                       "ExpressionAttributeNames": {"#id": "id"},
                                       "Item": item({"id": claim_key(account, where), "account": account,
                                                     "document": ident})}})
            refused = self._transact(writes)
            if refused is None:
                return plain(item(record)) or {}
            if refused[1] == "ConditionalCheckFailed" and prior is not None:
                raise Conflict(f"{ident} changed while this version was committed")
            # The account's number taken by another change, the sweep's generation moved on, an id taken already, or
            # the name claimed by another commit of it: read again (and ask after the bytes again).
        raise Conflict(f"the account's other changes kept this one from its turn {_TURNS} times: commit it again")

    def change(self, account: str, ident: str, values: dict[str, Any], places: list[str], *,
               own: str | None = None) -> dict[str, Any] | None:
        """Set ``values`` of the account's document ``ident`` (``starred``, ``shared``; what its row of the home says
        of its file, ``pictured``, ``parts``), its version kept, the change numbered in the account's feed as moving
        ``places``; the record as written. ``LookupError`` for a document that is not the account's. ``own``: what
        is said of its own file's bytes, written only while the document is there and its own file is still those
        bytes: None otherwise, and nothing is changed."""
        for _turn in range(_TURNS):
            # The account's item is read before the document, and the change is written only where its number is
            # still that one: a change of the account between (a takedown is one) cancels this one, which reads the
            # document again, so a share checked against the document as it was never lands on a takedown.
            account_item = self._account(account)
            prior = self.document(ident)
            if own is not None and (prior is None or prior["account"] != account or account_item.get("deleting")
                                    or prior["files"][0]["version"] != own):
                return None
            if prior is None or prior["account"] != account:
                raise LookupError(f"no document {ident}")
            if values.get("shared") and self.share_check is not None:
                self.share_check({**prior, **values})
            seq, now, number = self._number(account, account_item)
            record = {**prior, **values, "seq": seq}
            names = {f"#v{index}": key for index, key in enumerate([*values, "seq"])}
            given = {f":v{index}": value for index, value in enumerate([*values.values(), seq])}
            writes = [number, {"Update": {
                "TableName": self.tables.documents, "Key": item({"id": ident}),
                "UpdateExpression": "SET " + ", ".join(f"{name} = {name.replace('#', ':')}" for name in names),
                "ConditionExpression": "#account = :account AND #version = :version",
                "ExpressionAttributeNames": {**names, "#account": "account", "#version": "version"},
                "ExpressionAttributeValues": item({**given, ":account": account, ":version": prior["version"]})}},
                self._change(account, seq, now, ident, prior["version"], places)]
            if self._transact(writes) is None:
                return record
        raise Conflict(f"the account's other changes kept this one from its turn {_TURNS} times: make it again")

    def delete(self, account: str, ident: str) -> dict[str, Any]:
        """Delete the account's document ``ident`` and its name's claim, the change (the document gone) numbered in
        the account's feed; the record it was. Its bytes are kept (the module). ``LookupError`` for a document that
        is not the account's."""
        for _turn in range(_TURNS):
            account_item = self._account(account)
            prior = self.document(ident)
            if prior is None or prior["account"] != account:
                raise LookupError(f"no document {ident}")
            # Its bytes may be named by nothing now (the sweep's), and are the account's budget's again.
            seq, now, number = self._number(account, account_item, dirty=True,
                                            stored=int(account_item.get("stored") or 0) - _held_bytes(prior))
            places = ["recents", "starred"] if prior.get("starred") else ["recents"]
            writes = [number, {"Delete": {
                "TableName": self.tables.documents, "Key": item({"id": ident}),
                "ConditionExpression": "#account = :account AND #version = :version",
                "ExpressionAttributeNames": {"#account": "account", "#version": "version"},
                "ExpressionAttributeValues": item({":account": account, ":version": prior["version"]})}},
                self._change(account, seq, now, ident, None, places)]
            if prior.get("location") is not None:
                writes.append({"Delete": {"TableName": self.tables.documents,
                                          "Key": item({"id": claim_key(account, prior["location"])})}})
            if self._transact(writes) is None:
                return prior
        raise Conflict(f"the account's other changes kept this one from its turn {_TURNS} times: delete it again")

    # --- the change feed -----------------------------------------------------------------------------------------

    def feed(self, account: str) -> dict[str, Any]:
        """The account's feed as it is now: ``{"epoch", "seq"}`` (``seq`` 0 and ``epoch`` None before its first change)."""
        held = plain(self.dynamodb.get_item(TableName=self.tables.accounts, Key=item({"id": account}),
                                            ConsistentRead=True).get("Item")) or {}
        return {"epoch": held.get("epoch"), "seq": held.get("seq", 0)}

    def changes(self, account: str, after: int) -> list[dict[str, Any]]:
        """The account's changes numbered after ``after``, in order (those the feed still keeps)."""
        found, start = [], None
        while True:
            more = {"ExclusiveStartKey": start} if start else {}
            page = self.dynamodb.query(
                TableName=self.tables.feed, KeyConditionExpression="#account = :account AND #seq > :seq",
                ExpressionAttributeNames={"#account": "account", "#seq": "seq"},
                ExpressionAttributeValues=item({":account": account, ":seq": after}), ConsistentRead=True, **more)
            found += [plain(each) for each in page.get("Items", [])]
            start = page.get("LastEvaluatedKey")
            if not start:
                return found
