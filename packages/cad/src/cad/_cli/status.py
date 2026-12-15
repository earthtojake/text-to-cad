"""``cad status``: what runs -- the viewer, and each script's worker with what it is doing -- read from the record
and the viewer's door, never started (``cad._cli.engine_verbs``'s ``status``); then who is signed in to the remote, as
the remote confirms it within 2 seconds (``account_text``); and whether sharing is on here (``sharing_text``).
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from typing import Any


def build_parser(prog: str = "cad status") -> argparse.ArgumentParser:
    from cad._cli.engine_verbs import parser_for

    return parser_for("status", prog)


def main(argv: Sequence[str] | None = None, *, prog: str = "cad status") -> int:
    from cad._cli.engine_verbs import run

    return run("status", None if argv is None else list(argv), prog)


def account_text(found: dict[str, Any], why: str | None) -> str:
    """``cad status``'s account line (``cad._account.client.summary``): who is signed in, by what and where, and,
    where the remote did not answer for the sign-in, why not."""
    from cad._cli.login import VIA

    origin = found.get("remote")
    if not found.get("signedIn"):
        return f"account   not signed in to {origin} (cad login)"
    via = VIA.get(str(found.get("via")), found.get("via"))
    person = found.get("email") or found.get("id")
    if found.get("store") == "env":
        who = f"{person} by CAD_TOKEN" if person else "by CAD_TOKEN"
    else:
        who = f"{person} ({via})" if via else str(person)
    words = [f"{who} at {origin}"]
    if not found.get("confirmed"):
        words.append(f"not confirmed by the remote ({why or 'no answer'})")
    return "account   " + " · ".join(words)


def sharing_text(found: dict[str, Any]) -> str:
    """``cad status``'s sharing line (``cad._share.sharing.settings``): whether ``cad push --share`` shares here -- off
    by the share setting, or on, agreed to or with the first share's yes still to give."""
    if not found.get("on"):
        return "sharing   off on this computer (the viewer's share setting turns it on)"
    if not found.get("agreed"):
        return "sharing   on; the first share asks the person's yes (--yes)"
    return "sharing   on, agreed to on this computer"


if __name__ == "__main__":
    raise SystemExit(main())
