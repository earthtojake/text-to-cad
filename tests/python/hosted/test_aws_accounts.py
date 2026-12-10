"""Accounts on AWS (apps/hosted/service/cad_fun/auth/accounts.py, usernames.py, and their routes): one verified email
address is one account whichever way it signs in, GitHub's every verified address, a second sign-in method connected
from the account page (bound to the session that asked) and removed, the name the provider gives and the one the
person sets, and the username every account has, each through the function as its HTTP API calls it."""

from __future__ import annotations

import base64
import json
import re
import unittest
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from tests.python.hosted.aws_service import AUTH, ORIGIN, Service, cookies, payload

from cad_fun.auth.accounts import Identity, method_id
from cad_fun.auth.sessions import connect_proof
from cad_fun.auth.usernames import RESERVED, candidates, normal_username, slug, valid_username

FORM = {"content-type": "application/x-www-form-urlencoded"}
SAME = {**FORM, "origin": ORIGIN}
SECRETS = {"email-code-key": "k" * 43, "github-client-id": "gh-id", "github-client-secret": "gh-secret",
           "google-client-id": "go-id", "google-client-secret": "go-secret"}
GITHUB_TOKEN = ("POST", "https://github.com/login/oauth/access_token")
GOOGLE_TOKEN = ("POST", "https://oauth2.googleapis.com/token")


def form(**fields: str) -> bytes:
    return urlencode(fields).encode()


def verified(*addresses: str, primary: str | None = None, unverified: tuple[str, ...] = ()) -> list[dict]:
    """GitHub's ``/user/emails``: ``addresses`` verified (the first primary, unless ``primary`` names another)."""
    first = primary if primary is not None else (addresses[0] if addresses else None)
    return ([{"email": each, "primary": each == first, "verified": True} for each in addresses]
            + [{"email": each, "primary": each == first, "verified": False} for each in unverified])


def session_of(answered: dict) -> str:
    """The session cookie an answer sets, as a browser sends it back."""
    return cookies(answered)["cad_session"].split(";")[0]


class Browser:
    """One browser over the service: the session it holds, and the round trips it makes through the providers."""

    def __init__(self, service: Service, session: str | None = None) -> None:
        self.service, self.session = service, session

    def jar(self, *more: str) -> list[str]:
        return [*([self.session] if self.session else []), *more]

    def _trip(self, provider: str, query: dict[str, str]) -> tuple[dict, str | None, dict]:
        started = self.service.call("GET", f"/signin/{provider}", query=query, cookies=self.jar())
        if started["statusCode"] != 302:
            return started, None, {}
        asked = parse_qs(urlsplit(started["headers"]["location"]).query)
        return started, cookies(started)["cad_signin"].split(";")[0], {key: value[0] for key, value in asked.items()}

    def _back(self, provider: str, started: dict, trip: str | None, asked: dict, keep: bool) -> dict:
        if trip is None:
            return started
        back = self.service.call("GET", f"/signin/{provider}/callback", query={"code": "c", "state": asked["state"]},
                                 cookies=self.jar(trip))
        if keep and "cad_session" in cookies(back) and "Max-Age=0" not in cookies(back)["cad_session"]:
            self.session = session_of(back)
        return back

    def github(self, ident: int, emails: list[dict], *, login: str = "", name: str | None = None,
               query: dict[str, str] | None = None, keep: bool = True) -> dict:
        """GitHub's round trip, as the GitHub user ``ident`` (with ``emails`` its ``/user/emails``)."""
        started, trip, asked = self._trip("github", query if query is not None else {"next": "/account"})
        self.service.http.answers[GITHUB_TOKEN] = (200, {}, b'{"access_token": "gho_x"}')
        user = {"id": ident, "login": login or f"user{ident}", **({"name": name} if name is not None else {})}
        self.service.http.answers[("GET", "https://api.github.com/user")] = (200, {}, json.dumps(user).encode())
        self.service.http.answers[("GET", "https://api.github.com/user/emails")] = (200, {}, json.dumps(emails).encode())
        return self._back("github", started, trip, asked, keep)

    def google(self, sub: str, email: str, *, name: str = "", email_verified: bool = True,
               query: dict[str, str] | None = None, keep: bool = True) -> dict:
        """Google's round trip, as the Google account ``sub``."""
        started, trip, asked = self._trip("google", query if query is not None else {"next": "/account"})
        claims = {"iss": "https://accounts.google.com", "aud": "go-id", "exp": self.service.clock.now + 600,
                  "nonce": asked.get("nonce"), "sub": sub, "email": email, "email_verified": email_verified,
                  **({"name": name} if name else {})}
        token = "e30." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".sig"
        self.service.http.answers[GOOGLE_TOKEN] = (200, {}, json.dumps({"id_token": token}).encode())
        return self._back("google", started, trip, asked, keep)

    def code(self, email: str) -> dict:
        """An email code's sign-in, as ``email``."""
        sent = self.service.call("POST", "/signin/email", headers=SAME, body=form(email=email, next="/account"))
        held = cookies(sent)["cad_email"].split(";")[0]
        text = self.service.ses.sent[-1]["Content"]["Simple"]["Body"]["Text"]["Data"]
        right = self.service.call("POST", "/signin/email/verify", headers=SAME, cookies=[held],
                                  body=form(code=re.search(r"\b\d{8}\b", text).group(0), next="/account"))
        self.session = session_of(right)
        return right

    def who(self) -> dict:
        return payload(self.service.call("GET", "/v1/account", cookies=self.jar()))

    def page(self, **query: str) -> dict:
        return self.service.call("GET", "/account", query=query, cookies=self.jar())

    def post(self, **fields: str) -> dict:
        return self.service.call("POST", "/account", headers=SAME, cookies=self.jar(), body=form(**fields))

    def connect_link(self, provider: str) -> str:
        found = re.search(rf'href="(/signin/{provider}\?connect=[^"]+)"', self.page()["body"])
        assert found, f"no link to connect {provider}"
        return found.group(1)

    def connect(self, provider: str, *args, **options) -> dict:
        """The account page's link to connect ``provider``, followed through the provider's round trip."""
        proof = parse_qs(urlsplit(self.connect_link(provider)).query)["connect"][0]
        return getattr(self, provider)(*args, query={"connect": proof}, **options)


class SameEmailTest(unittest.TestCase):
    """One verified email address is one account, whichever way it signs in."""

    def setUp(self) -> None:
        self.service = Service(secrets=SECRETS)

    def test_google_github_and_a_code_of_one_address_are_one_account(self) -> None:
        google = Browser(self.service)
        google.google("g-1", "Jake@Example.com", name="Jake Doe")
        github = Browser(self.service)
        github.github(7, verified("jake@example.com"), login="jdoe")
        code = Browser(self.service)
        code.code(" JAKE@example.COM ")
        ids = {each.who()["id"] for each in (google, github, code)}
        self.assertEqual(len(ids), 1)
        self.assertEqual(google.who()["identities"], ["google", "github", "email"])
        self.assertEqual(google.who()["email"], "jake@example.com")

    def test_a_code_first_then_a_provider(self) -> None:
        code = Browser(self.service)
        code.code("dana@example.com")
        github = Browser(self.service)
        github.github(8, verified("Dana@Example.com"))
        self.assertEqual(code.who()["id"], github.who()["id"])

    def test_two_first_sign_ins_of_one_address_at_once_make_one_account(self) -> None:
        accounts = self.service.auth.accounts
        made = []
        self.service.dynamodb.before_transaction = lambda _writes: made.append(
            accounts.sign_in(Identity("email", "race@example.com", "race@example.com", "")))
        mine = accounts.sign_in(Identity("google", "g-race", "Race@Example.com", "Racer"))
        self.assertEqual([mine], made)
        self.assertEqual(accounts.account(mine)["identities"], ["email", "google"])

    def test_an_address_google_does_not_vouch_for_joins_nothing(self) -> None:
        held = Browser(self.service)
        held.code("erin@example.com")
        unverified = Browser(self.service)
        answered = unverified.google("g-2", "erin@example.com", email_verified=False)
        self.assertNotIn("cad_session", cookies(answered))
        self.assertIn("Google has no verified email address", answered["body"])


class GitHubAddressesTest(unittest.TestCase):
    """A new GitHub identity joins the account of its primary verified address, else of another verified one; only a
    verified address counts; and every verified address no account holds is claimed for its account."""

    def setUp(self) -> None:
        self.service = Service(secrets=SECRETS)

    def account_of(self, email: str) -> str:
        browser = Browser(self.service)
        browser.code(email)
        return browser.who()["id"]

    def test_another_verified_address_joins_and_the_primary_is_claimed(self) -> None:
        home = self.account_of("me@gmail.example")
        github = Browser(self.service)
        github.github(11, verified("me@work.example", "me@gmail.example"))
        self.assertEqual(github.who()["id"], home)
        self.assertEqual(github.who()["email"], "me@gmail.example")  # its own address stays the one it was made with
        # The primary is this account's now: a code to it signs in here.
        self.assertEqual(self.account_of("me@work.example"), home)

    def test_the_primary_decides_where_two_accounts_hold_its_addresses_and_neither_is_merged(self) -> None:
        primary, other = self.account_of("p@example.com"), self.account_of("a@example.com")
        github = Browser(self.service)
        github.github(12, verified("p@example.com", "a@example.com"))
        self.assertEqual(github.who()["id"], primary)
        self.assertEqual(self.account_of("a@example.com"), other, "an address another account holds stays its")

    def test_without_the_primary_the_first_held_address_alphabetically_decides(self) -> None:
        later, sooner = self.account_of("z@example.com"), self.account_of("b@example.com")
        github = Browser(self.service)
        github.github(13, verified("new@example.com", "z@example.com", "b@example.com"))
        self.assertEqual(github.who()["id"], sooner)
        self.assertNotEqual(github.who()["id"], later)

    def test_an_unverified_address_joins_nothing_nor_does_githubs_noreply(self) -> None:
        held = self.account_of("u@example.com")
        github = Browser(self.service)
        github.github(14, verified("fresh@example.com", "14+fresh@users.noreply.github.com",
                                   unverified=("u@example.com",)))
        self.assertNotEqual(github.who()["id"], held)
        self.assertEqual(github.who()["email"], "fresh@example.com")
        keys = self.service.dynamodb.items[AUTH.identities]
        self.assertFalse([key for key in keys if "noreply" in repr(key)])

    def test_a_primary_github_has_not_verified_gives_way_to_a_verified_one(self) -> None:
        held = self.account_of("second@example.com")
        github = Browser(self.service)
        github.github(15, [{"email": "first@example.com", "primary": True, "verified": False},
                           {"email": "second@example.com", "primary": False, "verified": True}])
        self.assertEqual(github.who()["id"], held)

    def test_no_verified_address_goes_on_by_a_code(self) -> None:
        github = Browser(self.service)
        answered = github.github(16, verified(unverified=("x@example.com",), primary="x@example.com"))
        self.assertNotIn("cad_session", cookies(answered))
        self.assertIn('value="x@example.com"', answered["body"])


class ConnectTest(unittest.TestCase):
    """A second sign-in method connected from the account page: an OAuth round trip bound to the session that asked."""

    def setUp(self) -> None:
        self.service = Service(secrets=SECRETS)
        self.me = Browser(self.service)
        self.me.google("g-me", "me@example.com", name="Me")
        self.account = self.me.who()["id"]

    def test_github_connected_signs_in_here_and_claims_its_addresses(self) -> None:
        page = self.me.page()["body"]
        self.assertIn("Connect GitHub", page)
        self.assertNotIn("Connect Google", page)
        back = self.me.connect("github", 21, verified("me@work.example"), login="mework")
        self.assertEqual((back["statusCode"], back["headers"]["location"]), (302, "/account?connected=github#methods"))
        self.assertIn("GitHub now signs in to this account.", self.me.page(connected="github")["body"])
        self.assertEqual(self.me.who()["identities"], ["google", "github"])
        # It signs in here, and so does a code to the address it vouched for.
        other = Browser(self.service)
        other.github(21, verified("me@work.example"), login="mework")
        self.assertEqual(other.who()["id"], self.account)
        coded = Browser(self.service)
        coded.code("me@work.example")
        self.assertEqual(coded.who()["id"], self.account)
        page = self.me.page()["body"]
        self.assertNotIn("Connect GitHub", page)
        self.assertIn("@mework · me@work.example", page)

    def test_google_connected_to_an_account_github_made(self) -> None:
        mine = Browser(self.service)
        mine.github(22, verified("gh@example.com"))
        back = mine.connect("google", "g-22", "gh-other@example.com")
        self.assertEqual(back["headers"]["location"], "/account?connected=google#methods")
        self.assertEqual(mine.who()["identities"], ["github", "google"])

    def test_the_link_is_the_sessions_own(self) -> None:
        mallory = Browser(self.service)
        mallory.code("mallory@example.com")
        theirs = parse_qs(urlsplit(mallory.connect_link("github")).query)["connect"][0]
        for name, query, jar in (("no proof", {"connect": ""}, self.me.jar()),
                                 ("a guess", {"connect": "0" * 64}, self.me.jar()),
                                 ("another session's", {"connect": theirs}, self.me.jar()),
                                 ("signed in to no one", {"connect": theirs}, [])):
            with self.subTest(name):
                answered = self.service.call("GET", "/signin/github", query=query, cookies=jar)
                self.assertEqual(answered["statusCode"], 403, re.findall(r"notice bad[^>]*>([^<]*)", answered["body"]))
                self.assertNotIn("cad_signin", cookies(answered))
                self.assertIn("Not connected", answered["body"])

    def test_the_callback_connects_only_for_the_session_that_asked(self) -> None:
        proof = parse_qs(urlsplit(self.me.connect_link("github")).query)["connect"][0]
        self.service.http.answers[GITHUB_TOKEN] = (200, {}, b'{"access_token": "gho_x"}')
        self.service.http.answers[("GET", "https://api.github.com/user")] = (200, {}, b'{"id": 23, "login": "m"}')
        self.service.http.answers[("GET", "https://api.github.com/user/emails")] = (
            200, {}, json.dumps(verified("m@example.com")).encode())
        mallory = Browser(self.service)
        mallory.code("mallory@example.com")
        other_session = self.service.session(self.account)  # the same account, another session
        for name, held in (("no session", []), ("another account's", [mallory.session]),
                           ("another session of the account", [other_session])):
            with self.subTest(name):
                started = self.service.call("GET", "/signin/github", query={"connect": proof}, cookies=self.me.jar())
                trip = cookies(started)["cad_signin"].split(";")[0]
                state = parse_qs(urlsplit(started["headers"]["location"]).query)["state"][0]
                answered = self.service.call("GET", "/signin/github/callback", query={"code": "c", "state": state},
                                             cookies=[*held, trip])
                self.assertEqual(answered["statusCode"], 403)
                self.assertNotIn("cad_session", cookies(answered))
                self.assertIn("nothing was connected", answered["body"])
        self.assertEqual(self.me.who()["identities"], ["google"])
        self.assertEqual(mallory.who()["identities"], ["email"])

    def test_an_identity_of_another_account_is_refused_and_nothing_changes(self) -> None:
        theirs = Browser(self.service)
        theirs.github(24, verified("them@example.com"))
        back = self.me.connect("github", 24, verified("them@example.com"), keep=False)
        self.assertEqual(back["statusCode"], 409)
        self.assertIn("already signs in to another cad.fun account", back["body"])
        self.assertEqual(self.me.who()["identities"], ["google"])
        self.assertEqual(theirs.who()["identities"], ["github"])

    def test_an_identity_whose_address_is_another_accounts_is_refused(self) -> None:
        theirs = Browser(self.service)
        theirs.code("shared@example.com")
        back = self.me.connect("github", 25, verified("shared@example.com"), keep=False)
        self.assertEqual(back["statusCode"], 409)
        self.assertIn("GitHub vouches for shared@example.com, the address of another cad.fun account", back["body"])
        self.assertEqual(self.me.who()["identities"], ["google"])
        self.assertIsNone(self.service.auth.accounts.identities.get(id="identity:github:25"))

    def test_one_connected_already_says_so(self) -> None:
        self.me.connect("github", 26, verified("me@example.com"))
        proof = connect_proof(self.me.session.split("=", 1)[1])
        again = self.me.github(26, verified("me@example.com"), query={"connect": proof})
        self.assertEqual(again["headers"]["location"], "/account?already=github#methods")
        self.assertIn("GitHub already signs in to this account.", self.me.page(already="github")["body"])

    def test_a_provider_with_no_verified_address_is_not_connected(self) -> None:
        back = self.me.connect("github", 27, verified(unverified=("x@example.com",), primary="x@example.com"),
                               keep=False)
        self.assertIn("so it was not connected", back["body"])
        self.assertEqual(self.me.who()["identities"], ["google"])

    def test_a_provider_not_set_up_offers_no_link(self) -> None:
        service = Service(secrets={"email-code-key": "k" * 43})
        browser = Browser(service)
        browser.code("solo@example.com")
        self.assertNotIn("?connect=", browser.page()["body"])
        self.assertNotIn("Remove", browser.page()["body"])  # its one way to sign in


class RemoveTest(unittest.TestCase):
    """A sign-in method removed, never the last."""

    def setUp(self) -> None:
        self.service = Service(secrets=SECRETS)
        self.me = Browser(self.service)
        self.me.google("g-me", "me@example.com")
        self.me.connect("github", 31, verified("me@work.example", "me@example.com"), login="me31")
        self.methods = {each["provider"]: each for each in self.service.auth.accounts.methods(self.me.who()["id"])}

    def test_the_confirm_page_says_what_goes(self) -> None:
        page = self.me.page(confirm="remove", id=self.methods["github"]["id"])["body"]
        self.assertIn("<h1>Remove GitHub?</h1>", page)
        self.assertIn("lets go of me@work.example", page)
        self.assertIn("It vouches for me@example.com, which this account keeps", page)
        self.assertEqual(self.me.page(confirm="remove", id="nothing")["body"].count("already gone"), 1)

    def test_removed_it_lets_go_of_the_address_it_alone_vouched_for(self) -> None:
        account = self.me.who()["id"]
        answered = self.me.post(action="remove", id=self.methods["github"]["id"])
        self.assertIn("GitHub no longer signs in to this account. This account let go of me@work.example.",
                      answered["body"])
        self.assertEqual(self.me.who()["identities"], ["google"])
        coded = Browser(self.service)
        coded.code("me@work.example")
        self.assertNotEqual(coded.who()["id"], account)

    def test_removed_it_joins_again_by_an_address_the_account_keeps(self) -> None:
        account = self.me.who()["id"]
        self.me.post(action="remove", id=self.methods["github"]["id"])
        # GitHub still vouches for this account's own address: one email address, one account.
        again = Browser(self.service)
        again.github(31, verified("me@work.example", "me@example.com"), login="me31")
        self.assertEqual(again.who()["id"], account)
        self.assertEqual(self.me.who()["identities"], ["google", "github"])

    def test_never_the_last(self) -> None:
        self.me.post(action="remove", id=self.methods["github"]["id"])
        page = self.me.page()["body"]
        self.assertNotIn('value="remove"', page)
        last = self.me.post(action="remove", id=self.methods["google"]["id"])
        self.assertEqual(last["statusCode"], 409)
        self.assertIn("one way to sign in", last["body"])
        self.assertEqual(self.me.who()["identities"], ["google"])
        self.assertIn("one way to sign in", self.me.page(confirm="remove", id=self.methods["google"]["id"])["body"])

    def test_a_removal_from_another_site_changes_nothing(self) -> None:
        answered = self.service.call("POST", "/account", headers={**FORM, "origin": "https://elsewhere.example"},
                                     cookies=self.me.jar(), body=form(action="remove", id=self.methods["github"]["id"]))
        self.assertEqual(answered["headers"]["location"], "/signin?next=%2Faccount")
        self.assertEqual(self.me.who()["identities"], ["google", "github"])

    def test_the_method_id_names_no_address(self) -> None:
        self.assertEqual(self.methods["github"]["id"], method_id("identity:github:31"))
        self.assertNotIn("@", self.methods["github"]["id"])


class NameTest(unittest.TestCase):
    """The provider's name, kept until the person sets one; GitHub's login is no name."""

    def setUp(self) -> None:
        self.service = Service(secrets=SECRETS)

    def test_the_providers_name_and_none_for_a_code_or_a_github_without_one(self) -> None:
        google, github, code = Browser(self.service), Browser(self.service), Browser(self.service)
        google.google("g-1", "a@example.com", name="Ada  Lovelace")
        github.github(41, verified("b@example.com"), login="babbage")
        code.code("c@example.com")
        self.assertEqual([each.who()["name"] for each in (google, github, code)], ["Ada Lovelace", "", ""])

    def test_a_later_sign_in_fills_a_name_but_never_changes_one_the_person_set(self) -> None:
        me = Browser(self.service)
        me.code("d@example.com")
        me.google("g-d", "d@example.com", name="Dana From Google")
        self.assertEqual(me.who()["name"], "Dana From Google")
        saved = me.post(action="name", name="  Dana\tScully ")
        self.assertIn("Your name was saved.", saved["body"])
        me.google("g-d", "d@example.com", name="Someone Else")
        self.assertEqual(me.who()["name"], "Dana Scully")
        me.post(action="name", name="")
        me.google("g-d", "d@example.com", name="Someone Else")
        self.assertEqual(me.who()["name"], "", "a name the person removed stays removed")

    def test_a_name_too_long_is_refused(self) -> None:
        me = Browser(self.service)
        me.code("e@example.com")
        refused = me.post(action="name", name="x" * 101)
        self.assertEqual(refused["statusCode"], 400)
        self.assertIn("at most 100 characters", refused["body"])

    def test_the_account_page_shows_and_escapes_it(self) -> None:
        me = Browser(self.service)
        me.google("g-f", "f@example.com", name='<b>Fox</b> "Mulder"')
        page = me.page()["body"]
        self.assertIn("<h1>&lt;b&gt;Fox&lt;/b&gt; &quot;Mulder&quot;</h1>", page)
        self.assertIn('value="&lt;b&gt;Fox&lt;/b&gt; &quot;Mulder&quot;"', page)


class UsernameTest(unittest.TestCase):
    """Every account has one unique username, made with no step of the person's and changed on the account page."""

    def setUp(self) -> None:
        self.service = Service(secrets=SECRETS)

    def test_made_from_the_github_login_else_the_name_else_the_address(self) -> None:
        github, google, code = Browser(self.service), Browser(self.service), Browser(self.service)
        github.github(51, verified("x1@example.com"), login="Octo_Cat", name="Not Used")
        google.google("g-51", "x2@example.com", name="Zoë Washburne")
        code.code("jake.smith+cad@example.com")
        self.assertEqual([each.who()["username"] for each in (github, google, code)],
                         ["octo-cat", "zoe-washburne", "jake-smith"])

    def test_a_username_taken_gains_a_suffix_and_a_reserved_one_is_skipped(self) -> None:
        first, second = Browser(self.service), Browser(self.service)
        first.code("sam@one.example")
        second.code("sam@two.example")
        self.assertEqual((first.who()["username"], second.who()["username"]), ("sam", "sam-2"))
        admin = Browser(self.service)
        admin.github(52, verified("admin@example.com"), login="admin", name="Alex Admin")
        self.assertEqual(admin.who()["username"], "alex-admin")
        bare = Browser(self.service)
        bare.code("a@example.com")  # nothing makes three characters
        self.assertEqual(bare.who()["username"], "user")

    def test_a_username_taken_while_an_account_is_made_is_never_given_twice(self) -> None:
        accounts = self.service.auth.accounts
        taken = []
        self.service.dynamodb.before_transaction = lambda _writes: taken.append(
            accounts.sign_in(Identity("email", "quinn@one.example", "quinn@one.example", "")))
        mine = accounts.sign_in(Identity("email", "quinn@two.example", "quinn@two.example", ""))
        self.assertEqual((accounts.account(taken[0])["username"], accounts.account(mine)["username"]),
                         ("quinn", "quinn-2"))

    def test_an_account_made_before_usernames_gets_one_when_next_read(self) -> None:
        me = Browser(self.service)
        me.code("old@example.com")
        account = me.who()["id"]
        accounts = self.service.auth.accounts
        accounts.identities.delete({"id": "username:old"})
        accounts.accounts.update({"id": account}, "REMOVE #username", {"#username": "username"}, None)
        self.assertNotIn("username", accounts.accounts.get(id=account))
        self.assertEqual(me.who()["username"], "old")
        self.assertEqual(accounts.identities.get(id="username:old")["account"], account)

    def test_changed_on_the_account_page_the_old_one_released(self) -> None:
        me, other = Browser(self.service), Browser(self.service)
        me.code("mike@example.com")
        other.code("other@example.com")
        self.assertEqual(me.who()["username"], "mike")
        changed = me.post(action="username", username=" @New-Name ")
        self.assertIn("Your username is now @new-name.", changed["body"])
        self.assertEqual(me.who()["username"], "new-name")
        self.assertIsNone(self.service.auth.accounts.identities.get(id="username:mike"))
        self.assertIn("Your username is now @mike.", other.post(action="username", username="mike")["body"])
        for typed, status, said in (("mike", 409, "That username is taken"), ("admin", 400, "kept for the service"),
                                    ("a--b", 400, "no two hyphens"), ("ab", 400, "3 to 30"),
                                    ("x" * 31, 400, "3 to 30"), ("-ab", 400, "beginning and ending"),
                                    ("new-name", 200, "That is your username already.")):
            with self.subTest(typed=typed):
                answered = me.post(action="username", username=typed)
                self.assertEqual(answered["statusCode"], status)
                self.assertIn(said, answered["body"])
        self.assertEqual(me.who()["username"], "new-name")

    def test_two_accounts_asking_for_one_username_at_once_get_it_once(self) -> None:
        me, other = Browser(self.service), Browser(self.service)
        me.code("mike@example.com")
        other.code("other@example.com")
        accounts = self.service.auth.accounts
        theirs = other.who()["id"]

        def meanwhile(_writes):  # after this request read the name as free, another account takes it
            self.assertEqual(accounts.set_username(theirs, "wanted"), "changed")

        self.service.dynamodb.before_transaction = meanwhile
        answered = me.post(action="username", username="wanted")
        self.assertEqual(answered["statusCode"], 409)
        self.assertEqual((me.who()["username"], other.who()["username"]), ("mike", "wanted"))

    def test_deleting_the_account_releases_its_username_identities_and_addresses(self) -> None:
        me = Browser(self.service)
        me.google("g-del", "del@example.com")
        me.connect("github", 53, verified("del@work.example"), login="deleter")
        account = me.who()["id"]
        username = me.who()["username"]
        deleted = self.service.call("DELETE", "/v1/account", cookies=me.jar(),
                                    headers={"content-type": "application/json", "origin": ORIGIN},
                                    body=b'{"confirm": "del@example.com"}')
        self.assertEqual(deleted["statusCode"], 204)
        # Free at once to everyone else, before the sweeper has run.
        other = Browser(self.service)
        other.code("someone@example.com")
        self.assertEqual(other.post(action="username", username=username)["statusCode"], 200)
        self.service.sweeps()
        left = [key for key, held in self.service.dynamodb.items[AUTH.identities].items() if account in json.dumps(held)]
        self.assertEqual(left, [])

    def test_the_rules(self) -> None:
        self.assertEqual(slug("  Ünïcode -- Näme!! "), "unicode-name")
        self.assertEqual(normal_username(" @Jake "), "jake")
        for name in ("abc", "a-b-c", "0day", "x" * 30):
            self.assertTrue(valid_username(name), name)
        for name in ("ab", "x" * 31, "-abc", "abc-", "a--b", "a_b", "ABC", "a.b", "api", "signin", "p"):
            self.assertFalse(valid_username(name), name)
        for route in ("home", "account", "signin", "signout", "device", "oauth", "mcp", "v1", "docs", "report",
                      "terms", "privacy", "acceptable-use", "install", "api", "p", "admin", "support", "cad"):
            self.assertIn(route, RESERVED)
        offered = candidates(login="", name="", email="x" * 40 + "@example.com")
        first = [next(offered) for _ in range(11)]
        self.assertEqual(first[0], "x" * 30)
        self.assertEqual(first[1], "x" * 28 + "-2")
        self.assertRegex(first[10], r"^x{25}-\d{4}$")
        self.assertTrue(all(valid_username(each) for each in first))


class WireTest(unittest.TestCase):
    def test_the_accounts_read_carries_its_name_and_username(self) -> None:
        service = Service()
        account = service.auth.accounts.sign_in(Identity("github", "61", "wire@example.com", "Wire Person",
                                                         login="wired"))
        read = payload(service.call("GET", "/v1/account", token=service.token(account)))
        self.assertEqual(read, {"id": account, "email": "wire@example.com", "name": "Wire Person",
                                "username": "wired", "identities": ["github"]})

    def test_the_account_pages_panels(self) -> None:
        service = Service(secrets=SECRETS)
        me = Browser(service)
        me.code("panel@example.com")
        page = me.page()["body"]
        for heading in ("Profile", "Sign-in methods", "Connected apps", "Personal tokens", "Delete the account"):
            self.assertIn(f"<h2>{heading}</h2>", page)
        self.assertIn('<section id="methods" class="panel">', page)
        # No name: the username heads the page, and is not said twice.
        self.assertIn('<h1>@panel</h1>\n<p class="muted">panel@example.com</p>', page)
        self.assertIn("An email code to panel@example.com signs in here too.", page)
        link = me.connect_link("google")
        self.assertEqual(link, f"/signin/google?connect={quote(connect_proof(me.session.split('=', 1)[1]), safe='')}")


if __name__ == "__main__":
    unittest.main()
