"""The real writer path exports a viewed revision without executing its source."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cad.engine import build as building
from cad.engine.export import Source, ExportRefused
from cad.engine.export.viewer import fingerprint
from cad.engine.worker import _export


class ViewerExportsTest(unittest.TestCase):
    def test_version_pinning_original_bytes_and_live_model_never_rebuilds(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            script = root / "part.py"
            script.write_text('from cad import xbf\nimport build123d as bd\n@xbf("part.xbf")\ndef part():\n    return bd.Box(2, 3, 4)\n', encoding="utf-8")
            reports = building.build(script, ["part"], cwd=root)
            self.assertTrue(reports[0]["ok"], reports)
            source = Source.read(root / "part.xbf")
            expected = {"version": source.structure["version"]}
            output = root / "export.stl"
            request = {"source": {"path": str(source.path)}, "expected": expected, "destinations": [str(output)]}
            self.assertGreater(_export(request, lambda _: None)["files"][0]["bytes"], 84)
            with self.assertRaisesRegex(ExportRefused, "source changed"):
                _export({**request, "expected": {"version": "old"}}, lambda _: None)
            original = root / "original.xbf"
            _export({**request, "destinations": [str(original)], "original": True}, lambda _: None)
            self.assertEqual(original.read_bytes(), source.path.read_bytes())
            held = building.held(script, "part")
            script.write_text('raise RuntimeError("must not execute")', encoding="utf-8")
            with patch.object(building, "build", side_effect=AssertionError("viewer rebuilt source")):
                _export({**request, "source": {"script": str(script), "function": "part"},
                         "expected": {"digest": fingerprint(held.structure)}}, lambda _: None)
                with self.assertRaisesRegex(ExportRefused, "source changed"):
                    _export({**request, "source": {"script": str(script), "function": "part"},
                             "expected": {"digest": "old"}}, lambda _: None)

    def test_a_planar_document_writes_its_dxf_and_an_xbf_a_copy_of_it(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            script = root / "plate.py"
            script.write_text('from cad import xbf\nimport build123d as bd\n@xbf("plate.xbf")\ndef plate():\n    return bd.Rectangle(4, 3)\n', encoding="utf-8")
            reports = building.build(script, ["plate"], cwd=root)
            self.assertTrue(reports[0]["ok"], reports)
            source = Source.read(root / "plate.xbf")
            request = {"source": {"path": str(source.path)}, "expected": {"version": source.structure["version"]},
                       "destinations": [str(root / "plate.dxf")]}
            self.assertGreater(_export(request, lambda _: None)["files"][0]["bytes"], 0)
            # An xbf of an xbf is a copy of its document (`cad export a.xbf b.xbf`), read back as the same one.
            _export({**request, "destinations": [str(root / "again.xbf")]}, lambda _: None)
            self.assertEqual(Source.read(root / "again.xbf").structure["prototypes"], source.structure["prototypes"])
            from cad.engine import document

            closure = document.Loaded(root / "plate.xbf").closure
            self.assertTrue(closure)
            self.assertEqual(document.Loaded(root / "again.xbf").closure, closure, "its build closure with it")


class ViewerExportHttpTest(unittest.TestCase):
    def setUp(self):
        import os
        self.tmp = tempfile.TemporaryDirectory(prefix="viewer-export-http-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / "models"
        self.root.mkdir()
        environment = patch.dict(os.environ, {"CAD_ENGINE_DIR": str(Path(self.tmp.name) / "engine")})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(self.stop_engine)
        from tests.python.support import engine_daemon

        engine_daemon.start()

    def stop_engine(self):
        from cad.engine.client import request, wait_gone
        from tests.python.support import engine_daemon

        answer = request({"op": "pid"}, start=False)
        request({"op": "stop"}, start=False)
        self.assertTrue(wait_gone(30), "test engine must release its Windows working directories")
        self.assertTrue(engine_daemon.await_exit(answer["pid"] if answer else None),
                        "the stopped engine leaves the test's folder")

    def test_live_model_export_through_authenticated_session_and_worker(self):
        import contextlib
        import json
        import urllib.request
        import urllib.error
        from urllib.parse import urlparse, parse_qs
        from cad.engine import api
        from cad.engine.client import request

        with contextlib.chdir(self.root):
            root = self.root
            # A bare model: its run writes its .xbf beside the script, and the export is the worker's.
            script = root / 'export_http.py'
            script.write_text('import build123d as bd\nfrom cad import xbf\n\n\n@xbf\n'
                              'def export_http():\n    return bd.Box(2, 3, 4)\n', encoding='utf-8')
            built = api.build_script(script, ['export_http'])
            self.assertEqual(list(built.files), [str(root / 'export_http.xbf')])
            url = urlparse(built.models[0]['url'])
            doc = url.path.strip('/')
            session = request({'op': 'viewer', 'start': str(root), 'api_only': True})
            self.assertTrue(session.get('ok'), session)

            def http(path, body=None, *, headers=None):
                supplied = {'Authorization': 'Bearer ' + session['token'], 'x-cad-viewer': '1',
                            'content-type': 'application/json', **(headers or {})}
                query = urllib.request.Request(session['apiUrl'] + path,
                    data=json.dumps(body).encode() if body is not None else None, headers=supplied)
                try:
                    response = urllib.request.urlopen(query, timeout=30)
                except urllib.error.HTTPError as error:
                    response = error
                with response:
                    return response.status, response.headers, response.read()

            # The version the page shows, which it waits on: the engine reads nothing for it, and reads the document
            # when the export runs.
            _, _, data = http('/api/v1/documents/' + doc + '/version?wait=0')
            source = {'doc': doc, 'revision': json.loads(data)['version']}
            # Nothing is inspected first: the session's epoch is one read, behind its credential.
            self.assertEqual(http('/api/v1/exports', headers={'Authorization': ''})[0], 403)
            code, _, data = http('/api/v1/exports')
            self.assertEqual(code, 200, data)
            payload = {'requestId': 'http-export-request-0001', 'epoch': json.loads(data)['epoch'],
                       'source': source, 'format': 'stl'}
            # A job is a POST that needs the credential and the viewer's header too.
            self.assertEqual(http(f'/api/v1/documents/{doc}/exports', payload, headers={'Authorization': ''})[0], 403)
            self.assertEqual(http(f'/api/v1/documents/{doc}/exports', payload, headers={'x-cad-viewer': ''})[0], 403)
            # A job is its document's: one asked under another document's id is refused, and runs nothing.
            code, _, data = http('/api/v1/documents/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab/exports', payload)
            self.assertEqual(code, 400, data)
            self.assertIn('is not document', json.loads(data)['error'])
            # Long-polling the job waits for observable changes, not a sleep.
            code, _, data = http(f'/api/v1/documents/{doc}/exports', payload)
            self.assertEqual(code, 202, data)
            job = json.loads(data)
            _, _, duplicate = http(f'/api/v1/documents/{doc}/exports', payload)
            self.assertEqual(json.loads(duplicate)['id'], job['id'])
            while job['state'] in ('queued', 'running'):
                _, _, data = http(f"/api/v1/exports/{job['id']}?after={job['sequence']}&wait=25")
                job = json.loads(data)
            self.assertEqual(job['state'], 'ready', job)
            code, headers, data = http(f"/api/v1/exports/{job['id']}/file")
            self.assertEqual(code, 200)
            self.assertEqual(len(data), job['bytes'])
            self.assertGreater(len(data), 84)
            self.assertIn('attachment;', headers['content-disposition'])
            # Reading the final bytes can beat the serving thread's completion cleanup.
            # Await its observable transition before checking that the artifact is gone.
            code, _, data = http(f"/api/v1/exports/{job['id']}?after={job['sequence']}&wait=25")
            self.assertEqual(code, 200, data)
            completed = json.loads(data)
            self.assertEqual(completed['state'], 'expired', completed)
            self.assertTrue(completed['fetched'], completed)
            self.assertEqual(http(f"/api/v1/exports/{job['id']}/file")[0], 410)
            def export(request_id):
                payload['requestId'] = request_id
                _, _, data = http(f'/api/v1/documents/{doc}/exports', payload)
                job = json.loads(data)
                while job['state'] in ('queued', 'running'):
                    _, _, data = http(f"/api/v1/exports/{job['id']}?after={job['sequence']}&wait=25")
                    job = json.loads(data)
                return job

            # A document is what its last run made: a run of the unchanged script ran nothing, so its
            # generation stands and an export of the displayed revision is still that document.
            api.build_script(script, ['export_http'])
            self.assertEqual(json.loads(http('/api/v1/documents/' + doc + '/version')[2])['version'], source['revision'])
            job = export('http-export-request-0002')
            self.assertEqual(job['state'], 'ready', job)
            # An edit is a new generation: the revision the page showed is refused.
            script.write_text(script.read_text(encoding='utf-8').replace('Box(2, 3, 4)', 'Box(2, 3, 5)'), encoding='utf-8')
            api.build_script(script, ['export_http'])
            job = export('http-export-request-0003')
            self.assertEqual(job['state'], 'failed', job)
            self.assertIn('source changed', job['error'])
            _, _, data = http('/api/v1/documents/' + doc + '/version')
            self.assertIsNone(json.loads(data)['failed'], 'an export failure is not a model build failure')
            self.assertEqual(sorted(root.iterdir()), [script, root / 'export_http.xbf'],
                             'its declared .xbf and no implicit source or intermediate artifact')

    def test_a_step_rewritten_just_before_its_export_exports_as_it_is_now(self):
        import json
        import os
        import struct
        import time
        import urllib.error
        import urllib.request
        import build123d as bd
        from cad.engine.client import request

        step = self.root / 'plate.step'
        bd.export_step(bd.Box(2, 3, 4), str(step))
        session = request({'op': 'viewer', 'start': str(self.root), 'api_only': True})
        self.assertTrue(session.get('ok'), session)

        def http(path, body=None):
            query = urllib.request.Request(session['apiUrl'] + path,
                data=json.dumps(body).encode() if body is not None else None,
                headers={'Authorization': 'Bearer ' + session['token'], 'x-cad-viewer': '1',
                         'content-type': 'application/json'})
            try:
                response = urllib.request.urlopen(query, timeout=120)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                return response.status, response.read()

        status, data = http('/api/v1/documents', {'path': str(step)})
        self.assertIn(status, (200, 201), data)
        doc = json.loads(data)['id']
        # The engine holds a read of the file as it was (an inspection's), which a rewrite makes stale.
        self.assertTrue(request({'op': 'serve', 'path': str(step)}).get('doc'))
        _, data = http('/api/v1/exports')
        epoch = json.loads(data)['epoch']

        def export(request_id, revision):
            payload = {'requestId': request_id, 'epoch': epoch, 'source': {'doc': doc, 'revision': revision},
                       'format': 'stl'}
            status, data = http(f'/api/v1/documents/{doc}/exports', payload)
            self.assertEqual(status, 202, data)
            job = json.loads(data)
            while job['state'] in ('queued', 'running'):
                job = json.loads(http(f"/api/v1/exports/{job['id']}?after={job['sequence']}&wait=25")[1])
            return job

        before = json.loads(http(f'/api/v1/documents/{doc}/version?wait=0')[1])['version']
        # Rewritten, and exported at once at the version its page now shows (it reads the bytes itself): the file as
        # it is now, never the engine's last read of it, nor a refusal until a reread in the background lands.
        bd.export_step(bd.Box(2, 3, 9), str(step))
        later = time.time_ns() + 2_000_000_000
        os.utime(step, ns=(later, later))
        now = json.loads(http(f'/api/v1/documents/{doc}/version?wait=0')[1])['version']
        self.assertNotEqual(now, before)
        job = export('step-export-request-0001', now)
        self.assertEqual(job['state'], 'ready', job)
        status, stl = http(f"/api/v1/exports/{job['id']}/file")
        self.assertEqual(status, 200)
        # A binary STL: its vertices span the new box's 9 along z.
        count = struct.unpack_from('<I', stl, 80)[0]
        zs = [struct.unpack_from('<3f', stl, 84 + 50 * index + 12 + 12 * corner)[2]
              for index in range(count) for corner in range(3)]
        self.assertAlmostEqual(max(zs) - min(zs), 9.0, places=3)
        # The version the page showed before the rewrite is refused: those bytes are gone.
        job = export('step-export-request-0002', before)
        self.assertEqual(job['state'], 'failed', job)
        self.assertIn('source changed', job['error'])


def setUpModule() -> None:
    # The registry and cache of every engine this module starts are its own, never the developer's
    # (``engine_daemon.isolate``); each test still names its own engine folder.
    from tests.python.support import engine_daemon

    engine_daemon.isolate(unittest.addModuleCleanup)


if __name__ == "__main__":
    unittest.main()
