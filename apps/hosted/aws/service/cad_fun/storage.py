"""What an account holds and every change to it: its files' bytes in S3, its documents and its change feed in DynamoDB.

**Bytes.** A file's bytes are kept once an account, by their SHA-256, at ``accounts/<account>/blobs/<sha256>``:
written once (``If-None-Match: *``, S3 checking the digest as it takes them) and never changed, so a key names the
same bytes for good. Nothing is shared between accounts.

**A document** is one item of the documents table, by its id (a random UUID, the shape of a local document's id, so
the page reads both alike): its ``account``, ``kind`` and ``name`` (its own file's, as a local read names it),
``files`` (``{"name", "size", "version"}`` each, its own first, then the assets its viewing reads, a file's name its
path among them and its version the SHA-256 of its bytes), ``source`` (a model's source, the same way, never a page's
to read), its ``version`` (its files and its source together, by the local service's formula,
``document_files.together``), what a page needs beside the files (``facts``) and the parameters the document records
(``parameters``), the account's name of it (``location``, ``parts/arm.xbf``: a folder and a name), whether anyone
with its link reads it (``shared``), when it was made and last changed (``created``, ``updated``), whether its owner
starred it (``starred``) and the number of the change that last changed it in the account's feed (``seq``). Only its
current version is kept. The account's documents, the last changed first, are the table's index ``account-updated``.
A document the account names (``location``) has a second item beside it, its name's claim (``name:<account>:<the
name's SHA-256>`` → ``document``), which a commit of that name finds the document by, and which makes one name one
document however many commits of it come at once (it has no ``updated``, so the index never lists it).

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
no version (``gone``). Its bytes are left where they are: another document of the account may name them, and a
document's last version's bytes stay until a sweep takes those no document names (not built yet).

**Uploads** (``upload``): a short-lived link that PUTs one file's bytes at their key, which S3 takes only with the
SHA-256 and the length it was made for, and only where the key holds nothing yet: one PUT, which S3 takes up to
5 GB and whose whole bytes it checks against the digest (a multipart upload's checksum is its parts', never the
file's digest), for files of at most ``FILE_BYTES``.

**Forgetting an account** (``forget``) deletes its documents, their names, its feed and its bytes, one after another.

The clients are boto3's low-level ``s3`` and ``dynamodb`` clients, given, so a test gives its own.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from cad._engine.ids import is_id
from cad._viewer.document_files import together
from cad._viewer.kinds import file_kind

__all__ = ["Conflict", "DOCUMENT_FILES", "FEED_DAYS", "FILE_BYTES", "Missing", "RECORD_BYTES", "Store", "Tables",
           "TooLarge", "UPLOAD_SECONDS", "blob_key", "claim_key"]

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
DOCUMENT_FILES = 1000
RECORD_BYTES = 300_000
UPLOAD_SECONDS = 15 * 60
# How many of the account's bytes are asked after at once (one HEAD each).
_ASKED_TOGETHER = 16


class Missing(Exception):
    """A commit named bytes the account does not hold: ``shas``, each once, to send first."""

    def __init__(self, shas: list[str]) -> None:
        super().__init__(f"{len(shas)} file{'s' if len(shas) != 1 else ''} not sent yet")
        self.shas = shas


class Conflict(Exception):
    """A commit of a document that changed since it was read, or that is not the account's."""


class TooLarge(ValueError):
    """A document past a ceiling (``DOCUMENT_FILES``, ``RECORD_BYTES``, ``FILE_BYTES``)."""


def claim_key(account: str, location: str) -> str:
    """The id of the item that holds which document the account names ``location``."""
    return f"name:{account}:{hashlib.sha256(location.encode('utf-8')).hexdigest()}"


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

    def copy_blob(self, source: str, account: str, sha: str) -> None:
        """The bytes of ``sha`` that the account ``source`` holds, copied among ``account``'s (a clone of a share),
        where it holds none of them yet."""
        if self.held(account, sha) is not None:
            return
        self.s3.copy_object(Bucket=self.bucket, Key=blob_key(account, _sha(sha)),
                            CopySource={"Bucket": self.bucket, "Key": blob_key(source, _sha(sha))},
                            ContentType="application/octet-stream", MetadataDirective="REPLACE")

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

    def claimed(self, account: str, location: str) -> str | None:
        """The id of the account's document named ``location``, or None."""
        found = plain(self.dynamodb.get_item(TableName=self.tables.documents, Key=item({"id": claim_key(account, location)}),
                                             ConsistentRead=True).get("Item"))
        return found["document"] if found else None

    def _number(self, account: str) -> tuple[int, float, dict[str, Any]]:
        """The account's next number in its feed, now, and the transaction's update that takes it (conditional on
        the number read: none, before its first change); the rest of the account (who it is, sign-in's) is left."""
        held = plain(self.dynamodb.get_item(TableName=self.tables.accounts, Key=item({"id": account}),
                                            ConsistentRead=True).get("Item"))
        seq = (held or {}).get("seq", 0) + 1
        now = self.clock()
        return seq, now, {"Update": {
            "TableName": self.tables.accounts, "Key": item({"id": account}),
            "UpdateExpression": "SET #seq = :seq, #epoch = if_not_exists(#epoch, :epoch), "
                                "#created = if_not_exists(#created, :now)",
            "ConditionExpression": "attribute_not_exists(#seq) OR #seq = :prior",
            "ExpressionAttributeNames": {"#seq": "seq", "#epoch": "epoch", "#created": "created"},
            "ExpressionAttributeValues": item({":seq": seq, ":prior": seq - 1, ":epoch": secrets.token_hex(8),
                                               ":now": now})}}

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
        kind = file_kind(listed[0][0])
        if kind is None:
            raise ValueError(f"{listed[0][0]} is no document CAD opens")
        if location is not None:
            _name(location)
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
        version = together([(name, None, sha) for name, sha in listed + sourced])
        for _turn in range(_TURNS):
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
            seq, now, number = self._number(account)
            ident = prior["id"] if prior else self.new_id()
            where = prior.get("location") if prior else location
            record = {"id": ident, "account": account, "kind": kind, "name": listed[0][0].rsplit("/", 1)[-1],
                      "location": where, "version": version, "files": entries, "source": kept_source or None,
                      "facts": facts or None, "parameters": parameters,
                      "shared": bool(prior and prior.get("shared")) if shared is None else bool(shared),
                      "created": prior["created"] if prior else now, "updated": now,
                      "starred": bool(prior and prior.get("starred")), "seq": seq}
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
            # The account's number taken by another change, an id taken already, or the name claimed by another
            # commit of it: read again.
        raise Conflict(f"the account's other changes kept this one from its turn {_TURNS} times: commit it again")

    def change(self, account: str, ident: str, values: dict[str, Any], places: list[str]) -> dict[str, Any]:
        """Set ``values`` of the account's document ``ident`` (``starred``, ``shared``), its version kept, the change
        numbered in the account's feed as moving ``places``; the record as written. ``LookupError`` for a document
        that is not the account's."""
        for _turn in range(_TURNS):
            prior = self.document(ident)
            if prior is None or prior["account"] != account:
                raise LookupError(f"no document {ident}")
            seq, now, number = self._number(account)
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
            prior = self.document(ident)
            if prior is None or prior["account"] != account:
                raise LookupError(f"no document {ident}")
            seq, now, number = self._number(account)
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

    def forget(self, account: str) -> None:
        """Deletes what the account holds: its documents and their names, its feed and its bytes (the account's own item is sign-in's
        to delete)."""
        found, _more = self.documents(account, 1 << 30)
        for record in found:
            if record.get("location") is not None:
                self.dynamodb.delete_item(TableName=self.tables.documents,
                                          Key=item({"id": claim_key(account, record["location"])}))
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
