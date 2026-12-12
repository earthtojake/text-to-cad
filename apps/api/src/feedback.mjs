/**
 * What a person sends when they press Send on a feedback form, the viewer's or the CAD app's, which the viewer
 * service it was served by posts on: no browser posts here. One report, checked field by field, and kept as one item
 * of the stage's feedback table (template.yaml: `Feedback`), where someone reads it.
 *
 * A report says what kind it is (`KINDS`), what the person wrote (`message`), where to reply if they want one
 * (`email`, never required; `message` too, on a bug that carries its error card), and which form sent it (`SOURCES`). The form adds what the person does not type, and
 * shows it to them before they send: cad's version, the platform, the agent app and the page's language; for a bug,
 * the error card the viewer showed (`alert`), from which it has already taken out every path. The host adds the
 * country it places the request in. Never an IP address or a user agent.
 *
 * A person may add up to three screenshots of their own (`screenshots`), as PNG, JPEG or WebP, which the form has
 * drawn again before sending (so a photo's metadata, its location among it, is gone). Each is kept as an object of
 * the stage's private feedback bucket (template.yaml: `FeedbackFiles`) under the report's id, and its item names
 * them; nothing serves them.
 *
 * Anything outside that is refused (`Invalid`), not stored. An empty string or null is a field not given.
 */
import { Buffer } from 'node:buffer';
import { APP, Invalid, matches, only, oneOf } from './events.mjs';

export const SCHEMA = 1;
// What can arrive: this function is handed a request inside its invocation's event, at most 6 MB (Lambda's payload), a
// JSON body in it as text. The event's own wrapping (the request's headers, the client's address, the route's context)
// is given 64 KiB, so a report is at most 6,000,000 - 65,536 = 5,934,464 bytes (MAX_FEEDBACK_BYTES), one past it 413
// in the API's words before it is read. Of that, the text of a report at its longest is about 25,500 characters (a
// message of 5000, an alert's 20,455, an email's 254 and the short fields), 3 bytes each at most in UTF-8: 96 KiB is
// given it. The rest is screenshots, base64 being 4/3 of their bytes: (5,934,464 - 98,304) * 3 / 4 = 4,377,120 bytes
// decoded (MAX_SCREENSHOT_BYTES), which one may take whole, the body's ceiling holding them together. A viewer service
// sends a page's report on within the same ceiling less 1 KiB for what it adds (cad/_service/feedback.py), and a page
// holds its screenshots to 4 MiB together.
const LAMBDA_REQUEST_BYTES = 6_000_000;
const EVENT_BYTES = 64 * 1024;
const TEXT_BYTES = 96 * 1024;
export const MAX_FEEDBACK_BYTES = LAMBDA_REQUEST_BYTES - EVENT_BYTES;
export const MAX_SCREENSHOTS = 3;
export const MAX_SCREENSHOT_BYTES = Math.floor((MAX_FEEDBACK_BYTES - TEXT_BYTES) * 3 / 4); // one, decoded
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
// The browser viewer, the CAD app in an agent app.
export const SOURCES = new Set(['viewer', 'app']);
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
// The error card's fields, and the longest each may be. `file` is a file's name, never a path.
const ALERT = { title: 200, message: 2000, reason: 2000, details: 16_000, file: 255 };
const FIELDS = ['schema', 'kind', 'message', 'email', 'source', 'version', 'platform', 'app', 'language', 'alert', 'screenshots'];

/** A report's fields, as its item holds them, each a string or null; the store adds `status`, `new` until someone has
 * read it (`feedbackStore`). */
export const COLUMNS = ['id', 'created_at', 'kind', 'message', 'email', 'source', 'version', 'platform', 'app', 'language', 'alert',
  'screenshots', 'country'];

const fail = message => { throw new Invalid(message); };
const given = value => value !== undefined && value !== null && value !== '';
const text = (value, name, most) => {
  if (typeof value !== 'string') fail(`${name} is not text`);
  return value.length <= most ? value : fail(`${name} is longer than ${most} characters`);
};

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
    fail(`${name} is larger than ${MAX_SCREENSHOT_BYTES} bytes`);
  }
  // Decoded natively (node:buffer): megabytes a byte at a time would spend the request's time.
  const decoded = Buffer.from(data, 'base64');
  const bytes = new Uint8Array(decoded.buffer, decoded.byteOffset, decoded.byteLength);
  if (!image.is(bytes)) fail(`${name} is not a ${image.extension} image`);
  return { type: screenshot.type, extension: image.extension, bytes };
};

/**
 * A report's screenshots, as `screenshotOf` reads each: none when it has none. Given apart from the item, since they
 * are kept apart from it (`feedbackStore`).
 */
export function screenshotsOf(body) {
  const list = body?.screenshots;
  if (list === undefined || list === null) return [];
  if (!Array.isArray(list) || list.length > MAX_SCREENSHOTS) fail(`screenshots is a list of at most ${MAX_SCREENSHOTS}`);
  return list.map((screenshot, index) => screenshotOf(screenshot, `screenshots[${index}]`));
}

/**
 * The report a body is, or `Invalid`: each field of its item but the id, the time, the country and the screenshots,
 * which the handler and the store add, and `null` for a field not given. The message is kept without the space around
 * it; the alert as JSON.
 */
export function feedbackOf(body) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) fail('feedback is an object');
  only(body, FIELDS, 'the feedback');
  if (body.schema !== SCHEMA) fail(`schema is not ${SCHEMA}`);
  const kind = oneOf(body.kind, KINDS, 'kind');
  // A bug sent from the viewer's error card may say nothing more: the error is the report. Any other needs words.
  const message = text(body.message ?? '', 'message', Infinity).trim() || null;
  if (!message && !given(body.alert)) fail('message is empty');
  if (message && message.length > MAX_MESSAGE) fail(`message is longer than ${MAX_MESSAGE} characters`);
  const source = oneOf(body.source, SOURCES, 'source');
  const row = { kind, message, email: null, source, version: null, platform: null, app: null, language: null, alert: null };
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
  if (given(body.alert)) row.alert = JSON.stringify(alertOf(body.alert, kind));
  return row;
}

/**
 * The store of reports: one item a report, under its own id, in a table (aws.mjs: `feedbackTable`, the stage's
 * DynamoDB table), or anything that answers `put(item)`; and its screenshots, each an object of a bucket
 * (`feedbackBucket`, the stage's private S3 bucket), or anything that answers `put(key, bytes, type)` and
 * `delete(keys)`, under `<id>/<n>.<png|jpg|webp>`, which the item names (`screenshots`: a JSON list of
 * `{key, type, size}`). The item is every field of `COLUMNS`, null where not given, and `status`, `new`. The objects
 * are written first, then the item: an item that is not written takes its objects with it, so nothing is kept that
 * no item names. Without a bucket, a report with screenshots is not kept.
 * @param {{ put(item: Record<string, string | null>): Promise<unknown> }} table
 * @param {{ put(key: string, bytes: Uint8Array, type: string): Promise<unknown>, delete(keys: string[]): Promise<unknown> }} [bucket]
 * @returns {{ add(row: Record<string, string | null>, screenshots?: { type: string, extension: string, bytes: Uint8Array }[]): Promise<void> }}
 */
export function feedbackStore(table, bucket) {
  return {
    async add(row, screenshots = []) {
      if (screenshots.length && !bucket) throw Object.assign(new Error('no bucket for screenshots'), { code: 'no_bucket' });
      const kept = screenshots.map(({ type, extension, bytes }, index) => ({ key: `${row.id}/${index + 1}.${extension}`, type, size: bytes.length }));
      const written = [];
      try {
        for (const [index, { key, type }] of kept.entries()) {
          await bucket.put(key, screenshots[index].bytes, type);
          written.push(key);
        }
        const values = { ...row, screenshots: kept.length ? JSON.stringify(kept) : null };
        await table.put({ ...Object.fromEntries(COLUMNS.map(column => [column, values[column] ?? null])), status: 'new' });
      } catch (error) {
        if (written.length) {
          await bucket.delete(written).catch(failed => console.error('feedback screenshots not deleted:', failed?.name ?? 'error'));
        }
        throw error;
      }
    },
  };
}
