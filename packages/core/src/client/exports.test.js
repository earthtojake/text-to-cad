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
  const exports = createBackendExports({ url: '/api/documents/d/export', kind: 'step', version: 'v1',
    fetch: async (url, options) => { asked.push([url, options.headers['x-cad-viewer']]); return answers.shift(); },
    wait: async (ms) => { waits.push(ms); } });
  assert.deepEqual([...await exports.bytes('stl')], [1, 2, 3]);
  assert.deepEqual(asked, Array(3).fill(['/api/documents/d/export?format=stl&version=v1', '1']));
  assert.deepEqual(waits, [2000, 10000]);
});

test('a backend that never finishes is refused in its words once the page has waited long enough', async () => {
  let asked = 0;
  const exports = createBackendExports({ url: '/x', kind: 'step', version: 'v1', patience: 0,
    fetch: async () => { asked += 1; return answer(503, JSON.stringify({ error: 'still being written' }), { 'retry-after': '2' }); },
    wait: async () => { throw new Error('not waited'); } });
  await assert.rejects(exports.bytes('glb'), (error) => error instanceof ExportRequestError && error.status === 503
    && error.message === 'still being written');
  assert.equal(asked, 1);
});

test('a refusal, and a 503 that names no time to ask again, are the backend\'s own at once', async () => {
  for (const [status, headers] of [[422, {}], [409, { 'retry-after': '2' }], [503, {}]]) {
    let asked = 0;
    const exports = createBackendExports({ url: '/x', kind: 'xbf', version: 'v1',
      fetch: async () => { asked += 1; return answer(status, JSON.stringify({ error: 'no' }), headers); },
      wait: async () => { throw new Error('not waited'); } });
    await assert.rejects(exports.bytes('step'), (error) => error.status === status && error.message === 'no');
    assert.equal(asked, 1);
  }
});

test('a wait is given up with the asking', async () => {
  const stop = new AbortController();
  const exports = createBackendExports({ url: '/x', kind: 'step', version: 'v1',
    fetch: async () => { queueMicrotask(() => stop.abort(new Error('stopped'))); return answer(503, '{}', { 'retry-after': '5' }); } });
  await assert.rejects(exports.bytes('stl', { signal: stop.signal }), /stopped/);
});
