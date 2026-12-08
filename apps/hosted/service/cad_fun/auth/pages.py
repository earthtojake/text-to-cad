"""Sign-in's pages, each one card: the ways to sign in, the email code's two, a sign-in that ended without one, the
device flow's question and its answer, an app's consent, and the account page. Each carries its form (its action,
fields and buttons), its lines and its status; how they look is the site's.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlsplit

from .accounts import ABUSE_ADDRESS
from .basics import escape as e
from .basics import page
from .tokens import DAYS

__all__ = ["account_page", "code_page", "confirm_page", "consent_failed", "consent_page", "dead_code_page",
           "deleted_page", "device_done", "device_page", "signin_failed", "signin_page"]

_FOOTER = (f'<footer class="muted">Report abuse: <a href="/report">the report form</a> or '
           f'<a href="mailto:{ABUSE_ADDRESS}">{ABUSE_ADDRESS}</a></footer>')

# What each scope lets an app do, as the consent page says it.
_SAYS = {"cad:read": "See your files: list, inspect, snapshot, export and check them",
         "cad:build": "Change your files: build, upload, push, clone, share and delete"}
# The few hosts the service knows an app's redirect by: such a host vouches for the app as its domain.
_KNOWN_HOSTS = ("claude.ai", "claude.com", "chatgpt.com", "chat.openai.com", "cursor.com")


def _notice(text: str | None, kind: str = "bad") -> str:
    if not text:
        return ""
    if kind == "bad":
        return f'<p class="notice bad" role="alert">{text}</p>'
    return f'<p class="notice{" warn" if kind == "warn" else ""}">{text}</p>'


def _signed_in_as(who: dict[str, str], next_path: str) -> str:
    shown = f"<strong>{e(who['name'])}</strong> ({e(who['email'])})" if who.get("name") else \
        f"<strong>{e(who['email'])}</strong>"
    return (f'<div class="who"><span>Signed in as {shown}</span><form method="post" action="/signout">'
            f'<input type="hidden" name="next" value="{e(next_path)}"><button class="btn">Switch account</button>'
            f"</form></div>")


def signin_page(response: Any, *, next_path: str, github: bool, google: bool, mail: bool, refusal: str | None = None,
                note: str | None = None, email_only: bool = False, email: str = "", status: int = 200,
                headers: list[tuple[str, str]] | None = None) -> None:
    """The ways to sign in set up here: GitHub and Google, then an email code where one is mailed (``mail``). Where
    none is, the page says so, and offers nothing to fill in."""
    nxt = quote(next_path, safe="")
    github, google = github and not email_only, google and not email_only
    notice = _notice(e(refusal) if refusal else None) or _notice(e(note) if note else None, 'note')
    if not (github or google or mail):
        body = f'<h1>Sign in</h1>\n{notice}\n<p class="lead">Signing in is not set up here.</p>\n{_FOOTER}'
        return page(response, "Sign in", body, status=status, headers=headers or [])
    providers = ""
    if github or google:
        providers = ("<div>" + (f'<a class="btn" href="/signin/github?next={nxt}">Continue with GitHub</a>' if github else "")
                     + (f'<a class="btn" href="/signin/google?next={nxt}">Continue with Google</a>' if google else "")
                     + "</div>" + ("<hr>" if mail else ""))
    form = (f'<form method="post" action="/signin/email">\n'
            f'  <input type="hidden" name="next" value="{e(next_path)}">\n'
            f'  <label for="email">Email</label>\n  <input id="email" type="email" name="email" required '
            f'autocomplete="email" placeholder="you@example.com" value="{e(email)}">\n'
            f'  <button class="btn">Email me a code</button>\n</form>\n') if mail else ""
    body = (f"<h1>Sign in</h1>\n{notice}\n{providers}\n{form}"
            + (f'<p class="others"><a href="/signin?next={nxt}">Sign in another way</a></p>\n' if email_only else "")
            + '<p class="fine">By continuing you agree to the <a href="/terms">Terms</a> and acknowledge the '
              f'<a href="/privacy">Privacy Policy</a>.</p>\n{_FOOTER}')
    page(response, "Sign in", body, status=status, headers=headers or [])


def _another(email: str, next_path: str) -> str:
    """The form that asks for a new code: the sign-in page's own post, taken and counted as a first request is."""
    return (f'<form method="post" action="/signin/email"><input type="hidden" name="email" value="{e(email)}">'
            f'<input type="hidden" name="next" value="{e(next_path)}"><button class="btn">Send a new code</button></form>')


def code_page(response: Any, email: str, next_path: str, refused: str | None = None, status: int = 200,
              headers: list[tuple[str, str]] | None = None) -> None:
    """The page that takes the code mailed to ``email``, in the browser that asked for it."""
    body = (f'<h1>Check your email</h1>\n<p class="lead">Enter the code sent to <strong>{e(email)}</strong></p>\n'
            f'{_notice(e(refused) if refused else None)}\n<form method="post" action="/signin/email/verify">\n'
            f'  <input type="hidden" name="next" value="{e(next_path)}">\n  <label for="code">Code</label>\n'
            '  <input id="code" class="code" name="code" inputmode="numeric" autocomplete="one-time-code" '
            'pattern="[0-9 ]{8,9}" maxlength="9" placeholder="12345678" required autofocus>\n'
            '  <button class="btn">Sign in</button>\n</form>\n'
            f'<div class="others">{_another(email, next_path)}'
            f'<a href="/signin?next={quote(next_path, safe="")}">Use another email</a></div>\n'
            '<p class="fine">The code works for 10 minutes, and only in this browser.</p>')
    page(response, "Check your email", body, status=status, headers=headers or [])


def dead_code_page(response: Any, email: str, next_path: str, why: str, status: int = 400,
                   headers: list[tuple[str, str]] | None = None) -> None:
    """A code that no longer works: why, and one button for a new one."""
    body = (f"<h1>That code no longer works</h1>\n{_notice(e(why))}\n"
            f'<p class="lead">A new one goes to <strong>{e(email)}</strong></p>\n{_another(email, next_path)}\n'
            f'<p class="others"><a href="/signin?next={quote(next_path, safe="")}">Use another email</a></p>')
    page(response, "That code no longer works", body, status=status, headers=headers or [])


def signin_failed(response: Any, why: str, next_path: str, status: int = 400,
                  headers: list[tuple[str, str]] | None = None) -> None:
    """A sign-in that ended without one: why, and the way back."""
    body = (f"<h1>Not signed in</h1>\n{_notice(e(why))}\n"
            f'<a class="btn" href="/signin?next={quote(next_path, safe="")}">Try again</a>')
    page(response, "Not signed in", body, status=status, headers=headers or [])


def _since(milliseconds: float) -> str:
    minutes = int(milliseconds // 60_000)
    return "less than a minute ago" if minutes < 1 else "a minute ago" if minutes == 1 else f"{minutes} minutes ago"


def device_page(response: Any, *, code: str | None = None, who: dict[str, str] | None = None, ago: float = 0,
                asked: dict[str, str] | None = None, refusal: str | None = None, status: int = 200) -> None:
    """The code ``cad login`` shows, asked for; or the question about the code given."""
    if not code:
        body = ('<h1>Sign in to the CLI</h1>\n<p class="lead">Enter the code <code>cad login</code> shows in your '
                f'terminal.</p>\n{_notice(e(refusal) if refusal else None)}\n<form method="get" action="/device">\n'
                '  <label for="code">Code</label>\n  <input id="code" name="code" autocomplete="off" '
                'autocapitalize="characters" spellcheck="false" placeholder="XXXX-XXXX" required autofocus>\n'
                '  <button class="btn">Continue</button>\n</form>')
        return page(response, "Sign in to the CLI", body, status=status)
    asked = asked or {}

    def said(key: str) -> str:
        return e(asked[key]) if asked.get(key) else '<span class="muted">not given</span>'

    body = ('<h1>Sign in to the CLI?</h1>\n<p class="lead">Approve only if your terminal shows this code</p>\n'
            f'{_notice(e(refusal) if refusal else None)}\n<p class="shown">{e(code)}</p>\n<table>\n'
            f'<tr><th scope="row">Machine</th><td>{said("machine")}</td></tr>\n'
            f'<tr><th scope="row">Program</th><td>{said("program")}</td></tr>\n'
            f'<tr><th scope="row">From</th><td>{said("from")}</td></tr>\n'
            f'<tr><th scope="row">Started</th><td>{_since(ago)}</td></tr>\n</table>\n'
            f'<form method="post" action="/device">\n  <input type="hidden" name="code" value="{e(code)}">\n'
            '  <button class="btn" name="decision" value="allow">Approve</button>\n'
            '  <button class="btn" name="decision" value="deny">Cancel</button>\n</form>\n'
            + (_signed_in_as(who, f"/device?code={code}") if who else ""))
    page(response, "Sign in to the CLI?", body, status=status)


def device_done(response: Any, allowed: bool) -> None:
    """The answer recorded: the last page of the browser's side."""
    if allowed:
        return page(response, "Approved", '<h1>Approved</h1>\n<p class="lead">Return to your terminal: '
                    "<code>cad login</code> carries on there. You can close this page.</p>")
    page(response, "Cancelled", '<h1>Cancelled</h1>\n<p class="lead">Nothing was signed in. You can close this page.</p>')


def _destination(redirect_uri: str, loopback: bool) -> tuple[str, str, str | None]:
    """Where an app's access is sent: ``web``, ``loopback`` or ``native``; its scheme; and the known host that
    vouches for it, where one does."""
    scheme = redirect_uri.split(":", 1)[0].lower() if ":" in redirect_uri else ""
    if loopback:
        return "loopback", scheme, None
    if scheme not in ("http", "https"):
        return "native", scheme, None
    host = (urlsplit(redirect_uri).hostname or "").lower()
    return "web", scheme, host if scheme == "https" and host in _KNOWN_HOSTS else None


def consent_page(response: Any, details: dict[str, Any], handle: str, headers: list[tuple[str, str]],
                 who: dict[str, str], asked: str) -> None:
    """Whether an app may act for the person signed in: the name it gives, the domain that vouches for it (or that
    none does), where access is sent, what it will be able to do, and one Allow, with Deny beside it. The form carries
    each scope asked for, and ``asked``, so a browser no longer signed in comes back to the same question."""
    kind, scheme, domain = _destination(details["redirectUri"], details["redirectIsLoopback"])
    by = details.get("clientDomain") or domain
    warning = None
    if kind == "loopback":
        warning = (f"This sends access to a program on this computer (<code>{e(details['redirectHost'])}</code>): "
                   "allow it only if you started connecting an app here yourself, just now.")
    elif kind == "native":
        warning = (f"This sends access to whichever app on this computer opens <code>{e(scheme)}://</code> links: "
                   "allow it only if you started this from that app yourself, just now.")
    sends = (f" · sends access to <strong>{e(details['redirectHost'])}</strong>"
             if kind == "web" and details["redirectHost"] != by else "")
    scopes = "".join(f'<input type="hidden" name="scope" value="{e(each)}">' for each in details["scope"])
    body = (f"<h1>{e(details['clientName'])} wants to connect to your cad.fun account</h1>\n"
            f'<p class="by">{f"By <strong>{e(by)}</strong>" if by else "Unverified app"}{sends}</p>\n'
            f"{_notice(warning, 'warn')}\n<p>It will be able to:</p>\n<ul>"
            + "".join(f"<li>{e(_SAYS.get(each, each))}</li>" for each in details["scope"])
            + f'</ul>\n<form method="post" action="/oauth/authorize">\n  <input type="hidden" name="handle" '
              f'value="{e(handle)}"><input type="hidden" name="asked" value="{e(asked)}">\n  {scopes}\n'
              '  <button class="btn" name="decision" value="allow">Allow</button>\n'
              '  <button class="btn" name="decision" value="deny">Deny</button>\n</form>\n'
              '<p class="fine">Disconnect it any time on <a href="/account#apps">your account page</a>.</p>\n'
            + _signed_in_as(who, asked))
    page(response, f"Connect {details['clientName']}", body, headers=headers, forms_leave=True)


def consent_failed(response: Any, why: str, status: int = 400, headers: list[tuple[str, str]] | None = None) -> None:
    """An authorization that cannot go on: why, said here, since the app that asked is not trusted with it."""
    page(response, "Not connected", f'<h1>This app was not connected</h1>\n{_notice(e(why))}\n'
                                    '<p class="lead">Start again from the app.</p>', status=status, headers=headers or [])


def _asking(action: str, ident: str, label: str) -> str:
    """A row's button: it leads to the page that confirms ``action`` of ``ident`` (a GET, which changes nothing)."""
    return (f'<form method="get" action="/account"><input type="hidden" name="confirm" value="{e(action)}">'
            f'<input type="hidden" name="id" value="{e(ident)}"><button class="btn">{e(label)}</button></form>')


def _row(what: str, details: list[str], button: str) -> str:
    return (f"<li><div><span>{what}</span>" + "".join(f'<span class="muted">{each}</span>' for each in details)
            + f"</div>{button}</li>")


def account_page(response: Any, found: dict[str, Any], tokens: list[dict[str, Any]], apps: list[dict[str, Any]],
                 notice: str = "", status: int = 200) -> None:
    """The account signed in: the computers and apps connected to it, its personal tokens, and the account itself,
    each changed here. Its files are the home's."""
    app_rows = [_row(e(app["name"]), [*(["its own name for itself"] if app["claimed"] else []),
                                      e(f"{' '.join(app['scopes'])} · connected {app['since'][:10]}")],
                     _asking("disconnect", app["id"], "Disconnect")) for app in apps]
    token_rows = [_row(e(token["name"]), [e(f"{' '.join(token['scopes'])} · "
                                            f"{'until ' + token['expires'][:10] if token['expires'] else 'never expires'}"
                                            f" · {'used ' + token['used'][:10] if token['used'] else 'never used'}")],
                       _asking("revoke", token["id"], "Revoke")) for token in tokens]
    days = "".join(f'<option value="{each}">after {each} days</option>' for each in DAYS)
    body = (f"<div><h1>{e(found['name'] or found['email'])}</h1>\n<p class=\"muted\">{e(found['email'])} · signs in "
            f"with {e(', '.join(found['identities']) or 'an email code')}</p>\n"
            '<form method="post" action="/signout"><button class="btn">Sign out</button></form></div>\n'
            f'{notice}\n<section id="apps"><h2>Connected apps</h2>\n<p class="muted">Each computer signed in by cad '
            "login (cad), and each app you allowed to use this account. One that is disconnected is signed out at "
            "once, and asks you again to connect.</p>\n"
            + (f'<ul class="rows">{"".join(app_rows)}</ul>' if app_rows else "<p>None yet.</p>")
            + '</section>\n<section><h2>Personal tokens</h2>\n<p class="muted">For CI: set CAD_TOKEN to one, and cad '
              "uses it instead of cad login.</p>\n"
            + (f'<ul class="rows">{"".join(token_rows)}</ul>' if token_rows else "<p>None yet.</p>")
            + '\n<form method="post" action="/account" class="make">\n  <input type="hidden" name="action" value="make">\n'
              '  <label>Name <input name="name" required maxlength="100"></label>\n'
              f'  <label>Expires <select name="days"><option value="">never</option>{days}</select></label>\n'
              '  <label><input type="checkbox" name="build" value="1" checked> may change files (cad:build)</label>\n'
              '  <button class="btn">Make a token</button>\n</form></section>\n'
              "<section><h2>Delete the account</h2>\n<p>This signs out at once every browser, computer and app "
              "signed in to it, and deletes every file, share and personal token of it within minutes. It cannot be "
              "undone.</p>\n"
              '<form method="post" action="/account">\n  <input type="hidden" name="action" value="delete-account">\n'
              f"  <label>Type its email, {e(found['email'])}, to confirm "
              '<input name="confirm" required autocomplete="off"></label>\n'
              f'  <button class="btn">Delete the account</button>\n</form></section>\n{_FOOTER}')
    page(response, "Your account", body, status=status)


def confirm_page(response: Any, title: str, what: str, action: str, ident: str, label: str) -> None:
    """The page that confirms a change: what it is and what goes with it, the button that posts it, and Cancel."""
    body = (f"<h1>{e(title)}</h1>\n{what}\n<div>\n<form method=\"post\" action=\"/account\"><input type=\"hidden\" "
            f'name="action" value="{e(action)}">\n<input type="hidden" name="id" value="{e(ident)}">'
            f'<button class="btn">{e(label)}</button></form>\n'
            '<form method="get" action="/account"><button class="btn">Cancel</button></form>\n</div>')
    page(response, title, body)


def deleted_page(response: Any, headers: list[tuple[str, str]]) -> None:
    page(response, "Account deleted", '<h1>Your account was deleted</h1>\n<p class="lead">Every browser, computer '
         "and app signed in to it is signed out and its shares are closed; its files and personal tokens are being "
         "deleted. Signing in again makes a new, empty account.</p>", headers=headers)
