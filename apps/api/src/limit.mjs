/**
 * A limit on how often one caller may ask for something. /v1/forget is open to anyone and each deletion spends
 * PostHog's personal key, so it is limited per client address and per install id: a real client asks once, when
 * `cad telemetry off` (`cadgen telemetry off` before 0.9) runs, and again only while the deletion it owes has not
 * been taken. /v1/install is limited per client address alone, by a limit of its own, and so is /v1/feedback. Beyond
 * the limit, a refusal and the time to wait: nothing is queued. A firewall rule of the zone's is the second layer
 * (README.md).
 *
 * Two limiters answer the handler's `take` alike. The Worker's (`bindingLimiter`) counts through Cloudflare's Rate
 * Limiting binding (wrangler.jsonc: `ratelimits`), every isolate of a Cloudflare location together, over a window of
 * a minute, the longest the binding has. `rateLimiter` counts in the memory of the one process that answers, over a
 * window of any length: the handler's tests drive the limits through it.
 *
 * A key is kept only as a salted hash, so no address is held as it is: by `rateLimiter` with the process's own salt,
 * written nowhere, for as long as its window, in a map of at most `size` keys, the oldest evicted; by
 * `bindingLimiter` with a salt the caller gives (the Worker's version), the hash all Cloudflare counts by.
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

// The Worker's limits, a minute each (wrangler.jsonc): one deletion an address and an install id may ask for, 30
// reports of a failed install and 5 of feedback an address may send.
export const LIMIT_PERIOD_SECONDS = 60;

/**
 * `take` over a Rate Limiting binding of the Worker's: one request more under `key`, counted by Cloudflare under a
 * hash of the key and `salt`. Refused, it says to wait the binding's whole `period`, the longest a count can last:
 * the binding does not say when its window ends.
 * @param {{ limit(options: { key: string }): Promise<{ success: boolean }> }} binding
 * @param {{ period: number, salt?: string }} options
 * @returns {{ take(key: string): Promise<{ ok: true } | { ok: false, retryAfter: number }> }}
 */
export function bindingLimiter(binding, { period, salt = '' }) {
  return {
    async take(key) {
      const hashed = createHash('sha256').update(`${salt}\n`).update(String(key)).digest('base64url');
      const { success } = await binding.limit({ key: hashed });
      return success ? { ok: true } : { ok: false, retryAfter: period };
    },
  };
}

/**
 * The client's address as Cloudflare gives it, `cf-connecting-ip`, which it sets on every request whatever the
 * client sent. Null when there is none. `x-forwarded-for` is never read: a client writes its first hop.
 * @param {Headers} headers
 */
export function clientOf(headers) {
  return headers.get('cf-connecting-ip')?.trim() || null;
}
