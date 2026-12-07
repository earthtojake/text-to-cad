// The Worker's entry (src/worker.mjs) in workerd, with wrangler.jsonc's bindings: what it adds to the handler, whose
// own contract src/handler.test.mjs holds. PostHog and PyPI are this file's fetch; nothing reaches the network.
import { env, exports } from 'cloudflare:workers';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';

import { FRESH_SECONDS, throughCache } from '../src/cache.mjs';

const ORIGIN = 'https://api.texttocad.dev';
const INSTALL = '8c347ec3-1342-4db5-a19a-491cbc8c59be';
const FEED_CACHE = 'public, s-maxage=300, stale-while-revalidate=60, stale-if-error=604800';

// What the services answer, by the address asked, and every request they were sent.
const sent = [];
let services = {};
let spy;
beforeAll(() => {
  spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const request = new Request(input, init);
    sent.push({ url: request.url, method: request.method, body: request.method === 'POST' ? await request.clone().text() : null });
    const answer = services[request.url];
    return answer ? answer(request) : new Response('not stubbed', { status: 599 });
  });
});
afterAll(() => spy.mockRestore());

const day = 24 * 60 * 60 * 1000;
const file = (filename, uploaded) => ({ filename, yanked: false, hashes: {}, 'upload-time': uploaded,
  url: `https://files.pythonhosted.org/${filename}` });
const INDEX = { meta: { 'api-version': '1.4' }, name: 'cadgen', versions: ['0.11.14', '0.12.3'], files: [
  file('cadgen-0.11.14-py3-none-any.whl', new Date(Date.now() - 30 * day).toISOString()),
  file('cadgen-0.12.3-py3-none-any.whl', new Date(Date.now() - day).toISOString()),
] };

const ask = (path, { address = '203.0.113.7', country = 'DE', body, ...init } = {}) => exports.default.fetch(new Request(`${ORIGIN}${path}`, {
  ...init,
  ...(body === undefined ? {} : { method: 'POST', body: JSON.stringify(body) }),
  headers: { ...(body === undefined ? {} : { 'content-type': 'application/json' }), 'cf-connecting-ip': address, ...init.headers },
  cf: { country },
}));

describe('the API Worker', () => {
  it('answers the feed from PyPI, the notices and its health, with the handler for every /v1 path', async () => {
    services = {
      'https://pypi.org/simple/cadgen/': () => Response.json(INDEX),
      'https://us.posthog.com/api/projects/1/': () => Response.json({ api_token: 'phc_test' }),
    };
    const releases = await ask('/v1/releases');
    expect([releases.status, releases.headers.get('cache-control')]).toEqual([200, FEED_CACHE]);
    expect(await releases.json()).toEqual({ latest: '0.12.3', lines: { 0: '0.12.3' } });
    expect(await (await ask('/v1/versions/')).json()).toEqual({ latest: '0.11.14' });
    expect(await (await ask('/v1/notices')).json()).toEqual({ notices: [] });
    const health = await ask('/v1/health');
    expect([health.status, await health.json()]).toEqual([200, { ok: true }]);
    const nothing = await ask('/v1/nothing');
    expect([nothing.status, await nothing.json()]).toEqual([404, { error: 'not found' }]);
  });

  it("passes a batch on with the country Cloudflare places the request in, and none where it cannot", async () => {
    services = { 'https://us.i.posthog.com/batch/': () => new Response('{}') };
    const batch = { schema: 3, install: INSTALL, session: '0b1e6f1a-6a52-4c39-9d43-2f5e0f0b9d11', process: 'app', version: '0.8.0',
      channel: 'claude-directory', platform: 'darwin', arch: 'arm64', client: { name: 'codex-mcp-client', version: '0.159.0' },
      presentation: 'tabs', events: [{ name: 'view', calls: 7 }] };
    for (const [country, placed] of [['DE', 'DE'], ['XX', undefined], ['T1', undefined]]) {
      sent.length = 0;
      expect((await ask('/v1/events', { body: batch, country })).status).toBe(204);
      const [capture] = sent;
      expect(capture.url).toBe('https://us.i.posthog.com/batch/');
      const { batch: events } = JSON.parse(capture.body);
      expect(events.map(event => event.properties.country)).toEqual([placed]);
      expect(capture.body).not.toContain('203.0.113.7');
    }
  });

  it('lets an address, and an install id from anywhere, ask to forget once a minute: then 429, wait 60 seconds', async () => {
    services = { 'https://us.posthog.com/api/projects/1/persons/bulk_delete/': () => new Response('{}') };
    const forget = (install, address) => ask('/v1/forget', { body: { install }, address });
    expect((await forget(INSTALL, '198.51.100.1')).status).toBe(204);
    const refused = await forget(INSTALL, '198.51.100.1');
    expect([refused.status, refused.headers.get('retry-after'), await refused.json()]).toEqual([429, '60', { error: 'too many requests' }]);
    // The same id from another address is refused too; another id from a third address is not.
    expect((await forget(INSTALL, '198.51.100.2')).status).toBe(429);
    expect((await forget('6f0c6a52-3a1e-4f43-9a7e-1d2b3c4d5e6f', '198.51.100.3')).status).toBe(204);
    expect(sent.filter(request => request.url.endsWith('/bulk_delete/'))).toHaveLength(2);
  });

  it('lets an address report 30 failed installs a minute, then answers 429', async () => {
    services = { 'https://us.i.posthog.com/batch/': () => new Response('{}') };
    const report = { schema: 1, run: '3b1f0c52-7a2e-4d0b-9c1e-5f6a7b8c9d0e', at: 1_795_000_000, stage: 'cad', outcome: 'failed', code: 2,
      platform: 'linux', arch: 'x86_64', by: 'person', uv: '0.9.7' };
    for (let i = 0; i < 30; i += 1) expect((await ask('/v1/install', { body: report, address: '192.0.2.9' })).status).toBe(204);
    const refused = await ask('/v1/install', { body: report, address: '192.0.2.9' });
    expect([refused.status, refused.headers.get('retry-after')]).toEqual([429, '60']);
    expect((await ask('/v1/install', { body: report, address: '192.0.2.10' })).status).toBe(204);
  });
});

describe("the feed's cache at each location", () => {
  const feed = latest => () => Promise.resolve(new Response(JSON.stringify({ latest }), {
    headers: { 'cache-control': FEED_CACHE, 'content-type': 'application/json' } }));
  const failing = () => Promise.resolve(new Response('{"error":"no version feed"}', { status: 503, headers: { 'cache-control': 'no-store' } }));

  it('keeps an answer five minutes, serves it on while the feed fails, and keeps each version of the Worker apart', async () => {
    let at = Date.now();
    const waits = [];
    const options = version => ({ cache: caches.default, version, now: () => at, waitUntil: promise => waits.push(promise) });
    const request = new Request(`${ORIGIN}/v1/releases`);
    const read = async (answer, version = 'a') => {
      const reply = await throughCache(request, answer, options(version));
      await Promise.all(waits);
      return [reply.status, reply.headers.get('cache-control'), await reply.text()];
    };
    expect(await read(feed('0.12.3'))).toEqual([200, FEED_CACHE, '{"latest":"0.12.3"}']);
    // Fresh: the kept answer, the handler not asked.
    const asked = vi.fn(feed('0.12.4'));
    at += (FRESH_SECONDS - 1) * 1000;
    expect(await read(asked)).toEqual([200, FEED_CACHE, '{"latest":"0.12.3"}']);
    expect(asked).not.toHaveBeenCalled();
    // Past five minutes the handler is asked; while it has no feed, the kept answer is served on.
    at += 2000;
    expect(await read(failing)).toEqual([200, FEED_CACHE, '{"latest":"0.12.3"}']);
    expect(await read(asked)).toEqual([200, FEED_CACHE, '{"latest":"0.12.4"}']);
    // Another version of the Worker keeps nothing of this one's.
    expect((await read(failing, 'b'))[0]).toBe(503);
  });
});
