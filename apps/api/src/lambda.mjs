// api.texttocad.dev on AWS: the function (template.yaml) that answers every /v1 path through the handler
// (handler.mjs), beside robots.txt, its one static file. This file and aws.mjs are all that tie the API to AWS: an
// HTTP API's request (payload 2.0) as the handler's `Request` and its `Response` back; where the request comes from
// (its country and its address, which CloudFront gives); the limits on who may ask what (limit.mjs: `tableLimiter`);
// where a person's feedback is kept (feedback.mjs: `feedbackStore`, over the stage's table and bucket); and the
// settings, read once an instance.
//
// Only through CloudFront. CloudFront adds the stage's origin secret to every request it forwards
// (`x-texttocad-origin-secret`); one without it came by the HTTP API's own address and is refused, 403, on every
// path: the caller's address and country are CloudFront's to say, and the feed is CloudFront's to keep (five minutes
// fresh, a week while it cannot be read: the handler's own Cache-Control, which the distribution's cache policy
// follows). With no secret to hold a request to, nothing is answered.
import { readFileSync } from 'node:fs';

import { feedbackStore } from './feedback.mjs';
import { handle } from './handler.mjs';
import { clientOf, LIMITS, tableLimiter } from './limit.mjs';
import { noticesOf } from './notices.mjs';
import { missingSettings, posthogStore, settingsOf } from './posthog.mjs';
import { heldOf, pypiFeeds } from './versions.mjs';

/** The header CloudFront adds to every request it forwards, the stage's origin secret its value. */
export const ORIGIN_SECRET = 'x-texttocad-origin-secret';
/** The settings, by the name each is kept under (an SSM parameter of the stage's path: README.md, "Set-up") and
 * the name the code reads it by. */
export const SETTING_NAMES = {
  'posthog-region': 'POSTHOG_REGION',
  'posthog-project-key': 'POSTHOG_PROJECT_KEY',
  'posthog-personal-key': 'POSTHOG_PERSONAL_KEY',
  'posthog-project-id': 'POSTHOG_PROJECT_ID',
  'held-releases': 'CAD_HELD_RELEASES',
  notices: 'CAD_NOTICES',
  'origin-secret': 'ORIGIN_SECRET',
};

const ROBOTS = new URL('../public/robots.txt', import.meta.url);
// A reply of this file's own, as the handler writes one: JSON, kept nowhere.
const reply = (statusCode, body) => ({ statusCode, headers: { 'cache-control': 'no-store', 'content-type': 'application/json' },
  body: JSON.stringify(body), isBase64Encoded: false });

/** The settings as the code reads them (`POSTHOG_REGION`, ...), from the stage's parameters by their names. */
export function envOf(parameters) {
  const env = {};
  for (const [name, variable] of Object.entries(SETTING_NAMES)) if (parameters[name]) env[variable] = parameters[name];
  return env;
}

/**
 * What an instance keeps for its life, made from its settings on its first request (a deploy after a changed setting
 * makes new instances: template.yaml's SettingsRevision): PostHog's store, which keeps health's answer a minute; the
 * version feed's two addresses, from one read of PyPI kept five minutes, holding back the releases
 * `CAD_HELD_RELEASES` names (README, "Holding a release"); the notices `CAD_NOTICES` posts ("Posting a notice"); the
 * three limits, counted in the stage's table under a hash salted with this deployment's name (`salt`), so no
 * address is kept as it is and a new deployment counts afresh; and where feedback is kept (`feedback`, a
 * `feedbackStore`), none where the stage has no table for it.
 * @param {Record<string, string>} env
 * @param {{ counter?: { count(id: string, limit: number, expires: number): Promise<boolean> }, salt?: string,
 *   feedback?: ReturnType<typeof feedbackStore>, fetch?: typeof globalThis.fetch, now?: () => number }} [options]
 */
export function keptOf(env, { counter, salt = '', feedback, fetch = globalThis.fetch, now = Date.now } = {}) {
  return {
    store: posthogStore(settingsOf(env), { fetch, now }),
    // Names only: what /v1/health reports missing, so a deploy without them fails its check.
    missing: missingSettings(env),
    notices: noticesOf(env),
    ...pypiFeeds({ held: heldOf(env), fetch, now }),
    secret: env.ORIGIN_SECRET || null,
    // Who is asking to forget, reporting a failed install or sending feedback, by the address CloudFront saw.
    limiter: counter && tableLimiter(counter, { ...LIMITS.forget, name: 'forget', salt, now }),
    installLimiter: counter && tableLimiter(counter, { ...LIMITS.install, name: 'install', salt, now }),
    feedbackLimiter: counter && tableLimiter(counter, { ...LIMITS.feedback, name: 'feedback', salt, now }),
    feedback: feedback ?? null,
  };
}

// CloudFront's country for a request it cannot place is no country.
const countryOf = headers => {
  const country = headers.get('cloudfront-viewer-country');
  return typeof country === 'string' && country !== 'XX' && country !== 'ZZ' ? country : null;
};

/** An HTTP API's request (payload 2.0) as the handler's `Request`. */
export function requestOf(event) {
  const headers = new Headers();
  for (const [name, value] of Object.entries(event.headers ?? {})) {
    try { headers.set(name, String(value)); } catch { /* a name or value no header can be: not the handler's to read */ }
  }
  const method = String(event.requestContext?.http?.method ?? 'GET').toUpperCase();
  const target = `${event.rawPath || '/'}${event.rawQueryString ? `?${event.rawQueryString}` : ''}`;
  const body = event.body === undefined || event.body === null || method === 'GET' || method === 'HEAD' ? undefined
    : event.isBase64Encoded ? Buffer.from(event.body, 'base64') : event.body;
  return new Request(new URL(target.replace(/^\/+/, '/'), 'https://api.texttocad.dev'), { method, headers, body });
}

/** The handler's `Response` as the function's answer. */
export async function answerOf(response) {
  const text = response.status === 204 || response.status === 304 ? '' : await response.text();
  return { statusCode: response.status, headers: Object.fromEntries(response.headers), body: text, isBase64Encoded: false };
}

/**
 * The function: `kept()` gives what the instance keeps (asked again after a failure, so a setting that could not be
 * read is read by the next request). Each request is held to the origin secret, then answered by the handler.
 * @param {() => Promise<ReturnType<typeof keptOf>>} kept
 * @param {{ robots?: string }} [options]
 */
export function entry(kept, { robots = readFileSync(ROBOTS, 'utf8') } = {}) {
  let made;
  const settled = () => (made ??= Promise.resolve().then(kept).catch(error => { made = undefined; throw error; }));
  return async event => {
    let held;
    try {
      held = await settled();
    } catch (error) {
      // By its name alone, as every line here: a service's message can quote what it was sent.
      console.error('the settings could not be read:', (typeof error?.name === 'string' && error.name) || 'error');
      return reply(503, { error: 'not ready' });
    }
    if (!held.secret) {
      console.error('no origin secret is set: nothing is answered without one');
      return reply(503, { error: 'not ready' });
    }
    let request;
    try {
      request = requestOf(event);
    } catch {
      return reply(400, { error: 'not a request' });
    }
    if (request.headers.get(ORIGIN_SECRET) !== held.secret) return reply(403, { error: 'not through this address' });
    const { pathname } = new URL(request.url);
    // The one file served as it is: no crawler is asked here.
    if (pathname === '/robots.txt' && (request.method === 'GET' || request.method === 'HEAD')) {
      return { statusCode: 200, headers: { 'cache-control': 'public, max-age=0, must-revalidate', 'content-type': 'text/plain' },
        body: robots, isBase64Encoded: false };
    }
    const { store, missing, notices, releases, versions, limiter, installLimiter, feedbackLimiter, feedback } = held;
    return answerOf(await handle(request, store, {
      missing,
      // Where CloudFront places the request, from its IP address: passed on with the batch's events as a country,
      // and the address itself kept nowhere.
      country: countryOf(request.headers),
      versions,
      releases,
      notices,
      limiter,
      installLimiter,
      feedback,
      feedbackLimiter,
      client: clientOf(request.headers),
    }));
  };
}

// The deployed function: its settings from the stage's parameters, its limits in the stage's table, feedback in the
// stage's feedback table and bucket (aws.mjs, which asks the runtime's own AWS SDK), the salt this deployment's name
// (its package's digest and its settings' revision).
export const handler = entry(async () => {
  const { feedbackBucket, feedbackTable, readSettings, tableCounter } = await import('./aws.mjs');
  const env = envOf(await readSettings(process.env.SETTINGS_PATH));
  const { FEEDBACK_TABLE: table, FEEDBACK_BUCKET: bucket } = process.env;
  return keptOf(env, { counter: await tableCounter(process.env.LIMITS_TABLE),
    feedback: table ? feedbackStore(await feedbackTable(table), bucket ? await feedbackBucket(bucket) : undefined) : undefined,
    salt: `${process.env.CODE_DIGEST ?? ''}.${process.env.SETTINGS_REVISION ?? ''}` });
});
