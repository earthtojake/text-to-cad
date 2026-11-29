import assert from 'node:assert/strict';
import test from 'node:test';
import { openKernelFile } from './kernelFile.js';
import { ENGINE_ENVIRONMENT, fakeCore, fixtureXbf } from '../lib/xbf/__fixtures__/served.js';
import { loadXbfDocument, xbfDigest } from '../lib/xbf/xbfDocument.js';
import { provideXbfLookEnvironment } from '../lib/xbf/xbfLook.js';

// A kernel file held in the page, with no manifest and no engine: the page's look its host's, as every page's is.
provideXbfLookEnvironment(async () => ENGINE_ENVIRONMENT);

const STRUCTURE = { version: 'v1', prototypes: [], instances: [], parameters: [{ name: 'width', value: 4, kind: 'float' }] };

test("a kernel file in hand is its own catalog of one, read once by the view core, its version its bytes' digest", async () => {
  const bytes = fixtureXbf(STRUCTURE);
  const cores = { lean: fakeCore({ partOf: () => null, id: 'lean' }), step: fakeCore({ partOf: () => null, id: 'step' }) };
  const asked = [];
  const client = await openKernelFile({ name: '/parts/plate.xbf', bytes, viewCore: variant => { asked.push(variant); return cores[variant]; } });
  const digest = await xbfDigest(bytes);
  assert.equal(client.file, '/plate.xbf', 'named by its own name, never a path');
  const entry = await client.resolveEntry('/plate.xbf');
  assert.deepEqual([entry.kind, entry.hash, entry.bytes], ['xbf', digest, bytes.byteLength]);
  assert.deepEqual(client.getSnapshot().entries, [entry]);
  await assert.rejects(client.resolveEntry('/other.xbf'), error => error.code === 'cad-file-missing');
  const served = await client.engineDocument('/plate.xbf');
  assert.deepEqual([served.kind, served.name, served.next, served.core], ['xbf', 'plate', undefined, cores.lean], 'final: no next version');
  const document = await loadXbfDocument(served, { cache: null });
  assert.equal(document.version, digest);
  assert.deepEqual(document.structure.parameters.map(({ writable, reason }) => [writable, reason]), [[false, 'unavailable']], 'read only');
  assert.ok(document.look.environment.image, "drawn in the page's own look");
  // Nothing an engine does: no saving, no previews, no library.
  for (const method of ['setModelParameters', 'previewModelParameters', 'changeRecents', 'recents', 'serverInfo']) assert.equal(client[method], undefined, method);
  // Its exports are the page's own.
  assert.deepEqual([...client.exports.formats], ['step', 'stl', 'threemf', 'glb', 'xbf', 'original']);
  globalThis.URL.createObjectURL ??= () => 'blob:test';
  const job = await client.exports.create({ requestId: 'r', epoch: '', source: { doc: entry.id }, format: 'step' });
  assert.equal(job.state, 'ready');
  assert.deepEqual(asked, ['lean', 'step']);
  document.release();
  client.dispose();
  // The bytes taken are its own: what the caller does with its array after changes nothing.
  bytes.fill(0);
});

test("a STEP is opened from a Blob or a read of its bytes, by the step module; a file of another kind is refused", async () => {
  const step = new TextEncoder().encode('ISO-10303-21;');
  const core = fakeCore({ partOf: () => null });
  for (const given of [{ blob: new Blob([step]) }, { read: async () => step.buffer.slice(0) }]) {
    const client = await openKernelFile({ name: 'pair.STP', ...given, viewCore: () => core });
    const served = await client.engineDocument('/pair.STP');
    assert.deepEqual([served.kind, served.name], ['step', 'pair']);
    assert.deepEqual([...(await served.read()).bytes], [...step]);
    assert.deepEqual([...client.exports.formats], ['step', 'stl', 'threemf', 'glb']);
    client.dispose();
  }
  const named = await openKernelFile({ name: 'export', kind: 'step', bytes: step, viewCore: () => core });
  assert.equal((await named.engineDocument('/export')).kind, 'step', 'a kind its name does not say');
  named.dispose();
  await assert.rejects(openKernelFile({ name: 'plate.stl', bytes: step }), /no kernel document this page reads/);
  await assert.rejects(openKernelFile({ name: 'plate.step' }), /bytes, a Blob or a read/);
  await assert.rejects(openKernelFile({ bytes: step }), /by its name/);
});
