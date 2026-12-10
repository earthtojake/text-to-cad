/**
 * What a person sends when they press Send on a feedback form: the viewer's and the CAD app's (through the local cad
 * server, which posts it on), and the docs site's, texttocad.dev/feedback. One report, checked field by field, and
 * kept as one row of the `feedback` table (migrations/), where someone reads it.
 *
 * A report says what kind it is (`KINDS`), what the person wrote (`message`), where to reply if they want one
 * (`email`, never required), and which form sent it (`SOURCES`). The form adds what the person does not type, and
 * shows it to them before they send: cad's version, the platform, the agent app, the page's language, and on the docs
 * site the page it was sent from (`page`); for a bug from the viewer, the error card it showed (`alert`), from which
 * the viewer has already taken out every path. The host adds the country it places the request in. Never an IP
 * address or a user agent.
 *
 * Anything outside that is refused (`Invalid`), not stored. An empty string or null is a field not given.
 */
import { APP, Invalid, matches, only, oneOf } from './events.mjs';

export const SCHEMA = 1;
// A message of 5000 characters, an email and an alert with its details at their longest are about 25 KiB.
export const MAX_FEEDBACK_BYTES = 32 * 1024;
export const KINDS = new Set(['bug', 'idea', 'other']);
// The browser viewer, the CAD app in an agent app, the docs site.
export const SOURCES = new Set(['viewer', 'app', 'docs']);
// The pages that may post here from a browser, and read the answer: the docs site, at both its addresses
// (apps/docs/wrangler.jsonc). The viewer and the CAD app post through the local cad server, which is no browser.
export const ORIGINS = new Set(['https://texttocad.dev', 'https://www.texttocad.dev']);
const MAX_MESSAGE = 5000;
const MAX_EMAIL = 254; // the longest address mail can carry
// An address to reply to, by its shape alone: one @, a dot in the domain, no spaces. Whether it is real is not asked.
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
// cad's version as it names itself: `0.11.24`, `0.11.24-dev.abc`.
const VERSION = /^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$/;
const PLATFORM = /^[A-Za-z0-9._-]{1,32}$/;
// A language tag, as a browser names its language: `en`, `zh-CN`, `pt-BR`.
const LANGUAGE = /^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{1,8}){0,3}$/;
const MAX_LANGUAGE = 16;
// A path of the docs site, its query left out by the form: `/docs/cad`.
const PAGE = /^\/\S{0,199}$/;
// The error card's fields, and the longest each may be. `file` is a file's name, never a path.
const ALERT = { title: 200, message: 2000, reason: 2000, details: 16_000, file: 255 };
const FIELDS = ['schema', 'kind', 'message', 'email', 'source', 'version', 'platform', 'app', 'language', 'page', 'alert', 'website'];

/** A row's columns, in the order the store writes them (migrations/0001_feedback.sql). `status` is the table's own. */
export const COLUMNS = ['id', 'created_at', 'kind', 'message', 'email', 'source', 'version', 'platform', 'app', 'language', 'page',
  'alert', 'country'];

const fail = message => { throw new Invalid(message); };
const given = value => value !== undefined && value !== null && value !== '';
const text = (value, name, most) => {
  if (typeof value !== 'string') fail(`${name} is not text`);
  return value.length <= most ? value : fail(`${name} is longer than ${most} characters`);
};

/**
 * Whether a report filled in the docs form's hidden field (`website`), which no person sees: a bot's. It is answered
 * as if it were kept, and nothing is.
 */
export function caught(body) {
  return Boolean(body) && typeof body === 'object' && typeof body.website === 'string' && body.website.trim() !== '';
}

const alertOf = (alert, kind) => {
  if (kind !== 'bug') fail('alert: only a bug has one');
  if (!alert || typeof alert !== 'object' || Array.isArray(alert)) fail('alert is not an object');
  only(alert, Object.keys(ALERT), 'alert');
  if (!given(alert.title) || (typeof alert.title === 'string' && !alert.title.trim())) fail('alert has no title');
  const read = {};
  for (const [key, most] of Object.entries(ALERT)) {
    if (given(alert[key])) read[key] = text(alert[key], `alert.${key}`, most);
  }
  if (read.file !== undefined && /[/\\]/.test(read.file)) fail('alert.file is a path, not a name');
  return read;
};

/**
 * The report a body is, or `Invalid`: each column of its row but the id, the time and the country, which the handler
 * adds, and `null` for a field not given. The message is kept without the space around it; the alert as JSON.
 */
export function feedbackOf(body) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) fail('feedback is an object');
  only(body, FIELDS, 'the feedback');
  if (body.schema !== SCHEMA) fail(`schema is not ${SCHEMA}`);
  const kind = oneOf(body.kind, KINDS, 'kind');
  const message = text(body.message ?? '', 'message', Infinity).trim();
  if (!message) fail('message is empty');
  if (message.length > MAX_MESSAGE) fail(`message is longer than ${MAX_MESSAGE} characters`);
  const source = oneOf(body.source, SOURCES, 'source');
  const row = { kind, message, email: null, source, version: null, platform: null, app: null, language: null, page: null, alert: null };
  if (given(body.email)) {
    const email = text(body.email, 'email', MAX_EMAIL).trim();
    row.email = EMAIL.test(email) ? email : fail('email is not an address');
  }
  if (given(body.version)) row.version = matches(body.version, VERSION, 'version');
  if (given(body.platform)) row.platform = matches(body.platform, PLATFORM, 'platform');
  if (given(body.app)) row.app = matches(body.app, APP, 'app');
  if (given(body.language)) {
    row.language = typeof body.language === 'string' && body.language.length <= MAX_LANGUAGE ? matches(body.language, LANGUAGE, 'language')
      : fail('language is not one');
  }
  if (given(body.page)) {
    if (source !== 'docs') fail('page: only the docs site sends one');
    row.page = matches(body.page, PAGE, 'page');
  }
  if (given(body.alert)) row.alert = JSON.stringify(alertOf(body.alert, kind));
  if (body.website !== undefined && body.website !== null && typeof body.website !== 'string') fail('website is not text');
  return row;
}

/**
 * The headers that let `origin` read an answer, or null for an origin that may not: for a preflight, which methods
 * and headers it may send too, and for how long a browser may keep that.
 * @param {string} origin
 * @param {{ preflight?: boolean }} [options]
 */
export function corsOf(origin, { preflight = false } = {}) {
  if (!ORIGINS.has(origin)) return null;
  const headers = { 'access-control-allow-origin': origin, vary: 'Origin' };
  if (preflight) {
    Object.assign(headers, { 'access-control-allow-methods': 'POST', 'access-control-allow-headers': 'Content-Type',
      'access-control-max-age': '86400' });
  } else {
    // So the form can tell a person when to try again.
    headers['access-control-expose-headers'] = 'Retry-After';
  }
  return headers;
}

/**
 * The store of reports, over a D1 database (wrangler.jsonc: `FEEDBACK_DB`), or anything that answers D1's
 * `prepare(sql).bind(...values).run()`: one row a report, under its own id.
 * @param {{ prepare(sql: string): { bind(...values: unknown[]): { run(): Promise<unknown> } } }} db
 * @returns {{ add(row: Record<string, string | null>): Promise<void> }}
 */
export function feedbackStore(db) {
  const sql = `INSERT INTO feedback (${COLUMNS.join(', ')}) VALUES (${COLUMNS.map(() => '?').join(', ')})`;
  return {
    async add(row) {
      await db.prepare(sql).bind(...COLUMNS.map(column => row[column] ?? null)).run();
    },
  };
}
