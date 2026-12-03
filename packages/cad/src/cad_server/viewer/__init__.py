"""The engine's viewer HTTP application and its short-lived launcher.

``cad viewer [FILE ...]`` ensures the installation's engine and opens its one
page: the home, or each file's page. The built React client ships in
``cad_server/_runtime/viewer``. The page addresses every document by path, ``/<id>``; a
request names a file by its absolute path.

No HTTP request thread imports OCP or build123d, and none reads a document: the page
reads each file it shows itself (with the view core), and the application lists the
files, serves their bytes and asks a model's live worker for its parameters and previews.
"""
