"""Sign-in on AWS (apps/hosted/service/cad_fun/auth), called through the function's adapter as its HTTP API calls
it: who is asking, the router's refusals, the authorization server (its metadata, registration, authorization with
PKCE, tokens, refresh and revocation), the device flow, email codes, GitHub, sessions, personal tokens and the
account, each answer held to the Worker's wire."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import re
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlsplit

from tests.python.hosted.aws_service import ORIGIN, VOUCH, Service, cookies, payload

from cad_fun.auth.signin import SIGNINS_A_MINUTE
from cad_fun.limits import AUTHORIZATIONS_A_MINUTE, FETCHES_A_MINUTE, TOKENS_A_MINUTE

FORM = {"content-type": "application/x-www-form-urlencoded"}
SAME = {**FORM, "origin": ORIGIN}
JSON_SAME = {"content-type": "application/json", "origin": ORIGIN}
SECRETS_SET = {"email-code-key": "k" * 43, "github-client-id": "gh-id", "github-client-secret": "gh-secret"}
STEP = b"ISO-10303-21;\nEND-ISO-10303-21;\n"


def form(**fields: str) -> bytes:
    return urlencode(fields).encode()


def pkce() -> tuple[str, str]:
    verifier = "v" * 50
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


class WhoTest(unittest.TestCase):
    """The three ways of asking, on the API's own routes."""

    def setUp(self) -> None:
        self.service = Service()
        self.alice = self.service.account("alice")
        self.service.document(self.alice, {"arm.step": STEP})

    def home(self, **options) -> dict:
        return self.service.call("GET", "/api/home", query={"place": "recents"}, **options)

    def test_a_personal_token_reads_and_its_scopes_bound_it(self) -> None:
        self.assertEqual(self.home(token=self.service.token(self.alice))["statusCode"], 200)
        reader = self.service.token(self.alice, ["cad:read"])
        self.assertEqual(self.home(token=reader)["statusCode"], 200)
        ident = payload(self.home(token=reader))["rows"][0]["id"]
        answered = self.service.call("POST", f"/api/documents/{ident}/preview", token=reader,
                                     headers={"x-cad-viewer": "1"})
        self.assertEqual(answered["statusCode"], 403)
        self.assertIn("cad:build", payload(answered)["error"])

    def test_no_credential_or_an_unknown_one_is_401_with_the_bearer_challenge(self) -> None:
        for token in (None, "cad_pat_" + "x" * 43, "nobody:grant:secret"):
            with self.subTest(token=token):
                answered = self.home(token=token)
                self.assertEqual(answered["statusCode"], 401)
                self.assertEqual(answered["headers"]["www-authenticate"], "Bearer")

    def test_the_browsers_session_reads_and_a_change_only_from_its_own_pages(self) -> None:
        session = self.service.session(self.alice)
        self.assertEqual(self.home(cookies=[session])["statusCode"], 200)
        ident = payload(self.home(cookies=[session]))["rows"][0]["id"]
        elsewhere = self.service.call("POST", f"/api/documents/{ident}/preview", cookies=[session],
                                      headers={"x-cad-viewer": "1", "origin": "https://elsewhere.example"})
        self.assertEqual(elsewhere["statusCode"], 401)
        here = self.service.call("POST", f"/api/documents/{ident}/preview", cookies=[session],
                                 body=b'{"values": {}, "page": "p"}',
                                 headers={"x-cad-viewer": "1", "origin": ORIGIN})
        self.assertEqual(here["statusCode"], 409)  # through to the route: no live worker

    def test_an_authorization_it_does_not_take_never_falls_back_to_the_cookie(self) -> None:
        session = self.service.session(self.alice)
        answered = self.home(cookies=[session], headers={"authorization": "Basic YTpi"})
        self.assertEqual(answered["statusCode"], 401)

    def test_a_suspended_account_is_refused_with_its_line(self) -> None:
        token = self.service.token(self.alice)
        self.service.auth.accounts.accounts.update({"id": self.alice}, "SET #s = :yes", {"#s": "suspended"},
                                                   {":yes": True})
        answered = self.home(token=token)
        self.assertEqual(answered["statusCode"], 403)
        self.assertIn("suspended", payload(answered)["error"])
        self.assertEqual(self.home(cookies=[self.service.session(self.alice)])["statusCode"], 401)


class RouterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = self.service.account("alice")

    def test_a_method_no_route_takes_is_405_with_allow(self) -> None:
        answered = self.service.call("PUT", "/oauth/authorize")
        self.assertEqual((answered["statusCode"], answered["headers"]["allow"]), (405, "GET, POST, HEAD"))
        self.assertEqual(payload(answered)["error"], "method_not_allowed")
        self.assertEqual(answered["headers"]["x-robots-tag"], "noindex, nofollow")

    def test_an_account_route_asks_who_calls(self) -> None:
        answered = self.service.call("GET", "/v1/account")
        self.assertEqual(answered["statusCode"], 401)
        self.assertEqual(answered["headers"]["www-authenticate"], "Bearer")
        # A stage names its own origin, and cad login told it: a bare one signs in to cad.fun.
        self.assertEqual(payload(answered), {"error": "unauthorized", "hint": f"Sign in to {ORIGIN} first: cad login "
                                                                              f"{ORIGIN}, or a token in CAD_TOKEN."})
        self.assertEqual(payload(self.service.call("GET", "/v1/account", host="cad.fun"))["hint"],
                         "Sign in to cad.fun first: cad login, or a token in CAD_TOKEN.")
        read = self.service.call("GET", "/v1/account", token=self.service.token(self.alice))
        self.assertEqual(payload(read), {"id": self.alice, "email": "alice@example.com", "name": "alice",
                                         "username": "alice", "identities": ["github"]})
        self.assertEqual(self.service.call("GET", "/v1/account", cookies=[self.service.session(self.alice)])[
            "statusCode"], 200)

    def test_a_session_route_answers_the_browser_alone(self) -> None:
        answered = self.service.call("GET", "/v1/tokens", token=self.service.token(self.alice))
        self.assertEqual(answered["statusCode"], 403)
        self.assertEqual(payload(answered)["hint"],
                         f"/v1/tokens answers only the browser signed in to {ORIGIN}, at /account.")
        self.assertEqual(payload(self.service.call("GET", "/v1/tokens", token=self.service.token(self.alice),
                                                   host="cad.fun"))["hint"],
                         "/v1/tokens answers only the browser signed in to cad.fun, at /account.")

    def test_other_paths_are_the_route_tables(self) -> None:
        self.assertEqual(self.service.call("GET", "/v2/account")["statusCode"], 404)


class MetadataTest(unittest.TestCase):
    def test_the_authorization_servers_metadata(self) -> None:
        answered = Service().call("GET", "/.well-known/oauth-authorization-server", headers={"origin": "https://app.example"})
        self.assertEqual(answered["statusCode"], 200)
        self.assertEqual(answered["headers"]["access-control-allow-origin"], "https://app.example")
        found = payload(answered)
        self.assertEqual(found["issuer"], ORIGIN)
        self.assertEqual(found["protected_resources"], [f"{ORIGIN}/v1", f"{ORIGIN}/mcp"])
        self.assertEqual(found["device_authorization_endpoint"], f"{ORIGIN}/oauth/device")
        self.assertEqual(found["grant_types_supported"],
                         ["authorization_code", "refresh_token", "urn:ietf:params:oauth:grant-type:device_code"])
        self.assertNotIn("private_key_jwt", found["token_endpoint_auth_methods_supported"])
        self.assertEqual(list(found)[-1], "device_authorization_endpoint")

    def test_the_configured_origin_is_the_issuer_wherever_it_is_asked(self) -> None:
        found = payload(Service(origin="https://cad.example").call("GET", "/.well-known/oauth-authorization-server"))
        self.assertEqual(found["issuer"], "https://cad.example")

    def test_the_protected_resources_metadata_at_both_paths(self) -> None:
        service = Service()
        for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            with self.subTest(path=path):
                answered = service.call("GET", path)
                self.assertEqual(payload(answered), {"resource": f"{ORIGIN}/mcp", "authorization_servers": [ORIGIN],
                                                     "scopes_supported": ["cad:read", "cad:build"],
                                                     "bearer_methods_supported": ["header"], "resource_name": "CAD"})
                self.assertEqual(answered["headers"]["pragma"], "no-cache")

    def test_a_preflight(self) -> None:
        answered = Service().call("OPTIONS", "/oauth/token", headers={"origin": "https://app.example"})
        self.assertEqual(answered["statusCode"], 204)
        self.assertEqual(answered["headers"]["access-control-allow-headers"], "Authorization, *")

    def test_the_mcp_resource_challenges_a_caller_without_its_token(self) -> None:
        service = Service()
        for token, error in ((None, ""), ("nobody:grant:x", ', error="invalid_token"')):
            with self.subTest(token=token):
                answered = service.call("POST", "/mcp", token=token)
                self.assertEqual(answered["statusCode"], 401)
                self.assertEqual(answered["headers"]["www-authenticate"],
                                 f'Bearer realm="OAuth", resource_metadata="{ORIGIN}/.well-known/oauth-protected-'
                                 f'resource/mcp"{error}, scope="cad:read cad:build"')
                self.assertTrue(payload(answered)["hint"].startswith(f"Sign in to {ORIGIN}: "))
        self.assertTrue(payload(service.call("POST", "/mcp", host="cad.fun"))["hint"].startswith("Sign in to cad.fun: "))
        token = service.token(service.account("alice"))
        self.assertEqual(payload(pinged(service, token)), {"jsonrpc": "2.0", "id": 1, "result": {}})


def pinged(service: Service, token: str) -> dict:
    """The MCP server's answer to a ping, called with ``token``."""
    return service.call("POST", "/mcp", token=token, headers={"content-type": "application/json"},
                        body=b'{"jsonrpc":"2.0","id":1,"method":"ping"}')


class AuthorizationTest(unittest.TestCase):
    """An app registered (RFC 7591), authorized by its person with PKCE, its tokens used, refreshed and revoked."""

    def setUp(self) -> None:
        self.service = Service()
        self.alice = self.service.account("alice")
        self.session = self.service.session(self.alice)

    def register(self, **meta) -> dict:
        body = json.dumps({"redirect_uris": ["https://app.example/callback"], "client_name": "An app",
                           "token_endpoint_auth_method": "none", **meta}).encode()
        return self.service.call("POST", "/oauth/register", body=body, headers={"content-type": "application/json"})

    def authorized(self, client: str, scope: str = "cad:read cad:build", resource: str | None = None) -> str:
        """The code the app is sent back with, once its person allowed it."""
        verifier, challenge = pkce()
        query = {"response_type": "code", "client_id": client, "redirect_uri": "https://app.example/callback",
                 "scope": scope, "state": "s1", "code_challenge": challenge, "code_challenge_method": "S256"}
        if resource:
            query["resource"] = resource
        asked = self.service.call("GET", "/oauth/authorize", query=query, cookies=[self.session])
        self.assertEqual(asked["statusCode"], 200, asked["body"])
        self.assertIn("An app wants to connect to your cad.fun account", asked["body"])
        handle = re.search(r'name="handle" value="([^"]+)"', asked["body"]).group(1)
        consent = [line.split(";")[0] for line in asked["cookies"] if line.startswith("__Host-oauth-consent-")]
        allowed = self.service.call("POST", "/oauth/authorize", cookies=[self.session, *consent], headers=SAME,
                                    body=urlencode([("handle", handle), ("decision", "allow"),
                                                    *[("scope", each) for each in scope.split()]]).encode())
        self.assertEqual(allowed["statusCode"], 302, allowed["body"])
        location = urlsplit(allowed["headers"]["location"])
        said = parse_qs(location.query)
        self.assertEqual((location.netloc, said["state"], said["iss"]), ("app.example", ["s1"], [ORIGIN]))
        self.verifier = verifier
        return said["code"][0]

    def token(self, **fields) -> dict:
        return self.service.call("POST", "/oauth/token", body=form(**fields), headers=FORM)

    def test_registration(self) -> None:
        answered = self.register()
        self.assertEqual(answered["statusCode"], 201)
        made = payload(answered)
        self.assertEqual(made["token_endpoint_auth_method"], "none")
        self.assertEqual(made["redirect_uris"], ["https://app.example/callback"])
        self.assertNotIn("client_secret", made)
        confidential = payload(self.register(token_endpoint_auth_method="client_secret_basic"))
        self.assertEqual(len(confidential["client_secret"]), 32)
        refused = self.register(redirect_uris=["javascript:alert(1)"])
        self.assertEqual(refused["statusCode"], 400)
        self.assertEqual(payload(refused)["error"], "invalid_client_metadata")
        self.assertEqual(self.service.call("POST", "/oauth/register", body=b"{",
                                           headers={"content-type": "application/json"})["statusCode"], 400)

    def test_the_code_flow_its_tokens_refresh_and_revocation(self) -> None:
        client = payload(self.register())["client_id"]
        code = self.authorized(client, resource=f"{ORIGIN}/v1")
        answered = self.token(grant_type="authorization_code", code=code, client_id=client,
                              redirect_uri="https://app.example/callback", code_verifier=self.verifier)
        self.assertEqual(answered["statusCode"], 200, answered["body"])
        self.assertEqual(answered["headers"]["cache-control"], "no-store")
        pair = payload(answered)
        self.assertEqual((pair["token_type"], pair["scope"]), ("bearer", "cad:read cad:build"))
        self.assertEqual(self.service.call("GET", "/v1/account", token=pair["access_token"])["statusCode"], 200)
        # A refresh rotates the pair, the one before still good until the next; a refresh token that worked once and
        # is refused now, used again, ends the grant.
        renewed = payload(self.token(grant_type="refresh_token", refresh_token=pair["refresh_token"], client_id=client))
        self.assertNotEqual(renewed["refresh_token"], pair["refresh_token"])
        self.assertEqual(self.service.call("GET", "/v1/account", token=renewed["access_token"])["statusCode"], 200)
        renewed = payload(self.token(grant_type="refresh_token", refresh_token=renewed["refresh_token"],
                                     client_id=client))
        stolen = self.token(grant_type="refresh_token", refresh_token=pair["refresh_token"], client_id=client)
        self.assertEqual((stolen["statusCode"], payload(stolen)["error"]), (400, "invalid_grant"))
        self.assertEqual(self.service.call("GET", "/v1/account", token=renewed["access_token"])["statusCode"], 401)
        self.assertEqual(self.service.auth.provider.grants(self.alice), [])

    def test_a_code_used_twice_ends_its_grant(self) -> None:
        client = payload(self.register())["client_id"]
        code = self.authorized(client, resource=f"{ORIGIN}/v1")
        exchange = {"grant_type": "authorization_code", "code": code, "client_id": client,
                    "redirect_uri": "https://app.example/callback", "code_verifier": self.verifier}
        pair = payload(self.token(**exchange))
        again = self.token(**exchange)
        self.assertEqual(payload(again), {"error": "invalid_grant", "error_description": "Authorization code already used"})
        self.assertEqual(self.service.call("GET", "/v1/account", token=pair["access_token"])["statusCode"], 401)

    def test_an_access_token_is_its_resources_alone(self) -> None:
        client = payload(self.register())["client_id"]
        code = self.authorized(client)  # no resource: the MCP server's
        pair = payload(self.token(grant_type="authorization_code", code=code, client_id=client,
                                  redirect_uri="https://app.example/callback", code_verifier=self.verifier))
        self.assertEqual(self.service.call("GET", "/v1/account", token=pair["access_token"])["statusCode"], 401)
        self.assertEqual(payload(pinged(self.service, pair["access_token"])), {"jsonrpc": "2.0", "id": 1, "result": {}})

    def test_revocation(self) -> None:
        client = payload(self.register())["client_id"]
        code = self.authorized(client, "cad:read", f"{ORIGIN}/v1")
        pair = payload(self.token(grant_type="authorization_code", code=code, client_id=client,
                                  redirect_uri="https://app.example/callback", code_verifier=self.verifier))
        self.assertEqual(pair["scope"], "cad:read")
        answered = self.service.call("POST", "/oauth/revoke", headers=FORM,
                                     body=form(token=pair["refresh_token"], client_id=client))
        self.assertEqual((answered["statusCode"], answered["body"]), (200, ""))
        self.assertEqual(self.service.call("GET", "/v1/account", token=pair["access_token"])["statusCode"], 401)

    def test_a_token_request_refused_says_why(self) -> None:
        answered = self.token(grant_type="authorization_code", code="x", client_id="nobody")
        self.assertEqual(answered["statusCode"], 401)
        self.assertEqual(payload(answered), {"error": "invalid_client", "error_description": "Client not found"})
        self.assertEqual(answered["headers"]["pragma"], "no-cache")
        wrong = self.service.call("POST", "/oauth/token", body=b"{}", headers={"content-type": "application/json"})
        self.assertEqual(payload(wrong)["error"], "invalid_request")

    def test_signed_out_the_authorization_leads_to_sign_in_and_back(self) -> None:
        client = payload(self.register())["client_id"]
        _, challenge = pkce()
        answered = self.service.call("GET", "/oauth/authorize", query={
            "response_type": "code", "client_id": client, "redirect_uri": "https://app.example/callback",
            "code_challenge": challenge, "code_challenge_method": "S256"})
        self.assertEqual(answered["statusCode"], 302)
        self.assertTrue(answered["headers"]["location"].startswith("/signin?next=%2Foauth%2Fauthorize%3F"))

    def test_a_denial_goes_back_to_the_app(self) -> None:
        client = payload(self.register())["client_id"]
        _, challenge = pkce()
        asked = self.service.call("GET", "/oauth/authorize", cookies=[self.session], query={
            "response_type": "code", "client_id": client, "redirect_uri": "https://app.example/callback",
            "state": "s2", "code_challenge": challenge, "code_challenge_method": "S256"})
        handle = re.search(r'name="handle" value="([^"]+)"', asked["body"]).group(1)
        consent = [line.split(";")[0] for line in asked["cookies"] if line.startswith("__Host-")]
        denied = self.service.call("POST", "/oauth/authorize", cookies=[self.session, *consent], headers=SAME,
                                   body=form(handle=handle, decision="deny"))
        self.assertEqual(parse_qs(urlsplit(denied["headers"]["location"]).query)["error"], ["access_denied"])


    def test_a_request_that_cannot_go_on_is_answered_here_never_redirected_to_the_app(self) -> None:
        # Any app registers its own redirect: a refusal sent there would make this address an open redirector.
        client = payload(self.register(redirect_uris=["https://evil.example/landing"]))["client_id"]
        for cookies_ in ([], [self.session]):
            with self.subTest(signed_in=bool(cookies_)):
                answered = self.service.call("GET", "/oauth/authorize", cookies=cookies_, query={
                    "client_id": client, "redirect_uri": "https://evil.example/landing", "response_type": "x",
                    "state": "s"})
                self.assertEqual(answered["statusCode"], 400)
                self.assertNotIn("location", answered["headers"])
                self.assertIn("This app was not connected", answered["body"])

    def test_an_apps_description_is_read_within_one_deadline_counted_by_address_and_a_failure_kept_a_minute(
            self) -> None:
        def asked(url: str, viewer: str = "203.0.113.7") -> dict:
            return self.service.call("GET", "/oauth/authorize", cookies=[self.session], viewer=viewer, query={
                "response_type": "code", "client_id": url, "redirect_uri": "https://app.example/callback",
                "code_challenge": pkce()[1], "code_challenge_method": "S256"})

        url = "https://app.example/client.json"
        self.assertIn("could not be verified", asked(url)["body"])  # no answer: refused, and kept a minute
        self.assertIn("could not be verified", asked(url)["body"])
        self.assertEqual([(each["url"], each["timeout"]) for each in self.service.http.asked], [(url, 5)])
        self.service.clock.now += 61
        asked(url)
        self.assertEqual(len(self.service.http.asked), 2)
        # Each document read for an address is counted before it is read: past the count, none is that minute.
        self.service.clock.now += 61
        for turn in range(FETCHES_A_MINUTE + 1):
            asked(f"https://app.example/c{turn}.json")
        self.assertEqual(len(self.service.http.asked), 2 + FETCHES_A_MINUTE)
        asked("https://app.example/other.json", viewer="198.51.100.9")  # another address's own count
        self.assertEqual(len(self.service.http.asked), 3 + FETCHES_A_MINUTE)


class AddressLimitTest(unittest.TestCase):
    """The routes no credential comes with, each counted by the caller's address in the function (the HTTP API's
    throttle is everyone's, so it is no caller's limit): 429 with ``Retry-After`` past the count, and another address
    answered as before."""

    def past(self, service: Service, method: str, path: str, most: int, **call) -> dict:
        for _ in range(most):
            self.assertNotEqual(service.call(method, path, **call)["statusCode"], 429)
        refused = service.call(method, path, **call)
        self.assertEqual(refused["statusCode"], 429, refused["body"])
        self.assertGreater(int(refused["headers"]["retry-after"]), 0)
        self.assertNotEqual(service.call(method, path, viewer="198.51.100.9", **call)["statusCode"], 429)
        return refused

    def test_the_sign_in_starts(self) -> None:
        both = {**SECRETS_SET, "google-client-id": "g-id", "google-client-secret": "g-secret"}
        for path in ("/signin/github", "/signin/google"):
            with self.subTest(path=path):
                self.past(Service(secrets=both), "GET", path, SIGNINS_A_MINUTE)
        self.past(Service(), "POST", "/oauth/device", SIGNINS_A_MINUTE, headers=FORM,
                  body=form(client_id="cad-cli", scope="cad:read"))

    def test_the_authorization_servers_routes(self) -> None:
        refused = self.past(Service(), "GET", "/oauth/authorize", AUTHORIZATIONS_A_MINUTE, query={"client_id": "x"})
        self.assertIn("This app was not connected", refused["body"])
        refused = self.past(Service(), "POST", "/oauth/token", TOKENS_A_MINUTE, headers=FORM,
                            body=form(grant_type="refresh_token", refresh_token="nothing"))
        self.assertEqual(payload(refused)["error"], "rate_limited")
        self.past(Service(), "POST", "/oauth/revoke", TOKENS_A_MINUTE, headers=FORM, body=form(token="nothing"))


class DeviceTest(unittest.TestCase):
    """The device flow ``cad login`` uses."""

    def setUp(self) -> None:
        self.service = Service()
        self.alice = self.service.account("alice")
        self.session = self.service.session(self.alice)

    def start(self, **fields) -> dict:
        return self.service.call("POST", "/oauth/device", headers=FORM, body=form(**fields))

    def poll(self, code: str) -> dict:
        return self.service.call("POST", "/oauth/token", headers=FORM, body=form(
            grant_type="urn:ietf:params:oauth:grant-type:device_code", device_code=code, client_id="cad-cli"))

    def test_start_poll_allow_and_the_tokens(self) -> None:
        answered = self.start(client_id="cad-cli", scope="cad:read cad:build", device_name="laptop", client="cad 1.0")
        self.assertEqual(answered["statusCode"], 200)
        flow = payload(answered)
        self.assertEqual(flow["verification_uri"], f"{ORIGIN}/device")
        self.assertEqual(flow["verification_uri_complete"], f"{ORIGIN}/device?code={flow['user_code']}")
        self.assertRegex(flow["user_code"], r"^[A-Z]{4}-[A-Z]{4}$")
        self.assertEqual((flow["expires_in"], flow["interval"]), (600, 5))
        waiting = self.poll(flow["device_code"])
        self.assertEqual((waiting["statusCode"], payload(waiting)["error"]), (400, "authorization_pending"))
        self.assertEqual(payload(self.poll(flow["device_code"]))["error"], "slow_down")
        page = self.service.call("GET", "/device", query={"code": flow["user_code"].lower()}, cookies=[self.session])
        self.assertEqual(page["statusCode"], 200)
        self.assertIn("laptop", page["body"])
        self.assertIn("203.0.113.7", page["body"])  # the viewer's address, as CloudFront gave it
        allowed = self.service.call("POST", "/device", cookies=[self.session], headers=SAME,
                                    body=form(code=flow["user_code"], decision="allow"))
        self.assertIn("Approved", allowed["body"])
        self.service.clock.now += 10
        tokens = payload(self.poll(flow["device_code"]))
        self.assertEqual(tokens["scope"], "cad:read cad:build")
        account = self.service.call("GET", "/v1/account", token=tokens["access_token"])
        self.assertEqual(payload(account)["id"], self.alice)
        self.assertEqual(payload(self.poll(flow["device_code"]))["error"], "invalid_grant")  # it answers once

    def allow(self, user_code: str) -> dict:
        return self.service.call("POST", "/device", cookies=[self.session], headers=SAME,
                                 body=form(code=user_code, decision="allow"))

    def test_a_poll_that_read_pending_as_the_person_allowed_writes_nothing_over_the_answer(self) -> None:
        flow = payload(self.start(client_id="cad-cli", scope="cad:read"))
        kv, get = self.service.auth.kv, self.service.auth.kv.get

        def read_then_allowed(pk: str, *args, **kwargs):
            found = get(pk, *args, **kwargs)
            if pk.startswith("device:") and kv.get is read_then_allowed:
                kv.get = get  # once: the person allows between this poll's read and its write
                self.assertIn("Approved", self.allow(flow["user_code"])["body"])
            return found

        kv.get = read_then_allowed
        try:
            first = self.poll(flow["device_code"])
        finally:
            kv.get = get
        self.assertEqual(first["statusCode"], 200, first["body"])  # read again: allowed, the tokens
        self.assertEqual(payload(self.poll(flow["device_code"]))["error"], "invalid_grant")

    def test_of_two_polls_that_read_allowed_one_alone_is_given_tokens(self) -> None:
        flow = payload(self.start(client_id="cad-cli", scope="cad:read"))
        self.allow(flow["user_code"])
        self.service.clock.now += 10
        kv, delete_if, answers = self.service.auth.kv, self.service.auth.kv.delete_if, []

        def other_poll_first(*args, **kwargs):
            if kv.delete_if is other_poll_first:
                kv.delete_if = delete_if  # once: the other poll, which read it allowed too, deletes it first
                answers.append(self.poll(flow["device_code"]))
            return delete_if(*args, **kwargs)

        kv.delete_if = other_poll_first
        try:
            answers.append(self.poll(flow["device_code"]))
        finally:
            kv.delete_if = delete_if
        self.assertEqual(sorted(each["statusCode"] for each in answers), [200, 400])
        self.assertEqual(payload(answers[1])["error"], "invalid_grant")

    def test_an_answer_is_written_only_over_a_flow_still_pending(self) -> None:
        flow = payload(self.start(client_id="cad-cli", scope="cad:read"))
        devices = self.service.auth.devices
        digest, pending = devices.waiting(flow["user_code"])
        self.assertTrue(devices.answer(digest, pending, None))  # denied in one browser ...
        self.assertFalse(devices.answer(digest, pending, self.alice))  # ... and not allowed over it in another
        self.assertEqual(payload(self.poll(flow["device_code"]))["error"], "access_denied")

    def test_a_denied_flow(self) -> None:
        flow = payload(self.start(client_id="cad-cli", scope="cad:read"))
        self.service.call("POST", "/device", cookies=[self.session], headers=SAME,
                          body=form(code=flow["user_code"], decision="deny"))
        self.assertEqual(payload(self.poll(flow["device_code"]))["error"], "access_denied")

    def test_its_refusals(self) -> None:
        other = self.start(client_id="someone", scope="cad:read")
        self.assertEqual((other["statusCode"], payload(other)["error"]), (401, "invalid_client"))
        none = self.start(client_id="cad-cli", scope="admin")
        self.assertEqual(payload(none), {"error": "invalid_scope", "error_description": "The scopes are cad:read and cad:build."})
        for _ in range(10):
            self.start(client_id="cad-cli", scope="cad:read")
        limited = self.start(client_id="cad-cli", scope="cad:read")
        self.assertEqual((limited["statusCode"], limited["headers"]["retry-after"]), (429, "60"))
        elsewhere = self.service.call("POST", "/oauth/device", headers=FORM, viewer="198.51.100.9",
                                      body=form(client_id="cad-cli", scope="cad:read"))
        self.assertEqual(elsewhere["statusCode"], 200)  # counted by its own address

    def test_signed_out_the_page_leads_to_sign_in(self) -> None:
        answered = self.service.call("GET", "/device", query={"code": "BCDF-GHJK"})
        self.assertEqual(answered["headers"]["location"], "/signin?next=%2Fdevice%3Fcode%3DBCDF-GHJK")
        unknown = self.service.call("GET", "/device", query={"code": "BCDF-GHJK"}, cookies=[self.session])
        self.assertEqual(unknown["statusCode"], 404)


class EmailTest(unittest.TestCase):
    """An email code: mailed, tried, and traded for a session."""

    def setUp(self) -> None:
        self.service = Service(secrets=SECRETS_SET)

    def mailed(self) -> str:
        text = self.service.ses.sent[-1]["Content"]["Simple"]["Body"]["Text"]["Data"]
        return re.search(r"\b\d{8}\b", text).group(0)

    def send(self, email: str = "Bob@Example.com") -> dict:
        return self.service.call("POST", "/signin/email", headers=SAME, body=form(email=email, next="/account"))

    def test_a_code_signs_in_once(self) -> None:
        sent = self.send()
        self.assertEqual(sent["statusCode"], 200)
        self.assertEqual(self.service.ses.sent[-1]["Destination"], {"ToAddresses": ["bob@example.com"]})
        held = cookies(sent)["cad_email"].split(";")[0]
        wrong = self.service.call("POST", "/signin/email/verify", headers=SAME, cookies=[held],
                                  body=form(code="00000000" if self.mailed() != "00000000" else "11111111"))
        self.assertEqual(wrong["statusCode"], 400)
        self.assertIn("4 tries left", wrong["body"])
        right = self.service.call("POST", "/signin/email/verify", headers=SAME, cookies=[held],
                                  body=form(code=self.mailed(), next="/account"))
        self.assertEqual((right["statusCode"], right["headers"]["location"]), (302, "/account"))
        session = cookies(right)["cad_session"]
        self.assertIn("HttpOnly; Secure; SameSite=Lax", session)
        account = self.service.call("GET", "/v1/account", cookies=[session.split(";")[0]])
        self.assertEqual(payload(account)["email"], "bob@example.com")
        self.assertEqual(payload(account)["identities"], ["email"])
        used = self.service.call("POST", "/signin/email/verify", headers=SAME, cookies=[held],
                                 body=form(code=self.mailed()))
        self.assertEqual(used["statusCode"], 400)

    def test_a_form_from_elsewhere_is_refused(self) -> None:
        answered = self.service.call("POST", "/signin/email", headers=FORM, body=form(email="bob@example.com"))
        self.assertEqual(answered["statusCode"], 403)
        self.assertEqual(self.service.ses.sent, [])

    def test_no_key_no_mail(self) -> None:
        service = Service()
        answered = service.call("POST", "/signin/email", headers=SAME, body=form(email="bob@example.com"))
        self.assertEqual(answered["statusCode"], 503)

    def test_the_page_offers_the_form_only_where_codes_are_mailed(self) -> None:
        form_shown = 'action="/signin/email"'
        self.assertIn(form_shown, self.service.call("GET", "/signin")["body"])
        # No mailer (no MAIL_FROM): GitHub alone, and nothing to fill in.
        unmailed = Service(secrets=SECRETS_SET, mail=False).call("GET", "/signin")["body"]
        self.assertNotIn(form_shown, unmailed)
        self.assertIn("Continue with GitHub", unmailed)
        # No way at all: said plainly.
        for mailer in (False, True):
            with self.subTest(mailer=mailer):
                service = Service(mail=mailer)
                bare = service.call("GET", "/signin")
                self.assertEqual(bare["statusCode"], 200)
                self.assertNotIn(form_shown, bare["body"])
                self.assertIn("Signing in is not set up here.", bare["body"])

    def test_a_provider_with_no_address_ends_where_no_code_is_mailed(self) -> None:
        service = Service(secrets=SECRETS_SET, mail=False)
        started = service.call("GET", "/signin/github", query={"next": "/account"})
        state = parse_qs(urlsplit(started["headers"]["location"]).query)["state"][0]
        service.http.answers[("POST", "https://github.com/login/oauth/access_token")] = (
            200, {}, b'{"access_token": "gho_x"}')
        service.http.answers[("GET", "https://api.github.com/user")] = (200, {}, b'{"id": 42, "login": "dana"}')
        service.http.answers[("GET", "https://api.github.com/user/emails")] = (200, {}, b"[]")
        back = service.call("GET", "/signin/github/callback", query={"code": "c", "state": state},
                            cookies=[cookies(started)["cad_signin"].split(";")[0]])
        self.assertNotIn('action="/signin/email"', back["body"])
        self.assertIn("signing in by email is not set up here", back["body"])
        self.assertNotIn("cad_session", cookies(back))

    def test_the_secrets_are_read_once(self) -> None:
        self.send()
        self.send("carol@example.com")
        self.assertEqual(self.service.ssm.reads, 1)


class GitHubTest(unittest.TestCase):
    def test_a_round_trip(self) -> None:
        service = Service(secrets=SECRETS_SET)
        started = service.call("GET", "/signin/github", query={"next": "/account"})
        self.assertEqual(started["statusCode"], 302)
        location = urlsplit(started["headers"]["location"])
        asked = parse_qs(location.query)
        self.assertEqual(location.netloc, "github.com")
        self.assertEqual(asked["redirect_uri"], [f"{ORIGIN}/signin/github/callback"])
        self.assertEqual(asked["scope"], ["read:user user:email"])
        trip = cookies(started)["cad_signin"].split(";")[0]
        service.http.answers[("POST", "https://github.com/login/oauth/access_token")] = (
            200, {}, b'{"access_token": "gho_x"}')
        service.http.answers[("GET", "https://api.github.com/user")] = (200, {}, b'{"id": 42, "login": "dana"}')
        service.http.answers[("GET", "https://api.github.com/user/emails")] = (
            200, {}, b'[{"email": "dana@example.com", "primary": true, "verified": true}]')
        back = service.call("GET", "/signin/github/callback", query={"code": "c", "state": asked["state"][0]},
                            cookies=[trip])
        self.assertEqual((back["statusCode"], back["headers"]["location"]), (302, "/account"))
        self.assertIn("cad_session", cookies(back))
        self.assertIn("Max-Age=0", cookies(back)["cad_signin"])
        self.assertIn(b"code_verifier=", service.http.asked[0]["body"])
        replay = service.call("GET", "/signin/github/callback", query={"code": "c", "state": asked["state"][0]},
                              cookies=[trip])
        self.assertEqual(replay["statusCode"], 400)

    def test_not_set_up(self) -> None:
        self.assertEqual(Service().call("GET", "/signin/github")["statusCode"], 404)


class SessionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = self.service.account("alice")
        self.session = self.service.session(self.alice)

    def test_a_use_an_hour_on_renews_it(self) -> None:
        answered = self.service.call("GET", "/v1/account", cookies=[self.session])
        self.assertNotIn("cookies", answered)
        self.service.clock.now += 3700
        renewed = self.service.call("GET", "/v1/account", cookies=[self.session])
        self.assertIn("Max-Age=2592000", cookies(renewed)["cad_session"])

    def test_sign_out(self) -> None:
        refused = self.service.call("POST", "/signout", cookies=[self.session], headers=FORM)
        self.assertEqual(refused["headers"]["location"], "/signin")
        self.assertEqual(self.service.call("GET", "/v1/account", cookies=[self.session])["statusCode"], 200)
        out = self.service.call("POST", "/signout", cookies=[self.session], headers=SAME, body=form(next="/account"))
        self.assertEqual(out["headers"]["location"], "/signin?next=%2Faccount")
        self.assertIn("Max-Age=0", cookies(out)["cad_session"])
        self.assertEqual(self.service.call("GET", "/v1/account", cookies=[self.session])["statusCode"], 401)
        page = self.service.call("GET", "/signin", cookies=["cad_signed_out=1"])
        self.assertIn("Signed out.", page["body"])
        self.assertEqual(page["headers"]["x-frame-options"], "DENY")

    def test_signed_in_the_sign_in_page_goes_on(self) -> None:
        answered = self.service.call("GET", "/signin", query={"next": "/account"}, cookies=[self.session])
        self.assertEqual(answered["headers"]["location"], "/account")


class PersonalTokenTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = Service()
        self.alice = self.service.account("alice")
        self.session = self.service.session(self.alice)

    def test_made_listed_used_and_revoked_by_the_browser(self) -> None:
        made = self.service.call("POST", "/v1/tokens", cookies=[self.session], headers=JSON_SAME,
                                 body=json.dumps({"name": "ci", "days": 30, "scopes": ["cad:read"]}).encode())
        self.assertEqual(made["statusCode"], 201)
        token = payload(made)
        self.assertRegex(token["token"], r"^cad_pat_[A-Za-z0-9_-]{43}$")
        self.assertEqual(token["scopes"], ["cad:read"])
        listed = payload(self.service.call("GET", "/v1/tokens", cookies=[self.session]))["tokens"]
        self.assertEqual([each["id"] for each in listed], [token["id"]])
        self.assertNotIn("token", listed[0])
        self.assertEqual(self.service.call("GET", "/v1/account", token=token["token"])["statusCode"], 200)
        other = self.service.call("DELETE", "/v1/tokens/nothing", cookies=[self.session], headers={"origin": ORIGIN})
        self.assertEqual(other["statusCode"], 404)
        gone = self.service.call("DELETE", f"/v1/tokens/{token['id']}", cookies=[self.session],
                                 headers={"origin": ORIGIN})
        self.assertEqual(gone["statusCode"], 204)
        self.assertEqual(self.service.call("GET", "/v1/account", token=token["token"])["statusCode"], 401)

    def test_refusals(self) -> None:
        bad = self.service.call("POST", "/v1/tokens", cookies=[self.session], headers=JSON_SAME,
                                body=json.dumps({"name": "ci", "days": 7}).encode())
        self.assertEqual(payload(bad)["hint"], "A token's days are null (it never expires), 30, 90 or 365.")
        elsewhere = self.service.call("POST", "/v1/tokens", cookies=[self.session],
                                      headers={"content-type": "application/json"}, body=b'{"name": "x"}')
        self.assertEqual(elsewhere["statusCode"], 401)

    def test_the_account_page_makes_one(self) -> None:
        page = self.service.call("POST", "/account", cookies=[self.session], headers=SAME,
                                 body=form(action="make", name="laptop", days="90"))
        self.assertEqual(page["statusCode"], 200)
        self.assertRegex(page["body"], r"<code>cad_pat_[A-Za-z0-9_-]{43}</code>")
        self.assertEqual(page["headers"]["content-security-policy"].split(";")[0], "default-src 'none'")


class AccountTest(unittest.TestCase):
    def test_deleting_the_account_deletes_everything_of_it(self) -> None:
        service = Service()
        alice = service.account("alice")
        bob = service.account("bob")
        service.document(alice, {"arm.step": STEP})
        service.document(bob, {"leg.step": STEP + b"bob"})
        service.token(alice)
        session = service.session(alice)
        wrong = service.call("DELETE", "/v1/account", cookies=[session], headers=JSON_SAME,
                             body=b'{"confirm": "bob@example.com"}')
        self.assertEqual(wrong["statusCode"], 400)
        answered = service.call("DELETE", "/v1/account", cookies=[session], headers=JSON_SAME,
                                body=b'{"confirm": "ALICE@example.com"}')
        self.assertEqual(answered["statusCode"], 204)
        self.assertIn("Max-Age=0", cookies(answered)["cad_session"])
        # Gone to its credentials at once; then deleted by the sweeper the answer called without waiting for it, all
        # of it but its tombstone (test_aws_sweep.py says the rest).
        self.assertEqual(service.call("GET", "/v1/account", cookies=[session])["statusCode"], 401)
        self.assertEqual(service.sweeps(), [{alice: "settling"}])
        tables = service.dynamodb.items
        held = [json.dumps(each) for name, table in tables.items() for each in table.values()]
        self.assertEqual([json.loads(each)["id"] for each in held if alice in each], [{"S": alice}])
        self.assertTrue([each for each in held if bob in each])
        self.assertFalse([key for _bucket, key in service.s3.objects if alice in key])
        self.assertTrue([key for _bucket, key in service.s3.objects if bob in key])
        # Signing in again with the same identity makes a new account.
        self.assertNotEqual(service.account("alice"), alice)

    def test_a_commit_numbers_the_feed_and_leaves_who_the_account_is(self) -> None:
        service = Service()
        alice = service.account("alice")
        service.document(alice, {"arm.step": STEP})
        service.document(alice, {"leg.step": STEP + b"2"})
        self.assertEqual(service.store.feed(alice)["seq"], 2)
        read = payload(service.call("GET", "/v1/account", token=service.token(alice)))
        self.assertEqual((read["email"], read["identities"]), ("alice@example.com", ["github"]))

    def test_the_account_page(self) -> None:
        service = Service()
        alice = service.account("alice")
        page = service.call("GET", "/account", cookies=[service.session(alice)])
        self.assertEqual(page["statusCode"], 200)
        self.assertIn("alice@example.com", page["body"])
        self.assertEqual(service.call("GET", "/account")["headers"]["location"], "/signin?next=%2Faccount")


class FrameTest(unittest.TestCase):
    """The pages the function writes itself wear the site's frame (``cad_fun/auth/frame.py``, which the site's build
    writes): its header, its one stylesheet and its footer, under a policy that allows that stylesheet alone."""

    ADDRESS = re.compile(r"[\w.+-]+@[\w-]+\.[a-z]+")

    def setUp(self) -> None:
        self.service = Service(secrets=SECRETS_SET)
        self.alice = self.service.account("alice")
        self.session = self.service.session(self.alice)

    def pages(self) -> dict[str, dict]:
        """A page of each kind: a card signed out, a card signed in, the account page, a method not connected, the page
        of nothing."""
        return {"signin": self.service.call("GET", "/signin"),
                "device": self.service.call("GET", "/device", cookies=[self.session]),
                "account": self.service.call("GET", "/account", cookies=[self.session]),
                "confirm": self.service.call("GET", "/account", query={"confirm": "revoke", "id": "none"},
                                             cookies=[self.session]),
                "not connected": self.service.call("GET", "/signin/github", query={"connect": "none"},
                                                   cookies=[self.session]),
                "nothing": self.service.call("GET", "/p/0b0a8f1e-3c56-4d0b-9a55-0e2f6d1c7a11")}

    def test_each_page_allows_its_one_stylesheet_by_its_hash_and_nothing_else(self) -> None:
        for name, page in self.pages().items():
            with self.subTest(page=name):
                styles = re.findall(r"<style>(.*?)</style>", page["body"], re.S)
                self.assertEqual(len(styles), 1)
                digest = base64.b64encode(hashlib.sha256(styles[0].encode()).digest()).decode()
                self.assertEqual(page["headers"]["content-security-policy"],
                                 f"default-src 'none'; style-src 'sha256-{digest}'; img-src 'self'; "
                                 "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
                self.assertNotRegex(page["body"], r"<script|\sstyle=|\son[a-z]+=|<link[^>]+stylesheet|@import|url\(")
                self.assertEqual((page["headers"]["x-frame-options"], page["headers"]["referrer-policy"],
                                  page["headers"]["cache-control"]), ("DENY", "same-origin", "no-store"))

    def test_each_page_wears_the_sites_header_and_footer(self) -> None:
        pages = self.pages()
        for name, page in pages.items():
            with self.subTest(page=name):
                self.assertIn('<a class="site-home" href="/" aria-label="text-to-cad home"><img class="site-mark" '
                              'src="/brand/logo-c.svg"', page["body"])
                self.assertIn('<a class="site-link" href="/docs">Docs</a>', page["body"])
                for link in ('<a href="/terms">Terms</a>', '<a href="/privacy">Privacy</a>',
                             '<a href="/acceptable-use">Acceptable use</a>'):
                    self.assertIn(link, page["body"].split('<footer class="site-footer">')[1])
        # The header's account links are the reader's: a member's dashboard, a visitor's sign-in, and neither on a
        # page of signing in itself.
        dashboard, signin = 'href="/home">Dashboard</a>', ">Sign in</a>"
        header = {name: page["body"].split("</header>")[0] for name, page in pages.items()}
        for name in ("device", "account", "confirm"):
            self.assertIn(dashboard, header[name])
        self.assertIn(signin, header["nothing"])
        self.assertNotIn(dashboard, header["signin"])
        self.assertNotIn(signin, header["signin"])
        # A page of one thing to do is a card; the account page is a page of settings.
        self.assertIn('<main class="site-stage site-text"><div class="site-card">', pages["signin"]["body"])
        self.assertIn('<main class="site-main site-text site-settings">', pages["account"]["body"])
        self.assertIn('<section class="panel danger"><h2>Delete the account</h2>', pages["account"]["body"])

    def test_every_address_a_page_prints_is_between_the_marks_a_proxy_leaves_alone(self) -> None:
        suspended = self.service.account("carol")
        self.service.moderation.suspend(self.service.store.tables.accounts, suspended, "it shared malware", "operator")
        sent = self.service.call("POST", "/signin/email", headers=SAME, body=form(email="bob@example.com"))
        for name, page in {**self.pages(), "code": sent}.items():
            with self.subTest(page=name):
                before, _, rest = page["body"].partition("<!--email_off-->")
                inside, _, after = rest.partition("<!--/email_off-->")
                self.assertTrue(inside.startswith("<main ") and inside.endswith("</main>"))
                self.assertIsNone(self.ADDRESS.search(before.split("</style>")[1] + after))
        self.assertIn("mailto:contact@cad.fun", self.pages()["signin"]["body"].split("<!--email_off-->")[1])
        self.assertIn("bob@example.com", sent["body"].split("<!--email_off-->")[1])

    def test_the_consent_pages_form_may_leave_and_no_other_part_of_its_policy_differs(self) -> None:
        body = json.dumps({"redirect_uris": ["https://app.example/callback"], "client_name": "An app",
                           "token_endpoint_auth_method": "none"}).encode()
        client = payload(self.service.call("POST", "/oauth/register", body=body,
                                           headers={"content-type": "application/json"}))["client_id"]
        asked = self.service.call("GET", "/oauth/authorize", cookies=[self.session], query={
            "response_type": "code", "client_id": client, "redirect_uri": "https://app.example/callback",
            "code_challenge": pkce()[1], "code_challenge_method": "S256"})
        self.assertEqual(asked["statusCode"], 200, asked["body"])
        signin = self.service.call("GET", "/signin")["headers"]["content-security-policy"]
        self.assertEqual(asked["headers"]["content-security-policy"] + "; form-action 'self'", signin)


class AdapterTest(unittest.TestCase):
    def test_the_source_address_is_the_http_apis_own(self) -> None:
        from cad_fun.function import request_of

        request = request_of({"rawPath": "/", "headers": {"x-cad-source-ip": "1.2.3.4"},
                              "requestContext": {"http": {"method": "GET", "sourceIp": "198.51.100.1"}}})
        self.assertEqual(request.header("x-cad-source-ip"), "198.51.100.1")

    def test_the_viewers_address_only_with_the_origin_secret(self) -> None:
        from cad_fun.function import request_of

        def asked(headers, secret=lambda: VOUCH):
            return request_of({"rawPath": "/", "headers": headers,
                               "requestContext": {"http": {"method": "GET", "sourceIp": "198.51.100.1"}}}, secret)

        vouched = asked({"x-viewer-address": "203.0.113.7", "x-cad-origin-secret": VOUCH})
        self.assertEqual(vouched.header("x-viewer-address"), "203.0.113.7")
        self.assertNotIn("x-cad-origin-secret", vouched.headers)  # the secret goes no further
        for headers in ({"x-viewer-address": "203.0.113.7"},
                        {"x-viewer-address": "203.0.113.7", "x-cad-origin-secret": "guessed"}):
            with self.subTest(headers=headers):
                self.assertNotIn("x-viewer-address", asked(headers).headers)
        self.assertNotIn("x-viewer-address", asked({"x-viewer-address": "203.0.113.7", "x-cad-origin-secret": VOUCH},
                                                   None).headers)

        def unreadable():
            raise OSError("SSM did not answer")

        with contextlib.redirect_stderr(io.StringIO()):
            failed = asked({"x-viewer-address": "203.0.113.7", "x-cad-origin-secret": VOUCH}, unreadable)
        self.assertNotIn("x-viewer-address", failed.headers)

    def test_a_request_that_did_not_come_through_cloudfront_is_refused_on_every_route(self) -> None:
        service = Service(origin="https://cad.example")
        alice = service.account("alice")
        session = service.session(alice)
        through = payload(service.call("POST", "/oauth/device", headers=FORM,
                                       body=form(client_id="cad-cli", scope="cad:read")))
        page = service.call("GET", "/device", query={"code": through["user_code"]}, cookies=[session])
        self.assertIn("203.0.113.7", page["body"])  # CloudFront's, vouched for
        token = service.token(alice)
        for method, path in (("POST", "/oauth/device"), ("GET", "/.well-known/oauth-authorization-server"),
                             ("GET", "/api/home"), ("POST", "/mcp"), ("GET", "/report"), ("GET", "/p/x"),
                             ("GET", "/signin"), ("GET", "/nowhere")):
            for headers in ({}, {"x-cad-origin-secret": "guessed"}):
                with self.subTest(path=path, headers=headers):
                    refused = service.call(method, path, token=token, headers=headers, direct=True, viewer="192.0.2.99")
                    self.assertEqual((refused["statusCode"], payload(refused)["hint"]), (403, "ask https://cad.example"))
        # A stage that keeps no origin secret (a stand-in's) refuses nothing.
        bare = Service(secrets={"origin-secret": ""})
        self.assertEqual(bare.call("GET", "/signin", direct=True)["statusCode"], 200)
        # But production never answers without it: a parameter deleted, or a stack made by hand, fails closed.
        with mock.patch.dict(os.environ, {"STAGE": "production"}), contextlib.redirect_stderr(io.StringIO()):
            for headers in ({}, {"x-cad-origin-secret": "guessed"}):
                with self.subTest(stage="production", headers=headers):
                    closed = bare.call("GET", "/signin", headers=headers, direct=True)
                    self.assertEqual((closed["statusCode"], payload(closed)["hint"]),
                                     (503, "send it again in a moment"))


class UnreadableSecretsTest(unittest.TestCase):
    """SSM does not answer: the origin secret every request is checked against cannot be read, so nothing is answered
    unchecked: every route is 503, to be asked again."""

    class Down:
        def get_parameters_by_path(self, **_asked):
            raise OSError("SSM did not answer")

    def test_every_route_answers_503(self) -> None:
        service = Service(ssm=self.Down(), origin="https://cad.example")
        alice = service.account("alice")
        with contextlib.redirect_stderr(io.StringIO()) as logged:
            for method, path, options in (("GET", "/.well-known/oauth-authorization-server", {}),
                                          ("GET", "/v1/account", {"token": service.token(alice)}),
                                          ("POST", "/mcp", {}), ("GET", "/signin", {}), ("GET", "/signin/github", {})):
                with self.subTest(path=path):
                    answered = service.call(method, path, **options)
                    self.assertEqual((answered["statusCode"], payload(answered)["hint"]),
                                     (503, "send it again in a moment"))
        self.assertIn("SSM did not answer", logged.getvalue())


if __name__ == "__main__":
    unittest.main()
