"""``cad status``: what runs -- the viewer, and each script's worker with what it is doing -- read from the record
and the viewer's door, never started (``cad_server.engine.cli``'s ``status``)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def build_parser(prog: str = "cad status") -> argparse.ArgumentParser:
    from cad_server.engine.cli import parser_for

    return parser_for("status", prog)


def main(argv: Sequence[str] | None = None, *, prog: str = "cad status") -> int:
    from cad_server.engine.cli import run

    return run("status", None if argv is None else list(argv), prog)


if __name__ == "__main__":
    raise SystemExit(main())
