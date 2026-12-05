"""Native file reveal is explicit, takes a file by its absolute path, and uses platform argument arrays."""
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock
from cad._viewer.reveal import CannotReveal, available, reveal_path
from .test_http_layer import ServerFixture


class RevealTests(unittest.TestCase):
    def setUp(self):
        self.server = ServerFixture()
        self.addCleanup(self.server.close)
        self.target = Path(self.server.root, 'part with spaces.step')
        self.target.write_text('fixture', encoding='utf-8')

    def test_native_commands(self):
        target = str(self.target)
        found = {'dbus-send': None, 'xdg-open': '/usr/bin/xdg-open'}
        with mock.patch('cad._viewer.reveal.subprocess.run') as run, \
                mock.patch('cad._viewer.reveal.executables.find', side_effect=lambda name: found[name]):
            with mock.patch('cad._viewer.reveal.sys.platform', 'darwin'):
                reveal_path(target)
                self.assertEqual(run.call_args.args[0], ['/usr/bin/open', '-R', str(self.target.resolve())])
            with mock.patch('cad._viewer.reveal.sys.platform', 'linux'):
                reveal_path(target)
                self.assertEqual(run.call_args.args[0], ['/usr/bin/xdg-open', str(self.target.parent.resolve())])
                found['dbus-send'] = '/usr/bin/dbus-send'
                reveal_path(target)
                self.assertEqual(run.call_args.args[0][0], '/usr/bin/dbus-send')
                self.assertIn('array:string:' + self.target.resolve().as_uri(), run.call_args.args[0])
                run.side_effect = [subprocess.CalledProcessError(1, 'dbus-send'), None]
                reveal_path(target)
                self.assertEqual(run.call_args.args[0][0], '/usr/bin/xdg-open')
                # A helper is run by the absolute path PATH's absolute folders give it, or not at all.
                # With neither, nothing can show it: said as that, never as the file being gone.
                run.side_effect, found['dbus-send'], found['xdg-open'] = None, None, None
                with self.assertRaisesRegex(CannotReveal, 'xdg-open') as raised:
                    reveal_path(target)
                self.assertNotIsInstance(raised.exception, FileNotFoundError)
        with mock.patch('cad._viewer.reveal.sys.platform', 'win32'), mock.patch('cad._viewer.reveal.subprocess.Popen') as spawn, \
                mock.patch.dict('os.environ', {'SystemRoot': 'C:\\Windows'}):
            reveal_path(target)
            self.assertEqual(spawn.call_args.args[0], [str(Path('C:\\Windows') / 'explorer.exe'), '/select,' + str(self.target.resolve())])

    def test_a_file_manager_is_offered_only_where_one_can_be_opened(self):
        found = {'dbus-send': None, 'xdg-open': None}
        # The session bus's names, as `dbus-send --print-reply` says them: those running, and those it starts on demand.
        names = {'ListNames': ['org.freedesktop.DBus', ':1.7'], 'ListActivatableNames': ['org.freedesktop.DBus']}

        def bus(command, **_kwargs):
            said = ''.join(f'      string "{name}"\n' for name in names[command[-1].rsplit('.', 1)[1]])
            return subprocess.CompletedProcess(command, 0, f'method return\n   array [\n{said}   ]\n', '')

        with mock.patch('cad._viewer.reveal.executables.find', side_effect=lambda name: found[name]), \
                mock.patch('cad._viewer.reveal.subprocess.run', side_effect=bus) as asked, \
                mock.patch.dict('os.environ', {'DBUS_SESSION_BUS_ADDRESS': '', 'XDG_RUNTIME_DIR': '', 'DISPLAY': '', 'WAYLAND_DISPLAY': ''}):
            for platform in ('darwin', 'win32'):
                with mock.patch('cad._viewer.reveal.sys.platform', platform):
                    self.assertTrue(available())
            with mock.patch('cad._viewer.reveal.sys.platform', 'linux'):
                self.assertFalse(available())
                # dbus-send with no session's bus to ask is none.
                found['dbus-send'] = '/usr/bin/dbus-send'
                self.assertFalse(available())
                with mock.patch.dict('os.environ', {'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/run/user/1/bus'}):
                    # A bus with no file manager on it, running or to start, is none; nor is one that does not answer.
                    self.assertFalse(available())
                    self.assertEqual(asked.call_args.args[0][:2], ['/usr/bin/dbus-send', '--session'])
                    names['ListActivatableNames'].append('org.freedesktop.FileManager1')
                    self.assertTrue(available())
                    names['ListActivatableNames'].pop()
                    names['ListNames'].append('org.freedesktop.FileManager1')
                    self.assertTrue(available())
                    asked.side_effect = subprocess.CalledProcessError(1, 'dbus-send')
                    self.assertFalse(available())
                    asked.side_effect = subprocess.TimeoutExpired('dbus-send', 2)
                    self.assertFalse(available())
                # xdg-open opens a file manager on a display, and only there.
                found['dbus-send'], found['xdg-open'] = None, '/usr/bin/xdg-open'
                self.assertFalse(available())
                for display in ('DISPLAY', 'WAYLAND_DISPLAY'):
                    with mock.patch.dict('os.environ', {display: ':0'}):
                        self.assertTrue(available())

    def test_a_name_explorer_would_split_at_its_comma_opens_its_folder_through_the_shell(self):
        named = Path(self.server.root, 'part.step,other.step')
        named.write_text('fixture', encoding='utf-8')
        with mock.patch('cad._viewer.reveal.sys.platform', 'win32'), mock.patch('cad._viewer.reveal.subprocess.Popen') as spawn, \
                mock.patch('cad._viewer.reveal.os.startfile', create=True) as shell:
            reveal_path(str(named))
        spawn.assert_not_called()
        shell.assert_called_once_with(str(named.resolve().parent))

    def test_rejects_relative_missing_and_invalid_paths(self):
        with mock.patch('cad._viewer.reveal.subprocess.run') as run:
            for path in (self.target.name, None, 1):
                with self.assertRaises(ValueError):
                    reveal_path(path)
            with self.assertRaises(FileNotFoundError):
                reveal_path(str(self.target.with_name('missing.step')))
            run.assert_not_called()

    def test_route_takes_a_valid_payload(self):  # the header gate is test_http_layer.PostGuard's
        headers = {'x-cad-viewer': '1', 'Content-Type': 'application/json'}
        body = json.dumps({'path': str(self.target)}).encode()
        with mock.patch('cad._viewer.reveal.reveal_path') as reveal:
            self.assertEqual(self.server.request('POST', '/api/local/reveal', headers=headers, body=body)[0], 204)
            reveal.assert_called_once_with(str(self.target))
            reveal.reset_mock()
            self.assertEqual(self.server.request('POST', '/api/local/reveal', headers=headers, body=b'{}')[0], 400)
            self.assertEqual(self.server.request('POST', '/api/local/reveal', headers=headers, body=b'x' * 8193)[0], 413)
            reveal.assert_not_called()
        # A file that is there, on a computer with no file manager to open, or one whose helper fails or hangs: said as
        # that, never as the file gone, nor as a bug of the viewer's.
        for failure in (CannotReveal('xdg-open is not installed'), subprocess.CalledProcessError(3, 'xdg-open'),
                        subprocess.TimeoutExpired('open', 10)):
            with self.subTest(failure=failure), mock.patch('cad._viewer.reveal.reveal_path', side_effect=failure):
                status, _, answer = self.server.request('POST', '/api/local/reveal', headers=headers, body=body)
                self.assertEqual((status, json.loads(answer)['error']), (501, 'No file manager can be opened on this computer.'))
        gone = json.dumps({'path': str(self.target.with_name('gone.step'))}).encode()
        self.assertEqual(self.server.request('POST', '/api/local/reveal', headers=headers, body=gone)[0], 404)
        relative = json.dumps({'path': self.target.name}).encode()
        self.assertEqual(self.server.request('POST', '/api/local/reveal', headers=headers, body=relative)[0], 400)
