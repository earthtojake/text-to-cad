import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import { createStudioEnvironmentCache } from './studioEnvironmentCache.js';

function workers(t) {
  const all = [];
  class Worker {
    constructor() { all.push(this); }
    postMessage() {}
    terminate() { this.closed = true; }
    finish() { this.onmessage({ data: { data: new Uint16Array(6 * 16), size: 2, levels: 1 } }); }
  }
  const before = { Worker: globalThis.Worker, OffscreenCanvas: globalThis.OffscreenCanvas };
  Object.assign(globalThis, { Worker, OffscreenCanvas: class {} });
  t.after(() => { for (const [key, value] of Object.entries(before)) value === undefined ? delete globalThis[key] : globalThis[key] = value; });
  return all;
}
// The resource a worker's pixels make (`environmentResourceFromPixels`), its texture released with it.
const studio = {
  environmentResourceIdentity: configuration => configuration.key,
  environmentResourceFromPixels(renderer, identity, pixels) {
    assert.deepEqual([pixels.size, pixels.levels], [2, 1]);
    const texture = new THREE.Texture();
    return { identity, texture, dispose: () => texture.dispose() };
  }
};

test('worker maps are reused, bounded and release GPU textures on eviction/dispose', async t => {
  const all = workers(t), cache = createStudioEnvironmentCache({ maxEntries: 2 });
  async function prepare(key, pinned) {
    const pending = cache.prepare(studio, {}, { key }, 256, new AbortController().signal, pinned);
    all.at(-1).finish(); return pending;
  }
  const a = await prepare('a'); let aDisposed=0; a.texture.addEventListener('dispose', () => aDisposed++);
  assert.equal(await cache.prepare(studio, {}, { key: 'a' }, 256), a);
  assert.equal(all.length, 1);
  const b = await prepare('b'); let bDisposed=0; b.texture.addEventListener('dispose', () => bDisposed++);
  await prepare('c', a);
  assert.equal(aDisposed, 0); assert.equal(bDisposed, 1);
  assert.equal(cache.get('b'), undefined); assert.equal(cache.owns(a), true);
  cache.dispose(); assert.equal(aDisposed, 1); assert.equal(all[0].closed, true);
});

test('superseding an environment terminates only pending work and permits a new request', async t => {
  const all = workers(t), cache = createStudioEnvironmentCache(), abort = new AbortController();
  const pending = cache.prepare(studio, {}, { key: 'a' }, 256, abort.signal);
  abort.abort(); await assert.rejects(pending, { name: 'AbortError' });
  assert.equal(all[0].closed, true);
  const next = cache.prepare(studio, {}, { key: 'b' }, 512);
  all[1].finish(); assert.equal((await next).identity, 'b');
  cache.dispose();
});

// A worker that could not make a WebGL context (a browser that gives a worker none, or one already lost: three's
// renderer throws as it is made) costs the page nothing: it prepares the map itself, as a browser without worker WebGL
// does, and asks no worker again.
test('a worker that cannot prepare a map leaves it to the page, which asks no worker again', async t => {
  const all = workers(t), cache = createStudioEnvironmentCache();
  const made = [];
  const page = { ...studio, createEnvironmentResource(renderer, configuration) {
    made.push(configuration.key);
    return { identity: configuration.key, texture: new THREE.Texture(), dispose() {} };
  } };
  const pending = cache.prepare(page, {}, { key: 'a' }, 256, new AbortController().signal);
  all[0].onmessage({ data: { error: "null is not an object (evaluating 'e.getShaderPrecisionFormat(e.VERTEX_SHADER,e.HIGH_FLOAT).precision')" } });
  assert.equal((await pending).identity, 'a');
  assert.equal((await cache.prepare(page, {}, { key: 'b' }, 256)).identity, 'b');
  assert.deepEqual(made, ['a', 'b']);
  assert.equal(all.length, 1, 'no worker is asked after one failed');
  cache.dispose();
});
