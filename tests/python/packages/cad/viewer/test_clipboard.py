"""Snapshot clipboard endpoint: explicit POST, bounded PNG data, native delivery, and a computer with no
clipboard the viewer can reach said in words."""
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock
from cad._viewer.clipboard import NoClipboard, copy_png, MAX_PNG_BYTES
from .test_http_layer import ServerFixture

PNG = b"\x89PNG\r\n\x1a\n" + b"fixture"
GUARD = {'x-cad-viewer': '1', 'Content-Type': 'image/png'}

class ClipboardTests(unittest.TestCase):
    def test_rejects_invalid_or_oversized_images_before_native_write(self):
        with mock.patch('cad._viewer.clipboard.subprocess.run') as run:
            for value in (b'not png', PNG + b'0' * MAX_PNG_BYTES):
                with self.assertRaises(ValueError):
                    copy_png(value)
            run.assert_not_called()

    def test_mac_uses_static_script_and_a_temporary_png(self):
        with mock.patch('cad._viewer.clipboard.sys.platform', 'darwin'), mock.patch('cad._viewer.clipboard.subprocess.run') as run:
            copy_png(PNG)
            args = run.call_args.args[0]
            self.assertEqual(args[0], '/usr/bin/osascript')
            self.assertIn('item 1 of argv', args[2])
            self.assertEqual(Path(args[3]).name, 'snapshot.png')

    def test_route_delivers_png(self):  # the header gate is test_http_layer.PostGuard's
        server = ServerFixture()
        self.addCleanup(server.close)
        with mock.patch('cad._viewer.clipboard.copy_png') as copy:
            self.assertEqual(server.request('POST', '/api/local/clipboard', headers={'x-cad-viewer':'1','Content-Type':'image/png'}, body=PNG)[0], 204)
            copy.assert_called_once_with(PNG)

    def test_a_computer_without_a_clipboard_tool_has_no_clipboard(self):
        # Windows has no tool the viewer runs for a picture, and a Linux may have neither wl-copy nor xclip.
        for platform in ('win32', 'linux'):
            with mock.patch('cad._viewer.clipboard.sys.platform', platform), \
                    mock.patch('cad._viewer.clipboard.executables.find', return_value=None), \
                    mock.patch('cad._viewer.clipboard.subprocess.run') as run:
                with self.assertRaises(NoClipboard, msg=platform):
                    copy_png(PNG)
            run.assert_not_called()

    def test_a_clipboard_tool_that_reaches_no_clipboard_is_no_clipboard(self):
        # xclip with no display to open exits 1; a tool that hangs is stopped at its time; one that cannot be run.
        failures = (subprocess.CalledProcessError(1, ['xclip']), subprocess.TimeoutExpired(['xclip'], 10),
                    PermissionError(13, 'Permission denied'))
        for failure in failures:
            with mock.patch('cad._viewer.clipboard.sys.platform', 'linux'), \
                    mock.patch('cad._viewer.clipboard.executables.find', side_effect=lambda name: f'/usr/bin/{name}' if name == 'xclip' else None), \
                    mock.patch('cad._viewer.clipboard.subprocess.run', side_effect=failure):
                with self.assertRaises(NoClipboard, msg=repr(failure)):
                    copy_png(PNG)

    def test_route_says_in_words_where_there_is_no_clipboard(self):
        # Not a fault of the viewer's: a 501, as Reveal's where there is no file manager, never a 500.
        server = ServerFixture()
        self.addCleanup(server.close)
        with mock.patch('cad._viewer.clipboard.copy_png', side_effect=NoClipboard('no clipboard tool')):
            status, _headers, body = server.request('POST', '/api/local/clipboard', headers=GUARD, body=PNG)
        self.assertEqual(status, 501)
        answer = json.loads(body)
        self.assertEqual(answer['error'], 'This computer has no clipboard the viewer can put a picture on.')
        self.assertEqual(answer['hint'], "copy the picture with the browser's own clipboard")
        status, _headers, _body = server.request('POST', '/api/local/clipboard', headers=GUARD, body=b'not png')
        self.assertEqual(status, 400)
