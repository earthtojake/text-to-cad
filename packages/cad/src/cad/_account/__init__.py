"""The remote's account on this computer: its tokens and where they are kept (``tokens``), the device flow ``cad
login`` signs in by (``device``), and the ``/v1`` client every command that needs the account speaks (``client``).
Imported only by those commands and by ``cad status``'s account line: never by the server, the library or a model's
worker."""
