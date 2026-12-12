"""What the hosted service (cad.fun) depends on in cad: the one module of the package it imports, beside the root's
``__version__``.

Both services answer one API, each a backend of the one service of it, so what the hosted service takes from cad is
short, and this is all of it:

- **The API** (``cad._service``): its ``wire`` (what both must say alike: the refusal ``wire.ApiError``, a change
  checked, the read of a document), its handlers, written once (``service``), and what a backend of them holds and
  answers (``Held``, ``Listed``, ``Stale``); and a person's feedback, what a service adds to it and its sending to the
  project's API (``feedback``). The hosted backend implements the rest in its own code.
- **The document types** (``document_types``, ``cad._documents``): what cad does of each type, and which a backend
  keeps (``document_types.kept``).
- **MCP** as both servers of the CAD app answer it (``mcp_protocol``), and the command's catalogue of verbs as a
  hosted server offers them (``catalog``).
- **Sharing's rules** (``sharing``): what a pushed document is and what its link is.
- **A request and its answer** (``Request``, ``Response``, ``Captured``, ``Query``, ``request_pathname``,
  ``request_query``, ``content_type_for_path``): the function is given an event and answers as the local server does.
- **The viewer service's own functions its backend calls**, each a module of them where it calls several: the
  home's places (``home``), a file's kind (``kinds``), an id and a file's state (``ids``), the numbers a piece is
  made by (``mesh_format``), the pieces' names, makers, exports and pictures (``derived``, ``making``,
  ``exporting``, ``pictures``), a document's page and its address (``PAGE_PREFIX``, ``document_page``,
  ``with_page_base``), a version of files together (``files_version``), a model's parameters as recorded and as a
  page reads them (``parameters_record``, ``parameters_recorded``, ``parameters_served``), and the settings a page
  keeps (``background``, ``community``, ``language``, ``navigation``, ``theme``, ``whats_new``,
  ``dismissed_notices``).

Nothing is named twice: what a module named here holds is reached through it, never beside it. The code stays where
the local service has it, in cad's private packages; the service reaches into none of them, and a test holds it to
this module. Not the library's API: no model script imports it, the root's ``__all__`` does not name it and the
library's reference does not list it. It is the one module outside the CAD app's adapter that imports the adapter's
catalogue of verbs; it names no agent app. The service is built from the same commit as the package it imports (its
function's package carries the modules of cad this one imports, its CAD functions' image cad's wheel), so a name
here changes together with the service, in one change.

Importing it loads no CAD kernel and no numpy: the service's API function imports it.
"""

from __future__ import annotations

# The API: its wire, its handlers written once, and what a backend of them holds and answers.
from cad._service import app as service
from cad._service import feedback, wire
from cad._service.backend import Held, Listed, Stale

# What cad does of each document type, and which a backend keeps.
from cad import _documents as document_types

# MCP as every server of the CAD app answers it, and the command's catalogue of verbs.
from cad._mcp import catalog
from cad._mcp import protocol as mcp_protocol

# Sharing's rules.
from cad._share import sharing

# A request and its answer, as the local server reads and writes them.
from cad._viewer.content_types import content_type_for_path
from cad._viewer.response import Captured, Request, Response
from cad._viewer.url_norm import Query, request_pathname, request_query

# The viewer service's own functions the hosted backend calls.
from cad._engine import ids, mesh_format
from cad._engine.parameters import record as parameters_record
from cad._engine.parameters import recorded as parameters_recorded
from cad._engine.parameters import served as parameters_served
from cad._state import background, community, language, navigation, theme
from cad._update.notices import dismissed_notices
from cad._viewer import derived, exporting, home, kinds, making, pictures, whats_new
from cad._viewer.document_files import together as files_version
from cad._viewer.http_app import with_page_base
from cad._viewer.pages import PAGE_PREFIX, document_page

__all__ = [
    "PAGE_PREFIX", "Captured", "Held", "Listed", "Query", "Request", "Response", "Stale",
    "background", "catalog", "community", "content_type_for_path", "derived", "dismissed_notices", "document_page",
    "document_types", "exporting", "feedback", "files_version", "home", "ids", "kinds", "language", "making",
    "mcp_protocol", "mesh_format", "navigation", "parameters_record", "parameters_recorded", "parameters_served",
    "pictures", "request_pathname", "request_query", "service", "sharing", "theme", "whats_new", "wire", "with_page_base",
]
