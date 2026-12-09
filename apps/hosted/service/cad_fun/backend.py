"""The hosted service's backend of the API (``cad.hosted``'s ``service``): what the API's handlers are answered from
here, of accounts' documents (``Backend``, over ``app.HostedApp``, which holds what the service keeps: the store, who
asks, the tasks, the limits).

Its parts: who asks (``Who``: an account's credential, held to its scopes and its limits; the sign-in and report
addresses answered before any route), who the service is (``Server``), its documents (``Documents``: an account's,
read by their owner and, where shared, by anyone), its pieces (``pieces.Pieces``), the home, the settings
(``Settings``: an account's), the events and the pages; and the features a deployment has: an account's documents
sent, committed and shared (``Account``) and, where it has the CAD functions, CAD work as tasks (``Tasks``). It is no
computer of the asker's: it has none of a computer's own actions, apps, projects, fields, update or usage.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import PurePosixPath
from typing import Any

from cad.hosted import ApiError, Held, file_kind, send_json, wire

from . import documents, event_socket, pieces, tasks
from .auth.basics import origin_of

__all__ = ["Backend"]


class _Part:
    """A part of the hosted backend, over the service's app (``app``)."""

    def __init__(self, app: Any) -> None:
        self.app = app


class Who(_Part):
    def guard(self, request, response) -> bool:
        """The report form first (``reports.py``), then sign-in's routes (``auth.routes.Auth``)."""
        app = self.app
        if app.reports is not None and app.reports.answers(request, response):
            return True
        return app.auth is not None and app.auth.answers(request, response)

    def admit(self, request, scope: str | None = None) -> Any:
        return self.app._asker(request, scope)


class Server(_Part):
    platform = None  # the system it runs on is no computer of the asker's

    def facts(self) -> dict[str, Any]:
        """No update (null) and no notices: a deployment is what changes the service."""
        facts = self.app.facts
        return {"instance": facts.instance, "identityToken": facts.identity, "release": facts.release,
                "update": None, "notices": []}

    def handover(self) -> None:
        return None  # no page of an earlier release reads a deployment: its page is deployed with it

    def failed(self, error: Exception) -> ApiError:
        """A mistake of ours: logged whole, said by its kind alone (what a backend's error says, its resources'
        names, is not the caller's)."""
        if not isinstance(error, (ValueError, TypeError)):
            traceback.print_exception(type(error), error, error.__traceback__, file=sys.stderr)
        return ApiError(500, f"the hosted service failed to answer ({type(error).__name__})",
                        "this is a bug in the hosted service: report it with the request")


class Documents(_Part):
    def find(self, request, ident: str) -> Held:
        """Document ``ident`` as whoever asks may read it (``app._readable``: its refusals), its record its
        handle."""
        record, owner = self.app._readable(request, ident)
        own = record["files"][0]
        return Held(ident, file_kind(own["name"]), PurePosixPath(own["name"]).name, own["version"], owner, record)

    def read(self, request, response, ident: str) -> None:
        send_json(response, 200, self.app._read(request, ident))

    def file(self, request, response, ident: str) -> None:
        self.app._file(request, response, ident)

    def thumbnail(self, request, response, ident: str) -> None:
        pieces.picture(self.app, request, response, ident)

    def preview(self, request, response, ident: str) -> None:
        self.app._preview(request, ident)


class Home(_Part):
    def read(self, request, response) -> None:
        send_json(response, 200, self.app.home_read(self.app._asker(request), request.query.get("place"),
                                                    request.query.get("q") or "", origin_of(request)))

    def change(self, request, response) -> None:
        send_json(response, 200, self.app.home_change(request))


class Settings(_Part):
    def read(self, asker: Any) -> dict[str, Any]:
        return self.app.preferences.read(asker.account)

    def change(self, asker: Any, change: wire.SettingsChange) -> dict[str, Any]:
        return self.app.preferences.change(asker.account, change)


class Events(_Part):
    def answer(self, request, response) -> None:
        """The event socket is the WebSocket API's (``event_socket.py``): no upgrade here."""
        event_socket.not_upgraded(self.app._asker(request))


class Pages(_Part):
    def answer(self, request, response) -> None:
        """The page's addresses (``app.HostedApp.pages``), refused as the API refuses."""
        self.app.service.answered(response, lambda: self.app.pages(request, response))


class Account(_Part):
    def uploads(self, request, response) -> None:
        send_json(response, 200, documents.uploads(self.app.store, self.app._asker(request).account,
                                                   wire.body(request, documents.BODY_LIMIT)))

    def commit(self, request, response) -> None:
        self.app._commit(request, response)

    def delete(self, request, response, ident: str) -> None:
        send_json(response, 200, self.app._delete(request, ident))

    def share(self, request, response, ident: str) -> None:
        send_json(response, 200, self.app._share(request, ident))


class Tasks(_Part):
    """Builds and the command's verbs, as tasks (``tasks.py``)."""

    def start(self, request, response) -> None:
        tasks.start(self.app, request, response)

    def read(self, request, response, ident: str) -> None:
        tasks.read(self.app, request, response, ident)

    def cancel(self, request, response, ident: str) -> None:
        tasks.cancel(self.app, request, response, ident)


class Backend:
    """The hosted service's backend (the module), over its app."""

    computer = None
    open_in = None
    projects = None
    fields = None
    update = None
    usage = None

    def __init__(self, app: Any) -> None:
        self.app = app
        self.who, self.server, self.documents = Who(app), Server(app), Documents(app)
        self.pieces = pieces.Pieces(app)
        self.home, self.settings, self.events, self.pages = Home(app), Settings(app), Events(app), Pages(app)
        self.account = Account(app)
        self._tasks = Tasks(app)

    @property
    def tasks(self) -> Tasks | None:
        """Tasks, where the deployment has the CAD functions."""
        return self._tasks if self.app.tasks is not None else None
