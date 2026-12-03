"""``cad server``: the spelling earlier plugins, libraries and updaters call, kept. ``cad server start`` starts the
viewer service where it is not running (``cad.engine.client.start``: detached; with ``--foreground`` in this
process), exits 0 and says in one line that builds need no server now; ``cad server stop`` and ``cad server status``
run ``cad stop`` and ``cad status``, with their options and exit codes, and say the current spelling in one line on
stderr: earlier releases' installers and updaters call them. ``--rotate-token`` replaces the page token, asking first (``cad_server._internal.consent``).

Bare ``cad server`` (and ``cad server --port N``), which ran the server in this process and which releases 0.10.0 to
0.11.11 told a person to run outside an agent's sandbox, runs nothing: it is answered in one line. ``cad server
--rotate-token`` replaces the token, then runs the viewer here where none runs, as ``start --foreground`` does.

A start that fails asks for cad's own update before it gives up (``auto_update.after_failed_start``): a release whose
viewer cannot start still updates.

On Windows a start that ran then names each uv folder in an app's private copy of AppData, a copy of cad that app
runs instead of this one or uv's leftovers, to delete (``doctor.private_folders``): a line each, on stderr. It never
deletes one.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

DEFAULT_PROG = "cad server"
COMMANDS = ("start", "stop", "status")


def _port(parser: argparse.ArgumentParser, help: str = argparse.SUPPRESS) -> None:  # noqa: A002 - argparse's word
    parser.add_argument("--port", type=int, default=None, help=help)


def build_parser(prog: str = DEFAULT_PROG) -> argparse.ArgumentParser:
    from cad_server._internal.cli_parser import parser as command_parser
    from cad_server._internal.consent import add_yes
    parser = command_parser(prog, description="Kept for earlier releases: `cad server start` starts the viewer. "
                                              "Builds need no server: `cad status` says what runs, `cad stop` "
                                              "stops it.")
    _port(parser)  # ``cad server --rotate-token --port N``'s (see the module)
    parser.add_argument("--rotate-token", action="store_true",
                        help="replace the page token: every link and browser session made before stops working, in "
                             "the server running too; asked first")
    add_yes(parser, "with --rotate-token, replace the token")
    commands = parser.add_subparsers(dest="command", metavar="{" + ",".join(COMMANDS) + "}")
    start = commands.add_parser("start", help="start the viewer where it is not running",
                                description="Start the viewer, detached, where it is not running: one of an older "
                                            "release is replaced, and one of a newer release is joined, left "
                                            "running. Pages open on the viewer replaced are served on the same port "
                                            "by the one that starts.")
    _port(start, "the HTTP port the viewer takes, refused when another process holds it (else CAD_ENGINE_PORT, else "
                 "3245 or the port it rolled to); 0 takes any free port")
    start.add_argument("--foreground", action="store_true",
                       help="run it in this process, its log on this terminal, until it is stopped")
    for verb in ("stop", "status"):
        # ``cad stop`` and ``cad status`` now, run with what follows.
        commands.add_parser(verb, help=f"now `cad {verb}`", add_help=False).add_argument("rest", nargs="*")
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad_server.engine.cli import answered

    given = list(sys.argv[1:] if argv is None else argv)
    if given[:1] in (["stop"], ["status"]):
        from cad_server.engine.cli import run

        verb = given[0]
        print(f"cad: 'cad server {verb}' is 'cad {verb}' now; this ran it", file=sys.stderr, flush=True)
        return run(verb, given[1:], f"{prog} {verb}")
    args = build_parser(prog).parse_args(given)
    return answered(_start, args, f"{prog} start" if args.command else prog)


def _start(args: argparse.Namespace, prog: str) -> int:
    """``cad server start``: this release's viewer started, detached (``client.start``), where it serves said on
    stdout and that builds need no server on stderr; with ``--foreground``, or ``cad server --rotate-token``, run here
    until it stops, once room is made for it (``client.make_way``). ``--rotate-token`` first; bare ``cad server``
    refused in one line."""
    from cad.engine import client
    from cad_server.engine.cli import Failed

    if args.command is None and not args.rotate_token:  # bare ``cad server``: an earlier spelling, run no more
        from cad_server.cli import _hint

        raise Failed(_hint(["server", *(["--port", str(args.port)] if args.port is not None else [])]) or "", 2,
                     "usage")
    if args.port is not None and not 0 <= args.port <= 65535:
        raise Failed("--port must be between 0 and 65535", 2)
    if args.rotate_token:
        _rotate(args, prog.removesuffix(" start"))
    if args.command == "start" and not args.foreground:
        from cad_server._internal import auto_update
        from cad_server.cli.doctor import private_folders

        try:
            print(client.start(args.port), flush=True)
        except Exception:
            target = auto_update.after_failed_start()
            if target is not None:
                print(f"cad: updating cad to {target}, then starting its viewer",
                      file=sys.stderr, flush=True)
            raise
        print("cad: builds no longer need a server; this started the viewer (`cad viewer` opens a page)",
              file=sys.stderr, flush=True)
        for line in private_folders():  # Windows: uv's folder in an app's private copy, named, never deleted
            print(f"cad: {line}", file=sys.stderr, flush=True)
        return 0
    running = client.make_way()
    if running is not None:
        print(running)
        return 0
    from cad_server.engine.service import main as serve

    return serve([], port=args.port, foreground=True, rotated=bool(args.rotate_token))


def _rotate(args: argparse.Namespace, prog: str) -> None:
    """``--rotate-token``: the page token replaced (``service.rotate_token``), which retires every link and session
    made before, for good: asked first (``cad_server._internal.consent``)."""
    from cad_server._internal.consent import confirm, retry
    from cad_server.engine.cli import Failed
    from cad_server.engine.service import rotate_token

    confirm("replacing the page token", "Replace the page token?", yes=bool(args.yes), as_json=False,
            command=retry(prog, ["--rotate-token", *(["--port", str(args.port)] if args.port is not None else [])]),
            preview=[f"{prog} --rotate-token replaces the page token: every viewer link and browser session made "
                     "with the one it has now stops working at once, in the viewer running too, and each page needs a "
                     "new link (cad viewer prints one). This cannot be undone."])
    try:
        rotate_token(told=lambda line: print(f"cad: {line}", file=sys.stderr, flush=True))
    except (OSError, ValueError) as error:
        raise Failed(f"cannot replace the page token: {getattr(error, 'strerror', None) or error}") from None
    print("cad: a new page token: every link and browser session made before no longer works", file=sys.stderr,
          flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
