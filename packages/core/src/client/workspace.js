// A local engine's workspace (`Workspace`): what a page with an engine behind it reads and changes beside its
// documents -- the home, a place at a time (`GET /api/home?place=`, one row for every list, its revision), what a
// person does to it (`POST /api/home`, the projects opened and forgotten), this computer's own actions (Import's
// chooser, Reveal, Open in, the page's link), the person's settings, and the engine itself (who it is, what it does
// for who asks, its update) -- with the fetch the host sends every request with (the CAD app's goes through its
// tunnel). What changes is heard on the host's events port (`CadEventsPort`: the web's stream, the CAD app's sync),
// never asked again on a timer: a place is read again only when its revision is another than the one its last read
// answered, and the engine's facts and the settings come as they change. A page with no engine (a share's, files in
// hand) has no workspace, not part of one.

import { encodeBase64 } from './base64.js';
import { requestViewerJson } from './request.js';
import { normalizeViewerOrigin, viewerOriginUrl } from '../lib/origin.js';

/** The engine's routes of the workspace. */
export const HOME = '/api/home';
/** What a page reads a place's rows again for: the place a home event names, and its revision. */
const READ_TIMEOUT_MS = 10_000;
// A guarded JSON change: the engine refuses a POST, PUT or DELETE without its header (no cross-site form can send one).
const JSON_POST = Object.freeze({ 'content-type': 'application/json', 'x-cad-viewer': '1' });
/** The place a watch names where it names none: the cheapest there is, so the engine's facts and the settings come. */
export const LEAST_PLACE = 'projects';

const record = value => (value && typeof value === 'object' && !Array.isArray(value) ? value : null);
const text = value => (typeof value === 'string' ? value : '');
const textOrNull = value => (typeof value === 'string' ? value : null);
const numberOrNull = value => (typeof value === 'number' && Number.isFinite(value) ? value : null);

/** What the engine does for who asks, as `GET /api/server` says it: false for anything it does not say. */
export function capabilitiesOf(value) {
  const said = record(value) || {};
  return Object.freeze({ pick: said.pick === true, pickAny: said.pick === true && said.pickAny === true, reveal: said.reveal === true,
    link: said.link === true, openInBrowser: said.openInBrowser === true, activity: said.activity === true });
}

/** The engine's own facts, as its `engine` event and `GET /api/server` say them (`instance`, `release`, `update`, `notices`). */
export function engineOf(value) {
  const said = record(value) || {};
  return Object.freeze({ instance: text(said.instance), identityToken: text(said.identityToken), release: text(said.release),
    update: record(said.update), notices: Array.isArray(said.notices) ? said.notices.filter(notice => typeof notice?.id === 'string') : [] });
}

/** `GET /api/server`, as a page keeps it: the engine's facts, the system, the folders, what it does for who asks. */
export function serverOf(value) {
  const said = record(value) || {};
  const platform = ['darwin', 'win32', 'linux'].includes(said.platform) ? said.platform : 'linux';
  return Object.freeze({ app: text(said.app), ...engineOf(said), platform, home: text(said.home), start: text(said.start),
    capabilities: capabilitiesOf(said.capabilities), kinds: record(said.kinds) || { reads: [], exports: {} } });
}

/** One row of the home, as the engine lists it in every list (`docs/wire-format.md`, "The home"). */
export function rowOf(value) {
  const said = record(value) || {};
  const project = record(said.project);
  return Object.freeze({ id: text(said.id), kind: textOrNull(said.kind), name: text(said.name), path: text(said.path),
    project: project ? Object.freeze({ id: text(project.id), path: text(project.path) }) : null, folder: said.folder === true,
    gone: said.gone === true, version: textOrNull(said.version), size: numberOrNull(said.size), updated: numberOrNull(said.updated),
    opened: numberOrNull(said.opened), starred: said.starred === true, picture: textOrNull(said.picture), parts: numberOrNull(said.parts) });
}

/** One project, as the home's read lists them. */
export function projectOf(value) {
  const said = record(value) || {};
  return Object.freeze({ id: text(said.id), name: text(said.name), root: text(said.root), created: numberOrNull(said.created),
    opened: numberOrNull(said.opened), missing: said.missing === true });
}

const rowsOf = value => Object.freeze((Array.isArray(value) ? value : []).map(rowOf));

/** The home's read of a place, as `GET /api/home` answers it. */
export function homeReadOf(value) {
  const said = record(value) || {};
  return Object.freeze({ place: text(said.place), q: textOrNull(said.q), rows: rowsOf(said.rows), recent: rowsOf(said.recent),
    projects: Object.freeze((Array.isArray(said.projects) ? said.projects : []).map(projectOf)), truncated: said.truncated === true,
    revision: textOrNull(said.revision) });
}

/** The person's settings, as `GET /api/settings` and the `settings` event say them. */
export function settingsOf(value) {
  const said = record(value) || {};
  const whatsNew = record(said.whats_new);
  return Object.freeze({
    language: { locale: textOrNull(record(said.language)?.locale) },
    telemetry: record(said.telemetry),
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
  // The revision each place's last read answered (a search's answers none), and what a watch heard of a place while a
  // read of it was under way: compared as that read answers.
  const revisions = new Map();
  const reading = new Map();
  const listeners = new Set();
  let settings = null;
  const held = new Map(given.map(homeReadOf).filter(read => read.place && read.q === null).map(read => [read.place, read]));

  const json = (path, { method = 'GET', body, signal, operation = 'workspace' } = {}) => requestViewerJson(at(path),
    { method, signal, cache: 'no-store', ...(body === undefined ? (method === 'GET' ? {} : { headers: { 'x-cad-viewer': '1' } })
      : { headers: JSON_POST, body: JSON.stringify(body) }) }, operation, { timeoutMs: method === 'GET' ? READ_TIMEOUT_MS : 0, fetch: fetchImpl });

  // A place's revision heard while a read of it was under way, other than the one that read answered: told as it lands.
  const tell = (change, place) => {
    for (const listener of [...listeners]) if (listener.places.has(place)) listener.onChange(change);
  };

  const change = (body) => json(HOME, { method: 'POST', body, operation: 'home' }).then(answer => rowOf(answer?.row));
  const engineChange = (body) => json('/api/local/update', { method: 'POST', body, operation: 'update' }).then(answer =>
    engineOf({ ...answer, update: answer?.cadUpdate, notices: answer?.cadNotices, identityToken: known.identityToken }));

  return {
    get server() { return known; },
    get capabilities() { return known.capabilities; },
    async home(place, { q = '', signal } = {}) {
      const words = String(q || '').trim();
      const kept = words ? null : held.get(place);
      if (kept) {
        held.delete(place);
        revisions.set(place, kept.revision);
        return kept;
      }
      const query = new URLSearchParams({ place: String(place) });
      if (words) query.set('q', words);
      const pending = words ? null : { heard: undefined };
      if (pending) reading.set(place, pending);
      try {
        const read = homeReadOf(await json(`${HOME}?${query}`, { signal, operation: 'home' }));
        if (pending && reading.get(place) === pending) {
          revisions.set(place, read.revision);
          reading.delete(place);
          if (pending.heard !== undefined && pending.heard !== read.revision) tell({ type: 'home', place, revision: pending.heard }, place);
        }
        return read;
      } catch (error) {
        if (pending && reading.get(place) === pending) reading.delete(place);
        throw error;
      }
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
    remove: id => change({ action: 'remove', id }),
    async keepPicture(id, png, version) {
      return change({ action: 'picture', id, png: encodeBase64(new Uint8Array(await png.arrayBuffer())), version });
    },
    count: (id, parts, version) => change({ action: 'count', id, parts, version }),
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
      const response = await fetchImpl(at('/api/local/reveal'), { method: 'POST', headers: JSON_POST, body: JSON.stringify({ path }) });
      if (!response.ok) {
        const said = await response.json().catch(() => null);
        throw new Error(said?.error || 'Could not reveal this file in the file manager.');
      }
    },
    openIn: Object.freeze({
      apps: (id, { signal } = {}) => json(`/api/local/open-in?${new URLSearchParams({ id })}`, { signal, operation: 'open-in' }),
      async open(id, target, app) {
        const response = await fetchImpl(at('/api/local/open'), { method: 'POST', headers: JSON_POST, body: JSON.stringify({ id, target, app }) });
        if (response.ok) return;
        // The engine's refusal, and what it says to do about it (`hint`): its sentences rarely end in a stop, so one
        // that does not is parted from its hint by a semicolon.
        const said = await response.json().catch(() => null);
        const parts = [said?.error, said?.hint].filter(part => typeof part === 'string' && part);
        throw new Error(parts.reduce((whole, part) => `${whole}${/[.!?:;]$/.test(whole) ? ' ' : '; '}${part}`, parts.shift() ?? '') || 'Could not open this file.');
      },
    }),
    link: () => json('/api/local/link', { operation: 'link' }),
    settings: Object.freeze({
      // One read shared by every reader, until the settings change: a `settings` event, or a change made here.
      read() {
        if (!settings) {
          const read = json('/api/settings', { operation: 'settings' }).then(settingsOf);
          settings = read;
          read.catch(() => { if (settings === read) settings = null; });
        }
        return settings;
      },
      write(changed) {
        const written = json('/api/settings', { method: 'PUT', body: changed, operation: 'settings' }).then(settingsOf);
        settings = written;
        written.catch(() => { if (settings === written) settings = null; });
        return written;
      },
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
    watch({ places = [] } = {}, onChange) {
      if (!events) return () => {};
      const named = [...new Set(places.map(String))];
      const listener = { places: new Set(named), onChange };
      listeners.add(listener);
      const stop = events.subscribe({ places: named.length ? named : [LEAST_PLACE] }, ({ event, data } = {}) => {
        if (!listeners.has(listener)) return;
        if (event === 'home' && listener.places.has(String(data?.place))) {
          // Heard once for every watch of the place: told to this one alone.
          const place = String(data.place);
          const pending = reading.get(place);
          if (pending) { pending.heard = textOrNull(data.revision); return; }
          if (revisions.has(place) && revisions.get(place) === textOrNull(data.revision)) return;
          onChange({ type: 'home', place, revision: textOrNull(data.revision) });
        } else if (event === 'engine') {
          const engine = engineOf(data);
          known = Object.freeze({ ...known, ...engine });
          onChange({ type: 'engine', engine });
        } else if (event === 'settings') {
          const said = settingsOf(data);
          settings = Promise.resolve(said);
          onChange({ type: 'settings', settings: said });
        } else if (event === 'connection') {
          onChange({ type: 'connection', connected: Boolean(data?.connected), ...(data?.refused === true ? { refused: true } : {}) });
        } else if (event === 'refused' && (data?.kind === 'watch' || (data?.kind === 'place' && listener.places.has(String(data.name))))) {
          onChange({ type: 'refused', ...(data.kind === 'place' ? { place: String(data.name) } : {}), error: text(data.error) });
        }
      });
      return () => { listeners.delete(listener); stop(); };
    },
  };
}
