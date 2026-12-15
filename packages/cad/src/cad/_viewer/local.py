"""A computer's backend of the API (``cad._service.backend``): what the API's handlers are answered from on this
computer, of its files (``Backend``, over the viewer service's router, ``http_app.CadApp``, which holds what a
computer's service keeps: the engine's server, the library, the projects, the watcher).

Its parts: who asks (``Who``: one person, held to the ``Host`` check), who the service is (``Server``), its documents
(``Documents``: a file's, by its id), its pieces (``Pieces``), the home, the settings (``Settings``: this
computer's), the events and the pages; and the features a computer has: its own actions (``Computer``), its apps
(``OpenIn``), projects (``Projects``), cad's update (``Update``), a person's feedback sent on (``Feedback``)
and, where usage is counted, ``Usage``. It has no account and runs no tasks."""

from __future__ import annotations

import hashlib
import os
import stat
import sys
from contextlib import contextmanager
from pathlib import Path

from cad._documents import of
from cad._engine.ids import canonical
from cad._service import app as service
from cad._service import wire
from cad._service.backend import Bytes, Held, Listed
from cad._service.wire import ApiError, send_json
from cad._state.folder import stamp

from . import derived, exporting, making
from .backend import absolute_path
from .content_types import content_type_for_path
from .kinds import file_kind
from .scanner import node_basename, to_posix_path

__all__ = ["Backend", "HINTS", "PREVIEW_MARK", "Pieces"]

# What marks the id of a preview: ``<its document's id>~preview-<token>``.
PREVIEW_MARK = "~preview-"

# What to do, said with a failure this computer's service answers by its status (``Server.failed``).
HINTS = {404: "check the path or id", 500: "this is a bug in cad's viewer: report it with the error"}


class Pieces:
    """What pages draw of this computer's documents, and a document written as another format
    (``backend.Pieces``): the pieces this install's reader keeps (``store``: a ``derived.Store``, once a read asks
    for it), the jobs that make what it lacks of a document (``maker``: a ``making.Maker``, once a read asks for
    one), the picture the cache keeps of each file and the exports kept there (``exporting``). A document's
    ``handle`` is its file's path. What follows from a page showing a document is the viewer service's
    (``CadApp._shown``)."""

    answer_bytes = derived.ANSWER_BYTES

    def __init__(self, app) -> None:
        self.app = app
        self.store: derived.Store | None = None
        self.maker: making.Maker | None = None

    def kept(self) -> derived.Store:
        if self.store is None:
            self.store = derived.Store()
        return self.store

    def view(self, held: Held, version: str) -> tuple[derived.Store, making.Asked]:
        if self.maker is None:
            self.maker = making.Maker()
        current = held.version
        if of(held.kind).whole():  # its pieces are of every file it reads: the version its listing says now
            try:
                current = of(held.kind).files(str(held.handle)).version
            except FileNotFoundError:
                current = None
        return self.kept(), making.Asked(self.maker, Path(held.handle), version, current)

    def shown(self, held: Held, structure: bytes | None) -> None:
        self.app._shown(held.id, held.handle, held.kind, held.version, structure)

    def picture(self, held: Held) -> bytes | None:
        """The picture the cache keeps of the file as it is now (``library.Notes.png``); a preview has none."""
        from cad._state.folder import file_version

        if PREVIEW_MARK in held.id:
            return None
        return self.app.notes.png(held.id, file_version(held.handle))

    def export(self, held: Held, format: str, version: str, saved: str) -> Bytes:  # noqa: A002 - the route's word
        path = Path(held.handle)
        sent_as = of(format).entry.mime  # the media type of the type it is written as, the registry's
        if of(held.kind).own(format):
            with _readable(held.handle):
                found = os.stat(path)
            if stamp(found) != version:
                raise exporting.Moved(stamp(found))
            return _Opened(wire.Stream(held.handle, sent_as, stamped=stamp), held.handle)
        # A preview's are kept beside the file it is written to, and go with it.
        with _readable(held.handle):
            kept, data = exporting.export(held.id, path, format, version,
                                          path.parent / exporting.EXPORTS if PREVIEW_MARK in held.id else None)
        if kept is None:
            return wire.Blob(data, sent_as, version,
                             f'"{hashlib.blake2b(data, digest_size=16).hexdigest()}"')
        return wire.Stream(kept, sent_as, version)


@contextmanager
def _readable(path: str):
    """What runs inside reads the file at ``path``: one another program holds, or this account may not read, is
    its person's to free, refused as the API refuses it (403, ``code`` ``unreadable``)."""
    from .http_app import _unreadable

    try:
        yield
    except PermissionError as error:
        refused = _unreadable(path, error)
        if refused is None:
            raise
        raise ApiError(refused[0], refused[1]["error"], refused[1]["hint"], code=refused[1]["code"]) from None


class _Opened:
    """A file's bytes streamed (``found``, a ``wire.Stream`` of the file at ``path``), one that cannot be opened
    refused as ``_readable`` refuses it."""

    def __init__(self, found: wire.Stream, path: str) -> None:
        self.found, self.path = found, path

    def send(self, response, headers=()) -> None:
        with _readable(self.path):
            self.found.send(response, headers)


class _Part:
    """A part of a computer's backend, over its viewer service's router (``app``)."""

    def __init__(self, app) -> None:
        self.app = app

    def offers(self) -> dict:
        """What a feature says of itself in ``GET /api/server``'s ``features``: nothing more than that it is here,
        but where a part says otherwise."""
        return {}


class Who(_Part):
    def guard(self, request, response) -> bool:
        return self.app._rejected_by_host_check(request, response)

    def admit(self, request, scope: str | None = None):
        """This computer's one person, or the MCP session whose request this is (``http_app.Caller``): the
        credential was asked before the router ran."""
        from .http_app import _CALLER

        return _CALLER.get()


class Server(_Part):
    @property
    def platform(self) -> str:
        return sys.platform if sys.platform in ("darwin", "win32") else "linux"

    def facts(self) -> dict:
        return self.app.engine_facts()

    def handover(self) -> dict:
        return self.app.handover()

    def failed(self, error: Exception) -> ApiError:
        """Counted as a crash where it is one (a bad request is the caller's; a mistake in our code is a crash),
        and said whole: the one person it is said to is the one whose computer it failed on."""
        self.app._crashed(error, bugs_only=True)
        status = 404 if isinstance(error, FileNotFoundError) else 500
        return ApiError(status, str(error) or type(error).__name__, HINTS[status])


class Documents(_Part):
    """This computer's documents: each a file, known by its id once the viewer service was named it. One that is
    none is the viewer service's 404 (``CadApp._document_path``), with the path of the file it was where known."""

    def find(self, request, ident: str) -> Held:
        return self.app._held(ident)

    def mine(self, asker, ident: str, gone: bool = False) -> Held:
        """Every document here is its one person's. ``gone``: the file the id named while that is gone, as the
        library or a build still names it."""
        app = self.app
        if not gone or app._file_of(ident) is not None:
            return app._held(ident)
        path = app._named(ident)
        if path is None:
            app._document_path(ident)  # its 404
        return Held(ident, file_kind(path), node_basename(path), None, handle=path)

    def listing(self, held: Held, request=None, given: str | None = None) -> Listed:
        """The files of the document now (``document_files.listing``: its 404 once its file is gone), its type's
        facts, its parameters where a live worker holds the model (what a preview builds at, each with whether a
        preview may set it), and what this computer knows of it (``local``: its ``path`` and the ``project`` it is
        in, by the path a page named it by, ``given``, where it was read by one). A preview is its one file."""
        from .document_files import entries

        app = self.app
        found = app._listing(held.id, held.handle, held.kind)
        if PREVIEW_MARK in held.id:
            return Listed(found.version, entries(found))
        if given is None and request is not None and request.path == "/api/documents":
            given = request.query.get("path")
        live = app._live_model(held.id)
        reached = app._reached(absolute_path(given) if given else None, held.id)
        return Listed(found.version, entries(found), found.facts or None,
                      live["parameters"] if live is not None else None,
                      {"local": {"path": to_posix_path(held.handle),
                                 "project": app._project_of(reached, canonical(held.handle))}})

    def open(self, held: Held, name: str) -> Bytes | None:
        """The file the listing names ``name``, streamed, a range answered as every file is, its ``etag`` naming
        the bytes themselves: the path opened is the listing's own. A read of the document's own file says a page
        shows it. A file this account may not read is a 403 (``code`` ``unreadable``)."""
        from .document_files import file_of

        app = self.app
        where = file_of(app._listing(held.id, held.handle, held.kind), name)
        try:
            found = os.stat(where) if where is not None else None
        except OSError:
            found = None
        if found is None or not stat.S_ISREG(found.st_mode):
            return None
        if os.path.normcase(os.path.abspath(where)) == os.path.normcase(os.path.abspath(held.handle)):
            app._shown(held.id, held.handle, held.kind, stamp(found))
        return _Opened(wire.Stream(where, content_type_for_path(where), stamped=stamp), where)

    def delete(self, asker, held: Held) -> None:
        """The file deleted from this computer's disk, with what cad keeps of it (``home.delete``); every page's
        socket says each place as it is now."""
        from .home import NotListed, delete

        app = self.app
        try:
            delete(app, held.id, held.handle, app._reached_by.get(held.id))
        except NotListed:
            raise ApiError(403, f"{held.name} is not a file the home lists: it is not deleted from here",
                           "open it in the viewer first, or delete the file where it is", code="not_listed") from None
        except OSError as error:
            why = error.strerror or type(error).__name__
            raise ApiError(403, f"{to_posix_path(held.handle)} cannot be deleted: {why[:1].lower()}{why[1:]}",
                           "close the program that holds it, or check that this account may change its folder",
                           code="undeletable") from None
        app.watcher.refresh_home()


class Home(_Part):
    def read(self, asker, request, place: str, words: str) -> dict:
        return self.app.home_read(place, words)

    def star(self, asker, held: Held, on: bool, request) -> dict:
        self.app.library.pin(held.handle, on)
        return self._row(held)

    def opened(self, asker, held: Held, request) -> dict:
        """Its library entry, made where it had none, and counted, and its picture asked for
        (``CadApp._shown``)."""
        app = self.app
        app.library.opened(held.handle, reached=app._reached_by.get(held.id))
        app._shown(held.id, held.handle, held.kind)
        if app.analytics is not None:
            from cad._viewer.live import LIVE

            if LIVE.holds(held.id):  # a model a live worker holds
                app.analytics.opened_document(held.id)
            else:
                app.analytics.opened(held.handle)
        return self._row(held)

    def picture(self, asker, held: Held, png: bytes, version: str, request) -> dict:
        from cad._state.folder import file_version

        if version == file_version(held.handle):  # a picture of other bytes than the file's now is none of it
            self.app.notes.picture(held.handle, png, version)
        return self._row(held)

    def _row(self, held: Held) -> dict:
        """The document's row as it is now; every page's socket says its place as it is now."""
        from cad._state.library import reaching

        from .home import row_of

        app = self.app
        app.watcher.refresh_home()
        entry = app.library.read()["files"].get(held.id) or {}
        reached = reaching(entry.get("reached"), held.handle) or app._reached_by.get(held.id)
        return row_of(app, held.id, held.handle, entry=entry, reached=reached)[0]


class Settings(_Part):
    def read(self, asker) -> dict:
        return self.app.settings()

    def change(self, asker, change: wire.SettingsChange) -> dict:
        """The sections kept, each by its own module; the usage stats' share is the recorder's to keep as it
        answers (``CadApp.settings``). Every page's socket says the settings as they are now."""
        from cad._share import sharing
        from cad._state import background, community, grid, language, navigation, theme
        from cad._update import notices
        from cad._viewer import whats_new

        payload, switches = change.sections, change.switches
        if change.mode is not None:
            theme.change({"mode": change.mode})
        if "auto_update" in switches:
            from cad._update import auto as auto_update

            auto_update.change(switches["auto_update"])
        if "share" in switches:
            sharing.change({"set": "on" if switches["share"] else "off"})
        for name, module in (("background", background), ("community", community), ("language", language),
                             ("navigation", navigation), ("grid", grid), ("whats_new", whats_new)):
            if name in payload:
                module.change(payload[name])
        if "notices" in payload:
            notices.dismiss(payload["notices"])
        answer = self.app.settings(change.telemetry)
        self.app.watcher.refresh()
        return answer


class Events(_Part):
    def socket(self, asker, request, response) -> None:
        """One page's event socket, on the listener's own connection (``http_app._EventSocket``): what the page
        names is watched while it is open (law 18), and a browser page's socket counts as a page in view (the
        watcher's ``pages``). It ends -- closed with a status that says why -- when the page closes it, the viewer
        service stops (1001) or the page token it was admitted under is replaced (1008: ``Response.stands``)."""
        from .http_app import _EventSocket

        if not response.streams:
            raise wire.no_socket()
        socket = response.upgrade(request.header("sec-websocket-key"))
        if socket is not None:
            _EventSocket(self.app, socket).serve()


class Pages(_Part):
    def answer(self, request, response) -> None:
        self.app._page_routes(request, response)


class Computer(_Part):
    def offers(self) -> dict[str, bool]:
        app = self.app
        return {"pick": app.pick, "pickAny": app.pick_any, "reveal": app.reveal, "link": app.issue_link is not None}

    def by_path(self, path: str) -> Held:
        from .http_app import _CAD_EXTENSIONS
        from .scanner import is_document_file

        app = self.app
        given = absolute_path(path)
        if file_kind(given) is None or not is_document_file(given):
            raise ApiError(400, f"CAD opens {_CAD_EXTENSIONS} files; {node_basename(given)} is not one.",
                           "name a CAD file by its absolute path")
        if not os.path.isfile(given):
            raise ApiError(404, f"no CAD file at {to_posix_path(given)}", "name a file that exists, by its absolute path")
        return app._held(app.remember(given))

    def reveal(self, request, response) -> None:
        self.app._reveal(request, response)

    def pick(self, request, response) -> None:
        self.app._handle_pick(request, response)

    def clipboard(self, request, response) -> None:
        self.app._clipboard(request, response)

    def link(self, request, response) -> None:
        if self.app.issue_link is None:  # a router no page of a browser's is served by: it has no link to give
            raise service.no_route(request.path)
        send_json(response, 200, self.app.issue_link())


class OpenIn(_Part):
    def apps(self, request, response) -> None:
        send_json(response, 200, self.app.open_in(request.query.get("id")))

    def open(self, request, response) -> None:
        self.app._open_with(request, response)


class Projects(_Part):
    def add(self, request, response) -> None:
        self.app._open_project(request, response)

    def remove(self, request, response, ident: str) -> None:
        self.app._remove_project(response, ident)


class Previews(_Part):
    def preview(self, held: Held, values: dict, page: str) -> dict:
        """Built in the live worker that holds the model's build and held for that page alone (the engine's
        ``parameters.Previewing``), never written anywhere: ``{"preview": <its read> + {"values", "basis",
        "seconds", "memo"}}`` -- ``basis`` the version of the document it was built from --, ``{"preview": null}``
        for values that are the document's, or ``{"superseded": true}`` for a request a newer one replaced.
        Refused as the engine refuses it, each with its ``code``, the parameter's ``reason`` for ``not_writable``
        and a failed build's whole words (``detail``); a document the engine does not hold is a 404."""
        from cad._engine.parameters import ParameterRefused

        app = self.app
        if PREVIEW_MARK in held.id:
            raise ApiError(404, f"{held.id} is a preview: none is built of one", "preview its document")
        try:
            built = app.preview_parameters(held.id, values, page)
            if built.get("superseded"):
                return {"superseded": True}
            made = built.get("preview")
            if made is None:
                return {"preview": None}
            return {"preview": {**app.read_document(made["id"]), "values": made.get("values"),
                                "basis": app._listing(held.id, held.handle, held.kind).version,
                                "seconds": made.get("seconds"), "memo": made.get("memo")}}
        except ParameterRefused as refused:
            extra = {"code": refused.code}
            if refused.code == "not_writable":
                extra["reason"] = refused.reason
            if isinstance(getattr(refused, "detail", None), str):
                extra["detail"] = refused.detail
            raise ApiError(wire.PARAMETER_STATUS.get(str(refused.code), 409), str(refused),
                           refused.hint or "run the model's script again", **extra) from None
        except ValueError as error:
            if type(error).__name__ != "NotHeld":  # the engine's, for a document it does not hold
                raise
            raise ApiError(404, str(error), "run the model's script again") from None


class Update(_Part):
    def run(self, request, response) -> None:
        send_json(response, *self.app._update(request))


class Usage(_Part):
    def activity(self, request, response) -> None:
        self.app._activity(request, response)


class Feedback(_Part):
    """A person's report, sent on to ours, or to ``CAD_API_URL``'s API (``cad._state.services``): whoever this
    computer's service admits may send one."""

    @property
    def address(self) -> str:
        from cad._state.services import api_url

        return api_url()

    @property
    def seconds(self) -> float:
        from cad._service.feedback import SCREENSHOTS_TIMEOUT_SECONDS

        return SCREENSHOTS_TIMEOUT_SECONDS

    def sends(self, request) -> bool:
        return True

    def context(self, request) -> dict:
        """Where the report comes from (``source``: the browser page's, or the CAD app's, whose MCP session's
        requests this router serves as its ``Caller``: ``CadApp.consent_by``), the release this installation runs
        as, this computer's platform, and the agent app the asker's use is counted under (where it has a
        recorder, and one is detected)."""
        from cad._service.feedback import context
        from cad._telemetry.recorder import installation_version, platform_name

        app = self.app
        return context(source=app.consent_by, version=installation_version(), platform=platform_name(),
                       app=app.analytics.app() if app.analytics is not None else None)


class Backend:
    """A computer's backend (the module), over its viewer service's router (``app``)."""

    account = None
    tasks = None

    def __init__(self, app) -> None:
        self.app = app
        self.who, self.server, self.documents = Who(app), Server(app), Documents(app)
        self.pieces = Pieces(app)
        self.home, self.settings, self.events, self.pages = Home(app), Settings(app), Events(app), Pages(app)
        self.computer, self.open_in, self.projects = Computer(app), OpenIn(app), Projects(app)
        self.update, self.feedback = Update(app), Feedback(app)
        self._previews, self._usage = Previews(app), Usage(app)

    @property
    def previews(self) -> Previews | None:
        """A model's previews, where a viewer service serves this router: its engine builds them."""
        return self._previews if self.app.server.preview_parameters is not None else None

    @property
    def usage(self) -> Usage | None:
        """Usage counted, where whoever asks has a recorder (the page's; an MCP session's own)."""
        return self._usage if self.app.analytics is not None else None
