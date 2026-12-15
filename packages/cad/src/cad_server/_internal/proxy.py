"""What the ``cad`` command that 0.10.0 to 0.11.11 wrote runs, ``python -P -m cad_server._internal.proxy``: the current
installation, run. Its code is ``cad._compat.bridge.proxy``."""
import sys

if __name__ == "__main__":
    from cad._compat.bridge.proxy import main

    sys.exit(main())
