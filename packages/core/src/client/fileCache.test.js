// The page's one memory of documents' file bytes: by document, name and version, bounded, the store behind it asked on
// a miss and told of what was read, and every answer a copy of the page's own.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createFileCache } from './fileCache.js';

const bytes = (length, fill = 1) => new Uint8Array(length).fill(fill);

test('a file is fetched once a version; another version is another file; each answer is a copy of its own', async () => {
  const cache = createFileCache({ maxBytes: 100 });
  let fetched = 0;
  const fetch = fill => async () => { fetched += 1; return bytes(10, fill); };
  const first = await cache.read('d', 'a.xbf', 'v1', fetch(1));
  first[0] = 99;
  const again = await cache.read('d', 'a.xbf', 'v1', fetch(1));
  assert.deepEqual([fetched, again[0]], [1, 1], 'held, and untouched by what a reader did to its copy');
  assert.equal((await cache.read('d', 'a.xbf', 'v2', fetch(2)))[0], 2);
  assert.equal((await cache.read('e', 'a.xbf', 'v1', fetch(3)))[0], 3, 'another document\'s file of the same name is its own');
  assert.equal(fetched, 3);
  // A file with no version is read through: nothing can say it is the same again.
  await cache.read('d', 'b.bin', '', fetch(4));
  await cache.read('d', 'b.bin', '', fetch(4));
  assert.equal(fetched, 5);
});

test('it holds at most its budget, the bytes used longest ago let go first, and a file larger than all of it is not kept', async () => {
  const cache = createFileCache({ maxBytes: 25 });
  const read = (name, length) => cache.read('d', name, 'v', async () => bytes(length));
  await read('a', 10);
  await read('b', 10);
  await read('a', 10); // a used now: b is the oldest
  await read('c', 10);
  assert.deepEqual([cache.has('d', 'a', 'v'), cache.has('d', 'b', 'v'), cache.has('d', 'c', 'v'), cache.bytes], [true, false, true, 20]);
  await read('huge', 30);
  assert.deepEqual([cache.has('d', 'huge', 'v'), cache.bytes], [false, 20], 'read through, and nothing let go for it');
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
