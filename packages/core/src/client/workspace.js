// A service's workspace (`Workspace`): what a page with a service behind it reads and changes beside its documents --
// the home, a place at a time (`GET /api/home?place=`, one row for every list, its revision), what a person does to it
// (`POST /api/home`, a document deleted), the person's settings, the service itself (who it is, the features it has),
// and a member for each feature a service may have, null where this one has none of it (`GET /api/server`'s
// `features`): a computer's own actions (Import's chooser, Reveal, the page's link, the file a document is), Open in,
// projects, cad's update of itself, usage counted, an account (who is signed in, its addresses, a document's share),
// a person's feedback, which the service forwards to the project (`POST /api/feedback`) where it offers it to who asks --
// with the fetch the host sends every request with (the CAD app's goes through its tunnel). What changes is heard on the host's events port (`CadEventsPort`: the web's stream, the CAD app's sync),
// never asked again on a timer: every revision of a place the engine says is told to whoever watches that place (who
// compares it with the read it shows: `@cad/ui`'s `usePlace`), and the engine's facts and the settings come as they
// change. The workspace keeps nothing of a place. A page with no engine (a share's, files in hand) has no workspace,
// not part of one.

import { encodeBase64 } from './base64.js';
import { READ_TIMEOUT_MS } from './engineDocuments.js';
import { fetchViewer, requestViewerJson } from './request.js';
import { normalizeViewerOrigin, viewerOriginUrl } from '../lib/origin.js';
import { documentPage } from '../lib/documentPages.js';
import { normalizeViewportBackground } from '../lib/viewportTheme.js';
import { normalizeNavigationGizmo } from '../lib/navigationGizmo.js';

/** The engine's route of the home. */
const HOME = '/api/home';
// A guarded JSON change: the engine refuses a POST, PUT or DELETE without its header (no cross-site form can send one).
const JSON_POST = Object.freeze({ 'content-type': 'application/json', 'x-cad-viewer': '1' });

const record = value => (value && typeof value === 'object' && !Array.isArray(value) ? value : null);
const text = value => (typeof value === 'string' ? value : '');
const textOrNull = value => (typeof value === 'string' ? value : null);
const numberOrNull = value => (typeof value === 'number' && Number.isFinite(value) ? value : null);
/**
 * The engine's refusal of an action, and what it says to do about it (`hint`), as one error: its sentences rarely end
 * in a stop, so one that does not is parted from its hint by a semicolon. `otherwise` where it says neither.
 */
async function refusal(response, otherwise) {
  const said = await response.json().catch(() => null);
  const parts = [said?.error, said?.hint].filter(part => typeof part === 'string' && part);
  return Object.assign(new Error(parts.reduce((whole, part) => `${whole}${/[.!?:;]$/.test(whole) ? ' ' : '; '}${part}`, parts.shift() ?? '') || otherwise),
    { status: response.status, ...(typeof said?.code === 'string' ? { code: said.code } : {}) });
}

// The features a service may have, as `GET /api/server`'s `features` names them (the keys of `cad._service.wire.FEATURES`).
const FEATURES = Object.freeze(['computer', 'openIn', 'projects', 'previews', 'update', 'usage', 'account', 'tasks', 'feedback']);
// What an account's feature says: the addresses a page reaches the account at.
const ACCOUNT_SAYS = Object.freeze(['home', 'manage', 'read', 'signin', 'signout', 'report', 'contact', 'guide', 'install']);

/**
 * The features the service has for who asks, as `GET /api/server` says them: each named is there, with what it says
 * of itself (a computer's which of its actions it has, an account's its addresses), and each not named is null.
 */
function featuresOf(value) {
  const said = record(value) || {};
  const features = Object.fromEntries(FEATURES.map(name => [name, record(said[name]) ? Object.freeze({}) : null]));
  const computer = record(said.computer);
  if (computer) features.computer = Object.freeze({ pick: computer.pick === true, pickAny: computer.pick === true && computer.pickAny === true,
    reveal: computer.reveal === true, link: computer.link === true });
  const account = record(said.account);
  if (account) features.account = Object.freeze(Object.fromEntries(ACCOUNT_SAYS.map(name => [name, text(account[name])])));
  return Object.freeze(features);
}

/** The engine's own facts, as its `engine` event and `GET /api/server` say them (`instance`, `release`, `update`, `notices`). */
function engineOf(value) {
  const said = record(value) || {};
  return Object.freeze({ instance: text(said.instance), identityToken: text(said.identityToken), release: text(said.release),
    update: record(said.update), notices: Array.isArray(said.notices) ? said.notices.filter(notice => typeof notice?.id === 'string') : [] });
}

/** `GET /api/server`, as a page keeps it: the engine's facts, the system, the features it has for who asks. */
function serverOf(value) {
  const said = record(value) || {};
  const platform = ['darwin', 'win32', 'linux'].includes(said.platform) ? said.platform : 'linux';
  return Object.freeze({ ...engineOf(said), platform, features: featuresOf(said.features) });
}

/** One row of the home, as the engine lists it in every list (`docs/wire-format.md`, "The home"). */
function rowOf(value) {
  const said = record(value) || {};
  const project = record(said.project);
  return Object.freeze({ id: text(said.id), kind: textOrNull(said.kind), name: text(said.name), path: text(said.path),
    project: project ? Object.freeze({ id: text(project.id), path: text(project.path) }) : null, folder: said.folder === true,
    gone: said.gone === true, version: textOrNull(said.version), size: numberOrNull(said.size), updated: numberOrNull(said.updated),
    opened: numberOrNull(said.opened), starred: said.starred === true, picture: textOrNull(said.picture), parts: numberOrNull(said.parts),
    // An account's document's (a hosted service's row), where the row says them.
    ...(typeof said.shared === 'boolean' ? { shared: said.shared } : {}),
    ...('location' in said ? { location: textOrNull(said.location) } : {}),
    ...(takenDownOf(said.takenDown) ?? {}) });
}

/** A hosted document's takedown, where its row says one: why (a word) and when (seconds); null for none. */
function takenDownOf(value) {
  const said = record(value);
  return said && typeof said.reason === 'string' ? { takenDown: Object.freeze({ reason: said.reason, at: numberOrNull(said.at) ?? 0 }) } : null;
}

/** One project, as the home's read lists them. */
function projectOf(value) {
  const said = record(value) || {};
  return Object.freeze({ id: text(said.id), name: text(said.name), root: text(said.root), created: numberOrNull(said.created),
    opened: numberOrNull(said.opened), missing: said.missing === true });
}

const rowsOf = value => Object.freeze((Array.isArray(value) ? value : []).map(rowOf));

/** The home's read of a place, as `GET /api/home` answers it. */
function homeReadOf(value) {
  const said = record(value) || {};
  return Object.freeze({ place: text(said.place), q: textOrNull(said.q), rows: rowsOf(said.rows), recent: rowsOf(said.recent),
    projects: Object.freeze((Array.isArray(said.projects) ? said.projects : []).map(projectOf)), truncated: said.truncated === true,
    revision: textOrNull(said.revision) });
}

// The views' themes, as the theme's `mode` names them; anything else is none chosen.
const THEMES = Object.freeze(['system', 'light', 'dark']);
/** An on/off setting the engine says (`{on}`), or null where it says none. */
const switchOf = value => (typeof record(value)?.on === 'boolean' ? { on: value.on } : null);

/**
 * Whether the navbar shows its Donate and Discord buttons (Settings' Community), each shown unless it is said off; null
 * where the engine says nothing of them (an earlier release's: both shown).
 */
const communityOf = value => (record(value) ? { donate: value.donate !== false, discord: value.discord !== false } : null);

/**
 * The person's settings, as `GET /api/settings` and the `settings` event say them. The theme a mode none chosen, and
 * null where the engine keeps no theme; an on/off setting not said, null. Display's three (Background, Navigation,
 * Show grid) an engine that keeps none of them (an earlier release's) answers as their defaults: System, the axis balls,
 * the grid shown.
 */
function settingsOf(value) {
  const said = record(value) || {};
  const whatsNew = record(said.whats_new);
  return Object.freeze({
    background: { mode: normalizeViewportBackground(record(said.background)?.mode) },
    navigation: { gizmo: normalizeNavigationGizmo(record(said.navigation)?.gizmo) },
    grid: { show: record(said.grid)?.show !== false },
    language: { locale: textOrNull(record(said.language)?.locale) },
    theme: record(said.theme) ? { mode: THEMES.includes(said.theme.mode) ? said.theme.mode : null } : null,
    telemetry: record(said.telemetry),
    auto_update: switchOf(said.auto_update),
    share: switchOf(said.share),
    community: communityOf(said.community),
    whats_new: whatsNew ? { seen: Array.isArray(whatsNew.seen) ? whatsNew.seen.filter(seen => typeof seen === 'string') : [],
      release: textOrNull(whatsNew.release) } : null,
    notices: { dismissed: Array.isArray(record(said.notices)?.dismissed) ? said.notices.dismissed.filter(id => typeof id === 'string') : [] },
  });
}

/**
 * A report the feedback route did not take (`CadFeedbackError`): the status, the answer's words and, for a 429, when to
 * try again, in seconds.
 */
function feedbackError(status, error, retryAfter, cause) {
  const failure = new Error(`Feedback not sent: ${error}`, cause ? { cause } : undefined);
  failure.name = 'CadFeedbackError';
  failure.status = status;
  failure.error = error;
  const wait = Number.parseInt(String(retryAfter ?? ''), 10);
  if (Number.isFinite(wait) && wait >= 0) failure.retryAfter = wait;
  return failure;
}

/**
 * The workspace of the engine at `origin`, each request made with `fetch`. `server`: the engine's `GET /api/server`
 * as the host read it (the web's boot) or was handed it (the CAD app's launch): the features it has for who asks
 * (`features`) are that, as data, and a feature's member here is null while the service names none of it. `events`: the host's events port, without which nothing is watched. `inline`: a
 * picture is answered as its bytes in a `data:` address, for a page that cannot load the engine's addresses itself
 * (the CAD app's frame); else as its address. `given`: reads of places the host holds already (the CAD app's home
 * launch carries Recents'), each answering the first read of its place instead of asking the engine.
 * @param {{ origin?: string, fetch?: typeof fetch, server?: object | null, events?: import('./types.js').CadEventsPort | null,
 *   inline?: boolean, given?: readonly object[] }} [options]
 * @returns {import('./types.js').Workspace}
 */
export function createWorkspace({ origin = '', fetch: fetchImpl = globalThis.fetch, server = null, events = null, inline = false, given = [] } = {}) {
  origin = normalizeViewerOrigin(origin);
  const at = path => viewerOriginUrl(origin, path);
  let known = serverOf(server);
  const held = new Map(given.map(homeReadOf).filter(read => read.place && read.q === null).map(read => [read.place, read]));

  const json = (path, { method = 'GET', body, signal, operation = 'workspace' } = {}) => requestViewerJson(at(path),
    { method, signal, cache: 'no-store', ...(body === undefined ? (method === 'GET' ? {} : { headers: { 'x-cad-viewer': '1' } })
      : { headers: JSON_POST, body: JSON.stringify(body) }) }, operation, { timeoutMs: method === 'GET' ? READ_TIMEOUT_MS : 0, fetch: fetchImpl });

  const change = (body) => json(HOME, { method: 'POST', body, operation: 'home' }).then(answer => rowOf(answer?.row));
  // The update button's change: answered with the engine's facts as they are now, as its `engine` event says them.
  const engineChange = (body) => json('/api/local/update', { method: 'POST', body, operation: 'update' }).then(engineOf);

  // --- the features: each member made once, and answered only while the service names its feature ---
  const computer = Object.freeze({
    pick(what = 'file', { start = null } = {}) {
      const body = what === 'any' ? { any: true } : what === 'folder' ? { folder: true, ...(start ? { start } : {}) } : {};
      return json('/api/local/pick', { method: 'POST', body, operation: 'pick' })
        .then(answer => (!answer?.path ? null : what === 'any' ? { path: answer.path, folder: answer.folder === true } : answer.path));
    },
    async reveal(path) {
      const response = await fetchViewer(fetchImpl, at('/api/local/reveal'), { method: 'POST', headers: JSON_POST, body: JSON.stringify({ path }) }, 'reveal');
      if (!response.ok) throw await refusal(response, 'Could not reveal this file in the file manager.');
    },
    link: () => json('/api/local/link', { operation: 'link' }),
    file: (id, { signal } = {}) => json(`/api/documents/${encodeURIComponent(id)}`, { signal, operation: 'document' })
      .then(read => text(record(read?.local)?.path)),
  });
  // A computer's actions, each there where this computer has it (`features.computer`): no chooser, no Import; no file
  // manager, no Reveal; no link given, none kept.
  const computerOf = offers => Object.freeze({ pick: offers.pick ? computer.pick : null, pickAny: offers.pickAny, reveal: offers.reveal ? computer.reveal : null,
    link: offers.link ? computer.link : null, file: computer.file });
  let computerFor = null, computerNow = null;
  const openIn = Object.freeze({
    apps: (id, { signal } = {}) => json(`/api/local/open-in?${new URLSearchParams({ id })}`, { signal, operation: 'open-in' }),
    async open(id, target, app) {
      const response = await fetchViewer(fetchImpl, at('/api/local/open'), { method: 'POST', headers: JSON_POST, body: JSON.stringify({ id, target, app }) }, 'open-in');
      if (response.ok) return;
      throw await refusal(response, 'Could not open this file.');
    },
  });
  const projects = Object.freeze({
    add: folder => json('/api/projects', { method: 'POST', body: { path: folder }, operation: 'projects' })
      .then(answer => ({ project: projectOf(answer?.project), made: answer?.made === true })),
    remove: id => json(`/api/projects/${encodeURIComponent(id)}`, { method: 'DELETE', operation: 'projects' })
      .then(answer => (Array.isArray(answer?.projects) ? answer.projects.map(projectOf) : [])),
  });
  const update = Object.freeze({ run: () => engineChange({}), dismiss: at => engineChange({ dismiss: at }) });
  // Send feedback (`POST /api/feedback`): the service forwards the report to the project's API and answers what it
  // said, where it offers it to who asks (`features.feedback`). Through `fetchImpl`, as every request of the page's goes
  // (the CAD app's through its host's channel).
  const feedback = Object.freeze({
    async send(report) {
      let response;
      try {
        response = await fetchImpl(at('/api/feedback'), { method: 'POST', headers: JSON_POST, body: JSON.stringify(report) });
      } catch (cause) {
        throw feedbackError(0, 'unreachable', null, cause);
      }
      const answer = await response.json().catch(() => null);
      if (response.ok && typeof answer?.id === 'string' && answer.id) return { id: answer.id };
      throw feedbackError(response.ok ? 502 : response.status, typeof answer?.error === 'string' ? answer.error : `HTTP ${response.status}`,
        response.headers?.get?.('retry-after'));
    },
    // What the service adds to a report (`GET /api/feedback`), which the feedback dialog shows before it is sent.
    context: () => json('/api/feedback', { operation: 'feedback' }),
  });
  const usage = Object.freeze({
    activity(activity) {
      void Promise.resolve(fetchImpl(at('/api/local/activity'), { method: 'POST', headers: JSON_POST, body: JSON.stringify(activity) })).catch(() => {});
    },
  });
  // The account's own requests: the page's origin's, with its session's cookie, never a referrer past this origin.
  const accountOf = said => Object.freeze({
    home: said.home, manage: said.manage, contact: said.contact, install: said.install,
    signin: next => `${said.signin}?${new URLSearchParams({ next })}`,
    report: (id, origin = '') => `${said.report}?${new URLSearchParams({ link: `${origin}${documentPage(id)}` })}`,
    async who({ signal } = {}) {
      const response = await fetchViewer(fetchImpl, at(said.read), { credentials: 'same-origin', cache: 'no-store', referrerPolicy: 'no-referrer', signal }, 'account');
      if (response.status === 401) return null;
      if (!response.ok) throw await refusal(response, 'The account could not be read.');
      const account = await response.json();
      const used = record(account?.usage), limits = record(account?.limits);
      const username = text(account?.username);
      return { name: text(account?.name), email: String(account?.email ?? ''), ...(username ? { username } : {}), manage: said.manage,
        ...(used && limits ? { usage: [{ id: 'time', used: Number(used.builder_seconds) || 0, limit: Number(limits.builder_seconds) || 0 },
          { id: 'storage', used: Number(used.stored_bytes) || 0, limit: Number(limits.stored_bytes) || 0 }] } : {}) };
    },
    async signOut() {
      const response = await fetchViewer(fetchImpl, at(said.signout), { method: 'POST', credentials: 'same-origin', referrerPolicy: 'same-origin',
        headers: { 'content-type': 'application/x-www-form-urlencoded', 'x-cad-viewer': '1' }, body: '' }, 'signout');
      if (!response.ok && !response.redirected) throw await refusal(response, 'Could not sign out.');
      return said.signin;
    },
    async share(id, shared) {
      const read = await json(`/api/documents/${encodeURIComponent(id)}/share`, { method: 'POST', body: { shared }, operation: 'share' });
      return { link: text(read?.link), shared: read?.shared === true };
    },
    async guide({ signal } = {}) {
      const response = await fetchViewer(fetchImpl, at(said.guide), { credentials: 'same-origin', signal }, 'guide');
      return response.ok ? response.text() : null;
    },
  });
  let accountFor = null, accountNow = null;

  return {
    get server() { return known; },
    async home(place, { q = '', signal } = {}) {
      const words = String(q || '').trim();
      const kept = words ? null : held.get(place);
      if (kept) {
        held.delete(place);
        return kept;
      }
      const query = new URLSearchParams({ place: String(place) });
      if (words) query.set('q', words);
      return homeReadOf(await json(`${HOME}?${query}`, { signal, operation: 'home' }));
    },
    async picture(row, { signal } = {}) {
      if (!row?.id || !row.picture) return null;
      const address = at(`/api/documents/${encodeURIComponent(row.id)}/thumbnail?v=${encodeURIComponent(row.picture)}`);
      if (!inline) return address;
      const response = await fetchImpl(address, { signal, cache: 'no-store' });
      if (!response.ok) return null;
      return `data:image/png;base64,${encodeBase64(new Uint8Array(await response.arrayBuffer()))}`;
    },
    star: (id, on) => change({ action: on ? 'star' : 'unstar', id }),
    opened: id => change({ action: 'opened', id }),
    async keepPicture(id, png, version) {
      return change({ action: 'picture', id, png: encodeBase64(new Uint8Array(await png.arrayBuffer())), version });
    },
    async remove(id) {
      const response = await fetchViewer(fetchImpl, at(`/api/documents/${encodeURIComponent(id)}`), { method: 'DELETE', headers: { 'x-cad-viewer': '1' } }, 'delete');
      if (!response.ok) throw await refusal(response, 'Could not delete this document.');
    },
    // The person's settings, read and written as asked: the one who holds them (`@cad/ui/shell`) keeps them.
    settings: Object.freeze({
      read: () => json('/api/settings', { operation: 'settings' }).then(settingsOf),
      write: changed => json('/api/settings', { method: 'PUT', body: changed, operation: 'settings' }).then(settingsOf),
    }),
    engine: Object.freeze({
      async read({ signal } = {}) {
        known = serverOf(await json('/api/server', { signal, operation: 'server' }));
        return known;
      },
    }),
    get computer() {
      const offers = known.features.computer;
      if (offers !== computerFor) { computerFor = offers; computerNow = offers ? computerOf(offers) : null; }
      return computerNow;
    },
    get openIn() { return known.features.openIn ? openIn : null; },
    get projects() { return known.features.projects ? projects : null; },
    get update() { return known.features.update ? update : null; },
    get usage() { return known.features.usage ? usage : null; },
    get feedback() { return known.features.feedback ? feedback : null; },
    get account() {
      const said = known.features.account;
      if (said !== accountFor) { accountFor = said; accountNow = said ? accountOf(said) : null; }
      return accountNow;
    },
    // Every revision of a place it names, as the engine says it (the read that one shows is the watcher's to compare
    // with), the engine's facts, the settings and the connection; nothing to a watch once it is stopped, even by an
    // earlier watch told the same event.
    watch({ places = [] } = {}, onChange) {
      if (!events) return () => {};
      const named = new Set(places.map(String));
      let live = true;
      const stop = events.subscribe({ places: [...named] }, ({ event, data } = {}) => {
        if (!live) return;
        if (event === 'home' && named.has(String(data?.place))) {
          onChange({ type: 'home', place: String(data.place), revision: textOrNull(data.revision) });
        } else if (event === 'engine') {
          const engine = engineOf(data);
          known = Object.freeze({ ...known, ...engine });
          onChange({ type: 'engine', engine });
        } else if (event === 'settings') {
          onChange({ type: 'settings', settings: settingsOf(data) });
        } else if (event === 'connection') {
          onChange({ type: 'connection', connected: Boolean(data?.connected), ...(data?.refused === true ? { refused: true } : {}) });
        }
      });
      return () => { live = false; stop(); };
    },
  };
}
