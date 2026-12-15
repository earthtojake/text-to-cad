"""The engine's viewer HTTP application and its short-lived launcher.

``cad viewer [FILE ...]`` ensures the installation's viewer service and opens its one
page: the home, or each file's page. The built React client ships in
``cad/_static/viewer``. The page addresses every document by path, ``/p/<id>``; a
request names a file by its absolute path.

No HTTP request thread imports nanocct or build123d, and none reads a document: the page
draws what a document's reader makes of each file it shows (``/api/derived``, ``derived``),
and the application lists the files, serves their bytes and asks a model's live worker for
its parameters and previews.

Importing it attaches telemetry's observer to the engine's verbs (``cad._telemetry.observers``), as the command
does.
"""

from cad._telemetry import observers as _observers

_observers.install()
del _observers
