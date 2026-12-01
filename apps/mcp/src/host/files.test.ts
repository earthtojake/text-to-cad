import { describe, expect, it } from 'vitest';
import { encodeBase64 } from '@cad/core/client';
import { createXbfCache } from '@cad/core/lib/xbf/xbfCache.js';
import { createDocumentFiles, FileMoved, type FileStore } from './files';
import { createLaunchedReads, LAUNCHED_KEPT } from './launched';
import { createServer, type DocumentRead, type Launch } from './server';
import { createTunnelFetch, TUNNEL_REPLY_MAX_BYTES } from './tunnel';

/**
 * The engine's file route as the CAD app reaches it through `cad_http` (`GET /api/documents/<id>/file?name=`): each
 * file's bytes at its version now, a range at a time, its etag the version quoted. `asked` is every call's path and range.
 */
function engine(files: Record<string, { bytes: Uint8Array; version: string }>) {
  const asked: { path: string; range: string; continues: string | null }[] = [];
  const server = createServer({
    callTool: async (_name, args: any) => {
      const url = new URL(args.url);
      asked.push({ path: `${url.pathname}?${url.searchParams}`, range: args.headers.range, continues: args.headers['if-range'] ?? null });
      const file = files[`${decodeURIComponent(url.pathname.split('/')[3])}/${url.searchParams.get('name')}`];
      if (!file) {
        return { structuredContent: { status: 404, headers: { 'content-type': 'application/json' },
          body: encodeBase64(new TextEncoder().encode('{"error":"no such file"}')) } };
      }
      const { bytes, version } = file;
      const [, first, last] = (/^bytes=(\d+)-(\d+)$/.exec(args.headers.range) || []).map(Number);
      const end = Math.min(bytes.length - 1, last);
      const whole = first === 0 && end === bytes.length - 1;
      return { structuredContent: whole
        ? { status: 200, body: encodeBase64(bytes), headers: { 'content-length': String(bytes.length), etag: `"${version}"`, 'x-cad-version': version } }
        : { status: 206, body: encodeBase64(bytes.slice(first, end + 1)), headers: { 'content-range': `bytes ${first}-${end}/${bytes.length}`,
          'content-length': String(end - first + 1), etag: `"${version}"`, 'x-cad-version': version } } };
    },
  }, 'app-capability');
  return { fetch: createTunnelFetch(server), asked };
}

const bytesOf = (text: string) => new TextEncoder().encode(text);
const textOf = (bytes: Uint8Array) => new TextDecoder().decode(bytes);
/** A store in memory alone, as the frame's is with IndexedDB (the view core's cache, `budget` bytes, oldest-used out first). */
const memoryStore = (budget = 1 << 20): FileStore => createXbfCache({ core: `files-${Math.random()}`, indexedDB: null, memoryBytes: budget });

describe("a document's files, kept in the frame by version", () => {
  it('reads a file through the call once at a version, and never sends it again while that version stands', async () => {
    const files = { 'd1/a.stl': { bytes: bytesOf('solid a'), version: '1-7-100-100' } };
    const { fetch, asked } = engine(files);
    const reader = createDocumentFiles({ fetch, store: memoryStore() });
    expect(textOf(await reader.read('d1', 'a.stl', '1-7-100-100'))).toBe('solid a');
    expect(asked.map(call => call.path)).toEqual(['/api/documents/d1/file?name=a.stl']);
    expect(textOf(await reader.read('d1', 'a.stl', '1-7-100-100'))).toBe('solid a');
    expect(asked).toHaveLength(1);
    // Rewritten, the file is another version: read anew, and kept beside the one before.
    files['d1/a.stl'] = { bytes: bytesOf('solid b!'), version: '1-8-200-200' };
    expect(textOf(await reader.read('d1', 'a.stl', '1-8-200-200'))).toBe('solid b!');
    expect(asked).toHaveLength(2);
    // Reads of one version at once share one fetch.
    files['d1/b.stl'] = { bytes: bytesOf('solid c'), version: 'v' };
    await Promise.all([reader.read('d1', 'b.stl', 'v'), reader.read('d1', 'b.stl', 'v')]);
    expect(asked).toHaveLength(3);
  });

  it('fails a file no longer at the version asked for, and keeps nothing of it; a file the engine refuses says why', async () => {
    const files = { 'd1/a.stl': { bytes: bytesOf('solid now'), version: 'now' } };
    const { fetch, asked } = engine(files);
    const reader = createDocumentFiles({ fetch, store: memoryStore() });
    await expect(reader.read('d1', 'a.stl', 'before')).rejects.toBeInstanceOf(FileMoved);
    await expect(reader.read('d1', 'a.stl', 'before')).rejects.toMatchObject({ code: 'cad-file-moved' });
    expect(asked).toHaveLength(2);
    await expect(reader.read('d1', 'gone.stl', 'v')).rejects.toThrow('no such file');
  });

  it('reads a long file a range at a time, each part checked to be of the version asked for', async () => {
    const big = new Uint8Array(TUNNEL_REPLY_MAX_BYTES + 5).map((_, index) => index & 255);
    const files = { 'd1/big.step': { bytes: big, version: 'v1' } };
    const { fetch, asked } = engine(files);
    const read = await createDocumentFiles({ fetch, store: memoryStore(64 << 20) }).read('d1', 'big.step', 'v1');
    expect(read.length).toBe(big.length);
    expect(asked.map(call => [call.range, call.continues])).toEqual([[`bytes=0-${TUNNEL_REPLY_MAX_BYTES - 1}`, null],
      [`bytes=${TUNNEL_REPLY_MAX_BYTES}-${big.length - 1}`, '"v1"']]);
  }, 30_000);

  it('lets the files used longest ago go first past its bound, and reads one again that went', async () => {
    const files = Object.fromEntries(['a', 'b', 'c'].map(name => [`d1/${name}`, { bytes: new Uint8Array(40).fill(name.charCodeAt(0)), version: 'v' }]));
    const { fetch, asked } = engine(files);
    const reader = createDocumentFiles({ fetch, store: memoryStore(100) });
    await reader.read('d1', 'a', 'v');
    await reader.read('d1', 'b', 'v');
    await reader.read('d1', 'a', 'v');  // used again: b is now the oldest
    await reader.read('d1', 'c', 'v');  // past the bound: b goes
    expect(asked).toHaveLength(3);
    await reader.read('d1', 'a', 'v');
    expect(asked).toHaveLength(3);
    await reader.read('d1', 'b', 'v');
    expect(asked).toHaveLength(4);
  });

  it('where the frame keeps nothing (no store, or one that refuses), every read fetches, and none fails for it', async () => {
    const files = { 'd1/a.stl': { bytes: bytesOf('solid a'), version: 'v' } };
    const { fetch, asked } = engine(files);
    const refusing: FileStore = { get: async () => { throw new Error('QuotaExceededError'); }, put: () => { throw new Error('QuotaExceededError'); } };
    for (const store of [refusing, createXbfCache({ core: 'files', indexedDB: null, memoryBytes: 0 })]) {
      const reader = createDocumentFiles({ fetch, store });
      expect(textOf(await reader.read('d1', 'a.stl', 'v'))).toBe('solid a');
      expect(textOf(await reader.read('d1', 'a.stl', 'v'))).toBe('solid a');
    }
    expect(asked).toHaveLength(4);
  });
});

describe("the document reads a view's launches carried", () => {
  const read = (id: string, path: string): DocumentRead => ({ id, kind: 'stl', name: path.split('/').pop()!, version: 'v',
    files: [{ name: 'a.stl', size: 1, version: 'v' }], exports: [], local: { path, project: null, producers: [], sourcePresent: false } });
  const launch = (model: string, document?: DocumentRead): Launch => ({ protocol: 10, page: 'viewer', model, ...(document ? { document } : {}) });

  it('are kept for whoever opens the document first, by its id or its path, then let go', () => {
    const reads = createLaunchedReads();
    reads.add(launch('C:\\work\\a.stl', read('d1', 'C:/work/a.stl')));
    reads.add(launch('/work/none.stl'));  // a launch the engine could not read carries none
    expect(reads.read('C:/work/a.stl')?.id).toBe('d1');
    expect(reads.read('d1')?.id).toBe('d1');
    expect(reads.read('/work/none.stl')).toBeNull();
    expect(reads.take('C:\\work\\a.stl')?.id).toBe('d1');
    expect(reads.take('d1')).toBeNull();
  });

  it('keep the newest few', () => {
    const reads = createLaunchedReads();
    for (let index = 0; index <= LAUNCHED_KEPT; index += 1) reads.add(launch(`/w/${index}.stl`, read(`d${index}`, `/w/${index}.stl`)));
    expect(reads.read('d0')).toBeNull();
    expect(reads.read(`d${LAUNCHED_KEPT}`)?.id).toBe(`d${LAUNCHED_KEPT}`);
  });
});
