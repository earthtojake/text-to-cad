"""cad's own update, by the name every release from 0.11.12 on starts it in the release it updates to:
``python -P -m cad_server._internal.auto_update_helper <told>`` (the update's handshake, ``entry``). Its code is
``cad._update.updater``."""
import json
import sys

if __name__ == "__main__":
    from cad._update.updater import main

    main(json.loads(sys.argv[1]))
