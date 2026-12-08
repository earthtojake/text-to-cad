"""What an account holds and every change to it: its files' bytes in S3, its documents and its change feed in DynamoDB.

**Bytes.** A file's bytes are kept once an account, by their SHA-256, at ``accounts/<account>/blobs/<sha256>``:
written once (``If-None-Match: *``, S3 checking the digest as it takes them) and never changed, so a key names the
same bytes for good. Nothing is shared between accounts.

**A document** is one item of the documents table, by its id (a random UUID, the shape of a local document's id, so
the page reads both alike): its ``account``, ``kind`` and ``name`` (its own file's, as a local read names it),
``files`` (``{"name", "size", "version"}`` each, its own first, a file's version the SHA-256 of its bytes), its
``version`` (the files' together, by the local service's formula, ``document_files.together``), what a page needs
beside the files (``facts``) and the parameters the document records (``parameters``), when it was made and last
changed (``created``, ``updated``), whether its owner starred it (``starred``) and the number of the change that last
changed it in the account's feed (``seq``). The account's documents, the last changed first, are the table's index
``account-updated``.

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

**Forgetting an account** (``forget``) deletes its documents, its feed and its bytes, one after another.

The clients are boto3's low-level ``s3`` and ``dynamodb`` clients, given, so a test gives its own.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from cad._engine.ids import is_id
from cad._viewer.document_files import together
from cad._viewer.kinds import file_kind

__all__ = ["Conflict", "FEED_DAYS", "Missing", "Store", "Tables", "blob_key"]

# How long the feed keeps a change: a cursor older than this reads the current state again.
FEED_DAYS = 30
# How many times a commit takes its turn again when another commit of its account took its number first.
_TURNS = 8
# A short-lived link to a file's bytes: long enough to start reading them, no longer.
LINK_SECONDS = 300
# Where the page's own files are kept: the static site (CloudFront's default origin).
SITE = "site/"


class Missing(Exception):
    """A commit named bytes the account does not hold: ``shas``, each once, to send first."""

    def __init__(self, shas: list[str]) -> None:
        super().__init__(f"{len(shas)} file{'s' if len(shas) != 1 else ''} not sent yet")
        self.shas = shas


class Conflict(Exception):
    """A commit of a document that changed since it was read, or that is not the account's."""


@dataclass(frozen=True)
class Tables:
    """The tables' names, as the stack named them."""

    accounts: str
    documents: str
    feed: str
    tokens: str


def blob_key(account: str, sha: str) -> str:
    """Where an account keeps the bytes of SHA-256 ``sha``."""
    return f"accounts/{account}/blobs/{sha}"


def _sha(value: Any) -> str:
    """``value`` as a SHA-256 in lower-case hex, else ``ValueError``."""
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError(f"{value!r} is no SHA-256 (64 lower-case hex digits)")
    return value


def _name(value: Any) -> str:
    """A file's name in a document: a relative path, ``/`` between folders, none of its parts empty, ``.`` or ``..``."""
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value or value.startswith("/") \
            or any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError(f"{value!r} is no file's name: a relative path, / between folders, no part empty, . or ..")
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
                 clock: Callable[[], float] = time.time, new_id: Callable[[], str] = lambda: str(uuid.uuid4())) -> None:
        self.s3, self.dynamodb, self.bucket, self.tables = s3, dynamodb, bucket, tables
        self.clock, self.new_id = clock, new_id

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

    def held(self, account: str, sha: str) -> int | None:
        """The size of the bytes of ``sha`` the account holds, or None for none."""
        try:
            found = self.s3.head_object(Bucket=self.bucket, Key=blob_key(account, _sha(sha)))
        except Exception as error:  # noqa: BLE001
            if error_code(error) in ("404", "NoSuchKey", "NotFound"):
                return None
            raise
        return int(found["ContentLength"])

    def missing(self, account: str, shas: Iterable[str]) -> list[str]:
        """Which of ``shas`` the account does not hold, each once, in the order given."""
        return [sha for sha in dict.fromkeys(shas) if self.held(account, sha) is None]

    def link(self, account: str, sha: str, content_type: str, seconds: int = LINK_SECONDS) -> str:
        """A link that reads the bytes of ``sha`` for ``seconds``, answered as ``content_type``."""
        return self.s3.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": blob_key(account, _sha(sha)),
                                  "ResponseContentType": content_type},
            ExpiresIn=seconds)

    def site_file(self, name: str) -> bytes | None:
        """One of the static site's files (``SITE``), or None where it has none."""
        try:
            found = self.s3.get_object(Bucket=self.bucket, Key=SITE + name)
        except Exception as error:  # noqa: BLE001
            if error_code(error) in ("404", "NoSuchKey", "NotFound"):
                return None
            raise
        return found["Body"].read()

    # --- documents -----------------------------------------------------------------------------------------------

    def document(self, ident: str) -> dict[str, Any] | None:
        """The document of id ``ident``, any account's, or None."""
        if not is_id(ident):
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

    def commit(self, account: str, files: Iterable[tuple[str, str]], *, document: str | None = None,
               expect: str | None = None, facts: dict[str, Any] | None = None,
               parameters: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """A version of a document: ``files`` (``(name, sha256)`` each, the document's own file first), every one's
        bytes held by the account already. A new document where ``document`` is None, else a new version of the
        account's document of that id, refused (``Conflict``) where its version is not ``expect`` (where given) or
        moved while this commit was made. Its record as written, its change numbered in the account's feed."""
        listed = [(_name(name), _sha(sha)) for name, sha in files]
        if not listed:
            raise ValueError("a document has at least one file: its own")
        if len({name for name, _ in listed}) != len(listed):
            raise ValueError("a document names each of its files once")
        kind = file_kind(listed[0][0])
        if kind is None:
            raise ValueError(f"{listed[0][0]} is no document CAD opens")
        sizes = {sha: self.held(account, sha) for _, sha in dict.fromkeys(listed)}
        missing = [sha for sha, size in sizes.items() if size is None]
        if missing:
            raise Missing(missing)
        entries = [{"name": name, "size": sizes[sha], "version": sha} for name, sha in listed]
        version = together([(name, None, sha) for name, sha in listed])
        for _turn in range(_TURNS):
            prior = None
            if document is not None:
                prior = self.document(document)
                if prior is None or prior["account"] != account:
                    raise LookupError(f"no document {document}")
                if expect is not None and prior["version"] != expect:
                    raise Conflict(f"{document} is at {prior['version']} now, not {expect}")
            held = plain(self.dynamodb.get_item(TableName=self.tables.accounts, Key=item({"id": account}),
                                                ConsistentRead=True).get("Item"))
            seq = (held or {}).get("seq", 0) + 1
            now = self.clock()
            ident = prior["id"] if prior else self.new_id()
            record = {"id": ident, "account": account, "kind": kind, "name": listed[0][0].rsplit("/", 1)[-1],
                      "version": version, "files": entries, "facts": facts or None, "parameters": parameters,
                      "created": prior["created"] if prior else now, "updated": now,
                      "starred": bool(prior and prior.get("starred")), "seq": seq}
            places = ["recents", "starred"] if record["starred"] else ["recents"]
            change = {"account": account, "seq": seq, "document": ident, "version": version, "places": places,
                      "at": now, "expires": int(now) + FEED_DAYS * 86400}
            mine = {"#id": "id"}
            # The account's number, moved on where it is still the one read (none, before its first change); the
            # rest of the account (who it is, sign-in's) is left as it is.
            account_update = {
                "Key": item({"id": account}),
                "UpdateExpression": "SET #seq = :seq, #epoch = if_not_exists(#epoch, :epoch), "
                                    "#created = if_not_exists(#created, :now)",
                "ConditionExpression": "attribute_not_exists(#seq) OR #seq = :prior",
                "ExpressionAttributeNames": {"#seq": "seq", "#epoch": "epoch", "#created": "created"},
                "ExpressionAttributeValues": item({":seq": seq, ":prior": seq - 1, ":epoch": secrets.token_hex(8),
                                                   ":now": now})}
            if prior is None:
                document_put = {"ConditionExpression": "attribute_not_exists(#id)", "ExpressionAttributeNames": mine}
            else:
                document_put = {"ConditionExpression": "#account = :account AND #version = :version",
                                "ExpressionAttributeNames": {"#account": "account", "#version": "version"},
                                "ExpressionAttributeValues": item({":account": account, ":version": prior["version"]})}
            try:
                self.dynamodb.transact_write_items(TransactItems=[
                    {"Update": {"TableName": self.tables.accounts, **account_update}},
                    {"Put": {"TableName": self.tables.documents, **document_put, "Item": item(record)}},
                    {"Put": {"TableName": self.tables.feed, "ConditionExpression": "attribute_not_exists(#seq)",
                             "ExpressionAttributeNames": {"#seq": "seq"}, "Item": item(change)}},
                ])
            except Exception as error:  # noqa: BLE001 -- only a transaction a condition cancelled is taken
                if error_code(error) != "TransactionCanceledException":
                    raise
                reasons = [reason.get("Code") for reason in getattr(error, "response", {}).get("CancellationReasons", [])]
                if len(reasons) > 1 and reasons[1] == "ConditionalCheckFailed":
                    if prior is None:
                        continue  # an id taken already: another one
                    raise Conflict(f"{ident} changed while this version was committed") from None
                continue  # the account's number was taken by another commit: read it again
            return plain(item(record)) or {}
        raise Conflict(f"the account's other changes kept this one from its turn {_TURNS} times: commit it again")

    def forget(self, account: str) -> None:
        """Deletes what the account holds: its documents, its feed and its bytes (the account's own item is sign-in's
        to delete)."""
        found, _more = self.documents(account, 1 << 30)
        for record in found:
            self.dynamodb.delete_item(TableName=self.tables.documents, Key=item({"id": record["id"]}))
        for change in self.changes(account, 0):
            self.dynamodb.delete_item(TableName=self.tables.feed, Key=item({"account": account, "seq": change["seq"]}))
        prefix, start = f"accounts/{account}/", None
        while True:
            more = {"ContinuationToken": start} if start else {}
            page = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=prefix, **more)
            keys = [{"Key": each["Key"]} for each in page.get("Contents", [])]
            if keys:
                self.s3.delete_objects(Bucket=self.bucket, Delete={"Objects": keys, "Quiet": True})
            start = page.get("NextContinuationToken")
            if not start:
                return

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
