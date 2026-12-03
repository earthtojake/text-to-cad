"""The viewer service's process (``cad_server.engine.service``, its HTTP application the server's,
``cad_server._internal.engine_host``). ``client.start`` runs it by this name, as releases 0.10.0 to 0.11.11 do, and
every earlier release's starter, which may name itself (``--starter``): kept. It starts at once; its start is never
cad's own update (``cad_server._internal.update_check``)."""
import sys

if __name__ == "__main__":
    from cad_server.engine.service import main

    raise SystemExit(main(sys.argv[1:]))
