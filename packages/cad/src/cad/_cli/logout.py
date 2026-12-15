"""``cad logout [--json]`` -- sign out of the remote: its refresh token revoked there, and the sign-in removed from the
keychain and ``account.json`` (``cad/_account/tokens.py``). Not signed in, it says so (exit 0); signed in by
``CAD_TOKEN``, it says cad cannot remove that (exit 0). ``--json``: ``{"ok": true, "remote", "signedOut": bool,
"account"?: {...}, "revoked"?: bool}``.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

DEFAULT_PROG = "cad logout"


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.parser import parser as command_parser

    parser = command_parser(prog=prog, description=(
        "Sign out of cad.fun (the remote): its token revoked there and removed from this computer's keychain and "
        "cad's state folder."))
    parser.add_argument("--json", action="store_true", help="one JSON object on stdout")
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._account import client, device, tokens
    from cad._cli.errors import Failure, write
    from cad._state.services import remote_url

    args = build_parser(prog).parse_args(argv)
    origin = remote_url()
    host = client.host(origin)

    def answer(found: dict, line: str) -> int:
        print(json.dumps({"ok": True, "remote": origin, **found}, separators=(",", ":")) if args.json else line)
        return 0

    if tokens.env_token():
        return answer({"signedOut": False, "store": "env"},
                      "Signed in by CAD_TOKEN, which cad cannot remove: unset it.")
    try:
        gone = tokens.forget(origin)
    except OSError as error:
        return write(Failure(f"could not remove the sign-in from {tokens.path()}: {error}", "failed"), prog=prog,
                     as_json=args.json)
    if gone is None:
        return answer({"signedOut": False}, f"Not signed in to {host}.")
    person, held = gone
    revoked = device.revoke(origin, held.refresh) if held is not None else False
    return answer({"signedOut": True, "account": person, "revoked": revoked},
                  f"Signed out of {host} ({person.get('email') or person.get('id')})."
                  + ("" if revoked or held is None
                     else f" {host} could not be reached to revoke its token, which lapses unused within 30 days."))


if __name__ == "__main__":
    raise SystemExit(main())
