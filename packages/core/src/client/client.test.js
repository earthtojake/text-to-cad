import assert from 'node:assert/strict';
import test from 'node:test';
import { createCadClient, isMissingFileError } from './client.js';

test("a client's documents are the engine's, read with its fetch under its origin, by one view core whose module is beside the page", async () => {
  const asked = [];
  const fetch = async (url) => {
    const address = new URL(url);
    asked.push(address.pathname + address.search);
    if (address.pathname === '/cad-occt/manifest.json') {
      return Response.json({ module: { wasm: 'cad-occt.0123456789abcdef.wasm', sha256: 'ab'.repeat(32) } });
    }
    if (address.pathname.startsWith('/cad-occt/')) return new Response(`module ${address.pathname}`);
    return Response.json({ id: 'abc123', kind: 'step', name: 'a.step', version: 'd1', files: [{ name: 'a.step', size: 2, version: 'f1' }], exports: ['stl'] });
  };
  const client = createCadClient({ origin: 'http://cad.invalid', fetch });
  const document = await client.documents.open('/m/a.step');
  assert.deepEqual([document.id, document.kind, document.name, document.version], ['abc123', 'step', 'a.step', 'd1']);
  assert.deepEqual(asked, ['/api/documents?path=%2Fm%2Fa.step'], 'one read, by its path, under the client\'s origin');
  // Named by the bytes it fetched (never by what the manifest says of them): the module's, by the client's fetch.
  const core = client.viewCore();
  const module = Buffer.from(await crypto.subtle.digest('SHA-256', new TextEncoder().encode('module /cad-occt/cad-occt.0123456789abcdef.wasm'))).toString('hex');
  assert.equal(await core.id(), module, "the core is the page's module, its manifest read with the client's fetch under its origin");
  assert.equal(client.viewCore(), core, 'one core for every document of a client');
  assert.equal(document.watch, undefined, 'a client given no events port hears no change');
  client.dispose();
});


test('construction asks nothing; a document that is not there is a missing file, in the engine\'s words', async () => {
  const asked = [];
  const client = createCadClient({ origin: 'http://cad.invalid', fetch: async (url) => {
    asked.push(String(url));
    return Response.json({ error: 'no document gone is here', hint: 'open it from where it is now', path: '/m/was.step' }, { status: 404 });
  } });
  assert.deepEqual(asked, [], 'construction starts no request');
  const failure = await client.documents.open('/m/was.step').catch(error => error);
  assert.deepEqual([isMissingFileError(failure), failure.path, failure.message], [true, '/m/was.step', 'no document gone is here']);
  assert.equal(isMissingFileError(new Error('offline')), false);
  client.dispose();
});
