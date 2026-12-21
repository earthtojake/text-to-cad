"""``CAD_VIEWER_URL``'s path: the base the page's own client asks under.

A proxy that serves the viewer under a sub-path forwards ``/cad-viewer/<id>`` to the engine's
``/<id>``, so the page has to name the prefix in every ``/api/v1`` read and every asset it asks for
or the proxy has to rewrite the bundle. The page is told it as its own ``<base href>``.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from cad_server.engine import pages


def unset():
    """The environment without the setting."""
    environ = {name: value for name, value in os.environ.items() if name != 'CAD_VIEWER_URL'}
    return mock.patch.dict(os.environ, environ, clear=True)


class ViewerBaseTest(unittest.TestCase):
    def test_unset_is_the_root(self):
        with unset():
            self.assertEqual(pages.viewer_base(), '/')

    def test_an_origin_with_no_path_is_the_root(self):
        for given in ('https://cad.example.com', 'https://cad.example.com/'):
            with self.subTest(given=given):
                self.assertEqual(pages.viewer_base({'CAD_VIEWER_URL': given}), '/')

    def test_a_path_is_the_base_with_its_trailing_slash(self):
        for given, base in (('https://cad.example.com/cad-viewer', '/cad-viewer/'),
                            ('https://cad.example.com/cad-viewer/', '/cad-viewer/'),
                            ('https://example.com/a/b/cad', '/a/b/cad/'),
                            ('http://10.0.0.5:8080/cad', '/cad/')):
            with self.subTest(given=given):
                self.assertEqual(pages.viewer_base({'CAD_VIEWER_URL': given}), base)

    def test_a_value_that_is_no_address_is_refused_as_viewer_url_refuses_it(self):
        with self.assertRaises(ValueError):
            pages.viewer_base({'CAD_VIEWER_URL': 'cad.example.com'})

    def test_the_base_and_the_page_addresses_agree(self):
        """A page handed out at the deployment's address is served under the base its client asks at."""
        from urllib.parse import urlsplit

        for given in ('https://cad.example.com/cad-viewer', 'https://cad.example.com'):
            with self.subTest(given=given), mock.patch.dict(os.environ, {'CAD_VIEWER_URL': given}):
                page = pages.page_url('http://127.0.0.1:3245', 'link', '/abc')
                # The page's path is the base and the document's id: what the page's own client, told
                # that base, asks under.
                self.assertEqual(urlsplit(page).path, f'{pages.viewer_base()}abc'.replace('//', '/'))


if __name__ == '__main__':
    unittest.main()
