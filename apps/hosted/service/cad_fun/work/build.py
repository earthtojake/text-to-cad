"""A build: a model made from its module's code, as ``cad build`` makes it, and handed to the service to commit as
its document's next version.

``run`` places the module at its name in an empty scratch folder and runs the command's own program on it
(``program``: ``cad build --json``, the script imported as a module and its model called, in the script's worker),
watched as every run is (``runs``): it is killed where the task is canceled or its time runs out, with every process
it started. Then:

* **built**: the model's ``.xbf`` (a model that declares none: the first document it declares) is written under the
  task's prefix (``carry``), and the answer is ``{"built", "report", "left_out", "warm", "stdout", "stderr"}``:
  ``built`` names
  that file (``{"name", "bytes"}``), which the service commits with the module's code in one change, as the next
  version of the account's document of that name or as a new one (``tasks.Tasks.settle``: the task's result then
  says ``document`` in its place); ``report`` is what ``cad build --json`` printed for the model, each path of the
  run's folder by its name in the account (``runs``: a run's words name no place of the machine); ``left_out``
  names what else the build wrote (a file the model derives beside its ``.xbf``, a child model's document), which
  this build does not keep; ``stdout`` is what the module printed as ``cad build`` shows it on a computer (the
  run's output less the command's own JSON lines, which are ``report``), and ``stderr`` what the run wrote there
  (its worker's words, and what the model's own call printed), each its end where it is long (``runs.tail``);
* **failed**: the task's error is ``{"reason", "message", "error", "exit", "stdout", "stderr"}``: ``message`` is
  Python's own last line (``ValueError: Box width must be positive``), ``error`` the build's own words in full (the
  model's frames), ``stdout`` and ``stderr`` the end of what the run wrote. ``reason`` is ``failed``, or
  ``invalid_argument`` or ``usage`` for a model the module does not give (``models`` then lists what it declares),
  ``missing_package``, ``timeout``, ``too_large``, or ``canceled`` (the task then ends as ``canceled``).

**What a module may import** is what the image holds: ``cad``, what its ``build123d`` and ``trimesh`` extras bring,
and the standard library. Nothing is installed for a build (its function has no route to a package index), so a
module that asks for another package is refused before it runs, saying which (``wanted``: its PEP 723 header's
``dependencies``, and each top-level import that names no module the image has), with ``missing`` and the image's
``packages``; one whose import is only met at run time fails as Python says it, and is named the same way. A build
has its one module: another file of the account's is not beside it.
"""

from __future__ import annotations

import ast
import importlib.metadata
import importlib.util
import json
import re
import sys
import time
import tomllib
from pathlib import Path
from typing import Any, Callable

from cad.hosted import kinds

from .carry import OUT, Grant
from .runs import Ran, Scratch, tail

__all__ = ["MAX_DOCUMENT", "PACKAGES", "held", "program", "run", "wanted"]

#: The largest document a build hands over, in bytes.
MAX_DOCUMENT = 300 * 2**20
#: The image's list of what it holds, written as it is built (``pip list --format=freeze``).
PACKAGES = Path("/opt/cad-fun/packages.txt")
_PEP723 = re.compile(r"(?m)^# /// (?P<type>[a-zA-Z0-9-]+)$\s(?P<content>(^#(| .*)$\s)+)^# ///$")
_NO_MODULE = re.compile(r"No module named '([A-Za-z0-9_.]+)'")


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def held() -> list[str]:
    """The packages this image holds, each with its version (``numpy 2.3.1``), by name: the image's own list
    where it has one, else what is installed."""
    try:
        found = dict(line.strip().split("==", 1) for line in PACKAGES.read_text(encoding="utf-8").splitlines()
                     if "==" in line)
        found = {_canonical(name): version for name, version in found.items()}
    except OSError:
        found = {_canonical(each.metadata["Name"]): each.version for each in importlib.metadata.distributions()
                 if each.metadata["Name"]}
    return [f"{name} {version}" for name, version in sorted(found.items())]


def wanted(code: str, name: str) -> list[str]:
    """What the module ``name`` asks for that this image does not hold (the module): the packages of its header by
    their names, then its imports by theirs. A module Python cannot parse asks for nothing here: its run says so."""
    missing: list[str] = []
    for block in _PEP723.finditer(code):
        if block.group("type") != "script":
            continue
        installed = {entry.partition(" ")[0] for entry in held()} | {"cad"}  # the image is cad's own
        content = "".join(line[2:] if line.startswith("# ") else line[1:]
                          for line in block.group("content").splitlines(keepends=True))
        try:
            dependencies = tomllib.loads(content).get("dependencies") or []
        except tomllib.TOMLDecodeError:
            dependencies = []
        for requirement in dependencies:
            named = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", str(requirement))
            if named and _canonical(named.group(1)) not in installed and _canonical(named.group(1)) not in missing:
                missing.append(_canonical(named.group(1)))
        break
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return missing
    guarded = {id(node) for block in ast.walk(tree) if isinstance(block, ast.Try)
               for part in block.body for node in ast.walk(part)}
    own = Path(name).stem
    for node in ast.walk(tree):
        if id(node) in guarded:  # an import the module itself guards (try: import x) is its own to answer
            continue
        if isinstance(node, ast.Import):
            tops = [alias.name.partition(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            tops = [node.module.partition(".")[0]]
        else:
            continue
        for top in tops:
            if top in sys.stdlib_module_names or top == own or top in missing or _canonical(top) in missing:
                continue
            try:
                found = importlib.util.find_spec(top)
            except (ImportError, ValueError):
                found = None
            if found is None:
                missing.append(top)
    return missing


def program(python: str, name: str, model: str | None) -> list[str]:
    """The command that builds ``model`` of the script ``name``: ``cad build --json``'s own program
    (``cad._internal.program --build``), run by the image's Python, which is the environment a build has (``cad
    build`` itself would make one with uv, and a build installs nothing)."""
    return [python, "-P", "-m", "cad._internal.program", "--build", "--json", name, *([model] if model else [])]


def _object(line: str) -> dict[str, Any] | None:
    if not line.startswith("{"):
        return None
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) and "ok" in value else None


def _objects(text: str) -> list[dict[str, Any]]:
    """Each line of a run's output that is one JSON object: what ``cad build --json`` prints, among whatever a
    module prints itself."""
    return [value for value in map(_object, text.splitlines()) if value is not None]


def _printed(text: str) -> str:
    """What a module printed itself: a run's output less the lines ``cad build --json`` prints (``_objects``)."""
    return "".join(line for line in text.splitlines(keepends=True) if _object(line.rstrip("\r\n")) is None)


def _refusal(name: str, missing: list[str]) -> dict[str, Any]:
    return {"reason": "missing_package", "missing": missing, "packages": held(),
            "message": f"{name} asks for {', '.join(missing)}: this build's image holds no such package, and nothing "
                       "is installed for a build. A module imports cad, the packages listed in packages, and the "
                       "standard library; a build has its one module, no other file of the account"}


def _failure(ran: Ran, said: list[dict[str, Any]], name: str) -> dict[str, Any]:
    """Why a run that ended by itself built nothing: Python's own words, and the run's output."""
    first = next((each for each in said if not each.get("ok")), {})
    words = str(first.get("error") or "").strip() or ran.stderr.strip()
    lines = [line for line in words.splitlines() if line.strip()]
    error: dict[str, Any] = {"reason": first.get("reason") if first.get("reason") in ("usage", "invalid_argument")
                             else "failed",
                             "message": lines[-1].strip() if lines else f"{name} exited {ran.exit}",
                             "error": tail(words), "exit": ran.exit, "stdout": tail(ran.stdout),
                             "stderr": tail(ran.stderr)}
    if first.get("models"):
        error["models"] = first["models"]
    absent = sorted(set(_NO_MODULE.findall(words) + _NO_MODULE.findall(ran.stderr)))
    if absent and error["reason"] == "failed":
        error.update({key: value for key, value in _refusal(name, absent).items() if key != "message"})
        error["hint"] = _refusal(name, absent)["message"]
    return error


def run(scratch: Scratch, carry: Any, grant: Grant, request: dict[str, Any], *, seconds: Callable[[], float],
        stopping: Callable[[], bool] | None = None, timings: dict[str, Any] | None = None,
        python: str = sys.executable, sweep: bool = False) -> tuple[str, dict[str, Any] | None, dict[str, Any] | None]:
    """The build ``request`` asks (``{"name", "model"}``, the module the grant's one file) within ``seconds()``
    (what is left of its time): how it ended (``done``, ``failed``, ``canceled``) with its answer or its error (the
    module). ``timings`` takes how long each part took."""
    timings = {} if timings is None else timings
    name, model = request["name"], request.get("model")
    began = time.monotonic()
    work = scratch.fresh()
    if scratch.named(name) != name or len(grant.files) != 1:
        raise ValueError("a build is given its one module, by its name in the account")
    script = work / name
    carry.fetch(grant.files[0]["url"], script)
    code = script.read_bytes()
    missing = wanted(code.decode("utf-8", errors="replace"), name)
    timings["prepare"] = round(time.monotonic() - began, 3)
    if missing:
        return "failed", None, _refusal(name, missing)
    ran = scratch.run(program(python, name, model), seconds=seconds(), stopping=stopping, sweep=sweep)
    timings["run"] = ran.seconds
    if ran.stopped == "canceled":
        return "canceled", None, {"reason": "canceled", "message": "the build was canceled, and what it started "
                                  "killed", "stdout": tail(ran.stdout), "stderr": tail(ran.stderr)}
    if ran.stopped == "timeout":
        return "failed", None, {"reason": "timeout", "message": "the build ran past its time, and was killed",
                                "stdout": tail(ran.stdout), "stderr": tail(ran.stderr)}
    said = _objects(ran.stdout)
    report = next((each for each in said if each.get("ok") and isinstance(each.get("source"), dict)), None)
    if ran.exit != 0 or report is None or not all(each.get("ok") for each in said):
        scratch.kill(sweep=sweep)  # a failed build's worker holds what failed: the next starts its own
        return "failed", None, _failure(ran, said, name)
    began = time.monotonic()
    declared = [found for found in (scratch.named(path) for path in report.get("files") or {}) if found]
    xbf = (report.get("source") or {}).get("xbf")
    own = scratch.named(xbf) if xbf else next((found for found in declared if kinds.file_kind(found)), None)
    if own is None or not (work / own).is_file() or kinds.file_kind(own) is None:
        return "failed", None, {"reason": "failed", "message": f"{name} built, and wrote no document in the build's "
                                "folder: a model's file is named beside its module (out=\"arm.xbf\"), never by an "
                                "absolute path", "stdout": tail(ran.stdout), "stderr": tail(ran.stderr)}
    size = (work / own).stat().st_size
    if size > MAX_DOCUMENT:
        return "failed", None, {"reason": "too_large", "message": f"{own} is {size} bytes: a build commits a "
                                f"document of {MAX_DOCUMENT} bytes at most"}
    carry.upload(grant.upload, OUT + own, work / own)
    left_out = sorted({found for found in work.rglob("*") if found.is_file()
                       and kinds.file_kind(found.name) and scratch.named(found) not in (own, name)},
                      key=lambda found: found.as_posix())
    timings["keep"] = round(time.monotonic() - began, 3)
    return "done", {
        "built": {"name": own, "bytes": size},
        "report": report, "warm": report.get("fresh") is False,
        "left_out": [{"name": scratch.named(found), "bytes": found.stat().st_size} for found in left_out],
        "stdout": tail(_printed(ran.stdout)), "stderr": tail(ran.stderr),
    }, None
