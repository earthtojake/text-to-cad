"""The remote's account on this computer (``cad._account``): ``cad login`` by the device flow, waited for at a terminal
or kept pending and finished by the next one; the tokens in the keychain, else in ``account.json``; a refresh before
an access token expires and after one is refused; ``cad logout``; ``CAD_TOKEN``; the ``remote`` setting; and ``cad
status``'s account line, bounded in time. Against a stand-in remote (``remote_stub``) and a keychain in memory.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tests.python.packages.cad import remote_stub
from tests.python.support.paths import add_sources

add_sources()

import keyring  # noqa: E402
import keyring.backend  # noqa: E402
import keyring.backends.fail  # noqa: E402
import keyring.errors  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
