import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { loadXbfDocument } from '@cad/core/lib/xbf/xbfDocument.js';
import { useXbfScene } from './useXbfScene.js';

// Keep geometry out of this connection test. Version polling still uses the real
// waitForXbfVersion -> getJson -> fetch path whose rejection the hook must own.
vi.mock('@cad/core/lib/xbf/xbfDocument.js', async importOriginal => ({
  ...await importOriginal(), loadXbfDocument: vi.fn(),
}));
vi.mock('@cad/core/lib/xbf/xbfScene.js', () => ({
  createXbfScene: () => ({ dispose: vi.fn() }),
}));

afterEach(() => { cleanup(); vi.useRealTimers(); vi.clearAllMocks(); });

for (const reconnects of [true, false]) {
  it(`catches a version fetch TypeError and ${reconnects ? 'resumes polling the replacement document' : 'presents a failed reconnection'}`, async () => {
    vi.useFakeTimers();
    const versionFailure = new TypeError('Failed to fetch');
    const reconnectFailure = new Error('The engine refused the document');
    const fetch = vi.fn((_url: string, { signal }: { signal: AbortSignal }) => {
      if (fetch.mock.calls.length === 1) return Promise.reject(versionFailure);
      return new Promise<Response>((_resolve, reject) => {
        signal.addEventListener('abort', () => reject(signal.reason), { once: true });
      });
    });
    const served = { url: 'https://cad.test/api/v1/documents/xbf/one', fetch };
    const client = { engineDocument: vi.fn().mockResolvedValueOnce(served) };
    if (reconnects) client.engineDocument.mockResolvedValueOnce(served);
    else client.engineDocument.mockRejectedValueOnce(reconnectFailure);
    const document = (version: string) => ({
      version, source: { url: served.url, origin: 'https://cad.test', base: 'https://cad.test', doc: 'one', kind: 'xbf' },
      structure: { instances: [{}] }, parts: new Map(), look: {}, fetch: globalThis.fetch,
      load: { fetched: [], kept: [], structureMs: 0, partsMs: 0, bytes: 0 }, release: vi.fn(),
    });
    vi.mocked(loadXbfDocument).mockResolvedValueOnce(document('v1')).mockResolvedValueOnce(document('v2'));
    const hook = renderHook(() => useXbfScene({ client, file: 'one' }));
    // The version read starts before the first scene is set: await the scene itself, never the read alone.
    await vi.waitFor(() => {
      expect(fetch).toHaveBeenCalledTimes(1);
      expect(hook.result.current.scene).not.toBeNull();
      expect(hook.result.current).toMatchObject({ revision: 'v1', busy: false, error: null });
    });
    const previous = hook.result.current.scene;

    // Advance only the retry timer; a rejected version read must retain the
    // previous scene and either recover or surface the host's reconnection error.
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(client.engineDocument).toHaveBeenCalledTimes(2);
    if (reconnects) {
      expect(hook.result.current).toMatchObject({ revision: 'v2', busy: false, error: null });
      expect(hook.result.current.scene).not.toBe(previous);
      expect(fetch).toHaveBeenLastCalledWith(expect.stringContaining('after=v2'), expect.anything());
    } else {
      expect(hook.result.current.scene).toBe(previous);
      expect(hook.result.current).toMatchObject({ revision: 'v1', busy: false, error: reconnectFailure });
    }
    hook.unmount();
  });
}

it('reads a final document (a view bundle\'s) once, and waits on no next version of it', async () => {
  vi.useFakeTimers();
  const fetch = vi.fn(() => Promise.reject(new Error('a final document is never asked for its version')));
  const served = { url: 'http://view-bundle.invalid/api/v1/documents/xbf/one', fetch, final: true };
  const client = { engineDocument: vi.fn().mockResolvedValue(served) };
  // Its own document alone: a version another case queued and never read is none of this one's.
  vi.mocked(loadXbfDocument).mockReset().mockResolvedValueOnce({
    version: 'v1', source: { url: served.url, origin: 'http://view-bundle.invalid', base: 'http://view-bundle.invalid', doc: 'one', kind: 'xbf' },
    structure: { instances: [{}] }, parts: new Map(), look: {}, fetch,
    load: { fetched: [], kept: [], structureMs: 0, partsMs: 0, bytes: 0 }, release: vi.fn(),
  } as never);
  const hook = renderHook(() => useXbfScene({ client, file: 'one' }));
  await vi.waitFor(() => expect(hook.result.current).toMatchObject({ revision: 'v1', busy: false, error: null }));
  await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  expect(fetch).not.toHaveBeenCalled();
  expect(client.engineDocument).toHaveBeenCalledTimes(1);
  expect(loadXbfDocument).toHaveBeenCalledTimes(1);
  hook.unmount();
});

it('keeps the last good scene when a later version cannot be read, says so, waits past it, and reads the next', async () => {
  // The engine's versions as the page asks after them: v2 lands, then (asked after v2, the one that failed) v3.
  const answers: Record<string, string> = { v1: 'v2', v2: 'v3' };
  const asked: string[] = [];
  // v3 lands once the test has seen v2 said as unread.
  let land = () => {};
  const landed = new Promise<void>(resolve => { land = resolve; });
  const fetch = vi.fn(async (url: string) => {
    const after = new URL(url).searchParams.get('after') || '';
    asked.push(after);
    if (!answers[after]) return new Promise<Response>(() => {});
    if (after === 'v2') await landed;
    return new Response(JSON.stringify({ version: answers[after] }));
  });
  const served = { url: 'https://cad.test/api/v1/documents/xbf/one', fetch };
  const client = { engineDocument: vi.fn().mockResolvedValue(served) };
  const document = (version: string) => ({
    version, source: { url: served.url, origin: 'https://cad.test', base: 'https://cad.test', doc: 'one', kind: 'xbf' },
    structure: { instances: [{}] }, parts: new Map(), look: {}, fetch,
    load: { fetched: [], kept: [], structureMs: 0, partsMs: 0, bytes: 0 }, release: vi.fn(),
  });
  const refused = Object.assign(new Error('one cannot be read in this page: the viewer\'s CAD reader faulted on it (unreachable)'),
    { code: 'view-core-unreadable' });
  vi.mocked(loadXbfDocument).mockReset()
    .mockResolvedValueOnce(document('v1') as never)
    .mockImplementationOnce((async (_served: unknown, { onRead }: { onRead: (read: { version: string }) => void }) => {
      onRead({ version: 'v2' });
      throw refused;
    }) as never)
    .mockResolvedValueOnce(document('v3') as never);
  const hook = renderHook(() => useXbfScene({ client, file: 'one' }));
  // v2 fails to read: the scene on screen stays v1, the view says v2 could not be read, and nothing is the view's error.
  await vi.waitFor(() => expect(hook.result.current.unread).toEqual({ version: 'v2', error: refused }));
  expect(hook.result.current).toMatchObject({ revision: 'v1', busy: false, error: null });
  const first = hook.result.current.scene;
  expect(first).not.toBeNull();
  // Then v3 is read in turn, and the alert goes with it.
  land();
  await vi.waitFor(() => expect(hook.result.current.revision).toBe('v3'), { timeout: 5000 });
  expect(hook.result.current).toMatchObject({ error: null, unread: null, busy: false });
  expect(hook.result.current.scene).not.toBe(first);
  expect(asked.slice(0, 3)).toEqual(['v1', 'v2', 'v3']);
  expect(loadXbfDocument).toHaveBeenCalledTimes(3);
  hook.unmount();
});

it('says the version that could not be read while it waits, over the scene it keeps', async () => {
  const fetch = vi.fn(async (url: string) => {
    const after = new URL(url).searchParams.get('after') || '';
    if (after === 'v1') return new Response(JSON.stringify({ version: 'v2' }));
    return new Promise<Response>(() => {});
  });
  const served = { url: 'https://cad.test/api/v1/documents/xbf/one', fetch };
  const client = { engineDocument: vi.fn().mockResolvedValue(served) };
  const kept = { version: 'v1', source: { url: served.url, origin: 'https://cad.test', base: 'https://cad.test', doc: 'one', kind: 'xbf' },
    structure: { instances: [{}] }, parts: new Map(), look: {}, fetch,
    load: { fetched: [], kept: [], structureMs: 0, partsMs: 0, bytes: 0 }, release: vi.fn() };
  // A refusal of the bytes themselves is final for them: it is said, and not read again.
  const refused = Object.assign(new Error('one cannot be read in this page: the viewer\'s CAD reader faulted on it'), { code: 'view-core-unreadable' });
  vi.mocked(loadXbfDocument).mockReset().mockResolvedValueOnce(kept as never)
    .mockImplementationOnce((async (_served: unknown, { onRead }: { onRead: (read: { version: string }) => void }) => {
      onRead({ version: 'v2' });
      throw refused;
    }) as never);
  const hook = renderHook(() => useXbfScene({ client, file: 'one' }));
  await vi.waitFor(() => expect(hook.result.current.unread).toEqual({ version: 'v2', error: refused }));
  expect(hook.result.current).toMatchObject({ revision: 'v1', error: null, busy: false, document: kept });
  expect(kept.release).not.toHaveBeenCalled();
  // It waits on past v2, never reading it again.
  await vi.waitFor(() => expect(fetch).toHaveBeenLastCalledWith(expect.stringContaining('after=v2'), expect.anything()));
  expect(loadXbfDocument).toHaveBeenCalledTimes(2);
  hook.unmount();
});

it('reads a version again once when its failure was no word on its bytes (the reader stopped), and draws it', async () => {
  const fetch = vi.fn(async (url: string) => {
    const after = new URL(url).searchParams.get('after') || '';
    if (after === 'v1') return new Response(JSON.stringify({ version: 'v2' }));
    return new Promise<Response>(() => {});
  });
  const served = { url: 'https://cad.test/api/v1/documents/xbf/one', fetch };
  const client = { engineDocument: vi.fn().mockResolvedValue(served) };
  const document = (version: string) => ({ version, source: { url: served.url, origin: 'https://cad.test', base: 'https://cad.test', doc: 'one', kind: 'xbf' },
    structure: { instances: [{}] }, parts: new Map(), look: {}, fetch, load: { fetched: [], kept: [], structureMs: 0, partsMs: 0, bytes: 0 }, release: vi.fn() });
  const stopped = Object.assign(new Error('one could not be read: the viewer\'s CAD reader stopped (it did not answer within 60 s).'), { code: 'view-core-stopped' });
  vi.mocked(loadXbfDocument).mockReset().mockResolvedValueOnce(document('v1') as never)
    .mockImplementationOnce((async (_served: unknown, { onRead }: { onRead: (read: { version: string }) => void }) => { onRead({ version: 'v2' }); throw stopped; }) as never)
    .mockResolvedValueOnce(document('v2') as never);
  const hook = renderHook(() => useXbfScene({ client, file: 'one' }));
  await vi.waitFor(() => expect(hook.result.current.revision).toBe('v2'), { timeout: 5000 });
  expect(hook.result.current).toMatchObject({ unread: null, error: null });
  expect(loadXbfDocument).toHaveBeenCalledTimes(3);
  hook.unmount();
});

it('a Retry reads the document afresh, the scene on screen kept meanwhile', async () => {
  const fetch = vi.fn(() => new Promise<Response>(() => {}));
  const served = { url: 'https://cad.test/api/v1/documents/xbf/one', fetch };
  const client = { engineDocument: vi.fn().mockResolvedValue(served) };
  const document = (version: string) => ({ version, source: { url: served.url, origin: 'https://cad.test', base: 'https://cad.test', doc: 'one', kind: 'xbf' },
    structure: { instances: [{}] }, parts: new Map(), look: {}, fetch, load: { fetched: [], kept: [], structureMs: 0, partsMs: 0, bytes: 0 }, release: vi.fn() });
  vi.mocked(loadXbfDocument).mockReset().mockResolvedValueOnce(document('v1') as never).mockResolvedValueOnce(document('v1') as never);
  const hook = renderHook(() => useXbfScene({ client, file: 'one' }));
  await vi.waitFor(() => expect(hook.result.current.revision).toBe('v1'));
  const first = hook.result.current.scene;
  act(() => hook.result.current.retry());
  await vi.waitFor(() => expect(loadXbfDocument).toHaveBeenCalledTimes(2));
  await vi.waitFor(() => expect(hook.result.current.scene).not.toBe(first));
  expect(vi.mocked(loadXbfDocument).mock.calls[1][1]).toMatchObject({ previous: expect.objectContaining({ version: 'v1' }) });
  hook.unmount();
});
