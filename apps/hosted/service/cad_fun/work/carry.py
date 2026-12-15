"""What a CAD function is given to work with: no credential of the service's, only the task's own links.

A CAD function runs an account's code, in a process of the function's own user, on a machine where that code can
read whatever the function's process holds (its memory, its environment). So the function holds nothing worth
reading: its role may write its log and no more, and what a task needs comes with its invocation (``Grant``), each
piece a link the API signed for that one task, which dies with it:

* ``files``: what to place before the run, each ``{"name", "url"}``, the link a read of one object of the account's;
* ``upload``: one form (S3's POST) that writes under the task's own short-lived prefix of the bucket and nowhere
  else, each object ``MAX_UPLOAD`` bytes at most, with the SHA-256 S3 checks it against as it takes it;
* ``marks``: the links that read the task's two marks, ``started`` (written by the function that took it: a second
  delivery of one invocation finds it and stops) and ``cancel`` (written by the API where the task is asked to
  stop).

``Carry`` is those calls over HTTPS, with the standard library alone; a test gives its own.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import os
import shutil
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit

__all__ = ["Carry", "Grant", "MAX_UPLOAD", "OUT", "RESULT", "STARTED", "CANCEL"]

#: The largest object a task's form writes, in bytes (the form's own condition: S3 refuses a larger one).
MAX_UPLOAD = 500 * 2**20
#: The names under a task's prefix: what the run made (``OUT`` + its name), what the function answered, the marks.
OUT = "out/"
RESULT = "result.json"
STARTED = "started"
CANCEL = "cancel"
_CHUNK = 1 << 20


@dataclass(frozen=True)
class Grant:
    """What an invocation carries for its task (the module)."""

    files: list[dict[str, Any]]
    upload: dict[str, Any]
    marks: dict[str, str]

    @classmethod
    def of(cls, event: dict[str, Any]) -> "Grant":
        files, upload, marks = event.get("files"), event.get("upload"), event.get("marks")
        if not (isinstance(files, list) and isinstance(upload, dict) and isinstance(marks, dict)
                and isinstance(upload.get("url"), str) and isinstance(upload.get("fields"), dict)
                and isinstance(upload.get("prefix"), str) and all(isinstance(marks.get(each), str)
                                                                  for each in (STARTED, CANCEL))
                and all(isinstance(each, dict) and isinstance(each.get("name"), str)
                        and isinstance(each.get("url"), str) for each in files)):
            raise ValueError("an invocation carries its task's files, its upload form and its marks")
        return cls(files, upload, marks)


def _digest(path: Path) -> tuple[str, int]:
    """A file's SHA-256, as S3 names it (base64), and its size."""
    digest, size = hashlib.sha256(), 0
    with open(path, "rb") as stream:
        while chunk := stream.read(_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return base64.b64encode(digest.digest()).decode("ascii"), size


class Carry:
    """A grant's calls (the module). ``seconds``: how long one call may wait on the network."""

    def __init__(self, seconds: float = 60.0) -> None:
        self.seconds = seconds

    def fetch(self, url: str, path: Path) -> int:
        """The object ``url`` reads, written at ``path``: its size."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=self.seconds) as answered, open(path, "wb") as out:  # noqa: S310
            shutil.copyfileobj(answered, out, _CHUNK)
        return path.stat().st_size

    def exists(self, url: str) -> bool:
        """Whether the object ``url`` reads is there."""
        request = urllib.request.Request(url, headers={"range": "bytes=0-0"})  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=self.seconds) as answered:  # noqa: S310
                answered.read()
            return True
        except urllib.error.HTTPError as error:
            if error.code in (403, 404, 416):  # 416: there, and empty
                return error.code == 416
            raise

    def upload(self, form: dict[str, Any], name: str, path: Path) -> int:
        """The file at ``path`` written as ``name`` under the form's prefix: its size. Refused by S3 (an
        ``OSError``) where it is larger than the form allows."""
        checksum, size = _digest(path)
        fields = {**form["fields"], "key": form["prefix"] + name, "x-amz-checksum-sha256": checksum}
        boundary = uuid.uuid4().hex
        head = b"".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode("utf-8")
            for field, value in fields.items())
        head += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="file"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n").encode("utf-8")
        tail = f"\r\n--{boundary}--\r\n".encode("utf-8")

        def body() -> Iterator[bytes]:
            yield head
            with open(path, "rb") as stream:
                while chunk := stream.read(_CHUNK):
                    yield chunk
            yield tail

        target = urlsplit(form["url"])
        connection = http.client.HTTPSConnection(target.netloc, timeout=self.seconds)
        try:
            connection.request("POST", target.path or "/", body=body(), headers={
                "content-type": f"multipart/form-data; boundary={boundary}",
                "content-length": str(len(head) + size + len(tail))})
            answered = connection.getresponse()
            said = answered.read(2000)
            if answered.status not in (200, 201, 204):
                raise OSError(f"the upload of {name} ({size} bytes) was refused: {answered.status} "
                              f"{said.decode('utf-8', errors='replace')[:300]}")
        finally:
            connection.close()
        return size

    def put(self, form: dict[str, Any], name: str, data: bytes, scratch: Path) -> int:
        """``data`` written as ``name`` under the form's prefix, by way of a file in ``scratch``."""
        held = scratch / f"upload-{os.getpid()}-{uuid.uuid4().hex}"
        held.write_bytes(data)
        try:
            return self.upload(form, name, held)
        finally:
            held.unlink(missing_ok=True)
