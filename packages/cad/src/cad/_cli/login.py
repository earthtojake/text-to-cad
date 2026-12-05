"""``cad login [URL] [--wait] [--json]`` -- sign in to the remote (``cad/_account``), by the device flow.

The remote is URL's origin where given (kept as the ``remote`` setting, ``cad/_state/remote.py``), else
``services.remote_url()``. The command starts a flow and says its page and code. Where a person can wait for it (a
terminal, no ``--json``, not CI; or ``--wait``) it opens the page in a browser where one can be opened and waits for
the person to allow it. Where no one can, it keeps the flow (``account.json``) and returns at once; the next ``cad
login`` finishes it. Signed in, the tokens are kept in the system's keychain, else in ``account.json`` in the state
folder (``cad/_account/tokens.py``), and the command says which. Already signed in, or signed in by ``CAD_TOKEN`` (the
configured remote's alone), it says so and asks nothing. A remote over plain http that is not this computer itself is
refused before anything is asked (``client.Insecure``): no sign-in travels in clear text. Denied: ``declined``, exit
1; expired: ``failed``, exit 1, naming ``cad login`` again.
Under ``--json`` the page and code go to stderr and one object to stdout: ``{"ok": true, "remote", "account": {"id",
"email", "name", "via"}, "store": "keychain"|"file"|"env"}``, or while pending ``{"ok": true, "pending": true,
"remote", "signin": {"url", "code", "expires"}}``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Sequence
from typing import Any

DEFAULT_PROG = "cad login"
# How a person signs in, as the remote names it, in their words.
VIA = {"github": "GitHub", "google": "Google", "email": "an email code"}


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog=prog, description=(
        "Sign in to cad.fun, or to the remote URL names (kept as the remote), by a code you allow in a browser. At a "
        "terminal, or with --wait, it waits for you; elsewhere it prints the page and the code and returns, and the "
        "next cad login finishes the sign-in. The token is kept in the system's keychain, else in account.json in "
        "cad's state folder. CAD_TOKEN, a personal token, wins over it."))
    parser.add_argument("url", nargs="?", metavar="URL",
                        help="the remote's origin, http(s)://HOST[:PORT]; kept for every later command")
    parser.add_argument("--wait", action="store_true", help="wait for the sign-in where no terminal would")
    parser.add_argument("--json", action="store_true", help="one JSON object on stdout; the page and code on stderr")
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._account.client import Unreachable
    from cad._account.device import Refused
    from cad._cli.errors import Failure, write

    args = build_parser(prog).parse_args(argv)
    try:
        return _login(args)
    except Failure as failure:
        return write(failure, prog=prog, as_json=args.json)
    except (Unreachable, Refused) as error:
        return write(Failure(str(error), "failed"), prog=prog, as_json=args.json)


def who(account: dict[str, Any]) -> str:
    """An account as a line says it: its email and how it signs in (``ada@example.com (GitHub)``)."""
    via = VIA.get(str(account.get("via")), account.get("via"))
    name = account.get("email") or account.get("id")
    return f"{name} ({via})" if via else str(name)


def _answer(args: argparse.Namespace, found: dict[str, Any], line: str) -> int:
    if args.json:
        print(json.dumps({"ok": True, **found}, separators=(",", ":")))
    else:
        print(line)
    return 0


def _person(account: dict[str, Any]) -> dict[str, Any]:
    from cad._account.client import via

    return {"id": account.get("id"), "email": account.get("email"), "name": account.get("name") or "",
            "via": via(account)}


def _login(args: argparse.Namespace) -> int:
    from cad._account import client, tokens
    from cad._cli.consent import interactive
    from cad._cli.errors import Failure
    from cad._state import remote
    from cad._state.services import remote_url

    if args.url:
        try:
            origin = remote.origin(args.url)
        except ValueError as error:
            raise Failure(str(error), "invalid_argument") from None
        if not client.secure(origin):
            raise client.Insecure(origin)
        try:
            remote.change(origin)
        except OSError as error:
            print(f"cad login: the remote was not kept as the setting ({error}): later commands use "
                  f"{remote_url()}", file=sys.stderr)
    else:
        origin = remote_url()
    if not client.secure(origin):  # no sign-in, and no token of one, over clear text
        raise client.Insecure(origin)
    host = client.host(origin)

    env = client.env_token(origin)
    if env:
        person = _person(client.account(origin, env))
        return _answer(args, {"remote": origin, "account": person, "store": "env"},
                       f"Signed in to {host} as {who(person)} by CAD_TOKEN, which cad keeps nowhere.")
    found = tokens.load(origin)
    if found is not None and found[2] is not None:
        person, store, _ = found
        return _answer(args, {"remote": origin, "account": person, "store": store, "already": True},
                       f"Already signed in to {host} as {who(person)}.")

    from cad._account import device

    waits = args.wait or interactive(args.json)
    flow = device.Pending.read(tokens.pending(origin, time.time()))
    told = sys.stderr if args.json else sys.stdout
    started = flow is None
    if flow is None:
        flow = device.start(origin)
        if not waits:
            try:
                tokens.keep_pending(origin, flow.kept())
            except OSError as error:
                raise Failure(f"could not keep the sign-in for the next cad login ({error}): run cad login in a "
                              "terminal of your own", "failed") from None
    if waits:
        minutes = max(1, round((flow.expires - time.time()) / 60))
        print(f"To sign in, open {flow.url} and enter {flow.user_code}\n(or open {flow.complete}). The code lasts "
              f"{minutes} minute{'' if minutes == 1 else 's'}.", file=told, flush=True)
        _open(flow.complete)
    try:
        # A flow just started is not asked about where no one waits: the person has not seen its code yet.
        got = device.wait(origin, flow) if waits else "authorization_pending" if started else device.poll(origin, flow)
    except device.Denied:
        tokens.drop_pending(origin)
        raise Failure(f"the sign-in to {host} was denied: nothing was kept", "declined") from None
    except device.Expired:
        tokens.drop_pending(origin)
        raise Failure("the code expired before it was allowed: run cad login again", "failed",
                      next=["cad login"]) from None
    if isinstance(got, str):  # no one waits, and the person has not allowed it yet
        minutes = max(1, round((flow.expires - time.time()) / 60))
        line = (f"To sign in, open {flow.complete} (code {flow.user_code}, {minutes} minute"
                f"{'' if minutes == 1 else 's'}), then run cad login again.")
        if args.json:
            print(line, file=sys.stderr, flush=True)
        return _answer(args, {"pending": True, "remote": origin, "signin": flow.said()}, line)
    return _finish(args, origin, got)


def _finish(args: argparse.Namespace, origin: str, got: Any) -> int:
    from cad._account import client, device, tokens

    host = client.host(origin)
    person = _person(client.account(origin, got.access))
    try:
        store = tokens.keep(origin, person, got)
    except tokens.Unkept:
        device.revoke(origin, got.refresh)
        tokens.drop_pending(origin)
        return _answer(args, {"remote": origin, "account": person, "store": None},
                       f"Signed in to {host} as {who(person)}, but kept nothing: no keychain answers here and the "
                       "state folder cannot be written. Run cad login in a terminal of your own.")
    where = (f"The token is in {tokens.keychain_name(tokens.keychain())}." if store == "keychain"
             else "The token is in account.json in the state folder (no keychain here).")
    return _answer(args, {"remote": origin, "account": person, "store": store},
                   f"Signed in to {host} as {who(person)}. {where}")


def _open(url: str) -> None:
    """The sign-in's page opened in a browser where one can be: never over SSH, and on Linux only with a display."""
    from cad._cli.consent import interactive

    if not interactive() or os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
        return
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return
    try:
        import webbrowser

        webbrowser.open(url)
    except Exception:  # noqa: BLE001 - the page and code are said all the same
        pass


if __name__ == "__main__":
    raise SystemExit(main())
