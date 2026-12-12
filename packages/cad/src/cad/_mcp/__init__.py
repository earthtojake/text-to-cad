"""The CAD app beside an agent's chat, ``cad mcp``: its protocol core (``core``), the router its page reads through
(``http``), its tools, views and sidebar, and the viewer's ``/mcp`` route that earlier releases' transports relay to
(``server``); and the side an agent app starts, which serves the app over its standard input and output
(``stdio``).

Importing it attaches telemetry's observer to the engine's verbs (``cad._telemetry.observers``), as the command and the
viewer do.
"""

from cad._telemetry import observers as _observers

_observers.install()
del _observers
