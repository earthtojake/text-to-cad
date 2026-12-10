"""Signing in: the page that offers the ways (``GET /signin``), how each ends (a session and its cookie, then the page
the person came from), signing out, and the three ways.

**GitHub** (its OAuth app's web flow with PKCE, scope ``read:user user:email``; the identity ``github:<numeric id>``,
its addresses every one ``/user/emails`` says GitHub verified, but its ``users.noreply.github.com`` ones, the primary
first, its name the profile's ``name`` and its login kept beside) and **Google** (OpenID Connect's code flow, scope
``openid email profile``, with PKCE and a nonce; ``google:<sub>``, its address the ID token's ``email``, which
``email_verified`` must vouch for, its name the token's ``name``). Which account that signs in to is ``accounts.py``'s.
A round trip through either is bound to the browser that started it: its ``state`` is random, the browser holds it in
the cookie ``cad_signin`` (10 minutes, sent only under /signin), and the ``oauth`` table keeps what the second half
needs under its SHA-256, read once. An account the provider vouches for no address of goes on by an email code.
Google's ID token comes straight from its token endpoint over TLS, so its claims are read without checking its
signature (OpenID Connect Core 3.1.3.7); its issuer, audience, expiry and nonce are.

**Connecting** a provider to the account signed in (the account page's Sign-in methods) is the same round trip,
started by ``GET /signin/<provider>?connect=<proof>``: the proof is a digest of the browser's session token
(``sessions.connect_proof``), which only the account page of that session shows, so another site's link or form starts
none. The trip keeps the account and the session's digest, and its callback connects the identity only where the
browser is still signed in by that same session (a sign-out, or a sign-in as someone else, in between ends it), then
answers on the account page; an identity another account holds is refused, and nothing changes (``Accounts.connect``).

**An email code**: ``POST /signin/email {email}`` mails an 8-digit code, good for 10 minutes and 5 tries, and sets the
cookie ``cad_email`` (``<code id>.<secret>``, sent only under /signin/email); ``POST /signin/email/verify {code}``
signs in as ``email:<address>``. Both are taken only from the service's own page (``Origin``). A code belongs to the
browser that asked for it: verifying reads which code from the cookie alone, and a new code ends only the same
browser's code before it. The ``codes`` table keeps each code's HMAC-SHA256 under a key derived from the secret
``email-code-key`` (never the code), the SHA-256 of the cookie's secret, and its tries. Every try counts, the right
one too, taken in one conditional write before the code is compared and only while one is left; a right code is used
in one conditional delete only one request can win.

Counts (``codes``' ``count:...`` items): sign-in requests, 10 a minute from a client; mails, 5 an hour to an address
from one client, 20 an hour from a client, 20 a day to an address; wrong codes, 10 an hour for an address from one
client (then that pair waits out the hour) and 100 a day for an address (past which each new code takes one try).

**Signing out** says so on the sign-in page: ending a session sets the cookie ``cad_signed_out`` (30 seconds, sent
only under /signin), and the page shows "Signed out." while the browser carries it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import sys
import time
import traceback
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, urlencode

from . import pages
from .accounts import Accounts, Identity, normal_email, plausible_email
from .basics import (challenge, client_address, cookie, escape, fields, new_id, next_path, redirect, same,
                     same_origin, secret, sha256)
from .sessions import Sessions, connect_proof, session_cookie
from .settings import Http, Mailer, Settings
from .store import Kv, Table, count, peek

__all__ = ["Signin", "code_mail"]

SIGNED_IN = "/home"
_TRIP_SECONDS = 600
_TRIP_COOKIE = "cad_signin"
_OUT_COOKIE = "cad_signed_out"
_OUT_SECONDS = 30
END_TRIP = f"{_TRIP_COOKIE}=; Path=/signin; HttpOnly; Secure; SameSite=Lax; Max-Age=0"

CODE_SECONDS = 600
CODE_TRIES = 5
CODE_DIGITS = 8
_MINUTE, _HOUR, _DAY = 60, 3600, 24 * 3600
SIGNINS_A_MINUTE = 10  # sign-in's requests from an address: each start, a code asked for, a code entered
_TOO_MANY = "Too many sign-ins from here: wait a minute."
MAILS_AN_ADDRESS_A_CLIENT = 5
MAILS_A_CLIENT = 20
MAILS_AN_ADDRESS_A_DAY = 20
WRONG_AN_ADDRESS_A_CLIENT = 10
WRONG_AN_ADDRESS_A_DAY = 100
_CODE_COOKIE = "cad_email"
_CODE_PATH = "/signin/email"
END_CODE = f"{_CODE_COOKIE}=; Path={_CODE_PATH}; HttpOnly; Secure; SameSite=Lax; Max-Age=0"

_NOT_OURS = "That form was not sent from this site's sign-in page: start again here."
_TRIED = "Too many wrong codes."
_EXPIRED = "It expired: a code works for 10 minutes."
_USED = "It was already used."
_HOLDS = "It works for 10 minutes, and only in the browser that asked for it."
_IGNORE = "If you did not ask to sign in, ignore this mail: nothing happens without the code."

_GITHUB_AUTHORIZE = "https://github.com/login/oauth/authorize"
_GITHUB_TOKEN = "https://github.com/login/oauth/access_token"
_GITHUB_API = "https://api.github.com"
_GOOGLE_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
_GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
# GitHub's own address for a person's commits, which it lists as verified: no mail reaches a person there.
_NOREPLY = "@users.noreply.github.com"
_LABELS = {"github": "GitHub", "google": "Google"}
# Where a connection ends: the account page's Sign-in methods.
CONNECTED = "/account"
_NOT_BOUND = ("This link to connect a sign-in method was not made for this browser's session: start again from your "
              "account page.")


def code_mail(code: str, email: str) -> tuple[str, str, str]:
    """The mail of ``code``, asked for to sign in as ``email``: its subject, its text and its HTML (the same words,
    drawing nothing from anywhere, so a mail program shows it whole without asking)."""
    subject = f"{code} is your cad.fun code"
    text = f"cad.fun\n\nYour code to sign in as {email} is {code}.\n\n{_HOLDS}\n\n{_IGNORE}\n"
    html = (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="color-scheme" '
            f'content="light dark"><title>{escape(subject)}</title></head>\n<body style="margin:0;padding:24px 12px;'
            'font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,Helvetica,Arial,sans-serif">\n'
            '<div style="max-width:440px;margin:0 auto;padding:32px 28px;border:1px solid #dde2e8;border-radius:14px">\n'
            '<p style="margin:0 0 24px;font-size:20px;font-weight:700">cad.fun</p>\n'
            f'<p style="margin:0 0 16px;font-size:16px">Your code to sign in as <strong>{escape(email)}</strong>:</p>\n'
            '<p style="margin:0 0 20px;padding:16px 8px;border:1px solid #dde2e8;border-radius:10px;'
            'font-family:ui-monospace,Menlo,Consolas,monospace;font-size:30px;font-weight:700;letter-spacing:.18em;'
            f'text-align:center">{escape(code)}</p>\n<p style="margin:0 0 20px;font-size:15px">{escape(_HOLDS)}</p>\n'
            f'<p style="margin:0;font-size:13px;color:#6b7482">{escape(_IGNORE)}</p>\n</div></body></html>\n')
    return subject, text, html


def _claims(token: str) -> dict[str, Any] | None:
    """An ID token's claims, or None for what is no JWT."""
    parts = token.split(".")
    if len(parts) < 2 or not parts[1]:
        return None
    try:
        found = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


class Signin:
    """Signing in and out (see the module)."""

    def __init__(self, *, settings: Callable[[], Settings], accounts: Accounts, sessions: Sessions, kv: Kv,
                 codes: Table, mailer: Mailer | None, http: Http, clock: Callable[[], float] = time.time) -> None:
        self.settings, self.accounts, self.sessions, self.kv = settings, accounts, sessions, kv
        self.codes, self.mailer, self.http, self.clock = codes, mailer, http, clock

    # --- the page, its end, and signing out ----------------------------------------------------------------------

    def allowed(self, request: Any) -> bool:
        """Whether ``request``'s client may make another sign-in request this minute."""
        return count(self.codes, f"count:signin:{sha256(client_address(request))}", 60, self.clock()) <= SIGNINS_A_MINUTE

    def mails(self, settings: Settings) -> bool:
        """Whether an email code can be sent here: its key is set and a mailer sends (``MAIL_FROM``)."""
        return bool(settings.code_key) and self.mailer is not None

    def page(self, request: Any, response: Any, **choices: Any) -> None:
        """The sign-in page, offering the ways set up here. Where the secrets cannot be read, it still answers,
        offering none: a provider's round trip and an email code need them."""
        try:
            settings = self.settings()
        except Exception:  # noqa: BLE001 -- logged whole; the page answers without the providers
            traceback.print_exc(file=sys.stderr)
            settings = Settings()
        pages.signin_page(response, github=settings.github, google=settings.google, mail=self.mails(settings),
                          **choices)

    def signin_route(self, request: Any, response: Any) -> None:
        """``GET /signin``: the ways to sign in, or straight on where a session is already signed in."""
        nxt = next_path(request.query.get("next"), SIGNED_IN)
        if self.sessions.signed_in(request):
            return redirect(response, nxt)
        self.page(request, response, next_path=nxt, note="Signed out." if cookie(request, _OUT_COOKIE) else None)

    def finish(self, response: Any, identity: Identity, nxt: str, headers: list[tuple[str, str]] | None = None) -> None:
        """Ends a sign-in as ``identity``: a session and its cookie, and on to ``nxt``; for an account an operator
        suspended, no session, and the page that says why."""
        account = self.accounts.sign_in(identity)
        suspended = self.accounts.suspension(account)
        if suspended is not None:
            return pages.signin_failed(response, suspended, nxt, 403, headers)
        token = self.sessions.start(account)
        redirect(response, nxt, [*(headers or []), ("set-cookie", session_cookie(token))])

    @staticmethod
    def failed(response: Any, trip: dict[str, Any], why: str, status: int = 400) -> None:
        """A provider's round trip that ended with no one: the sign-in page's way back, or the account page's for a
        trip that connects."""
        if trip.get("connect"):
            return pages.connect_failed(response, why, status)
        return pages.signin_failed(response, why, trip["next"], status)

    def end(self, request: Any, response: Any, trip: dict[str, Any], identity: Identity) -> None:
        """A provider's round trip ended as ``identity``: signed in, or connected where the trip connects."""
        if not trip.get("connect"):
            return self.finish(response, identity, trip["next"])
        label = _LABELS.get(identity.provider, identity.provider)
        session = self.sessions.signed_in(request)
        if not session or session[0] != trip["connect"] or not same(sha256(session[1]), trip.get("session", "")):
            return pages.connect_failed(response, f"This browser is no longer signed in as the account that asked to "
                                                  f"connect {label}: nothing was connected. Sign in, then connect it "
                                                  "again from your account page.", 403)
        outcome, address = self.accounts.connect(session[0], identity)
        if outcome in ("connected", "already"):
            return redirect(response, f"{CONNECTED}?{urlencode({outcome: identity.provider})}#methods")
        if outcome == "elsewhere":
            return pages.connect_failed(response, f"This {label} account already signs in to another cad.fun account, "
                                                  "so nothing was connected here. To have it here instead, sign in with "
                                                  f"{label}, delete that account (or remove {label} from it, where it "
                                                  "has another way to sign in), then connect it here again.", 409)
        if outcome == "address":
            return pages.connect_failed(response, f"{label} vouches for {address}, the address of another cad.fun "
                                                  f"account, and signing in with {label} signs in to that one, so "
                                                  "nothing was connected here. To have one account, sign in to the "
                                                  f"other one (with {label}, or an email code to {address}), delete "
                                                  f"it, then connect {label} here again.", 409)
        return pages.connect_failed(response, "This account no longer exists: nothing was connected.", 410)

    def signout_route(self, request: Any, response: Any) -> None:
        """``POST /signout``, from the service's own page: the session ends, here and in the browser, and on to the
        sign-in page (with the form's ``next``), which says "Signed out." where a session was ended."""
        if not same_origin(request):
            return redirect(response, "/signin")
        session = self.sessions.signed_in(request)
        if session:
            self.sessions.end(session[1])
        nxt = next_path(fields(request).get("next"), "")
        headers = [("set-cookie", session_cookie(None))]
        if session:
            headers.append(("set-cookie", f"{_OUT_COOKIE}=1; Path=/signin; HttpOnly; Secure; SameSite=Lax; "
                                          f"Max-Age={_OUT_SECONDS}"))
        redirect(response, f"/signin?next={quote(nxt, safe='')}" if nxt else "/signin", headers)

    def email_step(self, response: Any, provider: str, named: str, trip: dict[str, Any]) -> None:
        """A provider signed someone in but vouches for no address of theirs: the email step alone, saying why, the
        address it named (unverified) filled in, and on to the trip's ``next`` once a code confirms it; where no code
        is mailed here, no sign-in, and why. A connection ends here: only a verified address joins an account."""
        nxt = trip["next"]
        if trip.get("connect"):
            return pages.connect_failed(response, f"{provider} has no verified email address for this account, so it "
                                                  f"was not connected: verify one at {provider}, then connect it again.")
        if not self.mails(self.settings()):
            return pages.signin_failed(response, f"{provider} has no verified email address for this account, and "
                                                 "signing in by email is not set up here.", nxt)
        email = normal_email(named)
        self.page(None, response, next_path=nxt, email_only=True, email=email if plausible_email(email) else "",
                  note=f"{provider} has no verified email address for this account. Enter yours and confirm it with "
                       "a code.")

    # --- a provider's round trip ---------------------------------------------------------------------------------

    def begin_trip(self, trip: dict[str, Any]) -> tuple[str, str]:
        """A round trip's ``state``, kept with ``trip``, and the cookie that binds it to this browser."""
        state = secret()
        self.kv.put(f"signin:{sha256(state)}", trip, ttl=_TRIP_SECONDS)
        return state, f"{_TRIP_COOKIE}={state}; Path=/signin; HttpOnly; Secure; SameSite=Lax; Max-Age={_TRIP_SECONDS}"

    def resume_trip(self, request: Any, provider: str) -> dict[str, Any] | None:
        """The round trip a provider's answer ends, once: its ``state`` must be the one this browser started."""
        state = request.query.get("state")
        if not state or cookie(request, _TRIP_COOKIE) != state:
            return None
        key = f"signin:{sha256(state)}"
        trip = self.kv.get(key)
        if not trip or trip.get("provider") != provider:
            return None
        self.kv.delete(key)
        return trip

    def binding(self, request: Any) -> dict[str, str] | None:
        """What binds a round trip that connects a method to the account signed in: the account and its session's
        digest, where the request's ``connect`` is that session's proof (see the module); else None."""
        session = self.sessions.signed_in(request)
        proof = request.query.get("connect") or ""
        if not session or not same(proof, connect_proof(session[1])):
            return None
        return {"connect": session[0], "session": sha256(session[1])}

    def start(self, request: Any, response: Any, origin: str, provider: str) -> None:
        """``GET /signin/<provider>``: on to the provider, to sign in, or with ``connect`` to connect it to the account
        signed in."""
        connecting = request.query.get("connect") is not None
        nxt = CONNECTED if connecting else next_path(request.query.get("next"), SIGNED_IN)

        def failed(why: str, status: int, headers: list | None = None) -> None:
            if connecting:
                return pages.connect_failed(response, why, status, headers)
            return pages.signin_failed(response, why, nxt, status, headers)

        settings = self.settings()
        if not (settings.github if provider == "github" else settings.google):
            return failed(f"Signing in with {_LABELS[provider]} is not set up here.", 404)
        trip: dict[str, Any] = {"provider": provider, "next": nxt, "verifier": secret()}
        if connecting:
            bound = self.binding(request)
            if bound is None:
                return failed(_NOT_BOUND, 403)
            trip.update(bound)
        if not self.allowed(request):
            return failed(_TOO_MANY, 429, [("retry-after", str(_MINUTE))])
        if provider == "github":
            state, held = self.begin_trip(trip)
            query = urlencode({"client_id": settings.github_id, "redirect_uri": f"{origin}/signin/github/callback",
                               "scope": "read:user user:email", "state": state,
                               "code_challenge": challenge(trip["verifier"]), "code_challenge_method": "S256",
                               "allow_signup": "true"})
            return redirect(response, f"{_GITHUB_AUTHORIZE}?{query}", [("set-cookie", held)])
        trip["nonce"] = secret()
        state, held = self.begin_trip(trip)
        query = urlencode({"client_id": settings.google_id, "redirect_uri": f"{origin}/signin/google/callback",
                           "response_type": "code", "scope": "openid email profile", "state": state,
                           "nonce": trip["nonce"], "code_challenge": challenge(trip["verifier"]),
                           "code_challenge_method": "S256", "prompt": "select_account"})
        redirect(response, f"{_GOOGLE_AUTHORIZE}?{query}", [("set-cookie", held)])

    def callback(self, request: Any, response: Any, origin: str, provider: str) -> None:
        """``GET /signin/<provider>/callback``: the provider's answer, traded for who signed in; the round trip it
        ends forgotten."""
        trip = self.resume_trip(request, provider)
        if not trip:
            return pages.signin_failed(response, "This sign-in expired or was started in another browser.", SIGNED_IN)
        response.also = (*response.also, ("set-cookie", END_TRIP))
        if provider == "github":
            return self._github(request, response, origin, trip)
        return self._google(request, response, origin, trip)

    def _post_form(self, url: str, form: dict[str, str]) -> dict[str, Any] | None:
        try:
            status, _headers, body = self.http.request("POST", url, {
                "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
                urlencode(form).encode(), timeout=5)
            return json.loads(body or b"null") if 200 <= status < 300 else None
        except (OSError, ValueError):
            return None

    def _github_api(self, path: str, token: str) -> Any:
        try:
            status, _headers, body = self.http.request("GET", f"{_GITHUB_API}{path}", {
                "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "cad.fun"},
                timeout=5)
            return json.loads(body or b"null") if 200 <= status < 300 else None
        except (OSError, ValueError):
            return None

    def _github(self, request: Any, response: Any, origin: str, trip: dict[str, Any]) -> None:
        code = request.query.get("code")
        if not code:
            return self.failed(response, trip, "GitHub did not sign you in.")
        settings = self.settings()
        traded = self._post_form(_GITHUB_TOKEN, {"client_id": settings.github_id or "",
                                                 "client_secret": settings.github_secret or "", "code": code,
                                                 "redirect_uri": f"{origin}/signin/github/callback",
                                                 "code_verifier": trip.get("verifier", "")})
        token = traded.get("access_token") if isinstance(traded, dict) else None
        if not token:
            return self.failed(response, trip, "GitHub did not sign you in.", 502)
        user = self._github_api("/user", token)
        emails = self._github_api("/user/emails", token)
        if not isinstance(user, dict) or not isinstance(user.get("id"), int) or not isinstance(emails, list):
            return self.failed(response, trip, "GitHub did not say who you are.", 502)
        listed = [each for each in emails if isinstance(each, dict) and isinstance(each.get("email"), str)
                  and not normal_email(each["email"]).endswith(_NOREPLY)]
        verified = [each["email"] for each in listed if each.get("verified") is True]
        if not verified:
            named = next((each["email"] for each in listed if each.get("primary")), "")
            return self.email_step(response, "GitHub", named, trip)
        primary = next((each["email"] for each in listed if each.get("primary") and each.get("verified") is True),
                       sorted(verified, key=normal_email)[0])
        login = user.get("login") if isinstance(user.get("login"), str) else ""
        name = user.get("name") if isinstance(user.get("name"), str) else ""
        self.end(request, response, trip, Identity("github", str(user["id"]), primary, name, tuple(verified), login))

    def _google(self, request: Any, response: Any, origin: str, trip: dict[str, Any]) -> None:
        code = request.query.get("code")
        if not code:
            return self.failed(response, trip, "Google did not sign you in.")
        settings = self.settings()
        traded = self._post_form(_GOOGLE_TOKEN, {"grant_type": "authorization_code", "code": code,
                                                 "client_id": settings.google_id or "",
                                                 "client_secret": settings.google_secret or "",
                                                 "redirect_uri": f"{origin}/signin/google/callback",
                                                 "code_verifier": trip.get("verifier", "")})
        said = _claims(traded["id_token"]) if isinstance(traded, dict) and isinstance(traded.get("id_token"), str) else None
        audience = (said or {}).get("aud")
        audience = audience if isinstance(audience, list) else [audience]
        if (not said or said.get("iss") not in _GOOGLE_ISSUERS or settings.google_id not in audience
                or not isinstance(said.get("exp"), (int, float)) or said["exp"] < self.clock()
                or said.get("nonce") != trip.get("nonce") or not isinstance(said.get("sub"), str)
                or not isinstance(said.get("email"), str)):
            return self.failed(response, trip, "Google did not say who you are.", 502)
        if said.get("email_verified") not in (True, "true"):
            return self.email_step(response, "Google", said["email"], trip)
        name = said.get("name") if isinstance(said.get("name"), str) else ""
        self.end(request, response, trip, Identity("google", said["sub"], said["email"], name))

    # --- an email code -------------------------------------------------------------------------------------------

    def _key(self) -> bytes | None:
        """The key codes are kept under: HKDF-SHA256 of the secret ``email-code-key``, for this use alone."""
        material = self.settings().code_key
        if not material:
            return None
        pseudo = hmac.new(b"\0" * 32, material.encode("utf-8"), hashlib.sha256).digest()
        return hmac.new(pseudo, b"email code\x01", hashlib.sha256).digest()

    @staticmethod
    def _hash(key: bytes, ident: str, code: str) -> str:
        return hmac.new(key, f"{ident}:{code}".encode(), hashlib.sha256).hexdigest()

    @staticmethod
    def _held(request: Any) -> tuple[str, str] | None:
        parts = (cookie(request, _CODE_COOKIE) or "").split(".")
        if len(parts) == 2 and re.fullmatch(r"[A-Za-z0-9_-]{22}", parts[0]) and re.fullmatch(r"[A-Za-z0-9_-]{43}", parts[1]):
            return parts[0], parts[1]
        return None

    def _lockout(self) -> str:
        settings = self.settings()
        others = [name for name, on in (("GitHub", settings.github), ("Google", settings.google)) if on]
        return ("Too many wrong codes for this address from here: wait up to an hour"
                + (f", or sign in with {' or '.join(others)}, which still works." if others else "."))

    @staticmethod
    def _keys(email: str, client: str) -> dict[str, str]:
        """The counters' keys: digests, never an address."""
        return {"mail_pair": f"count:mail:pair:{sha256(email + chr(10) + client)}",
                "mail_client": f"count:mail:client:{sha256(client)}", "mail_day": f"count:mail:day:{sha256(email)}",
                "wrong_pair": f"count:wrong:pair:{sha256(email + chr(10) + client)}",
                "wrong_day": f"count:wrong:day:{sha256(email)}"}

    def email_send(self, request: Any, response: Any) -> None:
        """``POST /signin/email``: a code mailed to the address, and the page that takes it."""
        given = fields(request)
        nxt = next_path(given.get("next"), SIGNED_IN)

        def refused(email: str, why: str, status: int, headers: list | None = None) -> None:
            self.page(request, response, next_path=nxt, email=email, refusal=why, status=status, headers=headers)

        if not same_origin(request):
            return refused("", _NOT_OURS, 403)
        email = normal_email(given.get("email", ""))
        if not plausible_email(email):
            return refused(given.get("email", ""), "That is no email address.", 400)
        key = self._key()
        if key is None or self.mailer is None:
            return refused(email, "Signing in by email is not set up here.", 503)
        if not self.allowed(request):
            return refused(email, _TOO_MANY, 429, [("retry-after", str(_MINUTE))])
        client = client_address(request)
        keys, now = self._keys(email, client), self.clock()
        if peek(self.codes, keys["wrong_pair"], now) >= WRONG_AN_ADDRESS_A_CLIENT:
            return refused(email, self._lockout(), 429)
        # The client first, then the pair, then the address: one past its own allowance spends none of the next.
        if (count(self.codes, keys["mail_client"], _HOUR, now) > MAILS_A_CLIENT
                or count(self.codes, keys["mail_pair"], _HOUR, now) > MAILS_AN_ADDRESS_A_CLIENT
                or count(self.codes, keys["mail_day"], _DAY, now) > MAILS_AN_ADDRESS_A_DAY):
            return refused(email, "Too many codes were mailed: try again later.", 429)
        before = self._held(request)
        if before:  # this browser's code before, if any, ends; no one else's does
            self.codes.delete({"id": f"code:{before[0]}"}, "#browser = :browser", {"#browser": "browser"},
                              {":browser": sha256(before[1])})
        most = 1 if peek(self.codes, keys["wrong_day"], now) >= WRONG_AN_ADDRESS_A_DAY else CODE_TRIES
        ident, browser = new_id(), secret()
        code = str(secrets.randbelow(10 ** CODE_DIGITS)).zfill(CODE_DIGITS)
        self.codes.put({"id": f"code:{ident}", "email": email, "hash": self._hash(key, ident, code),
                        "browser": sha256(browser), "tries": 0, "most": most, "until": now + CODE_SECONDS,
                        "expires": int(now + CODE_SECONDS) + 1})
        try:
            self.mailer.send(email, *code_mail(code, email))
        except Exception:  # noqa: BLE001 -- any failure to mail is the same answer
            self.codes.delete({"id": f"code:{ident}"})
            return refused(email, "The code could not be mailed: try again in a moment.", 502,
                           [("set-cookie", END_CODE)])
        bound = (f"{_CODE_COOKIE}={ident}.{browser}; Path={_CODE_PATH}; HttpOnly; Secure; SameSite=Lax; "
                 f"Max-Age={CODE_SECONDS}")
        pages.code_page(response, email, nxt, headers=[("set-cookie", bound)])

    def email_verify(self, request: Any, response: Any) -> None:
        """``POST /signin/email/verify``: the code this browser holds traded for a session. A try is taken first,
        the right one too; then the code must be the one mailed."""
        given = fields(request)
        nxt = next_path(given.get("next"), SIGNED_IN)

        def ended(why: str, email: str = "", status: int = 400) -> None:
            self.page(request, response, next_path=nxt, email=email, refusal=why, status=status,
                      headers=[("set-cookie", END_CODE)])

        if not same_origin(request):
            return self.page(request, response, next_path=nxt, refusal=_NOT_OURS, status=403)
        typed = re.sub(r"\s+", "", given.get("code", ""))
        held = self._held(request)
        if not held:
            return ended("Enter the code in the browser you asked for it in, or ask for a new one here.")
        key = self._key()
        if key is None:
            return ended("Signing in by email is not set up here.", "", 503)
        browser = sha256(held[1])
        row = self.codes.get(id=f"code:{held[0]}")
        if not row or row.get("browser") != browser:
            return ended("That code has expired: ask for a new one.")
        email = row["email"]
        if not self.allowed(request):
            return pages.code_page(response, email, nxt, "Too many sign-ins from here: wait a minute.", 429)
        keys, now = self._keys(email, client_address(request)), self.clock()
        if peek(self.codes, keys["wrong_pair"], now) >= WRONG_AN_ADDRESS_A_CLIENT:
            return self.page(request, response, next_path=nxt, email=email, refusal=self._lockout(), status=429)

        def dead(why: str) -> None:
            pages.dead_code_page(response, email, nxt, why, 400, [("set-cookie", END_CODE)])

        # The try, in one write: only while one is left and the code is live. Past the address's wrong codes of a
        # day, it is the code's last.
        spent = peek(self.codes, keys["wrong_day"], now) >= WRONG_AN_ADDRESS_A_DAY
        taken = self.codes.update({"id": f"code:{held[0]}"},
                                  "SET #tries = #most" if spent else "SET #tries = #tries + :one",
                                  {"#tries": "tries", "#most": "most", "#browser": "browser", "#until": "until"},
                                  {":one": 1, ":browser": browser, ":now": now},
                                  condition="#browser = :browser AND #tries < #most AND #until > :now")
        if taken is None:
            live = self.codes.get(id=f"code:{held[0]}")
            return dead(_TRIED if live and live.get("until", 0) > now else _EXPIRED)
        right = bool(re.fullmatch(rf"\d{{{CODE_DIGITS}}}", typed)) and same(self._hash(key, held[0], typed), taken["hash"])
        if not right:
            pair = count(self.codes, keys["wrong_pair"], _HOUR, now)
            count(self.codes, keys["wrong_day"], _DAY, now)
            if pair >= WRONG_AN_ADDRESS_A_CLIENT:
                return ended(self._lockout(), email, 429)
            left = taken["most"] - taken["tries"]
            if left <= 0:
                return dead(_TRIED)
            return pages.code_page(response, email, nxt, f"Wrong code. {left} {'try' if left == 1 else 'tries'} left.", 400)
        used = self.codes.delete({"id": f"code:{held[0]}"}, "#hash = :hash", {"#hash": "hash"}, {":hash": taken["hash"]})
        if used is None:
            return dead(_USED)
        self.finish(response, Identity("email", email, email, ""), nxt, [("set-cookie", END_CODE)])
