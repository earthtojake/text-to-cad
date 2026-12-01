import { cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { engineKernelDocument } from '@cad/core/client';
import { loadXbfDocument } from '@cad/core/lib/xbf/xbfDocument.js';
import { useXbfScene } from './useXbfScene.js';

// A model's preview of other values of its parameters, drawn in the document's place: read with the
// document's parts as `previous`, never the document itself, and the document's own scene back when
// it is let go. No geometry: the reads and the scenes are stand-ins.
vi.mock('@cad/core/lib/xbf/xbfDocument.js', async importOriginal => ({
  ...await importOriginal(), loadXbfDocument: vi.fn(),
}));
vi.mock('@cad/core/lib/xbf/xbfScene.js', () => ({
  createXbfScene: (_three: unknown, document: { version: string }) => ({ of: document.version, dispose: vi.fn() }),
}));

afterEach(() => { cleanup(); vi.clearAllMocks(); });

it('a preview is drawn in the document\'s place, read beside its parts, and the document is drawn again when it is let go', async () => {
  // The version wait never answers: the document stays v1 throughout.
  const fetch = vi.fn((_url: string, { signal }: { signal: AbortSignal }) => new Promise<Response>((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), { once: true });
  }));
  const served = engineKernelDocument({ url: 'https://cad.test/api/v1/documents/xbf/one', fetch: fetch as never, core: { id: 'core' } });
  const client = { engineDocument: vi.fn().mockResolvedValue(served) };
  const part = (key: string) => ({ key, retain: vi.fn(), release: vi.fn() });
  const read = (version: string, keys: string[]) => ({
    version, source: { doc: 'one', kind: 'xbf' },
    structure: { instances: [{}] }, parts: new Map(keys.map(key => [key, part(key)])), look: { looked: true },
    load: { fetched: [], kept: [], structureMs: 0, partsMs: 0, bytes: 0 }, release: vi.fn(),
  });
  const base = read('v1', ['plate', 'rib']);
  const first = read('p1', ['plate', 'rib-2']);
  const second = read('p2', ['plate', 'rib-3']);
  vi.mocked(loadXbfDocument).mockResolvedValueOnce(base as never).mockResolvedValueOnce(first as never).mockResolvedValueOnce(second as never);
  // A preview as the client answers it: its id, and its bytes' read (the engine's, at the preview's own id).
  type Preview = { id: string, read: ReturnType<typeof vi.fn> };
  const previewOf = (id: string): Preview => ({ id, read: vi.fn().mockResolvedValue({ bytes: new Uint8Array(), version: id }) });
  const hook = renderHook(({ preview }: { preview: Preview | null }) => useXbfScene({ client, file: 'one', preview: preview as never }),
    { initialProps: { preview: null as Preview | null } });
  await vi.waitFor(() => expect(hook.result.current.scene).toMatchObject({ of: 'v1' }));
  const own = hook.result.current.scene;

  const one = previewOf('one~preview-1');
  hook.rerender({ preview: one });
  await vi.waitFor(() => expect(hook.result.current.scene).toMatchObject({ of: 'p1' }));
  // Read as a version is, its bytes the preview's own read: the document's parts to keep, the document's core to
  // read it, and no version of its own to wait on (no `next`). The hook builds no URL and fetches nothing.
  const [answer, options] = vi.mocked(loadXbfDocument).mock.calls[1] as [any, any];
  expect([answer.next, typeof answer.read, answer.core, answer.doc, [...options.previous.parts.keys()]])
    .toEqual([undefined, 'function', served.core, 'one', ['plate', 'rib']]);
  // Its bytes, with what the engine knows of each parameter as the document's.
  expect(await answer.read({})).toEqual({ bytes: new Uint8Array(), version: 'one~preview-1', live: { parameters: null } });
  expect(one.read).toHaveBeenCalledTimes(1);
  // Never the document: its document, revision and readiness are as they were; what is drawn is the preview.
  expect(hook.result.current).toMatchObject({ document: base, revision: 'v1', busy: false, previewing: 'one~preview-1', sceneRevision: 'p1' });

  // The next preview keeps the parts of the document and of the preview before it, and lets that one go.
  hook.rerender({ preview: previewOf('one~preview-2') });
  await vi.waitFor(() => expect(hook.result.current.scene).toMatchObject({ of: 'p2' }));
  expect([...(vi.mocked(loadXbfDocument).mock.calls[2][1] as any).previous.parts.keys()]).toEqual(['plate', 'rib', 'rib-2']);
  expect([first.release.mock.calls.length, base.release.mock.calls.length]).toEqual([1, 0]);

  // Let go (Reset, a new version that holds the values): the document's own scene again, the preview released.
  const shownScene = hook.result.current.scene as { dispose: ReturnType<typeof vi.fn> };
  hook.rerender({ preview: null });
  expect(hook.result.current.scene).toBe(own);
  expect(hook.result.current).toMatchObject({ previewing: null, sceneRevision: 'v1', revision: 'v1' });
  expect([shownScene.dispose.mock.calls.length, second.release.mock.calls.length, base.release.mock.calls.length]).toEqual([1, 1, 0]);
  hook.unmount();
});

it('a preview that cannot be read leaves the scene on screen as it is', async () => {
  const fetch = vi.fn((_url: string, { signal }: { signal: AbortSignal }) => new Promise<Response>((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), { once: true });
  }));
  const served = engineKernelDocument({ url: 'https://cad.test/api/v1/documents/xbf/one', fetch: fetch as never, core: {} });
  const client = { engineDocument: vi.fn().mockResolvedValue(served) };
  const base = { version: 'v1', source: { doc: 'one', kind: 'xbf' },
    structure: { instances: [{}] }, parts: new Map(), look: {}, load: { fetched: [], kept: [], structureMs: 0, partsMs: 0, bytes: 0 }, release: vi.fn() };
  const gone = Object.assign(new Error('no such preview'), { status: 404 });
  vi.mocked(loadXbfDocument).mockResolvedValueOnce(base as never).mockRejectedValueOnce(gone);
  type Preview = { id: string, read: () => Promise<never> };
  const hook = renderHook(({ preview }: { preview: Preview | null }) => useXbfScene({ client, file: 'one', preview: preview as never }),
    { initialProps: { preview: null as Preview | null } });
  await vi.waitFor(() => expect(hook.result.current.scene).toMatchObject({ of: 'v1' }));
  const own = hook.result.current.scene;
  hook.rerender({ preview: { id: 'one~preview-gone', read: () => Promise.reject(gone) } });
  await vi.waitFor(() => expect(hook.result.current.previewError).toBe(gone));
  expect(hook.result.current).toMatchObject({ scene: own, previewing: null, error: null });
  hook.unmount();
});
