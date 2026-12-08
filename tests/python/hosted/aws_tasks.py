"""The hosted service with its tasks (``cad_fun.tasks``) over the stand-ins: the API's side called as its URL calls
it, and the CAD functions' side called as an invocation calls it (``cad_fun.work.function.handle``), with the
links a task is given answered by the stand-in bucket (``FakeCarry``) and a command that stands in for ``cad`` where
a test wants no kernel (``stub_python``)."""

from __future__ import annotations

import base64
import contextlib
import dataclasses
import hashlib
import io
import json
import re
import stat
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from tests.python.hosted.aws_fakes import ClientError
from tests.python.hosted.aws_service import BUCKET, Service, payload

from cad._engine.mesh_format import TESSELLATION  # noqa: E402
from cad_fun.tasks import CANCEL, OUT, PIECES, RESULT, STARTED, Functions, Tasks, settled, temporary_key  # noqa: E402
from cad_fun.work.function import handle  # noqa: E402
from cad_fun.work.runs import Scratch  # noqa: E402

TASKS = "t-tasks"
GUARD = {"x-cad-viewer": "1"}
PNG = b"\x89PNG\r\n\x1a\n" + b"a picture"
STEP = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"


class Context:
    """An invocation's context: its tenant, and the time it has left."""

    def __init__(self, tenant: str | None, seconds: float = 900.0) -> None:
        self.tenant_id, self.seconds = tenant, seconds

    def get_remaining_time_in_millis(self) -> int:
        return int(self.seconds * 1000)


def _with_forms(s3: Any) -> None:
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


class FakeCarry:
    """A task's links answered by the stand-in bucket as S3 answers them (``cad_fun.work.carry.Carry``): a read of
    what a link names, and the form's own conditions held to -- its prefix, its largest object, its checksum."""

    def __init__(self, s3: Any) -> None:
        self.s3 = s3

    def fetch(self, url: str, path: Path) -> int:
        body, _kind = self.s3.fetch(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return len(body)

    def exists(self, url: str) -> bool:
        try:
            self.s3.fetch(url)
        except ClientError as error:
            if error.response["Error"]["Code"] != "NoSuchKey":
                raise
            return False
        return True

    def upload(self, form: dict[str, Any], name: str, path: Path) -> int:
        return self.put(form, name, Path(path).read_bytes(), Path(path).parent)

    def put(self, form: dict[str, Any], name: str, data: bytes, scratch: Path) -> int:
        policy = json.loads(form["fields"]["policy"])
        key = form["prefix"] + name
        prefix = next(each[2] for each in policy["conditions"] if isinstance(each, list) and each[1] == "$key")
        most = next(each[2] for each in policy["conditions"] if isinstance(each, list)
                    and each[0] == "content-length-range")
        if policy["expires-at"] < time.time() or not key.startswith(prefix) or len(data) > most:
            raise OSError(f"the upload of {name} ({len(data)} bytes) was refused: 403")
        bucket = urlparse(form["url"]).hostname.split(".")[0]
        self.s3.put_object(Bucket=bucket, Key=key, Body=data)
        self.s3.objects[(bucket, key)]["Checksum"] = base64.b64encode(hashlib.sha256(data).digest()).decode()
        return len(data)


class TaskService(Service):
    """``Service`` with the tasks table and the tasks over it; ``invoked`` lists each function asked to run a task
    (``(function, account, payload)``), none of which runs until a test runs it (``run``). The service's own tasks,
    which a commit starts to make what its document's page draws (``cad_fun.pieces``), are listed apart
    (``making``), so a test of the others runs them in the order it started them."""

    def __init__(self, **options: Any) -> None:
        super().__init__(work=lambda store: Tasks(store, TASKS, Functions("f-build", "f-read"), self._invoke,
                                                  clock=self.clock, sleep=self._sleep, new_id=self._id), **options)
        self.tasks = self.app.tasks
        # An account's deletion takes its tasks: the sweeper is told their table, as the stack tells it.
        self.sweeper.names = dataclasses.replace(self.sweeper.names, tasks=TASKS)
        _with_forms(self.s3)
        self.carry = FakeCarry(self.s3)
        self.dynamodb.schemas[TASKS] = {"key": ("account", "sk")}
        self.dynamodb.items[TASKS] = {}
        self.invoked: list[tuple[str, str, dict[str, Any]]] = []
        self.making: list[tuple[str, str, dict[str, Any]]] = []
        self.sleeping: list[Any] = []  # called at each sleep of a wait: what happens meanwhile
        self.refusing: Exception | None = None  # what an invocation is refused with, where a test sets one
        self.count = 0
        self.logged: list[str] = []  # what each invocation run here logged

    def _id(self) -> str:
        self.count += 1
        return f"00000000-0000-4000-8000-{self.count:012d}"

    def _invoke(self, function: str, account: str, sent: dict[str, Any]) -> None:
        if self.refusing is not None:
            raise self.refusing
        (self.making if sent["kind"] == PIECES else self.invoked).append((function, account, sent))

    def _sleep(self, seconds: float) -> None:
        self.clock.now += seconds
        for meanwhile in self.sleeping:
            meanwhile()

    def post(self, token: str | None, body: Any, **options: Any) -> dict[str, Any]:
        """``POST /api/tasks`` with ``body`` as JSON."""
        return self.call("POST", "/api/tasks", token=token, headers=GUARD,
                         body=body if isinstance(body, bytes) else json.dumps(body).encode(), **options)

    def started(self, token: str, body: dict[str, Any]) -> str:
        """A task started with ``body``: its id."""
        answered = self.post(token, body)
        assert answered["statusCode"] == 202, answered
        return payload(answered)["id"]

    def read(self, token: str, ident: str, **options: Any) -> dict[str, Any]:
        answered = self.call("GET", f"/api/tasks/{ident}", token=token, **options)
        assert answered["statusCode"] == 200, answered
        return payload(answered)

    def run(self, scratch: Scratch, python: str, *, seconds: float = 900.0, tenant: str | None = None,
            which: int = 0, finish: bool = True, making: bool = False) -> dict[str, Any]:
        """The invocation ``invoked[which]`` (with ``making``, ``making[which]``), run as its function runs it, in
        ``scratch`` with ``python``; then, with ``finish``, its end sent to the service as Lambda sends it
        (``ended``)."""
        function, account, sent = (self.making if making else self.invoked).pop(which)
        sent = json.loads(json.dumps(sent))  # as it travels
        with contextlib.redirect_stdout(io.StringIO()) as logged:  # the function's own log line
            ran = handle(function.removeprefix("f-"), sent, Context(tenant if tenant is not None else account, seconds),
                         scratch=scratch, carry=self.carry, tenants=True, python=python, clock=self.clock)
        self.logged.append(logged.getvalue())
        if finish:
            self.ended(sent, ran)
        return ran

    # A function's side, played on the bucket where a test runs none: what one writes under its task's prefix.

    def _leave(self, key: str, data: bytes) -> None:
        self.s3.put_object(Bucket=BUCKET, Key=key, Body=data)
        self.s3.objects[(BUCKET, key)]["Checksum"] = base64.b64encode(hashlib.sha256(data).digest()).decode()

    def stopping(self, account: str, ident: str) -> bool:
        """Whether the task's function would read that it was asked to stop."""
        return (BUCKET, temporary_key(account, ident, CANCEL)) in self.s3.objects

    def took(self, account: str, ident: str) -> bool:
        """The task marked started, as the function that takes it marks it: whether it was this one's to take
        (not one taken already, or canceled before it began)."""
        key = temporary_key(account, ident, STARTED)
        if (BUCKET, key) in self.s3.objects or self.stopping(account, ident):
            return False
        self._leave(key, b"{}")
        return True

    def left(self, account: str, ident: str, state: str, *, files: dict[str, bytes] | None = None,
             settle: bool = True, **answer: Any) -> dict[str, Any] | None:
        """What a function leaves as it ends its task as ``state``: ``files`` it made, then its answer (``result``,
        ``error``, ``timings``); and, with ``settle``, the task settled from it: its item then."""
        for name, data in (files or {}).items():
            self._leave(temporary_key(account, ident, OUT + name), data)
        self._leave(temporary_key(account, ident, RESULT), json.dumps({"state": state, **answer}).encode())
        return self.tasks.settle(account, ident) if settle else None

    def built(self, account: str, ident: str, name: str = "robots/arm.xbf", **options: Any) -> dict[str, Any] | None:
        """A build ended as done, its document ``name`` made (``left``)."""
        return self.left(account, ident, "done", files={name: b"an xbf a build made"},
                         result={"built": {"name": name}, "report": {"ok": True}}, **options)

    def ended(self, sent: dict[str, Any], answered: Any, condition: str = "Success") -> dict[str, Any]:
        """An invocation's end as Lambda sends it to the finish function: what that answers."""
        return settled(self.tasks, {"version": "1.0", "requestContext": {"condition": condition},
                                    "requestPayload": sent, "responsePayload": answered})


# The command a stubbed run starts in place of Python: it logs how it was started, then answers as ``cad`` would
# for the few things a handler's test asks, by what the module's code or the verb's arguments say.
_STUB = r'''
import json, os, subprocess, sys, time
from pathlib import Path

args = sys.argv[1:]
if args[:1] == ["-P"] and args[1].endswith("/work/pieces.py"):  # the CAD functions' own program, run by its path
    module, rest = "pieces", args[2:]
else:
    assert args[:2] == ["-P", "-m"], args
    module, rest = args[2], args[3:]
log = Path(os.environ["STUB_LOG"])
here = Path.cwd()
with log.open("a", encoding="utf-8") as out:
    out.write(json.dumps({"module": module, "argv": rest, "cwd": os.getcwd(), "environ": dict(os.environ),
                          "found": sorted(path.relative_to(here).as_posix() for path in here.rglob("*")
                                          if path.is_file())}) + "\n")

def say(found):
    print(json.dumps(found), flush=True)

if module == "cad._internal.program":
    assert rest[:2] == ["--build", "--json"], rest
    words = rest[2:]
    name = words[0]
    model = words[1] if len(words) > 1 else Path(name).stem
    code = (here / name).read_text(encoding="utf-8")
    source = {"script": str(here / name), "name": model, "xbf": str((here / name).with_suffix(".xbf"))}
    if "SLOW" in code:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)
        (log.parent / "child.pid").write_text(str(child.pid), encoding="utf-8")
        print("started", flush=True)
        time.sleep(120)
    if "SEVERAL" in code and len(words) == 1:
        say({"ok": False, "error": f"{name} declares 2 models: name one, cad build {name}::MODEL", "reason": "usage",
             "models": [f"{name}::first", f"{name}::second"]})
        sys.exit(2)
    if "ABSENT" in code:
        error = ('Traceback (most recent call last):\n  File "%s", line 1, in <module>\n    import absent_at_run_time\n'
                 "ModuleNotFoundError: No module named 'absent_at_run_time'" % (here / name))
        print(error, file=sys.stderr)
        say({"ok": False, "error": "ModuleNotFoundError: No module named 'absent_at_run_time'", "reason": "failed"})
        sys.exit(1)
    if "raise" in code:
        error = ('Traceback (most recent call last):\n  File "%s", line 6, in %s\n    raise ValueError("Box width must '
                 'be positive")\nValueError: Box width must be positive' % (here / name, model))
        print("the model printed this before it failed")
        print(error, file=sys.stderr)
        say({"ok": False, "model": model, "error": error, "source": source, "wall": 0.2, "fresh": True,
             "reason": "failed"})
        sys.exit(1)
    xbf = Path(source["xbf"])
    xbf.write_bytes(b"XBF " + code.encode("utf-8"))
    derived = xbf.with_suffix(".step")
    derived.write_bytes(b"ISO-10303-21;")
    (here / "notes.txt").write_text("not a document", encoding="utf-8")
    print("the module printed this")
    say({"ok": True, "model": model, "source": source, "files": {str(xbf): {}, str(derived): {}},
         "parameters": [{"name": "width", "value": 40, "kind": "float", "min": 10, "max": 80, "step": None,
                         "unit": "mm", "file": str(here / name), "line": 3}],
         "wall": 0.12, "fresh": "WARM" not in code})
elif module == "cad._cli":
    verb, source = rest[0], rest[1]
    if not (here / source).is_file():
        say({"ok": False, "error": f"no file {source}", "reason": "not_found"})
        sys.exit(1)
    if "#refused" in rest:
        print("cad inspect: no such reference #refused", file=sys.stderr)
        say({"ok": False, "error": "no such reference #refused", "reason": "invalid_argument"})
        sys.exit(2)
    if verb == "snapshot":
        if rest[2].startswith("--job"):
            for name in ("front.png", "top.png"):
                (here / ".out" / name).write_bytes(PNG)
        else:
            Path(rest[2]).write_bytes(PNG)
    if verb == "export":
        Path(rest[2]).write_bytes(STEP)
    say({"ok": True, "verb": verb, "file": str(here / source), "bytes": (here / source).stat().st_size,
         "files": sorted(path.relative_to(here).as_posix() for path in here.rglob("*") if path.is_file()),
         "argv": rest})
elif module == "pieces":
    # What ``cad_fun/work/pieces.py`` leaves of a document, by what its file says: its parts are the words after
    # ``PARTS`` (two where it says none), each one's mesh as many bytes as the number after its ``=``.
    import struct

    placed, asked = rest[0], json.loads(rest[1])
    data = (here / placed).read_bytes()
    out = here / ".out"
    out.mkdir(exist_ok=True)
    if b"UNREADABLE" in data:
        say({"ok": False, "reason": "unreadable", "error": f"cannot read {placed}: it is no document",
             "hint": "fix the file, or build its model again"})
        sys.exit(1)
    if b"SLOW" in data:
        time.sleep(120)
    what, version, stem = asked["what"], asked["version"], Path(placed).stem
    if what == "export":
        (out / "export").write_bytes(b"written as " + asked["format"].encode() + b": " + data)
    elif what == "picture":
        # A PNG's first bytes, of a card's size (of another where the file says ``SMALLPICTURE``), then the file's.
        if b"UNPICTURED" in data:
            say({"ok": False, "reason": "unreadable", "error": f"cannot draw {placed}", "hint": "fix the file"})
            sys.exit(1)
        size = (48, 32) if b"SMALLPICTURE" in data else (480, 320)
        (out / "picture.png").write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
                                          + struct.pack(">II", *size) + b"\x08\x06\x00\x00\x00" + b" of " + data[:24]
                                          + (b"." * 2**20 if b"LONGPICTURE" in data else b""))
    else:
        parts = {}
        for line in data.decode("utf-8", "replace").splitlines():
            if line.startswith("PARTS "):
                for word in line.split()[1:]:
                    key, _, size = word.partition("=")
                    parts[key] = int(size or 0)
        parts = parts or {"part-a": 0, "part-b": 0}
        if placed.endswith(".dxf"):
            pieces = [("drawing", f"dxf:{version}:{stem}", b'{"drawing": "' + data[:20] + b'"}')]
        elif what == "draw":
            kind = "xbf" if placed.endswith(".xbf") else "step"
            structure = json.dumps({"tessellation": TESSELLATION, "of": data[:20].decode("utf-8", "replace"),
                                    "prototypes": [{"index": at, "key": key} for at, key in enumerate(parts)],
                                    "instances": [{"prototype": at} for at in range(len(parts))] * 2})
            pieces = [("structure", f"{kind}:{version}:{stem}", structure.encode())]
            pieces += [("mesh", f"{key}@{TESSELLATION}", (b"mesh of " + key.encode()).ljust(size, b".") + data[:8])
                       for key, size in parts.items()]
        else:
            pieces = [("elements", f"{key}@{TESSELLATION}", json.dumps({"faces": {"1": {"of": key}}}).encode())
                      for key in parts]
        index, at = [], 0
        with open(out / f"{what}.pack", "wb") as pack:
            for kind, name, piece in pieces:
                pack.write(struct.pack("<I", len(piece)) + piece)
                index.append([kind, name, at + 4, len(piece)])
                at += 4 + len(piece)
        if b"OUTSIDE" in data:
            index[-1][3] += 1  # an index that names what its pack does not hold
        (out / f"{what}.json").write_text(json.dumps({"made": 1, "what": what, "version": version, "pieces": index}))
    say({"ok": True, "what": what})
else:
    raise SystemExit(f"no stub for {module}")
'''


def stub_python(folder: Path) -> tuple[str, Path]:
    """A command that stands in for Python where a run starts ``cad`` (see ``_STUB``), made in ``folder``: its path,
    and the log it appends each start to (one JSON object a line: ``module``, ``argv``, ``cwd``, ``environ``, and ``found``, the files it
    found in its folder)."""
    program = folder / "stub.py"
    program.write_text(f"PNG = {PNG!r}\nSTEP = {STEP!r}\nTESSELLATION = {TESSELLATION!r}\n" + _STUB, encoding="utf-8")
    command = folder / "python"
    command.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{program}" "$@"\n', encoding="utf-8")
    command.chmod(command.stat().st_mode | stat.S_IXUSR)
    return str(command), folder / "stub.log"


def starts(log: Path) -> list[dict[str, Any]]:
    """Each start the stub logged."""
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
