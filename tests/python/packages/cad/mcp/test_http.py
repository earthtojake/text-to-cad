"""The viewer's ``/mcp`` route, kept for earlier releases' stdio relays: each request as one of them sends it (``relay``:
the endpoint and the page token its door names at that very request, the session's id and protocol version, the
transport's facts in its initialize, the name of its hold and the capability it held for its views, which no session
uses now), answered by the protocol core ``cad mcp`` answers stdio with. Sessions share the viewer and its router, never a conversation's views."""
from __future__ import annotations

import base64
import http.client
import json
import os
import re
import secrets
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from cad._engine.client import request
from cad._mcp.stdio.transport import initialize_params
from cad._mcp.browser import OPENED
from tests.python.support import viewer_service
# A release's process: a checkout is a development build, never told of a release and sending nothing by default,
# unless it is told the version it runs as (``cad/_update/editable.py``).
RELEASE = __import__("cad").__version__

INIT = {'protocolVersion': '2025-11-25', 'clientInfo': {'name': 'codex-mcp-client'}, 'capabilities': {}}
TEXT = {'protocolVersion': '2025-11-25', 'clientInfo': {'name': 'some-cli'}, 'capabilities': {}}
# What a `codex exec` turn's call carries: the turn shows no app, so a show opens the person's browser.
HEADLESS = {'x-codex-turn-metadata': {'turn_trigger': 'exec'}}
# A ``BROWSER`` that records each page it is given, and who gave it (its parent's pid), and opens nothing.
RECORDER = """import json, os, sys
from urllib.parse import unquote, urlsplit
page = open(unquote(urlsplit(sys.argv[1]).path), encoding='utf-8').read()
with open({record!r}, 'a', encoding='utf-8') as out:
    out.write(json.dumps({{'who': {who!r}, 'pid': os.getppid(), 'page': page}}) + '\\n')
sys.exit({code})
"""


class HttpSessionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='mcp-http-')
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name)
        cls.page = cls.root / 'page'
        cls.page.mkdir()
        for name in ('index.html', 'shell.html'):  # the web viewer's page and the CAD app's shell
            (cls.page / name).write_text('<!doctype html><title>test app</title>', encoding='utf-8')
        # The engine's browser records any page it is given, and opens nothing: it should be given
        # none. It exits 0, as a BROWSER that refused would have webbrowser go on to the platform's
        # own browser (macOS's osascript), which no test may reach.
        cls.opened = cls.root / 'opened.jsonl'
        cls.engine_browser = cls.browser('engine', 0)
        # An engine that is told of releases (``cad._update.newest``), the feed never read: a release's, as the
        # version it runs as is named to it (a checkout is a development build otherwise).
        cls.env = viewer_service.watched({**os.environ, 'CAD_RUNTIME_DIR': str(cls.root / 'engine'),
                   'CAD_STATE_DIR': str(cls.root / 'state'),
                   'CAD_VIEWER_DIST': str(cls.page), 'BROWSER': cls.engine_browser, 'CI': '',
                   'CAD_UPDATE_CHECK': '0', 'CAD_INSTALLATION_VERSION': RELEASE}, cls.addClassCleanup)
        changed = patch.dict(os.environ, cls.env)
        changed.start()
        cls.addClassCleanup(changed.stop)
        cls.addClassCleanup(cls.stop_engine)
        cls.endpoint = request({'op': 'http'})
        cls.model = cls.root / 'part.stl'
        cls.model.write_bytes(b'solid part\nendsolid part\n')

    @classmethod
    def stop_engine(cls):
        """The engine stopped and, on Windows, every process of the class's -- each engine it ran, the
        workers, readers and checks' processes, the shims -- gone before its folder is removed: an engine's lock
        goes before its process does (``client.wait_gone``), and there the engine and the processes that
        inherit its folder stand in the parent of the engine's folder (``client._working_folder``), this
        class's folder, which cannot be removed while one does. One left is killed and fails the class.
        On POSIX the folder goes whatever stands in it, and the engines this process started are its
        unreaped children, which look alive: nothing is awaited there (``viewer_service.await_exit``)."""
        from cad._engine.api import stop

        stop()
        left = viewer_service.survivors(cls.env) if os.name == 'nt' else []
        if left:
            raise AssertionError(f'no engine process of this class survives it: {left}')

    @classmethod
    def browser(cls, who, code):
        """A ``BROWSER`` command that records each page it is given (``RECORDER``) and exits ``code``."""
        script = cls.root / f'{who}-browser'
        script.write_text(f'#!{sys.executable}\n' + RECORDER.format(record=str(cls.opened), who=who, code=code), encoding='utf-8')
        script.chmod(0o755)
        return str(script)

    def relay(self, init=INIT, **told):
        """A session an earlier release's relay opened: its host's initialize sent with what the relay said of itself
        (``told``: ``holder``, ``app``)."""
        relay = Relay(**told)
        self.addCleanup(relay.close)
        relay.initialize(init)
        return relay

    def recorded(self):
        return [json.loads(line) for line in self.opened.read_text(encoding='utf-8').splitlines()] if self.opened.exists() else []

    def test_a_client_with_no_stdio_peer_is_given_the_url_and_nothing_opens(self):
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}

        def post(message, **more):
            status, replied, body = call('POST', '/mcp', json.dumps(message).encode('utf-8'), {**headers, **more})
            self.assertEqual(status, 200, body)
            return {name.lower(): value for name, value in replied.items()}, json.loads(body)['result']

        replied, _ = post({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': INIT})
        session = {'Mcp-Session-Id': replied['mcp-session-id'], 'MCP-Protocol-Version': '2025-11-25'}
        self.addCleanup(call, 'DELETE', '/mcp', headers=session)
        model = self.root / 'unopened.stl'
        model.write_bytes(b'solid part\nendsolid part\n')
        before = len(self.recorded())
        _, shown = post({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                         'params': {'name': 'cad_show', 'arguments': {'source': str(model.resolve())},
                                    '_meta': HEADLESS}}, **session)
        self.assertNotIn('_meta', shown)
        self.assertRegex(shown['content'][0]['text'], '^' + re.escape(str(model.resolve()))
                         + r'\'s page is http://127\.0\.0\.1:\d+/\S+; nothing was opened, as this client opens no '
                         r'browser\.\n')
        self.assertEqual(self.recorded()[before:], [])
        # A relay's word that a page opened is a notification, answered with nothing.
        link = shown['content'][0]['text'].split(' is ', 1)[1].split('; ', 1)[0]
        status, _, _ = call('POST', '/mcp', json.dumps({'jsonrpc': '2.0', 'method': OPENED, 'params': {
            'url': link, 'opened': True}}).encode('utf-8'), {**headers, **session})
        self.assertEqual(status, 202)

    def test_an_app_that_declares_no_views_completes_its_connection_with_no_tools(self):
        relay = self.relay(TEXT)
        self.assertEqual(relay.result('tools/list'), {'tools': []})
        self.assertEqual(relay.result('ping'), {})
        self.assertEqual(relay.send('tools/call', {'name': 'cad_show', 'arguments': {'source': str(self.model)}})['error']['code'],
                         -32602)

    def test_two_sessions_share_engine_and_router_but_not_conversation_views(self):
        first, second = self.relay(), self.relay()
        self.assertNotEqual(first.session, second.session)
        # Over the real transport, a request without the page's capability is refused, never routed.
        refused = first.tool('cad_http', {'method': 'GET', 'url': '/api/settings'})
        self.assertTrue(refused['isError'])
        self.assertEqual(refused['structuredContent'], {'refused': 'capability'})  # why alone, nothing routed
        info = request({'op': 'status'})
        sessions = {item['id'] for item in info['sessions'] if item['kind'] == 'mcp'}
        self.assertTrue({first.session, second.session} <= sessions)
        token = first.tool('cad_tab')['_meta']['dev.texttocad/httpToken']
        first.tool('cad_sync', {'view': 'one', 'surface': 'agent', 'model': str(self.model), 'focused': True, 'app': token})
        self.assertEqual(first.tool('cad_show', {'source': str(self.model)})['structuredContent']['view'], 'one')
        self.assertEqual(second.tool('cad_show', {'source': str(self.model)})['structuredContent'], {'delivered': 0})
        # Every session hands out the user's capability (``capability.py``), and one guessed reaches nothing here.
        self.assertEqual(second.tool('cad_tab')['_meta']['dev.texttocad/httpToken'], token)
        self.assertTrue(second.tool('cad_sync', {'view': 'one', 'surface': 'agent', 'app': 'g' * 43})['isError'])
        reply = first.tool('cad_http', {'method': 'GET', 'url': '/api/server', 'headers': {'x-cad-app': token}})['structuredContent']
        self.assertEqual(reply['status'], 200)
        engine = json.loads(base64.b64decode(reply['body']))
        # And the hand-over an earlier release's card reads across an update, through the same tunnel: the same engine.
        reply = first.tool('cad_http', {'method': 'GET', 'url': '/api/v1/server', 'headers': {'x-cad-app': token}})['structuredContent']
        self.assertEqual((reply['status'], json.loads(base64.b64decode(reply['body']))),
                         (200, {key: engine[key] for key in ('release', 'instance', 'identityToken')}))
        first.close()
        self.assertEqual(second.result('ping'), {})
        self.assertEqual(request({'op': 'status'})['pid'], info['pid'])

    def test_a_view_goes_on_in_every_session_a_relay_opens_whatever_capability_the_relay_names(self):
        # A relay opens a session again where the viewer ended the one before (a restart, its idle hour), naming the
        # capability it held for its host: the views its host still shows carry the user's, which every session takes.
        first = self.relay(app=secrets.token_urlsafe(32))
        token = first.tool('cad_tab')['_meta']['dev.texttocad/httpToken']
        self.assertEqual(call('DELETE', '/mcp', headers={'Mcp-Session-Id': first.session})[0], 200)
        second = self.relay(app=secrets.token_urlsafe(32))
        synced = second.tool('cad_sync', {'view': 'kept', 'surface': 'agent', 'model': str(self.model), 'app': token})
        self.assertFalse(synced.get('isError'), synced)

    def test_a_cards_fresh_link_comes_through_its_tunnel_and_opens_the_engines_page(self):
        # A card's Copy link: the engine's own fresh link, asked through the card's tunnel.
        from urllib.request import urlopen

        relay = self.relay()
        token = relay.tool('cad_tab')['_meta']['dev.texttocad/httpToken']
        reply = relay.tool('cad_http', {'method': 'GET', 'url': '/api/local/link', 'headers': {'x-cad-app': token}})['structuredContent']
        self.assertEqual(reply['status'], 200)
        fresh = json.loads(base64.b64decode(reply['body']))
        self.assertEqual((set(fresh), int(fresh['link'].split('.')[0])), ({'link', 'expires'}, fresh['expires']))
        self.assertGreater(fresh['expires'], time.time() + 3600)
        with urlopen(f"{self.endpoint['url']}/?token={fresh['link']}", timeout=10) as page:
            self.assertEqual(page.status, 200, 'it opens the page')

    def test_http_transport_validation_and_session_lifecycle(self):
        def post(message, **headers):
            return call('POST', '/mcp', json.dumps(message).encode('utf-8'),
                        {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream', **headers})
        self.assertEqual(call('GET', '/mcp')[0], 405)
        self.assertEqual(post({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'})[0], 400)
        self.assertEqual(post({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}, **{'Mcp-Session-Id': 'unknown'})[0], 404)
        self.assertEqual(post({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': INIT}, Origin='https://evil.example')[0], 403)
        self.assertEqual(post([])[0], 400)
        self.assertEqual(post({}, Accept='application/json')[0], 406)
        relay = self.relay()
        headers = {'Mcp-Session-Id': relay.session}
        self.assertEqual(post({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, **headers)[0], 202)
        self.assertEqual(post({'jsonrpc': '2.0', 'id': 2, 'method': 'ping'}, **headers, **{'MCP-Protocol-Version': 'bogus'})[0], 400)
        self.assertEqual(relay.send('does/not/exist')['error']['code'], -32601)
        self.assertEqual(call('DELETE', '/mcp', headers=headers)[0], 200)
        self.assertEqual(post({'jsonrpc': '2.0', 'id': 2, 'method': 'ping'}, **headers)[0], 404)

    def test_a_relays_sessions_end_with_its_hold(self):
        # A relay killed outright says nothing: its sessions end with the hold it took under the name it gave them.
        def mcp():
            return [row for row in request({'op': 'status'})['sessions'] if row.get('kind') == 'mcp']

        before = len(mcp())
        holder = secrets.token_urlsafe(18)
        hold = viewer_service.hold(holder)
        self.relay(holder=holder)
        self.assertEqual(len(mcp()), before + 1)
        hold.close()
        deadline = time.monotonic() + 30
        while len(mcp()) != before:
            self.assertLess(time.monotonic(), deadline, 'the session ended with the hold')
            time.sleep(0.05)


def call(method, path, body=b'', headers=None):
    """One HTTP request as an earlier release's relay sent it: to the endpoint the door names at this very request,
    carrying the page token it names (``Authorization``)."""
    endpoint = request({'op': 'http'}, timeout=20)
    parsed = urlsplit(endpoint['url'])
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=60)
    try:
        connection.request(method, path, body=body, headers={**(headers or {}), 'Authorization': 'Bearer ' + endpoint['token']})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


class Relay:
    """One host connection of an earlier release's relay: its session's requests, as that relay posted them."""

    def __init__(self, **told):
        self.told, self.session, self.protocol, self.ids = told, None, None, iter(range(1, 1 << 20))

    def post(self, message):
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        if self.session is not None:
            headers['Mcp-Session-Id'], headers['MCP-Protocol-Version'] = self.session, self.protocol
        return call('POST', '/mcp', json.dumps(message).encode('utf-8'), headers)

    def initialize(self, params):
        status, replied, body = self.post({'jsonrpc': '2.0', 'id': next(self.ids), 'method': 'initialize',
                                           'params': initialize_params(params, None, **self.told)})
        assert status == 200, body
        self.session = {name.lower(): value for name, value in replied.items()}['mcp-session-id']
        self.protocol = json.loads(body)['result']['protocolVersion']

    def send(self, method, params=None):
        status, _, body = self.post({'jsonrpc': '2.0', 'id': next(self.ids), 'method': method, 'params': params or {}})
        assert status == 200, body
        return json.loads(body)

    def result(self, method, params=None):
        answer = self.send(method, params)
        assert 'error' not in answer, answer
        return answer['result']

    def tool(self, name, arguments=None):
        return self.result('tools/call', {'name': name, 'arguments': arguments or {}})

    def close(self):
        if self.session is not None:
            call('DELETE', '/mcp', headers={'Mcp-Session-Id': self.session})
            self.session = None


if __name__ == '__main__':
    unittest.main()


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``viewer_service.isolate``); each test still names its own engine folder.
    from tests.python.support import viewer_service

    viewer_service.isolate(unittest.addModuleCleanup)
