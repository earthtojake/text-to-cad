"""What the hosted service (cad.fun) imports of cad: the one module of the package it may import, beside the root's
``__version__``.

The service answers the local viewer service's API from accounts' documents, and does it with the local service's
own code wherever the two do the same thing: the request and its answer, the refusal, a document's version, kind and
page, the home's places, a model's parameters as a page reads them, the pieces a page draws and how they are made,
the settings a page keeps, sharing's rules and the command's catalogue of verbs. The code stays where the local
service has it, in cad's private packages; this module names what the service uses of it, so the service reaches
into none of them and what it depends on is listed in one place. A test holds the service to it.

Not the library's API: no model script imports it, the root's ``__all__`` does not name it and the library's
reference does not list it. It is the server's code, as the packages it names are (the library imports nothing of
it), and the one module outside the CAD app's adapter that imports the adapter's catalogue of verbs, which the
service's own MCP server lists; it names no agent app. The service is built from the same commit as the package it
imports (its function's package carries the modules of cad this one imports, its CAD functions' image cad's wheel),
so a name here changes together with the service, in one change; renaming or removing one is a change to the service.

A name is the private one's own where it says what it is here, else one that does (``HOME_LIMIT``, ``files_version``,
``parameters_served``, ...). Where the service uses many names of one module, the module itself is named, as a
namespace (``derived``, ``making``, ``sharing``, ``catalog``, the settings' modules, ...).

Importing it loads no CAD kernel and no numpy: the service's API function imports it.
"""

from __future__ import annotations

# The request and its answer, as the local service reads and writes them.
from cad._viewer.response import VERSION_HEADER, Captured, Request, Response
from cad._viewer.url_norm import Query, request_pathname, request_query
from cad._viewer.content_types import content_type_for_path

# The refusal, what a change carries, the page's headers and its ``<base>``, a change to the home.
from cad._viewer.http_app import (CHANGING_METHODS, PARAMETER_STATUS, POST_GUARD_HEADER, RAW_FILE_HEADERS, ApiError,
                                  send_json, with_page_base)
from cad._viewer.http_app import _HOME_ACTIONS as HOME_ACTIONS
from cad._viewer.http_app import _LIBRARY_BODY_LIMIT as HOME_BODY_LIMIT

# The home: its places, the most rows a place lists, a place's revision, a search's match, a row's picture.
from cad._viewer.home import LIMIT as HOME_LIMIT
from cad._viewer.home import _holds as holds_words
from cad._viewer.home import _revision as place_revision
from cad._viewer.home import parse_place, picture_png

# A document: its id's shape, a file's state, its kind, its version (its files together), its page's address.
from cad._engine.ids import is_id, stamp
from cad._viewer.kinds import FILE_KINDS, file_kind
from cad._viewer.document_files import together as files_version
from cad._viewer.pages import PAGE_PREFIX, document_page

# A model's parameters: as its document records them, read back, and as a page reads them with no worker.
from cad._engine.parameters import record as parameters_record
from cad._engine.parameters import recorded as parameters_recorded
from cad._engine.parameters import served as parameters_served

# What a page draws and how it is made: the pieces' names, their store and answer, a job that makes them, an export,
# a picture, and the numbers a piece is made by.
from cad._engine import giving
from cad._engine.mesh_format import FACTS_VERSION, TESSELLATION, meshed_by, structured_by
from cad._viewer import derived, exporting, making, pictures
from cad import _documents as document_types  # what cad does of each document type: ``document_types.of(kind)``

# Sharing's rules, and the command's catalogue of verbs, read as its hosted server offers them.
from cad._share import sharing
from cad._mcp import catalog

# The settings a page keeps, and the release notes and notices it has been shown.
from cad._state import background, community, grid, language, navigation, theme
from cad._update import notices
from cad._update.notices import _ids as dismissed_notices
from cad._viewer import whats_new
from cad._viewer.whats_new import _seen as seen_releases

__all__ = [
    "CHANGING_METHODS", "FACTS_VERSION", "FILE_KINDS", "HOME_ACTIONS", "HOME_BODY_LIMIT", "HOME_LIMIT",
    "PAGE_PREFIX", "PARAMETER_STATUS", "POST_GUARD_HEADER", "RAW_FILE_HEADERS", "TESSELLATION", "VERSION_HEADER",
    "ApiError", "Captured", "Query", "Request", "Response",
    "background", "catalog", "community", "content_type_for_path", "derived", "dismissed_notices", "document_page", "exporting",
    "file_kind", "files_version", "giving", "grid", "holds_words", "is_id", "language", "making", "meshed_by",
    "navigation", "notices", "parameters_record", "parameters_recorded", "parameters_served", "parse_place",
    "picture_png", "pictures", "place_revision", "request_pathname", "request_query", "seen_releases", "send_json",
    "sharing", "stamp", "structured_by", "theme", "whats_new", "with_page_base",
]
