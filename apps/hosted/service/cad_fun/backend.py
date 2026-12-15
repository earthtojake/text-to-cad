"""The hosted service's backend of the API (``cad.hosted``'s ``service``): what the API's handlers are answered from
here, of accounts' documents (``Backend``, over ``app.HostedApp``, which holds what the service keeps: the store, who
asks, the tasks, the limits).

Its parts: who asks (``Who``: an account's credential, held to its scopes and its limits; the sign-in and report
addresses answered before any route), who the service is (``Server``), its documents (``Documents``: an account's,
read by their owner and, where shared, by anyone), its pieces (``pieces.Pieces``), the home, the settings
(``Settings``: an account's), the events and the pages; and the features a deployment has: an account's documents
sent, committed and shared (``Account``), where it has the CAD functions CAD work as tasks (``Tasks``) and, where
it names the API they go to, a person's feedback sent on (``Feedback``). It is no
computer of the asker's: it has none of a computer's own actions, apps, projects, update or usage, and it
builds no previews.
"""

from __future__ import annotations

import sys
import traceback
from typing import Any

from cad.hosted import Held, Listed, content_type_for_path, wire

from . import documents, pieces, tasks
from .auth.basics import origin_of
from .storage import LINK_SECONDS, blob_key

__all__ = ["Backend"]


class _Part:
    """A part of the hosted backend, over the service's app (``app``)."""

    def __init__(self, app: Any) -> None:
        self.app = app

    def offers(self) -> dict:
        """What a feature says of itself in ``GET /api/server``'s ``features``: nothing more than that it is here,
        but where a part says otherwise."""
        return {}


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

    def failed(self, error: Exception) -> wire.ApiError:
        """A mistake of ours: logged whole, said by its kind alone (what a backend's error says, its resources'
        names, is not the caller's)."""
        if not isinstance(error, (ValueError, TypeError)):
            traceback.print_exception(type(error), error, error.__traceback__, file=sys.stderr)
        return wire.ApiError(500, f"the hosted service failed to answer ({type(error).__name__})",
                        "this is a bug in the hosted service: report it with the request")


class Documents(_Part):
    """An account's documents: each a record of the store, its handle. One that is none, or another account's, is
    the app's 404 (``HostedApp._absent``)."""

    def find(self, request, ident: str) -> Held:
        """Document ``ident`` as whoever asks may read it (``app._readable``: its refusals)."""
        from .app import held

        return held(*self.app._readable(request, ident))

    def mine(self, asker: Any, ident: str, gone: bool = False) -> Held:
        from .app import held

        return held(self.app._mine(asker, ident))

    def listing(self, found: Held, request) -> Listed:
        from .app import listed

        return listed(found.handle, origin_of(request) if found.owner else None)

    def open(self, found: Held, name: str) -> Any:
        """One of its files or of its source, by a short-lived link to the bytes (a ``307``, ``x-cad-version`` the
        file's version: the digest the link names, so the bytes it reads are that version); the bytes themselves
        where the app answers them so (``app.inline``)."""
        app, record = self.app, found.handle
        named = next((each for each in [*record["files"], *(record.get("source") or ())] if each["name"] == name),
                     None)
        if named is None:
            return None
        if app.inline is not None:
            return app.inline(blob_key(record["account"], named["version"]), content_type_for_path(name),
                              named["version"])
        return wire.Link(app.store.link(record["account"], named["version"], content_type_for_path(name),
                                        LINK_SECONDS), named["version"])

    def delete(self, asker: Any, found: Held) -> None:
        """The document gone, and with it its name and its link (a ``gone`` change in the account's feed, which a
        page watching it hears)."""
        try:
            self.app.store.delete(asker.account, found.id)
        except LookupError:
            raise self.app._absent(found.id) from None


class Home(_Part):
    """The account's home: its documents as rows (``app.row``). Starring is a change in the account's feed, which
    the home's places hear; when a document was opened is kept nowhere."""

    def read(self, asker: Any, request, place: str, words: str) -> dict[str, Any]:
        return self.app.home_read(asker, place, words, origin_of(request))

    def star(self, asker: Any, found: Held, on: bool, request) -> dict[str, Any]:
        record = found.handle
        if bool(record.get("starred")) != on:
            record = self.app._changed(asker, found.id, {"starred": on}, ["recents", "starred"])
        return self._row(record, request)

    def opened(self, asker: Any, found: Held, request) -> dict[str, Any]:
        """Its picture started where none is kept or being drawn, and its row brought up to what is kept
        (``pieces.shown``)."""
        record = found.handle
        if self.app.tasks is not None:
            record = pieces.shown(self.app.tasks, record, True)
        return self._row(record, request)

    def picture(self, asker: Any, found: Held, png: bytes, version: str, request) -> dict[str, Any]:
        """Kept nowhere: the service draws the picture of every kind it keeps itself, so no document here is of
        a kind a page pictures, and the API refuses a page's picture of any other before this is asked."""
        return self._row(found.handle, request)

    def _row(self, record: dict[str, Any], request) -> dict[str, Any]:
        from .app import row

        return row(record, origin_of(request))


class Settings(_Part):
    def read(self, asker: Any) -> dict[str, Any]:
        return self.app.preferences.read(asker.account)

    def change(self, asker: Any, change: wire.SettingsChange) -> dict[str, Any]:
        return self.app.preferences.change(asker.account, change)


class Events(_Part):
    def socket(self, asker, request, response) -> None:
        """A function's answer is one body, sent once: it upgrades nothing. The event socket is the WebSocket
        API's, its handshake held to the same gates and its messages read and answered by the same shapes
        (``event_socket.EventSocket``)."""
        raise wire.no_socket()


class Pages(_Part):
    def answer(self, request, response) -> None:
        """The page's addresses (``app.HostedApp.pages``), refused as the API refuses."""
        self.app.service.answered(response, lambda: self.app.pages(request, response))


class Account(_Part):
    def offers(self) -> dict:
        """The addresses a page of this service reaches the account at, each a path of this origin but the one a
        person writes to: the account's home, its own page, signing in and out, the account as the navbar shows it
        (``read``), the report form, the guide to connecting an agent and the page on installing one."""
        from . import page, reports
        from .auth.accounts import ABUSE_ADDRESS

        return {"home": page.HOME, "manage": "/account", "read": "/v1/account", "signin": "/signin",
                "signout": "/signout", "report": reports.PATH, "contact": ABUSE_ADDRESS,
                "guide": "/site/connect.json", "install": "/install"}

    def uploads(self, request, response) -> None:
        wire.send_json(response, 200, documents.uploads(self.app.store, self.app._asker(request).account,
                                                   wire.body(request, documents.BODY_LIMIT)))

    def commit(self, request, response) -> None:
        self.app._commit(request, response)

    def share(self, request, response, ident: str) -> None:
        wire.send_json(response, 200, self.app._share(request, ident))


class Feedback(_Part):
    """A person's report, sent on to the API the deployment names (``HostedApp.api``: its stack's ``ApiUrl``), so a
    stage's reports reach its own API and no other; an account's alone, as every route but a visitor's."""

    # Feedback is forwarded within the function's own time (29 s, as long as API Gateway waits for it), with room
    # to read the report and write the API's answer.
    seconds = 20

    @property
    def address(self) -> str:
        return self.app.api

    def sends(self, request) -> bool:
        """An account that may read: one ``HostedApp._asker`` admits with ``cad:read`` (it counts nothing here).
        A visitor of a shared document, and a request no one is known to send, are not offered it."""
        asker = self.app.who.ask(request) if request is not None else None
        return asker is not None and asker.suspended is None and "cad:read" in asker.scopes

    def context(self, request) -> dict[str, Any]:
        """Where the report comes from (``source``: the viewer's page, or the CAD app's through ``cad_http``:
        ``HostedApp.page_of``) and the release this deployment answers as. No platform and no agent app: the
        service is no computer of the asker's, and counts no app's use."""
        from cad.hosted import feedback

        return feedback.context(source=self.app.page_of, version=self.app.facts.release)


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
    previews = None  # the service builds no previews
    update = None
    usage = None

    def __init__(self, app: Any) -> None:
        self.app = app
        self.who, self.server, self.documents = Who(app), Server(app), Documents(app)
        self.pieces = pieces.Pieces(app)
        self.home, self.settings, self.events, self.pages = Home(app), Settings(app), Events(app), Pages(app)
        self.account = Account(app)
        self._tasks, self._feedback = Tasks(app), Feedback(app)

    @property
    def tasks(self) -> Tasks | None:
        """Tasks, where the deployment has the CAD functions."""
        return self._tasks if self.app.tasks is not None else None

    @property
    def feedback(self) -> Feedback | None:
        """A person's feedback, where the deployment names the API it goes to (``HostedApp.api``)."""
        return self._feedback if self.app.api else None
