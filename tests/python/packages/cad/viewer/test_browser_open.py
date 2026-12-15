"""A viewer page opens in the browser through an owner-only redirect file in the engine's folder:
the opener (and so any command line) is given the file, never the tokened URL, and the file is
gone soon after."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit
from urllib.request import url2pathname

from cad._viewer import browser_open, main as viewer_main

URL = 'http://127.0.0.1:4321/abc?token=secret-token'
DISPLAY_REFUSAL = browser_open.display_refusal  # the module's own, which the tests below patch out


class BrowserOpenTest(unittest.TestCase):
    def setUp(self):
        self.engine = Path(tempfile.mkdtemp(prefix='eng-')).resolve()
        os.chmod(self.engine, 0o700)
        self.addCleanup(shutil.rmtree, self.engine, True)
        for patch in (mock.patch.dict(os.environ, {'CAD_RUNTIME_DIR': str(self.engine)}),
                      mock.patch.object(browser_open, 'display_refusal', return_value=None)):  # CI has no display
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_opener_gets_an_owner_only_file_that_holds_the_url_and_is_removed_after(self):
        given, started = [], []

        class Popen:  # the remover the open starts, run here once the file is read
            def __init__(self, command, **options):
                started.append((command, options))

            def wait(self):
                return 0

        with mock.patch.object(browser_open.subprocess, 'Popen', Popen):
            path = browser_open.open_page(URL, opener=lambda target: given.append(target) or True)
        self.assertEqual(len(given), 1)
        self.assertNotIn('secret-token', given[0])
        self.assertEqual(Path(url2pathname(urlsplit(given[0]).path)), path)  # /C:/... on Windows
        self.assertEqual(path.parent, self.engine)
        if os.name != 'nt':
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        page = path.read_text(encoding='utf-8')
        self.assertIn('url=http://127.0.0.1:4321/abc?token=secret-token', page)
        self.assertIn('location.replace("http://127.0.0.1:4321/abc?token=secret-token")', page)
        # Its remover: a process of its own, which the end of the one that wrote the page does not end, told how long
        # to wait and the file, never the URL.
        from cad._state import places

        ((command, options),) = started
        self.assertNotIn('secret-token', ' '.join(command))
        self.assertEqual(command[-2:], [str(browser_open.KEEP_SECONDS), str(path)])
        self.assertLessEqual(places.detached(breakaway=True).items(), options.items())
        done = subprocess.run([*command[:-2], '0', str(path)], capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        self.assertFalse(path.exists(), 'the redirect file was removed')

    def test_a_page_goes_on_time_though_the_process_that_wrote_it_ends_at_once(self):
        # As a `cad viewer` ends once the browser is started, and a `codex exec` turn's `cad mcp` once its answer is
        # out, or as one killed ends: at once, with no thread of its own left to remove the page.
        code = ('import os, sys\n'
                'from cad._viewer import browser_open\n'
                'browser_open.KEEP_SECONDS = 0.5\n'
                'browser_open.display_refusal = lambda environ=None: None\n'
                'print(browser_open.open_page(sys.argv[1], opener=lambda target: True), flush=True)\n'
                'os._exit(0)\n')
        done = subprocess.run([sys.executable, '-c', code, URL], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        path = Path(done.stdout.strip())
        self.assertEqual(path.parent, self.engine)
        deadline = time.monotonic() + 20
        while path.exists():
            self.assertLess(time.monotonic(), deadline, 'the page outlived the process that wrote it')
            time.sleep(0.05)

    def test_a_file_an_exited_process_left_is_removed_by_the_next_open(self):
        left = self.engine / 'open-0000000000000000.html'
        left.write_text('old', encoding='utf-8')
        os.utime(left, (time.time() - 60, time.time() - 60))
        browser_open.open_page(URL, opener=lambda _target: True)
        self.assertFalse(left.exists())

    def test_no_browser_is_said_in_words_and_leaves_no_file(self):
        with self.assertRaisesRegex(browser_open.CannotOpen, 'no browser'):
            browser_open.open_page(URL, opener=lambda _target: False)
        self.assertEqual(list(self.engine.glob('open-*.html')), [])

    @unittest.skipIf(os.name == 'nt', "a folder's mode is POSIX's")
    def test_a_folder_others_can_write_is_refused(self):
        os.chmod(self.engine, 0o777)
        with self.assertRaisesRegex(browser_open.CannotOpen, 'can be written by others'):
            browser_open.open_page(URL, opener=lambda _target: self.fail('opened'))

    def test_no_display_is_said_before_anything_is_written(self):
        refusal = mock.patch.object(browser_open, 'display_refusal', return_value='there is no display to open a browser on')
        with refusal, self.assertRaisesRegex(browser_open.CannotOpen, 'no display'):
            browser_open.open_page(URL, opener=lambda _target: self.fail('opened'))
        self.assertEqual(list(self.engine.iterdir()), [])

    @unittest.skipIf(os.name == 'nt', 'Windows always has its desktop')
    def test_a_remote_shell_or_a_session_with_no_display_has_no_browser(self):
        real = DISPLAY_REFUSAL
        self.assertIn('remote session', real({'SSH_CONNECTION': '10.0.0.1 1 10.0.0.2 22'}))
        self.assertIsNone(real({'SSH_CONNECTION': '10.0.0.1 1 10.0.0.2 22', 'DISPLAY': 'localhost:10.0'}))
        self.assertIsNone(real({'WAYLAND_DISPLAY': 'wayland-0'}))
        with mock.patch.object(browser_open.sys, 'platform', 'linux'):
            self.assertIn('no display', real({}))
        with mock.patch.object(browser_open.sys, 'platform', 'darwin'):
            self.assertIsNone(real({}))

    def test_the_launcher_opens_the_file_not_the_url(self):
        given = []
        answer = {'url': URL, 'documents': []}
        # The server it asks for first, then its page: a server's stand-in answers both.
        with mock.patch('cad._engine.client.connect'), mock.patch('cad._engine.client.request', return_value=answer), \
                mock.patch.object(viewer_main, 'resolve_dist_dir', return_value='/dist'), \
                mock.patch.object(viewer_main.webbrowser, 'open', side_effect=lambda target: given.append(target) or True), \
                mock.patch('builtins.print'):
            self.assertEqual(viewer_main.main([]), 0)
        self.assertEqual(len(given), 1)
        self.assertTrue(given[0].startswith('file:'), given[0])
        self.assertNotIn('secret-token', given[0])

    def test_a_folder_opens_and_prints_the_projects_page_not_the_home(self):
        project = 'http://127.0.0.1:4321/?project=abc&token=secret-token'
        answer = {'url': project, 'home': 'http://127.0.0.1:4321/?token=secret-token', 'documents': [],
                  'projects': [{'id': 'abc', 'url': project}]}
        opened, printed = [], []
        with mock.patch('cad._engine.client.connect'), mock.patch('cad._engine.client.request', return_value=answer), \
                mock.patch.object(viewer_main, 'resolve_dist_dir', return_value='/dist'), \
                mock.patch.object(viewer_main, '_files_opened'), \
                mock.patch.object(browser_open, 'open_page', side_effect=lambda url, opener: opened.append(url)), \
                mock.patch('builtins.print', side_effect=lambda *words, **_: printed.append(words[0])):
            self.assertEqual(viewer_main.main(['somewhere']), 0)
        self.assertEqual((opened, printed), ([project], [project]))


if __name__ == '__main__':
    unittest.main()


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``viewer_service.isolate``); each test still names its own engine folder.
    from tests.python.support import viewer_service

    viewer_service.isolate(unittest.addModuleCleanup)
