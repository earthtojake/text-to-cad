import { describe, expect, it, vi } from 'vitest';
import { createEngineDocuments, encodeBase64 } from '@cad/core/client';
import { createPromptContext, referencePart } from '@cad/core/prompt';
import { createBridge, HostError, type ToolResult } from './bridge';
import { frameClipboard } from './clipboard';
import { chatReach, createChatPromptContext } from './prompt';
import { createServer, DOCUMENT_META, readLaunch, ServerError, type EngineEvent, type SyncReply, type SyncRequest, type ViewRequest } from './server';
import { createViewSync, LOST_AFTER, SYNC_MS, UNSENT_PICTURE, type SyncEvent } from './sync';
import { createTunnelFetch, decodeBase64, TUNNEL_ORIGIN, TUNNEL_REPLY_MAX_BYTES } from './tunnel';

/** A host frame: records what the page posts and answers with `respond`. */
function fakeHost(respond: (message: any) => unknown) {
  const listeners = new Set<(event: MessageEvent) => void>();
  const posted: any[] = [];
  const host: { postMessage(message: any): void } = {
    postMessage(message: any) {
      posted.push(message);
      if (message.id === undefined || message.method === undefined) return;
      const result = respond(message);
      if (result !== undefined) queueMicrotask(() => deliver({ jsonrpc: '2.0', id: message.id, result }));
    },
  };
  // What the host posts arrives from the host's window; `source` lets a test speak as another frame.
  const deliver = (data: unknown, source: unknown = host) => {
    for (const listener of [...listeners]) listener({ data, source } as MessageEvent);
  };
  const self = {
    addEventListener: (_type: string, listener: any) => listeners.add(listener),
    removeEventListener: (_type: string, listener: any) => listeners.delete(listener),
  };
  return { host, self, posted, deliver };
}

describe('the MCP Apps bridge', () => {
  it('initializes, replays the launching result and follows the host context', async () => {
    const frame = fakeHost(message => message.method === 'ui/initialize' ? { hostContext: { theme: 'dark' }, hostCapabilities: {} } : {});
    const bridge = createBridge(frame.host, frame.self as any);
    await bridge.initialize({ name: 'CAD', version: 'test' });
    expect(bridge.hostContext.theme).toBe('dark');
    expect(frame.posted.some(message => message.method === 'ui/notifications/initialized')).toBe(true);
    frame.deliver({ jsonrpc: '2.0', method: 'ui/notifications/tool-result', params: { structuredContent: { launch: { page: 'home' } }, _meta: { 'dev.texttocad/httpToken': 'session-capability' } } });
    const seen: ToolResult[] = [];
    bridge.onToolResult(result => seen.push(result));
    expect(seen[0].structuredContent).toEqual({ launch: { page: 'home' } });
    expect(seen[0]._meta?.['dev.texttocad/httpToken']).toBe('session-capability');
    frame.deliver({ jsonrpc: '2.0', method: 'ui/notifications/host-context-changed', params: { theme: 'light' } });
    expect(bridge.hostContext.theme).toBe('light');
  });

  it('hears only the host: another frame can neither answer a request nor speak as the host', async () => {
    const frame = fakeHost(() => undefined);
    const bridge = createBridge(frame.host, frame.self as any);
    const other = { postMessage() {} };
    const seen: ToolResult[] = [];
    bridge.onToolResult(result => seen.push(result));
    frame.deliver({ jsonrpc: '2.0', method: 'ui/notifications/tool-result', params: { structuredContent: { launch: { page: 'forged' } } } }, other);
    frame.deliver({ jsonrpc: '2.0', method: 'ui/notifications/host-context-changed', params: { theme: 'dark' } }, null);
    expect(seen).toEqual([]);
    expect(bridge.hostContext.theme).toBeUndefined();

    const pending = bridge.callTool('cad_sync', { view: 'v' });
    const call = frame.posted.find(message => message.method === 'tools/call');
    frame.deliver({ jsonrpc: '2.0', id: call.id, result: { structuredContent: { from: 'other' } } }, other);
    frame.deliver({ jsonrpc: '2.0', id: call.id, result: { structuredContent: { from: 'host' } } });
    await expect(pending).resolves.toEqual({ structuredContent: { from: 'host' } });
  });

  it('numbers its requests from a random start, one apart', async () => {
    const starts = new Set<number>();
    for (let at = 0; at < 4; at += 1) {
      const frame = fakeHost(() => ({}));
      const bridge = createBridge(frame.host, frame.self as any);
      await bridge.callTool('cad_sync', { view: 'v' });
      await bridge.callTool('cad_sync', { view: 'v' });
      const [first, second] = frame.posted.filter(message => message.method === 'tools/call').map(message => message.id);
      expect(Number.isSafeInteger(first)).toBe(true);
      expect(second).toBe(first + 1);
      starts.add(first);
    }
    expect(starts.size).toBeGreaterThan(1);
  });

  it('cancels an aborted request with the host and rejects it', async () => {
    const frame = fakeHost(() => undefined);
    const bridge = createBridge(frame.host, frame.self as any);
    const abort = new AbortController();
    const pending = bridge.callTool('cad_sync', { view: 'v' }, { signal: abort.signal });
    abort.abort();
    await expect(pending).rejects.toThrow();
    const call = frame.posted.find(message => message.method === 'tools/call');
    expect(frame.posted).toContainEqual({ jsonrpc: '2.0', method: 'notifications/cancelled', params: { requestId: call.id } });
  });

  it('acknowledges teardown before the page cleans up, even when a cleanup throws', () => {
    const frame = fakeHost(() => undefined);
    const bridge = createBridge(frame.host, frame.self as any);
    const acknowledged = () => frame.posted.some(message => message.id === 7 && message.result);
    const seen: boolean[] = [];
    bridge.onTeardown(() => { seen.push(acknowledged()); throw new Error('cleanup failed'); });
    bridge.onTeardown(() => seen.push(acknowledged()));
    frame.deliver({ jsonrpc: '2.0', id: 7, method: 'ui/resource-teardown', params: {} });
    expect(frame.posted).toContainEqual({ jsonrpc: '2.0', id: 7, result: {} });
    expect(seen).toEqual([true, true]);
  });
});

describe('a view\'s one call each second', () => {
  function syncing(replies: Partial<SyncReply>[]) {
    const requests: SyncRequest[] = [];
    const replies_ = [...replies];
    const server = {
      sync: vi.fn(async (request: SyncRequest) => { requests.push(structuredClone(request)); return { requests: [], ...(replies_.shift() || {}) } as SyncReply; }),
    };
    return { server, requests };
  }

  it('answers the agent on its next sync, asks again at once after news, and otherwise once a second; nothing is held', async () => {
    vi.useFakeTimers();
    try {
      const launch = { protocol: 5, page: 'viewer' as const, model: '/p/b.step' };
      const { server, requests } = syncing([
        { requests: [{ seq: 1, type: 'show', launch }, { seq: 2, type: 'capture', requestId: 'c1' }] as ViewRequest[] },
        { requests: [{ seq: 3, type: 'capture', requestId: 'c2' }] as ViewRequest[] },
      ]);
      const shown: unknown[] = [];
      const captures = [new Blob([new Uint8Array([1, 2, 3])], { type: 'image/png' })];
      const stop = new AbortController();
      const sync = createViewSync(server, { id: 'v1', surface: 'tab', model: () => '/p/a.step' }, {
        show: next => shown.push(next.model),
        capture: async () => { const png = captures.shift(); if (!png) throw new Error('nothing to capture'); return png; },
        state: () => ({ model: '/p/a.step', selection: ['/p/a.step#bracket/f:bracket.extrude1.3'] }),
      });
      sync.run(stop.signal);
      await vi.advanceTimersByTimeAsync(0);
      // Each answer rides a sync after it was made, which comes at once, each in its own; then a second's pause.
      const answered = requests.flatMap(request => request.capture ?? []);
      expect(answered).toHaveLength(2);
      expect(answered).toEqual(expect.arrayContaining([
        { requestId: 'c1', png: encodeBase64(new Uint8Array([1, 2, 3])) }, { requestId: 'c2', error: 'nothing to capture' }]));
      const count = requests.length;
      await vi.advanceTimersByTimeAsync(SYNC_MS - 1);
      expect(requests).toHaveLength(count);
      await vi.advanceTimersByTimeAsync(1);
      expect(requests).toHaveLength(count + 1);
      // What the view shows goes up once, and again only when it changes; nothing is watched, so no events are asked.
      expect(requests.map(request => Boolean(request.state))).toEqual([true, ...requests.slice(1).map(() => false)]);
      expect(requests[0]).toMatchObject({ view: 'v1', surface: 'tab', model: '/p/a.step', state: { selection: ['/p/a.step#bracket/f:bracket.extrude1.3'] } });
      expect(requests.some(request => 'watch' in request || 'cursor' in request)).toBe(false);
      expect(shown).toEqual(['/p/b.step']);
      // A touch is said at once; the host's teardown is the last sync.
      sync.focus();
      await vi.advanceTimersByTimeAsync(0);
      expect(requests.at(-1)).toMatchObject({ focused: true });
      stop.abort();
      const last = requests.length;
      await vi.advanceTimersByTimeAsync(SYNC_MS * 3);
      expect(requests).toHaveLength(last);
    } finally { vi.useRealTimers(); }
  });

  it('an answer to a capture whose sync failed goes with the next', async () => {
    vi.useFakeTimers();
    try {
      const sent: SyncRequest[] = [];
      let failing = 1;
      const server = { sync: vi.fn(async (request: SyncRequest): Promise<SyncReply> => {
        sent.push(structuredClone(request));
        if (sent.length === 1) return { requests: [{ seq: 1, type: 'capture', requestId: 'c1' }] };
        if (request.capture && failing-- > 0) throw new Error('lost');
        return { requests: [] };
      }) };
      const stop = new AbortController();
      createViewSync(server, { id: 'v1', surface: 'tab', model: () => null }, {
        show: () => {}, capture: async () => new Blob([new Uint8Array([7])]), state: () => ({}),
      }).run(stop.signal);
      await vi.advanceTimersByTimeAsync(5_000);
      expect(sent.filter(request => request.capture).map(request => request.capture)).toEqual([
        { requestId: 'c1', png: encodeBase64(new Uint8Array([7])) }, { requestId: 'c1', png: encodeBase64(new Uint8Array([7])) }]);
      stop.abort();
    } finally { vi.useRealTimers(); }
  });

  // The host starts a thread's server once: if its process goes, every sync fails, and the view
  // says so rather than freeze on its last model; it says so again once a sync succeeds.
  it('says its server is gone once syncs keep failing, and back when one answers', async () => {
    vi.useFakeTimers();
    try {
      let down = true;
      const server = {
        sync: vi.fn(async () => { if (down) throw new Error('server gone'); return { requests: [] } as SyncReply; }),
      };
      const said: boolean[] = [];
      const stop = new AbortController();
      const sync = createViewSync(server, { id: 'v1', surface: 'tab', model: () => null }, {
        show: () => {}, capture: async () => new Blob(), state: () => ({}),
        connection: connected => said.push(connected),
      });
      // Every subscriber is told too, as every host's events port tells it.
      const heard: unknown[] = [];
      sync.subscribe({ documents: ['d1'] }, ({ event, data }) => { if (event === 'connection') heard.push(data.connected); });
      sync.run(stop.signal);
      // The backoff between failures doubles from a second: 1, 2, 4, 8 s.
      await vi.advanceTimersByTimeAsync(0);
      await vi.advanceTimersByTimeAsync(1_000);
      await vi.advanceTimersByTimeAsync(2_000);
      expect(server.sync).toHaveBeenCalledTimes(LOST_AFTER - 1);
      expect(said).toEqual([]);
      await vi.advanceTimersByTimeAsync(4_000);
      expect(said).toEqual([false]);
      down = false;
      await vi.advanceTimersByTimeAsync(8_000);
      expect(said).toEqual([false, true]);
      expect(heard).toEqual([false, true]);
      stop.abort();
    } finally { vi.useRealTimers(); }
  });

  // A server that answers, refusing the view (the host restarted it since the view opened), is not
  // gone: the view says what it said, never to quit and reopen the host (#729).
  it('says what the server answered when it refuses every sync', async () => {
    vi.useFakeTimers();
    try {
      const refusal = 'This CAD view was opened before CAD restarted: close it and open CAD again.';
      const server = { sync: vi.fn(async (): Promise<SyncReply> => { throw new ServerError(refusal); }) };
      const said: [boolean, string | undefined][] = [];
      const stop = new AbortController();
      createViewSync(server, { id: 'v1', surface: 'tab', model: () => null }, {
        show: () => {}, capture: async () => new Blob(), state: () => ({}),
        connection: (connected, refused) => said.push([connected, refused]),
      }).run(stop.signal);
      await vi.advanceTimersByTimeAsync(7_000);
      expect(said).toEqual([[false, refusal]]);
      stop.abort();
    } finally { vi.useRealTimers(); }
  });

  it('a subscriber that names nothing is watched as such: the engine\'s facts and the settings come back to it', async () => {
    vi.useFakeTimers();
    try {
      const engine = { event: 'engine', data: { instance: 'i1' } };
      const settings = { event: 'settings', data: { language: { locale: null } } };
      const asked: SyncRequest[] = [];
      const server = { sync: vi.fn(async (request: SyncRequest): Promise<SyncReply> => { asked.push(request);
        return { requests: [], events: asked.length === 1 ? [engine, settings] : [], cursor: 'c1' }; }) };
      const stop = new AbortController();
      const sync = createViewSync(server, { id: 'v1', surface: 'tab', model: () => null }, {
        show: () => {}, capture: async () => new Blob(), state: () => ({}), connection: () => {},
      });
      const heard: string[] = [];
      sync.subscribe({}, ({ event }) => heard.push(event));
      sync.run(stop.signal);
      await vi.advanceTimersByTimeAsync(0);
      expect(asked[0].watch).toEqual({ documents: [], places: [], exports: [] });
      expect(heard).toEqual(['engine', 'settings']);
      stop.abort();
    } finally { vi.useRealTimers(); }
  });

  it('hands each subscriber the engine\'s events of what it watches, once each change, over the one call', async () => {
    vi.useFakeTimers();
    try {
      const engine = { event: 'engine', data: { instance: 'i1', release: '0.12.0' } };
      const document = (id: string, version: string) => ({ event: 'document', data: { id, version, files: [] } });
      const home = { event: 'home', data: { place: 'recents', revision: 'r1' } };
      const answers: Partial<SyncReply>[] = [];
      const sent: SyncRequest[] = [];
      const server = { sync: vi.fn(async (request: SyncRequest): Promise<SyncReply> => {
        sent.push(structuredClone(request));
        return { requests: [], ...(answers.shift() ?? (request.watch ? { events: [], cursor: request.cursor ?? 'fresh' } : {})) };
      }) };
      const stop = new AbortController();
      const sync = createViewSync(server, { id: 'v1', surface: 'tab', model: () => null },
        { show() {}, capture: async () => new Blob(), state: () => ({}) });
      sync.run(stop.signal);
      await vi.advanceTimersByTimeAsync(0);
      expect(sent[0].watch).toBeUndefined();
      // A subscriber is heard at once: the next sync watches what it names, with no cursor, and its first events are
      // what each is now.
      const a: EngineEvent[] = [], b: EngineEvent[] = [];
      answers.push({ events: [engine, document('d1', 'v1')], cursor: 'c1' });
      const stopA = sync.subscribe({ documents: ['d1'] }, event => a.push(event));
      await vi.advanceTimersByTimeAsync(0);
      expect(sent.at(-1)).toMatchObject({ watch: { documents: ['d1'], places: [] } });
      expect(sent.at(-1)!.cursor).toBeUndefined();
      expect(a).toEqual([engine, document('d1', 'v1')]);
      // A second subscriber shares the call: what is known of what it watches comes at once, and what they watch
      // together is sent, with no cursor (the first's is for less); what the first heard is not heard again.
      answers.push({ events: [engine, document('d1', 'v1'), home], cursor: 'c2' });
      const stopB = sync.subscribe({ places: ['recents'] }, event => b.push(event));
      await vi.advanceTimersByTimeAsync(0);
      expect(sent.at(-1)).toMatchObject({ watch: { documents: ['d1'], places: ['recents'] } });
      expect(sent.at(-1)!.cursor).toBeUndefined();
      expect(b).toEqual([engine, home]);
      expect(a).toEqual([engine, document('d1', 'v1')]);
      // Then a second at a time, with the cursor, and a change goes to who watches it, once.
      answers.push({ events: [document('d1', 'v2')], cursor: 'c3' });
      await vi.advanceTimersByTimeAsync(SYNC_MS);
      expect(sent.at(-1)!.cursor).toBe('c2');
      expect(a.at(-1)).toEqual(document('d1', 'v2'));
      expect(b).toEqual([engine, home]);
      // A subscriber gone: what only it watched is no longer sent, and its events no longer heard.
      stopA();
      await vi.advanceTimersByTimeAsync(SYNC_MS);
      expect(sent.at(-1)!.watch).toEqual({ documents: [], places: ['recents'], exports: [] });
      stopB();
      await vi.advanceTimersByTimeAsync(SYNC_MS);
      expect(sent.at(-1)!.watch).toBeUndefined();
      // Watched again, a document is heard as it is then, even where nothing changed since a cursor of the same watch.
      const c: EngineEvent[] = [];
      answers.push({ events: [engine, document('d1', 'v2')], cursor: 'c9' });
      sync.subscribe({ documents: ['d1'] }, event => c.push(event));
      await vi.advanceTimersByTimeAsync(0);
      expect(sent.at(-1)!.cursor).toBeUndefined();
      expect(c).toEqual([engine, document('d1', 'v2')]);
      stop.abort();
    } finally { vi.useRealTimers(); }
  });
});

describe('a view\'s subscribers, as the engine answers them', () => {
  /** The engine's watcher, as the sync reaches it: a cursor for the same watch answers only changes since; none, what each is now. */
  function engine() {
    const version: Record<string, string> = { X: 'v1', Y: 'v1' };
    const jobs: Record<string, string> = { j1: 'running', j2: 'running' };
    const changed: { seq: number; event: EngineEvent }[] = [];
    const sent: SyncRequest[] = [];
    let seq = 0;
    const documentOf = (id: string): EngineEvent => ({ event: 'document', data: { id, version: version[id] } });
    const exportOf = (id: string): EngineEvent => ({ event: 'export', data: { id, state: jobs[id] } });
    return {
      sent,
      rebuild(id: string, next: string) { version[id] = next; changed.push({ seq: ++seq, event: documentOf(id) }); },
      job(id: string, state: string) { jobs[id] = state; changed.push({ seq: ++seq, event: exportOf(id) }); },
      sync: vi.fn(async (request: SyncRequest): Promise<SyncReply> => {
        sent.push(structuredClone(request));
        if (!request.watch) return { requests: [] };
        const { documents, places, exports } = request.watch;
        const watchError = [...documents.filter(id => !(id in version)).map(name => ({ kind: 'document', name, error: `no document ${name}` })),
          ...places.filter(place => place !== 'recents').map(name => ({ kind: 'place', name, error: `no place ${name}` }))];
        const good = documents.filter(id => id in version);
        const named = JSON.stringify([good, exports]);
        const [at, of] = (request.cursor ?? '').split('|');
        const events = request.cursor && of === named
          ? changed.filter(change => change.seq > Number(at) && ((change.event.event === 'document' && good.includes(String(change.event.data.id)))
            || (change.event.event === 'export' && exports.includes(String(change.event.data.id))))).map(change => change.event)
          : [{ event: 'engine', data: { release: 'r' } }, ...good.map(documentOf), ...exports.map(exportOf)];
        return { requests: [], events, cursor: `${seq}|${named}`, ...(watchError.length ? { watchError } : {}) };
      }),
    };
  }
  const versions = (events: SyncEvent[]) => events.filter(event => event.event === 'document').map(event => event.data.version);

  it('a subscriber that comes back to what was watched hears what it is now, then its next change', async () => {
    vi.useFakeTimers();
    try {
      const fake = engine();
      const stop = new AbortController();
      const sync = createViewSync(fake, { id: 'v', surface: 'tab', model: () => null }, { show() {}, capture: async () => new Blob(), state: () => ({}) });
      sync.run(stop.signal);
      const first: SyncEvent[] = [];
      const off = sync.subscribe({ documents: ['X'] }, event => first.push(event));
      await vi.advanceTimersByTimeAsync(SYNC_MS * 2);
      expect(versions(first)).toEqual(['v1']);
      off();  // the view goes home: nothing is watched
      await vi.advanceTimersByTimeAsync(SYNC_MS * 2);
      const second: SyncEvent[] = [];
      sync.subscribe({ documents: ['X'] }, event => second.push(event));  // and back to the same model
      await vi.advanceTimersByTimeAsync(SYNC_MS * 2);
      expect(versions(second)).toEqual(['v1']);
      fake.rebuild('X', 'v2');
      await vi.advanceTimersByTimeAsync(SYNC_MS * 2);
      expect(versions(second)).toEqual(['v1', 'v2']);
      stop.abort();
    } finally { vi.useRealTimers(); }
  });

  it('an export job is heard only by who names it; a name the engine refuses is told once to who named it, and no longer sent', async () => {
    vi.useFakeTimers();
    try {
      const fake = engine();
      const stop = new AbortController();
      const sync = createViewSync(fake, { id: 'v', surface: 'tab', model: () => null }, { show() {}, capture: async () => new Blob(), state: () => ({}) });
      sync.run(stop.signal);
      const exporting: SyncEvent[] = [], viewing: SyncEvent[] = [];
      sync.subscribe({ exports: ['j1'] }, event => exporting.push(event));
      sync.subscribe({ documents: ['X', 'gone'], places: ['nowhere'] }, event => viewing.push(event));
      await vi.advanceTimersByTimeAsync(SYNC_MS * 2);
      fake.job('j1', 'ready');
      fake.job('j2', 'ready');
      fake.rebuild('X', 'v2');
      await vi.advanceTimersByTimeAsync(SYNC_MS * 2);
      expect(exporting.filter(event => event.event === 'export').map(event => event.data)).toEqual([{ id: 'j1', state: 'running' }, { id: 'j1', state: 'ready' }]);
      expect(viewing.some(event => event.event === 'export')).toBe(false);
      // The good names are heard; each refused one is told once, and the sync stops sending it.
      expect(versions(viewing)).toEqual(['v1', 'v2']);
      expect(viewing.filter(event => event.event === 'refused').map(event => event.data)).toEqual([
        { kind: 'document', name: 'gone', error: 'no document gone' }, { kind: 'place', name: 'nowhere', error: 'no place nowhere' }]);
      expect(fake.sent.at(-1)!.watch).toEqual({ documents: ['X'], places: [], exports: ['j1'] });
      // Engine-wide events are everyone's.
      expect(exporting.some(event => event.event === 'engine') && viewing.some(event => event.event === 'engine')).toBe(true);
      stop.abort();
    } finally { vi.useRealTimers(); }
  });

  it('a capture answer whose syncs fail is sent again once, then as words, then let go: the sync and the agent\'s requests go on', async () => {
    vi.useFakeTimers();
    try {
      const sent: SyncRequest[] = [];
      let asked = 0;
      const shown: unknown[] = [];
      // A host that refuses every message carrying an answer, as one that caps a message refuses a large picture.
      const server = { sync: vi.fn(async (request: SyncRequest): Promise<SyncReply> => {
        sent.push(structuredClone(request));
        if (request.capture) throw new Error('message too large');
        if (asked++ === 0) return { requests: [{ seq: 1, type: 'capture', requestId: 'c1' }] };
        if (asked === 5) return { requests: [{ seq: 2, type: 'show', launch: { protocol: 10, page: 'viewer', model: '/p/b.step' } }] };
        return { requests: [] };
      }) };
      const stop = new AbortController();
      createViewSync(server, { id: 'v', surface: 'tab', model: () => null },
        { show: launch => shown.push(launch.model), capture: async () => new Blob([new Uint8Array([7])]), state: () => ({}) }).run(stop.signal);
      await vi.advanceTimersByTimeAsync(20_000);
      expect(sent.flatMap(request => request.capture ?? [])).toEqual([
        { requestId: 'c1', png: encodeBase64(new Uint8Array([7])) }, { requestId: 'c1', png: encodeBase64(new Uint8Array([7])) },
        { requestId: 'c1', error: UNSENT_PICTURE }]);
      expect(shown).toEqual(['/p/b.step']);
      expect(sent.at(-1)!.capture).toBeUndefined();
      stop.abort();
    } finally { vi.useRealTimers(); }
  });

  it('a launch read from a tool result carries its document from the result\'s UI-only metadata alone', () => {
    const read = { id: 'd1', kind: 'stl', name: 'a.stl', version: 'v', files: [], exports: [] };
    const launch = { protocol: 10, page: 'viewer', model: '/p/a.stl' };
    expect(readLaunch({ structuredContent: { launch }, _meta: { [DOCUMENT_META]: read } })).toEqual({ ...launch, document: read });
    expect(readLaunch({ structuredContent: { launch } })).toEqual(launch);
  });
});

describe('the page\'s own calls', () => {
  it('carry the app capability: cad_sync\'s as `app`', async () => {
    const calls: any[] = [];
    const server = createServer({ callTool: async (name, args) => { calls.push({ name, args }); return { structuredContent: {} }; } }, 'app-capability');
    expect(await server.sync({ view: 'v', surface: 'tab', model: null })).toEqual({ requests: [] });
    expect(calls).toEqual([{ name: 'cad_sync', args: { view: 'v', surface: 'tab', model: null, app: 'app-capability' } }]);
  });
});

describe('the fetch tunnel', () => {
  it('sends the request as cad_http and returns the reply as a Response', async () => {
    const calls: any[] = [];
    const server = createServer({
      callTool: async (name, args) => {
        calls.push({ name, args });
        return { structuredContent: { status: args.method === 'HEAD' ? 200 : 201, headers: { 'content-type': 'application/json', 'content-length': '11' }, body: encodeBase64(new TextEncoder().encode('{"ok":true}')) } };
      },
    }, 'app-capability');
    const tunnel = createTunnelFetch(server);
    const posted = await tunnel(`${TUNNEL_ORIGIN}/api/parts?x=1`, { method: 'POST', headers: { 'x-cad-viewer': '1' }, body: '{"a":1}' });
    expect(calls[0]).toMatchObject({ name: 'cad_http', args: { method: 'POST', url: `${TUNNEL_ORIGIN}/api/parts?x=1` } });
    expect(calls[0].args.headers['x-cad-viewer']).toBe('1');
    expect(calls[0].args.headers['x-cad-app']).toBe('app-capability');
    expect(new TextDecoder().decode(decodeBase64(calls[0].args.body))).toBe('{"a":1}');
    expect(posted.status).toBe(201);
    expect(await posted.json()).toEqual({ ok: true });
    const head = await tunnel(`${TUNNEL_ORIGIN}/api/local/files?path=a`, { method: 'HEAD' });
    expect([head.status, head.headers.get('content-length'), await head.text()]).toEqual([200, '11', '']);
  });

  it('inflates a body the server gzipped for the trip, and refuses an encoding it cannot read', async () => {
    const json = JSON.stringify({ entries: Array.from({ length: 200 }, (_, index) => ({ file: `parts/part-${index}.step` })) });
    const gzipped = new Uint8Array(await new Response(new Response(json).body!.pipeThrough(new CompressionStream('gzip'))).arrayBuffer());
    let encoding = 'gzip';
    const server = createServer({
      callTool: async () => ({ structuredContent: { status: 200, encoding, body: encodeBase64(gzipped),
        headers: { 'content-type': 'application/json', 'content-length': String(json.length) } } }),
    }, 'app-capability');
    const tunnel = createTunnelFetch(server);
    const reply = await tunnel(`${TUNNEL_ORIGIN}/api/documents`);
    expect([reply.headers.get('content-length'), await reply.text()]).toEqual([String(json.length), json]);
    encoding = 'br';
    await expect(tunnel(`${TUNNEL_ORIGIN}/api/documents`)).rejects.toThrow(TypeError);
  });

  it('turns a failed call into the TypeError fetch throws', async () => {
    const tunnel = createTunnelFetch(createServer({ callTool: async () => ({ isError: true, content: [{ type: 'text', text: 'not this thread' }] }) }, 'app-capability'));
    await expect(tunnel(`${TUNNEL_ORIGIN}/api/documents`)).rejects.toThrow(TypeError);
  });

  it('reads a body longer than one reply a part at a time, each within the bound and naming the body it continues, and hands over the whole', async () => {
    const bytes = pattern(3 * TUNNEL_REPLY_MAX_BYTES + 1000);
    const parted = servingInParts(bytes);
    const reply = await createTunnelFetch(parted.server)(`${TUNNEL_ORIGIN}/api/local/files?path=big.stl`);
    expect([reply.status, reply.headers.get('content-length'), reply.headers.get('content-range')]).toEqual([200, String(bytes.length), null]);
    expect(same(new Uint8Array(await reply.arrayBuffer()), bytes)).toBe(true);
    expect(parted.ranges).toEqual([0, 1, 2, 3].map(part => `bytes=${part * TUNNEL_REPLY_MAX_BYTES}-${Math.min(bytes.length, (part + 1) * TUNNEL_REPLY_MAX_BYTES) - 1}`));
    expect(Math.max(...parted.sizes)).toBe(TUNNEL_REPLY_MAX_BYTES);
    // Every part after the first names the body, which the server kept and cuts the part from.
    expect(parted.continues).toEqual([null, '"v1"', '"v1"', '"v1"']);
  }, PARTS_SECONDS * 1000);

  it('fails the read of a body that changed between its parts, or whose parts are out of place', async () => {
    const bytes = pattern(TUNNEL_REPLY_MAX_BYTES + 10);
    for (const parted of [
      servingInParts(bytes, { etag: first => (first ? '"rewritten"' : '"v1"') }),
      servingInParts(bytes, { offset: first => (first ? first + 1 : 0) }),
    ]) {
      const reply = await createTunnelFetch(parted.server)(`${TUNNEL_ORIGIN}/api/local/files?path=big.stl`);
      await expect(reply.arrayBuffer()).rejects.toThrow(TypeError);
    }
  }, PARTS_SECONDS * 1000);
});

describe('a document rewritten while the CAD app reads it in parts', () => {
  it('fails that read by its validator, and the page reads the version the engine then has', async () => {
    const DOC = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
    // The file at v1, rewritten (v2) after its first part went: each body is served by its own validator and version.
    const bodies = { v1: pattern(TUNNEL_REPLY_MAX_BYTES + 10), v2: pattern(TUNNEL_REPLY_MAX_BYTES + 99).map(byte => byte ^ 1) };
    let now: 'v1' | 'v2' = 'v1';
    let parts = 0;
    const json = (value: unknown) => ({ structuredContent: { status: 200, body: encodeBase64(new TextEncoder().encode(JSON.stringify(value))),
      headers: { 'content-type': 'application/json' } } });
    const server = createServer({
      callTool: async (_name, args: any) => {
        const url = new URL(args.url);
        // The document's read: its one file at the version it is now.
        if (url.pathname === `/api/documents/${DOC}`) {
          return json({ id: DOC, kind: 'xbf', name: 'doc.xbf', version: `d-${now}`, files: [{ name: 'doc.xbf', size: bodies[now].length, version: now }], exports: [] });
        }
        const asked = /^bytes=(\d+)-(\d+)$/.exec(args.headers.range)!;
        const first = Number(asked[1]);
        // The engine rewrites the file once its first part is on its way.
        if (parts++ === 1) now = 'v2';
        const bytes = bodies[now];
        const last = Math.min(bytes.length - 1, Number(asked[2]));
        return { structuredContent: { status: 206, body: encodeBase64(bytes.slice(first, last + 1)), headers: {
          'content-type': 'application/octet-stream', 'content-range': `bytes ${first}-${last}/${bytes.length}`,
          etag: `"ino-${bytes.length}-${now}"`, 'x-cad-version': now,
        } } };
      },
    }, 'app-capability');
    const documents = createEngineDocuments({ origin: TUNNEL_ORIGIN, fetch: createTunnelFetch(server) });
    const before = await documents.open(DOC);
    // Its parts of two bodies (its etag moved): refused as a file that moved, which its reader opens again.
    await expect(before.read('doc.xbf')).rejects.toMatchObject({ name: 'TypeError', code: 'cad-document-moved' });
    // Opened again, it is the version the engine has now, read whole.
    const after = await documents.open(DOC);
    expect(after.version).toBe('d-v2');
    const bytes = await after.read('doc.xbf');
    expect([bytes.length, same(bytes, bodies.v2)]).toEqual([bodies.v2.length, true]);
  }, PARTS_SECONDS * 1000);
});

// How long a read of a body in parts may take: megabytes through base64 each way, under jsdom's `atob` where Node has
// no `Uint8Array.fromBase64` (Node 22). About 1 s on a laptop, and 6 s on a 2-core CI runner, past vitest's 5 s.
const PARTS_SECONDS = 30;

/** `length` bytes that differ from part to part. */
function pattern(length: number) {
  return new Uint8Array(length).map((_, index) => (index * 7 + (index >> 12)) & 255);
}

function same(a: Uint8Array, b: Uint8Array) {
  if (a.length !== b.length) return false;
  for (let index = 0; index < a.length; index += 1) if (a[index] !== b[index]) return false;
  return true;
}

/**
 * A server that answers a ranged GET as `cad-mcp` does (`cad_server/mcp/tunnel.py`) for a body
 * longer than the range: its part (206). `etag` names the body a part is of, `offset` moves where
 * a part starts, and `alter` changes a part's bytes.
 */
function servingInParts(bytes: Uint8Array, {
  etag = (_first: number) => '"v1"', offset = (first: number) => first, alter = (part: Uint8Array, _first: number) => part,
} = {}) {
  const ranges: string[] = [];
  const continues: (string | null)[] = [];
  const sizes: number[] = [];
  const server = createServer({
    callTool: async (_name, args: any) => {
      ranges.push(args.headers.range);
      continues.push(args.headers['if-range'] ?? null);
      const asked = /^bytes=(\d+)-(\d+)$/.exec(args.headers.range)!;
      const first = offset(Number(asked[1]));
      const last = Math.min(bytes.length - 1, Number(asked[2]));
      const part = alter(bytes.slice(first, last + 1), first);
      sizes.push(part.length);
      return { structuredContent: { status: 206, body: encodeBase64(part), headers: {
        'content-type': 'application/octet-stream', 'content-length': String(part.length),
        'content-range': `bytes ${first}-${last}/${bytes.length}`, etag: etag(first),
      } } };
    },
  }, 'app-capability');
  return { server, ranges, continues, sizes };
}

describe('a Quick Edit in the chat', () => {
  const file = referencePart({ resource: { kind: 'workspace-file', path: '/project/parts/a.step' }, target: { kind: 'whole-resource' } }, 'file');
  const face = referencePart({ resource: { kind: 'workspace-file', path: '/project/parts/a.step' }, target: { kind: 'cad-selector', selectors: ['base/f:base.extrude1.2'] } }, 'face');
  const annotation = () => ({ id: 'annotation', kind: 'attachment' as const, name: 'a.annotation.json', label: 'Annotation', mimeType: 'application/json', about: ['file'],
    content: { then: () => { throw new Error('JSON bytes must not be read for handoff'); } }, path: Promise.resolve('/tmp/p/a-1.annotation.json') });
  // The snapshot packet, as a Quick Edit carries it: text inline in the message, never an image or a file.
  const PACKET = 'Snapshot JSON (`cad snapshot --job`):\n```json\n{"input":"/project/parts/a.step","jobs":[]}\n```';
  const snapshot = () => ({ id: 'snapshot', kind: 'attachment' as const, name: 'a-snapshot.json', mimeType: 'application/json', about: ['file'],
    content: new Blob(['{"input":"/project/parts/a.step","jobs":[]}'], { type: 'application/json' }), inlineText: Promise.resolve(PACKET) });
  const edit = (...parts: any[]) => createPromptContext([{ id: 'text', kind: 'text', text: 'Round it.' }, file, ...parts]);

  it('reaches what the host declared: a tab host queues whatever it declares, and messages only need text', () => {
    expect(chatReach({ message: { text: {} } })).toEqual({ queue: true, send: true });
    expect(chatReach({})).toEqual({ queue: true, send: false });
  });

  it('queues into the composer as one titled message and its annotation, keeping what it queued until the host clears it', async () => {
    const updates: any[] = [];
    let context: (value: any) => void = () => {};
    const port = createChatPromptContext({
      hostContext: {},
      onHostContext: listener => { context = listener; return () => {}; },
      request: async (method: string, params: any) => { updates.push({ method, params }); return {}; },
    } as any, { reach: { queue: true, send: false } });
    expect([port.getSnapshot().kind, port.send]).toEqual(['composer', undefined]);
    expect((await port.deliver(edit(face, annotation()))).status).toBe('added');
    const [text] = updates[0].params.content;
    expect(updates[0].params.content).toHaveLength(1);
    expect(updates[0].method).toBe('ui/update-model-context');
    expect(text).toEqual({ type: 'text', text: 'Round it.\n\nFile: /project/parts/a.step\nReferences:\n/project/parts/a.step#base/f:base.extrude1.2\nAnnotation: /tmp/p/a-1.annotation.json', _meta: { 'openai/title': 'Quick edit · a.step' } });
    await port.deliver(edit());
    expect(updates[1].params.content).toHaveLength(2);
    // The host cleared the context (the message went out): the next one starts afresh.
    context({ 'openai/modelContext': null });
    await port.deliver(edit());
    expect(updates[2].params.content).toHaveLength(1);
  });

  it('says to copy the prompt where a tab host does not take context, instead of the bare JSON-RPC error', async () => {
    const port = createChatPromptContext({
      hostContext: {}, onHostContext: () => () => {},
      request: async () => { throw new HostError('Method not found', -32601); },
    } as any, { reach: { queue: true, send: false } });
    const result = await port.deliver(edit());
    expect(result.status).toBe('failed');
    expect((result as { message: string }).message).toMatch(/Copy Prompt/);
  });

  it.each(['queue', 'send'])('delivers inline snapshot JSON through the real %s host port', async action => {
    const sent: any[] = [];
    const port = createChatPromptContext({ hostContext: {}, onHostContext: () => () => {},
      request: async (method: string, params: any) => { sent.push({ method, params }); return {}; },
    } as any, { reach: { queue: true, send: true } });
    const context = edit(face, snapshot());
    await (action === 'queue' ? port.deliver(context) : port.send!(context));
    expect(sent[0].method).toBe(action === 'queue' ? 'ui/update-model-context' : 'ui/message');
    expect(sent[0].params.content[0].text).toBe(`Round it.\n\nFile: /project/parts/a.step\nReferences:\n/project/parts/a.step#base/f:base.extrude1.2\n${PACKET}`);
    port.dispose();
  });

  it('sends a message into the chat, its snapshot packet as text even when the host supports images', async () => {
    const sent: any[] = [];
    let refuse = false;
    const bridge = {
      hostContext: {}, onHostContext: () => () => {},
      request: async (method: string, params: any) => {
        sent.push({ method, params });
        if (refuse && params.content.some((block: any) => block.type === 'image')) throw new HostError('Invalid MCP message params', -32602);
        return {};
      },
    } as any;
    const port = createChatPromptContext(bridge, { reach: { queue: false, send: true } });
    expect(port.getSnapshot().kind).toBe('unavailable');
    expect((await port.send!(edit(snapshot()))).status).toBe('sent');
    expect(sent[0].method).toBe('ui/message');
    expect(sent[0].params.role).toBe('user');
    expect(sent[0].params.content.map((block: any) => block.type)).toEqual(['text']);
    expect(sent[0].params.content[0].text).toBe(`Round it.\n\nFile: /project/parts/a.step\n${PACKET}`);
    refuse = true;
    expect((await port.send!(edit(snapshot()))).status).toBe('sent');
    expect(sent.at(-1).params.content).toEqual([{ type: 'text', text: `Round it.\n\nFile: /project/parts/a.step\n${PACKET}` }]);
  });
});

describe('the frame\'s clipboard', () => {
  it('starts a write of text still on its way inside the gesture, and takes the text when it arrives', async () => {
    const events: string[] = [];
    vi.stubGlobal('ClipboardItem', class { constructor(readonly items: Record<string, Promise<Blob>>) { events.push('item'); } });
    vi.stubGlobal('navigator', { clipboard: { write: async (items: any[]) => { events.push('write'); events.push(await (await items[0].items['text/plain']).text()); } } });
    try {
      let arrive!: (text: string) => void;
      const copied = frameClipboard.writeText(new Promise<string>(resolve => { arrive = resolve; }));
      expect(events).toEqual(['item', 'write']);
      arrive('File: /work/a.step');
      await copied;
      expect(events).toEqual(['item', 'write', 'File: /work/a.step']);
    } finally { vi.unstubAllGlobals(); }
  });

  it('copies by the page\'s copy command where the host grants the frame no clipboard, and fails only when that fails too', async () => {
    const details = ['File: /work/gear.step', 'Operation: loading geometry', 'Traceback (most recent call last):',
      ...Array.from({ length: 40 }, (_, line) => `  File "/work/gear.py", line ${line + 1}, in build`), 'ValueError: no teeth'].join('\n');
    // What the copy command would put on the clipboard: the selection in the focused field.
    const copied: string[] = [];
    const execCommand = vi.fn((command: string) => {
      const field = document.activeElement as HTMLTextAreaElement;
      copied.push(`${command}:${field.value.slice(field.selectionStart, field.selectionEnd)}`);
      return true;
    });
    Object.defineProperty(document, 'execCommand', { configurable: true, value: execCommand });
    const button = document.body.appendChild(document.createElement('button'));
    const refusing = { clipboard: { writeText: async () => { throw new DOMException('Write permission denied.', 'NotAllowedError'); } } };
    try {
      // Granted: the clipboard API, and nothing else.
      const written: string[] = [];
      vi.stubGlobal('navigator', { clipboard: { writeText: async (text: string) => { written.push(text); } } });
      await frameClipboard.writeText(details);
      expect([written, execCommand.mock.calls.length]).toEqual([[details], 0]);
      // Refused, or no clipboard API at all: the copy command takes the whole text, and leaves the
      // page as it was, its field gone and the focus back on the button pressed.
      vi.stubGlobal('navigator', refusing);
      button.focus();
      await frameClipboard.writeText(details);
      expect([copied, document.querySelector('textarea'), document.activeElement]).toEqual([[`copy:${details}`], null, button]);
      vi.stubGlobal('navigator', {});
      await frameClipboard.writeText('File: /work/a.step');
      await frameClipboard.writeText(Promise.resolve('File: /work/b.step'));
      expect(copied.slice(1)).toEqual(['copy:File: /work/a.step', 'copy:File: /work/b.step']);
      // Both refused: the copy fails, with the clipboard's refusal where there was one.
      execCommand.mockReturnValue(false);
      await expect(frameClipboard.writeText('File: /work/c.step')).rejects.toThrow('Copying is not available here.');
      vi.stubGlobal('navigator', refusing);
      await expect(frameClipboard.writeText('File: /work/c.step')).rejects.toThrow('Write permission denied.');
    } finally {
      vi.unstubAllGlobals();
      delete (document as { execCommand?: unknown }).execCommand;
      button.remove();
    }
  });
});
