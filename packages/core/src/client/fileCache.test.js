// The page's one memory of documents' file bytes: by document, name and version, bounded, the store behind it asked on
// a miss and told of what was read, and every answer lent: the page's own bytes, shared, never copied for a reader.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createFileCache } from './fileCache.js';

const bytes = (length, fill = 1) => new Uint8Array(length).fill(fill);

test('a file is fetched once a version and lent, the same bytes to every reader; a new version replaces the one held', async () => {
  const cache = createFileCache({ maxBytes: 100 });
  let fetched = 0;
  const fetch = fill => async () => { fetched += 1; return bytes(20, fill); };
  const first = await cache.read('d', 'a.xbf', 'v1', fetch(1));
  const again = await cache.read('d', 'a.xbf', 'v1', fetch(1));
  assert.deepEqual([fetched, again === first], [1, true], 'held, and lent: no copy is made for a reader');
  // Five versions of one file under edit hold one entry, not five.
  for (let version = 2; version <= 5; version += 1) assert.equal((await cache.read('d', 'a.xbf', `v${version}`, fetch(version)))[0], version);
  assert.equal(cache.bytes, 20);
  await cache.read('d', 'a.xbf', 'v1', fetch(1));
  assert.equal(fetched, 6, 'the version replaced is no longer held');
  assert.equal((await cache.read('e', 'a.xbf', 'v1', fetch(3)))[0], 3, 'another document\'s file of the same name is its own');
  assert.equal(cache.bytes, 40);
  assert.equal(fetched, 7);
  // A file with no version is read through: nothing can say it is the same again.
  await cache.read('d', 'b.bin', '', fetch(4));
  await cache.read('d', 'b.bin', '', fetch(4));
  assert.equal(fetched, 9);
});

test('it holds at most its budget, the bytes used longest ago let go first, and a file larger than all of it is not kept', async () => {
  const cache = createFileCache({ maxBytes: 25 });
  const read = (name, length) => cache.read('d', name, 'v', async () => bytes(length));
  await read('a', 10);
  await read('b', 10);
  await read('a', 10); // a used now: b is the oldest
  await read('c', 10);
  let fetched = 0;
  const held = name => cache.read('d', name, 'v', async () => { fetched += 1; return bytes(10); });
  for (const name of ['a', 'c']) await held(name);
  assert.deepEqual([fetched, cache.bytes], [0, 20], 'a and c held');
  await held('b');
  assert.equal(fetched, 1, 'b let go');
  await read('huge', 30);
  assert.equal(cache.bytes, 20, 'read through, and nothing let go for it');
  cache.clear();
  assert.equal(cache.bytes, 0);
});

test('a store behind it is asked on a miss and told of each file fetched; one that fails answers nothing and costs nothing', async () => {
  const kept = new Map();
  const store = {
    asked: [],
    async get(id, name, version) { this.asked.push([id, name, version]); return kept.get(`${id}/${name}/${version}`); },
    put(id, name, version, value) { kept.set(`${id}/${name}/${version}`, value); },
  };
  let fetched = 0;
  const first = createFileCache({ store });
  await first.read('d', 'a', 'v', async () => { fetched += 1; return bytes(4, 7); });
  await new Promise(resolve => setTimeout(resolve, 0));
  // Another page (a reopened frame): its memory is empty, the store holds the file.
  const second = createFileCache({ store });
  assert.equal((await second.read('d', 'a', 'v', async () => { fetched += 1; return bytes(4, 0); }))[0], 7);
  assert.equal(fetched, 1, 'the store answered: nothing fetched');
  assert.deepEqual(store.asked, [['d', 'a', 'v'], ['d', 'a', 'v']]);
  const broken = createFileCache({ store: { get: async () => { throw new Error('no storage'); }, put: () => { throw new Error('full'); } } });
  assert.equal((await broken.read('d', 'a', 'v', async () => bytes(2, 5)))[0], 5);
});

test("a read that says not to persist (a preview's) is never told to the store, nor asked of it", async () => {
  const told = [];
  const store = { get: async () => { told.push('get'); return null; }, put: (...args) => { told.push('put'); } };
  const cache = createFileCache({ store });
  await cache.read('p~preview-1', 'a.xbf', 'p', async () => bytes(4), { persist: false });
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(told, []);
  await cache.read('d', 'a.xbf', 'v', async () => bytes(4));
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(told, ['get', 'put']);
});
