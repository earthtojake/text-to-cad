// A local engine's workspace (`Workspace`): what a page with an engine behind it reads and changes beside its
// documents -- the home, a place at a time (`GET /api/home?place=`, one row for every list, its revision), what a
// person does to it (`POST /api/home`, the projects opened and forgotten), this computer's own actions (Import's
// chooser, Reveal, Open in, the page's link), the person's settings, and the engine itself (who it is, what it does
// for who asks, its update) -- with the fetch the host sends every request with (the CAD app's goes through its
// tunnel). What changes is heard on the host's events port (`CadEventsPort`: the web's stream, the CAD app's sync),
// never asked again on a timer: every revision of a place the engine says is told to whoever watches that place (who
// compares it with the read it shows: `@cad/ui`'s `usePlace`), and the engine's facts and the settings come as they
// change. The workspace keeps nothing of a place. A page with no engine (a share's, files in hand) has no workspace,
// not part of one.

import { encodeBase64 } from './base64.js';
import { READ_TIMEOUT_MS } from './engineDocuments.js';
import { fetchViewer, requestViewerJson } from './request.js';
import { normalizeViewerOrigin, viewerOriginUrl } from '../lib/origin.js';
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
  return new Error(parts.reduce((whole, part) => `${whole}${/[.!?:;]$/.test(whole) ? ' ' : '; '}${part}`, parts.shift() ?? '') || otherwise);
}

/** What the engine does for who asks, as `GET /api/server` says it: false for anything it does not say. */
function capabilitiesOf(value) {
  const said = record(value) || {};
  return Object.freeze({ pick: said.pick === true, pickAny: said.pick === true && said.pickAny === true, reveal: said.reveal === true,
    link: said.link === true, activity: said.activity === true, account: said.account === true, projects: said.projects === true,
    openIn: said.openIn === true });
}

/** The engine's own facts, as its `engine` event and `GET /api/server` say them (`instance`, `release`, `update`, `notices`). */
function engineOf(value) {
  const said = record(value) || {};
  return Object.freeze({ instance: text(said.instance), identityToken: text(said.identityToken), release: text(said.release),
    update: record(said.update), notices: Array.isArray(said.notices) ? said.notices.filter(notice => typeof notice?.id === 'string') : [] });
}

/** `GET /api/server`, as a page keeps it: the engine's facts, the system, what it does for who asks. */
function serverOf(value) {
  const said = record(value) || {};
  const platform = ['darwin', 'win32', 'linux'].includes(said.platform) ? said.platform : 'linux';
  return Object.freeze({ ...engineOf(said), platform, capabilities: capabilitiesOf(said.capabilities) });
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
 * The workspace of the engine at `origin`, each request made with `fetch`. `server`: the engine's `GET /api/server`
 * as the host read it (the web's boot) or was handed it (the CAD app's launch): what the engine does for who asks
 * (`capabilities`) is that, as data. `events`: the host's events port, without which nothing is watched. `inline`: a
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
    projects: Object.freeze({
      add: folder => json('/api/projects', { method: 'POST', body: { path: folder }, operation: 'projects' })
        .then(answer => ({ project: projectOf(answer?.project), made: answer?.made === true })),
      remove: id => json(`/api/projects/${encodeURIComponent(id)}`, { method: 'DELETE', operation: 'projects' })
        .then(answer => (Array.isArray(answer?.projects) ? answer.projects.map(projectOf) : [])),
    }),
    pick(what = 'file', { start = null } = {}) {
      const body = what === 'any' ? { any: true } : what === 'folder' ? { folder: true, ...(start ? { start } : {}) } : {};
      return json('/api/local/pick', { method: 'POST', body, operation: 'pick' })
        .then(answer => (!answer?.path ? null : what === 'any' ? { path: answer.path, folder: answer.folder === true } : answer.path));
    },
    async reveal(path) {
      const response = await fetchViewer(fetchImpl, at('/api/local/reveal'), { method: 'POST', headers: JSON_POST, body: JSON.stringify({ path }) }, 'reveal');
      if (!response.ok) throw await refusal(response, 'Could not reveal this file in the file manager.');
    },
    openIn: Object.freeze({
      apps: (id, { signal } = {}) => json(`/api/local/open-in?${new URLSearchParams({ id })}`, { signal, operation: 'open-in' }),
      async open(id, target, app) {
        const response = await fetchViewer(fetchImpl, at('/api/local/open'), { method: 'POST', headers: JSON_POST, body: JSON.stringify({ id, target, app }) }, 'open-in');
        if (response.ok) return;
        throw await refusal(response, 'Could not open this file.');
      },
    }),
    link: () => json('/api/local/link', { operation: 'link' }),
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
      update: () => engineChange({}),
      dismissUpdate: at => engineChange({ dismiss: at }),
    }),
    activity(activity) {
      if (!known.capabilities.activity) return;
      void Promise.resolve(fetchImpl(at('/api/local/activity'), { method: 'POST', headers: JSON_POST, body: JSON.stringify(activity) })).catch(() => {});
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
