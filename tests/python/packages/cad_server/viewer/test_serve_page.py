"""The page is told the base its deployment serves it under (``pages.viewer_base``).

A proxy under a sub-path forwards ``/cad-viewer/<id>`` to the engine's ``/<id>``; the page's own
client has to ask for ``/cad-viewer/api/v1``, which it reads from the page's ``<base href>``. Unset,
the page is served as built.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cad_server.viewer import http_app

PAGE = (b'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        b'<title>text-to-cad</title></head><body><div id="root"></div></body></html>')


class Response:
    """What the app writes: the bytes and the content type it sent."""

    def __init__(self):
        self.sent = []

    def send_bytes(self, status, data, content_type="", extra_headers=(), etag=None):
        self.sent.append((status, data, content_type))

    def send_plain(self, status, text):
        self.sent.append((status, text.encode("utf-8"), "text/plain; charset=utf-8"))

    def stream_file(self, file_path, stat_result, content_type="", extra_headers=()):
        self.sent.append(("stream", file_path, content_type))


class ServePageTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.index = Path(self.folder.name) / "index.html"
        self.index.write_bytes(PAGE)
        self.app = http_app.CadApp.__new__(http_app.CadApp)
        self.app.dist_dir = self.folder.name

    def served(self, **environ):
        environment = {name: value for name, value in os.environ.items() if name != "CAD_VIEWER_URL"}
        with mock.patch.dict(os.environ, {**environment, **environ}, clear=True):
            response = Response()
            self.assertTrue(self.app._serve_page(response, str(self.index)))
        self.assertEqual(len(response.sent), 1)
        return response.sent[0]

    def test_unset_the_page_is_served_as_built(self):
        status, body, content_type = self.served()
        self.assertEqual((status, body, content_type), (200, PAGE, "text/html; charset=utf-8"))
        self.assertNotIn(b"<base", body)

    def test_an_origin_with_no_path_is_served_as_built(self):
        _, body, _ = self.served(CAD_VIEWER_URL="https://cad.example.com")
        self.assertNotIn(b"<base", body)

    def test_a_sub_path_is_the_page_s_base(self):
        _, body, _ = self.served(CAD_VIEWER_URL="https://cad.example.com/cad-viewer")
        self.assertIn(b'<head><base href="/cad-viewer/">', body)
        # The page's own bytes after the base are as built.
        self.assertTrue(body.endswith(PAGE.split(b"<head>", 1)[1]))

    def test_a_base_never_closes_the_attribute_it_is_written_in(self):
        # A quote in the value is percent-encoded by the URL it came from, and anything else that
        # reaches the attribute is escaped: neither can end the ``href`` and start markup.
        for given in ("https://cad.example.com/a%22b", "https://cad.example.com/a'b"):
            with self.subTest(given=given):
                _, body, _ = self.served(CAD_VIEWER_URL=given)
                self.assertIn(b"<base href=", body)
                href = body.split(b'<base href="', 1)[1].split(b'">', 1)[0]
                self.assertNotIn(b'"', href)
                self.assertNotIn(b"<", href)

    def test_a_page_that_is_not_there_is_not_served(self):
        self.assertFalse(self.app._serve_page(Response(), str(Path(self.folder.name) / "gone.html")))

    def test_the_home_and_every_html_page_are_served_with_the_base(self):
        for path in ("/", "/index.html", "/6f1c2a4e-1b2c-5d3e-8f4a-000000000001"):
            with self.subTest(path=path), mock.patch.dict(
                os.environ, {"CAD_VIEWER_URL": "https://cad.example.com/cad-viewer"}, clear=False
            ):
                response = Response()
                self.app._serve_dist(SimpleNamespace(path=path), response)
            self.assertEqual(len(response.sent), 1)
            status, body, content_type = response.sent[0]
            self.assertEqual((status, content_type), (200, "text/html; charset=utf-8"))
            self.assertIn(b'<head><base href="/cad-viewer/">', body)


if __name__ == "__main__":
    unittest.main()
