"""A read: one command run on one document of the account, and what it answered.

``run`` places the document's files at their names in an empty scratch folder (``place``: the grant's files, which
the API signed as it started the task), runs the kind's command there (``KINDS``) and answers what the command
printed, with every file it wrote into the run's output folder (``verbs.OUT``):

* **done**: ``{"json", "files", "stderr"}``: ``json`` is the command's own answer (``--json``), its paths by their
  names in the run's folder; ``files`` each file written, ``{"name", "bytes"}``, each kept under the task's
  short-lived prefix of the bucket (``carry.OUT`` and its name), where the service finds it (``tasks.Tasks.settle``:
  the API answers each as a link; where the request names a destination in the account, ``dst``, an export's, the
  service commits the file there instead, as the next version of the account's document of that name or as a new
  one, and the task's result says ``document``);
* **failed**: ``{"reason", "message", "exit", "json", "stderr"}``: the command's own refusal, its ``reason``
  (``usage``, ``invalid_argument``, ``wrong_type``, ``not_found``, ...) and its words; or ``timeout``; a canceled
  one ends as ``canceled``.

**A kind is one row of ``KINDS``**: the command it runs for a request, given where the document's own file was
placed. The four verbs are the command's (``python -m cad._cli <verb> ...``, their lines made by ``verbs.words``
from the command's own catalogue). ``pieces`` is the service's own: what a page draws of the document, its parts'
element tables, its picture, or the document written as another file, made by the viewer's own code (``pieces.py``, a program
beside this module, run by its path: a command's Python is given no folder of the function's to import from). Its
files are answered the same way, and kept by the service where a page's reads find them (``cad_fun.pieces``).
"""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from .. import verbs
from .carry import OUT, Grant
from .runs import Scratch, tail

__all__ = ["KINDS", "MAX_FILES", "place", "run"]

#: The most files one read answers, and the most bytes of them.
MAX_FILES = 32
MAX_BYTES = 500 * 2**20
#: How many of a document's files are fetched at once.
FETCHES = 16


def _verb(verb: str) -> Callable[[str, dict[str, Any], str], list[str]]:
    return lambda python, request, placed: [python, "-P", "-m", "cad._cli",
                                            *verbs.words(verb, request["arguments"], placed)]


def _pieces(python: str, request: dict[str, Any], placed: str) -> list[str]:
    return [python, "-P", str(Path(__file__).with_name("pieces.py")), verbs.operand(placed),
            json.dumps(request["arguments"], separators=(",", ":"))]


#: Each kind of read: the command it runs, for ``(python, request, where the document's own file is)``.
KINDS: dict[str, Callable[[str, dict[str, Any], str], list[str]]] = {**{verb: _verb(verb) for verb in verbs.VERBS},
                                                                     "pieces": _pieces}


def place(scratch: Scratch, carry: Any, files: list[dict[str, Any]]) -> str:
    """The document's files, each at its name in the scratch's work folder, fetched ``FETCHES`` at a time: its own
    file's name, the first's."""
    if not files or any(scratch.named(entry["name"]) != entry["name"] for entry in files):
        raise ValueError("a read is given its document's files, each by its name")

    def fetch(entry: dict[str, Any]) -> None:
        carry.fetch(entry["url"], scratch.work / entry["name"])

    with ThreadPoolExecutor(max_workers=min(FETCHES, len(files))) as pool:
        list(pool.map(fetch, files))
    return files[0]["name"]


def _answer(text: str) -> Any:
    """The command's JSON: its whole output where that is JSON, else its last line that is."""
    try:
        return json.loads(text)
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        try:
            return json.loads(line)
        except ValueError:
            continue
    return None


def run(scratch: Scratch, carry: Any, grant: Grant, kind: str, request: dict[str, Any], *,
        seconds: Callable[[], float], stopping: Callable[[], bool] | None = None,
        timings: dict[str, Any] | None = None, python: str = sys.executable,
        sweep: bool = False) -> tuple[str, dict[str, Any] | None, dict[str, Any] | None]:
    """The read ``request`` asks (``{"arguments"}``) of the document the grant's files are, within ``seconds()``:
    how it ended (``done``, ``failed``, ``canceled``) with its answer or its error (the module)."""
    timings = {} if timings is None else timings
    began = time.monotonic()
    work = scratch.fresh()
    placed = place(scratch, carry, grant.files)
    (work / verbs.OUT).mkdir(exist_ok=True)
    timings["prepare"] = round(time.monotonic() - began, 3)
    ran = scratch.run(KINDS[kind](python, request, placed), seconds=seconds(), stopping=stopping, sweep=sweep)
    scratch.kill(sweep=sweep)  # a read keeps nothing running
    timings["run"] = ran.seconds
    if ran.stopped == "canceled":
        return "canceled", None, {"reason": "canceled", "message": f"the {kind} was canceled, and what it started "
                                  "killed", "stderr": tail(ran.stderr)}
    if ran.stopped == "timeout":
        return "failed", None, {"reason": "timeout", "message": f"the {kind} ran past its time, and was killed",
                                "stderr": tail(ran.stderr)}
    said = _answer(ran.stdout)
    if ran.exit != 0:
        refused = said if isinstance(said, dict) else {}
        lines = [line for line in ran.stderr.splitlines() if line.strip()]
        return "failed", None, {
            "reason": refused.get("reason") if isinstance(refused.get("reason"), str) else "failed",
            "message": str(refused.get("error") or (lines[-1] if lines else f"cad {kind} exited {ran.exit}")),
            "exit": ran.exit, "json": said, "stderr": tail(ran.stderr)}
    began = time.monotonic()
    written = sorted(found for found in (work / verbs.OUT).rglob("*") if found.is_file())
    sizes = [found.stat().st_size for found in written]
    if len(written) > MAX_FILES or sum(sizes) > MAX_BYTES:
        return "failed", None, {"reason": "too_large", "message": f"cad {kind} wrote {len(written)} files of "
                                f"{sum(sizes)} bytes: a task answers {MAX_FILES} files and {MAX_BYTES} bytes at most"}
    result: dict[str, Any] = {"json": said, "files": [], "stderr": tail(ran.stderr)}
    for found, size in zip(written, sizes):
        name = found.relative_to(work / verbs.OUT).as_posix()
        carry.upload(grant.upload, OUT + name, found)
        result["files"].append({"name": name, "bytes": size})
    timings["keep"] = round(time.monotonic() - began, 3)
    return "done", result, None
