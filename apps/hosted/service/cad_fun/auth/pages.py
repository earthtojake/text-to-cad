"""Sign-in's pages: the ways to sign in, the email code's two, a sign-in that ended without one, the device flow's
question and its answer, an app's consent, each one card; and the account page, a page of settings. Each carries its
form (its action, fields and buttons), its lines and its status; how they look is the site's: its frame and its one
stylesheet (``frame``, through ``basics.page``), whose classes these name and which no page adds to. Each works with
no script.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlsplit

from .accounts import ABUSE_ADDRESS
from .basics import escape as e
from .basics import page
from .frame import GITHUB, GOOGLE
from .tokens import DAYS
from .usernames import MAXIMUM

__all__ = ["account_page", "code_page", "confirm_page", "connect_failed", "consent_failed", "consent_page",
           "dead_code_page", "deleted_page", "device_done", "device_page", "method_label", "signin_failed", "signin_page"]

# Where abuse is reported: under a card (``_FOOT``), and at the end of the account page (``_FOOTER``).
_REPORT = (f'Report abuse: <a href="/report">the report form</a> or '
           f'<a href="mailto:{ABUSE_ADDRESS}">{ABUSE_ADDRESS}</a>')
_FOOT = f'<p class="site-foot">{_REPORT}</p>'
_FOOTER = f'<footer class="muted">{_REPORT}</footer>'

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
            f'<input type="hidden" name="next" value="{e(next_path)}"><button>Switch account</button>'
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
        body = f'<h1>Sign in</h1>\n{notice}\n<p class="lead">Signing in is not set up here.</p>'
        return page(response, "Sign in", body, status=status, headers=headers or [], foot=_FOOT)
    providers = ""
    if github or google:
        providers = ('<div class="ways">'
                     + (f'<a class="btn" href="/signin/github?next={nxt}">{GITHUB}Continue with GitHub</a>' if github else "")
                     + (f'<a class="btn" href="/signin/google?next={nxt}">{GOOGLE}Continue with Google</a>' if google else "")
                     + "</div>" + ("<hr>" if mail else ""))
    form = (f'<form class="stack" method="post" action="/signin/email">\n'
            f'  <input type="hidden" name="next" value="{e(next_path)}">\n'
            f'  <label for="email">Email</label>\n  <input id="email" type="email" name="email" required '
            f'autocomplete="email" placeholder="you@example.com" value="{e(email)}">\n'
            f'  <button class="primary">Email me a code</button>\n</form>\n') if mail else ""
    body = (f"<h1>Sign in</h1>\n{notice}\n{providers}\n{form}"
            + (f'<p class="others"><a href="/signin?next={nxt}">Sign in another way</a></p>\n' if email_only else "")
            + '<p class="fine">By continuing you agree to the <a href="/terms">Terms</a> and acknowledge the '
              '<a href="/privacy">Privacy Policy</a>.</p>')
    page(response, "Sign in", body, status=status, headers=headers or [], foot=_FOOT)


def _another(email: str, next_path: str, look: str) -> str:
    """The form that asks for a new code: the sign-in page's own post, taken and counted as a first request is. Its
    button is the page's one thing to do (``primary``), or a line beside another (``link``)."""
    stacked = ' class="stack"' if look == "primary" else ""
    return (f'<form{stacked} method="post" action="/signin/email"><input type="hidden" name="email" value="{e(email)}">'
            f'<input type="hidden" name="next" value="{e(next_path)}"><button class="{look}">Send a new code</button></form>')


def code_page(response: Any, email: str, next_path: str, refused: str | None = None, status: int = 200,
              headers: list[tuple[str, str]] | None = None) -> None:
    """The page that takes the code mailed to ``email``, in the browser that asked for it."""
    body = (f'<h1>Check your email</h1>\n<p class="lead">Enter the code sent to <strong>{e(email)}</strong></p>\n'
            f'{_notice(e(refused) if refused else None)}\n<form class="stack" method="post" '
            f'action="/signin/email/verify">\n'
            f'  <input type="hidden" name="next" value="{e(next_path)}">\n  <label for="code">Code</label>\n'
            '  <input id="code" class="code" name="code" inputmode="numeric" autocomplete="one-time-code" '
            'pattern="[0-9 ]{8,9}" maxlength="9" placeholder="12345678" required autofocus>\n'
            '  <button class="primary">Sign in</button>\n</form>\n'
            f'<div class="others">{_another(email, next_path, "link")}'
            f'<a href="/signin?next={quote(next_path, safe="")}">Use another email</a></div>\n'
            '<p class="fine">The code works for 10 minutes, and only in this browser.</p>')
    page(response, "Check your email", body, status=status, headers=headers or [])


def dead_code_page(response: Any, email: str, next_path: str, why: str, status: int = 400,
                   headers: list[tuple[str, str]] | None = None) -> None:
    """A code that no longer works: why, and one button for a new one."""
    body = (f"<h1>That code no longer works</h1>\n{_notice(e(why))}\n"
            f'<p class="lead">A new one goes to <strong>{e(email)}</strong></p>\n{_another(email, next_path, "primary")}\n'
            f'<p class="others"><a href="/signin?next={quote(next_path, safe="")}">Use another email</a></p>')
    page(response, "That code no longer works", body, status=status, headers=headers or [])


def signin_failed(response: Any, why: str, next_path: str, status: int = 400,
                  headers: list[tuple[str, str]] | None = None) -> None:
    """A sign-in that ended without one: why, and the way back."""
    body = (f"<h1>Not signed in</h1>\n{_notice(e(why))}\n"
            f'<div class="ways"><a class="btn primary" href="/signin?next={quote(next_path, safe="")}">Try again</a></div>')
    page(response, "Not signed in", body, status=status, headers=headers or [])


def connect_failed(response: Any, why: str, status: int = 400, headers: list[tuple[str, str]] | None = None) -> None:
    """A sign-in method that was not connected to the account: why, and the way back to the account page."""
    body = (f"<h1>Not connected</h1>\n{_notice(e(why))}\n"
            '<div class="ways"><a class="btn primary" href="/account#methods">Back to your account</a></div>')
    page(response, "Not connected", body, status=status, headers=headers or [])


def _since(milliseconds: float) -> str:
    minutes = int(milliseconds // 60_000)
    return "less than a minute ago" if minutes < 1 else "a minute ago" if minutes == 1 else f"{minutes} minutes ago"


def device_page(response: Any, *, code: str | None = None, who: dict[str, str] | None = None, ago: float = 0,
                asked: dict[str, str] | None = None, refusal: str | None = None, status: int = 200) -> None:
    """The code ``cad login`` shows, asked for; or the question about the code given. Both are shown to a browser
    signed in (``GET /device`` leads any other to sign in first)."""
    if not code:
        body = ('<h1>Sign in to the CLI</h1>\n<p class="lead">Enter the code <code>cad login</code> shows in your '
                f'terminal.</p>\n{_notice(e(refusal) if refusal else None)}\n<form class="stack" method="get" action="/device">\n'
                '  <label for="code">Code</label>\n  <input id="code" class="code" name="code" autocomplete="off" '
                'autocapitalize="characters" spellcheck="false" placeholder="XXXX-XXXX" required autofocus>\n'
                '  <button class="primary">Continue</button>\n</form>')
        return page(response, "Sign in to the CLI", body, status=status, header="member")
    asked = asked or {}

    def said(key: str) -> str:
        return e(asked[key]) if asked.get(key) else '<span class="muted">not given</span>'

    body = ('<h1>Sign in to the CLI?</h1>\n<p class="lead">Approve only if your terminal shows this code</p>\n'
            f'{_notice(e(refusal) if refusal else None)}\n<p class="shown">{e(code)}</p>\n<table>\n'
            f'<tr><th scope="row">Machine</th><td>{said("machine")}</td></tr>\n'
            f'<tr><th scope="row">Program</th><td>{said("program")}</td></tr>\n'
            f'<tr><th scope="row">From</th><td>{said("from")}</td></tr>\n'
            f'<tr><th scope="row">Started</th><td>{_since(ago)}</td></tr>\n</table>\n'
            f'<form class="acts" method="post" action="/device">\n  <input type="hidden" name="code" value="{e(code)}">\n'
            '  <button class="primary" name="decision" value="allow">Approve</button>\n'
            '  <button name="decision" value="deny">Cancel</button>\n</form>\n'
            + (_signed_in_as(who, f"/device?code={code}") if who else ""))
    page(response, "Sign in to the CLI?", body, status=status, header="member")


def device_done(response: Any, allowed: bool) -> None:
    """The answer recorded: the last page of the browser's side."""
    if allowed:
        return page(response, "Approved", '<h1>Approved</h1>\n<p class="lead">Return to your terminal: '
                    "<code>cad login</code> carries on there. You can close this page.</p>", header="member")
    page(response, "Cancelled", '<h1>Cancelled</h1>\n<p class="lead">Nothing was signed in. You can close this page.</p>',
         header="member")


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
            + f'</ul>\n<form class="acts" method="post" action="/oauth/authorize">\n  <input type="hidden" name="handle" '
              f'value="{e(handle)}"><input type="hidden" name="asked" value="{e(asked)}">\n  {scopes}\n'
              '  <button class="primary" name="decision" value="allow">Allow</button>\n'
              '  <button name="decision" value="deny">Deny</button>\n</form>\n'
              '<p class="fine">Disconnect it any time on <a href="/account#apps">your account page</a>.</p>\n'
            + _signed_in_as(who, asked))
    page(response, f"Connect {details['clientName']}", body, headers=headers, forms_leave=True, header="member")


def consent_failed(response: Any, why: str, status: int = 400, headers: list[tuple[str, str]] | None = None) -> None:
    """An authorization that cannot go on: why, said here, since the app that asked is not trusted with it."""
    page(response, "Not connected", f'<h1>This app was not connected</h1>\n{_notice(e(why))}\n'
                                    '<p class="lead">Start again from the app.</p>', status=status, headers=headers or [])


def _asking(action: str, ident: str, label: str) -> str:
    """A row's button: it leads to the page that confirms ``action`` of ``ident`` (a GET, which changes nothing)."""
    return (f'<form method="get" action="/account"><input type="hidden" name="confirm" value="{e(action)}">'
            f'<input type="hidden" name="id" value="{e(ident)}"><button>{e(label)}</button></form>')


def _row(what: str, details: list[str], button: str) -> str:
    return (f"<li><div><span>{what}</span>" + "".join(f'<span class="muted">{each}</span>' for each in details)
            + f"</div>{button}</li>")


def _panel(title: str, about: str, inside: str, *, ident: str = "", danger: bool = False) -> str:
    """One part of the account page: its heading, what it is, and its rows and forms."""
    name = f' id="{ident}"' if ident else ""
    return (f'<section{name} class="{"panel danger" if danger else "panel"}"><h2>{title}</h2>\n{about}\n{inside}'
            "</section>\n")


_PROVIDERS = {"github": "GitHub", "google": "Google", "email": "Email code"}


def method_label(method: dict[str, Any]) -> tuple[str, str]:
    """A sign-in method as the account page says it: its provider, and what it is there (GitHub's login and address,
    Google's address, the address a code was mailed to)."""
    label = _PROVIDERS.get(method["provider"], method["provider"])
    return label, " · ".join(part for part in (f"@{method['login']}" if method.get("login") else "", method["email"])
                             if part)


def _methods_panel(methods: list[dict[str, Any]], connect: list[tuple[str, str]], addresses: list[str],
                   mail: bool) -> str:
    """Sign-in methods: each way the account signs in (one it can lose, where it has another), then each provider set
    up here that it does not sign in with yet, a link to connect it; and the addresses an email code signs in by."""
    rows = []
    for method in methods:
        label, detail = method_label(method)
        rows.append(_row(e(label), [e(detail), *([e(f"since {method['created'][:10]}")] if method.get("created") else [])],
                         _asking("remove", method["id"], "Remove") if len(methods) > 1 else ""))
    for provider, href in connect:
        rows.append(_row(e(_PROVIDERS[provider]), ["not connected"],
                         f'<a class="btn" href="{e(href)}">Connect {e(_PROVIDERS[provider])}</a>'))
    codes = (f'<p class="fine">An email code to {e(", ".join(addresses))} signs in here too.</p>'
             if mail and addresses else "")
    return _panel("Sign-in methods", '<p class="muted">The ways this account signs in. One email address is one '
                  "account: a way of signing in that vouches for an address this account holds signs in here.</p>",
                  f'<ul class="rows">{"".join(rows)}</ul>{codes}', ident="methods")


def _profile_panel(found: dict[str, Any]) -> str:
    """Your name and your username, each changed here."""
    return _panel("Profile", '<p class="muted">Your name and your username. A sign-in never changes a name you set '
                  "here.</p>",
                  '<form method="post" action="/account" class="make">\n  <input type="hidden" name="action" value="name">\n'
                  f'  <label>Name <input name="name" value="{e(found.get("name") or "")}" maxlength="100" '
                  'autocomplete="name"></label>\n  <button>Save name</button>\n</form>\n'
                  '<form method="post" action="/account" class="make">\n  <input type="hidden" name="action" '
                  'value="username">\n'
                  f'  <label>Username <input name="username" value="{e(found.get("username") or "")}" required '
                  f'maxlength="{MAXIMUM + 1}" autocapitalize="none" autocomplete="username" spellcheck="false"></label>\n'
                  '  <button>Save username</button>\n</form>\n'
                  f'<p class="fine">3 to {MAXIMUM} lower-case letters, digits and single hyphens, unique on cad.fun. '
                  "Changing it frees the one before for anyone to take.</p>", ident="profile")


def account_page(response: Any, found: dict[str, Any], tokens: list[dict[str, Any]], apps: list[dict[str, Any]],
                 notice: str = "", status: int = 200, *, methods: list[dict[str, Any]] | None = None,
                 connect: list[tuple[str, str]] | None = None, addresses: list[str] | None = None,
                 mail: bool = False) -> None:
    """The account signed in, a page of settings: who it is, then a panel each for its name and username, the ways it
    signs in (and the providers it can connect, each a link: ``connect``), the computers and apps connected to it, its
    personal tokens, and, set apart as the one that cannot be undone, the account itself; each changed here. Its files
    are the home's."""
    app_rows = [_row(e(app["name"]), [*(["its own name for itself"] if app["claimed"] else []),
                                      e(f"{' '.join(app['scopes'])} · connected {app['since'][:10]}")],
                     _asking("disconnect", app["id"], "Disconnect")) for app in apps]
    token_rows = [_row(e(token["name"]), [e(f"{' '.join(token['scopes'])} · "
                                            f"{'until ' + token['expires'][:10] if token['expires'] else 'never expires'}"
                                            f" · {'used ' + token['used'][:10] if token['used'] else 'never used'}")],
                       _asking("revoke", token["id"], "Revoke")) for token in tokens]
    days = "".join(f'<option value="{each}">after {each} days</option>' for each in DAYS)
    username = f"@{found['username']}" if found.get("username") else ""
    title = found["name"] or username or found["email"]
    who = (f"<div class=\"profile\"><div><h1>{e(title)}</h1>\n<p class=\"muted\">"
           f"{e(' · '.join(part for part in (username, found['email']) if part and part != title))}</p></div>\n"
           '<form method="post" action="/signout"><button>Sign out</button></form></div>\n')
    panels = [
        _profile_panel(found),
        _methods_panel(methods or [], connect or [], addresses or [], mail),
        _panel("Connected apps", '<p class="muted">Each computer signed in by cad login (cad), and each app you '
               "allowed to use this account. One that is disconnected is signed out at once, and asks you again to "
               "connect.</p>", f'<ul class="rows">{"".join(app_rows)}</ul>' if app_rows else "<p>None yet.</p>",
               ident="apps"),
        _panel("Personal tokens", '<p class="muted">For CI: set CAD_TOKEN to one, and cad uses it instead of cad '
               "login.</p>", (f'<ul class="rows">{"".join(token_rows)}</ul>' if token_rows else "<p>None yet.</p>")
               + '\n<form method="post" action="/account" class="make">\n  <input type="hidden" name="action" value="make">\n'
                 '  <label>Name <input name="name" required maxlength="100"></label>\n'
                 f'  <label>Expires <select name="days"><option value="">never</option>{days}</select></label>\n'
                 '  <label class="check"><input type="checkbox" name="build" value="1" checked> may change files '
                 '(cad:build)</label>\n  <button class="primary">Make a token</button>\n</form>'),
        _panel("Delete the account", "<p>This signs out at once every browser, computer and app signed in to it, and "
               "deletes every file, share and personal token of it within minutes. It cannot be undone.</p>",
               '<form method="post" action="/account" class="sure">\n  <input type="hidden" name="action" '
               f"value=\"delete-account\">\n  <label>Type its email, {e(found['email'])}, to confirm "
               '<input name="confirm" required autocomplete="off"></label>\n'
               '  <button class="danger">Delete the account</button>\n</form>', danger=True),
    ]
    page(response, "Your account", f"{who}{notice}\n{''.join(panels)}{_FOOTER}", status=status, header="member",
         wide=True)


def confirm_page(response: Any, title: str, what: str, action: str, ident: str, label: str) -> None:
    """The page that confirms a change: what it is and what goes with it, the button that posts it, and Cancel."""
    body = (f"<h1>{e(title)}</h1>\n{what}\n<div class=\"acts\">\n<form method=\"post\" action=\"/account\">"
            f'<input type="hidden" name="action" value="{e(action)}">\n<input type="hidden" name="id" value="{e(ident)}">'
            f'<button class="danger">{e(label)}</button></form>\n'
            '<form method="get" action="/account"><button>Cancel</button></form>\n</div>')
    page(response, title, body, header="member")


def deleted_page(response: Any, headers: list[tuple[str, str]]) -> None:
    page(response, "Account deleted", '<h1>Your account was deleted</h1>\n<p class="lead">Every browser, computer '
         "and app signed in to it is signed out and its shares are closed; its files and personal tokens are being "
         "deleted. Signing in again makes a new, empty account.</p>", headers=headers, header="visitor")
