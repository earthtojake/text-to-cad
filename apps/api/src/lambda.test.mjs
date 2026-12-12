// The function's entry (lambda.mjs): what it adds to the handler, whose own contract handler.test.mjs and
// feedback.test.mjs hold. An HTTP API's request in and its answer out, the origin secret, the country and address
// CloudFront gives, the three limits over a counter as the stage's table keeps one, feedback kept in a table and a
// bucket as the stage's are written, and robots.txt. PostHog and PyPI are this file's fetch; nothing reaches the
// network, and nothing here asks AWS (aws.mjs is the deployed function's alone).
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { feedbackStore } from './feedback.mjs';
import { answerOf, entry, envOf, keptOf, ORIGIN_SECRET, requestOf, SETTING_NAMES } from './lambda.mjs';
import { SETTINGS } from './posthog.mjs';

const SECRET = 'vouch';
const INSTALL = '8c347ec3-1342-4db5-a19a-491cbc8c59be';
const FEED_CACHE = 'public, s-maxage=300, stale-while-revalidate=60, stale-if-error=604800';
const PARAMETERS = { 'posthog-region': 'us', 'posthog-project-key': 'phc_test', 'posthog-personal-key': 'phx_test',
  'posthog-project-id': '1', 'origin-secret': SECRET };

const day = 24 * 60 * 60 * 1000;
const file = (filename, uploaded) => ({ filename, yanked: false, hashes: {}, 'upload-time': uploaded,
  url: `https://files.pythonhosted.org/${filename}` });
const INDEX = { meta: { 'api-version': '1.4' }, name: 'cadgen', versions: ['0.11.14', '0.12.3'], files: [
  file('cadgen-0.11.14-py3-none-any.whl', new Date(Date.now() - 30 * day).toISOString()),
  file('cadgen-0.12.3-py3-none-any.whl', new Date(Date.now() - day).toISOString()),
] };

const counterOf = () => {
  const counts = new Map();
  return { counts, async count(id, limit) {
    if ((counts.get(id) ?? 0) >= limit) return false;
    counts.set(id, (counts.get(id) ?? 0) + 1);
    return true;
  } };
};

/** The function over stand-ins: `services` answers what it fetches, by address; `sent` is every request it made. */
function made({ parameters = PARAMETERS, services = {}, counter = counterOf(), feedback } = {}) {
  const sent = [];
  const fetch = async (input, init) => {
    const request = new Request(input, init);
    sent.push({ url: request.url, method: request.method, body: request.method === 'POST' ? await request.clone().text() : null });
    const answer = services[request.url];
    return answer ? answer(request) : new Response('not stubbed', { status: 599 });
  };
  const handler = entry(async () => keptOf(envOf(parameters), { counter, salt: 'deploy-a', fetch, feedback }));
  // A request as the HTTP API hands CloudFront's to the function (payload 2.0).
  const ask = (path, { address = '203.0.113.7', country = 'DE', body, method, headers = {}, secret = SECRET } = {}) => handler({
    version: '2.0', rawPath: path, rawQueryString: '',
    headers: { host: 'abc.execute-api.us-east-2.amazonaws.com', ...(secret ? { [ORIGIN_SECRET]: secret } : {}),
      ...(address ? { 'cloudfront-viewer-address': `${address}:46532` } : {}),
      ...(country ? { 'cloudfront-viewer-country': country } : {}),
      ...(body === undefined ? {} : { 'content-type': 'application/json' }), ...headers },
    requestContext: { http: { method: method ?? (body === undefined ? 'GET' : 'POST'), path, sourceIp: '198.51.100.99' } },
    ...(body === undefined ? {} : { body: JSON.stringify(body), isBase64Encoded: false }),
  });
  return { ask, sent, counter };
}
const said = answer => [answer.statusCode, answer.body ? JSON.parse(answer.body) : null];

test('answers the feed from PyPI, the notices and its health, with the handler for every /v1 path', async () => {
  const { ask } = made({ services: {
    'https://pypi.org/simple/cadgen/': () => Response.json(INDEX),
    'https://us.posthog.com/api/projects/1/': () => Response.json({ api_token: 'phc_test' }),
  } });
  const releases = await ask('/v1/releases');
  assert.deepEqual(releases, { statusCode: 200, headers: { 'cache-control': FEED_CACHE, 'content-type': 'application/json' },
    body: '{"latest":"0.12.3","lines":{"0":"0.12.3"}}', isBase64Encoded: false });
  assert.deepEqual(said(await ask('/v1/versions/')), [200, { latest: '0.11.14' }]);
  const notices = await ask('/v1/notices');
  assert.deepEqual([notices.headers['cache-control'], notices.body], [FEED_CACHE, '{"notices":[]}']);
  const health = await ask('/v1/health');
  assert.deepEqual([health.statusCode, health.headers['cache-control'], health.body], [200, 'no-store', '{"ok":true}']);
  for (const path of ['/v1/nothing', '/']) {
    assert.deepEqual(await ask(path), { statusCode: 404, headers: { 'cache-control': 'no-store', 'content-type': 'application/json' },
      body: '{"error":"not found"}', isBase64Encoded: false });
  }
  // A feed is a GET's alone, as the handler has it.
  assert.equal((await ask('/v1/releases', { method: 'HEAD' })).statusCode, 404);
});

test('serves robots.txt as it is, the one file that is no /v1 path', async () => {
  const { ask } = made();
  const robots = await ask('/robots.txt');
  assert.deepEqual(robots, { statusCode: 200, headers: { 'cache-control': 'public, max-age=0, must-revalidate', 'content-type': 'text/plain' },
    body: readFileSync(new URL('../public/robots.txt', import.meta.url), 'utf8'), isBase64Encoded: false });
  assert.equal(robots.body, 'User-agent: *\nDisallow: /\n');
  assert.equal((await ask('/robots.txt', { body: {} })).statusCode, 404);
});

test('answers only what came through CloudFront: a request without the origin secret is refused on every path', async () => {
  const { ask, sent } = made({ services: { 'https://pypi.org/simple/cadgen/': () => Response.json(INDEX) } });
  for (const [path, options] of [['/v1/releases', {}], ['/v1/health', {}], ['/robots.txt', {}], ['/v1/forget', { body: { install: INSTALL } }]]) {
    for (const secret of [null, 'another']) {
      assert.deepEqual(said(await ask(path, { ...options, secret })), [403, { error: 'not through this address' }], path);
    }
  }
  assert.deepEqual(sent, []);
  // With no secret set, nothing is answered: a stage is never open by a missing setting.
  const open = made({ parameters: { ...PARAMETERS, 'origin-secret': '' } });
  assert.deepEqual(said(await open.ask('/v1/notices')), [503, { error: 'not ready' }]);
  assert.deepEqual(said(await open.ask('/v1/notices', { secret: null })), [503, { error: 'not ready' }]);
});

test('reads its settings once an instance, and again after a read that failed', async () => {
  let reads = 0;
  const handler = entry(async () => {
    reads += 1;
    if (reads === 1) throw Object.assign(new Error('the path names a secret'), { name: 'AccessDeniedException' });
    return keptOf(envOf(PARAMETERS), { fetch: async () => new Response('', { status: 599 }) });
  });
  const event = { rawPath: '/v1/notices', headers: { [ORIGIN_SECRET]: SECRET }, requestContext: { http: { method: 'GET' } } };
  const logged = [];
  const error = console.error;
  console.error = (...line) => logged.push(line.join(' '));
  try {
    assert.deepEqual(said(await handler(event)), [503, { error: 'not ready' }]);
  } finally {
    console.error = error;
  }
  assert.deepEqual(logged, ['the settings could not be read: AccessDeniedException']);
  assert.equal((await handler(event)).statusCode, 200);
  assert.equal((await handler(event)).statusCode, 200);
  assert.equal(reads, 2);
});

test('its settings are the stage\'s parameters by name; health names a PostHog setting that is missing', async () => {
  assert.deepEqual(Object.values(SETTING_NAMES), [...SETTINGS, 'CAD_HELD_RELEASES', 'CAD_NOTICES', 'ORIGIN_SECRET']);
  assert.deepEqual(envOf({ 'posthog-region': 'eu', notices: '[]', unknown: 'x', 'held-releases': '' }), { POSTHOG_REGION: 'eu', CAD_NOTICES: '[]' });
  const { ask } = made({ parameters: { 'origin-secret': SECRET, 'posthog-region': 'us' } });
  assert.deepEqual(said(await ask('/v1/health')), [503, { ok: false, missing: ['POSTHOG_PROJECT_KEY', 'POSTHOG_PERSONAL_KEY', 'POSTHOG_PROJECT_ID'] }]);
});

test('holds back the releases its settings name, and posts the notices they carry', async () => {
  const notice = { id: 'move', below: '0.12.0', text: 'The project moved.', url: 'https://texttocad.dev/docs/install' };
  const { ask } = made({ parameters: { ...PARAMETERS, 'held-releases': '0.12.3', notices: JSON.stringify([notice]) },
    services: { 'https://pypi.org/simple/cadgen/': () => Response.json(INDEX) } });
  assert.deepEqual(said(await ask('/v1/releases')), [200, { latest: '0.11.14', lines: { 0: '0.11.14' } }]);
  assert.deepEqual(said(await ask('/v1/notices')), [200, { notices: [notice] }]);
});

test('passes a batch on with the country CloudFront places the request in, and none where it cannot', async () => {
  const { ask, sent } = made({ services: { 'https://us.i.posthog.com/batch/': () => new Response('{}') } });
  const batch = { schema: 3, install: INSTALL, session: '0b1e6f1a-6a52-4c39-9d43-2f5e0f0b9d11', process: 'app', version: '0.8.0',
    channel: 'claude-directory', platform: 'darwin', arch: 'arm64', client: { name: 'codex-mcp-client', version: '0.159.0' },
    presentation: 'tabs', events: [{ name: 'view', calls: 7 }] };
  for (const [country, placed] of [['DE', 'DE'], ['XX', undefined], ['ZZ', undefined], [null, undefined], ['T1', undefined]]) {
    sent.length = 0;
    const answered = await ask('/v1/events', { body: batch, country });
    assert.deepEqual(answered, { statusCode: 204, headers: { 'cache-control': 'no-store' }, body: '', isBase64Encoded: false });
    const [capture] = sent;
    assert.equal(capture.url, 'https://us.i.posthog.com/batch/');
    const { batch: events } = JSON.parse(capture.body);
    assert.deepEqual(events.map(event => event.properties.country), [placed]);
    assert.ok(!capture.body.includes('203.0.113.7') && !capture.body.includes('198.51.100.99'));
  }
  // No browser posts here, and only JSON is read: the handler's refusals, through the function.
  assert.deepEqual(said(await ask('/v1/events', { body: batch, headers: { origin: 'https://evil.example' } })), [403, { error: 'not from a browser' }]);
  assert.deepEqual(said(await ask('/v1/events', { body: batch, headers: { 'content-type': 'text/plain' } })), [415, { error: 'the body must be application/json' }]);
});

test('lets an address, and an install id from anywhere, ask to forget once a minute: then 429, wait 60 seconds', async () => {
  const { ask, sent, counter } = made({ services: { 'https://us.posthog.com/api/projects/1/persons/bulk_delete/': () => new Response('{}') } });
  const forget = (install, address) => ask('/v1/forget', { body: { install }, address });
  assert.equal((await forget(INSTALL, '198.51.100.1')).statusCode, 204);
  const refused = await forget(INSTALL, '198.51.100.1');
  assert.deepEqual([refused.statusCode, refused.headers['retry-after'], refused.body], [429, '60', '{"error":"too many requests"}']);
  // The same id from another address is refused too; another id from a third address is not.
  assert.equal((await forget(INSTALL, '198.51.100.2')).statusCode, 429);
  assert.equal((await forget('6f0c6a52-3a1e-4f43-9a7e-1d2b3c4d5e6f', '198.51.100.3')).statusCode, 204);
  assert.equal(sent.filter(request => request.url.endsWith('/bulk_delete/')).length, 2);
  // What is counted names no address and no install id.
  for (const id of counter.counts.keys()) assert.ok(!id.includes('198.51') && !id.includes(INSTALL.slice(0, 8)), id);
  // The address is CloudFront's to say: the HTTP API's own (`sourceIp`, CloudFront's) and x-forwarded-for are not read.
  assert.equal((await ask('/v1/forget', { body: { install: '7a1d7b63-4b2f-4a54-8b8f-2e3c4d5e6f70' }, address: null,
    headers: { 'x-forwarded-for': '198.51.100.1' } })).statusCode, 204);
});

test('lets an address report 30 failed installs a minute, then answers 429', async () => {
  const { ask } = made({ services: { 'https://us.i.posthog.com/batch/': () => new Response('{}') } });
  const report = { schema: 1, run: '3b1f0c52-7a2e-4d0b-9c1e-5f6a7b8c9d0e', at: 1_795_000_000, stage: 'cad', outcome: 'failed', code: 2,
    platform: 'linux', arch: 'x86_64', by: 'person', uv: '0.9.7' };
  for (let i = 0; i < 30; i += 1) assert.equal((await ask('/v1/install', { body: report, address: '192.0.2.9' })).statusCode, 204);
  const refused = await ask('/v1/install', { body: report, address: '192.0.2.9' });
  assert.deepEqual([refused.statusCode, refused.headers['retry-after']], [429, '60']);
  assert.equal((await ask('/v1/install', { body: report, address: '192.0.2.10' })).statusCode, 204);
  // A report and a deletion are counted apart: the address that used its reports may still ask to forget.
  assert.notEqual((await ask('/v1/forget', { body: { install: INSTALL }, address: '192.0.2.9' })).statusCode, 429);
});

test("a limit that could not be counted is the handler's 500, logged by the error's name alone", async () => {
  const { ask } = made({ counter: { async count() { throw Object.assign(new Error('table arn'), { name: 'ProvisionedThroughputExceededException' }); } } });
  const logged = [];
  const error = console.error;
  console.error = (...line) => logged.push(line.join(' '));
  try {
    assert.deepEqual(await ask('/v1/forget', { body: { install: INSTALL } }), { statusCode: 500,
      headers: { 'cache-control': 'no-store', 'content-type': 'application/json' }, body: '{"error":"internal error"}', isBase64Encoded: false });
  } finally {
    console.error = error;
  }
  assert.deepEqual(logged, ['telemetry request failed: ProvisionedThroughputExceededException']);
  assert.equal((await ask('/v1/notices')).statusCode, 200);
});

test("an HTTP API's request is the handler's Request, its body as it was sent; a Response is the function's answer", async () => {
  const request = requestOf({ rawPath: '/v1/events', rawQueryString: 'a=1', headers: { 'content-type': 'application/json', 'bad name': 'x' },
    requestContext: { http: { method: 'post' } }, body: Buffer.from('{"a":"é"}').toString('base64'), isBase64Encoded: true });
  assert.deepEqual([request.method, request.url, request.headers.get('content-type'), await request.text()],
    ['POST', 'https://api.texttocad.dev/v1/events?a=1', 'application/json', '{"a":"é"}']);
  // A path that begins with two slashes is a path still, never another host's address.
  assert.equal(requestOf({ rawPath: '//evil.example/v1/health' }).url, 'https://api.texttocad.dev/evil.example/v1/health');
  assert.equal(requestOf({}).url, 'https://api.texttocad.dev/');
  assert.deepEqual(await answerOf(new Response('{"a":1}', { status: 503, headers: { 'retry-after': '3600', 'content-type': 'application/json' } })),
    { statusCode: 503, headers: { 'content-type': 'application/json', 'retry-after': '3600' }, body: '{"a":1}', isBase64Encoded: false });
});

// The stage's feedback table and bucket as aws.mjs writes them: an item by its id, an object by its key with its type.
const keptFeedback = () => {
  const items = new Map();
  const objects = new Map();
  const table = { async put(item) { items.set(item.id, item); } };
  const bucket = { async put(key, bytes, type) { objects.set(key, { bytes: new Uint8Array(bytes), type }); },
    async delete(keys) { for (const key of keys) objects.delete(key); } };
  return { items, objects, store: feedbackStore(table, bucket) };
};
const BUG = {
  schema: 1, kind: 'bug', message: 'The part vanished when I turned on Clip.', email: 'someone@example.com', source: 'viewer',
  version: '0.11.24', platform: 'linux', app: 'codex', language: 'en',
  alert: { title: 'Could not draw the model', details: 'TypeError: x is undefined', file: 'bracket.step' },
};

test('keeps feedback as one item under the id it answers, with the country CloudFront gives and status new, and no address', async () => {
  const kept = keptFeedback();
  const { ask } = made({ feedback: kept.store });
  const answer = await ask('/v1/feedback', { body: BUG, address: '203.0.113.20', country: 'NZ' });
  assert.equal(answer.statusCode, 201);
  const { id } = JSON.parse(answer.body);
  const item = kept.items.get(id);
  assert.deepEqual({ ...item, created_at: undefined }, {
    id, created_at: undefined, kind: 'bug', message: BUG.message, email: 'someone@example.com', source: 'viewer',
    version: '0.11.24', platform: 'linux', app: 'codex', language: 'en', alert: JSON.stringify(BUG.alert),
    screenshots: null, country: 'NZ', status: 'new',
  });
  assert.ok(Date.parse(item.created_at) > Date.now() - 60_000);
  assert.ok(!JSON.stringify(item).includes('203.0.113.20') && !JSON.stringify(item).includes('198.51.100.99'));
});

test('keeps a screenshot as an object of the bucket, its type with it, which the item names', async () => {
  // A whole PNG of one pixel, as a canvas writes it.
  const png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
  const bytes = Uint8Array.from(Buffer.from(png, 'base64'));
  const kept = keptFeedback();
  const { ask } = made({ feedback: kept.store });
  const answer = await ask('/v1/feedback', { body: { ...BUG, screenshots: [{ type: 'image/png', data: png }] } });
  assert.equal(answer.statusCode, 201);
  const { id } = JSON.parse(answer.body);
  assert.deepEqual(kept.objects.get(`${id}/1.png`), { bytes, type: 'image/png' });
  assert.deepEqual(JSON.parse(kept.items.get(id).screenshots), [{ key: `${id}/1.png`, type: 'image/png', size: bytes.length }]);
});

test("keeps a bug sent from the error card alone, its message null; refuses a browser, keeping nothing", async () => {
  const kept = keptFeedback();
  const { ask } = made({ feedback: kept.store });
  const answer = await ask('/v1/feedback', { body: { ...BUG, message: undefined } });
  assert.equal(answer.statusCode, 201);
  const item = kept.items.get(JSON.parse(answer.body).id);
  assert.deepEqual([item.message, item.alert], [null, JSON.stringify(BUG.alert)]);
  const page = await ask('/v1/feedback', { body: BUG, headers: { origin: 'https://texttocad.dev' } });
  assert.deepEqual([...said(page), page.headers['access-control-allow-origin']], [403, { error: 'not from a browser' }, undefined]);
  assert.equal(kept.items.size, 1);
});

test('lets an address send five reports a minute, then answers 429, wait 60 seconds; with no table, 503', async () => {
  const kept = keptFeedback();
  const { ask } = made({ feedback: kept.store });
  for (let i = 0; i < 5; i += 1) assert.equal((await ask('/v1/feedback', { body: BUG, address: '192.0.2.40' })).statusCode, 201);
  const refused = await ask('/v1/feedback', { body: BUG, address: '192.0.2.40' });
  assert.deepEqual([refused.statusCode, refused.headers['retry-after']], [429, '60']);
  assert.equal((await ask('/v1/feedback', { body: BUG, address: '192.0.2.41' })).statusCode, 201);
  assert.equal(kept.items.size, 6);
  // A stage with no table for it keeps nothing, and says so; the form keeps the report for the person to send again.
  const error = console.error;
  console.error = () => {};
  try {
    assert.deepEqual(said(await made().ask('/v1/feedback', { body: BUG })), [503, { error: 'feedback not stored' }]);
  } finally {
    console.error = error;
  }
});
