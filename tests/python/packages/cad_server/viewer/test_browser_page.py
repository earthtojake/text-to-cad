"""Whether a browser page shows a document (``serve.Server.in_page``): what a host with no app asks before it opens a
document's page once (``cad_server.mcp``)."""
import shutil
import tempfile
import unittest
from pathlib import Path

from cad._engine.serve import Server


class BrowserPageTest(unittest.TestCase):
    """The engine knows a browser page shows a document by that page's watch of it (its event stream's), which an MCP
    view's sync does not make, or by a browser opened on it a moment ago."""

    def test_only_a_browser_pages_watch_says_a_page_shows_the_document(self):
        folder = Path(tempfile.mkdtemp(prefix='browser-page-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        server = Server(mesh_mode='inline')
        self.addCleanup(server.stop)
        path = folder / 'part.xbf'
        ident = server.put(path, {'version': 'one', 'prototypes': [], 'name': 'part'}, {})
        server.watch(ident)  # an MCP view's, through its sync
        server.sync(ident)  # and its heartbeat
        self.assertFalse(server.in_page(str(path)))
        server.unwatch(ident)
        server.watch(ident, page=True)
        self.assertTrue(server.in_page(str(path)))
        self.assertTrue(server.in_page(ident))
        server.unwatch(ident, page=True)
        self.assertTrue(server.in_page(ident), 'shown a while after its page let go of it')
        other = server.put(folder / 'other.xbf', {'version': 'one', 'prototypes': [], 'name': 'other'}, {})
        server.page_opening(other)  # a browser opened on it, its page still loading
        self.assertTrue(server.in_page(other))


if __name__ == '__main__':
    unittest.main()
