import assert from 'node:assert/strict';
import { test } from 'node:test';
import { clientOf, FORGET_LIMIT, INSTALL_LIMIT, LIMITS, rateLimiter, tableLimiter } from './limit.mjs';

const clock = (at = 0) => { const now = () => at; now.advance = ms => { at += ms; }; return now; };

test('a key may ask five times in ten minutes; the sixth is refused with the seconds to wait, another key is not', () => {
  assert.deepEqual(FORGET_LIMIT, { limit: 5, windowMs: 600_000, size: 1000 });
  const now = clock();
  const limiter = rateLimiter({ now });
  for (let i = 0; i < 5; i += 1) { assert.deepEqual(limiter.take('a'), { ok: true }); now.advance(1000); }
  assert.deepEqual(limiter.take('a'), { ok: false, retryAfter: 595 });
  assert.deepEqual(limiter.take('b'), { ok: true });
  // A refusal counts nothing: once the first request leaves the window, one more is taken.
  now.advance(595_000);
  assert.deepEqual(limiter.take('a'), { ok: true });
  assert.equal(limiter.take('a').ok, false);
});

test('a failed install has a looser limit of its own: thirty in ten minutes', () => {
  assert.deepEqual(INSTALL_LIMIT, { limit: 30, windowMs: 600_000, size: 1000 });
  const now = clock();
  const limiter = rateLimiter({ ...INSTALL_LIMIT, now });
  for (let i = 0; i < 30; i += 1) assert.deepEqual(limiter.take('a'), { ok: true });
  assert.deepEqual(limiter.take('a'), { ok: false, retryAfter: 600 });
  now.advance(600_000);
  assert.deepEqual(limiter.take('a'), { ok: true });
});

test('the map keeps at most its size, the oldest key evicted first', () => {
  const limiter = rateLimiter({ limit: 1, size: 3, now: clock() });
  for (const key of ['a', 'b', 'c', 'd']) limiter.take(key);
  assert.equal(limiter.size, 3);
  assert.equal(limiter.take('a').ok, true); // evicted, so counted afresh
  assert.equal(limiter.take('d').ok, false); // kept
  assert.equal(limiter.size, 3);
});

test("the client is the address CloudFront saw, its port taken off, never x-forwarded-for's, which a client writes; else none", () => {
  assert.equal(clientOf(new Headers({ 'cloudfront-viewer-address': '203.0.113.7:46532', 'x-forwarded-for': '198.51.100.1' })), '203.0.113.7');
  assert.equal(clientOf(new Headers({ 'cloudfront-viewer-address': '2001:db8::8a2e:370:7334:46532' })), '2001:db8::8a2e:370:7334');
  assert.equal(clientOf(new Headers({ 'cloudfront-viewer-address': '[2001:db8::1]:46532' })), '2001:db8::1');
  assert.equal(clientOf(new Headers({ 'x-forwarded-for': '198.51.100.1, 10.0.0.1' })), null);
  assert.equal(clientOf(new Headers({ 'cf-connecting-ip': '203.0.113.7' })), null);
  assert.equal(clientOf(new Headers()), null);
});

// A counter as the stage's table keeps one (aws.mjs): one more under an id unless it holds the limit already.
const counterOf = () => {
  const counts = new Map();
  const asked = [];
  return { asked, counts, async count(id, limit, expires) {
    asked.push({ id, limit, expires });
    if ((counts.get(id) ?? 0) >= limit) return false;
    counts.set(id, (counts.get(id) ?? 0) + 1);
    return true;
  } };
};

test("the function's limiter counts a minute's requests under a salted hash of the key, and a refusal waits the period", async () => {
  assert.deepEqual(LIMITS, { forget: { limit: 1, period: 60 }, install: { limit: 30, period: 60 }, feedback: { limit: 5, period: 60 } });
  const counter = counterOf();
  const now = clock(1_800_000_000_000);
  const limiter = tableLimiter(counter, { ...LIMITS.forget, name: 'forget', salt: 'deploy-a', now });
  assert.deepEqual(await limiter.take('address 203.0.113.7'), { ok: true });
  assert.deepEqual(await limiter.take('address 203.0.113.7'), { ok: false, retryAfter: 60 });
  assert.deepEqual(await limiter.take('address 198.51.100.1'), { ok: true });
  // The table never sees the address: a hash, the minute it counts, and when it may be deleted, a minute past its end.
  const minute = Math.floor(1_800_000_000 / 60);
  for (const { id, limit, expires } of counter.asked) {
    assert.match(id, new RegExp(`^[A-Za-z0-9_-]{43}\\.${minute}$`));
    assert.ok(!id.includes('203'));
    assert.deepEqual([limit, expires], [1, (minute + 2) * 60]);
  }
  // A refusal counted nothing; the next minute counts afresh, as another salt (a new deployment) and another limit do.
  assert.equal(counter.counts.get(counter.asked[0].id), 1);
  now.advance(60_000);
  assert.deepEqual(await limiter.take('address 203.0.113.7'), { ok: true });
  assert.deepEqual(await limiter.take('address 203.0.113.7'), { ok: false, retryAfter: 60 });
  assert.deepEqual(await tableLimiter(counter, { ...LIMITS.forget, name: 'forget', salt: 'deploy-b', now }).take('address 203.0.113.7'), { ok: true });
  const install = tableLimiter(counter, { ...LIMITS.install, name: 'install', salt: 'deploy-a', now });
  for (let i = 0; i < 30; i += 1) assert.deepEqual(await install.take('address 203.0.113.7'), { ok: true });
  assert.deepEqual(await install.take('address 203.0.113.7'), { ok: false, retryAfter: 60 });
  const feedback = tableLimiter(counter, { ...LIMITS.feedback, name: 'feedback', salt: 'deploy-a', now });
  for (let i = 0; i < 5; i += 1) assert.deepEqual(await feedback.take('address 203.0.113.7'), { ok: true });
  assert.deepEqual(await feedback.take('address 203.0.113.7'), { ok: false, retryAfter: 60 });
});
