import type { HomeProject, HomeRead, HomeRow, Workspace, WorkspaceCapabilities, WorkspaceChange } from '@cad/core/client';

/**
 * An engine's workspace for shared component tests and the harnesses: the home answered from a test's own fixture
 * (`read(place, q)`), each read and change noted (`asked`, `changed`), and its watch spoken through (`say`). Never a
 * production default.
 */
export interface FakeWorkspace extends Workspace {
  /** Each read asked, as `[place, words]`. */
  readonly asked: [string, string][];
  /** Each change asked, as its action and its arguments. */
  readonly changed: unknown[][];
  /** What its watches hear, as the real one tells them: a place's revision to the watches naming that place, the engine, the settings and the connection to every watch. */
  say(change: WorkspaceChange): void;
}

/** A row of the home, as the engine lists it: a file's at `path`, with what a test says of it. */
export function homeRow(path: string, extra: Partial<HomeRow> = {}): HomeRow {
  const name = path.split('/').pop() ?? path;
  const extension = name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toLowerCase() : '';
  const kinds: Record<string, string> = { xbf: 'xbf', step: 'step', stp: 'step', stl: 'stl', glb: 'glb', '3mf': '3mf', dxf: 'dxf', urdf: 'urdf',
    srdf: 'srdf', kicad_pcb: 'kicad_pcb', kicad_sch: 'kicad_sch' };
  return { id: `id-${path}`, kind: kinds[extension] ?? null, name, path, project: null, folder: false, gone: false, version: 'v1', size: 1,
    updated: null, opened: null, starred: false, picture: null, parts: null, ...extra };
}

/** A place's read as the engine answers it, of `rows` and `projects`. */
export function homeRead(place: string, rows: HomeRow[] = [], { projects = [], recent = [], q = null, truncated = false, revision = 'r1' }:
  { projects?: HomeProject[]; recent?: HomeRow[]; q?: string | null; truncated?: boolean; revision?: string | null } = {}): HomeRead {
  return { place, q, rows, recent, projects, truncated, revision: q ? null : revision };
}

export function fakeWorkspace({ read = async (place: string) => homeRead(place), capabilities = {}, platform = 'linux',
  picture = async () => null, pick = async () => null, star, add, forget, server = {} }: {
  read?: (place: string, q: string) => Promise<HomeRead>;
  capabilities?: Partial<WorkspaceCapabilities>;
  platform?: 'darwin' | 'win32' | 'linux';
  picture?: (row: Pick<HomeRow, 'id' | 'picture'>) => Promise<string | null>;
  /** Import's chooser: what the person chose (a path; for `any`, `{ path, folder }`), or null, opening in `start`. */
  pick?: (what: 'file' | 'folder' | 'any', start: string | null) => Promise<unknown>;
  /** A star or an unstar, as the engine answers it: the row as it is now. */
  star?: (id: string, on: boolean) => Promise<HomeRow>;
  /** A folder opened as a project, and a project forgotten, as the engine answers them. */
  add?: (folder: string) => Promise<{ project: HomeProject; made: boolean }>;
  forget?: (id: string) => Promise<HomeProject[]>;
  server?: Record<string, unknown>;
} = {}): FakeWorkspace {
  const asked: [string, string][] = [];
  const changed: unknown[][] = [];
  const listeners = new Set<{ places: Set<string>; onChange: (change: WorkspaceChange) => void }>();
  const rowOf = (id: string, patch: Partial<HomeRow>) => homeRow(id, { id, ...patch });
  const settings = { language: { locale: null }, telemetry: null, whats_new: null, notices: { dismissed: [] as string[] } };
  const workspace = {
    asked, changed,
    say(change: WorkspaceChange) {
      for (const listener of [...listeners]) {
        if (!listeners.has(listener) || (change.type === 'home' && !listener.places.has(change.place))) continue;
        listener.onChange(change);
      }
    },
    server: { instance: 'i1', identityToken: 't1', release: '0.0.0', update: null, notices: [], platform,
      capabilities: { pick: false, pickAny: false, reveal: false, link: false, activity: false, account: false, projects: true, openIn: true, ...capabilities }, ...server },
    home: async (place: string, { q = '' }: { q?: string } = {}) => { asked.push([place, q]); return read(place, q); },
    picture,
    star: async (id: string, on: boolean) => { changed.push(['star', id, on]); return star ? star(id, on) : rowOf(id, { starred: on }); },
    opened: async (id: string) => { changed.push(['opened', id]); return rowOf(id, {}); },
    keepPicture: async (id: string, _png: Blob, version: string) => { changed.push(['picture', id, version]); return rowOf(id, {}); },
    count: async (id: string, parts: number, version: string) => { changed.push(['count', id, parts, version]); return rowOf(id, {}); },
    projects: {
      add: async (folder: string) => { changed.push(['add', folder]); const name = folder.split('/').pop() ?? folder;
        return add ? add(folder) : { project: { id: `project-${name}`, name, root: folder, created: null, opened: null, missing: false }, made: true }; },
      remove: async (id: string) => { changed.push(['forget', id]); return forget ? forget(id) : []; },
    },
    pick: async (what: 'file' | 'folder' | 'any' = 'file', { start = null }: { start?: string | null } = {}) => {
      changed.push(['pick', what, start]); return pick(what, start); },
    reveal: async (path: string) => { changed.push(['reveal', path]); },
    openIn: { apps: async () => ({ targets: [] }), open: async (id: string, target: string, app: string) => { changed.push(['open', id, target, app]); } },
    link: async () => ({ link: '1.mac', expires: 1 }),
    settings: { read: async () => settings, write: async () => settings },
    engine: { read: async () => workspace.server, update: async () => workspace.server, dismissUpdate: async () => workspace.server },
    activity: (activity: unknown) => { changed.push(['activity', activity]); },
    watch(watched: { places?: readonly string[] }, onChange: (change: WorkspaceChange) => void) {
      const listener = { places: new Set((watched.places ?? []).map(String)), onChange };
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
  };
  return workspace as unknown as FakeWorkspace;
}
