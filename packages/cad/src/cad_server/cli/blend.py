"""``cad blend``: the Blender file document type, which the viewer draws and no command works on.

``cad_server.cli.document_types`` answers it, from the registry (``cad.registry``).
"""

from __future__ import annotations

from collections.abc import Sequence

DOCUMENT_TYPE = "blend"
DEFAULT_PROG = "cad blend"


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad_server.cli.document_types import type_main

    return type_main(DOCUMENT_TYPE, argv, prog)


if __name__ == "__main__":
    raise SystemExit(main())
