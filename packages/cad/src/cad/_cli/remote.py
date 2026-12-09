"""CAD work a command runs on the remote: ``cad build --remote FILE.py``, and ``cad inspect``, ``cad snapshot``,
``cad export`` and ``cad dfm`` given a document's link.

**The rule.** A path is on this computer; a document's link (``https://cad.fun/p/<id>``, or the remote this computer
uses: ``sharing.document_link``) is on the remote. So a verb given a link runs there, on the document as the remote
holds it now, and nothing of this computer's is read in its place; a build asked for there (``--remote``) sends the
module's text and builds it there. Each is a task of the signed-in account (``cad._share.tasks``): started, waited
for, and canceled by an interrupt, which says so. ``cad fea``, ``cad push`` and the tools that open a file of this
computer's take no such link, and say what does (``here``).

**A verb on a link** (``verb``) takes the command's own options, read by the command's own parser, and sends each as
the argument of its name (the option's long name, as the tools' one catalogue names it: what the remote checks
them against). An option that names a file of this computer's is read here and its JSON sent (``--job``,
``--annotation``, ``--measurements``, a ``--display`` file); one that only a computer's own run can take is refused
by name (``--printer``, a robot description's ``--packages`` and ``--urdf``). What the command writes is written
here, where the same command on a file would write it: a snapshot's ``OUT.png`` (or the folder it names), a job's
pictures at their paths or in ``--out``, an export's ``DST``, its format the one ``DST``'s suffix or ``--as`` says.
Each is the task's file, read from the short link the remote answers for it with no credential of the account's
(``tasks.fetch``). A destination is a path of this computer's: the account takes a file by ``cad push``.

The answer is the command's own: the remote ran ``cad <verb> --json`` and answers its JSON, which is printed as the
command prints it (``--json``), with each file's path the one it has here, or said in the command's own words
(``said``); its exit status is the command's there, a check's verdict included.

**A build** (``build``) sends one module: the text of ``FILE.py``, under its name in the account (``--name``, else
its path under its project, as ``cad push`` names a file), and the model to build. It prints what ``cad build``
prints -- what the module printed itself, on the stream it printed it on, then the run line and what is under it
(``--json``: the report, the one object on the standard output, what the module printed said on stderr) -- then the
document the build committed and its link. A build that fails is said as a build here says it
(``_build_failed``): the module's own prints, Python's words and the line that names what failed, and under
``--json`` the build's own failure document. The remote builds in its own environment: it takes none of the options
that make one here, and a module that imports another file of its own folder is refused before anything is sent,
since no other file goes with it (``beside``); a package the remote does not hold is its refusal, said with what it
holds.

**The document a build keeps** is the script's own: named as the script, or as the model the command names
(``::MODEL``), beside it. The remote keeps no other on the word of the script's code, which may be anyone's (a
clone's): a model whose file is named otherwise (``out="plate.xbf"``, or a function not named as its script) is
kept only where the command names it, ``--out NAME``, the document's name in the account. The command never reads
that name off the script's text, which would be the code naming it again; the remote's refusal names it, and the
command line that keeps it (``_unkept``).

A refusal before any task (no sign-in, a scope the credential lacks, the account's limit of running tasks, a
document being built, a remote with no CAD functions) and a task's failure are the command's failure, by its
contract (``cad._cli.errors``); under ``--json`` the document carries what the remote said beside it (``task``,
``remote``, ``running``, ``missing``, ``packages``, ``models``, ``detail``).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any

from cad._cli.errors import REASONS, Failure

__all__ = ["Remote", "build", "here", "job_link", "names", "verb", "write"]

#: The verbs a link is run by on the remote: the ones its catalogue offers hosted.
VERBS = ("inspect", "snapshot", "export", "dfm")
# The options of a verb that this computer's side of a remote run takes, and never the remote: where it writes.
_HERE = {"snapshot": ("--out",), "export": ("--as",)}
# The options the remote takes none of, since only a computer's own run does, and why. With ``_HERE``, these are the
# ones the tools' catalogue offers locally alone; every other option is the remote's argument of its name.
# A GSL model's own options are none of the remote's: the account keeps no GSL model (``sharing.KINDS``).
_GSL = {"--define": "a GSL model's values, and a GSL model stays on this computer",
        "--depth": "a GSL model's mesh, and a GSL model stays on this computer"}
_LOCAL = {"inspect": {"--packages": "folders of this computer's", "--urdf": "a file of this computer's",
                      "--strict": "a robot description's and a drawing's own check",
                      "--mesh": "a GSL model's STL of this computer's", **_GSL},
          "snapshot": dict(_GSL),
          "export": {"--strict": "a GSL model's own check, and a GSL model stays on this computer",
                     "--verbose": "a GSL model's own check, and a GSL model stays on this computer", **_GSL},
          "dfm": {"--printer": "a printer's settings file of this computer's"}}
# The options of a snapshot whose value is JSON or a file of it, read here: a path is this computer's.
_JSON_FILES = ("job", "annotation", "measurements")
# A build's request's field for the document it makes, as the remote's words name it: the command's ``--out``.
_OUT_FIELD = '"out"'
_OUT_NAMED = re.compile(r'"out": "([^"]+)"')
#: The formats an export writes on the remote, by the suffix of the file that takes it.
FORMATS = {".step": "step", ".stp": "step", ".glb": "glb", ".stl": "stl", ".3mf": "3mf", ".dxf": "dxf", ".xbf": "xbf"}


class Remote(Failure):
    """A failure of work on the remote: a ``Failure`` with what the remote said beside its words (``more``), which
    its ``--json`` document carries (``write``), and the exit status where the command's own run there set one
    (``exit``)."""

    def __init__(self, words: str, reason: str = "failed", *, next: tuple[str, ...] = (),  # noqa: A002
                 exit: int | None = None, **more: Any) -> None:  # noqa: A002 - the status, as a shell names it
        super().__init__(words, reason if reason in REASONS else "failed", next=next)
        self.more = {key: value for key, value in more.items() if value is not None}
        self.exit = exit

    @property
    def status(self) -> int:
        return self.exit if isinstance(self.exit, int) and self.exit > 0 else super().status


def write(failure: Failure, *, prog: str, as_json: bool) -> int:
    """``failure`` said once by the contract (``errors.write``), a ``Remote``'s ``--json`` document with what the
    remote said beside it."""
    from cad._cli import errors

    if as_json and isinstance(failure, Remote) and failure.more:
        print(json.dumps({**errors.document(failure), **failure.more}, separators=(",", ":"), ensure_ascii=False),
              flush=True)
        return failure.status
    errors.write(failure, prog=prog, as_json=as_json)
    return failure.status


# --- what names the remote -----------------------------------------------------------------------------------------


def names(text: object) -> bool:
    """Whether ``text`` is a document's link, with or without a ``#<selector>`` after it: what runs on the
    remote."""
    from cad._share import sharing

    return isinstance(text, str) and "://" in text and sharing.document_link(text) is not None


def here(text: str, command: str, takes: str) -> Failure:
    """The refusal of a document's link by a command that works on a file of this computer's (``command``, which
    ``takes`` what): a link is on the remote, and ``cad clone`` writes its files here."""
    from cad._account import client
    from cad._share import sharing

    link = sharing.document_link(text)[0]
    clone = f"cad clone {link.view}"
    return Failure(f"{link.view} is a document on {client.host(link.origin)}, not a file of this computer's: "
                   f"{command} takes {takes}. `{clone}` writes its files here", "wrong_type", next=(clone,))


def job_link(job: Any) -> str | None:
    """The one document's link a job's inputs name (a packet's, a job's, each of a list's), where they name one:
    what a ``cad snapshot --job`` given no SRC draws on the remote. None where none is a link. A job that names a
    link and anything else is refused: a run is on this computer or on the remote, of one document there."""
    from cad._share import sharing

    rows = job if isinstance(job, list) else [job, *(job.get("jobs") or [] if isinstance(job, dict) else [])]
    inputs = [row["input"] for row in rows if isinstance(row, dict) and isinstance(row.get("input"), str)]
    links = {sharing.document_link(text)[0].view for text in inputs if names(text)}
    if not links:
        return None
    if len(links) > 1 or len([text for text in inputs if names(text)]) != len(inputs):
        raise Failure("--job names a document's link among its inputs, and another input beside it: a job drawn on "
                      "the remote draws one document, its link each input's (or the command's SRC)",
                      "invalid_argument")
    return next(iter(links))


# --- the remote's words, as a command's failure -------------------------------------------------------------------


def _refusal(refusal: Any, origin: str, doing: str, link: str | None = None) -> Remote:
    """The remote's refusal of a task's request (``tasks.Refused``), as the command says it."""
    from cad._account import client

    host = client.host(origin)
    status, found = refusal.status, getattr(refusal, "found", {})
    more = {"remote": origin, "status": status}
    if status == 404:
        return Remote(f"{link or 'it'} names no document {host} lets this account read: `cad list --remote` lists "
                      "the account's own, and a document of another account's is read once it is shared",
                      "not_found", **more)
    if status == 400:  # the remote's words for a request's field, as the command names its option
        return Remote(f"{host} refused {doing}: {refusal.error.replace(_OUT_FIELD, '--out')}", "invalid_argument",
                      **more)
    if status == 403 and "scope" in refusal.error:
        return Remote(f"{host} refused {doing}: {refusal.error}. `cad login` signs in again with it; a token "
                      "(CAD_TOKEN) is made with it", "signin_required", next=("cad login",), **more)
    if status == 429:
        again = f" in {_about(refusal.after)}" if refusal.after else ""
        if isinstance(found.get("seconds"), (int, float)) and "running" not in found:
            # The account's seconds of this hour are spent: said with when the hour ends, never waited out.
            here_ = (f"read it on this computer (`cad clone {link}` writes its files here)" if link
                     else "build on this computer")
            return Remote(f"{host} did not start {doing}: {refusal.error}. Run it again when the hour ends"
                          f"{',' + again if again else ''}, or {here_}, where there is no such limit",
                          retry_after=refusal.after, seconds=found.get("seconds"), **more)
        if "running" not in found:  # asked too often, whatever runs: the remote's limit of requests a minute
            return Remote(f"{host} did not start {doing}: {refusal.error}. Run it again{again}",
                          retry_after=refusal.after, **more)
        running = [each for each in found.get("running") or () if isinstance(each, str)]
        return Remote(f"{host} did not start {doing}: {refusal.error}. Run it again{again}, once one has ended",
                      running=running, retry_after=refusal.after, **more)
    if status == 409:
        return Remote(f"{host} did not start {doing}: {refusal.error}. Run it again once that build has ended",
                      task=found.get("task") if isinstance(found.get("task"), str) else None, **more)
    if status == 501:
        return Remote(f"{host} runs no CAD work ({refusal.error}): build and read on this computer"
                      + (f" (`cad clone {link}` writes the document's files here)" if link else ""), **more)
    if status == 503:
        return Remote(f"{host} could not start {doing} now: {refusal.error}. Run it again in a moment",
                      retry_after=refusal.after, **more)
    return Remote(f"{host} refused {doing} ({status}): {refusal.error}"
                  + (f"; {refusal.hint}" if refusal.hint else ""), **more)


def _about(seconds: float) -> str:
    """How long to wait, as a person reads it: seconds, or minutes where it is long."""
    if seconds >= 120:
        return f"about {round(seconds / 60)} minutes"
    return f"about {seconds:.0f} seconds"


def _asked(origin: str, body: dict[str, Any], doing: str, prog: str, link: str | None = None,
           running: str = "running") -> dict[str, Any]:
    """The task ``body`` asks of the remote at ``origin`` (``doing``: what it is, as a failure names it), run to its
    end (``tasks.Tasks.run``): the task as it ended. That it runs there is said once on stderr (``running``), with
    its id and what an interrupt does. ``Remote`` for the remote's refusal, for no answer of it, and for an
    interrupt, which cancels the task and says what became of it."""
    from cad._account import client
    from cad._cli.push import _unreached, signed_in
    from cad._share import sharing, tasks

    host = client.host(origin)
    signed_in(origin)
    told: list[str] = []

    def waiting(task: dict[str, Any]) -> None:
        if not told:
            told.append(task["id"])
            print(f"{prog}: {running} on {host} (task {task['id']}); Ctrl-C cancels it", file=sys.stderr, flush=True)

    try:
        return tasks.Tasks(origin).run(body, waiting)
    except tasks.Refused as refusal:
        raise _refusal(refusal, origin, doing, link) from None
    except (sharing.Unreachable, client.Unreachable) as error:
        raise Remote(_unreached(origin, error), remote=origin) from None
    except tasks.Canceled as stopped:
        task = stopped.task
        ident, state = task.get("id"), task.get("state")
        if stopped.ended and state == "done":
            # It had ended before the cancel reached it: what it made is there, and is said as ever.
            print(f"{prog}: {doing} had ended on {host} before the cancel reached it (task {ident})",
                  file=sys.stderr, flush=True)
            return task
        if stopped.unasked is not None:
            words = (f"canceled here, but {host} could not be told to stop {doing} ({stopped.unasked}): task "
                     f"{ident} runs to its end there")
        elif stopped.ended:
            words = f"canceled: {doing} had ended on {host} already ({state}; task {ident})"
        elif state == "canceled":
            words = f"canceled: {doing} on {host} was stopped before it began (task {ident})"
        else:
            words = (f"canceled: {host} was asked to stop {doing} (task {ident}): what it started is killed, and it "
                     "commits nothing")
        raise Remote(words, "canceled", task=ident, state=state, remote=origin) from None


def _failed(task: dict[str, Any], origin: str, doing: str) -> Remote:
    """A task that ended and did not do its work, where the remote's own words say it all: one that ran past its
    time, that no function took, that was lost or canceled from another place."""
    from cad._account import client

    error = task.get("error") if isinstance(task.get("error"), dict) else {}
    reason = error.get("reason") if isinstance(error.get("reason"), str) else "failed"
    message = str(error.get("message") or f"it ended as {task.get('state')}")
    if reason == "timeout" and "hour" in str(error.get("hint") or ""):  # it had what the hour had left
        message += ". Run it again when the hour ends, or on this computer, where there is no such limit"
    return Remote(f"{doing} on {client.host(origin)} did not end well: {message}",
                  "failed" if reason == "canceled" else reason, task=task.get("id"), remote=origin, detail=error)


# --- a build --------------------------------------------------------------------------------------------------------


def beside(code: str, script: str) -> list[tuple[str, str]]:
    """The files of the script's own folder its module imports, each ``(the name imported, the file or the folder
    it is there)``: what a build on the remote would lack. Read from the module's text, every import but one a
    ``try`` guards; none for a text Python does not parse (the remote's own Python says that)."""
    import ast

    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    folder, own = Path(script).resolve().parent, Path(script).stem
    found: dict[str, str] = {}

    def walk(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Try):
                for part in (*child.handlers, *child.orelse, *child.finalbody):
                    walk(part)
                continue
            asked: list[str] = []
            if isinstance(child, ast.Import):
                asked = [alias.name.partition(".")[0] for alias in child.names]
            elif isinstance(child, ast.ImportFrom) and child.level == 0 and child.module:
                asked = [child.module.partition(".")[0]]
            for name in asked:
                if name == own or name in found:
                    continue
                for candidate in (folder / f"{name}.py", folder / name):
                    if candidate.is_file() or (candidate.is_dir() and any(candidate.glob("*.py"))):
                        found[name] = candidate.name + ("/" if candidate.is_dir() else "")
                        break
            walk(child)

    walk(tree)
    return sorted(found.items())


def _packages(listed: Any) -> str:
    """The packages the remote holds, by name, as a refusal lists them."""
    names_ = [str(each).split(" ")[0] for each in listed or () if isinstance(each, str)]
    return ", ".join(names_)


def _module_name(script: str, given: str | None) -> str:
    """The module's name in the account: ``--name``, else the script's path under its project after the project
    folder's own name, as ``cad push`` names a file there."""
    if given is not None:
        if not given.endswith(".py"):
            raise Failure(f"--name {given}: a build's module is named as a .py file in the account (parts/arm.py); "
                          "its document is the file its model declares, beside it", "invalid_argument")
        return given
    from cad._cli.push import _named
    from cad._engine.ids import canonical
    from cad._share import sharing

    return _named(canonical(script), "py", sharing.project_roots())


def _document_name(given: str | None) -> str | None:
    """``--out``: the document the build makes, by its name in the account."""
    if given is None:
        return None
    parts = given.split("/")
    if (given.endswith(".py") or "." not in parts[-1].strip(".") or given.startswith("/") or "\\" in given
            or any(part in ("", ".", "..") for part in parts)):
        raise Failure(f"--out {given}: the document the build makes, by its name in the account (parts/plate.xbf): "
                      "the file its model declares, under the folders the account keeps it in", "invalid_argument")
    return given


def _apart(text: str) -> tuple[str, list[dict[str, Any]]]:
    """What a run of ``cad build --json`` wrote on its standard output, apart: what the module printed itself, and
    each JSON object the command printed (its report, or its failure). A text cut at its front (``...``) starts
    with the end of a line, which is neither."""
    lines = text.splitlines()
    if text.startswith("...") and len(lines) > 1:
        lines = lines[1:]
    printed: list[str] = []
    objects: list[dict[str, Any]] = []
    for line in lines:
        found: Any = None
        if line.startswith("{"):
            try:
                found = json.loads(line)
            except ValueError:
                found = None
        if isinstance(found, dict) and "ok" in found:
            objects.append(found)
        else:
            printed.append(line)
    return "\n".join(printed).strip("\n"), objects


def _shown(printed: Any, told: Any, as_json: bool) -> None:
    """What a build's run wrote, on the streams it wrote it on: what the module printed (stdout), as a build here
    shows it before the build's own lines, and what the run said beside it (stderr). Under ``--json`` the command's
    standard output is its one JSON object, so what the module printed is said on stderr too."""
    if str(told or "").strip():
        print(str(told).rstrip(), file=sys.stderr, flush=True)
    if str(printed or "").strip():
        print(str(printed).rstrip("\n"), file=sys.stderr if as_json else sys.stdout, flush=True)


def build(args: argparse.Namespace, prog: str) -> int:
    """``cad build --remote FILE.py[::MODEL] [--name NAME] [--out NAME] [--json]`` (the module)."""
    try:
        return _build(args, prog)
    except Failure as failure:
        return write(failure, prog=prog, as_json=args.json)
    except KeyboardInterrupt:
        return write(Failure("canceled", "canceled"), prog=prog, as_json=args.json)


def _build(args: argparse.Namespace, prog: str) -> int:
    from cad._account import client
    from cad._cli.build import _uv_words, address
    from cad._engine import said
    from cad._share import tasks
    from cad._state.services import remote_url

    origin = remote_url()
    host = client.host(origin)
    made = [word for word in _uv_words(args) if word.startswith("-")]
    if made:
        raise Failure(f"--remote builds in {host}'s own environment, with the packages it holds and no other: "
                      f"{', '.join(dict.fromkeys(made))} make{'s' if len(set(made)) == 1 else ''} one on this "
                      "computer. Leave "
                      f"{'it' if len(set(made)) == 1 else 'them'} out, or build here, without --remote", "usage")
    try:
        script, model = address(args.target)
    except ValueError as error:
        raise Failure(str(error), "usage") from None
    if names(script):
        raise Failure(f"{script} is a document on {host}, which is built already: --remote builds a script of this "
                      "computer's there (FILE.py::MODEL)", "wrong_type")
    if not os.path.isfile(script):
        raise Failure(f"no such file: {script}", "not_found")
    if not script.endswith(".py"):
        raise Failure(f"{script} is no Python script: cad build builds a model of a .py file (FILE.py::MODEL)",
                      "wrong_type")
    try:
        code = Path(script).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise Failure(f"{script} is not UTF-8 text, which a module sent to {host} is", "invalid_argument") from None
    except OSError as error:
        raise Failure(f"{script} cannot be read: {error.strerror or error}") from None
    local = f"cad build {args.target}"
    lacking = beside(code, script)
    if lacking:
        listed = ", ".join(f"{name} ({where})" for name, where in lacking)
        raise Remote(f"{script} imports {listed}, of its own folder: a build on {host} takes one module, and no "
                     f"other file goes with it. Build it on this computer (`{local}`) and push the file it writes "
                     "(`cad push`)", "invalid_argument", next=(local,), missing=[name for name, _where in lacking])
    named = _module_name(script, args.name)
    out = _document_name(args.out)
    doing = f"the build of {named}"
    body = {"kind": "build", "name": named, "code": code, **({"model": model} if model is not None else {}),
            **({"out": out} if out is not None else {})}
    task = _asked(origin, body, doing, prog, running=f"building {named}")
    more = {"task": task.get("id"), "remote": origin}
    if task.get("state") != "done":
        return _build_failed(task, origin, named, script, args, host, prog)
    result = tasks.result(task)
    from cad._engine.ids import is_id
    from cad._share import sharing

    report, document = result.get("report"), result.get("document")
    if not isinstance(report, dict) or not isinstance(document, dict) or not is_id(document.get("id")):
        raise Remote(f"{host} built {named} and answered no report of it", **more)
    document = {**document, "link": sharing.Link(origin, document["id"]).view}  # as this computer names the remote
    _shown(result.get("stdout"), result.get("stderr"), args.json)
    left = [each for each in result.get("left_out") or () if isinstance(each, dict)]
    if args.json:
        print(json.dumps({**report, **more, "document": document, "left_out": left,
                          "warm": bool(result.get("warm"))}, ensure_ascii=False), flush=True)
        return 0
    print(said.describe(report, float(report.get("wall") or 0.0), report.get("fresh")))
    where = document.get("location") or document.get("name")
    print(f"Built on {host} as {where} ({'a new document' if document.get('new') else 'its next version'}).")
    for each in left:
        print(f"  left out: {each.get('name')} ({said.size(each.get('bytes'))}): a build commits its model's "
              "document alone")
    print(f"Link: {document.get('link')}", flush=True)
    return 0


def _unkept(error: dict[str, Any]) -> str | None:
    """The document a build made that the remote did not keep, since it is not the script's own and the command
    named none (the module): its name in the account, as the remote's refusal names it."""
    if error.get("reason") != "failed" or "exit" in error or not isinstance(error.get("hint"), str):
        return None
    found = _OUT_NAMED.search(error["hint"])
    return found.group(1) if found else None


def _build_failed(task: dict[str, Any], origin: str, named: str, script: str, args: argparse.Namespace,
                  host: str, prog: str) -> int:
    """A build that ended and built nothing, said as a build here says it, and the command's exit status: what the
    module printed (stdout), what its run said and Python's own words (stderr), then the line that names what
    failed -- the build's own where the model failed (``said.describe``), else the command's; under ``--json`` the
    build's own failure document, where it answered one, with the task beside it."""
    from cad._engine import said

    error = task.get("error") if isinstance(task.get("error"), dict) else {}
    reason = error.get("reason") if isinstance(error.get("reason"), str) else "failed"
    more = {"task": task.get("id"), "remote": origin, "detail": error}
    local = f"cad build {args.target}"

    def failed(failure: Failure) -> int:
        return write(failure, prog=prog, as_json=args.json)

    built = _unkept(error)
    if built is not None:
        folder, _, module = named.rpartition("/")
        suffix = os.path.splitext(built)[1]
        own = f"{folder + '/' if folder else ''}{module.removesuffix('.py')}{suffix}"
        again = " ".join(shlex.quote(word) for word in (
            "cad", "build", "--remote", args.target, *(("--name", args.name) if args.name else ()), "--out", built))
        return failed(Remote(
            f"{named} built {built} on {host}, and it was not kept: a build there keeps the document named as its "
            f"script ({own}) or as the model the command names (FILE.py::MODEL), and another only where the "
            f"command names it. If {built} is the document to make, run it again with --out: `{again}`",
            "failed", next=(again,), out=built, **more))
    ran = isinstance(error.get("exit"), int)  # the module ran there, and ended by itself
    printed, objects = _apart(str(error.get("stdout") or ""))
    first = next((each for each in objects if each.get("ok") is False), None)
    missing = [name for name in error.get("missing") or () if isinstance(name, str)]
    if missing:
        held = _packages(error.get("packages"))
        if ran:  # met only as the module ran: Python's own words first
            _shown(printed, error.get("stderr") or error.get("error"), args.json)
        return failed(Remote(
            f"{named} imports {', '.join(missing)}, which a build on {host} does not have: it has cad, the standard "
            f"library{' and ' + held if held else ''}, and one module, with no other file of its folder. Build it "
            f"on this computer (`{local}`) and push the file it writes (`cad push`)",
            "failed" if ran else "invalid_argument", next=(local,), missing=missing,
            packages=error.get("packages"), **more))
    if reason in ("usage", "invalid_argument"):
        # The module's own refusal (several models and none named; a name that is none of them): the addresses it
        # lists are the script's here, and the command it names the one that was run.
        models = [f"{script}::{each.rpartition('::')[2]}" for each in error.get("models") or ()
                  if isinstance(each, str)]
        words = (str(error.get("message") or "the module was refused").replace(named, script)
                 .replace(f"cad build {script}", f"cad build --remote {script}"))
        if models and not args.json:
            print("\n".join(models), flush=True)
        return failed(Remote(words, reason, models=models or None, **more))
    if reason != "failed":
        return failed(_failed(task, origin, f"the build of {named}"))
    told = str(error.get("stderr") or "").strip()
    if first is not None and args.json:
        # The build's own failure document, as ``cad build --json`` prints it here.
        _shown(printed, told, True)
        print(json.dumps({**first, "reason": "failed", "task": task.get("id"), "remote": origin},
                         ensure_ascii=False), flush=True)
        return 1
    if first is not None and first.get("model") and not args.json:
        # The model failed: its frames, then the line that names what failed, as a build here says them.
        _shown(printed, told, False)
        print(first.get("error", ""), file=sys.stderr)
        print(said.describe(first, float(first.get("wall") or 0.0), first.get("fresh")), file=sys.stderr, flush=True)
        return 1
    if ran and told and not args.json:
        # The module failed as it was imported: Python's own words are all a build here says of it.
        _shown(printed, told, False)
        return 1
    if not args.json:
        _shown(printed, told or error.get("error"), False)
    return failed(Remote(f"the build of {named} on {host} failed: {error.get('message') or 'it built nothing'}",
                         "failed", **more))


# --- a verb on a link -----------------------------------------------------------------------------------------------


def verb(name: str, argv: list[str], at: int, prog: str) -> int:
    """``cad <verb> LINK ...``, the link the word at ``at``: the command line read by the verb's own parser (every
    type's options: a link does not say its document's type before the remote reads it) and run on the remote
    (``run``)."""
    from cad._cli import verbs as commands

    args = commands.build_parser(name, prog=prog).parse_args(argv)
    return run(name, args, argv[at], prog)


def _wants_json(args: argparse.Namespace) -> bool:
    from cad._cli.from_function import JSON_FLAG_DEST

    return bool(getattr(args, "json", False) or getattr(args, JSON_FLAG_DEST, False))


def run(name: str, args: argparse.Namespace, source: str, prog: str) -> int:
    """The verb ``name`` run on the remote for the document ``source`` links to, with what ``args`` (the verb's own
    parser's) holds, and its answer said: the command's exit status."""
    as_json = _wants_json(args)
    try:
        return _run(name, args, source, prog, as_json)
    except Failure as failure:
        return write(failure, prog=prog, as_json=as_json)
    except KeyboardInterrupt:
        return write(Failure("canceled", "canceled"), prog=prog, as_json=as_json)


def _arguments(name: str, args: argparse.Namespace, host: str, link: str) -> dict[str, Any]:
    """The verb's options as the remote takes them: each one given, as the argument of its name (the option's long
    name, as the tools' catalogue names it); an option the remote does not take refused, saying why."""
    from cad._cli import verbs as commands

    local = _LOCAL.get(name, {})
    found: dict[str, Any] = {}
    for action in commands.build_parser(name)._actions:  # noqa: SLF001 - argparse exposes no public view
        if not action.option_strings or action.dest == "help" or "--json" in action.option_strings:
            continue
        flag = max(action.option_strings, key=lambda text: (text.startswith("--"), len(text)))
        value = getattr(args, action.dest, None)
        if value is None or value is False or value == [] or value == action.default or flag in _HERE.get(name, ()):
            continue
        if flag in local:
            raise Failure(f"cad {name} of a link runs on {host}, which takes no {flag} ({local[flag]}): `cad clone "
                          f"{link}` writes the document's files here, where the command takes every option",
                          "invalid_argument", next=(f"cad clone {link}",))
        argument = flag.removeprefix("--").replace("-", "_")
        found[argument] = os.fspath(value) if isinstance(value, os.PathLike) else value
    return found


def _json_here(value: str, flag: str) -> str:
    """A snapshot's option that is JSON or a file of it, as its JSON: a file is one of this computer's, read here."""
    from cad._engine import snapshot

    try:
        return json.dumps(snapshot._load(value, flag), separators=(",", ":"))  # noqa: SLF001 - the flag's one reading
    except snapshot.NoSuchFile as error:
        raise Failure(str(error), "not_found") from None
    except snapshot.SnapshotRefused as error:
        raise Failure(str(error), "invalid_argument") from None


def _job_outputs(job: Any) -> tuple[Any, list[str | None]]:
    """A job as the remote draws it -- no output names a path, and no input a file: every picture is the task's
    file, and the document the source's -- and where each of its pictures goes here, in the order they are drawn:
    the path its output named, or None for one that named none."""
    paths: list[str | None] = []

    def plain(row: Any) -> Any:
        if not isinstance(row, dict):
            return row
        row = {key: value for key, value in row.items() if key != "input"}
        if isinstance(row.get("outputs"), list):
            outputs = []
            for output in row["outputs"]:
                if isinstance(output, dict):
                    paths.append(output["path"] if isinstance(output.get("path"), str) else None)
                    output = {key: value for key, value in output.items() if key != "path"}
                outputs.append(output)
            row["outputs"] = outputs
        return row

    if isinstance(job, list):
        return [plain(row) for row in job], paths
    if isinstance(job, dict) and isinstance(job.get("jobs"), list):
        packet = {key: value for key, value in job.items() if key != "input"}
        packet["jobs"] = [plain(row) for row in job["jobs"]]
        return packet, paths
    return plain(job), paths


def _run(name: str, args: argparse.Namespace, source: str, prog: str, as_json: bool) -> int:
    from cad._account import client
    from cad._share import sharing, tasks

    link, selector = sharing.document_link(source)
    origin, host = link.origin, client.host(link.origin)
    arguments = _arguments(name, args, host, link.view)
    doing = f"cad {name} of {link.view}"
    # Where this computer's side writes, settled before anything is asked of the remote.
    target: Path | None = None
    folder: Path | None = None
    outputs: list[str | None] = []
    if name == "inspect":
        ref = getattr(args, "ref", None)
        if ref is not None and names(ref):
            other, its = sharing.document_link(ref)
            if other != link or its is None:
                raise Failure(f"{ref} is no ref into {link.view}: a ref names elements of the document inspected "
                              "(#selector)", "invalid_argument")
            ref = f"#{its}"
        if selector is not None:
            if ref is not None:
                raise Failure(f"{source} names a ref, and {ref} another: give one", "usage")
            ref = f"#{selector}"
        if ref is not None:
            arguments["ref"] = ref
        args.ref = ref
    elif selector is not None:
        raise Failure(f"{source} names a ref (#{selector}), which cad {name} takes none of: give the link alone",
                      "usage")
    if name == "snapshot":
        from cad._cli.engine_verbs import _standard_input
        from cad._engine import snapshot

        _standard_input(args)
        for key in _JSON_FILES:
            if getattr(args, key, None) is not None:
                arguments[key] = _json_here(getattr(args, key), f"--{key}")
        display = arguments.get("display")
        if isinstance(display, str) and display.strip().endswith(".json") and os.path.isfile(display.strip()):
            arguments["display"] = _json_here(display.strip(), "--display")
        if args.job is not None:
            if args.out is not None:
                raise Failure(f"--job writes the pictures its outputs name, so it takes no OUT ({args.out}); --out "
                              "DIR is the folder of those that name no path", "usage")
            job, outputs = _job_outputs(json.loads(arguments["job"]))
            arguments["job"] = json.dumps(job, separators=(",", ":"))
            folder = Path(os.path.expanduser(getattr(args, "out_folder", None) or "."))
            if folder.exists() and not folder.is_dir():
                raise Failure(f"--out {folder} is a file: it names the folder pictures are written into",
                              "invalid_argument")
        else:
            if getattr(args, "out_folder", None) is not None:
                raise Failure("--out names the folder --job writes the pictures that name no path into; a snapshot "
                              f"of SRC writes OUT.png: give the folder as OUT ({os.path.join(args.out_folder, '')})",
                              "usage")
            if args.out is None:
                raise Failure("the following arguments are required: SRC, OUT.png (or --job PACKET)", "usage")
            if names(args.out):
                raise here(args.out, "cad snapshot", "a path of this computer's for the picture it writes")
            try:
                snapshot.names_a_folder(args.out)
            except snapshot.SnapshotRefused as error:
                raise Failure(str(error), "invalid_argument") from None
    if name == "export":
        from cad._internal.refused import ArgumentRefused
        from cad._internal.verbs import MODEL_KINDS, one_file

        if len(args.destinations) != 1:
            raise Failure(f"cad export writes one destination, not {len(args.destinations)}", "usage")
        destination, kind = args.destinations[0], getattr(args, "as_", None)
        if names(destination):
            raise here(destination, "cad export", "a path of this computer's for the file it writes (`cad push` "
                       "puts a file in the account)")
        hosted = sorted(set(FORMATS.values()))
        if kind is not None and (kind not in MODEL_KINDS or kind not in hosted):
            raise Failure(f"--as {kind}: an export on {host} writes {', '.join(hosted)}; `cad clone {link.view}` "
                          "writes the document here, where cad export writes every kind", "invalid_argument")
        try:
            one_file(destination, kind)
        except ArgumentRefused as error:
            raise Failure(str(error), "invalid_argument") from None
        format_ = kind or FORMATS.get(Path(destination).suffix.lower())
        if format_ is None:
            raise Failure(f"{destination}: an export on {host} writes a file of one of {', '.join(sorted(FORMATS))} "
                          f"(--as KIND where DST's suffix does not say it); `cad clone {link.view}` writes the "
                          "document here, where cad export writes every kind", "invalid_argument")
        arguments["format"] = format_
        target = Path(os.path.abspath(os.path.expanduser(destination)))
    # The document by its id: the remote the link names is the one asked, however that remote spells its own origin.
    task = _asked(origin, {"kind": name, "source": link.id, **arguments}, doing, prog, link.view)
    if task.get("state") != "done":
        return _verb_failed(name, args, task, origin, doing, prog, as_json)
    result = tasks.result(task)
    answer, files = result.get("json"), [each for each in result.get("files") or () if isinstance(each, dict)]
    if str(result.get("stderr") or "").strip():
        print(str(result["stderr"]).rstrip(), file=sys.stderr, flush=True)
    if not isinstance(answer, dict):
        raise Remote(f"{host} ran {doing} and answered nothing of it", task=task.get("id"), remote=origin)
    # Each file the task wrote, written where this command writes it on this computer.
    written: dict[str, str] = {}
    try:
        if name == "snapshot" and args.job is None:
            from cad._engine import snapshot

            if len(files) != 1:
                raise Remote(f"{host} drew {len(files)} pictures where one was asked", task=task.get("id"))
            target = snapshot.picture_path(args.out, Path(str(files[0].get("name"))))
        if target is not None:
            if len(files) != 1:
                raise Remote(f"{host} wrote {len(files)} files where one was asked", task=task.get("id"))
            written[str(files[0].get("name"))] = str(tasks.fetch(files[0], target))
        elif name == "snapshot":
            from cad._engine import snapshot

            at = snapshot.stamp()
            for index, file in enumerate(files):
                named = outputs[index] if len(outputs) == len(files) else None
                # The picture's own name alone, whatever folders the remote's answer names it under.
                stem = Path(str(file.get("name")).replace("\\", "/").rsplit("/", 1)[-1])
                if stem.name in ("", ".", ".."):
                    raise sharing.Damaged(f"the task names a picture {file.get('name')!r}, which is no file's name")
                where = snapshot.picture_path(named, stem, at=at) if named is not None \
                    else (folder or Path(".")).expanduser().resolve() / stem.name
                written[str(file.get("name"))] = str(tasks.fetch(file, where))
    except (sharing.Unreachable, client.Unreachable) as error:
        from cad._cli.push import _unreached

        raise Remote(_unreached(origin, error), task=task.get("id"), remote=origin) from None
    except (sharing.Refused, sharing.Damaged) as error:
        raise Remote(f"{host} ran {doing}, and its file could not be read here: {error}", task=task.get("id"),
                     remote=origin) from None
    except OSError as error:
        raise Remote(f"{host} ran {doing}, and its file could not be written here: "
                     f"{error.filename or ''} {error.strerror or error}".replace("  ", " "), task=task.get("id"),
                     remote=origin) from None
    return said(name, args, _placed(answer, written), as_json, prog)


def _placed(answer: Any, written: dict[str, str]) -> Any:
    """The command's answer with each file the task wrote named by its path here (``written``: by its name in the
    run's output folder), wherever the answer names it."""
    if not written:
        return answer
    paths = {f".out/{name}": path for name, path in written.items()}

    def place(value: Any) -> Any:
        if isinstance(value, str):
            return next((path for name, path in paths.items() if value == name or value.endswith("/" + name)), value)
        if isinstance(value, list):
            return [place(each) for each in value]
        if isinstance(value, dict):
            return {key: place(each) for key, each in value.items()}
        return value

    return place(answer)


def _check(answer: dict[str, Any], stops: bool = False) -> Any:
    """A check's answer as the result it is (``cad.results.CheckResult``; a sweep's, ``StopsResult``), which says
    it in the command's own lines."""
    import dataclasses

    from cad.results import CheckFinding, CheckResult

    kind = CheckResult
    if stops:
        from cad._internal.ranges import StopsResult as kind  # noqa: N813 - the class the sweep answers
    fields = {field.name for field in dataclasses.fields(CheckFinding)}
    findings = tuple(CheckFinding(**{key: value for key, value in each.items() if key in fields})
                     for each in answer.get("findings") or () if isinstance(each, dict))
    return kind(ok=bool(answer.get("ok")), path=Path(str(answer.get("path") or "")), findings=findings,
                summary=str(answer.get("summary") or ""), measurements=answer.get("measurements") or {},
                status=str(answer.get("status") or ""), reason=answer.get("reason"))


def _is_check(answer: Any) -> bool:
    return isinstance(answer, dict) and "findings" in answer and "path" in answer


def said(name: str, args: argparse.Namespace, answer: dict[str, Any], as_json: bool, prog: str) -> int:
    """The command's own answer (its ``--json``'s) printed as the command prints it: the JSON, or its words."""
    from cad._cli import engine_verbs
    from cad._cli.from_function import result_lines

    if _is_check(answer):  # a manufacturing check, an interference check, a sweep of the joints
        if as_json:
            print(json.dumps(answer, separators=(",", ":")), flush=True)
        else:
            try:
                lines = result_lines(_check(answer, stops=bool(getattr(args, "ranges", False))))
            except (TypeError, ValueError, KeyError):
                lines = [str(answer.get("summary") or json.dumps(answer))]
            print("\n".join(lines), flush=True)
        return 0
    if name == "inspect":
        query = getattr(args, "query", None) or (None if getattr(args, "ref", None) is not None else "summary")
        engine_verbs.inspect_said(answer, query if "summary" in answer or "mesh" in answer else None, as_json,
                                  rebuild=False)
        return 0
    if as_json:
        print(json.dumps(answer), flush=True)
        return 0
    if name == "snapshot":
        for report in answer.get("pictures") if isinstance(answer.get("pictures"), list) else [answer]:
            print(engine_verbs.drawn_line(report, report.get("output")), flush=True)
        return 0
    if name == "export":
        from types import SimpleNamespace

        from cad._engine import said as words

        words.written([SimpleNamespace(path=row.get("path"), bytes=row.get("bytes"),
                                       seconds=float(row.get("seconds") or 0.0), written=row.get("written", True),
                                       robot=row.get("robot")) for row in answer.get("files") or ()])
        return 0
    print(json.dumps(answer), flush=True)
    return 0


def _verb_failed(name: str, args: argparse.Namespace, task: dict[str, Any], origin: str, doing: str, prog: str,
                 as_json: bool) -> int:
    """A verb's task that did not end ``done``: where the command itself ran there and answered, its own answer
    and its own exit status (a check that fails its part; a refusal of its command line); else the remote's
    words."""
    error = task.get("error") if isinstance(task.get("error"), dict) else {}
    answer, code = error.get("json"), error.get("exit")
    if str(error.get("stderr") or "").strip() and not as_json:
        print(str(error["stderr"]).rstrip(), file=sys.stderr, flush=True)
    if not isinstance(answer, dict) or not isinstance(code, int):
        raise _failed(task, origin, doing)
    if _is_check(answer):  # the check ran, and its verdict is the exit status: 1 a part that fails, 3 not checked
        said(name, args, answer, as_json, prog)
        return code
    if as_json:  # the command's own refusal, as it answered it
        print(json.dumps(answer, separators=(",", ":"), ensure_ascii=False), flush=True)
        return code
    words = str(answer.get("error") or error.get("message") or f"it exited {code}")
    reason = answer.get("reason") if isinstance(answer.get("reason"), str) else "failed"
    if answer.get("status") == "not_checked":
        print(f"{prog}: NOT CHECKED ({reason}): {words}", file=sys.stderr, flush=True)
        print(f"NOT CHECKED: {reason}", flush=True)
        return code
    print(f"{prog}: {words}", file=sys.stderr, flush=True)
    return code
