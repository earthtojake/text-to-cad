/**
 * A page's crash, as cadgen's telemetry takes one (`cad/_telemetry/recorder.py`: `signature`, and the server
 * checks it again): the error's type, whether the page went on, and its innermost frames, oldest first --
 * each a script file of the page's, a function, a line and a column. Never the error's message, a value,
 * or a URL: a frame names its script by the file's own name (`fileOf`), and anything else as `<?>`.
 * A frame in one of the page's own chunks also names that chunk's debug id (`chunk_id`), which its build
 * stamped on the chunk and on its source map: with it, PostHog finds the map the release uploaded.
 * A crash none of whose frames is in a script of the page's is no crash of the page's: a script the browser
 * runs in it that it never shipped threw it -- an extension's (a wallet's `Object.connect`), an automation's
 * (`UtilityScript.evaluate`) -- and the receiver drops those older pages send (`apps/api`'s `NEVER_OURS`).
 *
 * A host reports through `createCrashReporter`, which sends each distinct crash once per page and only
 * a few in all: a page failing in a loop sends one report, not one a frame.
 */

const MAX_FRAMES = 30;
const MAX_REPORTS = 8;
const TYPE = /^[A-Za-z_][A-Za-z0-9_.]{0,127}$/;
const FUNCTION = /^[A-Za-z_$<][A-Za-z0-9_$.<>]{0,79}$/;
// A file's own name: letters, digits and `_.+-`, never `.` or `..` alone.
const FILE = /^(?!\.\.?$)[A-Za-z0-9_.+-]{1,64}$/;
// A debug id, as a bundler stamps one on a chunk and its map.
const CHUNK_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
// A frame of Chromium's (`    at name (url:line:column)`, `    at url:line:column`), and of every other
// engine's (`name@url:line:column`).
const CHROMIUM = /^\s+at (?:(.*?) \()?(.+?):(\d+):(\d+)\)?$/;
const OTHERS = /^(.*?)@(.+?):(\d+):(\d+)$/;

/** A script's URL as a frame names it: the file's own name, for a script the page loaded over http(s). */
export function scriptFileOf(url) {
  try {
    const { protocol, pathname } = new URL(url);
    if (protocol !== 'http:' && protocol !== 'https:') return '<?>';
    const name = decodeURIComponent(pathname.split('/').pop() ?? '');
    return FILE.test(name) ? name : '<?>';
  } catch {
    return '<?>';
  }
}

/** The debug id the page's build gave one of its chunks, by the chunk's file name (`__cadChunkIds`, which
 * the build writes into the page), or `undefined` for a script that is not one of them. */
export function chunkIdOf(file) {
  const id = /** @type {{ __cadChunkIds?: Record<string, unknown> }} */ (globalThis).__cadChunkIds?.[file];
  return typeof id === 'string' && CHUNK_ID.test(id) ? id : undefined;
}

function functionOf(name) {
  const bare = String(name ?? '').replace(/^(?:async |new )+/, '').replace(/[/<*]+$/, '').trim();
  if (!bare) return '<anonymous>';
  return FUNCTION.test(bare) ? bare : '<?>';
}

// A cancellation: what an AbortController's `abort()` makes, and what the browser rejects a page's fetches
// with as it leaves. The page or the browser asked for it, so wherever it surfaces -- a rejection nobody
// waited on, a view unmounting mid-request -- it is never a crash.
const CANCELLED = 'AbortError';

/**
 * @param {unknown} error
 * @param {{ handled?: boolean, fileOf?: (url: string) => string }} [options]
 * @returns {import('./types.js').CadPageCrash | null} `null` for what is no error (a value thrown), a
 * cancellation (an `AbortError`), or a crash in none of the page's scripts (every frame `<?>`).
 */
export function crashOf(error, { handled = false, fileOf = scriptFileOf } = {}) {
  const stack = /** @type {{ stack?: unknown }} */ (error ?? {}).stack;
  if (typeof stack !== 'string') return null;
  const name = /** @type {{ name?: unknown }} */ (error).name;
  if (name === CANCELLED) return null;
  const lines = stack.split('\n');
  // Chromium's stack opens with the message, which may span lines and look like anything: only its
  // `at` lines are frames. Other engines' stacks are frames alone.
  const chromium = lines.some(line => /^\s+at /.test(line));
  const frames = [];
  for (const line of lines) {
    const match = chromium ? CHROMIUM.exec(line) : OTHERS.exec(line.trim());
    if (!match) continue;
    const named = fileOf(match[2]);
    const file = FILE.test(named) ? named : '<?>';
    const chunk = file === '<?>' ? undefined : chunkIdOf(file);
    frames.push({
      file,
      function: functionOf(match[1]),
      line: Math.min(Number(match[3]), 9_999_999),
      column: Math.min(Number(match[4]), 9_999_999),
      ...(chunk ? { chunk_id: chunk } : {}),
    });
  }
  const kept = frames.reverse().slice(-MAX_FRAMES);
  if (kept.length && kept.every(frame => frame.file === '<?>')) return null;
  return {
    where: 'page',
    type: typeof name === 'string' && TYPE.test(name) ? name : '<?>',
    handled: Boolean(handled),
    frames: kept,
  };
}

/**
 * @param {(crash: import('./types.js').CadPageCrash) => void} send the host's way to its server
 * @param {{ fileOf?: (url: string) => string, limit?: number }} [options]
 * @returns {(error: unknown, options?: { handled?: boolean }) => void} never throws
 */
export function createCrashReporter(send, { fileOf = scriptFileOf, limit = MAX_REPORTS } = {}) {
  const sent = new Set();
  return (error, { handled = false } = {}) => {
    try {
      const crash = crashOf(error, { handled, fileOf });
      if (!crash || sent.size >= limit) return;
      const key = JSON.stringify(crash);
      if (sent.has(key)) return;
      sent.add(key);
      send(crash);
    } catch {
      // A crash report never makes another.
    }
  };
}

/**
 * The page's crashes nothing caught -- an error, a promise refused with none to hear it -- handed to `report` (a
 * `createCrashReporter`'s) as they happen, on `target` (the page's window). Answers how to stop.
 * @param {(error: unknown) => void} report
 * @param {Pick<Window, 'addEventListener' | 'removeEventListener'>} [target]
 */
export function listenForCrashes(report, target = globalThis.window) {
  const onError = (event) => report(event.error);
  const onRejection = (event) => report(event.reason);
  target.addEventListener('error', onError);
  target.addEventListener('unhandledrejection', onRejection);
  return () => {
    target.removeEventListener('error', onError);
    target.removeEventListener('unhandledrejection', onRejection);
  };
}
