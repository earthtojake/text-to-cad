// A share (`cad-share/3`): one document's files kept by a share service, every object of it sealed, for a page to open
// by a link that is the share's address alone:
//
//   https://<service>/<id>                  the view: the page reads the share's manifest, then the packs it reads
//   https://<service>/<id>#delete=<secret>  the page that deletes the share
//
// `<id>` is 16 random bytes and `<secret>` 32, each base64url with no padding (22 and 43 characters). The id is
// the capability: the key the share is sealed with is derived from it (HKDF-SHA256 over the id's text, the salt
// `cad-share/3`, the info `key`), by the service and by the page alone, so no link holds a key and nothing keeps
// one. A stored object is `IV || AES-256-GCM(key, IV, plaintext, AAD)`, the IV 12 bytes and the tag at the end,
// its AAD naming what it is (`cad-share/3 manifest`, `cad-share/3 pack <pack id>`), so neither stands in for the
// other.
//
// A share is its document's files: the share's manifest names the document (its kind, its name and its own file among
// the files, and of a robot what its page needs beside them to find each file its description names), and lists every
// file by its path, with its size, its SHA-256 and where its gzip member lies: one or more ranges of packs, joined in
// order. Beside them it may list the source that made the document (`source`), which the service's zip holds
// (`/<id>.zip`) and no page reads. A pack is named by the SHA-256 of its bytes and never changes, so the browser keeps
// it, and a document shared again fetches only the packs it lacks. A file is read here by fetching each pack it names
// once, opening it, joining the ranges, gunzipping them (`DecompressionStream`) and checking the size and the SHA-256
// (`openShareFiles`); the packs of the document's own file are fetched ahead as soon as the manifest is read, a few at
// a time, so a whole model arrives at full speed while each read takes what has come. Then the document opens from its
// files as files in hand do (`openLocalDocument`). No pack only the source names is ever fetched.
//
// A hosted service's document (an account's own) and share, each at `/p/<id>`, are the same files under a manifest
// that is not sealed (`cad-file/1`: the share's, plain JSON, its packs stored as they are), a revision at a time: read
// by the same reader, through the page's one memory of files, and a document's page follows its revisions
// (`openHosted`).
//
// Failures are told apart by `code`: SHARE_DAMAGED, a manifest that does not open or is not one, or a file that is
// not what the manifest says (a pack that does not open, a range past its end, bytes that are no gzip member or not
// the file's size or SHA-256); SHARE_UNAVAILABLE, a pack the service did not give, which may pass; SHARE_UNSUPPORTED,
// a document this viewer does not open (a kind it has no reader for, files its reader refuses). What the service
// answers for the manifest (a share it has none of, a refusal) is the host's read's own failure, passed on as it is.

import { LOCAL_DOCUMENT_KINDS, openFilesDocument, openLocalDocument } from './localFiles.js';
import { createFileCache } from './fileCache.js';
import { missingDocument } from './engineDocuments.js';
import { createViewCoreAt, viewCoreBudget } from '../lib/xbf/libcad.js';
import { normalizePath } from '../lib/urdf/meshReference.js';
import { DOCUMENT_TYPE_REGISTRY } from '../lib/documentTypes.generated.js';

/** The format of a share's manifest, sealed: a share's manifest of another is refused, as a damaged link. */
export const SHARE_FORMAT = 'cad-share/3';
/** The format of a hosted revision's manifest: a share's, unsealed, under its own name. */
export const FILE_FORMAT = 'cad-file/1';
/** How often a hosted document's page asks whether its document moved on, while it is visible. */
export const HOSTED_POLL_MS = 3000;
/** A share's id: 16 random bytes, base64url without padding. */
export const SHARE_ID_PATTERN = /^[A-Za-z0-9_-]{22}$/;
/** The most packs fetched at a time, ahead of the reads or for them. */
export const SHARE_PREFETCH = 6;
/** A manifest that does not open or is not one, or a file not as it says: the link is damaged. */
export const SHARE_DAMAGED = 'share-damaged';
/** A pack the service did not give (no network, a refusal, none by that id): reading it again may work. */
export const SHARE_UNAVAILABLE = 'share-unavailable';
/** A share whose document this viewer does not open. */
export const SHARE_UNSUPPORTED = 'share-unsupported';
/** A shared file larger than this device lets the page read, or a share that would hold more than that, twice. */
export const SHARE_TOO_LARGE = 'share-too-large';

// A delete or write secret: 32 random bytes, base64url without padding.
const SECRET_PATTERN = /^[A-Za-z0-9_-]{43}$/;
const HEX_SHA256 = /^[0-9a-f]{64}$/;
// What a share's manifest holds, and nothing else (`source` where the source travels with the files), and what its
// document holds (of a robot, `urdf`, `packages`, `references` and `leftOut` beside the rest).
const MANIFEST_MEMBERS = new Set(['format', 'name', 'document', 'files', 'source']);
const DOCUMENT_MEMBERS = new Set(['kind', 'name', 'file', 'urdf', 'packages', 'references', 'leftOut']);
const KIND = /^[a-z0-9_]{1,32}$/;
// How a refusal names the manifest of each format.
const MANIFEST_WORDS = Object.freeze({
  [SHARE_FORMAT]: { the: "the share's manifest", a: "a share's manifest" },
  [FILE_FORMAT]: { the: "the document's manifest", a: "a document's manifest" },
});
// A manifest's limits: the files it lists over both its maps, a path's length, the document's name in characters.
const MAX_FILES = 200_000;
const MAX_PATH_BYTES = 1024;
const MAX_NAME = 200;
const IV_BYTES = 12;
const TAG_BYTES = 16;
const MANIFEST_AAD = `${SHARE_FORMAT} manifest`;
const encoder = new TextEncoder();
const text = new TextDecoder('utf-8', { fatal: true });

const damaged = (detail, cause) => Object.assign(new Error(`This link is damaged: ${detail}`),
  { code: SHARE_DAMAGED, ...(cause ? { cause } : {}) });
const abortError = () => new DOMException('The operation was aborted.', 'AbortError');
function checkSignal(signal) { if (signal?.aborted) throw abortError(); }
const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const isCount = value => Number.isSafeInteger(value) && value >= 0;
const isDigest = value => typeof value === 'string' && HEX_SHA256.test(value);
/** Whether `value` is text (no lone surrogate) of `least` to `most` characters, each counted as one code point. */
function isText(value, least, most) {
  // A code point is at most two UTF-16 units: a string longer than twice `most` has more than `most` of them.
  if (typeof value !== 'string' || value.length > 2 * most || /\p{Cs}/u.test(value)) return false;
  const characters = [...value].length;
  return characters >= least && characters <= most;
}
/** A value as a refusal names it: in JSON, cut short where it is long. */
const quote = value => (JSON.stringify(typeof value === 'string' ? value.slice(0, 80) : value) ?? 'nothing').slice(0, 80);
const hex = bytes => Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');

/** Base64url without padding as bytes, or null where it is none. */
function base64url(value) {
  if (typeof value !== 'string' || !/^[A-Za-z0-9_-]*$/.test(value) || value.length % 4 === 1) return null;
  const binary = atob(value.replaceAll('-', '+').replaceAll('_', '/') + '='.repeat((4 - (value.length % 4)) % 4));
  return Uint8Array.from(binary, char => char.charCodeAt(0));
}

/**
 * What a page's address says of a share, or null where it names none: its path exactly one share id, and its
 * fragment `delete=<secret>` (the page that deletes it) or anything else (the view: the address alone opens it, so
 * a fragment it once carried, such as a key, is passed over). A path of anything else is the page's other modes'.
 * The secret is as the address spells it, checked only when it is used (`isShareSecret`).
 * @param {string | URL} href  The page's address.
 * @returns {{ id: string } | { id: string, deleteSecret: string } | null}
 */
export function readShareAddress(href) {
  const address = new URL(String(href));
  const id = address.pathname.slice(1);
  if (!SHARE_ID_PATTERN.test(id)) return null;
  const said = /^delete=(.*)$/s.exec(address.hash.slice(1));
  return said ? { id, deleteSecret: said[1] } : { id };
}

/** Whether `value` has a delete or write secret's form (43 base64url characters, 32 bytes). */
export function isShareSecret(value) {
  return SECRET_PATTERN.test(String(value ?? '')) && base64url(value)?.length === 32;
}

/**
 * 32 bytes derived from share `id` with HKDF-SHA256: the input the UTF-8 bytes of the id's text, the salt those of
 * `cad-share/3` (the format's own name, `SHARE_FORMAT`: one string, which moves with the format), the info those of `info`: `key`, the AES-256-GCM key the share is sealed with, or `name`, the
 * share's storage name at its service (written as hex).
 * @param {string} id
 * @param {'key' | 'name'} info
 * @returns {Promise<Uint8Array>}
 */
export async function deriveShareBits(id, info) {
  const input = await crypto.subtle.importKey('raw', encoder.encode(id), 'HKDF', false, ['deriveBits']);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: 'HKDF', hash: 'SHA-256', salt: encoder.encode(SHARE_FORMAT),
    info: encoder.encode(info) }, input, 256));
}

/** The plaintext of a sealed object (`IV || ciphertext-and-tag`) with its `aad`, or SHARE_DAMAGED saying `what` did not open. */
async function unseal(key, sealed, aad, what) {
  const bytes = sealed instanceof Uint8Array ? sealed : new Uint8Array(sealed);
  if (bytes.byteLength < IV_BYTES + TAG_BYTES) throw damaged(`${what} does not open.`);
  try {
    return new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: bytes.subarray(0, IV_BYTES),
      additionalData: encoder.encode(aad), tagLength: 128 }, key, bytes.subarray(IV_BYTES)));
  } catch (error) {
    throw damaged(`${what} does not open.`, error);
  }
}

/** Whether `path` names a file inside a folder: relative, `/` separated, no empty, `.` or `..` segment, not too long. */
function relativePath(path) {
  if (!path || path.startsWith('/') || path.includes('\\') || path.includes(':') || UNPRINTABLE.test(path)) return false;
  if (encoder.encode(path).byteLength > MAX_PATH_BYTES) return false;
  return path.split('/').every(segment => segment !== '' && segment !== '.' && segment !== '..' && !isControl(segment));
}

// What no path holds, by explicit ranges of code points (`cad push`'s, `cad clone`'s and the service's: the same
// ranges), so every runtime judges alike: C0 and C1 controls and DEL, every space but the ASCII one, the invisible and
// format characters, surrogates and the two noncharacters at a plane's end.
const UNPRINTABLE = /[\u0000-\u001f\u007f-\u00a0\u00ad\u034f\u061c\u115f-\u1160\u1680\u17b4-\u17b5\u180b-\u180f\u2000-\u200f\u2028-\u202f\u205f-\u206f\u3000\u3164\ud800-\udfff\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb\ufffe-\uffff\u{1bca0}-\u{1bca3}\u{1d173}-\u{1d17a}\u{e0000}-\u{e0fff}]/u;
// A version control's folders, whose settings run commands where an import writes them (and Windows' short names of
// them); the code points HFS+ ignores in a name; a repository's bare form, `HEAD` beside `objects` and `refs`.
const VERSION_CONTROL = new Set(['.git', '.hg', '.svn', '.bzr', '_darcs', '.jj', '.pijul', '.fslckout', '_fossil_']);
const CONTROL_SHORT = /^(?:git|hg|svn|bzr|jj|pijul|fslcko)~[0-9]+$/;
const HFS_IGNORED = /[\u200c-\u200f\u202a-\u202e\u206a-\u206f\ufeff]/gu;
// The names a share's source never holds: what Python runs at start-up, and each agent's instructions file.
const UNSAFE_SOURCE = new Set(['sitecustomize.py', 'usercustomize.py', 'agents.md', 'agents.override.md', 'agent.md',
  'claude.md', 'claude.local.md', 'gemini.md', 'warp.md', 'qwen.md', 'crush.md', 'copilot-instructions.md']);
const DEVICES = new Set(['con', 'prn', 'aux', 'nul', 'conin$', 'conout$',
  ...['com', 'lpt'].flatMap(port => [...'0123456789\u00b9\u00b2\u00b3'].map(digit => port + digit))]);

/** A path's segment as every rule of a name compares it, by the recipe `cad push`, `cad clone` and the service follow
 * too: without what HFS+ ignores, before an NTFS stream's `:`, NFKC, `İ` and `ı` as `i`, without the dots and spaces
 * Windows drops from a name's end, its ASCII letters in lower case. */
const folded = segment => segment.replace(HFS_IGNORED, '').split(':')[0].normalize('NFKC').replace(/[\u0130\u0131]/g, 'i')
  .replace(/[. ]+$/, '').replace(/[A-Z]/g, letter => letter.toLowerCase());
const isControl = segment => VERSION_CONTROL.has(folded(segment)) || CONTROL_SHORT.test(folded(segment));
/** Whether Windows holds a file of the name `segment`. */
const windowsHolds = segment => segment !== '' && !/[<>"|?*]/.test(segment) && !/[. ]$/.test(segment)
  && !DEVICES.has(folded(segment).split('.')[0].replace(/^ +| +$/g, ''));

/** Whether a share's source may hold a file at `path` (a path a share takes): no hidden segment, no `__pycache__`,
 * nothing Windows cannot name, and no file Python runs on its own (a start-up file, a `.pth`, compiled code) or an
 * agent reads as its instructions. The same rule as `cad push`'s, `cad clone`'s and the service's. */
function sourceName(path) {
  const parts = path.split('/');
  const name = folded(parts.at(-1));
  return parts.every(part => !part.startsWith('.') && windowsHolds(part) && folded(part) !== '__pycache__')
    && !UNSAFE_SOURCE.has(name) && !/\.(?:pyc|pyo|so|pyd|fwork|dll|dylib|pth|exe|com|bat|cmd|ps1)$/.test(name);
}

/** The path of a `HEAD` among `paths` beside an `objects` and a `refs` folder, which git takes for a repository; or
 * null. */
function bareHead(paths) {
  const folders = new Map();
  for (const path of paths) {
    const parts = path.split('/');
    parts.forEach((part, depth) => {
      const folder = parts.slice(0, depth).join('/');
      if (!folders.has(folder)) folders.set(folder, new Map());
      const names = folders.get(folder);
      if (!names.has(folded(part))) names.set(folded(part), depth === parts.length - 1 ? path : '');
    });
  }
  for (const names of folders.values()) {
    if (names.get('head') && names.has('objects') && names.has('refs')) return names.get('head');
  }
  return null;
}

/** Whether `value` is a record of paths (or names) to paths, each text of at most MAX_PATH_BYTES. */
const isPaths = value => isObject(value) && Object.entries(value).every(([key, path]) => isText(key, 1, MAX_PATH_BYTES) && isText(path, 1, MAX_PATH_BYTES));

/**
 * The manifest this reader believes, a share's (`cad-share/3`) or a hosted revision's (`cad-file/1`, `format`), and
 * nothing else, each refusal a damaged link saying what: its `format` the one asked for; its `name` (1 to 200 characters of text, no control character); its `document` (its kind, a
 * type's id; its name, as the share's; its own file, one of its files; of a robot, `urdf`, one of its files, `packages`
 * and `references`, names to paths, and `leftOut`, each file left out with its name, reason and words); its `files`,
 * and, where the source travels with them, its `source`, never a path of both, each file with its SHA-256, its size and
 * the ranges of packs that hold its gzip member, at most 200,000 over both.
 * @returns {import('./types.js').ShareManifest}
 */
function readShareManifest(value, format = SHARE_FORMAT) {
  const said = MANIFEST_WORDS[format];
  if (!isObject(value)) throw damaged(`${said.the} is not an object.`);
  if (value.format !== format) throw damaged(`${said.the} is ${JSON.stringify(value.format ?? null)}, not ${format}.`);
  const other = Object.keys(value).find(member => !MANIFEST_MEMBERS.has(member));
  if (other !== undefined) throw damaged(`${said.the} holds ${quote(other)}, which ${said.a} does not.`);
  const { name, document, files } = value;
  const source = value.source ?? {};
  if (!isObject(files)) throw damaged(`${said.the} lists no files.`);
  if (!isObject(source)) throw damaged(`${said.the} lists its source as no map of files.`);
  if (!isText(name, 1, MAX_NAME) || /\p{Cc}/u.test(name)) {
    throw damaged(`${said.the} names its document ${quote(name)}, not 1 to ${MAX_NAME} characters of text.`);
  }
  if (!isObject(document) || Object.keys(document).some(member => !DOCUMENT_MEMBERS.has(member))
    || typeof document.kind !== 'string' || !KIND.test(document.kind) || !isText(document.name, 1, MAX_NAME) || /\p{Cc}/u.test(document.name)
    || typeof document.file !== 'string' || !Object.hasOwn(files, document.file)) {
    throw damaged(`${said.the} names no document among its files: its kind, its name and its own file.`);
  }
  if (('urdf' in document && !(typeof document.urdf === 'string' && Object.hasOwn(files, document.urdf)))
    || ('packages' in document && !isPaths(document.packages)) || ('references' in document && !isPaths(document.references))
    || ('leftOut' in document && !(Array.isArray(document.leftOut)
      && document.leftOut.every(left => isObject(left) && ['name', 'reason', 'said'].every(key => isText(left[key], 0, MAX_PATH_BYTES)))))) {
    throw damaged(`${said.the} says of its robot what no robot's files are.`);
  }
  const count = Object.keys(files).length + Object.keys(source).length;
  if (count > MAX_FILES) throw damaged(`${said.the} lists ${count} files, more than ${MAX_FILES}.`);
  if (Object.keys(source).length && document.kind !== 'xbf') throw damaged(`${said.the} lists a source beside no model.`);
  for (const [map, where] of [[files, 'its files'], [source, 'its source']]) {
    for (const [path, file] of Object.entries(map)) {
      if (!relativePath(path)) throw damaged(`${said.the} names ${quote(path)} in ${where}, which is no path inside a folder.`);
      if (map === source && Object.hasOwn(files, path)) throw damaged(`${said.the} names ${quote(path)} in its files and in its source.`);
      if (map === source && !sourceName(path)) throw damaged(`${said.the} names ${quote(path)} in its source, which no source holds.`);
      const ranges = isObject(file) ? file.at : null;
      if (!isDigest(file?.sha256) || !isCount(file.bytes) || !Array.isArray(ranges) || !ranges.length
        || !ranges.every(range => Array.isArray(range) && range.length === 3 && isDigest(range[0]) && isCount(range[1]) && isCount(range[2]))) {
        throw damaged(`${said.the} gives ${quote(path)} in ${where} no SHA-256, size and ranges of packs.`);
      }
    }
  }
  const bare = bareHead([...Object.keys(files), ...Object.keys(source)]);
  if (bare !== null) throw damaged(`${said.the} names ${quote(bare)} beside objects and refs, a repository's bare form.`);
  const seen = new Map();
  for (const path of [...Object.keys(files), ...Object.keys(source)]) {
    const key = path.split('/').map(segment => folded(segment).toLowerCase()).join('/');
    if (seen.has(key)) throw damaged(`${said.the} names ${quote(seen.get(key))} and ${quote(path)}, one file where a system compares names without their case.`);
    seen.set(key, path);
  }
  return value;
}

/** `promise`, which others share: `signal` stops this asker waiting for it, and leaves it to them. */
function abandonable(promise, signal) {
  if (!signal) return promise;
  return new Promise((resolve, reject) => {
    const stop = () => reject(abortError());
    if (signal.aborted) { stop(); return; }
    signal.addEventListener('abort', stop, { once: true });
    promise.then(resolve, reject).finally(() => signal.removeEventListener('abort', stop));
  });
}

// The most a gzip member inflates to: deflate's best is 1032 to 1 (258 bytes from each 2-bit code), plus a member's own
// framing. A size the manifest claims past that of the bytes the packs hold for it is a lie, never allocated.
const GZIP_MOST_RATIO = 1032;
const GZIP_SLACK_BYTES = 1024;
/**
 * The most one shared file may be, however it is packed: what the page's reader may hold on this device
 * (`viewCoreBudget`), as no file larger can be read there. And the most a share's files may inflate to together, for
 * the page's life: twice that.
 */
export const shareFileMaxBytes = () => viewCoreBudget();

/**
 * The file `path` whose gzip member is `ranges`, joined: exactly `size` bytes, or SHARE_DAMAGED. The size the manifest
 * claims is held to what the ranges can inflate to before anything is kept, and the inflated bytes are kept as they
 * come, never in a buffer of the claimed size: a stream that passes the claim stops there.
 */
async function gunzip(ranges, size, path, signal, admit = () => {}, said = MANIFEST_WORDS[SHARE_FORMAT]) {
  const packed = ranges.reduce((sum, range) => sum + range.byteLength, 0);
  if (size > packed * GZIP_MOST_RATIO + GZIP_SLACK_BYTES) {
    throw damaged(`${path} is said to be ${size} bytes, more than its ${packed} packed bytes can hold.`);
  }
  if (size > shareFileMaxBytes()) {
    throw Object.assign(new Error(`${path} is ${Math.round(size / 2 ** 20)} MB: more than this device lets the page read.`),
      { code: SHARE_TOO_LARGE });
  }
  admit();
  // Inflated into one buffer of the size the manifest gives, now that it is held to what the packs and the device allow:
  // never a copy of it.
  const reader = new Blob(ranges).stream().pipeThrough(new DecompressionStream('gzip')).getReader();
  const file = new Uint8Array(size);
  let at = 0;
  try {
    for (;;) {
      checkSignal(signal);
      const { done, value } = await reader.read();
      if (done) break;
      if (value.byteLength > size - at) throw damaged(`${path} holds more than the ${size} bytes ${said.the} says.`);
      file.set(value, at);
      at += value.byteLength;
    }
  } catch (error) {
    void reader.cancel().catch(() => {});
    if (error?.code === SHARE_DAMAGED || error?.name === 'AbortError') throw error;
    throw damaged(`${path} is no whole gzip member.`, error);
  }
  if (at !== size) throw damaged(`${path} is ${at} bytes; ${said.the} says ${size}.`);
  return file;
}

/**
 * The files a manifest lists (`files`: each path to its SHA-256, size and ranges of packs), each read from the packs
 * that hold it (`pack`, the service's read of one), opened (`open(id, bytes)`: a share's unsealed with its key, a hosted
 * pack as it came): `read(path)`, its bytes, checked. Each pack is fetched once and kept while the reader is (a pack
 * that did not come is asked for again by the next read of it); from the start the packs of `first` (the document's own
 * file, unless the page holds it already) are fetched ahead, SHARE_PREFETCH at a time, and a read's packs go to the head
 * of the line. No pack is fetched but for a file of `files`. `dispose()` stops what is under way and lets the packs go.
 * @param {import('./types.js').ShareManifest['files']} files
 * @param {{ open: (id: string, bytes: ArrayBuffer) => Promise<Uint8Array> | Uint8Array,
 *   pack: import('./types.js').ShareService['pack'], first: string | null, said: { the: string } }} options
 */
function shareReader(files, { open, pack: fetchPack, first, said }) {
  const lifetime = new AbortController();
  /** Each pack asked for, by its id: its bytes, opened, once they come. */
  const packs = new Map();
  /** The packs asked for and not yet fetched, in the order they will be. */
  const line = [];
  let fetching = 0;

  function held(id) {
    let pack = packs.get(id);
    if (!pack) {
      let settle;
      const bytes = new Promise((resolve, reject) => { settle = { resolve, reject }; });
      // A pack fetched ahead that nothing reads yet fails no one.
      bytes.catch(() => {});
      pack = { bytes, settle, started: false };
      packs.set(id, pack);
    }
    return pack;
  }
  function start(id, pack) {
    pack.started = true;
    fetching += 1;
    (async () => open(id, await fetchPack(id, { signal: lifetime.signal })))()
      .then(pack.settle.resolve, error => {
        if (packs.get(id) === pack) packs.delete(id);
        pack.settle.reject(error);
      })
      .finally(() => { fetching -= 1; pump(); });
  }
  function pump() {
    while (fetching < SHARE_PREFETCH && line.length && !lifetime.signal.aborted) {
      const id = line.shift();
      const pack = packs.get(id);
      if (pack && !pack.started) start(id, pack);
    }
  }
  /** The opened bytes of each of the packs `ids`, in order; `first`, ahead of the line. */
  function want(ids, ahead) {
    const wanted = ids.map(held);
    const waiting = ids.filter((id, index) => !wanted[index].started);
    for (const id of waiting) { const at = line.indexOf(id); if (at >= 0) line.splice(at, 1); }
    if (ahead) line.unshift(...waiting); else line.push(...waiting);
    pump();
    return wanted.map(pack => pack.bytes);
  }
  if (first !== null) want([...new Set(files[first].at.map(([id]) => id))], false);

  // What the share's files have inflated to so far (`read`'s bound).
  let inflated = 0;
  return {
    async read(path, { signal } = {}) {
      checkSignal(signal);
      if (lifetime.signal.aborted) throw abortError();
      const entry = Object.hasOwn(files, path) ? files[path] : null;
      if (!entry) return null;
      const ids = [...new Set(entry.at.map(([id]) => id))];
      const opened = new Map();
      try {
        const bytes = await Promise.all(want(ids, true).map(promise => abandonable(promise, signal)));
        ids.forEach((id, index) => opened.set(id, bytes[index]));
      } catch (error) {
        if (error?.name === 'AbortError' || error?.code === SHARE_DAMAGED) throw error;
        throw Object.assign(new Error(`This shared model's ${path} could not be fetched: ${error?.message || error}`),
          { code: SHARE_UNAVAILABLE, cause: error });
      }
      const ranges = entry.at.map(([id, offset, length]) => {
        const bytes = opened.get(id);
        if (offset + length > bytes.byteLength) throw damaged(`${path} lies past the end of the pack ${id}.`);
        return bytes.subarray(offset, offset + length);
      });
      // What the share's files inflate to together, for the page's life, is held to twice what one may be.
      const file = await gunzip(ranges, entry.bytes, path, signal, () => {
        if (inflated + entry.bytes > 2 * shareFileMaxBytes()) {
          throw Object.assign(new Error('This shared model\'s files are more than this device lets the page read.'), { code: SHARE_TOO_LARGE });
        }
        inflated += entry.bytes;
      }, said);
      if (hex(await crypto.subtle.digest('SHA-256', file)) !== entry.sha256) {
        throw damaged(`${path} is not the file ${said.the} names: its SHA-256 differs.`);
      }
      return file;
    },
    dispose() {
      if (lifetime.signal.aborted) return;
      lifetime.abort();
      line.length = 0;
      for (const pack of packs.values()) if (!pack.started) pack.settle.reject(abortError());
      packs.clear();
    },
  };
}

/** A page's id for a document, made of `words` alone: the first 128 bits of their SHA-256, in a UUID's form. */
async function documentIdOf(words) {
  const digest = hex(await crypto.subtle.digest('SHA-256', encoder.encode(words)));
  return `${digest.slice(0, 8)}-${digest.slice(8, 12)}-${digest.slice(12, 16)}-${digest.slice(16, 20)}-${digest.slice(20, 32)}`;
}

/** The id a share's page names its document by: one made from the share's id alone, the same in every commit of it, so
 * the page keeps what it remembers of the document across them, and of no path of the computer it was shared from. */
const shareDocumentId = id => documentIdOf(`${SHARE_FORMAT} document ${id}`);

// A manifest names its document's kind by its type's id (`threemf`); the page's readers take its wire spelling (`3mf`).
const WIRE_KINDS = new Map(DOCUMENT_TYPE_REGISTRY.documentTypes.map(type => [type.id, type.wire]));
const readerKind = kind => WIRE_KINDS.get(kind) ?? kind;

/** A manifest's JSON, parsed, or SHARE_DAMAGED saying it is none. */
function parseManifest(bytes, said) {
  try { return JSON.parse(text.decode(bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes))); } catch (error) {
    throw damaged(`${said.the} is not JSON.`, error);
  }
}

/**
 * The files of a manifest believed (`readShareManifest`), as a page reads them (`ShareFiles`): `id` the page's id for the
 * document; each read from the packs (`pack`, each opened by `open`), the packs of the document's own file fetched ahead
 * from the start, and never a pack only its source names. With `cache` (the page's memory of files, `fileCache.js`), a
 * file is read through it, by the page's id, its path and its SHA-256: a file the page holds at that SHA-256 is never
 * fetched again, whichever revision names it, nor its packs fetched ahead.
 */
function manifestFiles(manifest, { id, open, pack, said, cache = null }) {
  const first = manifest.document.file;
  const held = cache?.has(id, first, manifest.files[first].sha256) ?? false;
  const reader = shareReader(manifest.files, { open, pack, first: held ? null : first, said });
  const read = !cache ? reader.read : async (path, { signal } = {}) => {
    const entry = Object.hasOwn(manifest.files, path) ? manifest.files[path] : null;
    if (!entry) return null;
    return cache.read(id, path, entry.sha256, () => reader.read(path, { signal }), { signal, size: entry.bytes });
  };
  return {
    id,
    name: manifest.name,
    document: manifest.document,
    files: new Map(Object.entries(manifest.files).map(([path, file]) => [path, { bytes: file.bytes, sha256: file.sha256 }])),
    read,
    dispose: reader.dispose,
  };
}

/** What a set of a manifest's files gives the one reader of a set of files (`openFilesDocument`). */
function filesOptions(shared) {
  const { kind, file, urdf, packages, references, leftOut } = shared.document;
  if (!LOCAL_DOCUMENT_KINDS.includes(readerKind(kind))) throw new Error(`this viewer opens no ${kind}`);
  return { id: shared.id, path: file, kind: readerKind(kind), read: shared.read, list: () => shared.files.keys(), versions: shared.files,
    urdf, packages, references, leftOut, dispose: shared.dispose };
}

/** What stopped a manifest's document opening: the reader's own failures as they are; anything else is the document's
 * (SHARE_UNSUPPORTED), `what` saying whose. */
function unopened(error, what) {
  if (error?.name === 'AbortError' || [SHARE_DAMAGED, SHARE_UNAVAILABLE, SHARE_TOO_LARGE].includes(error?.code)) return error;
  return Object.assign(new Error(`${what} holds no document this viewer opens: ${error?.message || error}`),
    { code: SHARE_UNSUPPORTED, cause: error });
}

/**
 * Share `id`'s files, as the share service gives them: its key derived from the id, its manifest read
 * (`service.manifest`), opened and believed (`readShareManifest`), and a reader of its files (`read`, each from the
 * packs, `service.pack`; null for a path that is none of them), the packs of the document's own file fetched ahead from
 * the start, and never a pack only its source names. `name` the share's; `document` its manifest's (the document's
 * kind, name and own file, and of a robot what its page needs beside its files); `files` each path to its size and
 * SHA-256, in the manifest's order; `id` the page's id for the document (`shareDocumentId`). SHARE_DAMAGED where the
 * manifest does not open or is not one; a failure of `service.manifest` as it is. `dispose()` stops its fetches and lets
 * its packs go.
 * @param {string} id
 * @param {import('./types.js').ShareService} service
 * @param {{ signal?: AbortSignal }} [options]
 * @returns {Promise<import('./types.js').ShareFiles>}
 */
export async function openShareFiles(id, service, { signal } = {}) {
  if (!SHARE_ID_PATTERN.test(String(id))) throw damaged('it names no share.');
  checkSignal(signal);
  const key = await crypto.subtle.importKey('raw', await deriveShareBits(id, 'key'), 'AES-GCM', false, ['decrypt']);
  const sealed = await service.manifest({ signal });
  checkSignal(signal);
  const said = MANIFEST_WORDS[SHARE_FORMAT];
  const manifest = readShareManifest(parseManifest(await unseal(key, sealed, MANIFEST_AAD, said.the), said));
  return manifestFiles(manifest, { id: await shareDocumentId(id), said, pack: (pack, options) => service.pack(pack, options),
    open: (pack, bytes) => unseal(key, bytes, `${SHARE_FORMAT} pack ${pack}`, `the pack ${pack}`) });
}

/**
 * Open share `id` as the viewer's service over its document: its files (`openShareFiles`), opened as files in hand are
 * (`openLocalDocument`: the one reader of a set of files), each file's version its SHA-256, the document named by the
 * share's id for it. SHARE_DAMAGED where the manifest does not open or is not one, or a file is not as it says;
 * SHARE_UNAVAILABLE where a pack did not come; SHARE_UNSUPPORTED where the document is one this viewer does not open;
 * a failure of `service.manifest` as it is. Disposing the service stops the share's fetches and lets its packs go.
 * @param {string} id
 * @param {import('./types.js').ShareService} service
 * @param {{ signal?: AbortSignal, viewCore?: (() => object) | null, DOMParser?: any, release?: string }} [options]
 *   `release`: the cad release the page was built from, which a STEP's `.xbf` names as its writer.
 * @returns {Promise<import('./types.js').CadFilesClient>}
 */
export async function openShare(id, service, { signal, viewCore = null, DOMParser, release = '' } = {}) {
  const shared = await openShareFiles(id, service, { signal });
  try {
    return await openLocalDocument({ ...filesOptions(shared), signal, viewCore, release, ...(DOMParser ? { DOMParser } : {}) });
  } catch (error) {
    shared.dispose();
    throw unopened(error, 'This shared model');
  }
}

// ---- the hosted service's pages ------------------------------------------------------------------------------------

const HOSTED_PATH = /^\/p\/([A-Za-z0-9_-]{22})$/;

/**
 * A hosted service's page at `href` as the address of what it is, `kind`: a document of the account the browser is
 * signed in to (`document`) or a share (`share`), both at `/p/<id>`, `<id>` 22 base64url characters; null for any
 * other address or kind. The address never says which the page is: the service says it (the page's mark, a launch's
 * `kind`). Its query and fragment are passed over.
 * @param {string | URL} href
 * @param {unknown} kind
 * @returns {import('./types.js').HostedAddress | null}
 */
export function readHostedAddress(href, kind) {
  const match = HOSTED_PATH.exec(new URL(String(href)).pathname);
  return match && (kind === 'document' || kind === 'share') ? { kind, id: match[1] } : null;
}

/** The page's own visibility, for a page that asks after its document only while it is seen. */
function pageVisibility() {
  const page = globalThis.document;
  if (typeof page?.addEventListener !== 'function') return { visible: () => true, onChange: () => () => {} };
  return {
    visible: () => page.visibilityState !== 'hidden',
    onChange(listener) {
      page.addEventListener('visibilitychange', listener);
      return () => page.removeEventListener('visibilitychange', listener);
    },
  };
}

const FINAL = new Set([SHARE_DAMAGED, SHARE_UNSUPPORTED, SHARE_TOO_LARGE]);

/**
 * Open a hosted service's document or share (`/p/<id>`) as the viewer's service over it. A revision is a
 * manifest (`cad-file/1`: a share's, plain JSON, `service.manifest`, with the revision it is) and the packs it names,
 * each as it is stored (`service.pack`); it is believed and read as a share's is (`readShareManifest`, the same pack
 * reader) and opened as files in hand are (`openFilesDocument`), its files read through the page's one memory of
 * files (`cache`, else one of its own over `store`: `fileCache.js`), by the page's id for the document (made of its
 * kind and id alone, the same in every revision), each file's path and SHA-256: a file a later revision names
 * unchanged is never fetched or inflated again. The packs are the browser's to keep (a pack never changes under its
 * name); what the page derives of a kernel document is kept as every page keeps it; the view core is the page's, made
 * once (`viewCore`).
 *
 * With `follow` (a document's page, by default; a share's pins its revision and never asks again), its document can
 * be watched (`CadDocument.watch`): while anything watches it and the page is visible (`visibility`), the manifest is
 * asked for every `every` ms with the revision held (`service.manifest({ revision })`, answered null where it is still
 * current), and once more as soon as the page is seen again. A new revision is opened behind the one on screen, its
 * own file's packs fetched at once, and said (`version`) once it is open, so the viewer's next open of the document
 * answers it; one that does not open is said once (`refused`) and the revision after it is waited for. A document no
 * longer there (`status` 404) is `gone`; any other failure to ask is the service gone away (`connection`), and its
 * coming back. The revision replaced is let go to the browser's collector: the viewer may still read from it while it
 * reads the new one, and nothing of it outlives the viewer's hold.
 *
 * SHARE_DAMAGED where the manifest is not one, or a file is not as it says; SHARE_UNAVAILABLE where a pack did not
 * come; SHARE_UNSUPPORTED where the document is one this viewer does not open; a failure of `service.manifest` as it
 * is. Disposing the service stops its asking and its fetches.
 * @param {import('./types.js').HostedAddress} address
 * @param {import('./types.js').HostedService} service
 * @param {{ signal?: AbortSignal, follow?: boolean, every?: number, visibility?: import('./types.js').HostedVisibility,
 *   cache?: ReturnType<typeof createFileCache> | null, store?: import('./types.js').CadFileStore | null,
 *   viewCore?: (() => object) | null, DOMParser?: any, release?: string }} [options]
 * @returns {Promise<import('./types.js').HostedClient>}
 */
export async function openHosted(address, service, { signal, follow = address?.kind === 'document', every = HOSTED_POLL_MS,
  visibility = pageVisibility(), cache = null, store = null, viewCore = null, DOMParser, release = '' } = {}) {
  const { kind, id } = address ?? {};
  if ((kind !== 'document' && kind !== 'share') || !SHARE_ID_PATTERN.test(String(id))) throw damaged('it names no document.');
  checkSignal(signal);
  const said = MANIFEST_WORDS[FILE_FORMAT];
  const pageId = await documentIdOf(`${FILE_FORMAT} ${kind} ${id}`);
  const memory = cache ?? createFileCache({ store });
  let core = null;
  const coreOf = () => core || (core = viewCore ? viewCore() : createViewCoreAt());
  const lifetime = new AbortController();
  const listeners = new Set();

  /** A revision's document, opened from its manifest's bytes: `{ revision, document }`. */
  async function openRevision(answer, { signal: asked } = {}) {
    const manifest = readShareManifest(parseManifest(answer.manifest, said), FILE_FORMAT);
    const shared = manifestFiles(manifest, { id: pageId, said, cache: memory, pack: (pack, options) => service.pack(pack, options),
      open: (_pack, bytes) => new Uint8Array(bytes) });
    let opened;
    try {
      opened = await openFilesDocument({ ...filesOptions(shared), signal: asked, viewCore: coreOf, release, ...(DOMParser ? { DOMParser } : {}) });
    } catch (error) {
      shared.dispose();
      throw unopened(error, 'This file');
    }
    const document = follow ? { ...opened, watch: onChange => watch(document, onChange) } : opened;
    return { revision: String(answer.revision), document };
  }

  const first = await service.manifest({ signal });
  checkSignal(signal);
  let current = await openRevision(first, { signal });
  let previous = null;
  // The first revision's name is the page's for the document whatever later ones say.
  const file = `/${current.document.name}`;
  let gone = false;
  let offline = false;
  // A revision that did not open: asked after as the one held, so it is said once and the next is waited for.
  let refused = null;
  let timer = null;
  let polling = false;
  // Seen again while an ask was under way: the next is asked as soon as it is answered.
  let soon = false;
  let stopSeeing = null;

  const tell = change => { for (const listener of [...listeners]) listener(change); };
  const moved = () => ({ type: 'version', version: current.document.version, files: current.document.files });

  function watch(document, onChange) {
    if (lifetime.signal.aborted) return () => {};
    listeners.add(onChange);
    // Its first news is its state now: gone, or moved on since this revision was opened.
    queueMicrotask(() => {
      if (!listeners.has(onChange)) return;
      if (gone) onChange({ type: 'gone' });
      else if (current.document.version !== document.version) onChange(moved());
    });
    if (!stopSeeing) {
      stopSeeing = visibility.onChange(() => {
        clearTimeout(timer);
        timer = null;
        if (!visibility.visible()) return;
        if (polling) soon = true;
        else void poll();
      });
    }
    schedule();
    return () => {
      listeners.delete(onChange);
      if (listeners.size) return;
      clearTimeout(timer);
      timer = null;
      stopSeeing?.();
      stopSeeing = null;
    };
  }

  function schedule() {
    if (timer !== null || polling || !listeners.size || lifetime.signal.aborted || !visibility.visible()) return;
    timer = setTimeout(() => { timer = null; void poll(); }, every);
  }

  async function poll() {
    if (polling || lifetime.signal.aborted || !listeners.size) return;
    polling = true;
    try {
      const answer = await service.manifest({ signal: lifetime.signal, revision: refused ?? current.revision });
      if (lifetime.signal.aborted) return;
      if (offline) { offline = false; tell({ type: 'connection', connected: true }); }
      const back = gone;
      gone = false;
      if (answer && String(answer.revision) !== current.revision && String(answer.revision) !== refused) {
        let next;
        try {
          next = await openRevision(answer, { signal: lifetime.signal });
        } catch (error) {
          if (lifetime.signal.aborted || !FINAL.has(error?.code)) throw error;
          refused = String(answer.revision);
          tell({ type: 'refused', error: `Revision ${refused} of ${current.document.name} did not open: ${error.message}` });
          return;
        }
        if (lifetime.signal.aborted) { next.document.dispose(); return; }
        refused = null;
        [previous, current] = [current, next];
        if (back || next.document.version !== previous.document.version) tell(moved());
      } else if (back) {
        tell(moved());
      }
    } catch (error) {
      if (lifetime.signal.aborted) return;
      if (Number(error?.status) === 404) {
        if (!gone) { gone = true; tell({ type: 'gone' }); }
      } else if (!offline) {
        offline = true;
        tell({ type: 'connection', connected: false });
      }
    } finally {
      polling = false;
      if (soon && !lifetime.signal.aborted && listeners.size) { soon = false; void poll(); } else schedule();
    }
  }

  const names = ref => {
    const asked = String(ref || '');
    return asked === file || asked === `/${current.document.name}` || asked === pageId
      || normalizePath(asked.replace(/\\/g, '/').replace(/^\/+/, '')) === current.document.file;
  };

  return {
    get document() { return current.document; },
    get revision() { return current.revision; },
    file,
    documents: {
      async open(ref, { signal: asked } = {}) {
        if (asked?.aborted || lifetime.signal.aborted) throw abortError();
        if (!names(ref)) throw missingDocument(`File does not exist: ${ref}`);
        if (gone) throw missingDocument(`${current.document.name} is not there any more.`);
        return current.document;
      },
    },
    viewCore: coreOf,
    dispose() {
      if (lifetime.signal.aborted) return;
      lifetime.abort();
      clearTimeout(timer);
      stopSeeing?.();
      listeners.clear();
      current.document.dispose();
      previous?.document.dispose();
      core?.dispose();
      if (!cache) memory.clear();
    },
  };
}
