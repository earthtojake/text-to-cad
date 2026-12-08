import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ToolResult } from '../host/bridge';
import { TUNNEL_ORIGIN } from '../host/parts';
import { HOSTED_PROTOCOL, readHostedLaunch } from './launch';
import { tunnelHostedService } from './service';
import { createHostedSync, HIDDEN_SYNC_MS, SYNC_MS } from '../host/sync';

const ID = 'AbCdEfGhIjKlMnOpQrSt_-';
const PACK = 'd61037e21c7e5fc5318069739439f61ccea49f6b11a1dad1ecf15cb0d831e680';
const LINK = `https://cad.fun/p/${ID}`;

afterEach(() => { vi.useRealTimers(); });

describe('the hosted launch', () => {
  it('names a document or a share by its page, and is never the computer\'s', () => {
    const launch = { protocol: HOSTED_PROTOCOL, page: 'viewer', surface: 'agent', model: LINK, kind: 'document', browser: LINK,
      version: '1.0.0' };
    expect(readHostedLaunch({ structuredContent: { launch } } as ToolResult)).toEqual({ launch, address: { kind: 'document', id: ID } });
    // The same path is a share's page: the launch's kind says which, never its address.
    expect(readHostedLaunch({ structuredContent: { launch: { ...launch, kind: 'share' } } } as ToolResult)?.address)
      .toEqual({ kind: 'share', id: ID });
    expect(readHostedLaunch({ structuredContent: { launch: { ...launch, kind: undefined } } } as ToolResult)).toBeNull();
    // The computer's launch (protocol 11, a path), or a page that names no document, is not this page's.
    expect(readHostedLaunch({ structuredContent: { launch: { ...launch, protocol: 11, model: '/work/model.xbf' } } } as ToolResult)).toBeNull();
    expect(readHostedLaunch({ structuredContent: { launch: { ...launch, model: 'https://cad.fun/account' } } } as ToolResult)).toBeNull();
    expect(readHostedLaunch(undefined)).toBeNull();
  });
});

describe('the hosted reads', () => {
  /** A tunnel that answers each request with `answer`'s, and keeps what it was asked. */
  function tunnel(answer: (url: string) => Response) {
    const asked: { url: string; headers: Headers }[] = [];
    const fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = new Request(input, init);
      asked.push({ url: request.url, headers: request.headers });
      return answer(request.url);
    }) as typeof globalThis.fetch;
    return { fetch, asked };
  }

  it('read a document\'s manifest with the revision held, and its packs, through cad_http\'s origin', async () => {
    const found = tunnel(url => (url.endsWith('/manifest') ? new Response('{}', { headers: { 'Cad-Revision': '3', ETag: '"3"' } })
      : new Response(new Uint8Array([7, 8]))));
    const service = tunnelHostedService({ kind: 'document', id: ID }, found.fetch);
    expect(await service.manifest()).toMatchObject({ revision: '3' });
    expect(found.asked[0].url).toBe(`${TUNNEL_ORIGIN}/v1/documents/${ID}/manifest`);
    expect([...new Uint8Array(await service.pack(PACK))]).toEqual([7, 8]);
    expect(found.asked[1].url).toBe(`${TUNNEL_ORIGIN}/v1/documents/${ID}/packs/${PACK}`);
    const held = tunnel(() => new Response(null, { status: 304 }));
    expect(await tunnelHostedService({ kind: 'document', id: ID }, held.fetch).manifest({ revision: '3' })).toBeNull();
    expect(held.asked[0].headers.get('if-none-match')).toBe('"3"');
  });

  it('read a share at its own route, and refuse with the status the service answered', async () => {
    const found = tunnel(() => new Response('{}', { headers: { 'Cad-Revision': '1' } }));
    await tunnelHostedService({ kind: 'share', id: ID }, found.fetch).manifest();
    expect(found.asked[0].url).toBe(`${TUNNEL_ORIGIN}/v1/shares/${ID}`);
    const gone = tunnel(() => Response.json({ error: 'not_found', hint: 'No share has this id.' }, { status: 404 }));
    await expect(tunnelHostedService({ kind: 'share', id: ID }, gone.fetch).manifest()).rejects.toMatchObject({ status: 404 });
    const slow = tunnel(() => Response.json({ error: 'rate_limited', hint: 'Wait a minute.' }, { status: 429 }));
    await expect(tunnelHostedService({ kind: 'share', id: ID }, slow.fetch).pack(PACK)).rejects.toThrow('Wait a minute.');
  });
  it('read a revision\'s pieces at the document\'s or the share\'s route, with their query, through cad_http\'s origin', async () => {
    const producer = 'ab'.repeat(32);
    for (const [kind, route] of [['document', 'documents'], ['share', 'shares']] as const) {
      const found = tunnel(() => new Response(new Uint8Array([1, 0, 0, 0, 7])));
      const store = tunnelHostedService({ kind, id: ID }, found.fetch).derived!('2')!;
      expect([store.name, store.write]).toEqual(['service', undefined]);
      const read = await store.read(producer, 'structure', ['xbf:1:arm']);
      expect(read.map((piece) => piece && [...new Uint8Array(piece)])).toEqual([[7]]);
      expect(found.asked[0].url).toBe(`${TUNNEL_ORIGIN}/v1/${route}/${ID}/pieces?revision=2&producer=${producer}&kind=structure&id=xbf%3A1%3Aarm`);
    }
  });
});

describe('the hosted sync', () => {
  it('says once a second what the view shows and follows, and hands on the agent\'s shows and the revisions', async () => {
    vi.useFakeTimers();
    const calls: Record<string, unknown>[] = [];
    const answers: ToolResult[] = [
      { content: [], structuredContent: { show: null, revisions: { [ID]: 1 } } },
      { content: [], structuredContent: { show: { document: 'other', name: 'b.stl', link: 'https://cad.fun/p/other', kind: 'document' }, revisions: {} } },
    ];
    const bridge = { callTool: vi.fn(async (name: string, args: Record<string, unknown>) => {
      calls.push({ name, ...args });
      return answers.shift() ?? { content: [], structuredContent: { show: null, revisions: {} } };
    }) };
    const shows: unknown[] = [];
    const revisions: unknown[] = [];
    const sync = createHostedSync(bridge, 'view-1', { document: () => ID, watch: () => [ID] },
      { show: shown => shows.push(shown), revisions: seen => revisions.push(seen), connection: () => {} });
    const lifetime = new AbortController();
    const running = sync.run(lifetime.signal);
    await vi.advanceTimersByTimeAsync(0);
    expect(calls[0]).toEqual({ name: 'cad_sync', view: 'view-1', document: ID, watch: [ID] });
    expect(revisions[0]).toEqual({ [ID]: 1 });
    await vi.advanceTimersByTimeAsync(SYNC_MS);
    // A show is followed by the next sync at once.
    expect(shows).toEqual([{ document: 'other', name: 'b.stl', link: 'https://cad.fun/p/other', kind: 'document' }]);
    expect(calls.length).toBe(3);
    lifetime.abort();
    await running;
  });

  it('says the server stopped after failed syncs in a row, and that it is back once one answers', async () => {
    vi.useFakeTimers();
    let failing = true;
    const bridge = { callTool: vi.fn(async () => {
      if (failing) throw new Error('gone');
      return { content: [], structuredContent: { show: null, revisions: {} } } as ToolResult;
    }) };
    const said: boolean[] = [];
    const sync = createHostedSync(bridge, 'view-2', { document: () => null, watch: () => [] },
      { show: () => {}, revisions: () => {}, connection: connected => said.push(connected) });
    const lifetime = new AbortController();
    const running = sync.run(lifetime.signal);
    // The same loop as the computer's views: a failed sync is tried again a little later each time, 1, 2, 4 s.
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(1_000);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(said).toEqual([]);
    await vi.advanceTimersByTimeAsync(4_000);
    expect(said).toEqual([false]);
    failing = false;
    await vi.advanceTimersByTimeAsync(8_000);
    expect(said).toEqual([false, true]);
    expect(bridge.callTool.mock.calls[0]).toEqual(['cad_sync', { view: 'view-2' }, expect.anything()]);
    lifetime.abort();
    await running;
  });

  it('unseen, asks only as often as its server needs to keep it, and at once when seen again', async () => {
    vi.useFakeTimers();
    let seen = true;
    const listeners = new Set<() => void>();
    const visibility = { seen: () => seen, subscribe(listener: () => void) { listeners.add(listener); return () => listeners.delete(listener); } };
    const bridge = { callTool: vi.fn(async () => ({ content: [], structuredContent: { show: null, revisions: {} } }) as ToolResult) };
    const sync = createHostedSync(bridge, 'view-3', { document: () => null, watch: () => [] },
      { show: () => {}, revisions: () => {}, connection: () => {} }, { visibility });
    const lifetime = new AbortController();
    const running = sync.run(lifetime.signal);
    await vi.advanceTimersByTimeAsync(SYNC_MS);
    expect(bridge.callTool).toHaveBeenCalledTimes(2);
    seen = false;
    for (const listener of [...listeners]) listener();
    await vi.advanceTimersByTimeAsync(0);
    expect(bridge.callTool).toHaveBeenCalledTimes(3);
    // What it sends is what it always sent: the hosted server is told nothing of being seen.
    expect(bridge.callTool.mock.calls.at(-1)).toEqual(['cad_sync', { view: 'view-3' }, expect.anything()]);
    await vi.advanceTimersByTimeAsync(HIDDEN_SYNC_MS - 1);
    expect(bridge.callTool).toHaveBeenCalledTimes(3);
    await vi.advanceTimersByTimeAsync(1);
    expect(bridge.callTool).toHaveBeenCalledTimes(4);
    seen = true;
    for (const listener of [...listeners]) listener();
    await vi.advanceTimersByTimeAsync(0);
    expect(bridge.callTool).toHaveBeenCalledTimes(5);
    lifetime.abort();
    await running;
    expect(listeners.size).toBe(0);
  });
});
