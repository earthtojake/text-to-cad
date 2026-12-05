"""``cad viewer`` prints or opens the running server's page URL, and exits.

The parser and launcher contract live in ``cad._viewer.main``.
"""

from __future__ import annotations

from collections.abc import Sequence

DEFAULT_PROG = "cad viewer"


def build_parser(prog: str = DEFAULT_PROG):
    """The parser of ``cad viewer`` (``cad._viewer.main``)."""
    from cad._viewer.main import build_parser as viewer_parser

    return viewer_parser(prog)


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    import sys

    from cad._viewer.main import main as launch

    return launch(list(sys.argv[1:] if argv is None else argv), prog=prog)


if __name__ == "__main__":
    raise SystemExit(main())
