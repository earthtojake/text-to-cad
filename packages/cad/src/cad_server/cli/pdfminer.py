"""``cad pdfminer <operation>``: the pdfminer integration's command on a drawing's PDF (read).

The operations and their options are ``cad_server.cli.integrations``', from the registry
(``cad.registry``); ``python -m cad_server.cli.pdfminer <operation> ...`` runs what the ``cad`` command does.
"""

from __future__ import annotations

from collections.abc import Sequence

INTEGRATION = "pdfminer"
DEFAULT_PROG = "cad pdfminer"


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad_server.cli.integrations import integration_main

    return integration_main(INTEGRATION, argv, prog)


if __name__ == "__main__":
    raise SystemExit(main())
