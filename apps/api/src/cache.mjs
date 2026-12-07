// The version feed's answers, and the notices', kept at each Cloudflare location by the Worker (worker.mjs). Each is
// the same for everyone, so each location keeps its answer as the handler's Cache-Control says (handler.mjs:
// FEED_CACHE): five minutes fresh, and while the feed cannot be read (PyPI failing, and the isolate answering having
// read nothing yet), served on for a week. Kept under the Worker's version, so a new deployment -- a changed hold or
// notice among them -- starts from what it reads itself.
export const FEEDS = new Set(['/v1/releases', '/v1/versions', '/v1/notices']);
export const FRESH_SECONDS = 300;
export const STALE_SECONDS = 604_800;
const STORED_AT = 'x-feed-stored-at';
const SERVED_CACHE = 'x-feed-cache-control';

/**
 * A feed's answer through the location's cache: kept and fresh, the kept one; else the handler's (`answer`), kept
 * when it is a 200; and where that fails, the kept one however old, up to a week.
 * @param {Request} request
 * @param {() => Promise<Response>} answer
 * @param {{ cache: Cache, version: string, waitUntil: (promise: Promise<unknown>) => void, now?: () => number }} options
 */
export async function throughCache(request, answer, { cache, version, waitUntil, now = Date.now }) {
  const url = new URL(request.url);
  const key = new Request(`${url.origin}${url.pathname.replace(/\/+$/, '')}?version=${encodeURIComponent(version)}`);
  const stored = await cache.match(key);
  const served = response => new Response(response.body, { status: 200, headers: {
    'cache-control': response.headers.get(SERVED_CACHE), 'content-type': response.headers.get('content-type') } });
  if (stored && now() - Number(stored.headers.get(STORED_AT)) < FRESH_SECONDS * 1000) return served(stored);
  const fresh = await answer();
  if (fresh.status === 200) {
    const copy = fresh.clone();
    waitUntil(cache.put(key, new Response(copy.body, { headers: {
      'cache-control': `public, max-age=${STALE_SECONDS}`, 'content-type': copy.headers.get('content-type'),
      [SERVED_CACHE]: copy.headers.get('cache-control'), [STORED_AT]: String(now()) } })));
    return fresh;
  }
  return stored ? served(stored) : fresh;
}
