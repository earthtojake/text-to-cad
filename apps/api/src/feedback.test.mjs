// POST /v1/feedback through the handler (handler.mjs), over a database of its own in memory that answers as D1 does:
// what is kept, what is refused, the limit, and who may read an answer.
import assert from 'node:assert/strict';
import { mock, test } from 'node:test';
import { COLUMNS, feedbackStore, MAX_FEEDBACK_BYTES, MAX_SCREENSHOT_BYTES } from './feedback.mjs';
import { handle } from './handler.mjs';
import { rateLimiter } from './limit.mjs';

const SITE = 'https://texttocad.dev';
const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
// A bug the viewer sends, with the error card it showed, its paths already taken out...
const BUG = {
  schema: 1, kind: 'bug', message: '  The part vanished when I turned on Clip.  ', email: 'someone@example.com', source: 'viewer',
  version: '0.11.24', platform: 'darwin', app: 'claude-code', language: 'en',
  alert: { title: 'Could not draw the model', message: 'The model could not be drawn.', reason: 'render_error',
    details: 'TypeError: x is undefined\n    at draw (viewer.js:10:4)', file: 'bracket.step' },
};
// ...and an idea from the docs site, with nothing but what a person types and the page.
const IDEA = { schema: 1, kind: 'idea', message: 'Plugin request: Zed', source: 'docs', page: '/docs/install', website: '' };

// Images as a browser's canvas writes them, their first bytes alone: what the receiver checks.
const PNG = Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
const JPEG = Uint8Array.from([0xff, 0xd8, 0xff, 0xe0, 0, 16, 0x4a, 0x46, 0x49, 0x46]);
const WEBP = Uint8Array.from([0x52, 0x49, 0x46, 0x46, 26, 0, 0, 0, 0x57, 0x45, 0x42, 0x50, 0x56, 0x50, 0x38, 0x20]);
const base64 = bytes => Buffer.from(bytes).toString('base64');
const shot = (type, bytes) => ({ type, data: base64(bytes) });

// An R2 bucket in memory: each object by its key, with its metadata; `failing` refuses every put.
function bucket({ failing = false } = {}) {
  const objects = new Map();
  return {
    objects,
    async put(key, value, options) {
      if (failing) throw Object.assign(new Error('R2 put failed'), { name: 'R2Error' });
      objects.set(key, { bytes: new Uint8Array(value), contentType: options?.httpMetadata?.contentType });
    },
    async delete(keys) { for (const key of [keys].flat()) objects.delete(key); },
  };
}

// A D1 database in memory: each statement prepared, the values bound to it, and the rows it added.
function database({ failing = false } = {}) {
  const rows = [];
  const statements = [];
  return {
    rows,
    statements,
    prepare(sql) {
      statements.push(sql);
      return {
        bind: (...values) => ({
          async run() {
            if (failing) throw Object.assign(new Error('D1_ERROR: no such table: feedback'), { name: 'D1_ERROR' });
            rows.push(Object.fromEntries(COLUMNS.map((column, index) => [column, values[index]])));
            return { success: true };
          },
        }),
      };
    },
  };
}

const post = (body, { headers = {}, db = database(), files = bucket(), limiter, client = '203.0.113.7', country = 'DE', method = 'POST' } = {}) =>
  handle(new Request('https://api.texttocad.dev/v1/feedback', {
    method,
    headers: { 'content-type': 'application/json', 'cf-connecting-ip': client ?? '', ...headers },
    body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body),
  }), {}, { feedback: db && feedbackStore(db, files), feedbackLimiter: limiter, client, country });

// What the handler logs while a request runs, by level.
async function quietly(run) {
  const lines = { info: [], warn: [], error: [] };
  const mocks = Object.keys(lines).map(level => mock.method(console, level, (...args) => lines[level].push(args.join(' '))));
  try { await run(); } finally { for (const each of mocks) each.mock.restore(); }
  return lines;
}

test("a bug is one row: what the person wrote, the form's context, the error card as JSON and the country", async () => {
  const db = database();
  const reply = await post(BUG, { db });
  assert.equal(reply.status, 201);
  const { id } = await reply.json();
  assert.match(id, ID);
  assert.equal(reply.headers.get('cache-control'), 'no-store');
  const [row] = db.rows;
  assert.deepEqual({ ...row, created_at: undefined }, {
    id, created_at: undefined, kind: 'bug', message: 'The part vanished when I turned on Clip.', email: 'someone@example.com',
    source: 'viewer', version: '0.11.24', platform: 'darwin', app: 'claude-code', language: 'en', page: null,
    alert: JSON.stringify(BUG.alert), screenshots: null, country: 'DE',
  });
  assert.ok(Math.abs(Date.parse(row.created_at) - Date.now()) < 5000 && row.created_at.endsWith('Z'));
  // Never the address it came from, nor the user agent.
  assert.ok(!JSON.stringify(db.rows).includes('203.0.113.7'));
  assert.deepEqual(db.statements, [`INSERT INTO feedback (${COLUMNS.join(', ')}) VALUES (${COLUMNS.map(() => '?').join(', ')})`]);
});

test('an idea from the docs site keeps its page; a field not given, or given empty or null, is null', async () => {
  const db = database();
  const reply = await post({ ...IDEA, email: '', version: null }, { db, country: null });
  assert.equal(reply.status, 201);
  assert.equal(db.rows[0].id, (await reply.json()).id);
  assert.deepEqual({ ...db.rows[0], id: undefined, created_at: undefined }, {
    id: undefined, created_at: undefined, kind: 'idea', message: 'Plugin request: Zed', email: null, source: 'docs', version: null,
    platform: null, app: null, language: null, page: '/docs/install', alert: null, screenshots: null, country: null,
  });
  // Each report is a row of its own, under an id of its own.
  assert.equal((await post({ ...IDEA, kind: 'other', message: 'Thanks!' }, { db })).status, 201);
  assert.equal(new Set(db.rows.map(row => row.id)).size, 2);
  // A development build's version, a region's language.
  assert.equal((await post({ ...BUG, version: '0.11.24-dev.abc', language: 'zh-CN' }, { db })).status, 201);
});

test('anything outside the contract is refused by its rule, and nothing is kept', async () => {
  const refusals = [
    [{ ...BUG, schema: 2 }, 'schema is not 1'],
    [{ ...BUG, schema: undefined }, 'schema is not 1'],
    [{ ...BUG, kind: 'complaint' }, 'kind is not one of bug, idea, other'],
    [{ ...BUG, message: undefined }, 'message is empty'],
    [{ ...BUG, message: ' \n\t ' }, 'message is empty'],
    [{ ...BUG, message: 42 }, 'message is not text'],
    [{ ...BUG, message: 'x'.repeat(5001) }, 'message is longer than 5000 characters'],
    [{ ...BUG, email: 'someone' }, 'email is not an address'],
    [{ ...BUG, email: 'some one@example.com' }, 'email is not an address'],
    [{ ...BUG, email: 'someone@example' }, 'email is not an address'],
    [{ ...BUG, email: 'a@b@example.com' }, 'email is not an address'],
    [{ ...BUG, email: `${'a'.repeat(250)}@example.com` }, 'email is longer than 254 characters'],
    [{ ...BUG, source: 'cli' }, 'source is not one of viewer, app, docs'],
    [{ ...BUG, source: undefined }, 'source is not one of viewer, app, docs'],
    [{ ...BUG, version: '0.11.24 beta' }, 'version is not one'],
    [{ ...BUG, version: '1'.repeat(65) }, 'version is not one'],
    [{ ...BUG, platform: 'Mac OS' }, 'platform is not one'],
    [{ ...BUG, platform: 'x'.repeat(33) }, 'platform is not one'],
    [{ ...BUG, app: 'Claude Code' }, 'app is not one'],
    [{ ...BUG, app: 'a'.repeat(41) }, 'app is not one'],
    [{ ...BUG, language: 'english please' }, 'language is not one'],
    [{ ...BUG, language: 'en-aaaaaaaa-bbbbbbbb' }, 'language is not one'],
    [{ ...IDEA, page: 'docs/install' }, 'page is not one'],
    [{ ...IDEA, page: `/${'p'.repeat(200)}` }, 'page is not one'],
    [{ ...BUG, page: '/docs' }, 'page: only the docs site sends one'],
    [{ ...IDEA, alert: { title: 'Oops' } }, 'alert: only a bug has one'],
    [{ ...BUG, alert: 'Oops' }, 'alert is not an object'],
    [{ ...BUG, alert: [] }, 'alert is not an object'],
    [{ ...BUG, alert: { message: 'Oops' } }, 'alert has no title'],
    [{ ...BUG, alert: { title: '  ' } }, 'alert has no title'],
    [{ ...BUG, alert: { title: 'Oops', stack: 'at x' } }, 'alert has an unknown field stack'],
    [{ ...BUG, alert: { title: 'x'.repeat(201) } }, 'alert.title is longer than 200 characters'],
    [{ ...BUG, alert: { title: 'Oops', message: 'x'.repeat(2001) } }, 'alert.message is longer than 2000 characters'],
    [{ ...BUG, alert: { title: 'Oops', reason: 'x'.repeat(2001) } }, 'alert.reason is longer than 2000 characters'],
    [{ ...BUG, alert: { title: 'Oops', details: 'x'.repeat(16_001) } }, 'alert.details is longer than 16000 characters'],
    [{ ...BUG, alert: { title: 'Oops', file: 'x'.repeat(256) } }, 'alert.file is longer than 255 characters'],
    [{ ...BUG, alert: { title: 'Oops', file: '/Users/someone/bracket.step' } }, 'alert.file is a path, not a name'],
    [{ ...BUG, alert: { title: 'Oops', file: 'C:\\parts\\bracket.step' } }, 'alert.file is a path, not a name'],
    [{ ...BUG, alert: { title: 'Oops', details: 7 } }, 'alert.details is not text'],
    [{ ...BUG, website: 7 }, 'website is not text'],
    [{ ...BUG, ip: '203.0.113.7' }, 'the feedback has an unknown field ip'],
    [{ ...BUG, screenshots: shot('image/png', PNG) }, 'screenshots is a list of at most 3'],
    [{ ...BUG, screenshots: Array(4).fill(shot('image/png', PNG)) }, 'screenshots is a list of at most 3'],
    [{ ...BUG, screenshots: ['iVBORw0KGgo='] }, 'screenshots[0] is not an object'],
    [{ ...BUG, screenshots: [{ ...shot('image/png', PNG), name: 'a.png' }] }, 'screenshots[0] has an unknown field name'],
    [{ ...BUG, screenshots: [shot('image/svg+xml', Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"/>'))] },
      'screenshots[0].type is not png, jpeg or webp'],
    [{ ...BUG, screenshots: [shot('image/gif', Buffer.from('GIF89a'))] }, 'screenshots[0].type is not png, jpeg or webp'],
    [{ ...BUG, screenshots: [shot('text/html', Buffer.from('<html>'))] }, 'screenshots[0].type is not png, jpeg or webp'],
    [{ ...BUG, screenshots: [shot('image/png', JPEG)] }, 'screenshots[0] is not a png image'],
    [{ ...BUG, screenshots: [shot('image/png', PNG), shot('image/jpeg', Buffer.from('<html><script>'))] }, 'screenshots[1] is not a jpg image'],
    [{ ...BUG, screenshots: [shot('image/webp', Uint8Array.from([...WEBP.subarray(0, 8), 0x41, 0x56, 0x49, 0x20]))] },
      'screenshots[0] is not a webp image'],
    [{ ...BUG, screenshots: [{ type: 'image/png', data: `data:image/png;base64,${base64(PNG)}` }] }, 'screenshots[0].data is not base64'],
    [{ ...BUG, screenshots: [{ type: 'image/png', data: base64(PNG).replace(/=+$/, '') + '!' }] }, 'screenshots[0].data is not base64'],
    [{ ...BUG, screenshots: [{ type: 'image/png', data: '' }] }, 'screenshots[0].data is not base64'],
    [{ ...BUG, screenshots: [shot('image/png', Buffer.concat([PNG, Buffer.alloc(MAX_SCREENSHOT_BYTES - PNG.length + 1)]))] },
      'screenshots[0] is larger than 5 MiB'],
    [[BUG], 'feedback is an object'],
    [null, 'feedback is an object'],
    ['{', 'the body is not JSON'],
  ];
  const db = database();
  const lines = await quietly(async () => {
    for (const [body, rule] of refusals) {
      const reply = await post(body, { db });
      assert.deepEqual([reply.status, await reply.json()], [400, { error: rule }], rule);
    }
  });
  assert.deepEqual(db.rows, []);
  // Logged by the rule alone, never a value: the address in the unknown field's report is the field's name.
  assert.ok(lines.warn.every(line => line.startsWith('telemetry /v1/feedback refused 400: ') && !line.includes('203.0.113.7')
    && !line.includes('someone')));
});

test("a report that filled in the form's hidden field is answered as kept, and nothing is", async () => {
  const db = database();
  let reply;
  const lines = await quietly(async () => { reply = await post({ ...IDEA, website: 'https://spam.example' }, { db }); });
  assert.equal(reply.status, 201);
  assert.match((await reply.json()).id, ID);
  assert.deepEqual(db.rows, []);
  assert.deepEqual(lines.info, ["feedback dropped: a bot's, by its hidden field"]);
  // Even one that would be refused: a bot is told nothing.
  await quietly(async () => { reply = await post({ website: 'x', kind: 'spam' }, { db }); });
  assert.equal(reply.status, 201);
  assert.deepEqual(db.rows, []);
});

test('a body past 24 MiB is 413, by its length or its size; one that is not JSON is 415', async () => {
  const db = database();
  await quietly(async () => {
    const said = await post(BUG, { db, headers: { 'content-length': String(MAX_FEEDBACK_BYTES + 1) } });
    assert.deepEqual([said.status, await said.json()], [413, { error: 'the feedback is too large' }]);
    const large = { ...BUG, screenshots: [{ type: 'image/png', data: 'A'.repeat(MAX_FEEDBACK_BYTES) }] };
    const sized = await post(large, { db });
    assert.deepEqual([sized.status, await sized.json()], [413, { error: 'the feedback is too large' }]);
    const text = await post(BUG, { db, headers: { 'content-type': 'text/plain' } });
    assert.deepEqual([text.status, await text.json()], [415, { error: 'the body must be application/json' }]);
  });
  assert.deepEqual(db.rows, []);
  // At its longest a report fits.
  const longest = { ...BUG, message: 'x'.repeat(5000), alert: { title: 't'.repeat(200), message: 'm'.repeat(2000), reason: 'r'.repeat(2000),
    details: 'd'.repeat(16_000), file: 'f'.repeat(255) } };
  assert.equal((await post(longest, { db })).status, 201);
});

test('screenshots are objects of the bucket under the report id, PNG, JPEG and WebP, and the row names them', async () => {
  const [db, files] = [database(), bucket()];
  const big = Buffer.concat([JPEG, Buffer.alloc(MAX_SCREENSHOT_BYTES - JPEG.length, 7)]); // 5 MiB exactly: the most
  const reply = await post({ ...IDEA, kind: 'other', screenshots: [shot('image/png', PNG), shot('image/jpeg', big), shot('image/webp', WEBP)] },
    { db, files });
  assert.equal(reply.status, 201);
  const { id } = await reply.json();
  assert.deepEqual([...files.objects.keys()], [`${id}/1.png`, `${id}/2.jpg`, `${id}/3.webp`]);
  assert.deepEqual([...files.objects.values()].map(({ contentType, bytes }) => [contentType, bytes.length]),
    [['image/png', PNG.length], ['image/jpeg', MAX_SCREENSHOT_BYTES], ['image/webp', WEBP.length]]);
  assert.deepEqual(files.objects.get(`${id}/1.png`).bytes, PNG);
  assert.deepEqual(JSON.parse(db.rows[0].screenshots), [
    { key: `${id}/1.png`, type: 'image/png', size: PNG.length },
    { key: `${id}/2.jpg`, type: 'image/jpeg', size: MAX_SCREENSHOT_BYTES },
    { key: `${id}/3.webp`, type: 'image/webp', size: WEBP.length },
  ]);
  // Any kind may have them; an empty list, or null, is none.
  assert.equal((await post({ ...BUG, screenshots: [] }, { db, files })).status, 201);
  assert.equal((await post({ ...BUG, screenshots: null }, { db, files })).status, 201);
  assert.deepEqual(db.rows.slice(1).map(row => row.screenshots), [null, null]);
  assert.equal(files.objects.size, 3);
});

test("a row that is not written takes its screenshots with it; a bucket that fails, or none, keeps nothing: 503", async () => {
  const report = { ...BUG, screenshots: [shot('image/png', PNG), shot('image/webp', WEBP)] };
  let files = bucket();
  let lines = await quietly(async () => {
    const reply = await post(report, { db: database({ failing: true }), files });
    assert.deepEqual([reply.status, await reply.json()], [503, { error: 'feedback not stored' }]);
  });
  assert.equal(files.objects.size, 0);
  assert.deepEqual(lines.error, ['feedback not stored: D1_ERROR']);
  // The second put fails: the first is deleted, and no row is written.
  const db = database();
  let puts = 0;
  files = bucket();
  const put = files.put;
  files.put = async (...args) => { puts += 1; if (puts === 2) throw Object.assign(new Error('R2'), { name: 'R2Error' }); return put(...args); };
  lines = await quietly(async () => assert.equal((await post(report, { db, files })).status, 503));
  assert.deepEqual([files.objects.size, db.rows.length, lines.error], [0, 0, ['feedback not stored: R2Error']]);
  // No bucket: a report with screenshots is not kept, one without is.
  lines = await quietly(async () => assert.equal((await post(report, { db, files: null })).status, 503));
  assert.deepEqual([db.rows.length, lines.error], [0, ['feedback not stored: no_bucket']]);
  assert.equal((await post(BUG, { db, files: null })).status, 201);
});

test('an address may send five a minute: then 429 with Retry-After, and nothing kept', async () => {
  let at = 0;
  const limiter = rateLimiter({ limit: 5, windowMs: 60_000, now: () => at });
  const db = database();
  const lines = await quietly(async () => {
    // A refused report counts too: the limit is on asking.
    assert.equal((await post({ ...BUG, kind: 'complaint' }, { db, limiter })).status, 400);
    for (let i = 1; i < 5; i += 1) assert.equal((await post(BUG, { db, limiter })).status, 201);
    const refused = await post(BUG, { db, limiter });
    assert.deepEqual([refused.status, refused.headers.get('retry-after'), await refused.json()], [429, '60', { error: 'too many requests' }]);
    assert.equal((await post(BUG, { db, limiter, client: '198.51.100.1' })).status, 201);
  });
  assert.equal(lines.warn.at(-1), 'telemetry /v1/feedback refused 429: too many requests');
  assert.equal(db.rows.length, 5);
  at += 60_000;
  assert.equal((await post(BUG, { db, limiter })).status, 201);
});

test('without its database, or when the insert fails, it is 503: logged by name, never what was sent', async () => {
  let lines = await quietly(async () => {
    const none = await post(BUG, { db: null });
    assert.deepEqual([none.status, await none.json()], [503, { error: 'feedback not stored' }]);
  });
  assert.deepEqual(lines.error, ['feedback not stored: no database']);
  lines = await quietly(async () => {
    const failing = await post(BUG, { db: database({ failing: true }) });
    assert.deepEqual([failing.status, await failing.json()], [503, { error: 'feedback not stored' }]);
  });
  assert.deepEqual(lines.error, ['feedback not stored: D1_ERROR']);
  // A refusal is still a refusal.
  await quietly(async () => assert.equal((await post({ ...BUG, kind: 'x' }, { db: null })).status, 400));
});

test('the docs site, at either address, may post from a browser and read every answer; no other page may', async () => {
  for (const origin of [SITE, 'https://www.texttocad.dev']) {
    const preflight = await post(undefined, { method: 'OPTIONS', headers: { origin, 'access-control-request-method': 'POST',
      'access-control-request-headers': 'content-type' } });
    assert.equal(preflight.status, 204);
    assert.deepEqual(['access-control-allow-origin', 'access-control-allow-methods', 'access-control-allow-headers',
      'access-control-max-age', 'vary'].map(name => preflight.headers.get(name)), [origin, 'POST', 'Content-Type', '86400', 'Origin']);
    const kept = await post(IDEA, { headers: { origin } });
    assert.deepEqual([kept.status, kept.headers.get('access-control-allow-origin'), kept.headers.get('vary')], [201, origin, 'Origin']);
    // A refusal, the limit's included, is the page's to read too, so it can say what went wrong.
    await quietly(async () => {
      const refused = await post({ ...IDEA, kind: 'x' }, { headers: { origin } });
      assert.deepEqual([refused.status, refused.headers.get('access-control-allow-origin')], [400, origin]);
      const limiter = rateLimiter({ limit: 1 });
      limiter.take('address 203.0.113.7');
      const limited = await post(IDEA, { headers: { origin }, limiter });
      assert.deepEqual([limited.status, limited.headers.get('access-control-allow-origin'),
        limited.headers.get('access-control-expose-headers')], [429, origin, 'Retry-After']);
    });
  }
  const db = database();
  await quietly(async () => {
    for (const origin of ['https://example.com', 'http://texttocad.dev', 'https://texttocad.dev.example.com', 'null']) {
      const preflight = await post(undefined, { method: 'OPTIONS', headers: { origin } });
      assert.deepEqual([preflight.status, preflight.headers.get('access-control-allow-origin')], [403, null], origin);
      const page = await post(IDEA, { db, headers: { origin } });
      assert.deepEqual([page.status, page.headers.get('access-control-allow-origin'), await page.json()],
        [403, null, { error: 'not from the site' }], origin);
    }
  });
  assert.deepEqual(db.rows, []);
  // The local cad server posts with no Origin, and needs no CORS: none is sent.
  const server = await post(BUG);
  assert.deepEqual([server.status, server.headers.get('access-control-allow-origin')], [201, null]);
  // The other routes still refuse every browser, the site's pages too.
  await quietly(async () => {
    const events = await handle(new Request('https://api.texttocad.dev/v1/install', { method: 'POST',
      headers: { 'content-type': 'application/json', origin: SITE }, body: '{}' }), {}, {});
    assert.deepEqual([events.status, events.headers.get('access-control-allow-origin')], [403, null]);
  });
});

test('with a trailing slash it is the same route; any other method is not found', async () => {
  const db = database();
  const reply = await handle(new Request('https://api.texttocad.dev/v1/feedback/', { method: 'POST',
    headers: { 'content-type': 'application/json' }, body: JSON.stringify(BUG) }), {}, { feedback: feedbackStore(db) });
  assert.equal(reply.status, 201);
  const get = await handle(new Request('https://api.texttocad.dev/v1/feedback'), {}, { feedback: feedbackStore(db) });
  assert.equal(get.status, 404);
  assert.equal(db.rows.length, 1);
});
