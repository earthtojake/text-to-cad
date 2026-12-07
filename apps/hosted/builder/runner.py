"""The machine's runner: the one process of an account's machine the service speaks to (docs/design/hosted.md, "The
machine"). Standard library only: it runs `cad` (the image's one environment) and never imports it.

    python runner.py [--port 8080] [--work /work] [--python PYTHON]

Routes, one run at a time (the account's object never sends two; a second is `409 busy`):

- `GET /health`: `{"ok": true, "busy": bool}`.
- `POST /run`: a tar, `request.json` first (`{"module": "<name>", "seconds", "max_bytes", "pieces"?}`), then each
  file placed, at `in/<name>`. The working folder is emptied and the files written into it at their names; the module
  runs as `cad run <name>` runs it, in this environment (`python -P -m cad._internal.program <name>`), its models'
  reports read from the library's sink (`CAD_REPORTS`), never from its output. Answers a tar: `report.json`, then each
  file the run wrote or changed of a document's kind, at `out/<name>`, then, where the request asked for them
  (`"pieces": {"held": [<mesh id>, ...], "max_bytes"}`) and the image names the page's module (`--producer`) and what
  its library's meshes and structures are kept by (`--pieces`), what a page reads of each `.xbf` it kept, at
  `pieces/<n>` (`pieces`, below).
- `POST /verb`: the same tar, `request.json` holding `{"argv": [...], "seconds", "max_bytes"}`: `cad ARGV` (inspect,
  snapshot, dfm or export) in the working folder. Answers `report.json` (the command's exit, output and JSON), then
  every file it wrote or changed, at `out/<name>`.
- `POST /stop`: the run going now, stopped as its cap stops it.

The pieces of a build (`report.json`'s `pieces`: `{"producer", "mesher", "structurer", "documents": [{"name", "sha256",
"complete", "pieces": [{"kind", "id", "entry", "bytes", "sha256", "stored"} | {"kind", "id", "held": true}]}]}`): of
each `.xbf` the build kept, the document's structure and its parts' meshes as a page names and reads them, made where
the image serves a page (`producer`, its module's SHA-256), named by what decides their bytes (`mesher` and
`structurer`: the image's `pieces.generated.json`, which the process that makes them names alike, or none of the
document is sent),
each one gzip member at its `entry`, its own `bytes` and `sha256`, its member's length `stored`; a mesh `held` (the
request named it) is named, not sent. They are made in a fresh process (`cad._internal.pieces`, isolated: `python -I`,
its home an empty folder, made one no other process of its user may trace before it imports cad), given the held ids
and a copy of the file whose SHA-256 is the one the report gives it on its input, and saying each piece with its
member on its output, which the runner keeps in a file of its own that has no name. They take what is left of the
run's `seconds` since its request began to come, PIECE_RESERVE_SECONDS kept back for the answer and PIECE_SECONDS at
most, and a document's `complete` is false where its time ran out first; a document whose members would pass what is
left of `max_bytes` has none. A build stopped or kept whole for its size sends none, and pieces never fail a build:
anything that goes wrong making them, or writing them in the answer, drops them.

The pieces are the account's claim about its own documents, as the files the build wrote are: the script and the
process that makes them run as one user, which a script's leftover process could act as (from the process's exec to
its making itself untraceable, such a process can open its input and output through `/proc/<pid>/fd`; the runner reads
that output within the pieces' seconds alone, whoever else holds it). The service checks every
piece as it keeps and reads it, keeps it for that account alone, and a page checks what it reads.

A run is stopped `seconds` after it starts: SIGTERM to the program and every process the runs started (each carries this
runner's mark in its environment, so the engine's workers and readers go too), then SIGKILL 5 s later.

The runner is the machine's PID 1, which no signal it leaves unhandled reaches, and the platform stops the machine
with SIGTERM: at SIGTERM (or SIGINT) the runner takes no new request, stops the run going as `/stop` does and every
process any run started, answers that run's request `503 stopping` (its caller sends it again), and exits 0.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import resource
import secrets
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from typing import Any

# The kinds of file a build keeps: a document's (`.xbf`, STEP, STL, 3MF, GLB, DXF). Anything else it writes is left
# out, by name.
DOCUMENT_SUFFIXES = {".xbf": "xbf", ".step": "step", ".stp": "step", ".stl": "stl", ".3mf": "3mf", ".glb": "glb",
                     ".dxf": "dxf"}
# The verbs a read runs.
VERBS = ("inspect", "snapshot", "dfm", "export")
# How long a stopped run has between SIGTERM and SIGKILL.
KILL_GRACE_SECONDS = 5.0
# How much of a run's output its report keeps: the last characters of each.
OUTPUT_CHARACTERS = 20_000
# The longest request a run takes (its placed files, 256 MiB, and their headers).
MAX_REQUEST_BYTES = 300 * 1024 * 1024
# The most seconds a build's pieces take, after it ran (within its own seconds).
PIECE_SECONDS = 60.0
# The seconds of a build's own that its pieces leave for its answer: the process that makes them ended, the answer's
# tar written and begun to be sent, within the time its caller waits for it.
PIECE_RESERVE_SECONDS = 10.0
# The longest line the pieces' process says (a piece's id is 512 characters at most).
PIECE_LINE_BYTES = 64 * 1024
# How often a read of the pieces' process looks whether the run was stopped.
STOP_TICK_SECONDS = 0.25
# The folder the pieces' process has for its home: empty, and not its user's to write (the image's is root's).
HOME = Path("/opt/cad/home")
# How the pieces' process starts: made one no other process of its user may trace or read the memory of (Linux's
# PR_SET_DUMPABLE 0) before it imports anything of cad, then the module run as `-m` runs it.
BOOT = """\
import sys
if sys.platform.startswith("linux"):
    import ctypes
    try:
        ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)
    except (OSError, AttributeError):
        pass
import runpy
runpy.run_module("cad._internal.pieces", run_name="__main__", alter_sys=True)
"""
# Where the image keeps its page's module's manifest (`libcad/manifest.json` of the viewer the service serves).
PRODUCER = Path("/opt/cad/libcad-manifest.json")
# What names the meshes and the structures the image's library makes (`cad._engine.render.kept.pieces_json`).
PIECES = Path("/opt/cad/pieces.generated.json")
# The environment's mark on every process a run starts.
MARK = "CAD_RUNNER_RUN"
# The answer to a run the machine's stop ended: its caller sends it again.
STOPPING = json.dumps({"error": "stopping", "hint": "The machine is stopping: send the run again."}).encode()
# A PEP 723 block (the reference expression of the specification).
PEP723 = re.compile(r"(?m)^# /// (?P<type>[a-zA-Z0-9-]+)$\s(?P<content>(^#(| .*)$\s)+)^# ///$")


class Refused(Exception):
    """A request the runner does not take: `400` with its reason."""


class Stopping(Exception):
    """The machine is stopping: a request is answered `503 stopping`, and nothing more runs."""


class Hearing:
    """What the pieces' process says, fed as it comes (`feed`): each line in `said`, each member, `stored` bytes after
    its line, kept in `spool` at its `at`, until it ends, a line is longer than PIECE_LINE_BYTES or not one, or the
    members come to more than `most` (0: no most). A member cut where the process stopped is let go (`end`)."""

    def __init__(self, spool: Any, said: list[dict[str, Any]], most: int) -> None:
        self.spool = spool
        self.said = said
        self.left = most or None
        self.buffer = bytearray()
        self.line: dict[str, Any] | None = None  # the line whose member is being read
        self.need = 0
        self.at = 0
        self.done = False

    def feed(self, data: bytes) -> bool:
        """`data`, what came next; whether more is wanted."""
        self.buffer += data
        while not self.done:
            if self.line is not None:
                take = min(self.need, len(self.buffer))
                if not take:
                    return True
                self.spool.write(self.buffer[:take])
                del self.buffer[:take]
                self.need -= take
                if self.need:
                    return True
                line, self.line = self.line, None
                line["at"] = (self.at, line["stored"])
                if self.left is not None:
                    self.left -= line["stored"]
                self.heard(line)
                continue
            end = self.buffer.find(b"\n", 0, PIECE_LINE_BYTES)
            if end < 0:
                self.done = len(self.buffer) >= PIECE_LINE_BYTES
                return not self.done
            text = bytes(self.buffer[:end + 1])
            del self.buffer[:end + 1]
            try:
                line = json.loads(text)
            except ValueError:
                line = None
            if not isinstance(line, dict):
                self.done = True
                break
            if "stored" in line:
                stored = line["stored"]
                if type(stored) is not int or stored <= 0 or (self.left is not None and stored > self.left):
                    self.done = True
                    break
                self.at = self.spool.seek(0, os.SEEK_END)
                self.line, self.need = line, stored
                continue
            self.heard(line)
        return False

    def heard(self, line: dict[str, Any]) -> None:
        self.said.append(line)
        self.done = "complete" in line

    def end(self) -> None:
        """The process said no more: a member it was saying is let go."""
        if self.line is not None:
            self.spool.truncate(self.at)
            self.line = None
        self.done = True


class Runner:
    """The working folder, the run going (one at a time), and how a run is started and stopped."""

    def __init__(self, work: Path, python: str, scratch: Path, producer: str | None = None,
                 makers: dict[str, str] | None = None, home: Path | None = None) -> None:
        self.work = work
        self.python = python
        self.scratch = scratch
        # The pieces' process's home and working folder: empty, and where none is given one of the scratch folder's
        # this process cannot write (its user could make it writable again: the image gives one of root's).
        if home is None:
            home = scratch / "home"
            home.mkdir(parents=True, exist_ok=True)
            home.chmod(0o500)
        self.home = home
        # The SHA-256 of the module the page that reads a build's pieces runs; None: no pieces are made.
        self.producer = producer
        # What names the meshes and the structures this image's library makes (`{"mesher", "structurer"}`), as the image
        # says it; None: no pieces are made.
        self.makers = makers
        # The members of the run going's pieces, by their entries in its answer: each its place in `spool`, a file of
        # the scratch folder's that has no name, which only this process holds.
        self.piece_files: list[tuple[str, int, int]] = []
        self.spool: Any = None
        # Held by the run going, which `/health` calls busy. It is let go once the run is over and before its answer
        # is written, so a caller that has read its answer finds the runner idle: the next request it sends is never
        # `409 busy`. `answering` is taken before it is let go and held until the answer is out.
        self.lock = threading.Lock()
        self.answering = threading.Lock()
        self.process: subprocess.Popen[bytes] | None = None
        # Every process a run starts carries this mark, the runner's own: an engine's worker a run started serves the
        # next runs of its script too, so stopping one run stops every process any run left.
        self.mark = secrets.token_hex(16)
        self.stopped = False
        self.stopping = threading.Lock()
        # The machine stopping (SIGTERM): no run starts, and the one going is answered `503 stopping`.
        self.closing = False

    # ---- a request's files ------------------------------------------------------------------------

    def place(self, body: bytes) -> dict[str, Any]:
        """The request's `request.json`, its files written into the emptied working folder: their digests by name."""
        try:
            archive = tarfile.open(fileobj=io.BytesIO(body), mode="r:")
        except tarfile.TarError as error:
            raise Refused(f"the body is a tar: {error}") from None
        with archive:
            members = archive.getmembers()
            if not members or members[0].name != "request.json" or not members[0].isfile():
                raise Refused("a request's tar holds request.json first")
            try:
                request = json.loads(archive.extractfile(members[0]).read())  # type: ignore[union-attr]
            except ValueError:
                request = None
            if not isinstance(request, dict):
                raise Refused("request.json is an object")
            self.clear()
            placed: dict[str, str] = {}
            for member in members[1:]:
                name = member.name.removeprefix("in/")
                if not member.isfile() or member.name == name or not safe(name):
                    raise Refused(f"each file placed is a regular file at in/<a relative name>, not {member.name!r}")
                target = self.work / name
                target.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with archive.extractfile(member) as source, open(target, "wb") as out:  # type: ignore[union-attr]
                    for chunk in iter(lambda: source.read(1 << 20), b""):
                        digest.update(chunk)
                        out.write(chunk)
                placed[name] = digest.hexdigest()
        request["placed"] = placed
        return request

    def clear(self) -> None:
        """The working folder, emptied: a run sees only what its request places."""
        self.work.mkdir(parents=True, exist_ok=True)
        for entry in self.work.iterdir():
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()

    def written(self, placed: dict[str, str], documents_only: bool) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        """Every regular file under the working folder the run wrote or changed (by digest against what was placed):
        those it keeps, and those it leaves out (a build keeps a document's kinds alone)."""
        kept: list[dict[str, Any]] = []
        left: list[dict[str, str]] = []
        for folder, dirs, files in os.walk(self.work):
            dirs.sort()
            for file in sorted(files):
                path = Path(folder) / file
                name = path.relative_to(self.work).as_posix()
                info = os.lstat(path)
                if not stat.S_ISREG(info.st_mode):
                    if not stat.S_ISDIR(info.st_mode):
                        left.append({"name": name, "reason": "kind"})
                    continue
                digest = sha256_file(path)
                if placed.get(name) == digest:
                    continue
                kind = DOCUMENT_SUFFIXES.get(PurePosixPath(name).suffix.lower())
                if documents_only and kind is None:
                    left.append({"name": name, "reason": "kind"})
                    continue
                if documents_only and not safe(name):
                    left.append({"name": name, "reason": "name"})
                    continue
                kept.append({"name": name, "kind": kind, "bytes": info.st_size, "sha256": digest})
        return kept, left

    # ---- running ----------------------------------------------------------------------------------

    def execute(self, command: list[str], seconds: float) -> dict[str, Any]:
        """`command` in the working folder, stopped past `seconds`: its exit (None where it was stopped), its output's
        last characters, its time, and why it stopped where it did not end by itself."""
        self.stopped = False
        self.scratch.mkdir(parents=True, exist_ok=True)
        reports = self.scratch / "reports.jsonl"
        reports.unlink(missing_ok=True)
        env = {**os.environ, MARK: self.mark, "CAD_REPORTS": str(reports), "PYTHONDONTWRITEBYTECODE": "1",
               "CAD_TELEMETRY": "0", "CAD_UPDATE_CHECK": "0", "PYTHONUNBUFFERED": "1"}
        with tempfile.TemporaryFile(dir=self.scratch) as out, tempfile.TemporaryFile(dir=self.scratch) as err:
            started = time.monotonic()
            with self.stopping:  # a machine stopping starts nothing more
                if self.closing:
                    raise Stopping
                self.process = subprocess.Popen(command, cwd=self.work, env=env, stdin=subprocess.DEVNULL,
                                                stdout=out, stderr=err, start_new_session=True)
            why = None
            try:
                self.process.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                why = "timeout"
                self.stop()
            with self.stopping:  # a stop asked meanwhile ends with every process it stops
                pass
            if self.stopped and why is None:
                why = "cancelled"
            exit_code = self.process.returncode
            self.process = None
            elapsed = time.monotonic() - started
            said = [self.neutral(tail(stream)) for stream in (out, err)]
        found = []
        if reports.exists():
            for line in reports.read_text(encoding="utf-8").splitlines():
                try:
                    found.append(json.loads(line))
                except ValueError:
                    continue
        return {"exit": None if why else exit_code, "seconds": round(elapsed, 3), "stdout": said[0], "stderr": said[1],
                "stopped": why, "reports": found}

    def stop(self) -> bool:
        """The run going now stopped, and every process a run started (the engine's warm workers with it): SIGTERM,
        then SIGKILL after KILL_GRACE_SECONDS. Whether there was one."""
        with self.stopping:
            process = self.process
            if process is None:
                return False
            self.stopped = True
            self.end(process)
            return True

    def close(self) -> None:
        """The machine stopping: no run starts from now, and the run going, if any, is stopped with every process any
        run started (the engine's warm workers too, where none is going)."""
        with self.stopping:
            self.closing = True
            if self.process is not None:
                self.stopped = True
            self.end(self.process)

    def end(self, process: subprocess.Popen[bytes] | None) -> None:
        """`process` (the run's program, if one runs) and every marked process: SIGTERM, then SIGKILL after
        KILL_GRACE_SECONDS where any is left."""
        self.signal(process, signal.SIGTERM)
        until = time.monotonic() + KILL_GRACE_SECONDS
        while time.monotonic() < until and ((process is not None and process.poll() is None) or self.marked()):
            time.sleep(0.05)
        self.signal(process, signal.SIGKILL)
        if process is not None:
            process.wait()

    def signal(self, process: subprocess.Popen[bytes] | None, number: int) -> None:
        if process is not None:
            try:
                os.killpg(process.pid, number)
            except (ProcessLookupError, PermissionError):
                pass
        for pid in self.marked():
            try:
                os.kill(pid, number)
            except (ProcessLookupError, PermissionError):
                pass

    def marked(self) -> list[int]:
        """The processes the runs started that still run, wherever they went (an engine's worker leaves the run's
        session): each carries the runner's mark in its environment. Linux's /proc says it; elsewhere, none."""
        needle = f"{MARK}={self.mark}".encode()
        found = []
        for entry in Path("/proc").glob("[0-9]*"):
            pid = int(entry.name)
            if pid == os.getpid():
                continue
            try:
                if needle in (entry / "environ").read_bytes().split(b"\0"):
                    status = (entry / "stat").read_text(encoding="utf-8")
                    if status[status.rfind(")") + 2:][:1] != "Z":
                        found.append(pid)
            except OSError:
                continue
        return found

    def neutral(self, text: str) -> str:
        """A run's words without the working folder's place on this machine: its files by their names."""
        return text.replace(f"{self.work}{os.sep}", "")

    # ---- a build ----------------------------------------------------------------------------------

    def run(self, request: dict[str, Any], begun: float | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """A build, and its pieces where asked, within what is left of its seconds since its request began to come
        (`begun`, by `time.monotonic`; now where not given), PIECE_RESERVE_SECONDS kept back for its answer."""
        begun = time.monotonic() if begun is None else begun
        self.dropped()
        report, outputs = self.build(request)
        asked = request.get("pieces")
        seconds = seconds_of(request) - (time.monotonic() - begun) - PIECE_RESERVE_SECONDS
        if isinstance(asked, dict) and self.producer and self.makers and outputs and seconds > 0:
            try:
                self.spool = tempfile.TemporaryFile(dir=self.scratch)
                report["pieces"] = self.pieces(outputs, asked, seconds)
            except Stopping:
                raise
            except Exception:  # noqa: BLE001 -- the pieces never fail a build: anything wrong drops them
                self.dropped()
                report.pop("pieces", None)
            if self.stopped:  # stopped while its pieces were made: the build was stopped
                report["error"] = {"reason": "cancelled", "message": "the build was stopped"}
                report["outputs"] = outputs = []
                report.pop("pieces", None)
        return report, outputs

    def dropped(self) -> None:
        """The pieces of the run going, let go."""
        self.piece_files = []
        if self.spool is not None:
            self.spool.close()
            self.spool = None

    def build(self, request: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        module = request.get("module")
        placed = request["placed"]
        if not isinstance(module, str) or module not in placed or not module.endswith(".py"):
            raise Refused("request.json names the module, one of the files placed")
        asked = header_packages((self.work / module).read_text(encoding="utf-8", errors="replace"))
        if asked:
            return failed(f"{module}'s header asks for {', '.join(asked)}: this machine has no network and installs "
                          "nothing; a module uses cad and the packages its kernel brings alone"), []
        ran = self.execute([self.python, "-P", "-m", "cad._internal.program", module], seconds_of(request))
        outputs, left_out = self.written(placed, documents_only=True)
        report: dict[str, Any] = {
            "exit": ran["exit"], "seconds": ran["seconds"],
            "warm": bool(ran["reports"]) and ran["reports"][0].get("fresh") is False,
            "models": [self.model(found) for found in ran["reports"]],
            "outputs": outputs, "left_out": left_out, "stdout": ran["stdout"], "stderr": ran["stderr"],
            "error": None, "missing": [],
        }
        if ran["stopped"] == "timeout":
            report["error"] = {"reason": "timeout", "message": f"the build ran past its {seconds_of(request):g} s"}
        elif ran["stopped"]:
            report["error"] = {"reason": "cancelled", "message": "the build was stopped"}
        elif ran["exit"] != 0:
            report["error"] = {"reason": "failed", "message": f"{module} exited {ran['exit']}"}
            report["missing"] = self.missing([ran["stderr"]] + [model["error"]["message"] for model in report["models"]
                                                                if model["error"]])
        if ran["stopped"]:
            report["outputs"] = outputs = []
        total = sum(output["bytes"] for output in outputs)
        if total > int(request.get("max_bytes") or 0) > 0:
            report["error"] = {"reason": "too_large", "message": f"the build wrote {total} bytes of documents; a build "
                               f"keeps at most {request['max_bytes']}"}
            report["outputs"] = outputs = []
        return report, outputs

    def pieces(self, outputs: list[dict[str, Any]], asked: dict[str, Any], seconds: float) -> dict[str, Any]:
        """What a page reads of each `.xbf` among `outputs`, within `seconds` (PIECE_SECONDS at most), as the module
        docstring says: the report's `pieces`; the members to send at their entries go in `piece_files`."""
        held = sorted({ident for ident in asked.get("held") or [] if isinstance(ident, str)})
        most = asked.get("max_bytes")
        left = most if isinstance(most, int) and most > 0 else None
        until = time.monotonic() + min(PIECE_SECONDS, seconds)
        documents: list[dict[str, Any]] = []
        for output in outputs:
            if output["kind"] != "xbf" or self.stopped:
                continue
            seconds_left = until - time.monotonic()
            if seconds_left <= 0 or left is not None and left <= 0:
                break
            made = self.collect(output, held, left or 0, seconds_left)
            if made is None:
                continue
            lines, complete = made
            pieces: list[dict[str, Any]] = []
            stored = 0
            for line in lines:
                if line.get("held"):
                    pieces.append({"kind": line["kind"], "id": line["id"], "held": True})
                    continue
                entry = f"pieces/{len(self.piece_files)}"
                offset, size = line["at"]
                self.piece_files.append((entry, offset, size))
                pieces.append({"kind": line["kind"], "id": line["id"], "entry": entry, "bytes": line["bytes"],
                               "sha256": line["sha256"], "stored": size})
                stored += size
            if left is not None:
                left -= stored
            documents.append({"name": output["name"], "sha256": output["sha256"], "complete": complete,
                              "pieces": pieces})
        return {"producer": self.producer, **(self.makers or {}), "documents": documents}

    def collect(self, output: dict[str, Any], held: list[str], most: int,
                seconds: float) -> tuple[list[dict[str, Any]], bool] | None:
        """The pieces of `output` (a `.xbf` the build kept) made by a process of its own (`BOOT`), stopped past
        `seconds`: each said, its member's place in `spool` its `at`, and whether that was all of them; None where the
        file is not the one the report says, it was stopped as the run is, its members came to more than `most`, or it
        names its meshes or its structure otherwise than the image does. Its input is a copy of the file in a file that has no name,
        taken through no symbolic link, and its output is read as it comes, from a pipe."""
        source = tempfile.TemporaryFile(dir=self.scratch)
        with source:
            source.write(json.dumps(held).encode("utf-8") + b"\n")
            if not copied(self.work / output["name"], source, output["sha256"]):
                return None
            source.seek(0)
            env = {**os.environ, MARK: self.mark, "HOME": str(self.home), "CAD_TELEMETRY": "0",
                   "CAD_UPDATE_CHECK": "0", "CAD_READER": "0"}
            command = [self.python, "-I", "-B", "-c", BOOT, "--most", str(most), PurePosixPath(output["name"]).name]
            with self.stopping:
                if self.closing:
                    raise Stopping
                if self.stopped:
                    return None
                process = self.process = subprocess.Popen(command, cwd=self.home, env=env, stdin=source,
                                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                                          start_new_session=True)
        said: list[dict[str, Any]] = []
        self.listen(process, Hearing(self.spool, said, most), time.monotonic() + max(seconds, 0.0))
        with self.stopping:
            self.process = None
        if self.stopped or not said or said[0] != self.makers:
            return None  # stopped as the run is, or its first line names its pieces otherwise than the image does
        pieces: list[dict[str, Any]] = []
        for line in said[1:]:
            if "complete" in line:
                return None if line.get("over") else (pieces, line.get("complete") is True)
            if not isinstance(line.get("id"), str) or line.get("kind") not in ("structure", "mesh"):
                return pieces, False
            if line.get("held") is not True and not (isinstance(line.get("bytes"), int) and line["bytes"] >= 0
                                                     and isinstance(line.get("sha256"), str) and "at" in line):
                return pieces, False
            pieces.append(line)
        return pieces, False

    def listen(self, process: subprocess.Popen, hearing: "Hearing", deadline: float) -> None:
        """What `process` says, read from its pipe's own descriptor as it comes, never past `deadline`, nor past a
        stop of the run, nor waiting on the pipe beyond them: a process the script left may hold the pipe's other end,
        and the read then ends with the time, never with the pipe. The process is then waited for the time left, and
        killed (its session) where it has not ended."""
        assert process.stdout is not None
        descriptor = process.stdout.fileno()
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(descriptor, selectors.EVENT_READ)
                while not self.stopped:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        break
                    if not selector.select(min(left, STOP_TICK_SECONDS)):
                        continue
                    data = os.read(descriptor, 1 << 20)
                    if not data or not hearing.feed(data):
                        break
        except OSError:
            pass
        hearing.end()
        try:
            process.wait(timeout=max(deadline - time.monotonic(), 0.0))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            process.wait()
        process.stdout.close()  # read in this thread alone: nothing else holds its lock

    def model(self, found: dict[str, Any]) -> dict[str, Any]:
        """A model's report as a build's result says it."""
        said = self.neutral(str(found.get("said") or "")).splitlines()
        delta = found.get("delta") or {}
        now = {name: (delta.get(name) or {}).get("now") for name in ("parts", "bounds", "joints", "sequences", "warnings")}
        changed = any("was" in (delta.get(name) or {}) for name in now) or bool((delta.get("changed") or {}).get("parts"))
        loaded = (found.get("memo") or {}).get("bodies_loaded")
        closure = found.get("closure") or {}
        sources = [self.named(path) for path, *_ in closure.get("modules") or []]
        # An input's row names its path second (a file read whole), else third (a part of one, by its reader).
        sources += [self.named(row[1] if row[0] in ("file", "read") else row[2])
                    for row in closure.get("inputs") or [] if isinstance(row, list) and len(row) > 2 - (row[0] in ("file", "read"))]
        xbf = (found.get("source") or {}).get("xbf")
        # A file at an absolute path, or one that climbs out with `..`, is written outside the working folder: the
        # build never sees it. The model's line says so of its own document alone, once it is written: its .xbf (the
        # engine's `files` lists each file it declares, a file derived from the .xbf among them), or, a model with
        # none, the files it declares.
        own = [xbf] if xbf else list(found.get("files") or {})
        away = bool(found.get("ok")) and any(self.named(path) is None for path in own if path)
        return {
            "model": found.get("model"),
            "ok": bool(found.get("ok")),
            "state": "failed" if not found.get("ok") else "cached" if loaded else "built",
            "line": said[0] if said else "",
            "summary": {"parts": now["parts"] if now["parts"] is not None else found.get("parts"),
                        "bounds_mm": now["bounds"], "joints": now["joints"], "sequences": now["sequences"],
                        "warnings": now["warnings"]} if found.get("ok") else None,
            "delta": next((line.strip() for line in said[1:2] if changed), None),
            "xbf": self.named(xbf) if xbf else None,
            "files": [name for name in (self.named(path) for path in (found.get("files") or {})) if name],
            "sources": sorted({name for name in sources if name}),
            "notice": f"{found.get('model')}'s file was written outside the project and is not kept: give it a path "
                      "inside the project, or none" if away else None,
            "error": None if found.get("ok") else self.error(found),
        }

    def error(self, found: dict[str, Any]) -> dict[str, Any]:
        """A failed model's error: its message, its type, its frames, and the kernel's call that refused."""
        text = self.neutral(str(found.get("error") or "failed"))
        frames = [{"file": file, "line": int(line), "function": function}
                  for file, line, function in re.findall(r'File "([^"]+)", line (\d+), in (\S+)', text)]
        last = text.strip().splitlines()[-1] if text.strip() else ""
        kind, _, message = last.partition(": ")
        kind = kind.rsplit(".", 1)[-1]
        message = (message or last).removeprefix(f"{kind}: ")
        return {"message": message, "type": kind, "frames": frames, "kernel_call": found.get("failedAt")}

    def named(self, path: Any) -> str | None:
        """A path's name under the working folder; None for one outside it."""
        try:
            return Path(self.work, str(path)).resolve().relative_to(self.work.resolve()).as_posix()
        except (ValueError, OSError):
            return None

    def missing(self, texts: list[str]) -> list[str]:
        """The files of the working folder a failed run's words name that are not there: an account's file the
        build did not place."""
        found = set()
        for text in texts:
            for path in re.findall(r"No such file or directory: '([^']+)'", text) + re.findall(
                    r"(?:file|read) '?([\w./-]+\.\w+)'?", text):
                name = self.named(self.work / path)
                if name and safe(name) and not (self.work / name).exists():
                    found.add(name)
        return sorted(found)

    # ---- a read -----------------------------------------------------------------------------------

    def verb(self, request: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        argv = request.get("argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(word, str) for word in argv) \
                or argv[0] not in VERBS:
            raise Refused(f"request.json's argv is a command's words, after cad: one of {', '.join(VERBS)}")
        ran = self.execute([self.python, "-P", "-m", "cad._cli", *argv], seconds_of(request))
        outputs, _ = self.written(request["placed"], documents_only=False)
        try:
            answer = json.loads(ran["stdout"]) if ran["stdout"].strip() else None
        except ValueError:
            answer = None
        report: dict[str, Any] = {"exit": ran["exit"], "seconds": ran["seconds"], "stdout": ran["stdout"],
                                  "stderr": ran["stderr"], "json": answer, "outputs": outputs, "error": None}
        if ran["stopped"]:
            report["error"] = {"reason": ran["stopped"], "message": f"cad {argv[0]} ran past its "
                               f"{seconds_of(request):g} s" if ran["stopped"] == "timeout" else "the read was stopped"}
            report["outputs"] = outputs = []
        total = sum(output["bytes"] for output in outputs)
        if total > int(request.get("max_bytes") or 0) > 0:
            report["error"] = {"reason": "too_large", "message": f"cad {argv[0]} wrote {total} bytes; a read keeps at "
                               f"most {request['max_bytes']}"}
            report["outputs"] = outputs = []
        return report, outputs

    def answer(self, report: dict[str, Any], outputs: list[dict[str, Any]]) -> Any:
        """`report.json`, then each output at `out/<name>`, then each piece's member at its entry, as a tar: a file of
        the scratch folder's that has no name, read from its start, which goes once it is closed. Where it cannot be
        written (a disk the run filled), the tar without the pieces, in memory, as bytes."""
        try:
            return self.tar(tempfile.TemporaryFile(dir=self.scratch), report, outputs)
        except OSError:
            report.pop("pieces", None)
            return self.tar(io.BytesIO(), report, outputs).getvalue()
        finally:
            self.dropped()

    def tar(self, answer: Any, report: dict[str, Any], outputs: list[dict[str, Any]]) -> Any:
        try:
            with tarfile.open(fileobj=answer, mode="w", format=tarfile.PAX_FORMAT) as archive:
                data = json.dumps(report).encode()
                info = tarfile.TarInfo("report.json")
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
                for output in outputs:
                    info = tarfile.TarInfo(f"out/{output['name']}")
                    path = self.work / output["name"]
                    info.size = path.stat().st_size
                    with open(path, "rb") as file:
                        archive.addfile(info, file)
                for name, offset, size in self.piece_files if "pieces" in report else []:
                    info = tarfile.TarInfo(name)
                    info.size = size
                    self.spool.seek(offset)
                    archive.addfile(info, self.spool)
        except BaseException:
            answer.close()
            raise
        answer.seek(0)
        return answer


def copied(path: Path, into: Any, sha256: str) -> bool:
    """The bytes of the regular file at `path`, read through no symbolic link at its name, written to `into`: whether
    their SHA-256 is `sha256`."""
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return False
    digest = hashlib.sha256()
    with open(descriptor, "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            return False
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
            into.write(chunk)
    return digest.hexdigest() == sha256


def undumpable() -> None:
    """This process made one no other process of its user may trace, or read the memory or open the files of
    (Linux's PR_SET_DUMPABLE 0): a run's leftover process cannot reach the answer it writes, or the pieces it keeps."""
    if not sys.platform.startswith("linux"):
        return
    import ctypes

    try:
        ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)
    except (OSError, AttributeError):
        pass


def failed(message: str) -> dict[str, Any]:
    """A build refused before it ran."""
    return {"exit": None, "seconds": 0, "warm": False, "models": [], "outputs": [], "left_out": [], "stdout": "",
            "stderr": "", "error": {"reason": "failed", "message": message}, "missing": []}


def header_packages(code: str) -> list[str]:
    """The packages a module's PEP 723 header asks for, but cad itself."""
    for block in PEP723.finditer(code):
        if block.group("type") != "script":
            continue
        content = "".join(line[2:] if line.startswith("# ") else line[1:]
                          for line in block.group("content").splitlines(keepends=True))
        try:
            dependencies = tomllib.loads(content).get("dependencies") or []
        except tomllib.TOMLDecodeError:
            return ["a header that is not TOML"]
        asked = []
        for requirement in dependencies:
            name = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", str(requirement))
            if not name or re.sub(r"[-_.]+", "-", name.group(1)).lower() != "cad":
                asked.append(str(requirement))
        return asked
    return []


def safe(name: str) -> bool:
    """A relative `/`-separated name with no empty, `.` or `..` segment, none hidden."""
    parts = name.split("/")
    return bool(name) and not name.startswith("/") and "\\" not in name and "\0" not in name \
        and all(part and not part.startswith(".") for part in parts)


def producer_of(manifest: Path) -> str | None:
    """The SHA-256 of the module a page's view core is, as its manifest (`libcad/manifest.json`) names it; None for
    no manifest, or one that names none."""
    try:
        named = json.loads(manifest.read_text(encoding="utf-8"))["module"]["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return named if isinstance(named, str) and re.fullmatch(r"[0-9a-f]{64}", named) else None


def makers_of(path: Path) -> dict[str, str] | None:
    """What `pieces.generated.json` names the image's library's meshes and structures by (`{"mesher", "structurer"}`);
    None for no file, or one that does not name both."""
    try:
        named = json.loads(path.read_text(encoding="utf-8"))
        makers = {"mesher": named["mesher"], "structurer": named["structurer"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return makers if all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{20}", value)
                         for value in makers.values()) else None


def seconds_of(request: dict[str, Any]) -> float:
    seconds = request.get("seconds")
    return float(seconds) if isinstance(seconds, (int, float)) and seconds > 0 else 300.0


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tail(stream: Any) -> str:
    """The last OUTPUT_CHARACTERS of an output kept in a file."""
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(max(0, size - OUTPUT_CHARACTERS * 4))
    return stream.read().decode("utf-8", errors="replace")[-OUTPUT_CHARACTERS:]


def handler(runner: Runner) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 -- the base class's name
            pass

        def send(self, status: int, body: Any, kind: str = "application/json") -> None:
            """An answer: `body` bytes, or a file read from where it is and closed once sent."""
            self.send_response(status)
            self.send_header("Content-Type", kind)
            if isinstance(body, bytes):
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            with body:
                self.send_header("Content-Length", str(os.fstat(body.fileno()).st_size - body.tell()))
                self.end_headers()
                shutil.copyfileobj(body, self.wfile, 1 << 20)

        def refuse(self, status: int, error: str, hint: str) -> None:
            self.send(status, json.dumps({"error": error, "hint": hint}).encode())

        def ran(self, body: bytes, begun: float) -> tuple[int, Any, str]:
            """The answer to a run or a read, worked out while it holds the runner: its status, body and kind.
            `begun`: when its request began to come."""
            try:
                request = runner.place(body)
                report, outputs = runner.run(request, begun) if self.path == "/run" else runner.verb(request)
                if runner.closing:  # stopped by the machine's stop, not by its caller: no report of it
                    raise Stopping
                return 200, runner.answer(report, outputs), "application/x-tar"
            except Refused as refusal:
                return 400, json.dumps({"error": "bad_request", "hint": str(refusal)}).encode(), "application/json"
            except Stopping:
                return 503, STOPPING, "application/json"

        def do_GET(self) -> None:  # noqa: N802 -- http.server's name
            if self.path == "/health":
                self.send(200, json.dumps({"ok": True, "busy": runner.lock.locked()}).encode())
            else:
                self.refuse(404, "not_found", f"Nothing is at {self.path}.")

        def stopping(self) -> None:
            self.send(503, STOPPING)

        def do_POST(self) -> None:  # noqa: N802 -- http.server's name
            begun = time.monotonic()
            if self.path == "/stop":
                self.send(200, json.dumps({"stopped": runner.stop()}).encode())
                return
            if self.path not in ("/run", "/verb"):
                self.refuse(404, "not_found", f"Nothing is at {self.path}.")
                return
            length = self.headers.get("Content-Length")
            if length is None or not length.isdigit() or int(length) > MAX_REQUEST_BYTES:
                self.refuse(411, "length_required", f"Send the tar with Content-Length, {MAX_REQUEST_BYTES} at most.")
                return
            body = self.rfile.read(int(length))
            if runner.closing:
                self.stopping()
                return
            if not runner.lock.acquire(blocking=False):
                self.refuse(409, "busy", "A run is going: one at a time.")
                return
            with runner.answering:
                try:
                    answer = self.ran(body, begun)
                finally:
                    runner.lock.release()  # the run is over: its caller, once answered, finds the runner idle
                self.send(*answer)

    return Handler


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="The machine's runner: builds and reads, one at a time.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080, help="0 for any free port, said on the first line")
    parser.add_argument("--work", type=Path, default=Path("/work"), help="the working folder a run sees")
    parser.add_argument("--scratch", type=Path, default=None, help="the runner's own files (default: a temporary folder)")
    parser.add_argument("--python", default=sys.executable, help="the Python cad is installed in")
    parser.add_argument("--max-processes", type=int, default=0, help="RLIMIT_NPROC for the runs (0: unchanged)")
    parser.add_argument("--max-file-bytes", type=int, default=0, help="RLIMIT_FSIZE for the runs (0: unchanged)")
    parser.add_argument("--pieces", type=Path, default=PIECES,
                        help="what names the meshes and the structures the image's library makes "
                             "(pieces.generated.json); none there: a build makes none of the artifacts the viewer "
                             "needs to draw the document")
    parser.add_argument("--home", type=Path, default=HOME,
                        help="the home of the process that makes the artifacts the viewer needs to draw the document: "
                             "an empty folder it cannot write (none there: one of the scratch folder's)")
    parser.add_argument("--producer", type=Path, default=PRODUCER,
                        help="the page's module's manifest (libcad/manifest.json), whose SHA-256 the artifacts the "
                             "viewer needs to draw the document are made for; none there: a build makes none")
    args = parser.parse_args(argv)
    undumpable()
    for limit, value in ((resource.RLIMIT_NPROC, args.max_processes), (resource.RLIMIT_FSIZE, args.max_file_bytes)):
        if value > 0:
            resource.setrlimit(limit, (value, value))
    scratch = args.scratch or Path(tempfile.mkdtemp(prefix="cad-runner-"))
    runner = Runner(args.work.resolve(), args.python, scratch, producer_of(args.producer), makers_of(args.pieces),
                    args.home if args.home.is_dir() else None)
    server = ThreadingHTTPServer((args.host, args.port), handler(runner))

    def close() -> None:
        runner.close()
        # The run's request answered (`503 stopping`) before the port closes, within the answer's own time.
        for held in (runner.lock, runner.answering):
            if held.acquire(timeout=KILL_GRACE_SECONDS):
                held.release()
        server.shutdown()

    asked = threading.Event()

    def stop_serving(number: int, frame: Any) -> None:
        # The machine's stop, once. The server's loop runs on this thread, so it is shut down from another.
        if not asked.is_set():
            asked.set()
            threading.Thread(target=close, daemon=True).start()

    signal.signal(signal.SIGTERM, stop_serving)
    signal.signal(signal.SIGINT, stop_serving)
    print(f"listening on {server.server_address[1]}", flush=True)
    server.serve_forever()
    server.server_close()


if __name__ == "__main__":
    main()
