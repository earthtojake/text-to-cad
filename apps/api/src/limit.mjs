/**
 * A limit on how often one caller may ask for something. /v1/forget is open to anyone and each deletion spends
 * PostHog's personal key, so it is limited per client address and per install id: a real client asks once, when
 * `cad telemetry off` (`cadgen telemetry off` before 0.9) runs, and again only while the deletion it owes has not
 * been taken. /v1/install is limited per client address alone, by a limit of its own, and so is /v1/feedback. Beyond
 * the limit, a refusal and the time to wait: nothing is queued. The HTTP API's throttling is the ceiling on everyone
 * together (README.md).
 *
 * Two limiters answer the handler's `take` alike. The function's (`tableLimiter`) counts in a table of the stage's
 * (template.yaml: `Limits`), every instance together, over a window of a minute. `rateLimiter` counts in the memory
 * of the one process that answers, over a window of any length: the handler's tests drive the limits through it.
 *
 * A key is kept only as a salted hash, so no address is held as it is: by `rateLimiter` with the process's own salt,
 * written nowhere, for as long as its window, in a map of at most `size` keys, the oldest evicted; by `tableLimiter`
 * with a salt the caller gives (the deployment's name), the hash all the table holds, deleted within minutes of its
 * window's end.
 */
import { createHash, randomBytes } from 'node:crypto';

export const FORGET_LIMIT = { limit: 5, windowMs: 10 * 60_000, size: 1000 };
// /v1/install is open to anyone too, and spends nothing but a capture: one run of the install command reports at
// most once, so the limit is looser, and room for the computers that share an address (an office, a classroom).
export const INSTALL_LIMIT = { limit: 30, windowMs: 10 * 60_000, size: 1000 };

/**
 * @param {{ limit?: number, windowMs?: number, size?: number, now?: () => number }} [options]
 * @returns {{ take(key: string): { ok: true } | { ok: false, retryAfter: number }, readonly size: number }}
 *   `take`: counts one request under `key`; refused, it counts nothing and says how many seconds to wait.
 */
export function rateLimiter({ limit = FORGET_LIMIT.limit, windowMs = FORGET_LIMIT.windowMs, size = FORGET_LIMIT.size, now = Date.now } = {}) {
  const salt = randomBytes(16);
  const seen = new Map(); // hashed key -> the times of its requests in the window, oldest first; oldest key first
  const hash = key => createHash('sha256').update(salt).update(String(key)).digest('base64url');
  return {
    take(key) {
      const at = now();
      const id = hash(key);
      const times = (seen.get(id) ?? []).filter(time => at - time < windowMs);
      seen.delete(id); // re-inserted below as the newest
      if (times.length >= limit) {
        seen.set(id, times);
        return { ok: false, retryAfter: Math.max(1, Math.ceil((times[0] + windowMs - at) / 1000)) };
      }
      times.push(at);
      seen.set(id, times);
      while (seen.size > size) seen.delete(seen.keys().next().value);
      return { ok: true };
    },
    get size() { return seen.size; },
  };
}

// The function's limits, a minute each: one deletion an address and an install id may ask for, 30 reports of a
// failed install and 5 of feedback an address may send.
export const LIMIT_PERIOD_SECONDS = 60;
export const LIMITS = {
  forget: { limit: 1, period: LIMIT_PERIOD_SECONDS },
  install: { limit: 30, period: LIMIT_PERIOD_SECONDS },
  feedback: { limit: 5, period: LIMIT_PERIOD_SECONDS },
};

/**
 * `take` over a counter every instance shares (aws.mjs: `tableCounter`): one request more under `key` in the minute
 * it falls in, counted under a hash of the limit's `name`, `salt` and the key, which is kept until a minute after
 * that minute's end. Refused, it counts nothing and says to wait the whole `period`, the longest a count can last.
 * @param {{ count(id: string, limit: number, expires: number): Promise<boolean> }} counter `count`: one more under
 *   `id` unless it already holds `limit` (then false); `expires`: when the count may be deleted, in seconds.
 * @param {{ limit: number, period: number, name: string, salt?: string, now?: () => number }} options
 * @returns {{ take(key: string): Promise<{ ok: true } | { ok: false, retryAfter: number }> }}
 */
export function tableLimiter(counter, { limit, period, name, salt = '', now = Date.now }) {
  return {
    async take(key) {
      const window = Math.floor(now() / 1000 / period);
      const hashed = createHash('sha256').update(`${name}\n${salt}\n`).update(String(key)).digest('base64url');
      const counted = await counter.count(`${hashed}.${window}`, limit, (window + 2) * period);
      return counted ? { ok: true } : { ok: false, retryAfter: period };
    },
  };
}

/**
 * The client's address as CloudFront gives it, `CloudFront-Viewer-Address` (the address and the port it asked
 * from), which CloudFront sets on every request whatever the client sent, and which the function reads only on a
 * request that carries the origin secret (lambda.mjs). Null when there is none. `x-forwarded-for` is never read: a
 * client writes its first hop.
 * @param {Headers} headers
 */
export function clientOf(headers) {
  const given = headers.get('cloudfront-viewer-address')?.trim();
  if (!given) return null;
  const address = given.replace(/:\d+$/, '').replace(/^\[(.*)\]$/, '$1');
  return address || null;
}
