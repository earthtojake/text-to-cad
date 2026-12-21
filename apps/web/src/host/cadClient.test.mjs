import assert from 'node:assert/strict';
import test from 'node:test';
import { createWebCadClient } from './cadClient.js';

test('the web catalog poll asks nothing while the page is hidden, and reads the catalog again once it is shown', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const page = { visibilityState: 'visible' };
  let reads = 0;
  let revision = 'r1';
  const client = createWebCadClient({ document: page, fetch: async () => {
    reads += 1;
    return { ok: true, status: 200, json: async () => ({ documents: [{ entry: { file: 'part.step', hash: revision }, revision }] }) };
  } });
  t.after(() => client.dispose());
  const settle = () => new Promise((resolve) => setImmediate(resolve));
  const tick = async (ms) => { for (let at = 0; at < ms; at += 2000) { t.mock.timers.tick(2000); await settle(); } };
  t.after(client.subscribe(() => {}));
  await settle();
  await tick(2000);
  assert.equal(reads, 2, 'a seen page reads its catalog every two seconds');
  page.visibilityState = 'hidden';
  revision = 'r2';
  await tick(10_000);
  assert.equal(reads, 2, 'a hidden page asks nothing');
  page.visibilityState = 'visible';
  await tick(2000);
  assert.equal(reads, 3);
  assert.equal(client.getSnapshot().entries[0].hash, 'r2');
});


test('a document page asks the server at its root, whichever document path it is at', async () => {
  const calls = [];
  const client = createWebCadClient({ document: { visibilityState: 'visible' },
    fetch: async url => { calls.push(String(url)); return new Response(JSON.stringify({ entries: [] })); },
  });
  assert.equal(client.origin, '');
  await client.refresh({ file: '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab' });
  assert.deepEqual(calls, ['/api/v1/documents/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab']);
  client.dispose();
});

test('a page under a deployment sub-path asks there with an absolute origin, so its catalog URLs are joined once', async () => {
  const calls = [];
  const origin = 'https://cad.example.com/cad-viewer';
  const page = {
    visibilityState: 'visible',
    baseURI: `${origin}/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab`,
    querySelector: () => ({ getAttribute: () => '/cad-viewer/' }),
  };
  const client = createWebCadClient({ document: page, fetch: async url => {
    calls.push(String(url));
    if (String(url).includes('/api/v1/local/files')) return new Response(new Uint8Array([1, 2, 3]));
    return Response.json({ documents: [{ entry: { id: '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab', file: '/m/a.stl',
      url: '/api/v1/local/files?path=%2Fm%2Fa.stl&v=1' }, revision: '' }] });
  } });
  try {
    assert.equal(client.origin, origin);
    await client.refresh({ file: '/m/a.stl' });
    const entry = client.getSnapshot().entries[0];
    assert.equal(entry.url, `${origin}/api/v1/local/files?path=%2Fm%2Fa.stl&v=1`);
    await client.resources.readBytes(entry.url);
    assert.deepEqual(calls, [
      `${origin}/api/v1/documents?path=%2Fm%2Fa.stl`,
      `${origin}/api/v1/local/files?path=%2Fm%2Fa.stl&v=1`,
    ]);
  } finally { client.dispose(); }
});
