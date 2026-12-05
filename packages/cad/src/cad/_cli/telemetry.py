"""``cad telemetry`` -- show or change the usage stats and crash reports cad sends: from CAD's apps
(``cad-mcp`` and ``cad viewer``) and its build daemon.

They are sent by default once a ``cad`` command has said so (``cad/_telemetry/recorder.py``). ``status`` (the
default) says what is sent and why, and says that notice itself if no command has yet; ``on`` and ``off``
keep the person's choice in the state folder, which every process of the server's reads: ``on`` sends what the
default does, as the person's own answer, and ``off`` sends nothing. ``DO_NOT_TRACK=1`` or
``CAD_TELEMETRY=0`` in a process's environment turns it off for that process, and ``CAD_TELEMETRY=1``
on, without changing the choice kept here.
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

DEFAULT_PROG = "cad telemetry"

_REASONS = {
    "environment": "set by DO_NOT_TRACK or CAD_TELEMETRY in this environment",
    "choice": "your choice",
    "default": "by default, since cad said so{when}",
    "untold": "not until a cad command says so, which none does in CI or from a development install",
    "unavailable": "the telemetry setting could not be read",
}


def describe(found: dict[str, Any] | None = None, *, path: Path | None = None) -> str:
    """``on`` or ``off``, and why: what ``cad telemetry`` and ``cad doctor`` say."""
    from cad._telemetry.recorder import status, told_at

    found = found if found is not None else status(path=path)
    told = told_at(path) if found["reason"] == "default" else None
    when = time.strftime(" on %Y-%m-%d", time.localtime(told)) if told else ""
    return f"{'on' if found['sharing'] else 'off'}: {_REASONS.get(found['reason'], _REASONS['unavailable']).format(when=when)}"


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad._cli.parser import parser as command_parser

    parser = command_parser(
        prog=prog,
        description=(
            "Show or change the usage stats and crash reports cad sends from its commands, CAD's apps (the CAD app "
            "in an agent app, and the viewer) and its build daemon. By default, once a cad command has said so: a random "
            "install id, versions, the OS and agent app, which cad commands ran and the names of the options they "
            "were given (never a value, a path or a file name), counts of CAD tool calls, view activity, which of "
            "the viewer's tools and settings are used (never a value or a name), files shown by format, builds and "
            "snapshots, how they ended and how long they took, and where cad's own code failed (never a "
            "message). `off` sends nothing. Never file names, paths, contents or prompts."
        ),
    )
    parser.add_argument("action", nargs="?", choices=("status", "on", "off"), default="status")
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    args = build_parser(prog).parse_args(argv)
    from cad._telemetry.recorder import PRIVACY_URL, choose, notify, off_command, request_deletion, status
    from cad._state.settings import settings_path

    if args.action in ("on", "off"):
        # An off is kept before the receiver is asked to delete (a person at a terminal waits for that).
        chosen = choose(args.action == "on", by="cli", forget=request_deletion if args.action == "off" else None)
        if not chosen["saved"]:
            # A failure of the work, said as every command's is (``cad._cli.errors``): on stderr.
            from cad._cli.errors import Failure, write

            return write(Failure(f"could not save the choice: the state directory ({settings_path().parent}) could not "
                                 "be written. Telemetry is unchanged; DO_NOT_TRACK=1 in an app's environment keeps it "
                                 "off there."), prog=prog, as_json=False)
        if args.action == "off":
            print("Telemetry is off; the install id was deleted"
                  + (" and the data sent under it was deleted." if chosen.get("forgotten")
                     else ". The data sent under it will be deleted the next time cad can reach its server."))
    else:
        notify()  # where a person looks for it: said here when no command has said it yet
    found = status()
    if args.action != "off":
        print(f"Telemetry is {describe(found)}.")
        if found["reason"] == "default":
            print("It counts cad's commands and the names of their options, CAD's tool calls, views, files shown, "
                  f"builds and snapshots, and reports where cad's own code failed -- never what they hold: `{off_command()}` turns it off.")
        if found["id"]:
            print(f"Install id: {found['id']}")
    if found["reason"] == "environment" and args.action in ("on", "off"):
        print("Note: this environment's DO_NOT_TRACK or CAD_TELEMETRY overrides the choice here.")
    print(f"Privacy policy: {PRIVACY_URL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
