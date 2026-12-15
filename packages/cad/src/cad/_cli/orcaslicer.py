"""``cad orcaslicer <operation>``: the orcaslicer integration's command on an OrcaSlicer G-code (thumbnails).

The operations and their options are ``cad._cli.integrations``', from the registry
(``cad.registry``); ``python -m cad._cli.orcaslicer <operation> ...`` runs what the ``cad`` command does.
"""

from __future__ import annotations

from collections.abc import Sequence

INTEGRATION = "orcaslicer"
DEFAULT_PROG = "cad orcaslicer"


def main(argv: Sequence[str] | None = None, *, prog: str = DEFAULT_PROG) -> int:
    from cad._cli.integrations import integration_main

    return integration_main(INTEGRATION, argv, prog)


if __name__ == "__main__":
    raise SystemExit(main())
