"""The names earlier releases run cad's code by. Each module here is a forwarder of a few lines to where that code
is in ``cad`` now; releases already installed on computers start them by these names, and cannot be changed:

- ``_internal.auto_update_helper``: cad's own update, which every release from 0.11.12 on starts in the release it
  updates to (``python -P -m cad_server._internal.auto_update_helper <told>``, the update's handshake): its code is
  ``cad._update.updater``.
- ``_internal.engine_daemon``: the viewer service, as the clients of 0.10.0 to 0.11.11 start it and as this release
  does, by the name the process lists of every release know: ``cad._viewer.service``.
- ``_internal.proxy``: what the ``cad`` command that 0.10.0 to 0.11.11 wrote runs: ``cad._compat.bridge.proxy``.
- ``cli``: how 0.11 and earlier ran a command as a module (``python -m cad_server.cli.<type> <operation>``), which
  runs nothing and answers in the one line ``cad`` gives the same spelling.

``cad_server.__version__`` is cad's.
"""


def __getattr__(name: str):
    if name == "__version__":
        import cad

        return cad.__version__
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
