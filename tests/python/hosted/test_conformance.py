"""One API, two services: a computer's viewer service and the hosted service asked the same things in process
(``conformance.Local``, ``conformance.Hosted``), and their answers held to each other.

Four parts:

* **what both answer alike** (``SameTest``): every route both have, by its status, its keys, its refusal's words, its
  405, the guard header and how the pieces a page draws are framed. A case asks both and compares what it saw, so
  a shape that drifts on one side fails here;
* **where they differ today** (``DIFFERENCES``): each difference named, with what is asked and what each service
  says. It is the whole list: a case above that finds another fails, and a row whose two answers have become one
  fails too (``DifferencesTest``), so the table only shrinks as the two become one service;
* **who may ask the hosted service** (``IdentityTest``): no credential (401), another account's and a credential
  without the scope (404, 403), a suspended account (403), a count past its limit (429), and what a visitor of a
  shared document reaches (``cad_fun.app.VISITOR``) and does not. A computer's service has one person; these hold
  the hosted side's gates wherever its routes are answered from;
* **what each backend implements** (``BackendsTest``): where a route's handler is written once
  (``cad._service.app``), each service's backend has every function the handler calls (``cad._service.backend``).
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import re
import struct
import uuid
import unittest
from dataclasses import dataclass
from typing import Any, Callable
from unittest import mock

from tests.python.hosted.conformance import NO_DOCUMENT, Answer, Hosted, Local

from cad._service import backend, wire
from cad._telemetry.recorder import installation_version, platform_name
from cad._viewer import derived, local, making
from cad_fun import backend as hosted_backend
from cad_fun import events as hosted_events
from cad_fun import pieces, tunnel
from cad_fun.app import OWNER_ONLY, VISITOR

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 16).decode()
STEP = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
GLB = b"glTF-and-more"
LATER, NONE = derived.LATER, None
_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

#: What a document's read, a row of the home, the server's facts and the settings hold on both services.
READ_KEYS = {"id", "kind", "name", "version", "files"}
#: And what its type says a page may ask of it, where it says any: the pieces made of it, the formats it is written as.
ASKED_KEYS = {"artifacts", "exports"}
ROW_KEYS = {"id", "kind", "name", "path", "project", "folder", "gone", "version", "size", "updated", "opened",
            "starred", "picture", "parts"}
SERVER_KEYS = {"instance", "identityToken", "release", "update", "notices", "platform", "features"}
SETTINGS_KEYS = {"background", "community", "grid", "language", "navigation", "theme", "telemetry", "auto_update",
                 "share", "whats_new", "notices"}
HOME_KEYS = {"place", "q", "rows", "recent", "projects", "truncated", "revision"}


def said(answered: Answer) -> tuple[int, Any]:
    """An answer of JSON as a case compares it: its status and what it says, each document's id spelled ``<id>``."""
    return answered.status, json.loads(_ID.sub("<id>", answered.body.decode("utf-8")))


def frames(answered: Answer, count: int) -> list:
    """An answer's pieces, in order: each its bytes, None where none is held, ``LATER`` where it says so."""
    assert answered.status == 200, answered
    assert answered.headers["content-type"] == "application/octet-stream", answered.headers
    found, at = [], 0
    for _ in range(count):
        (length,) = struct.unpack_from("<I", answered.body, at)
        at += 4
        if length == derived.NONE:
            found.append(NONE)
        elif length == derived.LATER:
            found.append(LATER)
        else:
            found.append(answered.body[at:at + length])
            at += length
    assert at == len(answered.body), (at, len(answered.body))
    return found


class Both(unittest.TestCase):
    """Both services, each with the same document: a STEP (``step``, by the service's name)."""

    maxDiff = None

    def setUp(self) -> None:
        self.local, self.hosted = Local(self), Hosted(self)
        self.services = (self.local, self.hosted)
        self.step = {service.name: service.document("bracket.step", STEP) for service in self.services}

    def same(self, ask: Callable[[Any], Any], expected: Any = None) -> Any:
        """What ``ask(service)`` saw of each service, held equal (and to ``expected``, where given): what it saw."""
        seen = {service.name: ask(service) for service in self.services}
        self.assertEqual(seen["local"], seen["hosted"], "the two services answer differently")
        if expected is not None:
            self.assertEqual(seen["local"], expected)
        return seen["local"]


class SameTest(Both):
    def test_who_the_service_is_has_the_same_keys(self) -> None:
        def ask(service):
            answered = service.call("GET", "/api/server")
            server = answered.json()
            features = server["features"]
            return (answered.status, answered.headers["cache-control"], set(server), set(features) <= {key for key, _of in wire.FEATURES.values()},
                    all(type(said) is dict for said in features.values()), server["update"], server["notices"])

        self.same(ask, (200, "no-store", SERVER_KEYS, True, True, None, []))

    def test_a_feature_is_named_exactly_where_its_routes_are_answered(self) -> None:
        wired = {feature: key for feature, (key, _of) in wire.FEATURES.items()}

        def ask(service):
            named = service.call("GET", "/api/server").json()["features"]
            return [feature for feature, (method, path) in _FEATURE_ROUTES.items()
                    if (said(service.call(method, path, body=b"{}" if method == "POST" else None))[1].get("code")
                        == "absent") == (wired[feature] in named)]

        self.same(ask, [])

    def test_a_route_that_does_not_take_the_method_says_which_it_takes(self) -> None:
        for method, path, allow, hint in (("DELETE", "/api/server", "GET, HEAD", "use GET"),
                                          ("POST", "/api/settings", "GET, PUT, HEAD", "use GET or PUT"),
                                          ("PUT", "/api/home", "GET, POST, HEAD", "use GET or POST"),
                                          ("POST", "/api/derived", "GET, HEAD", "use GET"),
                                          ("POST", "/api/events", "GET, HEAD", "use GET"),
                                          ("POST", "/api/documents/<id>/file", "GET, HEAD", "use GET"),
                                          ("POST", "/api/documents/<id>/thumbnail", "GET, HEAD", "use GET"),
                                          ("POST", "/api/documents/<id>/export", "GET, HEAD", "use GET"),
                                          ("GET", "/api/documents/<id>/preview", "POST", "use POST")):
            with self.subTest(method=method, path=path):
                def ask(service):
                    answered = service.call(method, path.replace("<id>", self.step[service.name].id))
                    return (*said(answered), answered.headers.get("allow"))

                self.same(ask, (405, {"error": f"{method} is not allowed on {path}", "hint": hint}, allow))

    def test_a_change_without_the_guard_header_is_refused_before_any_route(self) -> None:
        for method, path in (("POST", "/api/home"), ("PUT", "/api/settings"), ("DELETE", "/api/server"),
                             ("POST", "/api/nothing")):
            with self.subTest(method=method, path=path):
                self.same(lambda service: said(service.call(method, path, body=b"{}", guard=False)),
                          (403, {"error": f"missing x-cad-viewer header (cross-site {method} blocked)",
                                 "hint": "send 'x-cad-viewer: 1'"}))

    def test_no_route_is_the_one_404_that_names_the_apis_routes(self) -> None:
        hint = ("the API's routes are under /api/derived, /api/documents, /api/events, /api/feedback, /api/home, "
                "/api/local, /api/look/environment, /api/projects, /api/server, /api/settings, /api/tasks and "
                "/api/uploads")
        for path in ("/api/nothing", "/api", "/api/", "/api/local/nothing", "/api/tasks/a/b", "/api/server/more"):
            with self.subTest(path=path):
                self.same(lambda service: said(service.call("GET", path)),
                          (404, {"error": f"no route {path}", "hint": hint}))
        self.assertEqual(set(wire.FEATURES), {*_FEATURE_ROUTES, "previews"})  # a preview's route refuses by its own code
        self.same(lambda service: said(service.call("GET", f"/api/documents/{self.step[service.name].id}/nothing")),
                  (404, {"error": "no route /api/documents/<id>/nothing",
                         "hint": "a document's routes are GET and DELETE /api/documents/<id>, GET .../file, GET "
                                 ".../thumbnail, GET .../export, POST .../preview, POST .../share; GET "
                                 "/api/server says what this service does"}))

    def test_a_route_of_a_feature_the_service_lacks_is_the_one_refusal(self) -> None:
        for service, lacked in ((self.local, ("account", "tasks")), (self.hosted, ("computer", "projects"))):
            for feature in lacked:
                method, path = _FEATURE_ROUTES[feature]
                with self.subTest(service=service.name, feature=feature):
                    status, body = said(service.call(method, path, body=b"{}"))
                    self.assertEqual((status, body["error"], body["code"]),
                                     (501, f"{path} is not offered by this service", "absent"))
                    self.assertEqual(body["hint"], f"it is of {wire.FEATURES[feature][1]}, which this service has none of: "
                                                   "GET /api/server's features say what it does")
        # A method no route of the address takes is a 405 of the routes the service has, and the one refusal where
        # it has none of them.
        self.assertEqual(said(self.local.call("GET", "/api/projects"))[0], 405)
        self.assertEqual(said(self.hosted.call("GET", "/api/projects"))[1]["code"], "absent")

    def test_a_document_is_read_by_its_id_and_the_looks_environment_by_anyone(self) -> None:
        self.same(lambda service: said(service.call("GET", "/api/documents")),
                  (400, {"error": "a document is read by its id (GET /api/documents/<id>), or a computer's file by "
                                  "?path= its absolute path",
                         "hint": "fix the request as the error says"}))

        def environment(service):
            answered = service.call("GET", "/api/look/environment")
            return answered.status, answered.headers["content-type"], len(answered.body) > 1000

        self.same(environment, (200, "image/vnd.radiance", True))

    def test_a_request_that_is_wrong_is_a_400_in_the_same_words(self) -> None:
        ident = lambda service: self.step[service.name].id  # noqa: E731
        hint = "fix the request as the error says"
        many = [("kind", "mesh"), *(("id", f"part-{at}@x") for at in range(derived.IDS + 1))]
        cases: tuple[tuple[str, str, Any, bytes | None, str], ...] = (
            ("GET", "/api/home", None, None,
             "the home is read a place at a time: ?place=recents, starred, projects or project/<id>[/<path>]"),
            ("GET", "/api/home", {"place": "nowhere"}, None,
             "'nowhere' is no place of the home: name recents, starred, projects or project/<id>[/<path below its "
             "root>]"),
            ("GET", "/api/home", {"place": "projects", "q": "arm"}, None,
             "a search is of a place's documents: recents, starred or a project's folder"),
            ("POST", "/api/home", None, b"{}",
             'a change to the home is {"action": star | unstar | opened | picture, "id"}'),
            ("POST", "/api/home", None, b"[1]",
             'a change to the home is {"action": star | unstar | opened | picture, "id"}'),
            ("POST", "/api/home", None, b'{"action": "star", "id": "x"}', "'x' is not a document id"),
            ("POST", "/api/home", None, b'{"action": "star", "id": "%s", "more": 1}', "star takes id"),
            ("PUT", "/api/settings", None, b'{"nothing": 1}',
             'a settings change is {"background"?: {"mode"}, "community"?: {"donate"?, "discord"?}, "grid"?: '
             '{"show"}, "language"?: {"locale"}, "navigation"?: {"gizmo"}, "theme"?: {"mode"}, "telemetry"?: '
             '{"share"}, "auto_update"?: {"on"}, "share"?: {"on"}, "whats_new"?: {"seen"}, "notices"?: '
             '{"dismissed"}}'),
            ("PUT", "/api/settings", None, b'{"theme": {"mode": "sepia"}}',
             'a theme change is {"mode": one of system, light, dark}'),
            ("PUT", "/api/settings", None, b'{"share": {"on": "yes"}}', 'a share change is {"on": true or false}'),
            ("PUT", "/api/settings", None, b'{"auto_update": {"on": 1}}',
             'an auto_update change is {"on": true or false}'),
            ("PUT", "/api/settings", None, b'{"telemetry": {"share": "yes"}}',
             'a telemetry change is {"share": true or false}'),
            ("PUT", "/api/settings", None, b"{not json",
             "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"),
            ("GET", "/api/documents/%s/file", None, None,
             "a document's file is named by the name its read lists: ?name=<name>"),
            ("GET", "/api/derived", {"kind": "picture", "id": "x"}, None,
             "an artifact the viewer needs to draw the document is one of structure, mesh, elements, drawing, "
             "field, texture: " "'picture' is none"),
            ("GET", "/api/derived", {"id": "x"}, None,
             "an artifact the viewer needs to draw the document is one of structure, mesh, elements, drawing, "
             "field, texture: " "None is none"),
            ("GET", "/api/derived", many, None,
             f"a read of the artifacts the viewer needs to draw the document names up to {derived.IDS} of them"),
            ("GET", "/api/derived", {"kind": "mesh", "id": "x" * (derived.ID_LENGTH + 1)}, None,
             f"an artifact the viewer needs to draw the document is named by text of up to {derived.ID_LENGTH} "
             "characters"),
        )
        for method, path, query, body, error in cases:
            with self.subTest(method=method, path=path, query=None if query is many else query, body=body):
                def ask(service):
                    sent = body.replace(b"%s", ident(service).encode()) if body is not None else None
                    return said(service.call(method, path.replace("%s", ident(service)), query=query, body=sent))

                self.same(ask, (400, {"error": error, "hint": hint}))

    def test_a_body_over_the_ceiling_is_a_413_that_closes_the_connection(self) -> None:
        def ask(service):
            answered = service.call("PUT", "/api/settings", body=b"{" + b" " * 4096 + b"}")
            return (*said(answered), answered.headers.get("connection"))

        self.same(ask, (413, {"error": "the request's body is over 4096 bytes", "hint": "send less"}, "close"))

    # --- the home -------------------------------------------------------------------------------------------------

    def test_a_place_of_the_home_has_the_same_keys_and_a_project_that_is_none_is_a_404(self) -> None:
        for place in ("recents", "starred", "projects"):
            with self.subTest(place=place):
                def ask(service):
                    answered = service.call("GET", "/api/home", query={"place": place})
                    home = answered.json()
                    return (answered.status, set(home), home["place"], home["q"], home["projects"],
                            home["truncated"], isinstance(home["revision"], str))

                self.same(ask, (200, HOME_KEYS, place, None, [], False, True))
        self.same(lambda service: said(service.call("GET", "/api/home", query={"place": f"project/{NO_DOCUMENT}"})),
                  (404, {"error": "no project <id>", "hint": "GET /api/home?place=projects lists the projects"}))

    def test_a_change_to_the_home_answers_the_documents_row(self) -> None:
        def change(service, action: str, **more: Any) -> tuple[int, dict]:
            body = {"action": action, "id": self.step[service.name].id, **more}
            answered = service.call("POST", "/api/home", body=json.dumps(body).encode())
            return answered.status, answered.json()

        def row(service, action: str) -> tuple:
            status, answer = change(service, action)
            self.assertEqual(set(answer), {"row"})
            found = answer["row"]
            self.assertLessEqual(ROW_KEYS, set(found))
            self.assertEqual((found["id"], found["version"]),
                             (self.step[service.name].id, self.step[service.name].version))
            return (status, found["kind"], found["name"], found["project"], found["folder"], found["gone"],
                    found["size"], found["starred"], found["picture"], found["parts"])

        for action, starred in (("star", True), ("opened", True), ("unstar", False)):
            with self.subTest(action=action):
                self.same(lambda service: row(service, action),
                          (200, "step", "bracket.step", None, False, False, len(STEP), starred, None, None))
        # A starred document is listed in Starred and first in Recents, searched by its name's words.
        for service in self.services:
            change(service, "star")

        def listed(service) -> tuple:
            found = []
            for place, words in (("starred", ""), ("recents", ""), ("recents", "brack"), ("recents", "nothing")):
                home = service.call("GET", "/api/home", query={"place": place, "q": words}).json()
                found.append(([each["name"] for each in home["rows"] if each["name"] == "bracket.step"], home["q"],
                              home["revision"] is None))
            return tuple(found)

        self.same(listed, ((["bracket.step"], None, False), (["bracket.step"], None, False),
                           (["bracket.step"], "brack", True), ([], "nothing", True)))
        # A page's picture: the body's shape first, then the document, then what its type says. A page pictures a
        # board or a schematic alone: any other kind's picture is refused.
        wrong = "fix the request as the error says"
        for more, error in (({"png": PNG}, "a picture takes the version of the file it was drawn at: its x-cad-version"),
                            ({"png": PNG, "version": ""},
                             "a picture takes the version of the file it was drawn at: its x-cad-version"),
                            ({"png": "x", "version": "1"}, "the picture is not base64"),
                            ({"png": "eA==", "version": "1"}, "a picture is a PNG of at most 512 KiB")):
            with self.subTest(more=more):
                self.same(lambda service: change(service, "picture", **more), (400, {"error": error, "hint": wrong}))
        self.same(lambda service: said(service.call("POST", "/api/home", body=json.dumps(
            {"action": "picture", "id": NO_DOCUMENT, "png": PNG, "version": "1"}).encode()))[1]["error"],
            "no document <id> is here")
        self.same(lambda service: change(service, "picture", png=PNG, version="1"),
                  (400, {"error": "the viewer draws the picture of a step itself, when a page shows it",
                         "hint": "send the picture of a board or a schematic alone: the page's own reader draws "
                                 "those"}))

    # --- the settings ---------------------------------------------------------------------------------------------

    def test_the_settings_are_read_and_changed_alike(self) -> None:
        alike = ("background", "community", "grid", "language", "navigation", "theme", "telemetry", "auto_update",
                 "notices")

        def read(service) -> tuple:
            answered = service.call("GET", "/api/settings")
            settings = answered.json()
            return (answered.status, set(settings), {name: settings[name] for name in alike},
                    set(settings["whats_new"]))

        first = self.same(read)
        self.assertEqual(first[:2], (200, SETTINGS_KEYS))
        self.assertEqual(first[2], {"background": {"mode": "system"}, "community": {"donate": True, "discord": True},
                                    "grid": {"show": True}, "language": {"locale": None},
                                    "navigation": {"gizmo": "axes"}, "theme": {"mode": None}, "telemetry": None,
                                    "auto_update": None, "notices": {"dismissed": []}})
        self.assertEqual(first[3], {"seen", "release"})

        def change(service, body: dict) -> tuple:
            answered = service.call("PUT", "/api/settings", body=json.dumps(body).encode())
            settings = answered.json()
            return answered.status, set(settings), {name: settings[name] for name in alike if name in settings}

        changed = self.same(lambda service: change(service, {
            "theme": {"mode": "dark"}, "grid": {"show": False}, "community": {"discord": False},
            "background": {"mode": "dark"}, "notices": {"dismissed": ["a-notice"]}}))
        self.assertEqual(changed[2]["theme"], {"mode": "dark"})
        self.assertEqual(changed[2]["grid"], {"show": False})
        self.assertEqual(changed[2]["community"], {"donate": True, "discord": False})
        self.assertEqual(changed[2]["notices"], {"dismissed": ["a-notice"]})
        self.assertEqual(self.same(read)[2], changed[2], "kept: the next read says them")
        # What a service does not do is refused as a computer's refuses it where it cannot.
        self.same(lambda service: said(service.call("PUT", "/api/settings", body=b'{"auto_update": {"on": true}}')),
                  (409, {"error": "this cad does not update itself", "hint": "it is updated the way it was installed"}))
        self.same(lambda service: said(service.call("PUT", "/api/settings", body=b'{"telemetry": {"share": true}}')),
                  (409, {"error": "this viewer keeps no usage stats",
                         "hint": "change it in Settings on CAD's page in your browser"}))
        # A page puts back what it read: nothing changes.
        self.same(lambda service: change(service, {"theme": None, "telemetry": None, "auto_update": None})[2],
                  changed[2])

    # --- a document -----------------------------------------------------------------------------------------------

    def test_a_documents_read_names_its_files_and_one_that_is_none_is_a_404(self) -> None:
        def read(service) -> tuple:
            made = self.step[service.name]
            answered = service.call("GET", f"/api/documents/{made.id}")
            found = answered.json()
            self.assertLessEqual(READ_KEYS, set(found))
            self.assertEqual((found["id"], found["files"][0]["version"]), (made.id, made.version))
            return (answered.status, found["kind"], found["name"],
                    [(each["name"], each["size"], set(each)) for each in found["files"]],
                    isinstance(found["version"], str) and bool(found["version"]), "facts" in found,
                    "parameters" in found,
                    # What a page may ask of it is its type's to say, the pieces of its own file's version.
                    found["artifacts"] == {"kinds": ["structure", "mesh", "elements"], "version": made.version},
                    found["exports"])

        self.same(read, (200, "step", "bracket.step", [("bracket.step", len(STEP), {"name", "size", "version"})],
                         True, False, False, True,
                         {"formats": ["step", "stl", "threemf", "glb", "xbf"], "own": "step"}))
        for ident in (NO_DOCUMENT, "not-an-id"):
            for tail, query in (("", None), ("/file", {"name": "bracket.step"})):
                with self.subTest(ident=ident, tail=tail):
                    def ask(service):
                        status, body = said(service.call("GET", f"/api/documents/{ident}{tail}", query=query))
                        return status, set(body), body["error"]

                    named = "<id>" if ident == NO_DOCUMENT else ident
                    self.same(ask, (404, {"error", "hint"}, f"no document {named} is here"))

    def test_a_documents_file_is_its_bytes_at_the_version_its_read_lists(self) -> None:
        def ask(service):
            made = self.step[service.name]
            found = service.bytes_of(service.call("GET", f"/api/documents/{made.id}/file",
                                                  query={"name": "bracket.step"}))
            self.assertEqual(found.version, made.version)
            return found.data, found.content_type

        self.same(ask, (STEP, "model/step"))
        self.same(lambda service: said(service.call("GET", f"/api/documents/{self.step[service.name].id}/file",
                                                    query={"name": "other.step"})),
                  (404, {"error": "other.step is no file of document <id> now",
                         "hint": "read the files its read lists"}))

    def test_a_document_with_no_picture_says_so_and_one_that_is_none_is_no_document(self) -> None:
        self.same(lambda service: said(service.call("GET", f"/api/documents/{self.step[service.name].id}/thumbnail")),
                  (404, {"error": "no picture of <id>", "hint": "a document's picture is drawn when a page shows it"}))
        self.same(lambda service: _error(service.call("GET", f"/api/documents/{NO_DOCUMENT}/thumbnail")),
                  (404, "no document <id> is here"))

    def test_a_preview_is_checked_in_one_order_and_refused_in_one_sentence(self) -> None:
        xbf = {service.name: service.document("arm.xbf", b"an xbf no worker holds") for service in self.services}

        def preview(service, document, body: bytes) -> tuple[int, Any]:
            return said(service.call("POST", f"/api/documents/{document[service.name].id}/preview", body=body))

        asked = b'{"values": {}, "page": "p"}'
        # The body's shape first, whatever the document is.
        for body in (b'{"values": 1}', b"{}", b'{"values": {}, "page": "p", "more": 1}'):
            for document in (xbf, self.step):
                self.same(lambda service: preview(service, document, body),
                          (400, {"error": 'a preview is {"values": {name: number, ...}, "page": token}',
                                 "hint": "fix the request as the error says"}))
        # Then the document.
        self.same(lambda service: _error(service.call("POST", f"/api/documents/{NO_DOCUMENT}/preview", body=asked)),
                  (404, "no document <id> is here"))
        # Then what the backend does: a document no live worker holds is a 409 by its code on both, whatever
        # its kind.
        for document in (xbf, self.step):
            self.same(lambda service: preview(service, document, asked),
                      (409, {"error": "<id> has no live worker that recorded where its parameters are in the code",
                             "hint": "this service builds no previews: change the values in the model's script and "
                                     "build it again", "code": "no_worker"}))

    def test_a_document_deleted_is_gone(self) -> None:
        made = {service.name: service.document("old.step", STEP) for service in self.services}
        # A computer deletes a file its home lists, and no other: one it was only named is not its to delete.
        status, refused = said(self.local.call("DELETE", f"/api/documents/{made['local'].id}"))
        self.assertEqual((status, refused["code"]), (403, "not_listed"))
        self.assertTrue((self.local.folder / "files" / "old.step").exists())
        for service in self.services:  # a page opened it: the home lists it
            opened = json.dumps({"action": "opened", "id": made[service.name].id}).encode()
            self.assertEqual(service.call("POST", "/api/home", body=opened).status, 200)
        self.same(lambda service: said(service.call("DELETE", f"/api/documents/{made[service.name].id}")),
                  (200, {"id": "<id>", "gone": True}))
        self.same(lambda service: service.call("GET", f"/api/documents/{made[service.name].id}").status, 404)
        self.same(lambda service: _error(service.call("DELETE", f"/api/documents/{made[service.name].id}")),
                  (404, "no document <id> is here"))
        self.same(lambda service: said(service.call("DELETE", f"/api/documents/{self.step[service.name].id}",
                                                    guard=False))[0], 403)
        # On a computer the document is its file: the file is removed from the disk.
        self.assertFalse((self.local.folder / "files" / "old.step").exists())
        self.assertTrue((self.local.folder / "files" / "bracket.step").exists())

    def test_an_export_is_asked_and_refused_alike(self) -> None:
        def export(service, guard: bool = True, **query: str) -> Answer:
            return service.call("GET", f"/api/documents/{self.step[service.name].id}/export", query=query, guard=guard)

        self.same(lambda service: said(export(service, guard=False, format="stl")),
                  (403, {"error": "missing x-cad-viewer header (an export is asked by the viewer's page alone)",
                         "hint": "send 'x-cad-viewer: 1'"}))
        self.same(lambda service: said(export(service, format="dxf", version=self.step[service.name].version)),
                  (400, {"error": "a step is exported as step, stl, threemf, glb, xbf, not dxf",
                         "hint": "ask for one of those"}))
        self.same(lambda service: said(export(service, version=self.step[service.name].version)),
                  (400, {"error": "a step is exported as step, stl, threemf, glb, xbf, not nothing",
                         "hint": "ask for one of those"}))
        self.same(lambda service: said(export(service, format="stl")),
                  (400, {"error": "an export names the version of the file it is of: ?version=<version>",
                         "hint": "fix the request as the error says"}))

        def moved(service):
            status, body = said(export(service, format="step", version="another"))
            self.assertEqual(body.pop("version"), self.step[service.name].version)
            return status, body

        self.same(moved, (409, {"error": "bracket.step changed: it is no longer the version asked of",
                                "hint": "export it again from the version on screen", "code": "moved"}))

        # A document's own format is its own file, named to be saved.
        def own(service):
            found = service.bytes_of(export(service, format="step", version=self.step[service.name].version))
            self.assertEqual(found.version, self.step[service.name].version)
            return found.data, found.content_type, found.saved_as

        self.same(own, (STEP, "model/step", "attachment; filename=\"bracket.step\"; filename*=UTF-8''bracket.step"))

    # --- what a page draws ----------------------------------------------------------------------------------------

    def read(self, service, kind: str, names: list[str], document: Any = None, version: str | None = None) -> Answer:
        query = [("kind", kind), *(("id", name) for name in names)]
        if document is not None:
            query += [("doc", document.id), ("version", version or document.version)]
        return service.call("GET", "/api/derived", query=query)

    def test_pieces_no_one_holds_are_none_each_in_its_frame(self) -> None:
        names = ["step:0:bracket", "part@0.1-20", "other"]
        glb = {service.name: service.document("arm.glb", GLB) for service in self.services}
        for kind in derived.KINDS:
            with self.subTest(kind=kind):
                self.same(lambda service: frames(self.read(service, kind, names), 3), [NONE, NONE, NONE])
                self.same(lambda service: frames(self.read(service, kind, []), 0), [])
                # Of a document no page draws from pieces (a mesh file, which the page reads itself): none.
                self.same(lambda service: frames(self.read(service, kind, names, glb[service.name]), 3),
                          [NONE, NONE, NONE])

        def absent(service):
            status, body = said(self.read(service, "structure", ["x"], _Named(NO_DOCUMENT)))
            return status, set(body), body["error"]

        self.same(absent, (404, {"error", "hint"}, "no document <id> is here"))

    def test_a_piece_being_made_is_for_later_and_one_of_another_version_is_none(self) -> None:
        for service in self.services:
            service.making_slowly(self)

        def ask(service):
            made = self.step[service.name]
            names = [f"step:{made.version}:bracket", "step:0:other", "bracket"]
            return (frames(self.read(service, "structure", names, made), 3),
                    frames(self.read(service, "mesh", ["part@0.1-20", "part"], made), 2),
                    frames(self.read(service, "drawing", [f"dxf:{made.version}:bracket"], made), 1),
                    frames(self.read(service, "structure", names, made, version="0" * 64), 3))

        self.same(ask, ([LATER, NONE, NONE], [NONE, NONE], [NONE], [NONE, NONE, NONE]))

    def test_a_document_its_reader_refuses_is_a_422_in_the_readers_words(self) -> None:
        words = {"error": "cannot read bracket.step: it is no document", "hint": "fix the file, or build its model again"}
        for service in self.services:
            service.refused_by_its_reader(self.step[service.name], **words)

        def ask(service):
            made = self.step[service.name]
            return said(self.read(service, "structure", [f"step:{made.version}:bracket"], made))

        self.same(ask, (422, words))

    # --- the event socket -----------------------------------------------------------------------------------------

    def test_the_events_are_a_websocket_and_a_plain_read_says_so(self) -> None:
        def ask(service):
            answered = service.call("GET", "/api/events")
            return answered.status, set(answered.json()), answered.headers["upgrade"], answered.headers["connection"]

        self.same(ask, (426, {"error", "hint"}, "websocket", "Upgrade"))
        self.same(lambda service: said(service.call("GET", "/api/events"))[1],
                  {"error": "the events are a WebSocket: GET /api/events, upgraded",
                   "hint": "open it as a WebSocket of version 13 (RFC 6455); a proxy in front of the service must "
                           "pass the upgrade on"})

    def test_an_event_sockets_handshake_is_held_to_one_set_of_gates_in_one_order(self) -> None:
        upgrade = {"upgrade": "websocket", "connection": "Upgrade"}
        whole = {**upgrade, "sec-websocket-version": "13", "sec-websocket-key": base64.b64encode(b"k" * 16).decode()}

        def ask(headers: dict[str, str], query=()):
            return lambda service: said(service.call("GET", "/api/events", query=query, headers=headers))

        # The address names nothing, whatever else the handshake is.
        self.same(ask(upgrade, (("doc", "x"), ("home", "1"))),
                  (400, {"error": "the event socket names what it watches in its messages, not in doc, home",
                         "hint": 'send {"watch": {"documents": [...], "places": [...]}, "cursor": null} once it '
                                 "opens"}))
        # A browser's page of another origin opens none.
        self.same(ask({**whole, "origin": "https://elsewhere.example"}),
                  (403, {"error": "a page of https://elsewhere.example may not open this service's event socket",
                         "hint": "open it from the service's own page"}))
        # Then the RFC's handshake: the version spoken, a key.
        for headers, status, error in (
                (upgrade, 426, "this service speaks WebSocket version 13"),
                ({**upgrade, "sec-websocket-version": "13"}, 400, "Sec-WebSocket-Key is not 16 bytes in base64")):
            self.same(ask(headers), (status, {"error": error,
                                              "hint": "open it as a WebSocket of version 13 (RFC 6455)"}))
        # A handshake that is whole, on an answer that is one body (each service as this test calls it): no
        # connection to hand over. A computer's listener and the remote's WebSocket address upgrade it.
        self.same(ask(whole), (400, {"error": "an event socket needs a connection of its own",
                                     "hint": "read the documents' routes instead"}))

    def test_what_a_socket_is_told_is_read_and_checked_by_one_shape(self) -> None:
        self.assertEqual(wire.socket_said('{"keepalive": true}'), wire.Said(keepalive=True))
        self.assertEqual(wire.socket_said('{"watch": {"documents": ["a"]}, "cursor": "c"}'),
                         wire.Said(False, ("a",), (), "c"))
        for unread in ("no json", "[]", '{"watch": {"documents": "a"}}', '{"watch": {}, "more": 1}',
                       '{"watch": {"documents": [1]}}', '{"watch": {}, "cursor": 1}', None, b"bytes"):
            self.assertIsNone(wire.socket_said(unread), unread)
        self.assertEqual(wire.unread("c"), {"events": [], "cursor": "c",
                                            "refused": [{"kind": "watch", "error": wire.SOCKET_SAYS}]})
        # Both sockets name what they watch through the one check; the remote's reads a bounded number.
        ident = str(uuid.uuid4())
        named = wire.Names.of([ident, "nope", f"{ident}~preview-{'0' * 16}", ident], ["recents", "nowhere"], ["job"])
        self.assertEqual((named.documents, named.places), ((ident, f"{ident}~preview-{'0' * 16}"), ("recents",)))
        self.assertEqual([(each["kind"], each["name"]) for each in named.refused],
                         [("document", "nope"), ("place", "nowhere"), ("export", "job")])
        self.assertEqual(named.refused[2]["error"], "'job' is no export job of this service's")
        self.assertEqual(hosted_events.Names.of([ident, "nope"], ["recents"], ["job"]).refused,
                         named.refused[:1] + named.refused[2:])
        self.assertTrue(issubclass(hosted_events.Names, wire.Names))
        self.assertEqual(wire.Names.of([str(uuid.uuid4()) for _ in range(3)], [], most=2).refused[0]["error"][:38],
                         "one reader names at most 2 documents: ")


@dataclass(frozen=True)
class _Named:
    """A document a read names by ``id`` alone (one that is none)."""

    id: str
    version: str = "0"


# --- where the two differ -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Difference:
    """One thing the two services answer differently today: what is asked (``ask(case, service)``, of a ``Both``),
    what each says, and ``why``: what the difference is of, so the stage that takes it away knows what replaces it."""

    name: str
    ask: Callable[[Any, Any], Any]
    local: Any
    hosted: Any
    why: str


def _step(case, service):
    return case.step[service.name]


def _error(answered: Answer) -> tuple[int, str]:
    status, body = said(answered)
    return status, body["error"]


def _hint(answered: Answer) -> tuple[int, str]:
    status, body = said(answered)
    return status, body["hint"]


def _row(case, service) -> dict:
    body = json.dumps({"action": "opened", "id": _step(case, service).id}).encode()
    return service.call("POST", "/api/home", body=body).json()["row"]


def _failure(case, service) -> tuple[int, Any]:
    with service.settings_failing(RuntimeError("boom at /a/secret/place")), \
            contextlib.redirect_stderr(io.StringIO()):
        return said(service.call("GET", "/api/settings"))


#: A route of each feature a backend may have (``wire.FEATURES``).
_FEATURE_ROUTES = {"computer": ("POST", "/api/local/reveal"), "open_in": ("GET", "/api/local/open-in"),
                   "projects": ("POST", "/api/projects"),
                   "update": ("POST", "/api/local/update"), "usage": ("POST", "/api/local/activity"),
                   "account": ("POST", "/api/uploads"), "tasks": ("POST", "/api/tasks"),
                   "feedback": ("POST", "/api/feedback")}

DIFFERENCES: tuple[Difference, ...] = (
    # --- who the service is, and what it does here ---
    Difference("server: platform",
               lambda case, service: service.call("GET", "/api/server").json()["platform"] is None,
               local=False, hosted=True,
               why="a computer's file manager has a system; a deployment's is no computer of the asker's"),
    Difference("server: the features a backend has",
               lambda case, service: sorted(service.call("GET", "/api/server").json()["features"]),
               local=["computer", "feedback", "openIn", "projects", "update"],
               hosted=["account", "feedback", "tasks"],
               why="what each backend is, its feature members: a computer's own actions, apps, projects and "
                   "update; an account's documents and tasks; both a person's feedback, here where the stage names "
                   "its API. A route of one a backend lacks is the one refusal (``service.absent``), and a page "
                   "shows nothing of it"),
    # --- the route table ---
    Difference("a failure of the service's own",
               _failure,
               local=(500, {"error": "boom at /a/secret/place",
                            "hint": "this is a bug in cad's viewer: report it with the error"}),
               hosted=(500, {"error": "the hosted service failed to answer (RuntimeError)",
                             "hint": "this is a bug in the hosted service: report it with the request"}),
               why="two funnels: a computer's says the error to its one person; a deployment's names only its kind"),
    Difference("the hand-over to an earlier release's page",
               lambda case, service: service.call("GET", "/api/v1/server").status,
               local=200, hosted=404,
               why="a computer's alone today: three facts both services have"),
    Difference("feedback: what the service adds to a report",
               lambda case, service: service.call("GET", "/api/feedback").json(),
               local={"source": "viewer", "version": installation_version(), "platform": platform_name()},
               hosted={"source": "viewer", "version": "0.0.0-test"},
               why="a computer's release and system; a deployment's release alone, its system no computer of the "
                   "asker's. Neither names an agent app where no recorder counts the asker's use"),
    # --- the home ---
    Difference("home: what a row holds beside the common keys",
               lambda case, service: sorted(set(_row(case, service)) - ROW_KEYS),
               local=[], hosted=["location", "shared"],
               why="an account's document has a name in the account and a share"),
    Difference("home: a row's path",
               lambda case, service: _row(case, service)["path"].startswith("https://"),
               local=False, hosted=True,
               why="a file's path on a computer; a document's link on a remote"),
    Difference("home: when a row was opened",
               lambda case, service: _row(case, service)["opened"] is None,
               local=False, hosted=True,
               why="hosted keeps no time a document was opened"),
    # --- the settings ---
    Difference("settings: the share switch",
               lambda case, service: (service.call("GET", "/api/settings").json()["share"],
                                      said(service.call("PUT", "/api/settings", body=b'{"share": {"on": true}}'))[0]),
               local=({"on": True}, 200), hosted=(None, 409),
               why="a setting only a backend that shares to a remote has: whether it shares at all. The hosted "
                   "backend has no such section: it reads null, and a change is refused as of any section a "
                   "backend has none of (``wire.absent_setting``)"),
    # --- a document ---
    Difference("document: what a read holds beside the common keys",
               lambda case, service: sorted(set(_step(case, service).read) - READ_KEYS - ASKED_KEYS),
               local=["local"], hosted=["link", "location", "shared"],
               why="what a computer knows of it (its path, its project); what an account keeps of it"),
    Difference("document: a file's version",
               lambda case, service: len(_step(case, service).version) == 64,
               local=False, hosted=True,
               why="a file's stamp on a computer; its bytes' SHA-256 on a remote. A page compares, never parses"),
    Difference("document: what to do about one that is none",
               lambda case, service: (_hint(service.call("GET", f"/api/documents/{NO_DOCUMENT}")),
                                      _hint(service.call("POST", "/api/home", body=json.dumps(
                                          {"action": "star", "id": NO_DOCUMENT}).encode()))),
               local=((404, "open the file from where it is now, or run the model's script again"),) * 2,
               hosted=((404, "check its link, or sign in as the account that holds it"),) * 2,
               why="each backend's advice, the hint of its one refusal of a document that is none: on a computer "
                   "a file moved or a model not built; on a remote a link mistyped or another account's"),
    Difference("document: how a file's bytes are answered",
               lambda case, service: service.call("GET", f"/api/documents/{_step(case, service).id}/file",
                                                  query={"name": "bracket.step"}).status,
               local=200, hosted=307,
               why="a computer streams a file; a function answers a link to its bytes"),
    Difference("document: how an export's bytes are answered",
               lambda case, service: service.call(
                   "GET", f"/api/documents/{_step(case, service).id}/export", guard=True,
                   query={"format": "step", "version": _step(case, service).version}).status,
               local=200, hosted=307,
               why="a computer streams a file; a function answers a link to its bytes"),
)


class DifferencesTest(Both):
    def xbf(self, service):
        return service.document("arm.xbf", b"an xbf no worker holds")

    def test_each_known_difference_is_one_still_and_says_what_it_did(self) -> None:
        self.assertEqual(len({row.name for row in DIFFERENCES}), len(DIFFERENCES), "a difference is named once")
        for row in DIFFERENCES:
            with self.subTest(difference=row.name):
                self.assertNotEqual(row.local, row.hosted, "no difference: this row is to be deleted")
                self.assertTrue(row.why)
                self.assertEqual(row.ask(self, self.local), row.local, "the local service answers otherwise now")
                self.assertEqual(row.ask(self, self.hosted), row.hosted, "the hosted service answers otherwise now")


# --- who may ask the hosted service -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Route:
    """One route of the hosted API as a case asks it: ``path`` with ``<id>`` for the document's, its ``query`` (with
    ``<id>`` and ``<version>`` likewise), a ``body``, whether it is ``of`` a document, what its owner is answered
    (``owner``) and the ``scope`` a credential needs for it (by default ``cad:build`` to change something, ``cad:read``
    to read)."""

    method: str
    path: str
    owner: int
    query: tuple[tuple[str, str], ...] = ()
    body: bytes | None = None
    of: bool = True
    guard: bool | None = None
    scope: str | None = None

    @property
    def needs(self) -> str:
        return self.scope or ("cad:read" if self.method == "GET" else "cad:build")

    @property
    def named(self) -> tuple[str, str]:
        return self.method, self.path


READS = (
    Route("GET", "/api/documents/<id>", 200),
    Route("GET", "/api/documents/<id>/file", 307, (("name", "bracket.step"),)),
    Route("GET", "/api/documents/<id>/thumbnail", 404),
    Route("GET", "/api/documents/<id>/export", 307, (("format", "step"), ("version", "<version>")), guard=True),
    Route("GET", "/api/derived", 200, (("kind", "structure"), ("id", "x"), ("doc", "<id>"))),
)
#: What only the account's own credential reaches.
OWN = (
    Route("GET", "/api/home", 200, (("place", "recents"),), of=False),
    Route("GET", "/api/settings", 200, of=False),
    Route("GET", "/api/feedback", 200, of=False),
    Route("GET", "/api/events", 426, of=False),
    Route("GET", "/api/derived", 200, (("kind", "structure"), ("id", "x")), of=False),
    Route("GET", f"/api/tasks/{NO_DOCUMENT}", 404, of=False),
)
CHANGES = (
    Route("POST", "/api/home", 200, body=b'{"action": "star", "id": "<id>"}'),
    Route("POST", "/api/documents/<id>/share", 200, body=b'{"shared": true}'),
    Route("POST", "/api/documents/<id>/preview", 409, body=b'{"values": {}, "page": "p"}'),
    Route("PUT", "/api/settings", 200, body=b"{}", of=False),
    # Feedback is sent by whoever reads: a report that is none is refused before anything is forwarded.
    Route("POST", "/api/feedback", 400, body=b"{}", of=False, scope="cad:read"),
    Route("POST", "/api/uploads", 400, body=b"{}", of=False),
    Route("POST", "/api/documents", 400, body=b"{}", of=False),
    Route("POST", "/api/tasks", 400, body=b'{"kind": "build"}', of=False),
    # A task is stopped with the scope that started it: one that is none asks no more than a read.
    Route("DELETE", f"/api/tasks/{NO_DOCUMENT}", 404, of=False, scope="cad:read"),
    Route("DELETE", "/api/documents/<id>", 200),  # last: its owner's takes the document away
)


class IdentityTest(unittest.TestCase):
    """The hosted service's gates, route by route (the module)."""

    def setUp(self) -> None:
        self.hosted = Hosted(self)

    def ask(self, route: Route, document, who: str | None) -> Answer:
        fill = lambda text: text.replace("<id>", document.id).replace("<version>", document.version)  # noqa: E731
        return self.hosted.call(route.method, fill(route.path), query=[(name, fill(value)) for name, value in route.query],
                                body=fill(route.body.decode()).encode() if route.body is not None else None,
                                guard=route.guard, who=who)

    def test_its_owner_is_answered_each_route(self) -> None:
        document = self.hosted.document("bracket.step", STEP)
        for route in (*READS, *OWN, *CHANGES):
            with self.subTest(route=route.named, query=route.query):
                self.assertEqual(self.ask(route, document, "owner").status, route.owner)
        self.assertEqual(self.hosted.call("GET", f"/api/documents/{document.id}").status, 404, "deleted, at the last")

    def test_no_credential_is_a_401_that_asks_for_one_everywhere_but_who_the_service_is(self) -> None:
        document = self.hosted.document("bracket.step", STEP)
        for route in (*READS, *OWN, *CHANGES):
            with self.subTest(route=route.named, query=route.query):
                answered = self.ask(route, document, None)
                status, body = said(answered)
                self.assertEqual((status, set(body), answered.headers.get("www-authenticate")),
                                 (401, {"error", "hint"}, "Bearer"))
                self.assertIn("no credential came with the request", body["error"])
        self.assertEqual(self.hosted.call("GET", "/api/server", who=None).status, 200)
        self.assertEqual(self.hosted.call("GET", f"/api/documents/{document.id}").json()["id"], document.id,
                         "nothing changed it")

    def test_another_accounts_document_is_as_one_that_is_not_there(self) -> None:
        document = self.hosted.document("bracket.step", STEP)
        for route in (*READS, *CHANGES):
            if not route.of:
                continue
            with self.subTest(route=route.named):
                self.assertEqual(said(self.ask(route, document, "other")),
                                 (404, {"error": "no document <id> is here",
                                        "hint": "check its link, or sign in as the account that holds it"}))
        self.assertEqual(self.hosted.call("GET", "/api/home", query={"place": "recents"}, who="other").json()["rows"],
                         [], "the other account's home is its own")
        self.assertEqual(self.hosted.call("GET", f"/api/documents/{document.id}").status, 200, "nothing changed it")

    def test_a_credential_that_only_reads_changes_nothing(self) -> None:
        document = self.hosted.document("bracket.step", STEP)
        for route in (*READS, *OWN, *CHANGES):
            with self.subTest(route=route.named, query=route.query):
                answered = self.ask(route, document, "reader")
                if route.needs == "cad:read":
                    self.assertEqual(answered.status, route.owner)
                    continue
                status, body = said(answered)
                self.assertEqual((status, body["error"]),
                                 (403, "this needs the cad:build scope, which this credential does not carry"))
        self.assertEqual(self.hosted.call("GET", f"/api/documents/{document.id}").json()["shared"], False,
                         "nothing changed it")

    def test_a_suspended_account_is_refused_every_route_in_the_line_it_is_told(self) -> None:
        document = self.hosted.document("bracket.step", STEP, shared=True)
        self.hosted.suspend("Breaks the rules")
        for route in (*READS, *OWN, *CHANGES):
            with self.subTest(route=route.named, query=route.query):
                status, body = said(self.ask(route, document, "owner"))
                self.assertEqual((status, body["hint"]), (403, "write to the address the line names"))
                self.assertIn("Breaks the rules", body["error"])
        # Its shared documents are no one's to visit.
        for route in READS:
            with self.subTest(route=route.named, visitor=True):
                self.assertEqual(self.ask(route, document, None).status, 401)
                self.assertEqual(self.ask(route, document, "other").status, 404)

    def test_an_account_past_its_count_is_a_429_that_says_when(self) -> None:
        document = self.hosted.document("bracket.step", STEP)
        with mock.patch.object(self.hosted.service.limits, "account", return_value=7):
            for route in (*READS, *OWN, *CHANGES):
                with self.subTest(route=route.named, query=route.query):
                    answered = self.ask(route, document, "owner")
                    self.assertEqual((*said(answered), answered.headers.get("retry-after")),
                                     (429, {"error": "too many requests from this account: wait 7 seconds",
                                            "hint": "slow down, then ask again", "code": "rate_limited"}, "7"))

    def test_a_visitor_reaches_a_shared_documents_reads_and_nothing_else(self) -> None:
        # The table of what a visitor reaches is the service's own (``VISITOR``): these routes, the page and who the
        # service is.
        self.assertEqual({(route.method, route.path) for route in READS} | {("GET", "/p/<id>"), ("GET", "/api/server")},
                         set(VISITOR))
        document = self.hosted.document("bracket.step", STEP, shared=True)
        other = self.hosted.document("plate.step", STEP + b"\n")
        for who in (None, "other"):
            for route in READS:
                with self.subTest(route=route.named, who=who):
                    self.assertEqual(self.ask(route, document, who).status, route.owner)
                    # A document that is not shared is as before, however another one is.
                    self.assertEqual(self.ask(route, other, who).status, 401 if who is None else 404)
            for route in CHANGES:
                if not route.of:
                    continue
                with self.subTest(route=route.named, who=who):
                    self.assertEqual(self.ask(route, document, who).status, 401 if who is None else 404)
        for route in OWN:
            with self.subTest(route=route.named, query=route.query):
                self.assertEqual(self.ask(route, document, None).status, 401)
        # What only its owner reads of it is not in a visitor's read.
        owners = self.hosted.call("GET", f"/api/documents/{document.id}").json()
        for who in (None, "other"):
            visitors = self.hosted.call("GET", f"/api/documents/{document.id}", who=who).json()
            self.assertEqual(visitors, {key: value for key, value in owners.items() if key not in OWNER_ONLY})
            self.assertLessEqual(READ_KEYS, set(visitors))
        self.assertEqual(self.hosted.call("GET", f"/api/documents/{document.id}").json()["shared"], True)

    def test_a_visitor_past_their_count_is_a_429_and_a_share_ended_is_no_ones(self) -> None:
        document = self.hosted.document("bracket.step", STEP, shared=True)
        with mock.patch.object(self.hosted.service.limits, "visitor", return_value=9):
            for route in READS:
                with self.subTest(route=route.named):
                    answered = self.ask(route, document, None)
                    self.assertEqual((*_error(answered), answered.headers.get("retry-after")),
                                     (429, "too many requests from this address: wait 9 seconds", "9"))
                    self.assertEqual(self.ask(route, document, "owner").status, route.owner, "its owner is not counted so")
        self.assertEqual(self.hosted.call("POST", f"/api/documents/{document.id}/share",
                                          body=b'{"shared": false}').status, 200)
        for route in READS:
            with self.subTest(route=route.named, unshared=True):
                self.assertEqual(self.ask(route, document, None).status, 401)
                self.assertEqual(self.ask(route, document, "other").status, 404)


def lacking(implementation: Any, protocol: type) -> list[str]:
    """The functions and values ``protocol`` names that ``implementation`` has not."""
    named = {name for name in (*vars(protocol), *vars(protocol).get("__annotations__", {})) if not name.startswith("_")}
    return sorted(name for name in named if not hasattr(implementation, name))


class BackendsTest(unittest.TestCase):
    def test_each_services_backend_has_every_function_the_shared_handlers_call(self) -> None:
        for protocol, implementations in (
                (backend.Pieces, (local.Pieces, pieces.Pieces)),
                (backend.PieceStore, (derived.Store, pieces._View, pieces._Nothing)),
                (backend.PieceMaker, (making.Maker, pieces._View)),
                (backend.Bytes, (wire.Stream, wire.Blob, wire.Link, local._Opened, tunnel._Inline))):
            self.assertTrue([name for name in vars(protocol) if not name.startswith("_")], protocol.__name__)
            for implementation in implementations:
                with self.subTest(protocol=protocol.__name__, implementation=implementation.__qualname__):
                    self.assertEqual(lacking(implementation, protocol), [])

    def test_each_backend_has_every_part_and_each_part_every_function_its_routes_call(self) -> None:
        parts = {"who": backend.Who, "server": backend.Server, "documents": backend.Documents,
                 "pieces": backend.Pieces, "home": backend.Home, "settings": backend.Settings,
                 "events": backend.Events, "pages": backend.Pages, "computer": backend.Computer,
                 "open_in": backend.OpenIn, "projects": backend.Projects, "previews": backend.Previews,
                 "update": backend.Update, "usage": backend.Usage, "account": backend.Account,
                 "tasks": backend.Tasks, "feedback": backend.Feedback}
        self.assertEqual(set(parts), set(backend.Backend.__annotations__))
        self.assertEqual({name for name in parts if name not in wire.FEATURES},
                         {"who", "server", "documents", "pieces", "home", "settings", "events", "pages"})
        has = {}
        for service in (Local(self), Hosted(self)):
            held = service.app.backend if service.name == "local" else service.service.app.backend
            self.assertEqual(lacking(held, backend.Backend), [], service.name)
            for name, protocol in parts.items():
                part = getattr(held, name)
                if name not in wire.FEATURES:
                    self.assertIsNotNone(part, f"{service.name}: every backend has {name}")
                if part is not None:
                    with self.subTest(service=service.name, part=name):
                        self.assertEqual(lacking(part, protocol), [])
            has[service.name] = sorted(name for name in wire.FEATURES if getattr(held, name) is not None)
        # The features each backend's class may have, which what is supported is read from (``support.MAY_HAVE``).
        from cad._service import support

        for kind, held in ((local.Backend, "local"), (hosted_backend.Backend, "hosted")):
            self.assertEqual({name for name in wire.FEATURES if getattr(kind, name, kind) is not None},
                             set(support.MAY_HAVE[held]), held)
        # (No viewer service serves the test's router, so nothing builds a preview there either.)
        self.assertEqual(has, {"local": ["computer", "feedback", "open_in", "projects", "update"],
                               "hosted": ["account", "feedback", "tasks"]})
        # Every route is of a part a backend may have, and names a function of it.
        from cad._service.app import ROUTES

        for route in ROUTES:
            self.assertIn(route.feature, (None, *wire.FEATURES), route)


if __name__ == "__main__":
    unittest.main()
