"""A model's parameters at other values, the worker's half: what a page's look at them asks of the worker that
built the model (its ``preview`` request, ``worker.serve``).

A build's report says where each parameter its model's script declares is spelled in the code
(``cad._engine.parameters.rows``: the file, the line, the bytes of the default and the digest of the file they were
found in). The worker keeps those rows beside the document they are of, in memory alone, while it lives
(``Book``); a build that records others replaces them. A preview checks the values against the rows
(``parameters.changes``) and the script's bytes against the last run's (``parameters.standing``), then the worker
loads the script with those values in place of the defaults and builds that one model (``build.preview``), which it
serialises as an ``.xbf``'s bytes for the page that asked. Nothing is written: not the document, its generation,
its ``.xbf`` or the worker's last run. Values equal to the document's build nothing.

A build of the script comes first: a preview asked while one runs or waits is refused ``busy``, and one waiting when
a build is asked is answered ``busy`` and never runs (``busy``). Per document one preview waits, the newest: one asked
while another waits takes its place, and the one it replaces is answered ``superseded``, never built.

``Builds`` and ``ran`` are the viewer's own half's too (``cad_server.engine.parameters``), which counts the builds of
a script under way the same way.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import threading
from pathlib import Path
from typing import Any, Iterator

from cad._engine import parameters as declared
from cad._engine.parameters import ParameterRefused

__all__ = ["LAST_RUN", "Book", "Builds", "busy", "failure", "last_line", "ran", "revision"]

# Where a worker keeps where its last run ran: the working folder and the environment a preview loads the script in.
LAST_RUN = "last_run"


def ran(worker: Any, request: dict[str, Any]) -> None:
    """A build ``worker`` ran for ``request``: its working folder and its environment kept, which a preview of its
    model loads the script in, as the run did."""
    worker.state[LAST_RUN] = {key: request[key] for key in ("cwd", "env") if key in request}


def last_line(text: str) -> str:
    """A build's error as one line: the last line of its traceback, which says the error and its words."""
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[-1] if lines else "the build failed"


def failure(report: dict[str, Any]) -> dict[str, Any]:
    """What failed of a model's build, as its document's row keeps it (``Book.documents``' ``failed``): the model as
    its report names it, its error, the last progress frame it reached (``progress.py``) and the error as the verbs
    tell it (``api.told_error``), by which a reader tells a mistake in the library's code from the model's."""
    from cad._engine.api import told_error

    return {"model": report.get("model"), "error": report.get("error"), "progress": report.get("progress"),
            "told": told_error(report)}


def busy(text: str) -> ParameterRefused:
    """A preview refused because a build of its script comes first."""
    return ParameterRefused(text, "busy", "change the value again once the build is done")


class Builds:
    """The builds of each script under way, from request to answer (``building``), by its canonical path or a
    worker's label: what a preview of the script waits behind (``under_way``). ``yield_to`` is told each one that
    begins."""

    def __init__(self, owner: Any = None) -> None:
        self.owner = owner
        self.lock = threading.Lock()
        self.counts: dict[str, int] = {}

    @contextlib.contextmanager
    def building(self, key: str | None) -> Iterator[None]:
        if not key:
            yield
            return
        with self.lock:
            self.counts[key] = self.counts.get(key, 0) + 1
        previewing = getattr(self.owner, "previewing", None)
        if previewing is not None:
            previewing.yield_to(key)
        try:
            yield
        finally:
            with self.lock:
                left = self.counts.get(key, 1) - 1
                if left > 0:
                    self.counts[key] = left
                else:
                    self.counts.pop(key, None)

    def under_way(self, *keys: str | None) -> bool:
        with self.lock:
            return any(key and self.counts.get(key) for key in keys)


# What starts a revision that is a build's own token, never a closure's key (hexadecimal).
_TOKEN = "t"


def revision(report: dict[str, Any], rows: Any = None) -> str:
    """A model document's revision: its closure's key with the parameters its document records, digested (the same
    code and the same record, the same revision, in any process), else a token of this build's own."""
    import hashlib

    key = (report.get("closure") or {}).get("key")
    if not key:
        return f"{_TOKEN}{secrets.token_hex(8)}"
    recorded = declared.record(rows) if isinstance(rows, list) else None
    if recorded is None:
        return str(key)
    return hashlib.sha256(f"{key}\n{recorded}".encode()).hexdigest()


def durable(recorded: Any) -> bool:
    """Whether a revision is a closure's key, the same in any process, never a build's own token."""
    return isinstance(recorded, str) and bool(recorded) and not recorded.startswith(_TOKEN)


def _version(xbf: str) -> str | None:
    """The state of the ``.xbf`` a build wrote, as its build left it (``ids.stamp``), or None where it is not there."""
    from cad._engine.ids import stamp

    try:
        return stamp(os.stat(xbf))
    except OSError:
        return None


class Book:
    """What a worker holds of each model document its builds made, by its id: its ``.xbf``, name and script, its
    generation (a token of its build's own, kept by a build of the same revision: nothing changed), the facts its
    build's delta compares, the rows of its parameters and where its last run ran (``LAST_RUN``)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.rows: dict[str, dict[str, Any]] = {}

    def built(self, reports: list[dict[str, Any]], request: dict[str, Any]) -> None:
        """A build's reports taken in: each model document's row made or kept, or marked with what failed
        (``failure``), its ``delta`` said in its report where its facts are known, and its parameters' rows taken out
        of the report (kept here alone)."""
        from cad._engine.delta import delta

        last = {key: request[key] for key in ("cwd", "env") if key in request}
        for root in reports:
            for report in [root, *(root.get("child_models") or {}).values()]:
                rows = report.pop("parameters", None)
                facts = report.pop("facts", None)
                ident, source = report.get("id"), report.get("source")
                if not report.get("ok"):
                    if ident or report is root:
                        self._failed(failure(report), ident, source)
                    continue
                if not ident or not source:
                    continue
                if not source.get("xbf"):
                    if facts is not None:
                        report["delta"] = delta(facts, None)
                    continue
                recorded = revision(report, rows)
                version = _version(source["xbf"])
                with self.lock:
                    old = self.rows.get(ident) or {}
                    if facts is None and old.get("revision") == recorded:
                        facts = old.get("facts")
                    same = bool(old) and old.get("revision") == recorded and durable(recorded)
                    self.rows[ident] = {"xbf": source["xbf"], "version": version, "name": source.get("name"),
                                        "script": source.get("script"),
                                        "generation": old["generation"] if same else secrets.token_hex(8),
                                        "revision": recorded, "facts": facts,
                                        "rows": rows if isinstance(rows, list) else None, LAST_RUN: last}
                if facts is not None:
                    report["delta"] = delta(facts, old.get("facts"))

    def _failed(self, said: dict[str, Any], ident: str | None, source: dict[str, Any] | None) -> None:
        """A failed report's model document marked ``said`` (``failure``), its ``.xbf`` still what its previous good
        build wrote; one this worker never built held from now on, its file as it is; every document where the report
        names none (the script itself failed)."""
        with self.lock:
            if not ident:
                for row in self.rows.values():
                    row["failed"] = said
                return
            row = self.rows.get(ident)
            if row is None and source and source.get("xbf"):
                row = self.rows[ident] = {"xbf": source["xbf"], "version": _version(source["xbf"]),
                                          "name": source.get("name"), "script": source.get("script"),
                                          "generation": secrets.token_hex(8), "revision": None, "facts": None,
                                          "rows": None}
            if row is not None:
                row["failed"] = said

    def failed(self, said: dict[str, Any], outputs: list[str]) -> None:
        """A build that answered no report failed (``failure``): each document whose ``.xbf`` ``outputs`` names marked
        ``said``, every one where it names none (the script itself failed)."""
        with self.lock:
            for row in self.rows.values():
                if not outputs or row["xbf"] in outputs:
                    row["failed"] = said

    def documents(self) -> dict[str, dict[str, Any]]:
        """Each document as ``state.json`` says it: ``{xbf, version, name, generation, failed}``, its ``version`` the
        state of the ``.xbf`` as its build left it (``ids.stamp``): another process's rewrite of the file is another;
        ``failed`` where its last run failed, what failed (``failure``), and the ``.xbf`` is its previous good
        build's; else None."""
        with self.lock:
            return {ident: {"xbf": row["xbf"], "version": row["version"], "name": row["name"],
                            "generation": row["generation"], "failed": row.get("failed")}
                    for ident, row in self.rows.items()}

    def parameters(self, ident: str | None = None) -> Any:
        """The parameters' rows of document ``ident`` (``{script, name, rows, generation}``, None for a document
        with none or none held); with no ``ident``, how many each document records."""
        with self.lock:
            if ident is None:
                return {key: len(row["rows"]) for key, row in self.rows.items() if row.get("rows")}
            row = self.rows.get(ident)
            if row is None or not isinstance(row.get("rows"), list):
                return None
            return {"script": row["script"], "name": row["name"], "rows": row["rows"], "generation": row["generation"]}

    def checked(self, ident: str, values: Any) -> tuple[dict[str, Any] | None, list, dict[str, Any]]:
        """A preview of ``ident`` at ``values`` checked: its rows, what the values change of them (``[]``: nothing,
        the document's own values) and where its last run ran. ``ParameterRefused`` for values that are no
        ``{name: number}``, a document this worker did not build or recorded no parameters of (``no_worker``), and
        for each refusal of ``parameters.changes`` and ``parameters.standing``."""
        if not isinstance(values, dict) or not all(isinstance(name, str) for name in values):
            raise ParameterRefused('a preview names its values: {name: number}', "not_a_number",
                                   "give each parameter a number")
        with self.lock:
            row = dict(self.rows.get(ident) or {})
        if not isinstance(row.get("rows"), list):
            raise ParameterRefused(f"{ident} has no live worker that recorded where its parameters are in the code",
                                   "no_worker", "run the model's script again, then change its parameters")
        found = declared.changes(row["rows"], values)
        if found:
            script = Path(str(found[0][0]["file"]))
            try:
                data = script.read_bytes()
            except OSError as error:
                raise ParameterRefused(f"{script} cannot be read ({error.strerror or error})", "script_changed",
                                       "run the script first, then change the parameters") from None
            declared.standing(data, [each for each, _value in found], script.name)
        return row, found, row.get(LAST_RUN) or {}
