"""The engine's verbs, and the model builds its daemon answers, counted for telemetry (``cad_server/analytics.py``).

The engine counts nothing and imports nothing of cadgen (its law 3). After each build, export and
snapshot it calls the functions in ``cad.engine.api.observers`` with a plain dict of what the verb
did (``api._facts``). ``observe`` is the server's: appended by the server's commands (``install``: the
``cad`` command, the engine's own) the moment the engine's verbs are imported, never sooner, so a
process that does not use the engine imports none of it; with it, what the library counts itself (a
drawing, ``cad._internal.counts``) is told to the server's telemetry. A process no command of the
server's runs -- a model's own, in the CAD kernel environment, where only the library is -- counts
nothing. So a model build is counted where it is answered, by the daemon (``answered``), and never by the
observer, which would count it a second time in a Python caller that imports the server; a build in the
caller's own process (``daemon=False``, a debugging path no daemon sees) is counted nowhere. It counts these
events (``analytics.EVENTS``):

- a ``build`` of kind ``model`` (the daemon's): ``python model.py``, or a Python caller's ``Model.build()``,
  is ``script`` (no command builds one now; ``command`` is still a value ``analytics.VIAS`` reads, which
  releases before 0.8 sent). Every build the daemon answered is in its ``count``; it failed only for the
  system's reasons (``analytics.SYSTEM_FAILURES``: one the person's script caused counts in ``count`` alone);
  ``crashed``: its worker died under it; whether its documents were their xbfs taken whole (``cached``:
  every model's ``cache.used``), how long it took, and why it failed (``build_failure``,
  ``analytics.told_failure``). Never ``cancelled``: a build whose caller goes goes on, and a model that
  raises an interrupt itself is the person's;
- an export: a ``build`` of each destination's kind, asked as a build is, the verb's time shared out;
- a ``snapshot`` of the source's kind (``model`` for a live model; ``xbf`` for an actual file), and why one failed
  (``snapshot_failure``), a refused one with the part of its request it refused (``part``); a file of a kind cad
  does not draw (a KiCad board's or schematic's since 0.12: ``DRAWN``) is no snapshot, and counts nothing;
- ``feature``: an export or a snapshot posing joints (``kinematics``). A build's features (``assembly``,
  ``declared_mesh``, a model's ``drawing``) are usage, not CAD failing, and are not counted;
- ``health``: a warm worker started for a build, an export or a snapshot, one that died under the work, one
  retired over its memory cap after it -- each told by the one answer it came with, so counted once;
- ``exception``: a mistake in cadgen's own code a worker answered with, or a file it could not write
  failed for (``analytics.told_signature``, where ``build``); one raised here, when no ``cadgen``
  command runs this process to report it (where ``command``, as the command's own report says it); a
  worker that died, its exit status (``analytics.died``); and the kernel environment a build, an
  export or a snapshot found could not be made, once per making that failed (``first_report``,
  ``unavailable``).

What a verb or a build counted is kept in the spool beside the settings (``analytics.spool``), as a command's
counts are: the CAD app's or the viewer's next send takes it (as a ``cli`` batch of its own, naming no app) or,
with nothing taking it for a window, the sender a command starts (``telemetry_send``), or the daemon, which
looks each time it tends itself (``daemon.Daemon.tend``), so a person who only ever runs ``python model.py``
has its builds sent too. Nothing is counted where the environment turns telemetry off (``analytics.refused``,
read first: this process's, or for a build the daemon answered its asker's, ``request["env"]``), in an engine
worker (what a build asks for is that build's), or for a server's own work (``cad viewer``, ``cad-mcp``: each
counts what it serves). Never raises.
"""

from __future__ import annotations

import sys
from typing import Any

def _types():
    from cad.registry import DOCUMENT_TYPES

    return DOCUMENT_TYPES


# The ``cad`` command this process runs (``cad_server.cli``, as it starts one: a verb, ``cad export``, or a command);
# None for a model script or a Python caller. A spelling the command had runs nothing, so it is never one.
command: str | None = None
# Commands that serve others and count their own work: a verb one asks for is a view's, not a build.
SERVERS = frozenset({"viewer", "mcp", "server"})
API = "cad.engine.api"
# An engine kind as telemetry names it (``analytics.KINDS``): models are distinct from file formats.
# A document type's id to its analytics spelling (``cad.registry``'s ``wire``), and a live model's; a file a
# verb read or wrote as an .xbf (``cad.engine.api``'s ``xbf``, the export's kind) keeps the schemas' own word for
# that format, ``xbf``, as ``analytics.FILE_KINDS`` does.
KINDS = {**{entry.id: entry.wire for entry in _types().values()}, "model": "model", "xbf": "xbf"}
MESHES = frozenset(entry.id for entry in _types().values() if entry.view == "mesh")
# The kinds a snapshot is counted of: a live model's, and each type's cad draws (its registry entry's ``snapshot``). A
# KiCad board or schematic, which cad drew until 0.12, is refused now, naming KiCad's own plot of it: no snapshot that
# failed, so counted as none, as the command's refusal of one before the engine is (``cad_server.cli.verbs``).
DRAWN = frozenset({"model", *(entry.id for entry in _types().values() if "snapshot" in entry.operation_names)})


class _Analytics:
    """The server's telemetry as the library's counts reach it (``cad._internal.counts``): ``cad_server.analytics``,
    imported when something is counted, never before."""

    @staticmethod
    def report(error: BaseException, where: str, **options: Any) -> None:
        from cad_server import analytics

        analytics.report(error, where, **options)

    @staticmethod
    def hand_over(found: dict[str, Any]) -> None:
        from cad_server import analytics

        analytics.hand_over(found)


def install() -> None:
    """``observe`` among the engine's observers: now, when its verbs are imported already, else as they are
    (``attach.when``); and the server's telemetry told what the library counts (``cad._internal.counts``).
    Idempotent."""
    from cad._internal import counts
    from cad_server._internal import attach

    counts.TELEMETRY = _Analytics
    attach.when(API, _attach)


def _attach(module: Any) -> None:
    observers = getattr(module, "observers", None)
    if isinstance(observers, list) and observe not in observers:
        observers.append(observe)


def observe(facts: dict[str, Any]) -> None:
    """Count what one engine verb did (``cad.engine.api.observers``): kept in the spool, and the sender
    started when the spool has waited a window. Never raises."""
    try:
        import os

        if os.environ.get("CAD_ENGINE_WORKER") == "1":
            return
        from cad_server import analytics

        if analytics.refused() or facts.get("verb") == "build":
            return  # a build is the daemon's to count, where it is answered (``answered``)
        via = _via(facts)
        if via is not None and analytics.spool(counts(facts, via)):
            from cad_server._internal import telemetry_send

            telemetry_send.start_if_due()
    except Exception:  # noqa: BLE001 - telemetry never fails the verb it counts
        import logging

        logging.getLogger("cad_server.analytics").debug("could not count an engine verb", exc_info=True)


def _via(facts: dict[str, Any]) -> str | None:
    """Who asked: a model script (``python model.py``, a Python caller), a ``cad`` command, or -- ``None`` --
    a server, whose own work this is not."""
    if facts.get("program"):
        return "script"
    if command is not None:
        return None if command in SERVERS else "command"
    spec = getattr(sys.modules.get("__main__"), "__spec__", None)
    return "command" if str(getattr(spec, "name", None) or "").startswith("cad_server.engine") else "script"


def counts(facts: dict[str, Any], via: str) -> dict[str, Any]:
    """What one verb's facts count, as a command's counts are kept (``analytics.Recorder.take``): ``builds``,
    ``snapshots``, ``features``, ``crashes`` and ``health``, each left out when empty."""
    from cad_server import analytics

    verb = facts.get("verb")
    error = facts.get("error") if isinstance(facts.get("error"), dict) else None
    worker = facts.get("worker") if isinstance(facts.get("worker"), dict) else {}
    models = [model for model in facts.get("models") or () if isinstance(model, dict)]
    seconds = facts.get("seconds") if isinstance(facts.get("seconds"), (int, float)) else 0.0
    outcome = _outcome(facts, error, worker)
    failure = ({"reason": analytics.told_failure(error or {})} if outcome == "failed" and verb in ("build", "export")
               else {})
    builds: list[dict[str, Any]] = []
    snapshots: list[dict[str, Any]] = []
    features: list[str] = []
    if verb == "build":
        cached = outcome == "ok" and bool(models) and all(model.get("cached") for model in models)
        builds.append({"kind": "model", "via": via, "outcome": outcome, "seconds": seconds, "cached": cached, **failure})
        if any(model.get("children") or (model.get("parts") or 0) > 1 for model in models):
            features.append("assembly")
        if any(MESHES & set(model.get("files") or ()) for model in models):
            features.append("declared_mesh")
    elif verb == "export":
        written = [KINDS[output.get("kind")] for output in facts.get("outputs") or ()
                   if isinstance(output, dict) and output.get("kind") in KINDS]
        builds += [{"kind": kind, "via": via, "outcome": outcome, "seconds": seconds / len(written), "cached": False,
                    **failure} for kind in written]
    elif verb == "snapshot" and facts.get("source") in DRAWN:
        ok = outcome == "ok"
        reason = None if ok else _snapshot_failure(facts, error, outcome)
        snapshots.append({"format": KINDS[facts["source"]], "ok": ok, "seconds": seconds,
                          **({} if ok else {"reason": reason}),
                          **({"part": _refused_part(error)} if reason == "bad_request" else {})})
    if verb == "snapshot" and facts.get("pose"):
        features.append("kinematics")
    # A worker started is told by the answer of the request it was started for, so counted once: a build's, by the
    # daemon, with the build; an export's or a snapshot's, here, with the verb (never the worker of a model it called
    # first, which is that build's: ``api._called``).
    health = {name: 1 for name, happened in (("workers", worker.get("fresh") is True),
                                             ("crashes", worker.get("died") is not None),
                                             ("recycles", bool(worker.get("retired")))) if happened}
    crashes = [analytics.died(worker["died"])] if worker.get("died") is not None else []
    # What a worker answered, or a report said, is reported here; what was raised here is the command's to report
    # (``cad_server.cli``) where one runs.
    crash = None
    if error is not None and not error.get("here"):
        crash = analytics.told_signature(error, "build")
    elif error is not None and command is None:
        crash = analytics.told_signature(error, "command", handled=False)
    if crash is not None:
        crashes.append(crash)
    found = {"builds": builds, "snapshots": snapshots, "features": features, "crashes": crashes, "health": health}
    return {name: value for name, value in found.items() if value}


def _outcome(facts: dict[str, Any], error: dict[str, Any] | None, worker: dict[str, Any]) -> str:
    if worker.get("died") is not None:
        return "crashed"
    if facts.get("ok") is True:
        return "ok"
    return "cancelled" if (error or {}).get("type") == "KeyboardInterrupt" else "failed"


# The refusals that name no part themselves but say it by what they are: a pose a mechanism cannot take
# (``mechanism.KinematicsError``), a file its reader could not read (``formats.FormatError``).
_PARTS_BY_TYPE = {"KinematicsError": "pose", "FormatError": "source"}


def _refused_part(error: dict[str, Any] | None) -> str:
    """Which part of a snapshot's request a refusal named (``analytics.SNAPSHOT_PARTS``): the word the library
    gave it (``SnapshotRefused.part``), else the one its type says, else ``other``."""
    from cad_server import analytics

    error = error or {}
    part = error.get("part")
    if part in analytics.SNAPSHOT_PARTS:
        return part
    return _PARTS_BY_TYPE.get(str(error.get("type") or "").rpartition(".")[2], "other")


def _snapshot_failure(facts: dict[str, Any], error: dict[str, Any] | None, outcome: str) -> str:
    """Why a snapshot failed (``analytics.SNAPSHOT_FAILURES``), decided of the error the verb told: the model it
    draws did not build (``input_error``); a request refused, or a file not there (``bad_request``, ``no_file``); a
    failure its type names (``analytics.FAILED_TYPES``: no OpenGL context to draw in, ``no_gl``, wherever it was to be
    drawn -- this process, a worker's traceback, a render process's answer -- or no kernel process the engine could
    start, ``no_kernel``); cadgen's mistake (``bug``); a time, a memory or a file run out; else the picture was not
    drawn (``render_error``)."""
    from cad_server import analytics

    error = error or {}
    if outcome != "failed":
        return "other"
    if any(isinstance(model, dict) and not model.get("ok") for model in facts.get("models") or ()):
        return "input_error"
    if error.get("refused"):
        return "no_file" if facts.get("found") is False else "bad_request"
    name = str(error.get("type") or "")
    if analytics.FAILED_TYPES.get(name) in analytics.SNAPSHOT_FAILURES:  # no OpenGL context, no kernel process
        return analytics.FAILED_TYPES[name]
    if analytics.told_signature(error, "build") is not None:
        return "bug"
    kind = analytics._builtin(name)
    if kind is not None and issubclass(kind, FileNotFoundError):
        return "no_file"
    if name.rpartition(".")[2] == "TimeoutError":
        return "timeout"
    if kind is not None and issubclass(kind, MemoryError):
        return "memory"
    return "render_error"


# --- the model builds the daemon answers ----------------------------------------------------------------


def answered(answer: dict[str, Any], seconds: float, env: Any, *, fresh: bool | None = None, died: Any = None,
             unavailable: BaseException | None = None, path: Any = None) -> bool:
    """One model build the daemon answered (``cad_server.engine.daemon``'s ``build``), counted for the person who
    asked it: ``answer`` as it was sent, ``seconds`` the daemon's time on it, ``env`` the asker's environment
    (``request["env"]``: a no there, or no environment told, counts nothing; else the settings decide, as a
    command's count would), ``fresh`` whether its worker was started for it, ``died`` the exit status of one that
    died under it (``True`` where none is known), ``unavailable`` the error of a kernel environment that could not
    be made (its crash reported once per failed making, ``first_report``). Kept in the spool, said to come from the
    app the asker's environment names (``analytics.source``), and the sender
    started when the spool has waited a window: a local write, after the answer, never the network. Whether it
    was kept. Never raises."""
    try:
        from cad_server import analytics

        if not isinstance(env, dict) or analytics.refused(env):
            return False
        found = model_build(_answered_facts(answer, seconds, fresh, died))
        if unavailable is not None and first_report(unavailable):
            crash = analytics.signature(unavailable, "build")
            if crash is not None:
                found.setdefault("crashes", []).append(crash)
        if not analytics.spool(found, path=path, env=env):
            return False
        from cad_server._internal import telemetry_send

        telemetry_send.start_if_due(path)
        return True
    except Exception:  # noqa: BLE001 - telemetry never fails the build it counts
        import logging

        logging.getLogger("cad_server.analytics").debug("could not count a build", exc_info=True)
        return False


def unavailable(error: BaseException, env: Any, *, path: Any = None) -> bool:
    """The kernel environment that could not be made (``KernelProcessesUnavailable``), met by an export or a
    snapshot the daemon could start no worker for (``cad_server.engine.daemon``'s ``_call``): its crash, with its
    cause, reported as a build's is (``answered``), once per making that failed (``first_report``) -- the command
    that asked counts the failure (``no_kernel``), but its answer carries the type alone, never the cause. By the
    consent of the person who asked (``env``, ``request["env"]``: a no there, or none told, reports nothing).
    Whether it was kept. Never raises."""
    try:
        from cad_server import analytics

        if not isinstance(env, dict) or analytics.refused(env) or not first_report(error):
            return False
        crash = analytics.signature(error, "build")
        if crash is None or not analytics.spool({"crashes": [crash]}, path=path, env=env):
            return False
        from cad_server._internal import telemetry_send

        telemetry_send.start_if_due(path)
        return True
    except Exception:  # noqa: BLE001 - telemetry never fails the request it counts
        import logging

        logging.getLogger("cad_server.analytics").debug("could not report a kernel environment", exc_info=True)
        return False


def _answered_facts(answer: dict[str, Any], seconds: float, fresh: bool | None, died: Any) -> dict[str, Any]:
    """The facts of a build the daemon answered, as its caller's library would tell them of the same answer
    (``api._facts``, its error as ``api._failed`` raises it there)."""
    from cad.engine import api

    done = answer.get("done")
    reports = [report for report in done if isinstance(report, dict)] if isinstance(done, list) else []
    error = api._failed(answer) if "failed" in answer else None
    result = None if error is not None else api.Report(reports, round(seconds, 4), fresh)
    found = api._facts("build", (), {}, {"worker": {"fresh": fresh}}, result, error, seconds)
    if died is not None:
        found["worker"]["died"] = died
    return found


def model_build(facts: dict[str, Any]) -> dict[str, Any]:
    """What one model build the daemon answered counts (``counts``, ``script``): a failure the person's script
    caused -- any reason outside ``analytics.SYSTEM_FAILURES`` -- in ``count`` alone (kept as ``ok``, the outcome
    that adds to nothing else), never ``failed``, a reason or a crash; a build's features are not counted."""
    from cad_server import analytics

    found = counts(facts, "script")
    found.pop("features", None)
    build = found["builds"][0]
    # A worker's report of an interrupt is the model's own (``cancelled``): the daemon's builds go on whoever leaves.
    if build["outcome"] in ("failed", "cancelled") and build.get("reason") not in analytics.SYSTEM_FAILURES:
        found["builds"] = [{"kind": "model", "via": "script", "outcome": "ok", "seconds": build["seconds"],
                            "cached": False}]
        found.pop("crashes", None)
    elif "crashes" in found:
        # A worker's answer or its death: never one raised in the daemon, which no command runs.
        found["crashes"] = [crash for crash in found["crashes"] if crash.get("where") == "build"]
    return {name: value for name, value in found.items() if value}


def first_report(error: BaseException) -> bool:
    """Whether the engine's ``KernelProcessesUnavailable`` is reported as a crash now: a pool that did not start
    (``analytics.POOL_CAUSES``), each time (each request tried it); a kernel environment that could not be made, once per making that failed
    (``base.Making.claim``), whichever meets it first -- a CAD tool's call (``mcp.server``), a build the daemon
    answered (``answered``) or an export or a snapshot it could start no worker for (``unavailable``) -- however
    many are told it afterwards without making it again."""
    from cad_server.analytics import POOL_CAUSES

    if getattr(error, "cause", None) in POOL_CAUSES:
        return True
    from cad_server._internal.base import MAKING

    return MAKING.claim()
