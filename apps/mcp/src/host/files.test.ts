import { describe, expect, it, vi } from 'vitest';
import { createEngineDocuments, createFileCache, encodeBase64, type CadDocument } from '@cad/core/client';
import { createXbfCache } from '@cad/core/lib/xbf/xbfCache.js';
import { frameDocumentStore, type FileStore } from './files';
import { READ_TIMEOUT_MS } from '@cad/core/client';
import { createLaunchedReads } from './launched';
import { createServer, type DocumentRead, type Launch } from './server';
import { createTunnelFetch, TUNNEL_ORIGIN, TUNNEL_REPLY_MAX_BYTES } from './tunnel';

/**
 * The engine's file route as the CAD app reaches it through `cad_http` (`GET /api/documents/<id>/file?name=`): each
 * file's bytes at its version now, a range at a time, its etag the version quoted. `asked` is every call's path and range.
 */
function engine(files: Record<string, { bytes: Uint8Array; version: string }>) {
  const asked: { path: string; range: string; continues: string | null }[] = [];
  const server = createServer({
    callTool: async (_name, args: any) => {
      const url = new URL(args.url);
      // A document's read (by its folder, `/w/<id>`): every file of it at its version now; not counted among the reads of files.
      const folder = url.pathname === '/api/documents' ? url.searchParams.get('path')!.split('/').pop()! : '';
      if (folder) {
        const listed = Object.entries(files).filter(([key]) => key.startsWith(`${folder}/`))
          .map(([key, file]) => ({ name: key.slice(folder.length + 1), size: file.bytes.length, version: file.version }));
        return { structuredContent: { status: 200, headers: { 'content-type': 'application/json' }, body: encodeBase64(new TextEncoder().encode(JSON.stringify({
          id: folder, kind: 'stl', name: listed[0]?.name ?? folder, version: listed.map(file => file.version).join(','), files: listed, exports: [] }))) } };
      }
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

/**
 * The CAD app's documents as its client reads them: the engine's, through the tunnel, its files kept in the frame's
 * store (`frameDocumentStore` over `store`) and nothing in the page's memory, so every read is the store's or the call's.
 */
function documents(fetch: typeof globalThis.fetch, store: FileStore) {
  const opened = createEngineDocuments({ origin: TUNNEL_ORIGIN, fetch, store: frameDocumentStore(store), cache: createFileCache({ maxBytes: 0, store: frameDocumentStore(store) }) });
  return { open: (folder: string): Promise<CadDocument> => opened.open(`/w/${folder}`) };
}

describe("a document's files, kept in the frame by version", () => {
  it('reads a file through the call once at a version, and never sends it again while that version stands', async () => {
    const files = { 'd1/a.stl': { bytes: bytesOf('solid a'), version: '1-7-100-100' } };
    const { fetch, asked } = engine(files);
    const store = memoryStore();
    const document = await documents(fetch, store).open('d1');
    expect(textOf(await document.read('a.stl'))).toBe('solid a');
    expect(asked.map(call => call.path)).toEqual(['/api/documents/d1/file?name=a.stl']);
    expect(textOf(await (await documents(fetch, store).open('d1')).read('a.stl'))).toBe('solid a');
    expect(asked).toHaveLength(1);
    // Rewritten, the file is another version: read anew, and kept beside the one before.
    files['d1/a.stl'] = { bytes: bytesOf('solid b!'), version: '1-8-200-200' };
    expect(textOf(await (await documents(fetch, store).open('d1')).read('a.stl'))).toBe('solid b!');
    expect(asked).toHaveLength(2);
  });

  it('fails a file no longer at the version its document listed, and keeps nothing of it; a file the engine refuses says why', async () => {
    const files: Record<string, { bytes: Uint8Array; version: string }> = { 'd1/a.stl': { bytes: bytesOf('solid then'), version: 'before' } };
    const { fetch } = engine(files);
    const document = await documents(fetch, memoryStore()).open('d1');
    files['d1/a.stl'] = { bytes: bytesOf('solid now'), version: 'now' };
    await expect(document.read('a.stl')).rejects.toMatchObject({ code: 'cad-document-moved' });
    await expect(document.read('a.stl')).rejects.toMatchObject({ code: 'cad-document-moved' });
    files['d1/gone.stl'] = { bytes: bytesOf('x'), version: 'v' };
    const listed = await documents(fetch, memoryStore()).open('d1');
    delete files['d1/gone.stl'];
    await expect(listed.read('gone.stl')).rejects.toMatchObject({ code: 'cad-document-moved' });
  });

  it('reads a long file a range at a time, each part checked to be the same bytes', async () => {
    const big = new Uint8Array(TUNNEL_REPLY_MAX_BYTES + 5).map((_, index) => index & 255);
    const files = { 'd1/big.step': { bytes: big, version: 'v1' } };
    const { fetch, asked } = engine(files);
    const read = await (await documents(fetch, memoryStore(64 << 20)).open('d1')).read('big.step');
    expect(read.length).toBe(big.length);
    expect(asked.map(call => [call.range, call.continues])).toEqual([[`bytes=0-${TUNNEL_REPLY_MAX_BYTES - 1}`, null],
      [`bytes=${TUNNEL_REPLY_MAX_BYTES}-${big.length - 1}`, '"v1"']]);
  }, 30_000);

  it('lets the files used longest ago go first past its bound, and reads one again that went', async () => {
    const files = Object.fromEntries(['a', 'b', 'c'].map(name => [`d1/${name}`, { bytes: new Uint8Array(40).fill(name.charCodeAt(0)), version: 'v' }]));
    const { fetch, asked } = engine(files);
    const document = await documents(fetch, memoryStore(100)).open('d1');
    await document.read('a');
    await document.read('b');
    await document.read('a');  // used again: b is now the oldest
    await document.read('c');  // past the bound: b goes
    expect(asked).toHaveLength(3);
    await document.read('a');
    expect(asked).toHaveLength(3);
    await document.read('b');
    expect(asked).toHaveLength(4);
  });

  it('where the frame keeps nothing (no store, or one that refuses), every read fetches, and none fails for it', async () => {
    const files = { 'd1/a.stl': { bytes: bytesOf('solid a'), version: 'v' } };
    const { fetch, asked } = engine(files);
    const refusing: FileStore = { get: async () => { throw new Error('QuotaExceededError'); }, put: () => { throw new Error('QuotaExceededError'); } };
    for (const store of [refusing, createXbfCache({ core: 'files', indexedDB: null, memoryBytes: 0 })]) {
      const document = await documents(fetch, store).open('d1');
      expect(textOf(await document.read('a.stl'))).toBe('solid a');
      expect(textOf(await document.read('a.stl'))).toBe('solid a');
    }
    expect(asked).toHaveLength(4);
  });
});

describe("the document reads a view's launches carried", () => {
  const read = (id: string, path: string): DocumentRead => ({ id, kind: 'stl', name: path.split('/').pop()!, version: 'v',
    files: [{ name: 'a.stl', size: 1, version: 'v' }], exports: [], local: { path, project: null, producers: [], sourcePresent: false } });
  const launch = (model: string, document?: DocumentRead): Launch => ({ protocol: 10, page: 'viewer', model, ...(document ? { document } : {}) });

  it('is kept for the first open of its document, by its id or its path, then let go', () => {
    const reads = createLaunchedReads();
    reads.add(launch('C:\\work\\a.stl', read('d1', 'C:/work/a.stl')));
    expect(reads.take('C:/work/a.stl')?.id).toBe('d1');
    expect(reads.take('d1')).toBeNull();
    reads.add(launch('C:\\work\\a.stl', read('d1', 'C:/work/a.stl')));
    expect(reads.take('d1')?.id).toBe('d1');
  });

  it('is one: the next launch replaces it, a launch with none lets it go, and an open of another document drops it', () => {
    const reads = createLaunchedReads();
    reads.add(launch('/w/a.stl', read('d1', '/w/a.stl')));
    reads.add(launch('/w/b.stl', read('d2', '/w/b.stl')));
    expect(reads.take('d1')).toBeNull();
    reads.add(launch('/w/b.stl', read('d2', '/w/b.stl')));
    reads.add(launch('/work/none.stl'));  // a launch the engine could not read carries none
    expect(reads.take('d2')).toBeNull();
    reads.add(launch('/w/b.stl', read('d2', '/w/b.stl')));
    expect(reads.take('/w/other.stl')).toBeNull();
    expect(reads.take('d2')).toBeNull();
  });

  it("is taken only within a read's timeout of its launch", () => {
    vi.useFakeTimers();
    try {
      const reads = createLaunchedReads();
      reads.add(launch('/w/a.stl', read('d1', '/w/a.stl')));
      vi.setSystemTime(Date.now() + READ_TIMEOUT_MS + 1);
      expect(reads.take('d1')).toBeNull();
    } finally { vi.useRealTimers(); }
  });

});
