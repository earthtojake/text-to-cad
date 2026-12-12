"""The viewer service's process (``cad._viewer.service``), by the name the clients of 0.10.0 to 0.11.11 start it with,
and every earlier release's starter, which may name itself (``--starter``); this release's starts it by this name too
(``cad._engine.client.DAEMON_MODULE``), the one every release's process list knows. It starts at once; its start is
never cad's own update (``cad._update.check``)."""
import sys

if __name__ == "__main__":
    from cad._viewer.service import main

    raise SystemExit(main(sys.argv[1:]))
