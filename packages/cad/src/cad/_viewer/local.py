"""A computer's backend of the API (``cad._service.backend``): what the API's handlers are answered from on this
computer, of its files (``Backend``, over the viewer service's router, ``http_app.CadApp``, which holds what a
computer's service keeps: the engine's server, the library, the projects, the watcher).

Its parts: who asks (``Who``: one person, held to the ``Host`` check), who the service is (``Server``), its documents
(``Documents``: a file's, by its id), its pieces (``Pieces``), the home, the settings (``Settings``: this
computer's), the events and the pages; and the features a computer has: its own actions (``Computer``), its apps
(``OpenIn``), projects (``Projects``), a GSL model's field (``Fields``), cad's update (``Update``) and, where usage
is counted, ``Usage``. It has no account and runs no tasks."""

from __future__ import annotations

import hashlib
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from cad._documents import of
from cad._service import app as service
from cad._service import wire
from cad._service.backend import Bytes, Held
from cad._service.wire import ApiError, send_json
from cad._state.folder import stamp

from . import derived, exporting, making

__all__ = ["Backend", "HINTS", "Pieces"]

# What to do, said with a failure this computer's service answers by its status (``Server.failed``).
HINTS = {404: "check the path or id", 500: "this is a bug in cad's viewer: report it with the error"}


class Pieces:
    """What pages draw of this computer's documents, and a document written as another format
    (``backend.Pieces``): the pieces this install's reader keeps (``store``: a ``derived.Store``, once a read asks
    for it), the jobs that make what it lacks of a document (``maker``: a ``making.Maker``, once a read asks for
    one) and the exports kept in the cache (``exporting``). A document's ``handle`` is its file's path. ``shown``:
    what the viewer service does of a document a page shows (``CadApp._shown``)."""

    answer_bytes = derived.ANSWER_BYTES

    def __init__(self, shown: Callable[..., None]) -> None:
        self.store: derived.Store | None = None
        self.maker: making.Maker | None = None
        self._shown = shown

    def kept(self) -> derived.Store:
        if self.store is None:
            self.store = derived.Store()
        return self.store

    def view(self, held: Held, version: str) -> tuple[derived.Store, making.Asked]:
        if self.maker is None:
            self.maker = making.Maker()
        return self.kept(), making.Asked(self.maker, Path(held.handle), version, held.version)

    def shown(self, held: Held, structure: bytes | None) -> None:
        self._shown(held.id, held.handle, held.kind, held.version, structure)

    def export(self, held: Held, format: str, version: str, saved: str) -> Bytes:  # noqa: A002 - the route's word
        from .http_app import PREVIEW_MARK

        path = Path(held.handle)
        if of(held.kind).own(format):
            with _readable(held.handle):
                found = os.stat(path)
            if stamp(found) != version:
                raise exporting.Moved(stamp(found))
            return _Opened(wire.Stream(held.handle, exporting.TYPES[format], stamped=stamp), held.handle)
        # A preview's are kept beside the file it is written to, and go with it.
        with _readable(held.handle):
            kept, data = exporting.export(held.id, path, format, version,
                                          path.parent / exporting.EXPORTS if PREVIEW_MARK in held.id else None)
        if kept is None:
            return wire.Blob(data, exporting.TYPES[format], version,
                             f'"{hashlib.blake2b(data, digest_size=16).hexdigest()}"')
        return wire.Stream(kept, exporting.TYPES[format], version)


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
    def find(self, request, ident: str) -> Held:
        return self.app._held(ident)

    def read(self, request, response, ident: str) -> None:
        send_json(response, 200, self.app.read_document(ident))

    def file(self, request, response, ident: str) -> None:
        self.app._document_file(request, response, ident)

    def thumbnail(self, request, response, ident: str) -> None:
        self._no_preview(request, ident)
        self.app._thumbnail(response, ident)

    def preview(self, request, response, ident: str) -> None:
        self._no_preview(request, ident)
        self.app._preview_document(request, response, ident)

    @staticmethod
    def _no_preview(request, ident: str) -> None:
        """A preview is read, sent and exported as a document; it has no picture, no preview and no field."""
        from .http_app import PREVIEW_MARK

        if PREVIEW_MARK in ident:
            raise service.no_route(request.path)


class Home(_Part):
    def read(self, request, response) -> None:
        send_json(response, 200, self.app.home_read(request.query.get("place"), request.query.get("q") or ""))

    def change(self, request, response) -> None:
        send_json(response, 200, self.app._change_home(request))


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
    def answer(self, request, response) -> None:
        self.app._events(request, response)


class Pages(_Part):
    def answer(self, request, response) -> None:
        self.app._page_routes(request, response)


class Computer(_Part):
    def offers(self) -> dict[str, bool]:
        app = self.app
        return {"pick": app.pick, "pickAny": app.pick_any, "reveal": app.reveal, "link": app.issue_link is not None}

    def by_path(self, request, response) -> None:
        send_json(response, 200, self.app.read_document(path=request.query.get("path")))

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


class Fields(_Part):
    def read(self, request, response, ident: str) -> None:
        Documents._no_preview(request, ident)
        self.app._field(request, response, ident)

    def texture(self, request, response, ident: str, name: str) -> None:
        Documents._no_preview(request, ident)
        self.app._field_texture(request, response, ident, name)


class Update(_Part):
    def run(self, request, response) -> None:
        send_json(response, *self.app._update(request))


class Usage(_Part):
    def activity(self, request, response) -> None:
        self.app._activity(request, response)


class Backend:
    """A computer's backend (the module), over its viewer service's router (``app``)."""

    account = None
    tasks = None

    def __init__(self, app) -> None:
        self.app = app
        self.who, self.server, self.documents = Who(app), Server(app), Documents(app)
        self.pieces = Pieces(app._shown)
        self.home, self.settings, self.events, self.pages = Home(app), Settings(app), Events(app), Pages(app)
        self.computer, self.open_in, self.projects = Computer(app), OpenIn(app), Projects(app)
        self.fields, self.update = Fields(app), Update(app)
        self._usage = Usage(app)

    @property
    def usage(self) -> Usage | None:
        """Usage counted, where whoever asks has a recorder (the page's; an MCP session's own)."""
        return self._usage if self.app.analytics is not None else None
