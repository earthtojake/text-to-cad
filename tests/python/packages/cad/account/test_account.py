"""The remote's account on this computer (``cad._account``): ``cad login`` by the device flow, waited for at a terminal
or kept pending and finished by the next one; the tokens in the keychain, else in ``account.json``; a refresh before
an access token expires and after one is refused; ``cad logout``; ``CAD_TOKEN``; the ``remote`` setting; the origin a
credential goes to (``CAD_TOKEN`` the configured remote's alone, a sign-in its own origin's, none over plain http to
another computer, none along a redirect to another origin); and ``cad status``'s account line, bounded in time.
Against a stand-in for the remote's sign-in (``remote_stub``), which a test steers (a code that expires, a person who
answers late, a remote that is slow), and a keychain in memory; and once through, against the service itself
(``remote_service``): the sign-in it gives is the one the account's commands use.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import socket
import stat
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.packages.cad import remote_service, remote_stub
from tests.python.support.paths import add_sources

add_sources()

import keyring  # noqa: E402
import keyring.backend  # noqa: E402
import keyring.backends.fail  # noqa: E402
import keyring.errors  # noqa: E402

import cad  # noqa: E402
import cad._cli as cli  # noqa: E402
from cad._account import client, device, tokens  # noqa: E402
from cad._cli.errors import Failure, document  # noqa: E402
from cad._cli.status import account_text  # noqa: E402
from cad._state import remote as remote_setting  # noqa: E402
from cad._state.services import REMOTE, remote_url  # noqa: E402

NO_PROXY = {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}


class Memory(keyring.backend.KeyringBackend):
    """A keychain that works, in memory."""

    priority = 1  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self.held: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, username: str, password: str) -> None:
        self.held[(service, username)] = password

    def get_password(self, service: str, username: str) -> str | None:
        return self.held.get((service, username))

    def delete_password(self, service: str, username: str) -> None:
        if self.held.pop((service, username), None) is None:
            raise keyring.errors.PasswordDeleteError(username)


def run(*argv: str) -> tuple[int, str, str]:
    """A command line as ``cad`` runs it: its exit status, stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as exited:
            code = exited.code
    return code, out.getvalue(), err.getvalue()


def answered(argv: tuple[str, ...], code: int = 0) -> dict[str, Any]:
    status, said, err = run(*argv)
    if status != code:
        raise AssertionError(f"{argv} exited {status}, not {code}: {said!r} {err!r}")
    return json.loads(said)


class Recorder:
    """A server on 127.0.0.1 that keeps each request's path and headers (``seen``), and answers a path ``moves`` names
    with a 302 to where it names, any other with the account, as JSON (a file's route reads it as its bytes)."""

    def __init__(self, cleanup: Any) -> None:
        self.seen: list[tuple[str, dict[str, str]]] = []
        self.moves: dict[str, str] = {}
        recorder = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                recorder.seen.append((self.path, dict(self.headers)))
                moved = recorder.moves.get(self.path)
                body = b"" if moved else json.dumps(remote_stub.ACCOUNT).encode()
                self.send_response(302 if moved else 200)
                if moved:
                    self.send_header("Location", moved)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: Any) -> None:
                pass

        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        http.daemon_threads = True
        self.url = f"http://127.0.0.1:{http.server_address[1]}"
        threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        cleanup(http.server_close)
        cleanup(http.shutdown)

    def authorizations(self) -> list[tuple[str, str | None]]:
        """Each request's path and its ``Authorization``, None where it came without one."""
        return [(path, next((value for key, value in headers.items() if key.lower() == "authorization"), None))
                for path, headers in self.seen]


class _Signing(unittest.TestCase):
    """A state folder of the test's own, the stand-in remote as ``CAD_REMOTE_URL``, and a keychain (``KEYCHAIN``:
    one in memory, or none)."""

    KEYCHAIN = True
    REMOTE: dict[str, Any] = {}

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.remote = remote_stub.start(self.addCleanup, **self.REMOTE)
        environ = mock.patch.dict(os.environ, {
            "CAD_STATE_DIR": str(self.root / "state"), "CAD_RUNTIME_DIR": str(self.root / "runtime"),
            "CAD_CACHE_DIR": str(self.root / "cache"), "CAD_REMOTE_URL": self.remote.url, "CAD_TELEMETRY": "0",
            "CAD_UPDATE_CHECK": "0", **NO_PROXY})
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("CAD_TOKEN", None)
        before = keyring.get_keyring()
        self.keychain = Memory() if self.KEYCHAIN else keyring.backends.fail.Keyring()
        keyring.set_keyring(self.keychain)
        self.addCleanup(keyring.set_keyring, before)
        slow_down = mock.patch.object(device, "SLOW_DOWN", 0.01)
        slow_down.start()
        self.addCleanup(slow_down.stop)
        self.host = client.host(self.remote.url)

    def kept(self) -> dict[str, Any]:
        return json.loads((self.root / "state" / tokens.FILE).read_text(encoding="utf-8"))

    def signed_in(self) -> dict[str, Any]:
        self.remote.allow_after = 1
        return answered(("login", "--wait", "--json"))


class LoginAtATerminal(_Signing):
    REMOTE = {"allow_after": 2}

    def test_it_says_the_page_and_code_waits_and_keeps_the_token_in_the_keychain(self) -> None:
        code, said, err = run("login", "--wait")
        self.assertEqual(0, code, err)
        self.assertIn(f"To sign in, open {self.remote.url}/device and enter WDJB-MJH1\n"
                      f"(or open {self.remote.url}/device?code=WDJB-MJH1). The code lasts 10 minutes.", said)
        self.assertIn(f"Signed in to {self.host} as ada@example.com (GitHub). The token is in the system keychain.",
                      said)
        self.assertEqual(2, self.remote.flows[0].asked)
        record = self.kept()[self.remote.url]
        self.assertEqual({"account": {"id": "acct_ada", "email": "ada@example.com", "name": "Ada", "via": "github"},
                          "store": "keychain"}, record)  # nothing secret in the file
        held = json.loads(self.keychain.held[(f"cad:{self.remote.url}", "acct_ada")])
        self.assertEqual(("at_1", "rt_1"), (held["access"], held["refresh"]))
        if os.name == "posix":
            self.assertEqual(0o600, stat.S_IMODE((self.root / "state" / tokens.FILE).stat().st_mode))

    def test_under_json_the_page_and_code_go_to_stderr_and_one_object_to_stdout(self) -> None:
        code, said, err = run("login", "--wait", "--json")
        self.assertEqual(0, code, err)
        self.assertIn("enter WDJB-MJH1", err)
        self.assertEqual({"ok": True, "remote": self.remote.url, "store": "keychain",
                          "account": {"id": "acct_ada", "email": "ada@example.com", "name": "Ada", "via": "github"}},
                         json.loads(said))

    def test_a_sign_in_says_which_computer_and_which_cad_ask(self) -> None:
        with mock.patch.object(device.socket, "gethostname", return_value="ada's  laptop"):
            run("login", "--wait")
        form = self.remote.log[0][2]
        self.assertEqual(("POST", "/oauth/device"), self.remote.log[0][:2])
        self.assertEqual({"client_id": "cad-cli", "scope": "cad:read cad:build", "device_name": "ada's laptop",
                          "client": f"cad {cad.__version__}"}, form)

    def test_a_computer_with_no_name_or_a_long_one_still_signs_in(self) -> None:
        with mock.patch.object(device.socket, "gethostname", side_effect=OSError("no name")):
            self.assertEqual({"client": f"cad {cad.__version__}"}, device.asking())
        with mock.patch.object(device.socket, "gethostname", return_value=""):
            self.assertNotIn("device_name", device.asking())
        with mock.patch.object(device.socket, "gethostname", return_value="x" * 300):
            self.assertEqual("x" * 64, device.asking()["device_name"])

    def test_a_slow_down_and_a_429_are_waited_out(self) -> None:
        self.remote.slow_downs, self.remote.busy = 1, 1
        self.assertEqual("keychain", answered(("login", "--wait", "--json"))["store"])
        self.assertEqual(["/oauth/device", "/oauth/device"], self.remote.paths()[:2])  # the 429, then the flow
        self.assertEqual(2, self.remote.flows[0].asked)  # slowed down, then allowed

    def test_a_second_login_says_it_is_signed_in_and_asks_nothing(self) -> None:
        run("login", "--wait")
        asked = len(self.remote.log)
        code, said, _ = run("login")
        self.assertEqual((0, f"Already signed in to {self.host} as ada@example.com (GitHub).\n"), (code, said))
        self.assertEqual(asked, len(self.remote.log))

    def test_a_denied_sign_in_is_declined_and_keeps_nothing(self) -> None:
        self.remote.allow_after = None
        with mock.patch.object(device, "poll", side_effect=device.Denied):
            found = answered(("login", "--wait", "--json"), code=1)
        self.assertEqual("declined", found["reason"])
        self.assertFalse((self.root / "state" / tokens.FILE).exists())


class LoginWhereNoOneWaits(_Signing):
    KEYCHAIN = False

    def test_it_keeps_the_flow_and_the_next_login_finishes_it_in_the_file(self) -> None:
        first = answered(("login", "--json"))
        self.assertEqual({"ok": True, "pending": True, "remote": self.remote.url,
                          "signin": {"url": f"{self.remote.url}/device?code=WDJB-MJH1", "code": "WDJB-MJH1",
                                     "expires": first["signin"]["expires"]}}, first)
        self.assertEqual(0, self.remote.flows[0].asked)  # the person has not seen the code yet
        self.assertEqual("dc_1", self.kept()[self.remote.url]["pending"]["device_code"])

        code, said, _ = run("login")  # not allowed yet: the same flow, asked once
        self.assertEqual(0, code)
        self.assertIn(f"To sign in, open {self.remote.url}/device?code=WDJB-MJH1 (code WDJB-MJH1, 10 minutes), "
                      "then run cad login again.", said)
        self.assertEqual((1, 1), (len(self.remote.flows), self.remote.flows[0].asked))

        self.remote.allow()
        code, said, _ = run("login")
        self.assertEqual(0, code)
        self.assertIn("The token is in account.json in the state folder (no keychain here).", said)
        record = self.kept()[self.remote.url]
        self.assertEqual("file", record["store"])
        self.assertNotIn("pending", record)
        self.assertEqual(("at_1", "rt_1"), (record["tokens"]["access"], record["tokens"]["refresh"]))

    def test_an_expired_code_fails_naming_cad_login(self) -> None:
        answered(("login", "--json"))
        self.remote.expire()
        found = answered(("login", "--json"), code=1)
        self.assertEqual(("failed", ["cad login"]), (found["reason"], found["next"]))
        self.assertNotIn(self.remote.url, self.kept())

    def test_a_denied_code_is_declined(self) -> None:
        answered(("login", "--json"))
        self.remote.deny()
        code, _, err = run("login")
        self.assertEqual(1, code)
        self.assertIn(f"the sign-in to {self.host} was denied", err)
        self.assertNotIn(self.remote.url, self.kept())

    def test_a_remote_that_cannot_be_reached_is_one_line(self) -> None:
        with mock.patch.dict(os.environ, {"CAD_REMOTE_URL": "http://127.0.0.1:9"}):
            found = answered(("login", "--json"), code=1)
        self.assertEqual("failed", found["reason"])
        self.assertIn("127.0.0.1:9 could not be reached", found["error"])


class TheRemote(_Signing):
    def test_a_url_names_the_remote_and_is_kept_as_the_setting(self) -> None:
        os.environ.pop("CAD_REMOTE_URL")
        self.assertEqual(REMOTE, remote_url())
        self.remote.allow_after = 1
        found = answered(("login", self.remote.url + "/", "--wait", "--json"))
        self.assertEqual(self.remote.url, found["remote"])
        self.assertEqual({"url": self.remote.url}, remote_setting.read())
        self.assertEqual(self.remote.url, remote_url())
        with mock.patch.dict(os.environ, {"CAD_REMOTE_URL": "https://cad.example/"}):
            self.assertEqual("https://cad.example", remote_url())  # the environment wins

    def test_a_url_that_is_no_origin_is_refused(self) -> None:
        for given in ("cad.fun", "ftp://cad.fun", "https://cad.fun/path", "https://u@cad.fun"):
            with self.subTest(given):
                self.assertEqual("invalid_argument", answered(("login", given, "--json"), code=2)["reason"])
        self.assertEqual({"url": None}, remote_setting.read())


class Refresh(_Signing):
    def test_an_access_token_about_to_expire_is_refreshed_and_the_pair_rotated(self) -> None:
        self.remote.access_seconds = 30  # within the margin
        self.signed_in()
        self.remote.access_seconds = 3600
        answer = client.request("GET", "/account")
        self.assertEqual(200, answer.status)
        held = json.loads(self.keychain.held[(f"cad:{self.remote.url}", "acct_ada")])
        self.assertEqual(("at_2", "rt_2"), (held["access"], held["refresh"]))
        self.assertNotIn("rt_1", self.remote.refresh)
        self.assertEqual(["refresh_token"], [form.get("grant_type") for method, path, form in self.remote.log
                                             if path == "/oauth/token" and form.get("grant_type") != device.GRANT])

    def test_a_refused_access_token_is_refreshed_once_and_the_request_made_again(self) -> None:
        self.signed_in()
        self.remote.access.clear()
        self.assertEqual(200, client.request("GET", "/account").status)
        self.assertEqual(["/v1/account", "/oauth/token", "/v1/account"], self.remote.paths()[-3:])

    def test_a_refused_refresh_ends_the_sign_in_as_signin_required(self) -> None:
        self.signed_in()
        self.remote.access.clear()
        self.remote.refresh.clear()
        with self.assertRaises(Failure) as caught:
            client.request("GET", "/account")
        self.assertEqual(("signin_required", 2, ["cad login"]),
                         (caught.exception.reason, caught.exception.status, list(caught.exception.next)))
        self.assertNotIn(self.remote.url, self.kept())
        self.assertEqual({}, self.keychain.held)

    def test_with_nothing_kept_a_request_is_signin_required(self) -> None:
        with self.assertRaises(Failure) as caught:
            client.request("GET", "/account")
        self.assertEqual({"ok": False, "error": f"sign in to {self.host} first: cad login",
                          "reason": "signin_required", "userActionRequired": True, "next": ["cad login"]},
                         document(caught.exception))
        self.assertEqual([], self.remote.log)


class Logout(_Signing):
    def test_it_revokes_the_refresh_token_and_removes_the_sign_in(self) -> None:
        self.signed_in()
        code, said, _ = run("logout")
        self.assertEqual((0, f"Signed out of {self.host} (ada@example.com).\n"), (code, said))
        self.assertEqual(["rt_1"], self.remote.revoked)
        self.assertEqual({}, self.keychain.held)
        self.assertEqual({}, self.kept())
        self.assertEqual({"ok": True, "remote": self.remote.url, "signedOut": False}, answered(("logout", "--json")))

    def test_a_remote_that_cannot_be_reached_still_signs_out_here(self) -> None:
        self.signed_in()
        with mock.patch.object(device, "call", side_effect=client.Unreachable("gone")):
            found = answered(("logout", "--json"))
        self.assertEqual((True, False), (found["signedOut"], found["revoked"]))
        self.assertEqual({}, self.keychain.held)

    def test_a_state_folder_that_cannot_be_written_keeps_nothing_in_the_keychain(self) -> None:
        with mock.patch.object(tokens, "update", side_effect=OSError("read-only")):
            with self.assertRaises(tokens.Unkept):
                tokens.keep(self.remote.url, {"id": "acct_ada"}, tokens.Tokens("a", time.time() + 60, "r"))
        self.assertEqual({}, self.keychain.held)


class PersonalToken(_Signing):
    def test_cad_token_is_used_and_kept_nowhere(self) -> None:
        self.remote.personal.add("cad_pt_1")
        with mock.patch.dict(os.environ, {"CAD_TOKEN": "cad_pt_1"}):
            found = answered(("login", "--json"))
            self.assertEqual(("env", "acct_ada"), (found["store"], found["account"]["id"]))
            self.assertEqual(200, client.request("GET", "/account").status)
            code, said, _ = run("logout")
            self.assertEqual((0, "Signed in by CAD_TOKEN, which cad cannot remove: unset it.\n"), (code, said))
        self.assertFalse((self.root / "state" / tokens.FILE).exists())
        self.assertEqual([], [path for _, path, _ in self.remote.log if path.startswith("/oauth/")])

    def test_a_refused_cad_token_names_the_account_page(self) -> None:
        with mock.patch.dict(os.environ, {"CAD_TOKEN": "cad_pt_old"}):
            found = answered(("login", "--json"), code=2)
            self.assertEqual("signin_required", found["reason"])
            self.assertIn(f"make a new one at {self.remote.url}/account", found["error"])
            with self.assertRaises(Failure) as caught:
                client.request("GET", "/account")
        self.assertEqual("signin_required", caught.exception.reason)


class TheCredentialsOrigin(_Signing):
    """``CAD_TOKEN`` is the configured remote's credential alone and a sign-in its own origin's; no credential goes
    over plain http to another computer, nor along a redirect to another origin (``client.opened``, the one opener of
    the account's requests and a clone's download)."""

    def test_cad_token_goes_to_the_configured_remote_and_no_other_origin(self) -> None:
        self.remote.personal.add("cad_pt_1")
        other = Recorder(self.addCleanup)
        with mock.patch.dict(os.environ, {"CAD_TOKEN": "cad_pt_1"}):
            self.assertEqual(("cad_pt_1", "env"), (client.credential(self.remote.url).token,
                                                   client.credential(self.remote.url).kind))
            self.assertEqual(200, client.request("GET", "/account").status)
            for asked in (lambda: client.credential(other.url), lambda: client.request("GET", "/account",
                                                                                     origin=other.url)):
                with self.assertRaises(Failure) as caught:
                    asked()
                self.assertEqual((caught.exception.reason, str(caught.exception)),
                                 ("signin_required", f"sign in to {client.host(other.url)} first: cad login"))
            self.assertEqual((True, False), (client.signed_in(self.remote.url), client.signed_in(other.url)))
            # Another origin named to cad login is signed in to by the device flow, not by CAD_TOKEN.
            self.assertIsNone(client.env_token(other.url))
        self.assertEqual([], other.seen)
        self.assertEqual("Bearer cad_pt_1", dict(self.remote.seen[-1][2]).get("Authorization"))

    def test_a_sign_in_is_its_own_origin_s_alone(self) -> None:
        self.signed_in()
        other = Recorder(self.addCleanup)
        self.assertEqual(("at_1", "keychain"), (client.credential(self.remote.url).token,
                                                client.credential(self.remote.url).kind))
        with self.assertRaises(Failure) as caught:
            client.request("GET", "/account", origin=other.url)
        self.assertEqual("signin_required", caught.exception.reason)
        self.assertEqual([], other.seen)
        self.assertFalse(client.signed_in(other.url))

    def test_no_credential_goes_over_plain_http_to_another_computer(self) -> None:
        dialed: list[Any] = []
        with mock.patch.object(socket, "create_connection", side_effect=lambda *a, **k: dialed.append(a) or 1 / 0), \
                mock.patch.dict(os.environ, {"CAD_TOKEN": "cad_pt_1", "CAD_REMOTE_URL": "http://cad.example"}):
            for asked in (lambda: client.credential("http://cad.example"),
                          lambda: client.request("GET", "/account"),
                          lambda: client.call("http://cad.example", "GET", "/v1/account", token="cad_pt_1")):
                with self.assertRaises(Failure) as caught:
                    asked()
                self.assertEqual("invalid_argument", caught.exception.reason)
                self.assertIn("cad sends no credential to cad.example over plain http", str(caught.exception))
            self.assertFalse(client.signed_in("http://cad.example"))
            found = answered(("login", "--json"), code=2)
            self.assertEqual("invalid_argument", found["reason"])
            found = answered(("login", "http://cad.example", "--json"), code=2)
            self.assertEqual("invalid_argument", found["reason"])
        self.assertEqual([], dialed)
        self.assertEqual({"url": None}, remote_setting.read())
        for url, secure in (("https://cad.example", True), ("https://cad.example:8443/v1/x", True),
                            ("http://localhost:8787", True), ("http://127.0.0.1:9", True), ("http://127.9.8.7", True),
                            ("http://[::1]:9", True), ("http://cad.example", False), ("http://10.0.0.2:80", False),
                            ("http://127.0.0.1.cad.example", False), ("http://[::2]", False),
                            ("ftp://cad.example", False), ("cad.example", False)):
            with self.subTest(url):
                self.assertEqual(secure, client.secure(url))

    def test_a_redirect_to_another_origin_goes_without_the_token_and_one_to_its_own_origin_with_it(self) -> None:
        from cad._share import sharing

        remote, other = Recorder(self.addCleanup), Recorder(self.addCleanup)
        file = "/api/documents/0a1b2c3d-0000-4000-8000-00000000000d/file?name=a.stl"
        remote.moves = {"/v1/away": f"{other.url}/v1/account", "/v1/here": f"{remote.url}/v1/account",
                        file: f"{other.url}/stored/a.stl?signed=1", "/v1/round": f"{other.url}/back"}
        other.moves = {"/back": f"{remote.url}/v1/account"}
        for path in ("/v1/away", "/v1/here", "/v1/round"):
            self.assertEqual(200, client.call(remote.url, "GET", path, token="tok").status)
        # A clone's read of a file: the remote redirects to a link that reads its bytes, which is the credential there.
        data = json.dumps(remote_stub.ACCOUNT).encode()
        target = self.root / "a.stl"
        sharing._fetched(remote.url + file, target, sharing.Entry("a.stl", len(data), remote_stub.sha(data)), "tok",
                         None)
        self.assertEqual(target.read_bytes(), data)
        self.assertEqual([("/v1/away", "Bearer tok"), ("/v1/here", "Bearer tok"), ("/v1/account", "Bearer tok"),
                          ("/v1/round", "Bearer tok"), ("/v1/account", None), (file, "Bearer tok")],
                         remote.authorizations())
        self.assertEqual([("/v1/account", None), ("/back", None), ("/stored/a.stl?signed=1", None)],
                         other.authorizations())
        # Over loopback by its other name, ``localhost``, the same server is another origin.
        remote.seen.clear()
        port = remote.url.rsplit(":", 1)[1]
        remote.moves = {"/v1/renamed": f"http://localhost:{port}/v1/account"}
        self.assertEqual(200, client.call(remote.url, "GET", "/v1/renamed", token="tok").status)
        self.assertEqual([("/v1/renamed", "Bearer tok"), ("/v1/account", None)], remote.authorizations())


class StatusLine(_Signing):
    def test_not_signed_in_it_says_so_and_asks_nothing(self) -> None:
        found, why = client.summary()
        self.assertEqual(({"remote": self.remote.url, "signedIn": False, "store": None, "usage": None}, None),
                         (found, why))
        self.assertEqual(f"account   not signed in to {self.remote.url} (cad login)", account_text(found, why))
        self.assertEqual([], self.remote.log)

    def test_signed_in_it_says_the_account_and_its_usage(self) -> None:
        self.signed_in()
        found, why = client.summary()
        self.assertEqual("account   ada@example.com (GitHub) at " + self.remote.url
                         + " · free · builder 1.2 of 5 h this month · 34 MB of 1 GB", account_text(found, why))

    def test_the_remote_is_waited_on_for_the_bound_alone(self) -> None:
        self.signed_in()
        self.remote.slow = 2.0
        started = time.monotonic()
        found, why = client.summary(seconds=0.3)
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual((True, None, "no answer in 0.3 s"), (found["signedIn"], found["usage"], why))
        self.assertTrue(account_text(found, why).endswith("· usage not read (no answer in 0.3 s)"))

    def test_by_cad_token_it_says_so(self) -> None:
        # A refused connection is said at once on Linux and macOS, after about 2 s of retries on Windows: the bound is
        # past both, so the line says the refusal, not the bound.
        with mock.patch.dict(os.environ, {"CAD_TOKEN": "cad_pt_1", "CAD_REMOTE_URL": "http://127.0.0.1:9"}):
            found, why = client.summary(seconds=10)
        self.assertTrue(account_text(found, why).startswith(
            "account   by CAD_TOKEN at http://127.0.0.1:9 · usage not read (127.0.0.1:9 could not be reached"))
        self.assertEqual("env", found["store"])

    def test_cad_status_says_the_line_and_its_json_the_object(self) -> None:
        self.signed_in()
        code, said, err = run("status")
        self.assertEqual(0, code, err)
        self.assertIn("\naccount   ada@example.com (GitHub) at ", said)
        found = answered(("status", "--json"))["account"]
        self.assertEqual({"remote": self.remote.url, "signedIn": True, "store": "keychain", "id": "acct_ada",
                          "email": "ada@example.com", "via": "github",
                          "usage": {"plan": "free", "limits": remote_stub.ACCOUNT["limits"],
                                    "usage": remote_stub.ACCOUNT["usage"]}}, found)


class TheService(unittest.TestCase):
    """The commands against the service itself, in this process (``remote_service``): the device flow it answers, the
    account it names, the pair it rotates and the token it revokes. A person allows the sign-in at its device page,
    in a browser signed in to their account."""

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.remote = remote_service.start(self.addCleanup)
        environ = mock.patch.dict(os.environ, {
            "CAD_STATE_DIR": str(self.root / "state"), "CAD_RUNTIME_DIR": str(self.root / "runtime"),
            "CAD_CACHE_DIR": str(self.root / "cache"), "CAD_REMOTE_URL": self.remote.url, "CAD_TELEMETRY": "0",
            "CAD_UPDATE_CHECK": "0", **NO_PROXY})
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("CAD_TOKEN", None)
        before = keyring.get_keyring()
        keyring.set_keyring(keyring.backends.fail.Keyring())
        self.addCleanup(keyring.set_keyring, before)
        self.host = client.host(self.remote.url)

    def kept(self) -> dict[str, Any]:
        return json.loads((self.root / "state" / tokens.FILE).read_text(encoding="utf-8"))

    def sign_in(self, name: str = "ada") -> str:
        """``cad login`` where no one waits, the person's allowing it at the device page, and the ``cad login`` that
        finishes it: the account."""
        first = answered(("login", "--json"))
        self.assertEqual((first["pending"], first["remote"]), (True, self.remote.url))
        code = first["signin"]["code"]
        self.assertEqual(first["signin"]["url"], f"{self.remote.url}/device?code={code}")
        account = self.remote.service.account(name)
        self.remote.allow(code, account)
        self.remote.service.clock.now += 10  # the interval the service asks between two asks has passed
        done = answered(("login", "--json"))
        self.assertEqual((done["ok"], done.get("pending"), done["remote"]), (True, None, self.remote.url))
        return account

    def test_a_sign_in_is_the_accounts_and_its_token_reads_and_changes_what_the_account_holds(self) -> None:
        from cad._share import sharing

        account = self.sign_in()
        record = self.kept()[self.remote.url]
        self.assertEqual((record["store"], record["account"]["id"], record["account"]["email"]),
                         ("file", account, "ada@example.com"))
        self.assertEqual(client.request("GET", "/account").body["id"], account)
        found = answered(("status", "--json"))["account"]
        self.assertEqual((found["signedIn"], found["id"], found["email"], found["remote"]),
                         (True, account, "ada@example.com", self.remote.url))
        # The service says who the account is and how it signs in, and no plan or usage: it has no quotas.
        self.assertEqual(found["usage"], {"plan": None, "limits": None, "usage": None})
        code, said, err = run("status")
        self.assertEqual(code, 0, err)
        self.assertIn(f"\naccount   ada@example.com (GitHub) at {self.remote.url}\n", said)
        # The sign-in's scopes are a push's and a clone's: the account's home reads, and a document commits.
        self.assertEqual(sharing.Account(self.remote.url).home("recents", "")["rows"], [])
        source = self.root / "a.stl"
        source.write_bytes(b"solid a\nendsolid a\n")
        pushed = sharing.push(sharing.Account(self.remote.url), "a.stl", sharing.file_sources(str(source), "stl"))
        self.assertEqual([row["id"] for row in answered(("list", "--remote", "--json"))["rows"]], [pushed.read["id"]])

    def test_an_access_token_that_ran_out_is_refreshed_the_pair_rotated_and_logout_revokes_it(self) -> None:
        self.sign_in()
        first = self.kept()[self.remote.url]["tokens"]
        # Past its time as this computer keeps it: the next request refreshes first, and the service rotates the pair.
        kept = self.kept()
        kept[self.remote.url]["tokens"]["expires"] = "2000-01-01T00:00:00Z"
        (self.root / "state" / tokens.FILE).write_text(json.dumps(kept), encoding="utf-8")
        self.remote.clear()
        self.assertEqual(client.request("GET", "/account").status, 200)
        self.assertEqual(self.remote.paths(), [("POST", "/oauth/token"), ("GET", "/v1/account")])
        second = self.kept()[self.remote.url]["tokens"]
        self.assertNotIn(first["access"], (second["access"],))
        self.assertNotEqual(first["refresh"], second["refresh"])
        self.assertEqual(client.request("GET", "/home?place=recents", under="/api").status, 200)
        code, said, _ = run("logout")
        self.assertEqual((code, said), (0, f"Signed out of {self.host} (ada@example.com).\n"))
        self.assertEqual(self.kept(), {})
        # Revoked by the service's own judgement: neither the pair it gave last nor the one it rotated refreshes.
        self.assertEqual([device.refresh(self.remote.url, each["refresh"]) for each in (second, first)], [None, None])
        self.assertEqual(answered(("status", "--json"))["account"]["signedIn"], False)

    def test_a_sign_in_denied_at_the_device_page_is_declined(self) -> None:
        first = answered(("login", "--json"))
        self.remote.allow(first["signin"]["code"], self.remote.service.account("ada"), "deny")
        self.remote.service.clock.now += 10
        code, _, err = run("login")
        self.assertEqual(code, 1)
        self.assertIn(f"the sign-in to {self.host} was denied", err)
        self.assertNotIn(self.remote.url, self.kept())


if __name__ == "__main__":
    unittest.main()
