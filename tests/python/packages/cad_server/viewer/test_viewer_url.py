"""``CAD_VIEWER_URL``: the address a deployment serves the viewer at. Unset, every page address is the engine's own
with its link, as it always was; set, every page address handed out is at it and carries no link, and an address a
client of this machine reads the engine at stays the engine's own."""
from __future__ import annotations

import os
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from cad_server.engine import pages
from cad_server.viewer import engine_app

IDENT = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab'
PROJECT = '0dc50a92-a21f-5895-a245-ebdeb5352f3b'
ENGINE = 'http://127.0.0.1:3245'


def unset():
    """The environment without the setting."""
    environ = {name: value for name, value in os.environ.items() if name != 'CAD_VIEWER_URL'}
    return mock.patch.dict(os.environ, environ, clear=True)


def at(value):
    return mock.patch.dict(os.environ, {'CAD_VIEWER_URL': value})


class ViewerUrlTest(unittest.TestCase):
    def test_an_http_origin_with_an_optional_path_is_taken_without_its_trailing_slash(self):
        for given, taken in (('https://cad.example.com', 'https://cad.example.com'),
                             ('https://cad.example.com/', 'https://cad.example.com'),
                             ('  https://example.com/tools/cad-viewer/  ', 'https://example.com/tools/cad-viewer'),
                             ('http://10.0.0.5:8080/cad', 'http://10.0.0.5:8080/cad'),
                             ('http://[::1]:9000', 'http://[::1]:9000')):
            with self.subTest(given=given):
                self.assertEqual(pages.viewer_url({'CAD_VIEWER_URL': given}), taken)

    def test_unset_or_empty_is_none(self):
        for environ in ({}, {'CAD_VIEWER_URL': ''}, {'CAD_VIEWER_URL': '   '}):
            self.assertIsNone(pages.viewer_url(environ))

    def test_anything_else_is_refused_in_words(self):
        for given, why in (('cad.example.com', 'it must start with http:// or https://'),
                           ('ftp://cad.example.com', 'it must start with http:// or https://'),
                           ('https://', 'it names no host'),
                           ('https:///cad', 'it names no host'),
                           ('https://cad.example.com:port', 'Port could not be cast'),
                           ('https://user:secret@cad.example.com', 'no user name or password'),
                           ('https://cad.example.com/cad?token=x', 'no query (?) or fragment (#)'),
                           ('https://cad.example.com/?', 'no query (?) or fragment (#)'),
                           ('https://cad.example.com/#top', 'no query (?) or fragment (#)'),
                           ('https://cad.example.com/a b', 'no space')):
            with self.subTest(given=given), self.assertRaises(ValueError) as refused:
                pages.viewer_url({'CAD_VIEWER_URL': given})
            self.assertIn(f"CAD_VIEWER_URL={given!r} is not an http(s) address with an optional path: ",
                          str(refused.exception))
            self.assertIn(why, str(refused.exception))


class PageUrlTest(unittest.TestCase):
    link = engine_app.link_of('m' * 43)

    def test_unset_every_page_is_the_engine_s_own_with_its_link_as_before(self):
        with unset():
            # The texts the launch and a build's view line were made of before the setting.
            self.assertEqual(pages.page_url(ENGINE, self.link, f'/{IDENT}'), f'{ENGINE}/{IDENT}?token={self.link}')
            self.assertEqual(pages.page_url(ENGINE, self.link), f'{ENGINE}/?token={self.link}')
            self.assertEqual(pages.page_url(ENGINE, self.link, '/', [('project', PROJECT)]),
                             f'{ENGINE}/?project={PROJECT}&token={self.link}')
            self.assertEqual(pages.page_url(ENGINE, None, f'/{IDENT}'), f'{ENGINE}/{IDENT}')

    def test_set_every_page_is_at_its_address_with_no_link(self):
        for base in ('https://cad.example.com', 'https://example.com/cad-viewer/'):
            public = base.rstrip('/')
            with self.subTest(base=base), at(base):
                self.assertEqual(pages.page_url(ENGINE, self.link, f'/{IDENT}'), f'{public}/{IDENT}')
                self.assertEqual(pages.page_url(ENGINE, self.link), f'{public}/')
                self.assertEqual(pages.page_url(ENGINE, self.link, '/', [('project', PROJECT)]),
                                 f'{public}/?project={PROJECT}')
                # An address a client of this machine reads the engine at is the engine's own still.
                self.assertEqual(pages.page_url(ENGINE, self.link, f'/{IDENT}', public=False),
                                 f'{ENGINE}/{IDENT}?token={self.link}')


class BuildLinkTest(unittest.TestCase):
    """A build's ``view:`` line, a handle's ``.url`` and a shape handed over (``Models.url``), and the engine's
    ``serve`` answer, which its own clients read the engine at (``own``)."""

    def setUp(self):
        app = engine_app.EngineApp.__new__(engine_app.EngineApp)  # its link alone: no server, no recorders
        app.token, app.lock = 'm' * 43, threading.RLock()
        self.link = app.link()
        self.server = SimpleNamespace(url=ENGINE, http=SimpleNamespace(app=app))

    def test_a_build_s_page_carries_the_link_unset_and_none_at_the_address_set(self):
        from cad_server.engine.models import Models

        with unset():
            self.assertEqual(Models.url(self.server, IDENT), f'{ENGINE}/{IDENT}?token={self.link}')
        with at('https://example.com/cad-viewer'):
            self.assertEqual(Models.url(self.server, IDENT), f'https://example.com/cad-viewer/{IDENT}')
            self.assertEqual(Models.url(self.server, IDENT, own=True), f'{ENGINE}/{IDENT}?token={self.link}')
            self.assertEqual(Models.url(SimpleNamespace(url=ENGINE, http=SimpleNamespace()), IDENT),
                             f'https://example.com/cad-viewer/{IDENT}')


class LaunchTest(unittest.TestCase):
    """The launch's answer (``cad viewer``, ``cad viewer --json``, and the page the CAD app's tools give the agent:
    ``cad_show``'s URL and a launch's ``browser``)."""

    def launch(self, **options):
        app = engine_app.EngineApp.__new__(engine_app.EngineApp)
        app.token, app.lock, app._default = 'm' * 43, threading.RLock(), None
        app.server = SimpleNamespace(url=ENGINE, port=3245)
        page = SimpleNamespace(start='')
        documents = [{'id': IDENT}]
        with mock.patch.object(engine_app.EngineApp, 'document', lambda self, name, start: dict(documents[0])), \
                mock.patch.object(engine_app.EngineApp, 'folder', staticmethod(lambda name, start: name == 'work')), \
                mock.patch.object(engine_app.EngineApp, 'named', staticmethod(lambda name, start: f'/{name}')), \
                mock.patch.object(engine_app.EngineApp, 'default_app', lambda self, dist: page), \
                mock.patch.object(engine_app.EngineApp, 'project', staticmethod(lambda app, root: {'id': PROJECT})), \
                mock.patch('cad_server.viewer.projects.project_root', lambda path: path), \
                mock.patch('cad_server.viewer.main.resolve_dist_dir', lambda given: '/dist'):
            return app, app.launch({'start': '/', 'files': ['part.step', 'work'], **options})

    def test_unset_each_page_carries_the_link_and_the_answer_says_it(self):
        with unset():
            app, launched = self.launch()
        link = app.link()
        self.assertEqual(launched['documents'][0]['url'], f'{ENGINE}/{IDENT}?token={link}')
        self.assertEqual(launched['projects'][0]['url'], f'{ENGINE}/?project={PROJECT}&token={link}')
        self.assertEqual((launched['url'], launched['home']), (f'{ENGINE}/{IDENT}?token={link}', f'{ENGINE}/?token={link}'))
        self.assertEqual((launched['apiUrl'], launched['token']), (ENGINE, link))

    def test_set_each_page_is_at_the_address_and_nothing_carries_a_credential(self):
        with at('https://example.com/cad-viewer'):
            app, launched = self.launch()
        public = 'https://example.com/cad-viewer'
        self.assertEqual(launched['documents'][0]['url'], f'{public}/{IDENT}')
        self.assertEqual(launched['projects'][0]['url'], f'{public}/?project={PROJECT}')
        self.assertEqual((launched['url'], launched['home']), (f'{public}/{IDENT}', f'{public}/'))
        self.assertNotIn('token', launched)
        self.assertNotIn(app.link(), repr(launched))
        self.assertNotIn(app.token, repr(launched))
        # The engine's own address for the development client's proxy, which is given the token as before.
        with at('https://example.com/cad-viewer'):
            app, launched = self.launch(api_only=True)
        self.assertEqual((launched['apiUrl'], launched['token']), (ENGINE, app.token))


class GivenBackTest(unittest.TestCase):
    """A page's address given back to a verb names its document (``engine.cli._own_page``)."""

    def test_a_page_at_the_address_is_its_document_and_any_other_link_is_itself(self):
        from cad_server.engine.cli import _own_page

        with at('https://example.com/cad-viewer'):
            self.assertEqual(_own_page(f'https://example.com/cad-viewer/{IDENT}'), IDENT)
            self.assertEqual(_own_page(f'https://example.com/cad-viewer/{IDENT}#face 1'), f'{IDENT}#face 1')
            for other in (f'https://example.com/{IDENT}', f'https://example.com/cad-viewer/x/{IDENT}',
                          f'https://other.example/cad-viewer/{IDENT}', f'https://example.com/cad-viewer/{IDENT}?a=1',
                          'https://example.com/cad-viewer/part', 'part.xbf'):
                with self.subTest(other=other):
                    self.assertEqual(_own_page(other), other)
        with unset():
            self.assertEqual(_own_page(f'https://example.com/cad-viewer/{IDENT}'),
                             f'https://example.com/cad-viewer/{IDENT}')
        with at('nonsense'):
            self.assertEqual(_own_page(f'https://example.com/cad-viewer/{IDENT}'),
                             f'https://example.com/cad-viewer/{IDENT}')


if __name__ == '__main__':
    unittest.main()
