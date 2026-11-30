"""The viewer is a short-lived launcher; one engine owns its one page, which addresses documents by
path (``/<id>``); the most recent launch's folder is the one its relative files are read from."""
from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from cad_server.viewer.engine_app import LINK_EXPIRED_PAGE, TOKEN_NEEDED_PAGE, sign
from tests.python.support import engine_daemon


class LinkLifetimeTest(unittest.TestCase):
    def test_a_link_is_admitted_after_a_day_and_after_years_and_the_token_rotated_ends_it(self):
        from unittest import mock

        from cad_server.viewer import engine_app

        master = 'm' * 43
        link = engine_app.link_of(master)
        now = time.time()
        for later in (86400 + 60, 10 * 365 * 86400, 200 * 365 * 86400):
            with mock.patch.object(engine_app.time, 'time', return_value=now + later):
                self.assertEqual(engine_app.standing(master, 'link', link), 'ok', later)
        # The token rotated: no link it signed is one.
        self.assertIsNone(engine_app.standing('r' * 43, 'link', link))

    def test_a_token_s_link_is_one_text_at_any_time_and_another_token_s_another(self):
        from types import SimpleNamespace
        from unittest import mock

        from cad_server.viewer import engine_app

        master = 'm' * 43
        app = engine_app.EngineApp.__new__(engine_app.EngineApp)  # its link alone: no server, no recorders
        app.token, app.lock = master, threading.RLock()
        made = []
        for at in (time.time(), time.time() + 5, time.time() + 50 * 365 * 86400):
            with mock.patch.object(engine_app.time, 'time', return_value=at):
                made += [app.link(), app.fresh_link()['link']]
        self.assertEqual(len(set(made)), 1, 'one token, one link, whenever it is made')
        self.assertEqual(engine_app.standing(master, 'link', made[0]), 'ok')
        self.assertEqual(app.fresh_link()['expires'], engine_app.LINK_EXPIRES)
        # Not sooner than a link signed the old way, now plus a hundred years.
        self.assertGreater(engine_app.LINK_EXPIRES, time.time() + 100 * 365 * 86400)
        # The view line a build prints carries it too, the same text at each build.
        from cad_server.engine.models import Models

        server = SimpleNamespace(url='http://127.0.0.1:1', http=SimpleNamespace(app=app))
        self.assertEqual(Models.url(server, 'abc'), f'http://127.0.0.1:1/abc?token={made[0]}')
        # Another token, and the token rotated: another text, which the first token refuses.
        other = engine_app.link_of('r' * 43)
        self.assertNotEqual(other, made[0])
        self.assertIsNone(engine_app.standing(master, 'link', other))
        app.retoken('r' * 43)
        self.assertEqual(app.link(), other)
        self.assertIsNone(engine_app.standing('r' * 43, 'link', made[0]))
        # A link signed the old way (then plus a hundred years) is admitted as before.
        old = sign(master, 'link', 100 * 365 * 86400, now=time.time() - 3 * 86400)
        self.assertEqual(engine_app.standing(master, 'link', old), 'ok')


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.dist = self.root / 'dist'
        self.dist.mkdir()
        (self.dist / 'index.html').write_text('<html>viewer</html>', encoding='utf-8')
        (self.dist / 'assets').mkdir()
        (self.dist / 'assets' / 'app.js').write_text('export {}', encoding='utf-8')
        self.env = engine_daemon.watched({**os.environ, 'CAD_ENGINE_DIR': str(self.root / 'engine'),
                   'CAD_STATE_DIR': str(self.root / 'state'), 'CAD_ENGINE_MESH': 'inline'}, self.addCleanup)
        self.addCleanup(self.stop_engine)

    def stop_engine(self):
        pid = engine_daemon.engine_pid(self.env)
        done = subprocess.run([sys.executable, '-m', 'cad_server.engine', 'stop'],
                              env=self.env, capture_output=True, text=True, timeout=90)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(engine_daemon.await_exit(pid), "the stopped engine leaves the test's folder")


    def launch(self, *args, cwd=None, ok=True, reason='failed'):
        done = subprocess.run([sys.executable, '-m', 'cad_server.viewer', '--json', '--dist', str(self.dist), *args],
                              env=self.env, cwd=cwd or self.root, capture_output=True, text=True, timeout=60)
        if not ok:
            # The launch answers in JSON: its failure is its one document on stdout, the contract's, and its
            # class sets the exit status (2 for a FILE that is not there or not one, 1 for a launch that failed).
            found = json.loads(done.stdout)
            self.assertEqual((found['ok'], found['reason']), (False, reason))
            self.assertEqual(done.returncode, 1 if reason == 'failed' else 2, done.stderr)
            return found['error']
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def get(self, launched, route, *, token=True, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', launched['port'], timeout=20)
        try:
            conn.request('GET', route, headers={**({'Authorization': 'Bearer '+launched['token']} if token else {}),
                                               **(headers or {})})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def master(self):
        """The user's token, as its file holds it: never in a printed URL."""
        return (self.root / 'state' / 'engines' / 'token').read_text(encoding='utf-8').strip()

    def session(self, headers):
        """The ``Cookie`` header that sends back the session a response set."""
        self.assertRegex(headers['set-cookie'], r'^cad-[\w-]{12}=\d+\.[\w-]{43}; Path=/; Max-Age=2592000; '
                                                r'HttpOnly; SameSite=Strict$')
        return {'Cookie': headers['set-cookie'].split(';')[0]}

    def test_a_folder_named_opens_as_a_project_on_the_home(self):
        work = self.root / 'work'
        (work / 'STL').mkdir(parents=True)
        (work / 'STL' / 'tag.stl').write_bytes(b'solid t\nendsolid t\n')
        launched = self.launch('work')
        [project] = launched['projects']
        # Its page is the home at the project (`?project=<id>`, which the client reads), not the home itself, and the
        # link signs it as it signs any page.
        page = f"{launched['apiUrl']}/?project={project['id']}&token={launched['token']}"
        self.assertEqual((project['name'], project['made'], launched['url'], project['url'], launched['documents']),
                         ('work', True, page, page, []))
        self.assertNotEqual(launched['url'], launched['home'])
        status, _, body = self.get(launched, page[len(launched['apiUrl']):], token=False)
        self.assertEqual((status, body), (200, b'<html>viewer</html>'))
        # Without --json, the same page is the line printed, after each file's.
        done = subprocess.run([sys.executable, '-m', 'cad_server.viewer', '--no-open', '--dist', str(self.dist),
                               'work', 'work/STL/tag.stl'], env=self.env, cwd=self.root, capture_output=True, text=True,
                              timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        [file_page, project_page] = done.stdout.splitlines()
        self.assertRegex(file_page, r'^http://127\.0\.0\.1:\d+/[0-9a-f-]{36}\?token=')
        self.assertEqual(project_page, page)
        status, _, body = self.get(launched, '/api/v1/projects')
        [listed] = json.loads(body)['projects']
        self.assertEqual((status, listed['id'], listed['name']), (200, project['id'], 'work'))
        folder = json.loads(self.get(launched, f"/api/v1/projects/{project['id']}?path=STL")[2])
        self.assertEqual([row['name'] for row in folder['documents']], ['tag.stl'])
        # Again, from inside it: the same project; a file in it is its page, as any file's is.
        again = self.launch('.', 'tag.stl', cwd=work / 'STL')
        self.assertEqual((again['projects'][0]['id'], again['projects'][0]['made']), (project['id'], False))
        self.assertEqual(again['url'], again['documents'][0]['url'])
        # The home folder is no project, and says what to open instead; nothing named beside it is opened.
        other = self.root / 'other'
        other.mkdir()
        self.assertIn('home folder', self.launch('other', str(Path.home()), ok=False, reason='invalid_argument'))
        self.assertEqual([listed['name'] for listed in json.loads(self.get(launched, '/api/v1/projects')[2])['projects']], ['work'])

    def test_launches_reuse_one_engine_which_keeps_the_latest_launch_s_folder(self):
        b, c = self.root / 'b', self.root / 'c'
        b.mkdir()
        c.mkdir()
        first = self.launch(cwd=b)
        again = self.launch(cwd=b)
        latest = self.launch(cwd=c)
        self.assertEqual({r['pid'] for r in (first, again, latest)}, {first['pid']})
        self.assertEqual({r['port'] for r in (first, again, latest)}, {first['port']})
        self.assertEqual([urlsplit(r['url']).path for r in (first, latest)], ['/', '/'])
        # One page: the most recent launch's folder, c, replacing b, which its relative files are read from.
        status, _, data = self.get(first, '/api/v1/server')
        self.assertEqual(status, 200)
        self.assertEqual(os.path.realpath(json.loads(data)['start']), os.path.realpath(c))
        self.assertEqual(json.loads(data)['pid'], first['pid'])
        # Both launchers have exited; the shared server still serves the page.
        self.assertEqual(self.get(first, '/')[0], 200)
        self.assertIn('already serves', self.launch('--port', str(first['port']+1), ok=False))

    def test_a_file_launched_lands_on_its_id_and_old_links_land_home(self):
        from cad.engine.ids import file_id

        part = self.root / 'part.stl'
        part.write_text('solid x\nendsolid x\n', encoding='utf-8')
        link = self.root / 'link.stl'
        link.symlink_to(part)
        launched = self.launch('part.stl')
        ident = file_id(part)
        self.assertEqual(urlsplit(launched['url']).path, f'/{ident}')
        self.assertEqual([row['id'] for row in launched['documents']], [ident])
        # A symlink to it is the same document: one id, one catalog row.
        self.assertEqual(urlsplit(self.launch('link.stl')['url']).path, f'/{ident}')
        self.assertEqual(self.get(launched, f'/{ident}')[0], 200)
        status, _, data = self.get(launched, f'/api/v1/documents/{ident}')
        self.assertEqual(status, 200)
        envelope = json.loads(data)
        self.assertEqual((envelope['id'], os.path.realpath(envelope['entry']['file'])), (ident, os.path.realpath(part)))
        status, _, data = self.get(launched, '/api/v1/documents?path=' + str(link))
        self.assertEqual([row['id'] for row in json.loads(data)['documents']], [ident])
        # An id nothing holds is missing, and says so; a script is no CAD file to open.
        status, _, data = self.get(launched, '/api/v1/documents/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab')
        self.assertEqual(status, 404)
        self.assertIn('is held', json.loads(data)['error'])
        # A script, a file of no type and one that is not there are the command line's (refused before the engine
        # is asked, as the engine refuses them), an id it does not hold the engine's to say: each by its reason.
        (self.root / 'model.py').write_text('print(1)\n', encoding='utf-8')
        (self.root / 'notes.txt').write_text('x\n', encoding='utf-8')
        self.assertEqual(self.launch('model.py', ok=False, reason='wrong_type'),
                         "model.py is a model's script, not a CAD file: `cad run model.py` builds its models and prints "
                         "each one's page")
        self.assertIn('no CAD file at', self.launch('notes.txt', ok=False, reason='wrong_type'))
        self.assertEqual(self.launch('gone.step', ok=False, reason='not_found'), 'no such file: gone.step')
        self.assertIn('is held', self.launch('6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab', ok=False, reason='not_found'))
        # The engine refuses the same FILEs by the same rule, for a launch that did not check them first.
        from unittest import mock

        from cad_server.viewer.engine_app import EngineApp
        from cad_server.viewer.main import Unopened

        for name, reason in (('model.py', 'wrong_type'), ('gone.step', 'not_found')):
            with self.subTest(name=name), self.assertRaises(Unopened) as refused:
                EngineApp.document(mock.Mock(), name, str(self.root))
            self.assertEqual(refused.exception.reason, reason)

    def test_behind_a_viewer_url_every_page_is_at_it_with_no_credential_and_the_engine_admits_as_before(self):
        # A deployment's proxy serves the viewer at its own address and sends the engine the credential itself: an
        # engine started with it in its environment.
        self.stop_engine()
        self.env['CAD_VIEWER_URL'] = 'https://cad.example.com/cad-viewer/'
        engine_daemon.start(self.env)
        part = self.root / 'part.stl'
        part.write_text('solid x\nendsolid x\n', encoding='utf-8')
        (self.root / 'work').mkdir()
        launched = self.launch('part.stl', 'work')
        [document], [project] = launched['documents'], launched['projects']
        public = 'https://cad.example.com/cad-viewer'
        self.assertEqual((launched['url'], document['url'], project['url'], launched['home']),
                         (f"{public}/{document['id']}", f"{public}/{document['id']}",
                          f"{public}/?project={project['id']}", f'{public}/'))
        self.assertNotIn('token', launched)
        master = self.master()
        printed = json.dumps(launched)
        self.assertNotIn('token=', printed)
        self.assertNotIn(master, printed)
        # Without --json, the lines printed are those pages.
        done = subprocess.run([sys.executable, '-m', 'cad_server.viewer', '--no-open', '--dist', str(self.dist),
                               'part.stl'], env=self.env, cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout), (0, f"{public}/{document['id']}\n"), done.stderr)
        # The engine listens where it did and admits what it did: nothing without a credential, the token as a Bearer
        # header (the proxy's), and the link a page made before is still one.
        engine = {'port': launched['port'], 'token': master}
        self.assertEqual(urlsplit(launched['apiUrl']).hostname, '127.0.0.1')
        self.assertEqual(self.get(engine, f"/{document['id']}", token=False)[0], 403)
        self.assertEqual(self.get(engine, f"/{document['id']}")[0], 200)
        self.assertEqual(self.get(engine, f"/api/v1/documents/{document['id']}")[0], 200)
        from cad_server.viewer.engine_app import link_of

        self.assertEqual(self.get(engine, f"/{document['id']}?token={link_of(master)}", token=False)[0], 200)
        # The development client's --api-only is given the token as before.
        api = subprocess.run([sys.executable, '-m', 'cad_server.viewer', '--json', '--api-only'], env=self.env,
                             cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(api.stdout)['token'], master, api.stderr)

    def test_a_viewer_url_that_is_no_page_address_is_refused_in_words_and_nothing_is_served(self):
        self.stop_engine()
        self.env['CAD_VIEWER_URL'] = 'https://cad.example.com/cad-viewer?tenant=a'
        engine_daemon.start(self.env)
        refused = self.launch(ok=False)
        self.assertIn("CAD_VIEWER_URL='https://cad.example.com/cad-viewer?tenant=a' is not an http(s) address with an "
                      "optional path: it may carry no query (?) or fragment (#)", refused)

    def test_every_route_requires_token_and_keeps_host_and_post_gates(self):
        launch = self.launch()
        for route in ('/', '/assets/app.js', '/app', '/api/v1/server', '/api/v1/documents', '/api/docs', '/mcp'):
            self.assertEqual(self.get(launch, route, token=False)[0], 403, route)
            self.assertEqual(self.get(launch, route, headers={'Host': 'evil.example'})[0], 403, route)
        # A page load without a credential is refused with a static page (no script, no asset), never
        # the raw JSON: it needs a link. A link or a cookie the user's token never signed is none.
        status, headers, body = self.get(launch, '/', token=False, headers={'Sec-Fetch-Dest': 'document'})
        self.assertEqual((status, headers['content-type'], body), (403, 'text/html; charset=utf-8', TOKEN_NEEDED_PAGE))
        page = urlsplit(launch['url']).path
        master, link = self.master(), launch['token']
        self.assertNotIn(master, json.dumps(launch), 'a printed launch carries a link, never the token')
        self.assertEqual(launch['url'], f"{launch['apiUrl']}/?token={link}")
        # A link (or the token itself) opened is served as it is, the link left in the address: the
        # page, a session cookie (which is neither), no redirect, no Referer and nothing cached.
        navigation = {'Sec-Fetch-Dest': 'document'}
        status, headers, body = self.get(launch, f'{page}?token={link}', token=False, headers=navigation)
        self.assertEqual((status, body, 'location' in headers), (200, b'<html>viewer</html>', False))
        self.assertEqual((headers['referrer-policy'], headers['cache-control']), ('no-referrer', 'no-store'))
        cookie = self.session(headers)
        status, headers, _ = self.get(launch, f'{page}?token={master}', token=False)
        self.assertEqual(status, 200)
        for value in (master, link):
            self.assertNotIn(value, headers['set-cookie'] + cookie['Cookie'])
        name = cookie['Cookie'].split('=')[0]
        for stale in ({'Cookie': f'{name}=gone'}, {'Cookie': f'{name}={sign("x" * 43, "session", 60)}'}):
            status, _, body = self.get(launch, '/', token=False, headers={**stale, **navigation})
            self.assertEqual((status, body), (403, TOKEN_NEEDED_PAGE), stale)
            # ... and never outranks the link of the URL a launch just printed.
            self.assertEqual(self.get(launch, f'{page}?token={link}', token=False, headers=stale)[0], 200)
        self.assertEqual(self.get(launch, '/?token=gone', token=False, headers=navigation)[2], TOKEN_NEEDED_PAGE)
        # Arrived from another site (the browser opened on the launcher's redirect file, or the address
        # pasted into another browser): admitted by its URL's link, which stays, and given the cookie;
        # the page's own requests after it are this origin's, which carry the cookie alone.
        status, headers, body = self.get(launch, f'{page}?token={link}', token=False,
                                         headers={**navigation, 'Sec-Fetch-Site': 'cross-site'})
        self.assertEqual((status, body, 'location' in headers), (200, b'<html>viewer</html>', False))
        arrived = self.session(headers)
        self.assertEqual(self.get(launch, '/api/v1/server', token=False,
                                  headers={**arrived, 'Sec-Fetch-Site': 'same-origin'})[0], 200)
        # The link a launch prints lasts until the token is rotated, and the next launch prints the same text.
        self.assertGreater(int(link.split('.')[0]), time.time() + 100 * 365 * 86400)
        again = self.launch()
        self.assertEqual((again['token'], again['url']), (link, launch['url']))
        # One an earlier release printed, good for a day, still reads, and past its day still expires.
        old = sign(master, 'link', 24 * 60 * 60, now=time.time() - 2 * 86400)
        self.assertEqual(self.get(launch, f'/?token={old}', token=False, headers=navigation)[::2], (403, LINK_EXPIRED_PAGE))
        # A link past its day says so, alone; with a session it is served too, the page left to put a
        # fresh one in its address; one followed from another site is asked again from this origin,
        # where the session is sent.
        expired = sign(master, 'link', -60)
        self.assertEqual(self.get(launch, f'/?token={expired}', token=False, headers=navigation)[::2],
                         (403, LINK_EXPIRED_PAGE))
        status, headers, body = self.get(launch, f'/?token={expired}', token=False, headers={**cookie, **navigation})
        self.assertEqual((status, body, 'location' in headers), (200, b'<html>viewer</html>', False))
        for sent, site in ((sent, site) for sent in ({}, cookie) for site in ('cross-site', 'same-site')):
            status, headers, body = self.get(launch, f'/?token={expired}', token=False,
                                             headers={**sent, **navigation, 'Sec-Fetch-Site': site})
            self.assertEqual((status, 'set-cookie' in headers), (200, False), (sent, site))
            self.assertIn(f'url=/?token={expired}'.encode(), body)
        # The link for the page's own address: the cookie's, as every route's, and none without.
        status, _, data = self.get(launch, '/api/v1/local/link', token=False, headers={**cookie, 'Sec-Fetch-Site': 'same-origin'})
        fresh = json.loads(data)
        self.assertEqual((status, set(fresh)), (200, {'link', 'expires'}))
        self.assertEqual(int(fresh['link'].split('.')[0]), fresh['expires'])
        self.assertEqual(fresh['link'], link, 'the one link the launch printed, lasting until the token is rotated')
        self.assertEqual(self.get(launch, f"/?token={fresh['link']}", token=False)[0], 200, 'it opens the page')
        self.assertEqual(self.get(launch, '/api/v1/local/link', token=False)[0], 403)
        for body in (TOKEN_NEEDED_PAGE, LINK_EXPIRED_PAGE):
            self.assertNotIn(b'<script', body)
            self.assertNotIn(b'?token=', body)
        # Each page load the session admits renews it, 30 days from then; a read only once it is a day old.
        status, headers, _ = self.get(launch, '/', token=False, headers={**cookie, **navigation})
        self.assertEqual((status, headers['referrer-policy']), (200, 'no-referrer'))
        self.session(headers)
        self.assertNotIn('set-cookie', self.get(launch, '/api/v1/server', token=False, headers=cookie)[1])
        old = {'Cookie': f'{name}={sign(master, "session", 30 * 86400, now=time.time() - 2 * 86400)}'}
        self.session(self.get(launch, '/api/v1/server', token=False, headers=old)[1])
        # A sibling cookie that another page on this host set (cookies are host-scoped, not
        # port-scoped), even one a strict parser rejects, must not drop the engine's own cookie.
        for header in (f"x=y z; {cookie['Cookie']}", f"{cookie['Cookie']}; a[b]=1"):
            status, _, _ = self.get(launch, '/api/v1/server', token=False, headers={'Cookie': header})
            self.assertEqual(status, 200, header)
        self.assertEqual(self.get(launch, '/api/v1/server?token=%C3%A9', token=False)[0], 403)
        # The cookie reaches every port of this host, so it admits only what the browser says came
        # from this origin or from the person (or from a client that is not a browser); a token or a
        # link in the header or the URL is admitted from anywhere, and another origin with neither not.
        for site, expected in (('same-origin', 200), ('none', 200), ('same-site', 403), ('cross-site', 403)):
            status, _, body = self.get(launch, '/api/v1/server', token=False,
                                       headers={**cookie, 'Sec-Fetch-Site': site})
            self.assertEqual(status, expected, site)
            self.assertEqual(self.get(launch, '/api/v1/server', headers={'Sec-Fetch-Site': site})[0], 200, site)
            self.assertEqual(self.get(launch, '/api/v1/server', token=False, headers={'Sec-Fetch-Site': site})[0], 403)
        self.assertIn(b'cross-origin request refused', self.get(
            launch, '/', token=False, headers={**cookie, 'Sec-Fetch-Site': 'same-site'})[2])
        # Every page may be framed by its own origin alone: the client's, and the link-gone page.
        for route in ('/', urlsplit(launch['url']).path):
            self.assertEqual(self.get(launch, route)[1].get('content-security-policy'), "frame-ancestors 'self'")
        self.assertIn("frame-ancestors 'self'", self.get(launch, '/', token=False,
                      headers={'Sec-Fetch-Dest': 'document'})[1]['content-security-policy'])
        conn = http.client.HTTPConnection('127.0.0.1', launch['port'], timeout=10)
        try:
            conn.request('PATCH', '/api/v1/documents', body=b'{}', headers={'Authorization': 'Bearer '+launch['token']})
            reply = conn.getresponse()
            self.assertEqual(reply.status, 403)
            reply.read()
        finally:
            conn.close()

    @unittest.skipIf(os.name == 'nt', 'Windows never deletes the folder a process runs in')
    def test_a_launch_from_a_folder_deleted_under_it_opens_home_and_reads_no_relative_file(self):
        # A shell left in a folder removed under it: the page's explorer starts at home, and a relative FILE is
        # one that is not there, said in the contract's one document -- never a traceback.
        gone = self.root / 'gone'
        gone.mkdir()
        launcher = [sys.executable, '-m', 'cad_server.viewer', '--json', '--dist', str(self.dist)]

        def launch(*args):
            return subprocess.run(['sh', '-c', 'cd "$0" && rmdir "$0" && exec "$@"', str(gone), *launcher, *args],
                                  env=self.env, capture_output=True, text=True, timeout=60)

        done = launch()
        self.assertEqual(done.returncode, 0, done.stderr)
        launched = json.loads(done.stdout)
        status, _, data = self.get(launched, '/api/v1/server')
        self.assertEqual((status, os.path.realpath(json.loads(data)['start'])),
                         (200, os.path.realpath(os.path.expanduser('~'))))
        gone.mkdir()
        done = launch('part.step')
        self.assertEqual((done.returncode, json.loads(done.stdout)), (2, {
            'ok': False, 'error': 'no such file: part.step (the current folder no longer exists)',
            'reason': 'not_found'}), done.stderr)

    def test_api_only_needs_no_built_client(self):
        done = subprocess.run([sys.executable, '-m', 'cad_server.viewer', '--api-only', '--json'],
                              env=self.env, cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        launch = json.loads(done.stdout)
        self.assertEqual(self.get(launch, '/api/v1/server')[0], 200)


if __name__ == '__main__':
    unittest.main()


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``engine_daemon.isolate``); each test still names its own engine folder.
    from tests.python.support import engine_daemon

    engine_daemon.isolate(unittest.addModuleCleanup)
