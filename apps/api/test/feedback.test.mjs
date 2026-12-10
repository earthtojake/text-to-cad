// POST /v1/feedback through the Worker's entry (src/worker.mjs) in workerd, into the D1 database wrangler.jsonc binds,
// local and in memory, its tables made by migrations/ as `Deploy API` makes them: what the handler's own tests
// (src/feedback.test.mjs) hold over a database in memory, here over D1 itself.
import { applyD1Migrations } from 'cloudflare:test';
import { env, exports } from 'cloudflare:workers';
import { beforeAll, describe, expect, it } from 'vitest';

const ORIGIN = 'https://api.texttocad.dev';
const BUG = {
  schema: 1, kind: 'bug', message: 'The part vanished when I turned on Clip.', email: 'someone@example.com', source: 'viewer',
  version: '0.11.24', platform: 'linux', app: 'codex', language: 'en',
  alert: { title: 'Could not draw the model', details: 'TypeError: x is undefined', file: 'bracket.step' },
};

const send = (body, { address = '203.0.113.20', country = 'NZ', headers = {} } = {}) => exports.default.fetch(new Request(
  `${ORIGIN}/v1/feedback`,
  { method: 'POST', body: JSON.stringify(body), headers: { 'content-type': 'application/json', 'cf-connecting-ip': address, ...headers },
    cf: { country } },
));

beforeAll(() => applyD1Migrations(env.FEEDBACK_DB, env.FEEDBACK_MIGRATIONS));

describe('feedback, kept in D1', () => {
  it('is one row under the id it answers, with the country and status new, and no address', async () => {
    const reply = await send(BUG);
    expect(reply.status).toBe(201);
    const { id } = await reply.json();
    const row = await env.FEEDBACK_DB.prepare('SELECT * FROM feedback WHERE id = ?').bind(id).first();
    expect({ ...row, created_at: undefined }).toEqual({
      id, created_at: undefined, kind: 'bug', message: BUG.message, email: 'someone@example.com', source: 'viewer',
      version: '0.11.24', platform: 'linux', app: 'codex', language: 'en', page: null, alert: JSON.stringify(BUG.alert),
      country: 'NZ', status: 'new',
    });
    expect(Date.parse(row.created_at)).toBeGreaterThan(Date.now() - 60_000);
    expect(JSON.stringify(row)).not.toContain('203.0.113.20');
  });

  it("answers the docs site's preflight and post with CORS, and keeps nothing from a bot's or another page's", async () => {
    const site = 'https://www.texttocad.dev';
    const preflight = await exports.default.fetch(new Request(`${ORIGIN}/v1/feedback`, { method: 'OPTIONS',
      headers: { origin: site, 'access-control-request-method': 'POST', 'access-control-request-headers': 'content-type' } }));
    expect([preflight.status, preflight.headers.get('access-control-allow-origin'), preflight.headers.get('access-control-allow-methods')])
      .toEqual([204, site, 'POST']);
    const idea = { schema: 1, kind: 'idea', message: 'Plugin request: Zed', source: 'docs', page: '/docs/install', website: '' };
    const kept = await send(idea, { address: '203.0.113.21', headers: { origin: site } });
    expect([kept.status, kept.headers.get('access-control-allow-origin')]).toEqual([201, site]);
    const before = await env.FEEDBACK_DB.prepare('SELECT COUNT(*) AS n FROM feedback').first('n');
    expect((await send({ ...idea, website: 'spam' }, { address: '203.0.113.22' })).status).toBe(201);
    expect((await send(idea, { address: '203.0.113.23', headers: { origin: 'https://example.com' } })).status).toBe(403);
    expect(await env.FEEDBACK_DB.prepare('SELECT COUNT(*) AS n FROM feedback').first('n')).toBe(before);
  });

  it('lets an address send five a minute, then answers 429, wait 60 seconds', async () => {
    for (let i = 0; i < 5; i += 1) expect((await send(BUG, { address: '192.0.2.40' })).status).toBe(201);
    const refused = await send(BUG, { address: '192.0.2.40' });
    expect([refused.status, refused.headers.get('retry-after')]).toEqual([429, '60']);
    expect((await send(BUG, { address: '192.0.2.41' })).status).toBe(201);
  });
});
