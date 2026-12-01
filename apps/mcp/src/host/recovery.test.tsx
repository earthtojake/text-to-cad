import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createEngineDocuments } from '@cad/core/client';
import { useDocument } from '@cad/ui/renderers/workspace';
import type { SyncReply } from './server';
import { createViewSync } from './sync';
import { TUNNEL_ORIGIN } from './tunnel';

// A CAD app view whose server went away while it read its document: the read fails, the sync says the server is
// gone and then back, and the document is read again by itself -- no Retry pressed.
afterEach(() => { cleanup(); vi.useRealTimers(); });

const ID = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';

it('reads again by itself a document whose read failed while the server was away, once its sync says it is back', async () => {
  vi.useFakeTimers();
  let away = true;
  const server = { sync: vi.fn(async (): Promise<SyncReply> => { if (away) throw new Error('server gone'); return { requests: [] } as unknown as SyncReply; }) };
  const sync = createViewSync(server, { id: 'v1', surface: 'tab', model: () => ID }, { show: () => {}, capture: async () => new Blob(), state: () => ({}) });
  const fetch = vi.fn(async (url: string) => {
    if (url.includes('/file?')) {
      if (away) throw new TypeError('The CAD plugin could not be reached.');
      return new Response(new Uint8Array([7]), { headers: { 'x-cad-version': 'f1' } });
    }
    return Response.json({ id: ID, kind: 'xbf', name: 'a.xbf', version: 'd1', files: [{ name: 'a.xbf', size: 1, version: 'f1' }], exports: [] });
  });
  const documents = createEngineDocuments({ origin: TUNNEL_ORIGIN, fetch: fetch as never, events: sync });
  const read = vi.fn(async (document: any, { signal }: any) => ({ bytes: [...await document.read('a.xbf', { signal })] }));
  const stop = new AbortController();
  sync.run(stop.signal);
  const hook = renderHook(() => useDocument<any>({ documents, file: ID, read }));
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  expect(hook.result.current.failure).toMatchObject({ retryable: true });
  // The server is gone (four syncs failed), then back: the document is read again.
  await act(async () => { await vi.advanceTimersByTimeAsync(8_000); });
  away = false;
  await act(async () => { await vi.advanceTimersByTimeAsync(20_000); });
  expect(hook.result.current).toMatchObject({ value: { bytes: [7] }, failure: null });
  hook.unmount();
  stop.abort();
});
