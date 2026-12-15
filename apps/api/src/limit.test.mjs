import assert from 'node:assert/strict';
import { test } from 'node:test';
import { bindingLimiter, clientOf, FORGET_LIMIT, INSTALL_LIMIT, rateLimiter } from './limit.mjs';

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

test("the client is the address Cloudflare connected from, never x-forwarded-for's, which a client writes; else none", () => {
  assert.equal(clientOf(new Headers({ 'cf-connecting-ip': '203.0.113.7', 'x-forwarded-for': '198.51.100.1' })), '203.0.113.7');
  assert.equal(clientOf(new Headers({ 'x-forwarded-for': '198.51.100.1, 10.0.0.1' })), null);
  assert.equal(clientOf(new Headers()), null);
});

test("the Worker's limiter asks the binding under a salted hash of the key, and a refusal waits the binding's period", async () => {
  const asked = [];
  const counts = new Map();
  const binding = { async limit({ key }) { asked.push(key); counts.set(key, (counts.get(key) ?? 0) + 1); return { success: counts.get(key) <= 1 }; } };
  const limiter = bindingLimiter(binding, { period: 60, salt: 'version-a' });
  assert.deepEqual(await limiter.take('address 203.0.113.7'), { ok: true });
  assert.deepEqual(await limiter.take('address 203.0.113.7'), { ok: false, retryAfter: 60 });
  assert.deepEqual(await limiter.take('address 198.51.100.1'), { ok: true });
  // The binding never sees the address, and another salt (a new version of the Worker) counts afresh.
  assert.ok(asked.every(key => /^[A-Za-z0-9_-]{43}$/.test(key) && !key.includes('203')));
  assert.deepEqual(await bindingLimiter(binding, { period: 60, salt: 'version-b' }).take('address 203.0.113.7'), { ok: true });
});
