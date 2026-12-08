"""The hosted service itself as a test's remote: its own code (``apps/hosted/aws/service``), in this process, on the
stand-ins for its clients (``tests.python.hosted.aws_service``, ``aws_fakes``), behind two small HTTP servers on this
computer -- its API's, each request handed to the function as the HTTP API hands it one, and one standing in for the
store its signed links name, at another origin (another port), as the real one is. So ``cad push``, ``cad clone``,
``cad list --remote``, ``cad delete LINK`` and ``cad login`` are held to what the service answers, not to a copy of
it. So are the tasks a command starts there (``cad build --remote``, a verb on a document's link): the service's
own tasks over the stand-ins (``tests.python.hosted.aws_tasks.TaskService``), and the CAD functions' side run by
their own handler (``cad_fun.work.function.handle``) while a request waits on a task or reads one, as a function would run it
meanwhile -- with a command that stands in for ``cad`` where a test wants no kernel (``stand_in``: it answers each
verb as the command does, its JSON's shape the command's own), or with this Python itself (``Remote.real``), which
runs the command. ``hold`` keeps the functions from running, as a remote too busy to start one, until ``release``.

Both servers keep every request they saw, with its headers (``seen``, ``stored``): a test reads there that the
account's bearer never reached the store. ``fault`` makes the next matching request answer as a test says, once: a
429, a 409 the service would give only in a race, a link whose time ran out. ``listed`` answers for a document no
commit of the service's makes (a kind it does not keep), as whoever answers for a remote may: what a clone judges for
itself. The standard library and cad alone.
"""

from __future__ import annotations

import base64
import hashlib
import json
import stat
import sys
import tempfile
import threading
import uuid
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from tests.python.hosted import aws_service, aws_tasks

FORM = "application/x-www-form-urlencoded"
#: A fault's answer: its status, its headers and its body.
Answer = tuple[int, dict[str, str], bytes]


def refusal(status: int, error: str, hint: str = "", headers: dict[str, str] | None = None, **more: Any) -> Answer:
    """A refusal as the service words one."""
    body = json.dumps({"error": error, **({"hint": hint} if hint else {}), **more}).encode()
    return status, {"content-type": "application/json; charset=utf-8", **(headers or {})}, body


def _xml(code: str, message: str) -> bytes:
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<Error><Code>{code}</Code><Message>{message}</Message></Error>'.encode()


class _Http:
    """One HTTP server on 127.0.0.1, each request given to ``answer(method, target, headers, body)``."""

    def __init__(self, answer: Callable[[str, str, dict[str, str], bytes], Answer]) -> None:
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:
                pass

            def _any(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                status, headers, data = answer(self.command, self.path,
                                               {name.lower(): value for name, value in self.headers.items()}, body)
                self.send_response(status)
                for name, value in headers.items():
                    if name.lower() not in ("content-length", "connection", "date", "server"):
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                if self.command != "HEAD":
                    try:
                        self.wfile.write(data)
                    except (BrokenPipeError, ConnectionResetError):
                        pass  # a command that was ended as it waited (a cancel's test) reads no answer

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _any  # noqa: N815

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self) -> None:
        self.http.shutdown()
        self.http.server_close()


# What a stood-in run starts in place of Python where it runs a verb (``python -P -m cad._cli <verb> ...``): the
# verb's own answer, in the shape the command gives it, and the files it writes; a build is the service's own
# stand-in's (``aws_tasks.stub_python``), but for a module whose text says ``# OUT=<file>``, which writes that file
# as a model that names its own does. What a verb's words say picks the answer a test asks for.
_VERBS = r'''
import json, os, runpy, sys
from pathlib import Path

args = sys.argv[1:]
assert args[:2] == ["-P", "-m"], args
module, rest = args[2], args[3:]
if module == "cad._internal.program" and "# OUT=" in (Path.cwd() / rest[2]).read_text(encoding="utf-8"):
    # A model that names its own file (``out="lid.xbf"``): the build writes that, beside its module.
    here, name = Path.cwd(), rest[2]
    code = (here / name).read_text(encoding="utf-8")
    model = rest[3] if len(rest) > 3 else Path(name).stem
    xbf = (here / name).parent / code.split("# OUT=", 1)[1].split()[0]
    with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as out:
        out.write(json.dumps({"module": module, "argv": rest, "cwd": os.getcwd(), "found": [name]}) + "\n")
    xbf.write_bytes(b"XBF " + code.encode("utf-8"))
    print(json.dumps({"ok": True, "model": model, "source": {"script": str(here / name), "name": model,
                                                             "xbf": str(xbf)},
                      "files": {str(xbf): {}}, "parameters": [], "wall": 0.1, "fresh": True}), flush=True)
    raise SystemExit(0)
if module != "cad._cli":
    sys.argv = [UPSTREAM, *args]
    runpy.run_path(UPSTREAM, run_name="__main__")
    raise SystemExit(0)
here = Path.cwd()
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as out:
    out.write(json.dumps({"module": module, "argv": rest, "cwd": os.getcwd(),
                          "found": sorted(path.relative_to(here).as_posix() for path in here.rglob("*")
                                          if path.is_file())}) + "\n")
verb, source = rest[0], rest[1]
assert rest[-1] == "--json", rest
options = {word.partition("=")[0]: word.partition("=")[2] for word in rest[2:-1] if word.startswith("--")}
flags = [word for word in rest[2:-1] if word.startswith("--")]
positional = [word for word in rest[2:-1] if not word.startswith("--")]
document = str(here / source)

def say(found, code=0, compact=False):
    print(json.dumps(found, separators=(",", ":")) if compact else json.dumps(found), flush=True)
    sys.exit(code)

def check(ok, summary, findings=(), status=None, measurements=None):
    return {"ok": ok, "path": document, "findings": list(findings), "summary": summary,
            "measurements": measurements or {}, "status": status or ("ok" if ok else "failed"), "reason": None}

def drawn(output, camera="iso"):
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_bytes(PNG)
    return {"document": document, "ok": True, "output": str(Path(output).resolve()),
            "width": int(options.get("--width") or 1600), "height": int(options.get("--height") or 1200),
            "camera": camera, "projection": "orthographic", "displayMode": options.get("--display") or "solid",
            "preview": "--preview" in flags, "parts": 1, "instances": 1, "unmeshed": {}, "pose": None,
            "exploded": None, "renderer": "software", "samples": 8, "timings": {"totalMs": 250}, "bytes": len(PNG)}

if not (here / source).is_file():
    say({"ok": False, "error": f"no such file: {source}", "reason": "not_found"}, 2)
if verb == "inspect":
    if "--interference" in flags:
        print("the interference check said this on stderr", file=sys.stderr)
        say(check(True, f"OK {Path(source).stem}: no two parts share volume (1 part at 1 pose)",
                  measurements={"parts": 1, "fits": options.get("--fit")}), compact=True)
    if "--ranges" in flags:
        say(check(True, "1 joint swept against the parts' surfaces at 1 deg or mm a step, 0.3 mm clearance, in 0.1 s: "
                        "nothing written",
                  measurements={"joints": [{"joint": "elbow", "unit": "deg", "lower": -90.0, "upper": 45.0,
                                            "range": [-90.0, 45.0], "swept": True}], "step": 1.0,
                                "clearance": 0.3}), compact=True)
    if positional:
        ref = positional[0]
        if ref == "#none":
            say({"ok": False, "error": f"{source} has nothing {ref} names", "reason": "invalid_argument"}, 2)
        say({"ref": ref.lstrip("#"), "parts": 1, "volume": 4800.0, "query": options.get("--query")})
    name = Path(source).stem
    say({"summary": {"name": name, "state": {"state": "file", "path": document},
                     "parts": {"occurrences": 1, "distinct": 1, "root": name},
                     "bounds": {"min": [-20.0, -10.0, -3.0], "max": [20.0, 10.0, 3.0], "size": [40.0, 20.0, 6.0]},
                     "volume": 4800.0, "inverted": [], "materials": [], "mass": None, "unweighed": [],
                     "untextured": [], "joints": [], "couplings": [], "states": [], "sequences": [],
                     "animations": [], "parameters": [], "files": [document]},
         "closure": {"schema": "cadgen.engine closure/4", "source": {"kind": "script", "path": name + ".py"}}})
if verb == "snapshot":
    if "--job" in options:
        job = json.loads(options["--job"])
        jobs = job if isinstance(job, list) else job.get("jobs") or [job]
        pictures = []
        for each in jobs:
            assert "input" not in each, each
            for output in each.get("outputs") or [{}]:
                assert "path" not in output, output
                label = output.get("label") or "picture"
                pictures.append(drawn(here / ".out" / f"{Path(source).stem}-{label}.png", output.get("camera", "iso")))
        say({"ok": True, "pictures": pictures, "timings": {"totalMs": 500}})
    say(drawn(positional[0], options.get("--camera") or "iso"))
if verb == "export":
    Path(positional[0]).parent.mkdir(parents=True, exist_ok=True)
    Path(positional[0]).write_bytes(STEP)
    say({"ok": True, "source": document,
         "files": [{"path": str(Path(positional[0]).resolve()), "kind": options["--as"], "bytes": len(STEP),
                    "seconds": 0.02, "written": True}]})
if verb == "dfm":
    process = options.get("--process")
    if options.get("--tools") == "nonsense":
        say({"ok": False, "error": "--tools is end mill diameters in millimetres, comma separated (3,6,10), not "
                                   "'nonsense'", "reason": "invalid_argument", "status": "usage"}, 2, True)
    if options.get("--material") == "glass":
        finding = {"severity": "error", "code": "cnc.wall_thin", "message": "a wall of 0.2 mm is under the 0.8 mm a "
                   "mill leaves standing", "location": "walls", "hint": "thicken it", "items": [], "rule": None,
                   "value": 0.2, "limit": 0.8, "unit": "mm", "op": None, "source": None, "refs": []}
        say(check(False, f"FAILED {document}: cnc 3-axis milling: 1 blocking finding(s)", [finding]), 1, True)
    if process is None:
        say({"ok": False, "error": "the part declares no process: give --process", "reason": "not_measured",
             "status": "not_checked"}, 3, True)
    say(check(True, f"OK {document}: {process} 3-axis milling: 1 part(s), 4800 mm3",
              measurements={"process": process}), compact=True)
raise SystemExit(f"no stand-in for cad {verb}")
'''


def stand_in(folder: Path) -> tuple[str, Path]:
    """A command that stands in for Python where a run starts ``cad``, made in ``folder``: the service's own stand-in
    for a build (``aws_tasks.stub_python``), and for a verb one that answers as the command does (``_VERBS``); and
    the log each start is appended to (``aws_tasks.starts``)."""
    _upstream, log = aws_tasks.stub_python(folder)
    program = folder / "verbs.py"
    program.write_text(f"PNG = {aws_tasks.PNG!r}\nSTEP = {aws_tasks.STEP!r}\nUPSTREAM = {str(folder / 'stub.py')!r}\n"
                       + _VERBS, encoding="utf-8")
    command = folder / "python-verbs"
    command.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{program}" "$@"\n', encoding="utf-8")
    command.chmod(command.stat().st_mode | stat.S_IXUSR)
    return str(command), log


class _Carry(aws_tasks.FakeCarry):
    """The functions' reads of a task's links, which this remote signs at its own store's address: asked of the
    stand-in bucket as the link it stands for."""

    def __init__(self, s3: Any, store: str) -> None:
        super().__init__(s3)
        self.store = store

    def _signed(self, url: str) -> str:
        if not url.startswith(self.store + "/"):
            return url
        parts = urlsplit(url)
        bucket, _, key = parts.path.lstrip("/").partition("/")
        return f"https://{bucket}.s3.example/{key}?{parts.query}"

    def fetch(self, url: str, path: Path) -> int:
        return super().fetch(self._signed(url), path)

    def exists(self, url: str) -> bool:
        return super().exists(self._signed(url))


class Remote:
    """The service (``service``: ``aws_tasks.TaskService``, its origin this remote's ``url``) and the store its links
    name (``store_url``), each behind a server of this computer's; and the CAD functions' side, run while a request
    waits on a task (``_meanwhile``) by the stand-in command, or by Python itself once ``real`` is set."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        #: The API's requests, in order: ``(method, path with its query, headers)``.
        self.seen: list[tuple[str, str, dict[str, str]]] = []
        #: The store's: ``(method, path, headers)``.
        self.stored: list[tuple[str, str, dict[str, str]]] = []
        #: The API's requests again, each with the body it was sent: ``(method, path, body)``.
        self.sent: list[tuple[str, str, bytes]] = []
        self._faults: list[tuple[str, str, str, Answer]] = []
        self._listed: dict[str, dict[str, Any]] = {}
        self._api = _Http(self._answer)
        self._store = _Http(self._stored)
        self.url, self.store_url = self._api.url, self._store.url
        self.service = aws_tasks.TaskService(origin=self.url)
        self.service.carry = _Carry(self.service.s3, self.store_url)
        self.service.sleeping.append(self._meanwhile)
        #: Whether the functions are kept from running (``hold``), and what each run that ended answered.
        self.held = False
        self.ran: list[dict[str, Any]] = []
        #: Whether a run starts Python itself, the command and its kernel, in place of the stand-in.
        self.real = False
        self._work: tuple[Any, str, Path] | None = None
        self._folder = tempfile.TemporaryDirectory(prefix="remote-work-")
        signed = self.service.s3.generate_presigned_url

        def presigned(operation: str, **given: Any) -> str:
            # The stand-in's link, at this computer's store: its bucket the first folder of its path.
            parts = urlsplit(signed(operation, **given))
            return f"{self.store_url}/{parts.hostname.split('.')[0]}{parts.path}?{parts.query}"

        self.service.s3.generate_presigned_url = presigned  # type: ignore[method-assign]

    def close(self) -> None:
        self._api.close()
        self._store.close()
        if self._work is not None:
            self._work[0].kill()
        self._folder.cleanup()

    # -- the CAD functions' side -----------------------------------------------------------------------------------

    def work(self) -> tuple[Any, str, Path]:
        """The scratch folder a function runs in, the command it starts as Python, and the stand-in's log."""
        if self._work is None:
            from cad_fun.work.runs import Scratch

            root = Path(self._folder.name)
            (root / "stub").mkdir()
            python, log = stand_in(root / "stub")
            source = str(Path(__file__).resolve().parents[4] / "packages" / "cad" / "src")
            self._work = (Scratch(root / "scratch", extra={"STUB_LOG": str(log), "PYTHONPATH": source}), python, log)
        return self._work

    def starts(self) -> list[dict[str, Any]]:
        """Each start of the stand-in command: ``{"module", "argv", "found"}`` (the files it found placed)."""
        return aws_tasks.starts(self.work()[2])

    def hold(self) -> None:
        """No function runs a task from now, as on a remote too busy to start one: each stays as it is."""
        self.held = True

    def release(self) -> None:
        self.held = False

    def _meanwhile(self) -> None:
        """What happens while a request waits on a task: each task a function was asked to run is run, to its end,
        unless they are held -- then a moment passes, so that a client that asks again does not spin."""
        if self.held or not self.service.invoked:
            time.sleep(0.005)
            return
        self._functions()

    def _functions(self) -> None:
        """Each task a function was asked to run, run to its end, unless they are held."""
        if self.held:
            return
        scratch, python, _log = self.work()
        while self.service.invoked:
            self.ran.append(self.service.run(scratch, sys.executable if self.real else python))

    # -- what a test sets up ---------------------------------------------------------------------------------------

    def account(self, name: str = "ada") -> tuple[str, str]:
        """An account, and a personal token of it (``CAD_TOKEN``'s)."""
        account = self.service.account(name)
        return account, self.service.token(account)

    def allow(self, user_code: str, account: str, decision: str = "allow") -> None:
        """The person of ``account`` answers the device page for ``user_code``, in a browser signed in to it."""
        answered = self.service.call("POST", "/device", cookies=[self.service.session(account)],
                                     headers={"content-type": FORM, "origin": aws_service.ORIGIN},
                                     body=urlencode({"code": user_code, "decision": decision}).encode())
        assert answered["statusCode"] == 200, answered

    def listed(self, files: list[tuple[str, bytes]], source: list[tuple[str, bytes]] = ()) -> str:
        """A document the service keeps none of, answered for as its remote would answer anyone with its link: its
        read lists ``files`` (its own first) and ``source``, each by its path, and its file route redirects to the
        store, which holds their bytes. Its link."""
        ident = str(uuid.uuid4())
        entry = lambda path, data: {"name": path, "size": len(data),  # noqa: E731
                                    "version": hashlib.sha256(data).hexdigest()}
        with self.lock:
            self._listed[ident] = {
                "read": {"id": ident, "kind": files[0][0].rsplit(".", 1)[-1], "name": files[0][0].rsplit("/", 1)[-1],
                         "version": "1", "files": [entry(*each) for each in files],
                         "source": [entry(*each) for each in source]},
                "bytes": dict([*files, *source])}
        return f"{self.url}/p/{ident}"

    def clear(self) -> None:
        """Nothing seen yet, and no fault waiting."""
        with self.lock:
            self.seen.clear()
            self.stored.clear()
            self.sent.clear()
            self._faults.clear()

    def fault(self, where: str, method: str, path: str, answer: Answer) -> None:
        """The next ``method`` request of ``where`` (``api`` or ``store``) whose path starts with ``path`` answers
        ``answer``, once, and reaches nothing."""
        with self.lock:
            self._faults.append((where, method, path, answer))

    def _fault(self, where: str, method: str, path: str) -> Answer | None:
        with self.lock:
            for at, (place, verb, start, answer) in enumerate(self._faults):
                if place == where and verb == method and path.startswith(start):
                    del self._faults[at]
                    return answer
        return None

    # -- what a test reads -----------------------------------------------------------------------------------------

    def paths(self, where: str = "api") -> list[tuple[str, str]]:
        with self.lock:
            return [(method, path.split("?")[0]) for method, path, _headers in
                    (self.seen if where == "api" else self.stored)]

    def documents(self, account: str) -> list[dict[str, Any]]:
        """The account's documents, as its home lists them."""
        token = self.service.token(account)
        return aws_service.payload(self.service.call("GET", "/api/home", token=token, query={"place": "recents"}))["rows"]

    def read(self, ident: str, token: str | None = None) -> dict[str, Any]:
        """A document's read, as ``token`` (or anyone) reads it; ``{"status": ...}`` where it is refused."""
        answered = self.service.call("GET", f"/api/documents/{ident}", token=token)
        return aws_service.payload(answered) if answered["statusCode"] == 200 else {"status": answered["statusCode"]}

    def blob(self, sha256: str) -> bytes | None:
        """The bytes the store holds of that SHA-256, in any account."""
        return next((held["Body"] for (_bucket, key), held in self.service.s3.objects.items()
                     if key.endswith(sha256)), None)

    # -- the two servers -------------------------------------------------------------------------------------------

    def _answer(self, method: str, target: str, headers: dict[str, str], body: bytes) -> Answer:
        with self.lock:
            self.seen.append((method, target, headers))
            self.sent.append((method, target.split("?")[0], body))
        found = self._fault("api", method, target)
        if found is not None:
            return found
        parts = urlsplit(target)
        ident = parts.path.removeprefix("/api/documents/").split("/")[0]
        if method == "GET" and ident in self._listed:
            if parts.path.endswith("/file"):
                name = (parse_qs(parts.query).get("name") or [""])[0]
                return 307, {"location": f"{self.store_url}/listed/{ident}/{quote(name)}"}, b""
            return 200, {"content-type": "application/json"}, json.dumps(self._listed[ident]["read"]).encode()
        sent = {**{name: value for name, value in headers.items() if name not in ("host", "cookie")},
                "x-forwarded-host": aws_service.HOST, "host": "abc.execute-api.us-east-2.amazonaws.com",
                "x-viewer-address": "203.0.113.7", "x-cad-origin-secret": aws_service.VOUCH}
        event: dict[str, Any] = {
            "version": "2.0", "rawPath": unquote(parts.path), "rawQueryString": parts.query, "headers": sent,
            "requestContext": {"http": {"method": method, "path": unquote(parts.path), "sourceIp": "198.51.100.1"}},
            "isBase64Encoded": bool(body), "body": base64.b64encode(body).decode() if body else None}
        if headers.get("cookie"):
            event["cookies"] = [each.strip() for each in headers["cookie"].split(";")]
        with self.lock:  # one request at a time, as an instance of the function answers
            if method == "GET" and parts.path.startswith("/api/tasks/"):
                # The functions run whoever waits: a read the service answers at once (an account past the waits
                # it may hold) finds what they have done by now.
                self._functions()
            answered = aws_service.answer(self.service.app, event)
        data = answered.get("body") or ""
        raw = base64.b64decode(data) if answered.get("isBase64Encoded") else data.encode("utf-8")
        return answered.get("statusCode", 200), dict(answered.get("headers") or {}), raw

    def _stored(self, method: str, target: str, headers: dict[str, str], body: bytes) -> Answer:
        with self.lock:
            self.stored.append((method, target, headers))
        found = self._fault("store", method, target)
        if found is not None:
            return found
        parts = urlsplit(target)
        bucket, _, key = parts.path.lstrip("/").partition("/")
        xml = {"content-type": "application/xml"}
        if bucket == "listed" and method == "GET":
            ident, _, name = unquote(key).partition("/")
            data = self._listed.get(ident, {}).get("bytes", {}).get(name)
            return (404, xml, _xml("NoSuchKey", "The specified key does not exist.")) if data is None else (
                200, {"content-type": "application/octet-stream"}, data)
        s3 = self.service.s3
        if method == "PUT":
            with self.lock:
                status = s3.put(f"https://{bucket}.s3.example/{key}?{parts.query}", body, headers)
            said = {403: ("AccessDenied", "Request has expired"), 400: ("BadDigest", "the body is not what was signed"),
                    412: ("PreconditionFailed", "At least one of the pre-conditions you specified did not hold")}
            return (200, {}, b"") if status == 200 else (status, xml, _xml(*said[status]))
        query = parse_qs(parts.query)
        if method != "GET" or "method" in query or float((query.get("expires-at") or ["0"])[0]) < time.time():
            return 403, xml, _xml("AccessDenied", "Request has expired")
        with self.lock:
            held = s3.objects.get((bucket, unquote(key)))
        if held is None:
            return 404, xml, _xml("NoSuchKey", "The specified key does not exist.")
        kind = (query.get("response-content-type") or [held["ContentType"]])[0]
        return 200, {"content-type": kind}, held["Body"]


def start(cleanup: Callable[..., Any]) -> Remote:
    """A remote, closed by ``cleanup`` (a test's ``addCleanup``)."""
    remote = Remote()
    cleanup(remote.close)
    return remote


__all__ = ["Remote", "refusal", "start"]
