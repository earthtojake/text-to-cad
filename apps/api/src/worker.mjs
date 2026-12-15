// api.texttocad.dev: the Worker (wrangler.jsonc) that answers every /v1 path through the handler (handler.mjs), beside
// robots.txt, its one static file. This file is all that ties the API to Cloudflare: where the request comes from
// (its country, its address), the limits on who may ask what (limit.mjs: `bindingLimiter`), the feed kept at
// each location, and where feedback is kept (D1, `FEEDBACK_DB`; its screenshots in R2, `FEEDBACK_FILES`).
import { FEEDS, throughCache } from './cache.mjs';
import { feedbackStore } from './feedback.mjs';
import { handle } from './handler.mjs';
import { bindingLimiter, clientOf, LIMIT_PERIOD_SECONDS } from './limit.mjs';
import { noticesOf } from './notices.mjs';
import { missingSettings, posthogStore, settingsOf } from './posthog.mjs';
import { heldOf, pypiFeeds } from './versions.mjs';

// What an isolate keeps for its life, made from its settings on its first request (a changed setting is a new
// version of the Worker, so new isolates): PostHog's store, which keeps health's answer a minute; the version
// feed's two addresses, from one read of PyPI kept five minutes, holding back the releases `CAD_HELD_RELEASES` names
// (README, "Holding a release"); and the notices `CAD_NOTICES` posts (README, "Posting a notice").
let kept;
const keptOf = env => (kept ??= {
  store: posthogStore(settingsOf(env)),
  // Names only: what /v1/health reports missing, so a deploy without them fails its check.
  missing: missingSettings(env),
  notices: noticesOf(env),
  ...pypiFeeds({ held: heldOf(env) }),
});

// Cloudflare's country for a request it cannot place (`XX`) or that came through Tor (`T1`) is no country.
const countryOf = request => {
  const country = request.cf?.country;
  return typeof country === 'string' && country !== 'XX' ? country : null;
};

export default {
  /** @param {Request} request @param {Record<string, any>} env @param {ExecutionContext} ctx */
  async fetch(request, env, ctx) {
    const { store, missing, notices, releases, versions } = keptOf(env);
    // Counted by Cloudflare at each location, every isolate of it together, under a hash of the key salted with the
    // Worker's version: so no address is kept as it is, and a new deployment counts afresh.
    const salt = env.CF_VERSION_METADATA?.id ?? '';
    const answer = () => handle(request, store, {
      missing,
      // Where Cloudflare places the request, from its IP address: passed on with the batch's events as a country,
      // and the address itself kept nowhere.
      country: countryOf(request),
      versions,
      releases,
      notices,
      // Who is asking to forget, reporting a failed install or sending feedback, by the address Cloudflare saw.
      limiter: env.LIMIT_FORGET && bindingLimiter(env.LIMIT_FORGET, { period: LIMIT_PERIOD_SECONDS, salt }),
      installLimiter: env.LIMIT_INSTALL && bindingLimiter(env.LIMIT_INSTALL, { period: LIMIT_PERIOD_SECONDS, salt }),
      feedbackLimiter: env.LIMIT_FEEDBACK && bindingLimiter(env.LIMIT_FEEDBACK, { period: LIMIT_PERIOD_SECONDS, salt }),
      // Bindings wrangler.jsonc names, so every deploy has them; without the database, feedback is answered 503, and
      // without the bucket, feedback with screenshots.
      feedback: env.FEEDBACK_DB && feedbackStore(env.FEEDBACK_DB, env.FEEDBACK_FILES),
      client: clientOf(request.headers),
    });
    const { pathname } = new URL(request.url);
    if (request.method !== 'GET' || !FEEDS.has(pathname.replace(/\/+$/, ''))) return answer();
    return throughCache(request, answer, { cache: caches.default, version: env.CF_VERSION_METADATA?.id ?? '',
      waitUntil: promise => ctx.waitUntil(promise) });
  },
};
