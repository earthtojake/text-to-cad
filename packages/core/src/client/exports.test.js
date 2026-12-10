import assert from 'node:assert/strict';
import test from 'node:test';

import { ExportRequestError, createBackendExports } from './exports.js';

const answer = (status, body, headers = {}) => new Response(body, { status, headers });

test('an export its backend is still writing is asked again when the backend says to', async () => {
  const asked = [];
  const waits = [];
  const answers = [
    answer(503, JSON.stringify({ error: 'arm.step is still being written as stl' }), { 'retry-after': '2' }),
    answer(503, JSON.stringify({ error: 'arm.step is still being written as stl' }), { 'retry-after': '60' }),
    answer(200, new Uint8Array([1, 2, 3]), { 'x-cad-version': 'v1' }),
  ];
  const exports = createBackendExports({ url: '/api/documents/d/export', formats: ['step', 'stl', 'threemf', 'glb', 'xbf'], own: 'step', version: 'v1',
    fetch: async (url, options) => { asked.push([url, options.headers['x-cad-viewer']]); return answers.shift(); },
    wait: async (ms) => { waits.push(ms); } });
  assert.deepEqual([...await exports.bytes('stl')], [1, 2, 3]);
  assert.deepEqual(asked, Array(3).fill(['/api/documents/d/export?format=stl&version=v1', '1']));
  assert.deepEqual(waits, [2000, 10000]);
});

test('a backend that never finishes is refused in its words once the page has waited long enough', async () => {
  let asked = 0;
  const exports = createBackendExports({ url: '/x', formats: ['step', 'stl', 'threemf', 'glb', 'xbf'], own: 'step', version: 'v1', patience: 0,
    fetch: async () => { asked += 1; return answer(503, JSON.stringify({ error: 'still being written' }), { 'retry-after': '2' }); },
    wait: async () => { throw new Error('not waited'); } });
  await assert.rejects(exports.bytes('glb'), (error) => error instanceof ExportRequestError && error.status === 503
    && error.message === 'still being written');
  assert.equal(asked, 1);
});

test('a refusal, and a 503 that names no time to ask again, are the backend\'s own at once', async () => {
  for (const [status, headers] of [[422, {}], [409, { 'retry-after': '2' }], [503, {}]]) {
    let asked = 0;
    const exports = createBackendExports({ url: '/x', formats: ['step', 'stl', 'threemf', 'glb', 'xbf'], own: 'xbf', version: 'v1',
      fetch: async () => { asked += 1; return answer(status, JSON.stringify({ error: 'no' }), headers); },
      wait: async () => { throw new Error('not waited'); } });
    await assert.rejects(exports.bytes('step'), (error) => error.status === status && error.message === 'no');
    assert.equal(asked, 1);
  }
});

test('a wait is given up with the asking', async () => {
  const stop = new AbortController();
  const exports = createBackendExports({ url: '/x', formats: ['step', 'stl', 'threemf', 'glb', 'xbf'], own: 'step', version: 'v1',
    fetch: async () => { queueMicrotask(() => stop.abort(new Error('stopped'))); return answer(503, '{}', { 'retry-after': '5' }); } });
  await assert.rejects(exports.bytes('stl', { signal: stop.signal }), /stopped/);
});

test('it writes the formats its document\'s read says, and the one that is its own file also as the file itself', async () => {
  const asked = [];
  const fetch = async (url) => { asked.push(url); return answer(200, new Uint8Array([1]), { 'x-cad-version': 'v1' }); };
  const blobs = [];
  const { createObjectURL, revokeObjectURL } = URL;
  URL.createObjectURL = (blob) => { blobs.push(blob.type); return `blob:${blobs.length}`; };
  URL.revokeObjectURL = () => {};
  try {
    const kernel = createBackendExports({ url: '/x', formats: ['step', 'stl', 'threemf', 'glb', 'xbf'], own: 'xbf', version: 'v1', fetch });
    assert.deepEqual([[...kernel.formats], kernel.own], [['step', 'stl', 'threemf', 'glb', 'xbf', 'original'], 'xbf']);
    // Each file named and typed as the type it is written as (the registry's): the own file as what it is.
    const names = [];
    for (const format of ['original', 'threemf', 'step']) names.push((await kernel.create({ requestId: format, format })).filename);
    assert.deepEqual(names, ['export.xbf', 'export.3mf', 'export.step']);
    assert.deepEqual(blobs, ['application/octet-stream', 'model/3mf', 'application/step']);
    assert.deepEqual(asked, ['/x?format=xbf&version=v1', '/x?format=threemf&version=v1', '/x?format=step&version=v1']);
    kernel.dispose();
    // A document none of whose formats is its own file has no `original`; a format its read does not say is refused.
    const mesh = createBackendExports({ url: '/x', formats: ['stl', 'threemf'], version: 'v1', fetch });
    assert.deepEqual([[...mesh.formats], mesh.own], [['stl', 'threemf'], '']);
    for (const format of ['original', 'glb']) {
      await assert.rejects(mesh.bytes(format), error => error.status === 400 && error.message === `This document is not written as ${format}.`);
    }
    assert.equal(asked.length, 3);
  } finally {
    Object.assign(URL, { createObjectURL, revokeObjectURL });
  }
});
