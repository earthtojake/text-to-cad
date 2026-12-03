"""The viewer service's process (``cad_server.engine.service``, its HTTP application the server's,
``cad_server._internal.engine_host``). ``client.start`` runs it by this name, as releases 0.10.0 to 0.11.11 do. It
starts at once -- but where cad's own update is due, the start is that update (``cad_server._internal.auto_update``),
begun by the service before it serves anything (``cad_server.engine.service.main``)."""
import sys

if __name__ == "__main__":
    from cad_server.engine.service import main

    raise SystemExit(main(sys.argv[1:]))
