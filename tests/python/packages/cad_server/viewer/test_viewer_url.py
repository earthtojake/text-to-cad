"""``CAD_VIEWER_URL``: the address a deployment serves the viewer at.

Unset, every page address handed out is the engine's own with its link, as it always was. Set, every
page address handed out is at that address and carries no link, and an address a client of this machine
reads the engine at stays the engine's own.
"""
from __future__ import annotations

import json
import os
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from cad_server.engine import pages
from cad_server.viewer import engine_app

IDENT = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab'
ENGINE = 'http://127.0.0.1:3245'
PUBLIC = 'https://cad.example.com/cad-viewer'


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
            self.assertEqual(pages.page_url(ENGINE, None, f'/{IDENT}'), f'{ENGINE}/{IDENT}')
    def test_set_every_page_is_at_its_address_with_no_link(self):
        for base in ('https://cad.example.com', 'https://example.com/cad-viewer/'):
            public = base.rstrip('/')
            with self.subTest(base=base), at(base):
                self.assertEqual(pages.page_url(ENGINE, self.link, f'/{IDENT}'), f'{public}/{IDENT}')
                self.assertEqual(pages.page_url(ENGINE, self.link), f'{public}/')
                # An address a client of this machine reads the engine at is the engine's own still.
                self.assertEqual(pages.page_url(ENGINE, self.link, f'/{IDENT}', public=False),
                                 f'{ENGINE}/{IDENT}?token={self.link}')


class FreshLinkTest(unittest.TestCase):
    def test_a_page_link_is_issued_at_a_person_s_own_engine_and_not_behind_a_proxy(self):
        app = engine_app.EngineApp.__new__(engine_app.EngineApp)
        app.token = 'm' * 43
        with unset():
            fresh = app.fresh_link()
            self.assertEqual(fresh['link'], app.link())
            self.assertEqual(fresh['expires'], engine_app.LINK_EXPIRES)
        with at(PUBLIC):
            self.assertEqual(app.fresh_link(), {}, 'the proxy admits the person, and the page keeps its bare address')


class BuildLinkTest(unittest.TestCase):
    """A build's ``view:`` line, a handle's ``.url`` and a shape handed over (``Models.url``), and the
    engine's ``serve`` answer, which its own clients read the engine at (``own``)."""

    def setUp(self):
        app = engine_app.EngineApp.__new__(engine_app.EngineApp)  # its link alone: no server, no recorders
        app.token, app.lock = 'm' * 43, threading.RLock()
        self.link = app.link()
        self.server = SimpleNamespace(url=ENGINE, http=SimpleNamespace(app=app))

    def test_a_build_s_page_carries_the_link_unset_and_none_at_the_address_set(self):
        from cad_server.engine.models import Models

        with unset():
            self.assertEqual(Models.url(self.server, IDENT), f'{ENGINE}/{IDENT}?token={self.link}')
        with at(PUBLIC):
            self.assertEqual(Models.url(self.server, IDENT), f'{PUBLIC}/{IDENT}')
            self.assertEqual(Models.url(self.server, IDENT, own=True), f'{ENGINE}/{IDENT}?token={self.link}')
            # A server that serves no page: no link to carry.
            self.assertEqual(Models.url(SimpleNamespace(url=ENGINE, http=SimpleNamespace()), IDENT),
                             f'{PUBLIC}/{IDENT}')


class LaunchTest(unittest.TestCase):
    """The launch's answer: ``cad viewer``, its ``--json``, and the page the CAD app's tools give the
    agent (``cad_show``'s URL and a launch's ``browser``)."""

    def launch(self, **options):
        app = engine_app.EngineApp.__new__(engine_app.EngineApp)
        app.token, app.lock, app._default = 'm' * 43, threading.RLock(), None
        app.server = SimpleNamespace(url=ENGINE, port=3245)
        page = SimpleNamespace(start='', recents=SimpleNamespace(registered=lambda file: None))
        with mock.patch.object(engine_app.EngineApp, 'document',
                               lambda self, name, start, app: {'id': IDENT, 'file': None}), \
                mock.patch.object(engine_app.EngineApp, 'default_app', lambda self, dist: page), \
                mock.patch('cad_server.viewer.main.resolve_dist_dir', lambda given: '/dist'):
            return app, app.launch({'start': '/', 'files': ['part.step'], **options})

    def test_unset_each_page_carries_the_link_and_the_answer_says_it(self):
        with unset():
            app, launched = self.launch()
        link = app.link()
        self.assertEqual(launched['documents'][0]['url'], f'{ENGINE}/{IDENT}?token={link}')
        self.assertEqual(launched['url'], f'{ENGINE}/{IDENT}?token={link}')
        self.assertEqual((launched['apiUrl'], launched['token']), (ENGINE, link))

    def test_set_each_page_is_at_the_address_and_nothing_carries_a_credential(self):
        with at(PUBLIC):
            app, launched = self.launch()
        self.assertEqual(launched['documents'][0]['url'], f'{PUBLIC}/{IDENT}')
        self.assertEqual(launched['url'], f'{PUBLIC}/{IDENT}')
        self.assertNotIn('token', launched)
        self.assertNotIn(app.link(), json.dumps(launched))
        self.assertNotIn(app.token, json.dumps(launched))
        # The engine's own address for the development client's proxy, which is given the token as before.
        with at(PUBLIC):
            app, launched = self.launch(api_only=True)
        self.assertEqual((launched['apiUrl'], launched['token']), (ENGINE, app.token))

    def test_the_home_is_a_page_too(self):
        """A launch that names no file lands on the home, at the address with no link as well."""
        with at(PUBLIC):
            app, launched = self.launch(files=[])
        self.assertEqual(launched['url'], f'{PUBLIC}/')
        self.assertNotIn('token', launched)


class CardOriginTest(unittest.TestCase):
    """A card's way to the engine is its page's origin, and behind ``CAD_VIEWER_URL`` the page carries no
    link, so the card links the page instead of reaching the engine (``apps/mcp``'s ``engineReach`` and
    ``viaEngine``, which read the link out of the page)."""

    def reach(self, *, browser):
        from cad_server.mcp.server import Server

        server = Server.__new__(Server)
        server._viewer_url = lambda model=None: browser
        server._mounting, server.tabs, server._engine_origin = {}, False, ENGINE
        launch = {'model': None, 'surface': 'view', 'view': None}
        server._reach(launch)
        return launch

    def test_a_card_is_given_its_page_s_origin(self):
        self.assertEqual(self.reach(browser=f'{ENGINE}/{IDENT}?token=m')['engine'], ENGINE)

    def test_a_page_at_the_deployment_s_address_carries_no_link_for_a_card_to_reach(self):
        from urllib.parse import parse_qs, urlsplit

        page = self.reach(browser=f'{PUBLIC}/{IDENT}')['browser']
        self.assertEqual(parse_qs(urlsplit(page).query), {}, 'no link to reach the engine with')


if __name__ == '__main__':
    unittest.main()
