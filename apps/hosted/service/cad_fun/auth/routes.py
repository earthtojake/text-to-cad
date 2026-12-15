"""Sign-in's routes, each path and its wire, and who is asking (``Auth.ask``, ``who.Credentials``)
for every route of the service.

| Path | Methods | What |
| --- | --- | --- |
| ``/signin`` | GET | the ways to sign in |
| ``/signin/github``, ``/signin/google`` | GET | on to the provider, to sign in or (``connect``) to connect it |
| ``/signin/github/callback``, ``/signin/google/callback`` | GET | the provider's answer |
| ``/signin/email``, ``/signin/email/verify`` | POST | an email code mailed, and traded for a session |
| ``/signout`` | POST | the session ended |
| ``/device`` | GET, POST | the device flow's question, and the person's answer |
| ``/account`` | GET, POST | the account page and its changes: its name and username, its sign-in methods, tokens, apps |
| ``/.well-known/oauth-authorization-server`` | GET, OPTIONS | the authorization server's metadata (RFC 8414) |
| ``/.well-known/oauth-protected-resource[/mcp]`` | GET, OPTIONS | the MCP server's resource metadata (RFC 9728) |
| ``/oauth/authorize`` | GET, POST | an app's authorization request, and the person's answer |
| ``/oauth/token`` | POST, OPTIONS | the token endpoint, the device grant among its grants |
| ``/oauth/revoke`` | POST | revocation (RFC 7009) |
| ``/oauth/register`` | POST, OPTIONS | client registration (RFC 7591) |
| ``/oauth/device`` | POST | a device flow started (RFC 8628) |
| ``/v1/account`` | GET, DELETE | the account, read by a token or the browser; deleted by the browser |
| ``/v1/tokens`` | GET, POST | personal tokens, listed and made by the browser signed in |
| ``/v1/tokens/<id>`` | DELETE | a personal token revoked by the browser signed in |
| ``/mcp`` | any | the MCP server's resource: a caller without its token is challenged; the rest is the MCP server's (``mcp.py``) |

The router answers a method no route of the path takes (405, with ``Allow``), asks who calls where a route needs an
account (401 with ``WWW-Authenticate: Bearer`` for no one; 403 for a suspended account, and for a credential that is
not the browser's where only the browser may), and gives every answer the headers every answer carries. The session
cookie is a caller only where a route takes a session, and for a read of a route that takes the cookie too.
"""

from __future__ import annotations

import json
import re
import sys
import time
import traceback
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from ..storage import Store, Tables
from ..who import Asker, Credentials
from . import pages
from .accounts import NAME_LENGTH, Accounts, normal_email
from .basics import (REFUSALS, escape, fields, form_pairs, json_answer, next_path, origin_of, redirect, refuse,
                     same_origin, send, sha256, signing_in, url_encode)
from .device import DEVICE_SECONDS, Devices, normal_code
from .provider import (CLI, DEVICE_GRANT, REFRESH_SECONDS, AuthorizationError, CimdError, OAuthError, Provider, Site,
                       cors, scopes_of)
from .sessions import Sessions, connect_proof, session_cookie
from .settings import Http, Mailer, Settings
from .signin import Signin
from .store import AuthTables, Kv, Table
from .tokens import PREFIX, SCOPES, Refused, Tokens
from .usernames import MAXIMUM, MINIMUM

__all__ = ["Auth"]

_NO_CACHE = (("cache-control", "no-store"), ("pragma", "no-cache"))
_JSON = "application/json"
_UNKNOWN_CODE = "That code is unknown or has expired: run cad login again."
_GONE = "This account no longer exists: sign in again."
_READS = ("GET", "HEAD")
_PROVIDERS = {"github": "GitHub", "google": "Google"}
_LAST = "That is this account's one way to sign in: connect another before you remove it."
# What setting a username answers (``Accounts.set_username``), and its status.
_USERNAME = {
    "changed": ("", 200),
    "same": ("That is your username already.", 200),
    "invalid": (f"A username is {MINIMUM} to {MAXIMUM} lower-case letters, digits and hyphens, beginning and ending "
                "with a letter or a digit, with no two hyphens together: it was not changed.", 400),
    "reserved": ("That username is kept for the service itself: choose another.", 400),
    "taken": ("That username is taken: choose another.", 409),
    "gone": ("", 401),
}


class _Route:
    """A method of a route: who may call it (``public``, ``account``: any credential, or ``session``: the browser
    signed in alone), whether a read takes the session cookie too, and what answers (``handler(request, response)``,
    or ``handler(request, response, caller)`` where the route needs an account)."""

    __slots__ = ("access", "cookie", "handler")

    def __init__(self, handler: Callable, access: str = "public", cookie: bool = False) -> None:
        self.handler, self.access, self.cookie = handler, access, cookie


class Auth:
    """Sign-in's routes and who is asking, over the stack's tables (``tables``) and sign-in's own (``auth``)."""

    def __init__(self, *, dynamodb: Any, tables: Tables, auth: AuthTables, store: Store,
                 settings: Callable[[], Settings], mailer: Mailer | None, http: Http,
                 origins: tuple[str, str] = ("", ""), clock: Callable[[], float] = time.time) -> None:
        self.settings, self.store, self.clock = settings, store, clock
        self.origin, self.mcp_origin = origins
        # The MCP server, which the route table gives (``mcp.py``): ``serve_mcp(request, response, asker, challenge)``.
        self.serve_mcp: Callable[..., None] | None = None
        self.accounts = Accounts(dynamodb, tables.accounts, auth.identities, clock=clock)
        self.sessions = Sessions(dynamodb, auth.sessions, self.accounts, clock=clock)
        self.tokens = Tokens(dynamodb, tables.tokens, clock=clock)
        self.kv = Kv(Table(dynamodb, auth.oauth), clock)
        self.provider = Provider(self.kv, http, clock=clock)
        self.devices = Devices(self.kv, self.provider, clock=clock)
        self.signin = Signin(settings=settings, accounts=self.accounts, sessions=self.sessions, kv=self.kv,
                             codes=Table(dynamodb, auth.codes), mailer=mailer, http=http, clock=clock)
        self.credentials = Credentials(personal=self.tokens.caller, access=self._access,
                                       signed_in=self.sessions.signed_in, standing=self.accounts.standing)
        # No grant or token is made for an account that is gone or being deleted.
        self.provider.live = self.accounts.live
        # Starts the deletion of an account just marked as being deleted (the sweeper, called without waiting for
        # it; ``function`` gives it): where it is none, or fails, the sweeper's schedule finds the account queued.
        self.start_deletion: Callable[[str], None] | None = None
        # The service's limits (``limits.py``), which the route table gives: a client registration counted by address.
        self.limits: Any = None
        s = self.signin
        provider_metadata = {"GET": _Route(self.metadata), "OPTIONS": _Route(self.preflight)}
        resource_metadata = {"GET": _Route(self.resource_metadata), "OPTIONS": _Route(self.preflight)}
        self.routes: dict[str, dict[str, _Route]] = {
            # The pages: each asks for the session itself, and leads to /signin where there is none.
            "/signin": {"GET": _Route(s.signin_route)},
            "/signin/github": {"GET": _Route(lambda q, r: s.start(q, r, self.site(q).origin, "github"))},
            "/signin/github/callback": {"GET": _Route(lambda q, r: s.callback(q, r, self.site(q).origin, "github"))},
            "/signin/google": {"GET": _Route(lambda q, r: s.start(q, r, self.site(q).origin, "google"))},
            "/signin/google/callback": {"GET": _Route(lambda q, r: s.callback(q, r, self.site(q).origin, "google"))},
            "/signin/email": {"POST": _Route(s.email_send)},
            "/signin/email/verify": {"POST": _Route(s.email_verify)},
            "/signout": {"POST": _Route(s.signout_route)},
            "/device": {"GET": _Route(self.device_page), "POST": _Route(self.device_answer)},
            "/account": {"GET": _Route(self.account_page), "POST": _Route(self.account_action)},
            # The authorization server (RFC 8414, 6749, 7009, 7591, 8628). OPTIONS answers a browser's preflight.
            "/.well-known/oauth-authorization-server": provider_metadata,
            "/.well-known/oauth-protected-resource": resource_metadata,
            "/.well-known/oauth-protected-resource/mcp": resource_metadata,
            "/oauth/authorize": {"GET": _Route(self.authorize), "POST": _Route(self.consent)},
            "/oauth/token": {"POST": _Route(self.token), "OPTIONS": _Route(self.preflight)},
            "/oauth/revoke": {"POST": _Route(self.revoke)},
            "/oauth/register": {"POST": _Route(self.register), "OPTIONS": _Route(self.preflight)},
            "/oauth/device": {"POST": _Route(self.device_start)},
            # The account, read by a bearer token or the browser; deleted, and its personal tokens made, listed and
            # revoked, only by the browser signed in.
            "/v1/account": {"GET": _Route(self.account_read, "account", cookie=True),
                            "DELETE": _Route(self.account_delete, "session")},
            "/v1/tokens": {"GET": _Route(self.tokens_list, "session"), "POST": _Route(self.tokens_make, "session")},
        }

    # --- the router ----------------------------------------------------------------------------------------------

    def site(self, request: Any) -> Site:
        """The origins as this request reaches them: the environment's, else the request's own (never the secrets':
        a failure to read those leaves the metadata and every token check as they are)."""
        origin = self.origin or origin_of(request)
        return Site(origin, self.mcp_origin or origin)

    def answers(self, request: Any, response: Any) -> bool:
        """Whether ``request`` is one of sign-in's routes, its answer written where it is."""
        path = request.path
        methods = self.routes.get(path)
        if methods is None and path.startswith("/v1/tokens/") and path.count("/") == 3 and path != "/v1/tokens/":
            ident = unquote(path.rsplit("/", 1)[1])
            methods = {"DELETE": _Route(lambda q, r, caller: self.token_revoke(r, caller, ident), "session")}
        if methods is None and path == "/mcp":
            self._guarded(response, lambda: self.mcp(request, response))
            return True
        if methods is None:
            return False
        # An app's description is read for this request's caller only within its address's count (``limits``).
        self.provider.may_fetch = None if self.limits is None else (lambda: self.limits.fetch(request) is None)
        self._guarded(response, lambda: self._route(request, response, methods))
        return True

    @staticmethod
    def _guarded(response: Any, answer: Callable[[], None]) -> None:
        try:
            answer()
        except Exception as error:  # noqa: BLE001 -- a mistake of ours: logged whole, said by its kind alone
            traceback.print_exc(file=sys.stderr)
            if not response.written:
                json_answer(response, 500, {"error": "internal",
                                            "hint": f"The hosted service failed to answer ({type(error).__name__})."})

    def _route(self, request: Any, response: Any, methods: dict[str, _Route]) -> None:
        method = methods.get(request.method)  # HEAD is GET's
        if method is None:
            allowed = list(methods)
            if "GET" in allowed:
                allowed.append("HEAD")
            return refuse(response, "method_not_allowed", f"{request.path} takes {', '.join(allowed)}.", {},
                          [("allow", ", ".join(allowed))])
        if method.access == "public":
            return method.handler(request, response)
        caller = self.ask(request)
        if caller is not None and caller.via == "cookie" and method.access != "session" and not (
                method.cookie and request.method in _READS):
            caller = None
        if caller is not None and caller.suspended is not None:
            return refuse(response, "suspended", caller.suspended)
        if caller is None:
            name, login = signing_in(self.site(request).origin)
            return refuse(response, "unauthorized", f"Sign in to {name} first: {login}, or a token in CAD_TOKEN.",
                          {}, [("www-authenticate", "Bearer")])
        if method.access == "session" and caller.via != "cookie":
            return refuse(response, "forbidden", f"{request.path} answers only the browser signed in to "
                                                 f"{signing_in(self.site(request).origin)[0]}, at /account.")
        return method.handler(request, response, caller)

    def ask(self, request: Any) -> Asker | None:
        """Who calls: a personal token, an access token for the API, or the browser's session (``who``)."""
        return self.credentials.ask(request)

    def _access(self, request: Any, token: str) -> tuple[str, frozenset[str]] | None:
        site = self.site(request)
        found = self.provider.validate(site, site.api_resource, token)
        return (found["account"], frozenset(found["scope"])) if found else None

    def origin_secret(self) -> str | None:
        """The stage's origin secret, which vouches for the viewer's address CloudFront gives (``function``)."""
        return self.settings().origin_secret

    def renewal(self, request: Any, headers: dict[str, str], cookies: list[str]) -> str | None:
        """The cookie that renews the session ``request`` was answered for, where it was due (``Sessions``)."""
        try:
            return self.sessions.renewal(request, headers, cookies)
        finally:
            self.sessions.forget_requests()

    # --- the authorization server --------------------------------------------------------------------------------

    def preflight(self, request: Any, response: Any) -> None:
        send(response, 204, b"", "", cors(request))

    def metadata(self, request: Any, response: Any) -> None:
        json_answer(response, 200, self.provider.metadata(self.site(request)), cors(request), _JSON)

    def resource_metadata(self, request: Any, response: Any) -> None:
        """RFC 9728's document of the MCP server, at its own well-known path and at the bare one."""
        site = self.site(request)
        json_answer(response, 200, {"resource": site.mcp_resource, "authorization_servers": [site.origin],
                                    "scopes_supported": list(SCOPES), "bearer_methods_supported": ["header"],
                                    "resource_name": "CAD"}, cors(request, _NO_CACHE), _JSON)

    def _oauth(self, request: Any, response: Any, call: Callable[[], tuple[int, Any, list]]) -> tuple[int, Any]:
        """An endpoint's answer: JSON, or an empty one, or its error, each with CORS where an ``Origin`` asks."""
        try:
            status, payload, headers = call()
        except OAuthError as error:
            json_answer(response, error.status, error.payload(), cors(request, [*_NO_CACHE, *error.headers]), _JSON)
            return error.status, error.payload()
        if payload is None:
            send(response, status, b"", "", cors(request, headers))
        else:
            json_answer(response, status, payload, cors(request, [*_NO_CACHE, *headers]), _JSON)
        return status, payload

    def token(self, request: Any, response: Any) -> None:
        """``POST /oauth/token``: the device grant here; every other the authorization server's, a refresh watched for
        reuse. A refresh token that worked once and is refused now was rotated away: whoever holds it is not the
        client that rotated it, or that client lost a pair it was given. Either way its grant ends."""
        if self._too_many_tokens(request, response):
            return
        form = dict(reversed(form_pairs(request.body())))  # the first of a name, as URLSearchParams.get reads it
        site = self.site(request)
        if form.get("grant_type") == DEVICE_GRANT:
            status, payload = self.devices.poll(site, form)
            return json_answer(response, status, payload)
        status, payload = self._oauth(request, response, lambda: self.provider.token(site, request))
        if form.get("grant_type") != "refresh_token":
            return
        presented = form.get("refresh_token") or ""
        used = f"refresh-used:{sha256(presented)}"
        if 200 <= status < 300:
            self.kv.put(used, "1", ttl=REFRESH_SECONDS)
        elif status == 400 and isinstance(payload, dict) and payload.get("error") == "invalid_grant" \
                and self.kv.get(used):
            account, _, rest = presented.partition(":")
            grant = rest.partition(":")[0]
            if account and grant:
                self.provider.revoke_grant(account, grant)
            self.kv.delete(used)

    def revoke(self, request: Any, response: Any) -> None:
        """``POST /oauth/revoke``: RFC 7009's revocation, which the token endpoint answers."""
        if self._too_many_tokens(request, response):
            return
        site = self.site(request)
        self._oauth(request, response, lambda: self.provider.token(site, request))

    def _too_many_tokens(self, request: Any, response: Any) -> bool:
        """Whether ``request``'s address is past its token requests a minute (``limits``): answered 429 where it is."""
        wait = self.limits.token(request) if self.limits is not None else None
        if wait is not None:
            refuse(response, "rate_limited", "Too many token requests from here: wait a minute.", {},
                   cors(request, [*_NO_CACHE, ("retry-after", str(wait))]))
        return wait is not None

    def register(self, request: Any, response: Any) -> None:
        """``POST /oauth/register``: RFC 7591's registration; 429 past an address's registrations an hour."""
        wait = self.limits.registration(request) if self.limits is not None else None
        if wait is not None:
            return refuse(response, "rate_limited", "Too many client registrations from here: wait an hour.", {},
                          cors(request, [("retry-after", str(wait))]))
        self._oauth(request, response,
                    lambda: (*self.provider.register(request.body(), request.header("content-length")), []))

    @staticmethod
    def _here(request: Any) -> str:
        """The request's path and query, as a page's ``next`` names it."""
        query = url_encode(list(request.query))
        return request.path + (f"?{query}" if query else "")

    def authorize(self, request: Any, response: Any) -> None:
        """``GET /oauth/authorize``: an app asks to act for the person; signed in, they are asked whether it may. 429
        past the address's authorizations a minute. A request that cannot go on is answered here, never by a redirect
        to the app: the person has not seen the question yet, and any app registers its own redirect, so a redirect
        from this address would lead anywhere (RFC 9700's open redirector). Only the person's answer (``consent``)
        goes back to the app."""
        wait = self.limits.authorization(request) if self.limits is not None else None
        if wait is not None:
            return pages.consent_failed(response, "Too many requests from here: wait a minute.", 429,
                                        [("retry-after", str(wait))])
        site = self.site(request)
        try:
            asked = self.provider.parse(site, request.query)
        except AuthorizationError as error:
            return pages.consent_failed(response, error.description)
        except CimdError:
            return pages.consent_failed(response, "This app could not be verified: its description could not be read.")
        session = self.sessions.signed_in(request)
        if not session:
            return redirect(response, f"/signin?next={quote(self._here(request), safe='')}")
        details = self.provider.describe(site, asked)
        handle, headers = self.provider.begin(asked)
        pages.consent_page(response, details, handle, headers,
                           self.accounts.person(session[0]) or {"email": "", "name": ""}, self._here(request))

    def consent(self, request: Any, response: Any) -> None:
        """``POST /oauth/authorize``: the person's answer. Allowed, the app's grant is made for the scopes the form
        carries. The service's own page posted by a browser no longer signed in goes to sign in and back to the
        question it was answering."""
        site = self.site(request)
        session = self.sessions.signed_in(request)
        pairs = form_pairs(request.body())
        form = dict(reversed(pairs))
        if not session:
            asked = next_path(form.get("asked"), "")
            if same_origin(request) and asked.startswith("/oauth/authorize?"):
                return redirect(response, f"/signin?next={quote(asked, safe='')}")
            return pages.consent_failed(response, "Sign in to cad.fun again, then start from the app.", 401)
        handle = form.get("handle") or ""
        try:
            if form.get("decision") != "allow":
                location, headers = self.provider.deny(site, request, handle)
                return redirect(response, location, headers)
            kept = scopes_of([value for name, value in pairs if name == "scope"])
            if not kept:
                return pages.consent_failed(response, "Allow at least one of the scopes, or deny.")
            approved, headers = self.provider.approve(request, handle, kept)
            location = self.provider.complete(site, approved, session[0], approved["scope"])
            return redirect(response, location, headers)
        except AuthorizationError as error:
            return pages.consent_failed(response, error.description)

    # --- the device flow -----------------------------------------------------------------------------------------

    def device_start(self, request: Any, response: Any) -> None:
        """``POST /oauth/device``: a new flow for ``cad login``."""
        form = dict(reversed(form_pairs(request.body())))
        if form.get("client_id") != CLI:
            return json_answer(response, 401, {"error": "invalid_client",
                                               "error_description": f"Only {CLI} signs in by a device code."})
        if not scopes_of(form.get("scope")):
            return json_answer(response, 400, {"error": "invalid_scope",
                                               "error_description": "The scopes are cad:read and cad:build."})
        if not self.signin.allowed(request):
            return refuse(response, "rate_limited", "Too many sign-ins from here: wait a minute.", {},
                          [("retry-after", "60")])
        status, payload = self.devices.start(self.site(request), request, form)
        json_answer(response, status, payload)

    def device_page(self, request: Any, response: Any) -> None:
        """``GET /device``: behind the session, the code to enter, or the code given and the question."""
        session = self.sessions.signed_in(request)
        if not session:
            return redirect(response, f"/signin?next={quote(self._here(request), safe='')}")
        typed = request.query.get("code")
        if typed is None:
            return pages.device_page(response)
        found = self.devices.waiting(typed)
        if not found:
            return pages.device_page(response, refusal=_UNKNOWN_CODE, status=404)
        flow = found[1]
        pages.device_page(response, code=flow["user_code"], who=self.accounts.person(session[0]),
                          ago=self.clock() * 1000 - (flow["expires"] - DEVICE_SECONDS * 1000),
                          asked=self.devices.asked(flow["user_code"]))

    def device_answer(self, request: Any, response: Any) -> None:
        """``POST /device``: the person's answer to a code. A browser no longer signed in goes to sign in and comes
        back to the code it was answering."""
        session = self.sessions.signed_in(request)
        given = fields(request)
        if not session:
            code = normal_code(given.get("code", ""))
            return redirect(response, f"/signin?next={quote(f'/device?code={code}' if code else '/device', safe='')}")
        if not self.signin.allowed(request):
            return pages.device_page(response, refusal="Too many tries from here: wait a minute.", status=429)
        found = self.devices.waiting(given.get("code", ""))
        if not found:
            return pages.device_page(response, refusal=_UNKNOWN_CODE, status=404)
        allowed = given.get("decision") == "allow"
        if not self.devices.answer(found[0], found[1], session[0] if allowed else None):
            return pages.device_page(response, refusal=_UNKNOWN_CODE, status=404)  # answered already, elsewhere
        pages.device_done(response, allowed)

    # --- the account ---------------------------------------------------------------------------------------------

    def account_of(self, account: str) -> dict[str, Any] | None:
        """The account as the API answers it: who it is (its address, its name and its username, given one here where
        it has none yet) and how it signs in; None where there is none. (No plan, limits or usage: this service has
        no quotas yet.)"""
        found = self.accounts.ensure_username(account)
        if not found:
            return None
        return {"id": account, "email": found["email"], "name": found.get("name") or "",
                "username": found.get("username") or "",
                "identities": list(dict.fromkeys(found.get("identities") or []))}

    def account_read(self, request: Any, response: Any, caller: Asker) -> None:
        """``GET /v1/account``."""
        found = self.account_of(caller.account)
        if not found:
            return refuse(response, "unauthorized", _GONE)
        json_answer(response, 200, found)

    def delete_account(self, account: str) -> None:
        """Deletes ``account``: marked as being deleted now, so no credential of it is taken from this moment (its
        sessions, personal tokens, grants and access tokens alike) and nothing of it changes; then the sweeper,
        started without waiting for it, deletes everything of it (``sweeper.py``)."""
        if not self.accounts.begin_deletion(account) or self.start_deletion is None:
            return
        try:
            self.start_deletion(account)
        except Exception:  # noqa: BLE001 -- logged: the sweeper's schedule finds the account queued
            traceback.print_exc(file=sys.stderr)

    def _confirms(self, account: str, confirm: Any) -> bool | None:
        """Whether ``confirm`` is the account's email, as deleting it asks (in any case); None where there is no
        account."""
        found = self.accounts.account(account)
        if not found:
            return None
        return isinstance(confirm, str) and normal_email(confirm) == found["email"]

    def account_delete(self, request: Any, response: Any, caller: Asker) -> None:
        """``DELETE /v1/account {"confirm": "<the account's email>"}``: 204 at once, the account gone to every
        credential, and the browser's session ended; its data is deleted after (``delete_account``)."""
        body = _json_of(request)
        confirmed = self._confirms(caller.account, body.get("confirm") if isinstance(body, dict) else None)
        if confirmed is None:
            return refuse(response, "unauthorized", _GONE)
        if not confirmed:
            return refuse(response, "bad_request", "Send {\"confirm\": \"<this account's email>\"}: deleting the account "
                                                   "deletes every file, share and token of it, and cannot be undone.")
        self.delete_account(caller.account)
        send(response, 204, b"", "", [("set-cookie", session_cookie(None))])

    def tokens_list(self, request: Any, response: Any, caller: Asker) -> None:
        """``GET /v1/tokens``."""
        json_answer(response, 200, {"tokens": self.tokens.listed(caller.account)})

    def tokens_make(self, request: Any, response: Any, caller: Asker) -> None:
        """``POST /v1/tokens {name, days, scopes?}``: 201 and the token, shown this once."""
        body = _json_of(request)
        if not isinstance(body, dict):
            return refuse(response, "bad_request", 'Send a JSON object: {"name", "days"}.')
        try:
            made = self.tokens.make(caller.account, body)
        except Refused as refused:
            return refuse(response, refused.word, refused.hint, refused.more)
        json_answer(response, 201, made)

    def token_revoke(self, response: Any, caller: Asker, ident: str) -> None:
        """``DELETE /v1/tokens/<id>``: 204."""
        if not self.tokens.revoke(caller.account, ident):
            return refuse(response, "not_found", "This account holds no such token.")
        send(response, 204)

    def connected(self, account: str) -> list[dict[str, Any]]:
        """The computers and apps that act for ``account``, the newest first."""
        apps = []
        for grant in self.provider.grants(account):
            about = {"id": grant["id"], "scopes": list(grant["scope"]), "since": _iso(grant["createdAt"])}
            if grant["clientId"] == CLI:
                apps.append({**about, "name": "cad", "claimed": False})
            elif grant["clientId"].startswith("https://"):
                apps.append({**about, "name": urlsplit(grant["clientId"]).hostname or grant["clientId"],
                             "claimed": False})
            else:
                client = self.kv.get(f"client:{grant['clientId']}") or {}
                apps.append({**about, "name": client.get("clientName") or "An app with no name", "claimed": True})
        return sorted(apps, key=lambda each: each["since"], reverse=True)

    def account_page(self, request: Any, response: Any) -> None:
        """``GET /account``, or with ``confirm=<disconnect|revoke|remove>&id=<id>`` the page that confirms that change;
        ``connected=<provider>`` or ``already=<provider>`` say how connecting one ended."""
        session = self.sessions.signed_in(request)
        if not session:
            return redirect(response, "/signin?next=%2Faccount")
        action = request.query.get("confirm")
        if action in ("disconnect", "revoke", "remove"):
            return self._confirm(response, session, action, request.query.get("id") or "")
        notice = ""
        for word, said in (("connected", "now signs in to this account."), ("already", "already signs in to this "
                                                                                       "account.")):
            provider = request.query.get(word)
            if provider in _PROVIDERS:
                notice = _good(f"{_PROVIDERS[provider]} {said}")
        self._account(response, session, notice)

    def _settings(self) -> Settings:
        try:
            return self.settings()
        except Exception:  # noqa: BLE001 -- logged whole; the page answers without the providers
            traceback.print_exc(file=sys.stderr)
            return Settings()

    def _account(self, response: Any, session: tuple[str, str], notice: str = "", status: int = 200) -> None:
        account = session[0]
        found = self.account_of(account)
        if not found:
            return redirect(response, "/signin?next=%2Faccount")
        methods = self.accounts.methods(account)
        settings = self._settings()
        held = {method["provider"] for method in methods}
        proof = quote(connect_proof(session[1]), safe="")
        connect = [(provider, f"/signin/{provider}?connect={proof}") for provider, on in
                   (("github", settings.github), ("google", settings.google)) if on and provider not in held]
        pages.account_page(response, found, self.tokens.listed(account), self.connected(account), notice, status,
                           methods=methods, connect=connect, addresses=self.accounts.addresses(account),
                           mail=self.signin.mails(settings))

    def _confirm(self, response: Any, session: tuple[str, str], action: str, ident: str) -> None:
        account = session[0]
        if action == "remove":
            return self._confirm_removal(response, session, ident)
        if action == "disconnect":
            app = next((each for each in self.connected(account) if each["id"] == ident), None)
            if not app:
                return self._account(response, session, _bad("That app was already gone."))
            return pages.confirm_page(response, f"Disconnect {app['name']}?", "<p>It is signed out at once, and can do "
                                      "nothing more with this account until you connect it again, which asks you "
                                      "again. Nothing of the account is deleted.</p>", action, ident, "Disconnect")
        token = next((each for each in self.tokens.listed(account) if each["id"] == ident), None)
        if not token:
            return self._account(response, session, _bad("That token was already gone."))
        pages.confirm_page(response, f"Revoke the token {token['name']}?", "<p>Whatever uses it is refused from then "
                           "on; a new token is a new secret to set where this one was. It cannot be undone.</p>",
                           action, ident, "Revoke")

    def _confirm_removal(self, response: Any, session: tuple[str, str], ident: str) -> None:
        planned = self.accounts.removal(session[0], ident)
        if planned is None:
            return self._account(response, session, _bad("That sign-in method was already gone."))
        if planned["last"]:
            return self._account(response, session, _bad(_LAST))
        label, detail = pages.method_label(planned["method"])
        said = [f"<p>{escape(label)} ({escape(detail)}) no longer signs in to this account. Nothing of the account is "
                "deleted, and every browser, computer and app signed in stays signed in.</p>"]
        if planned["released"]:
            said.append(f"<p>This account lets go of {escape(', '.join(planned['released']))}: an email code to it "
                        "no longer signs in here.</p>")
        if planned["kept"]:
            said.append(f"<p>It vouches for {escape(', '.join(planned['kept']))}, which this account keeps, so a later "
                        f"sign-in with {escape(label)} signs in to this account: one email address is one account.</p>")
        pages.confirm_page(response, f"Remove {label}?", "".join(said), "remove", ident, "Remove")

    def account_action(self, request: Any, response: Any) -> None:
        """``POST /account``: set the name (``action=name``, ``name``) or the username (``action=username``,
        ``username``); remove a sign-in method (``action=remove``, ``id``); make a token (``action=make``, ``name``,
        ``days``, ``build``) or revoke one (``action=revoke``, ``id``); disconnect a computer or an app
        (``action=disconnect``, ``id``: its grant's); or delete the account (``action=delete-account``, ``confirm``:
        its email)."""
        session = self.sessions.signed_in(request)
        if not session:
            return redirect(response, "/signin?next=%2Faccount")
        account, given = session[0], fields(request)
        action = given.get("action")
        if action == "name":
            kept = self.accounts.set_name(account, given.get("name", ""))
            if kept is None:
                return self._account(response, session, _bad(f"A name is at most {NAME_LENGTH} characters: it was "
                                                              "not changed."), 400)
            return self._account(response, session, _good("Your name was saved." if kept else "Your name was removed."))
        if action == "username":
            outcome = self.accounts.set_username(account, given.get("username", ""))
            said, status = _USERNAME[outcome]
            if outcome == "gone":
                return redirect(response, "/signin?next=%2Faccount")
            if outcome == "changed":
                found = self.accounts.account(account) or {}
                said = f"Your username is now @{found.get('username', '')}."
            return self._account(response, session, (_good if status == 200 else _bad)(said), status)
        if action == "remove":
            planned = self.accounts.removal(account, given.get("id", ""))
            outcome, released = self.accounts.remove(account, given.get("id", ""))
            if outcome == "last":
                return self._account(response, session, _bad(_LAST), 409)
            if outcome != "removed" or planned is None:
                return self._account(response, session, _bad("That sign-in method was already gone."))
            label, _detail = pages.method_label(planned["method"])
            return self._account(response, session, _good(
                f"{label} no longer signs in to this account."
                + (f" This account let go of {', '.join(released)}." if released else "")))
        if action == "revoke":
            if self.tokens.revoke(account, given.get("id", "")):
                return self._account(response, session, _good("The token was revoked."))
            return self._account(response, session, _bad("That token was already gone."))
        if action == "disconnect":
            if any(grant["id"] == given.get("id") for grant in self.provider.grants(account)):
                self.provider.revoke_grant(account, given["id"])
                return self._account(response, session, _good("It was disconnected, and is signed out."))
            return self._account(response, session, _bad("That app was already gone."))
        if action == "delete-account":
            confirmed = self._confirms(account, given.get("confirm"))
            if confirmed is None:
                return redirect(response, "/signin?next=%2Faccount")
            if not confirmed:
                return self._account(response, session, _bad("That is not this account's email: nothing was deleted."),
                                     400)
            self.delete_account(account)
            return pages.deleted_page(response, [("set-cookie", session_cookie(None))])
        days = given.get("days", "")
        try:
            made = self.tokens.make(account, {"name": given.get("name"), "days": int(days) if days.isdigit() else None,
                                              "scopes": list(SCOPES) if given.get("build") else ["cad:read"]})
        except Refused as refusal:
            return self._account(response, session, _bad(refusal.hint), REFUSALS[refusal.word])
        self._account(response, session, f'<p class="notice"><strong>Your new token, {escape(made["name"])}:</strong> '
                                         f'<code>{escape(made["token"])}</code><br>\nCopy it now: it is not shown '
                                         "again.</p>")

    # --- the MCP server's resource -------------------------------------------------------------------------------

    def mcp(self, request: Any, response: Any) -> None:
        """``/mcp``: the MCP server's resource. A call without a token it takes (a personal token, or an access token
        for this resource, of an account not suspended) is challenged, naming the resource's metadata; any other is
        the MCP server's (``serve_mcp(request, response, asker, challenge)``, given by the route table: ``mcp.py``),
        with the token's account and scopes and the challenge a call that needs a scope it lacks is answered with;
        501 where there is none."""
        if request.method == "OPTIONS":  # a browser's preflight
            return send(response, 204, b"", "", cors(request))
        site = self.site(request)
        found = re.fullmatch(r"Bearer[\t ]+([^\s,]+)[\t ]*", request.header("authorization"), re.IGNORECASE)
        token = found.group(1) if found else None
        held: tuple[str, frozenset[str]] | None = None
        if token and token.startswith(PREFIX):
            held = self.tokens.caller(token)
        elif token:
            given = self.provider.validate(site, site.mcp_resource, token)
            held = (given["account"], frozenset(given["scope"])) if given else None
        if held and self.accounts.standing(held[0]) != "":  # gone, being deleted, or suspended
            held = None
        metadata = f"{site.mcp_origin}/.well-known/oauth-protected-resource/mcp"

        def challenge(error: str | None, scopes: Any = SCOPES) -> str:
            return (f'Bearer realm="OAuth", resource_metadata="{metadata}"' + (f', error="{error}"' if error else "")
                    + f', scope="{" ".join(scopes)}"')

        if not held:
            return refuse(response, "unauthorized",
                          f"Sign in to {signing_in(site.origin)[0]}: this MCP server needs a token its authorization "
                          "server issued.", {},
                          cors(request, [*_NO_CACHE, ("www-authenticate", challenge("invalid_token" if token else None))]))
        if self.serve_mcp is None:
            return json_answer(response, 501, {"error": "not_implemented",
                                               "hint": "The MCP server is not built on this deployment yet."})
        account, scopes = held
        asker = Asker(account, "bearer", frozenset(each for each in SCOPES if each in scopes))
        self.serve_mcp(request, response, asker, challenge)


def _json_of(request: Any) -> Any:
    try:
        return json.loads(request.body() or b"null")
    except ValueError:
        return None


def _good(text: str) -> str:
    return f'<p class="notice">{escape(text)}</p>'


def _bad(text: str) -> str:
    return f'<p class="notice bad" role="alert">{escape(text)}</p>'


def _iso(seconds: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))
