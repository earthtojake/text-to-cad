"""The update's handshake between releases, frozen (``update_handshake.json``).

cad updates itself as a global install from 0.11.12 on, but the updaters of 0.10.0 to 0.11.11 are frozen on devices:
an update is release A's code running release B's, and B's reading what A wrote. Such an updater runs B's ``setup
--engine-update`` from the flat release folder it made (with ``CAD_UPDATE_PREPARE=1`` first, for an automatic
update) and reads its exit status (progress frames on its standard output are optional: it skips any line that is
none); its helper starts B's engine with the Python the ``current`` mirror's record names, by the daemon module's
name, asks it ``status`` and ``http``, stops it with ``stop`` (``drain``), and runs B's ``plugin --refresh``, whose
failure it only logs (B has no ``cad plugin``); B reads the ``current`` file, the installation records, the flat
release folders and the token those releases wrote. And across the update, what A's pages and a host's kept card
shell read of B's engine over HTTP (``http``): the page a tab is at (a document's, ``/p/<id>``; a tab of a release
before that address reloads at ``/<id>``, which B sends on to ``/p/<id>`` with its query, the browser keeping its
fragment), the CAD app's module a kept shell imports (``/app``), and what a page reloads on. A page of 0.11 and before reads ``GET /api/v1/server`` (the hand-over,
directly and through the CAD app's tunnel): ``release`` (the tab that followed the update reloads once it is
another), ``identityToken`` and then ``instance`` (any other tab sees another engine, stops, and reloads once another
start of it answers); a 404 there leaves the tab stuck, and B answers nothing else at that address. A page of this
release reads ``GET /api/server`` and the ``engine`` event of its event socket (``GET /api/events``, upgraded to a
WebSocket): the same three facts, and ``update``, whose ``state`` it follows while an update works.

And cad's own update from this release on (``update``), where release A, installed, starts release B's worker and
reads what it writes: A has the person's uv build the newest cad in its cache and say its release (``build``: the
last line, ``cad X.Y.Z``), then run B's worker from there by one line (``entry``, on the Python A names), handing it
one JSON argument (``told``); B writes the attempt's record, whose keys A's server, button and ``cad update`` read
(``record``, as A claims it: B adds its own beside them), and its phases (``phases``), on which A's commands wait or
leave. So every later release installs and runs on that Python in uv's cache, answers ``cad --version`` so, keeps
that module taking one JSON argument, and keeps writing that record. The two sides of it differ:

- The record is written by the newer release and read by the older. A key or a phase may be added; none that an
  installed release reads is removed or renamed. It cannot do without ``release``, ``at``, ``outcome``
  (``outcomes``), ``beat``, ``phase`` and ``from``; the others it reads where they are there.
- While B runs, A goes by its own clock and rules: how long without a beat before a server of the release being left
  starts again, and before the attempt is lost (``silent_seconds``); the variable B sets for every command it runs,
  so the server it starts on the way back is let through (``worker_env``); the lock both hold for the record
  (``lock``); and the lock B holds for its life (``alive``), by which A, from the release that added it, takes an
  attempt silent past ``lost`` (a computer asleep holds the beat back) for underway while it is held. A B that holds
  none is judged by its beat alone, as every A before that release judges every B: the lock only keeps an attempt
  underway, never ends one.
- ``told`` is written by the older release and read by the newer: here, what this release sends. A worker may use
  any key that every release still updating this way sends, and needs none of them (it can find each itself). A
  later release may stop sending a key where the workers after it do without. What can never be done is the
  reverse: a worker that needs a key some installed release does not send, since nothing shipped later adds it there.

This test fails when any of it changes: a change here is one made on purpose, for every release still
installed, never one made in passing. Change the golden file with it, and say in the change why releases before it
still update.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.python.support import viewer_service
from tests.python.support.paths import add_repo_path

add_repo_path("packages/cad/src")

GOLDEN = Path(__file__).with_name("update_handshake.json")


class Started(Exception):
    """What the patched ``Popen`` raises: nothing is started."""


def _flags(parser) -> list[str]:
    return sorted(option for action in parser._actions for option in action.option_strings)


def _ask(app, path: str, query=()) -> tuple[int, str, bytes]:
    """``app``'s answer to ``GET path``, in process: its status, its content type (its ``location`` for a redirect)
    and its body."""
    from cad._viewer.response import Captured, Request, Response
    from cad._viewer.url_norm import Query

    handler = Captured()
    app.handle(Request(raw_method="GET", path=path, query=Query(list(query)), headers={}, read_body=lambda: b""),
               Response(handler))
    said = handler.headers.get("location") if 300 <= handler.status < 400 else handler.headers.get("content-type")
    return handler.status, said or "", handler.wfile.getvalue()


# What a page of this release reads of its engine to follow an update and reload into the next release (the next
# release's engine answers them): the page's ``Workspace`` (``@cad/core``'s ``client/workspace.js``: ``engineOf``),
# its update button (``@cad/ui``'s ``useUpdate``) and the web page's ``useEngine``.
_ENGINE_KEYS = ("identityToken", "instance", "release", "update")


def http_surface() -> dict:
    """What a page or a kept card shell of one release reads of another release's engine over HTTP: an earlier
    release's (the hand-over, ``http_app.HANDOVER_ROUTE``, directly and through the CAD app's tunnel), and this
    release's (``GET /api/server`` and the ``engine`` event of its event socket, ``GET /api/events``, which its pages
    reload on); the
    page a tab is at, and the CAD app's module a kept shell imports."""
    import tempfile

    from cad._mcp import tunnel
    from cad._viewer.http_app import HANDOVER_ROUTE, Caller
    from tests.python.support.event_socket import EngineFixture

    fixture = EngineFixture()
    try:
        with tempfile.TemporaryDirectory() as dist:
            Path(dist, "index.html").write_text("<!doctype html><title>page</title>", encoding="utf-8")
            app = fixture.app
            app.dist_dir = dist
            handover = _ask(app, HANDOVER_ROUTE)
            server = _ask(app, "/api/server")
            ident = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab"
            page = _ask(app, f"/p/{ident}")
            earlier = _ask(app, f"/{ident}", [("token", "1.mac")])
            module = _ask(app, tunnel._APP_ROUTE)
            through = tunnel.ViewerTunnel(lambda: app, Caller(analytics=None, start=str(fixture.base)))
            tunneled = {route: through.serve(method="GET", url=f"http://cad.invalid{route}", headers={}, body=b"")["status"]
                        for route in (HANDOVER_ROUTE, "/api/server")}
        events = fixture.events()
        try:
            kind = dict((name.lower(), value) for name, value in events.headers).get("upgrade", "")
            event, data = events.next()
        finally:
            events.close()
    finally:
        fixture.close()
    # The CAD app's module is the route's whether or not this install has a build of it: never the page.
    routed = module[1].startswith("text/javascript") or (
        module[0] == 404 and json.loads(module[2]).get("error") == "this install has no CAD app build")
    said = json.loads(handover[2]) if handover[0] == 200 else {}
    read = json.loads(server[2]) if server[0] == 200 else {}
    return {
        # Exactly what an earlier release's page reads to reload: nothing more is answered there.
        "handover": {"route": HANDOVER_ROUTE, "status": handover[0], "type": handover[1], "keys": sorted(said)},
        "server": {"route": "/api/server", "status": server[0], "type": server[1],
                   "keys": sorted(key for key in _ENGINE_KEYS if key in read)},
        "events": {"route": "/api/events", "upgrade": kind, "first": event,
                   "keys": sorted(key for key in _ENGINE_KEYS if key in data)},
        "tunnel": tunneled,
        "page": {"route": "/p/<id>", "status": page[0], "type": page[1]},
        "earlier_page": {"route": "/<id>?token=<link>", "status": earlier[0],
                         "location": earlier[1].replace(ident, "<id>").replace("1.mac", "<link>")},
        "app": {"route": tunnel._APP_ROUTE, "routed": routed},
    }


def surface() -> dict:
    """The handshake as this source tree has it."""
    from cad._compat.bridge import installations, releases
    from cad._compat.bridge import setup as setup_cli
    from cad._engine import client
    from cad._viewer import service
    from cad._state import folder as engine_state
    from cad._viewer.app import EngineApp

    # A server started by this release (``client.start``): its Python, these arguments, as the helper starts one.
    with mock.patch.object(subprocess, "Popen", side_effect=Started) as popen:
        try:
            client._spawn(None)
        except Started:
            pass
    started = popen.call_args.args[0]
    # Releases before this one also named their starter (``--starter <pid>``), which the service still takes and reads
    # no more: no part of the handshake. The frozen helpers start it by the bare line, which it takes as ever
    # (``test_the_daemon_starts_by_the_bare_line_the_frozen_helpers_run``).
    if "--starter" in started:
        at = started.index("--starter")
        started = started[:at] + started[at + 2:]

    # The engine's answers the helper reads.
    engine = service.Service()
    status: list[dict] = []
    engine.handle({"op": "status"}, status.append)
    stopped: list[dict] = []
    engine.handle({"op": "stop", "drain": True}, stopped.append)
    endpoint = EngineApp.endpoint(SimpleNamespace(server=SimpleNamespace(url="URL", port=1), token="TOKEN"))

    # What A writes and B reads.
    state = installations.state()
    root = Path(state.path(installations.FOLDER)).parent
    folder = releases.root() / "9.9.9"
    python, console = releases.base.interpreter(folder), releases.console(folder)
    python.parent.mkdir(parents=True, exist_ok=True)
    for path in (python, console):
        path.write_text("", encoding="utf-8")
    installations.register("9.9.9", (str(console), str(python), str(folder)))
    installations.point("9.9.9")
    record = json.loads((root / installations.FOLDER / "9.9.9.json").read_text(encoding="utf-8"))

    # cad's own update: what A runs of B and hands it, and the record's keys as A claims an attempt.
    from cad._update import newest as updates
    from cad._update import auto as auto_update
    from cad._state import file_lock

    install = auto_update.Global(Path("ENV"), "UV")
    line = auto_update.helper_command("9.9.9", now=1.0, version="0.0.1", record="RECORD", install=install, log="LOG")
    _said, claimed = auto_update._claim(release="9.9.9", wanted="9.9.9", version="0.0.1", automatic=True)
    for name in (auto_update.RECORD, auto_update.TRIED):
        (root / name).unlink(missing_ok=True)
    update = {
        "build": auto_update.from_cache("UV", auto_update.NEWEST, "cad", "--version"),
        "entry": auto_update.from_cache("UV", "cad==9.9.9", *line[:-1]),
        "told": sorted(json.loads(line[-1])),
        "record": sorted(claimed),
        "phases": ["repairing", "switching"],
        # What A reads of B's run beside the record's keys: the outcomes it knows, the variable B sets for every
        # command it runs (A's server, started by B on the way back, does not stand aside for it), the lock both hold
        # for the record, the lock B holds for its life (``alive``: its name by the attempt's ``at`` in
        # milliseconds), and how long A goes without a beat before a server of the release being left starts again
        # (``leaving``) and before it takes the attempt for lost, its life lock let go.
        "outcomes": sorted({"underway", *auto_update.ENDED}),
        "worker_env": auto_update.WORKER_ENV,
        "lock": file_lock.STATE_LOCK,
        "alive": auto_update.ALIVE,
        "silent_seconds": {"leaving": auto_update.LEAVING_SECONDS, "lost": auto_update.LOST_SECONDS},
        "notices": updates.ADDRESS,  # under the service's base: what ``apps/api`` keeps answering for A
    }
    return {
        "setup": {"command": "setup", "engine_update_flag": "--engine-update", "prepare_env": setup_cli.PREPARE_ENV,
                  "flags": _flags(setup_cli.build_parser())},
        "daemon": {"arguments": started[1:], "module": client.DAEMON_MODULE},
        "update": update,
        "http": http_surface(),
        "ops": {"status": sorted(key for key in ("ok", "pid", "prefix", "serving", "installation", "version")
                                 if key in status[0]),
                "stop_drain": stopped[0], "http": sorted(endpoint)},
        "files": {
            "current": installations.CURRENT,
            "current_bytes": (root / installations.CURRENT).read_bytes().decode("ascii"),
            "record": f"{installations.FOLDER}/<version>.json",
            "record_keys": sorted(record),
            "token": engine_state.TOKEN,
            "releases": releases.FOLDER,
            "release_marker": releases.MARKER,
            "release_schema": releases.SCHEMA,
            "release_command": console.relative_to(folder).as_posix(),
        },
    }


class UpdateHandshakeTest(unittest.TestCase):
    def test_the_handshake_between_releases_is_the_golden_one(self) -> None:
        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
        found = surface()
        # A release's command is bin/cad, and Scripts/cad.exe on Windows: both are frozen.
        command = golden["files"].pop("release_command")
        found["files"]["release_command"] = {"posix": found["files"]["release_command"], "nt": command["nt"]} \
            if os.name != "nt" else {"posix": command["posix"], "nt": found["files"]["release_command"]}
        golden["files"]["release_command"] = command
        self.assertEqual(found, golden, "the update's handshake between releases changed: see this module's "
                                        "docstring before changing update_handshake.json")


    def test_the_worker_beats_well_inside_what_an_installed_release_waits(self) -> None:
        """An installed release lets a server of the release being left start again once the worker has been silent
        for ``silent_seconds.leaving``, and takes the attempt for lost after ``silent_seconds.lost``: both are its
        own, on computers already. So every later worker beats at least twice within the shorter."""
        from cad._update import updater as auto_update_helper

        silent = json.loads(GOLDEN.read_text(encoding="utf-8"))["update"]["silent_seconds"]
        self.assertLessEqual(auto_update_helper.BEAT_SECONDS * 2, min(silent.values()))

    def test_the_daemon_starts_by_the_bare_line_the_frozen_helpers_run(self) -> None:
        """``python -P -m cad_server._internal.engine_daemon`` with nothing after it, as the helpers of 0.10.0 to
        0.11.11 start a release's engine: the service takes it, and the starter earlier releases' clients name is
        taken beside it, its start no update either way."""
        from cad._viewer import service

        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["daemon"]
        self.assertEqual(golden["arguments"], ["-P", "-m", golden["module"]], "the bare line, frozen")
        for argv in ([], ["--starter", "4242"]):
            with self.subTest(argv=argv), mock.patch.object(service, "_check") as check, \
                    mock.patch.object(service, "_leaving", return_value=False), \
                    mock.patch.object(service, "lock", return_value=None):  # another is up: it leaves, 0
                self.assertEqual(service.main(argv), 0)
            check.assert_not_called()


def setUpModule() -> None:
    viewer_service.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
