"""``cad stop``: every script's worker asked to retire and the viewer stopped; ``--workers``, the workers alone
(``cad._cli.engine_verbs``'s ``stop``)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def build_parser(prog: str = "cad stop") -> argparse.ArgumentParser:
    from cad._cli.engine_verbs import parser_for

    return parser_for("stop", prog)


def main(argv: Sequence[str] | None = None, *, prog: str = "cad stop") -> int:
    from cad._cli.engine_verbs import run

    return run("stop", None if argv is None else list(argv), prog)


if __name__ == "__main__":
    raise SystemExit(main())
