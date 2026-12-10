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
 * A person may add up to three screenshots of their own (`screenshots`), as PNG, JPEG or WebP, which the form has
 * drawn again in the browser (so a photo's metadata, its location among it, is gone). Each is kept as an object of
 * the private R2 bucket `texttocad-feedback` under the report's id, and its row names them; nothing serves them.
 *
 * Anything outside that is refused (`Invalid`), not stored. An empty string or null is a field not given.
 */
import { Buffer } from 'node:buffer';
import { APP, Invalid, matches, only, oneOf } from './events.mjs';

export const SCHEMA = 1;
// Three screenshots at their largest, as base64, and the text at its longest (a message of 5000 characters, an
// email and an alert with its details: about 25 KiB).
export const MAX_FEEDBACK_BYTES = 24 * 1024 * 1024;
export const MAX_SCREENSHOTS = 3;
export const MAX_SCREENSHOT_BYTES = 5 * 1024 * 1024; // each, decoded
// The images a screenshot may be, the name each is kept under, and how its bytes begin: never SVG, GIF or anything
// a browser would run.
const IMAGES = {
  'image/png': { extension: 'png', is: bytes => starts(bytes, [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]) },
  'image/jpeg': { extension: 'jpg', is: bytes => starts(bytes, [0xff, 0xd8, 0xff]) },
  'image/webp': { extension: 'webp', is: bytes => starts(bytes, [0x52, 0x49, 0x46, 0x46]) && starts(bytes.subarray(8), [0x57, 0x45, 0x42, 0x50]) },
};
const starts = (bytes, magic) => bytes.length >= magic.length && magic.every((byte, at) => bytes[at] === byte);
// Base64 as the standard alphabet writes it, padded to whole groups of four: no `data:` prefix, no line breaks.
const BASE64 = /^[A-Za-z0-9+/]*={0,2}$/;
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
const FIELDS = ['schema', 'kind', 'message', 'email', 'source', 'version', 'platform', 'app', 'language', 'page', 'alert',
  'screenshots', 'website'];

/** A row's columns, in the order the store writes them (migrations/0001_feedback.sql). `status` is the table's own. */
export const COLUMNS = ['id', 'created_at', 'kind', 'message', 'email', 'source', 'version', 'platform', 'app', 'language', 'page',
  'alert', 'screenshots', 'country'];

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

// One screenshot: its type, and its bytes, decoded and checked to be that type.
const screenshotOf = (screenshot, name) => {
  if (!screenshot || typeof screenshot !== 'object' || Array.isArray(screenshot)) fail(`${name} is not an object`);
  only(screenshot, ['type', 'data'], name);
  const image = Object.hasOwn(IMAGES, screenshot.type) ? IMAGES[screenshot.type] : fail(`${name}.type is not png, jpeg or webp`);
  const { data } = screenshot;
  if (typeof data !== 'string' || !data || data.length % 4 || !BASE64.test(data)) fail(`${name}.data is not base64`);
  if ((data.length / 4) * 3 - (data.endsWith('==') ? 2 : data.endsWith('=') ? 1 : 0) > MAX_SCREENSHOT_BYTES) {
    fail(`${name} is larger than 5 MiB`);
  }
  // Decoded natively (node:buffer, the Worker's through `nodejs_compat`): megabytes a byte at a time would spend the
  // request's CPU time.
  const decoded = Buffer.from(data, 'base64');
  const bytes = new Uint8Array(decoded.buffer, decoded.byteOffset, decoded.byteLength);
  if (!image.is(bytes)) fail(`${name} is not a ${image.extension} image`);
  return { type: screenshot.type, extension: image.extension, bytes };
};

/**
 * A report's screenshots, as `screenshotOf` reads each: none when it has none. Given apart from the row, since they
 * are kept apart from it (`feedbackStore`).
 */
export function screenshotsOf(body) {
  const list = body?.screenshots;
  if (list === undefined || list === null) return [];
  if (!Array.isArray(list) || list.length > MAX_SCREENSHOTS) fail(`screenshots is a list of at most ${MAX_SCREENSHOTS}`);
  return list.map((screenshot, index) => screenshotOf(screenshot, `screenshots[${index}]`));
}

/**
 * The report a body is, or `Invalid`: each column of its row but the id, the time, the country and the screenshots,
 * which the handler and the store add, and `null` for a field not given. The message is kept without the space around
 * it; the alert as JSON.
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
 * The store of reports: one row a report, under its own id, in a D1 database (wrangler.jsonc: `FEEDBACK_DB`), or
 * anything that answers D1's `prepare(sql).bind(...values).run()`; and its screenshots, each an object of an R2
 * bucket (`FEEDBACK_FILES`), or anything that answers R2's `put` and `delete`, under `<id>/<n>.<png|jpg|webp>`, which
 * the row names (`screenshots`: a JSON list of `{key, type, size}`). The objects are written first, then the row: a
 * row that is not written takes its objects with it, so nothing is kept that no row names. Without a bucket, a report
 * with screenshots is not kept.
 * @param {{ prepare(sql: string): { bind(...values: unknown[]): { run(): Promise<unknown> } } }} db
 * @param {{ put(key: string, value: Uint8Array, options: object): Promise<unknown>, delete(keys: string[]): Promise<void> }} [bucket]
 * @returns {{ add(row: Record<string, string | null>, screenshots?: { type: string, extension: string, bytes: Uint8Array }[]): Promise<void> }}
 */
export function feedbackStore(db, bucket) {
  const sql = `INSERT INTO feedback (${COLUMNS.join(', ')}) VALUES (${COLUMNS.map(() => '?').join(', ')})`;
  return {
    async add(row, screenshots = []) {
      if (screenshots.length && !bucket) throw Object.assign(new Error('no bucket for screenshots'), { code: 'no_bucket' });
      const kept = screenshots.map(({ type, extension, bytes }, index) => ({ key: `${row.id}/${index + 1}.${extension}`, type, size: bytes.length }));
      const written = [];
      try {
        for (const [index, { key, type }] of kept.entries()) {
          await bucket.put(key, screenshots[index].bytes, { httpMetadata: { contentType: type } });
          written.push(key);
        }
        const values = { ...row, screenshots: kept.length ? JSON.stringify(kept) : null };
        await db.prepare(sql).bind(...COLUMNS.map(column => values[column] ?? null)).run();
      } catch (error) {
        if (written.length) {
          await bucket.delete(written).catch(failed => console.error('feedback screenshots not deleted:', failed?.name ?? 'error'));
        }
        throw error;
      }
    },
  };
}
