import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { CadViewerProps } from '@cad/ui/cad-viewer';
import { version } from '../package.json';
import App from './App';
import { frameClipboard } from './host/clipboard';
import { sendCrash } from './host/crashes';
import { followHostTheme } from './host/theme';
import type { HostContext } from './host/bridge';
import type { Launch } from './host/server';

// The page as a checkout builds it: its Vite config names the build (vite.config.mjs, build.test.ts).
vi.hoisted(() => { Object.assign(globalThis, { __CAD_BUILD__: 'b80844940' }); });

// The shared viewer, reduced to what this page hands it: what it draws for each prompt
// destination and each page is its own suite's (packages/ui); what this page hands it is this one's.
const viewer = vi.hoisted(() => ({ props: null as CadViewerProps | null, mounts: 0 }));
vi.mock('@cad/ui/cad-viewer', async original => {
  const { useEffect } = await import('react');
  return {
    ...await original<object>(),
    // What the host hands the navbar, and its notice (the file handler's corner), drawn as the real viewer would.
    CadViewer: (props: CadViewerProps) => { viewer.props = props; useEffect(() => { viewer.mounts += 1; }, []); return <>{props.notice ?? null}</>; },
  };
});

// Each view's sync, as the page made it: its handlers, through which a test says the server answered refusing.
const syncs = vi.hoisted(() => ({ handlers: [] as { connection?: (connected: boolean, refused?: string) => void }[] }));
vi.mock('./host/sync', async original => {
  const real = await original<typeof import('./host/sync')>();
  return { ...real, createViewSync: ((...args: Parameters<typeof real.createViewSync>) => {
    syncs.handlers.push(args[2]);
    return real.createViewSync(...args);
  }) as typeof real.createViewSync };
});

// The toasts a view says (the real viewer's Toaster draws them): what this page asks it to say.
vi.mock('sonner', async original => ({ ...await original<object>(), toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

beforeEach(() => vi.stubGlobal('IntersectionObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); viewer.props = null; viewer.mounts = 0; });
/** The file menu's Open in › Browser, as the host hands it to the viewer (`fileActions.perform.browser`), where it has one. */
const browser = () => viewer.props!.host.fileActions?.perform?.browser;
/** Where the view is: its history's step on screen. */
const step = () => viewer.props!.history.current();
/** Open in › Browser chosen over the document on screen, as the file menu does it. */
const openInBrowser = () => browser()!({ path: step().document, kind: 'file' });

const POLICY = 'https://www.texttocad.dev/privacy-policy';
type Answer = (body: any, url: URL) => unknown;
/** An answer with a status of its own (a route answers 200 otherwise). */
class Status { constructor(readonly status: number, readonly body: unknown) {} }

/** What the engine says of itself to this session (`GET /api/server`), as a launch carries it, with `more`. */
const facts = (more: Record<string, unknown> = {}) => ({ app: 'cad-viewer', instance: 'first', identityToken: 't1', release: version, update: null,
  notices: [], platform: 'darwin', home: '/Users/me', start: '/work', capabilities: { pick: true, pickAny: false, reveal: true, link: true,
    openInBrowser: true, activity: true }, kinds: { reads: [], exports: {} }, ...more });
/** A launch of protocol 11, with `more`: the engine's facts in its UI-only metadata, as `readLaunch` puts them. */
// Each file's document id, as the engine derives it, made up here once per path.
const ids = new Map<string, string>();
const idOf = (path: string) => {
  if (!ids.has(path)) ids.set(path, `aaaaaaaa-0000-5000-8000-${String(ids.size + 1).padStart(12, '0')}`);
  return ids.get(path)!;
};
/** A file's document as the engine reads it (`GET /api/documents?path=`): its own file's version another than the document's. */
const readOf = (path: string) => ({ id: idOf(path), kind: 'step', name: path.split('/').pop()!, version: 'd1',
  files: [{ name: path.split('/').pop()!, size: 1, version: 'f1' }], exports: [], local: { path, producers: [], sourcePresent: false } });
/** A launch of protocol 11, with `more`: the engine's facts in its UI-only metadata, and a document's read, as `readLaunch` puts them. */
const launchOf = (more: Partial<Launch> & Pick<Launch, 'page' | 'model'>): Launch => ({ protocol: 11, server: facts(),
  ...(more.page === 'viewer' && more.model ? { document: readOf(more.model) as never } : {}), ...more });

/**
 * A host frame and CAD's server, as the page reaches them: its sync, and the engine's routes over `cad_http`, answered
 * here as the engine answers them (`answers`, by path; a route without one never answers). `asked(path)` is what the
 * page sent each: its JSON body, or null for a read.
 */
function host(initial: HostContext, hostCapabilities: Record<string, unknown> = {}) {
  const listeners = new Set<(context: HostContext) => void>();
  let context = initial;
  const bridge = {
    get hostContext() { return context; }, hostCapabilities, hostInfo: {},
    notify: vi.fn(), request: vi.fn(async () => ({})), callTool: vi.fn(),
    onToolResult: () => () => {}, onTeardown: () => () => {},
    onHostContext(listener: (next: HostContext) => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    change(next: HostContext) { context = { ...context, ...next }; for (const listener of [...listeners]) listener(context); },
  };
  const answers: Record<string, Answer> = {
    // The person's settings: read (no body), or changed (`{telemetry}`, `{language}`).
    '/api/settings': body => ({ language: { locale: body?.language?.locale ?? null },
      telemetry: { share: Boolean(body?.telemetry?.share), policy: POLICY } }),
    '/api/local/reveal': () => null,
    '/api/local/activity': () => null,
  };
  const requests: { path: string; search: string; body: any }[] = [];
  const server = {
    sync: vi.fn((_request: Record<string, unknown>): Promise<unknown> => new Promise(() => {})),
    http: vi.fn(async ({ url, body }: { url: string; body: string }) => {
      const target = new URL(url);
      const path = target.pathname;
      const sent = body ? JSON.parse(atob(body)) : null;
      requests.push({ path, search: target.search, body: sent });
      if (!answers[path]) return new Promise(() => {});
      const value = await answers[path](sent, target);
      if (value instanceof Status) return { status: value.status, headers: { 'content-type': 'application/json' }, body: btoa(JSON.stringify(value.body)) };
      return value === null ? { status: 204, headers: {}, body: '' }
        : { status: 200, headers: { 'content-type': 'application/json' }, body: btoa(JSON.stringify(value)) };
    }),
    answers,
    asked: (path: string) => requests.filter(request => request.path === path).map(request => request.body),
    searched: (path: string) => requests.filter(request => request.path === path).map(request => request.search),
    /** The settings' reads (one, for the language, the consent and What's new), and the telemetry answers sent. */
    telemetry: () => requests.filter(request => request.path === '/api/settings' && !request.body?.language && !request.body?.whats_new)
      .map(request => request.body && request.body.telemetry),
  };
  return { bridge, server };
}
// The home, as the engine launches it.
const home = launchOf({ page: 'home', model: null });
const sized = (notify: ReturnType<typeof vi.fn>) => notify.mock.calls.filter(([method]) => method === 'ui/notifications/size-changed');
const ID = '6f1c2a4e-1b2c-5d3e-8f4a-000000000001';

it('a tab host gets the page down to its bottom: the home, with no card to size', () => {
  const { bridge, server } = host({ displayMode: 'fullscreen', safeAreaInsets: { top: 4, bottom: 72 } });
  const { container } = render(<App bridge={bridge as any} server={server as any} launch={{ ...home, surface: 'sidebar' }} />);
  // The home is the viewer with nothing open, at Recents, over an engine with this computer's chooser.
  expect([step(), viewer.props!.home, viewer.props!.workspace!.server.capabilities.pick]).toEqual([{ document: '', place: { view: 'recents' } }, true, true]);
  expect(sized(bridge.notify)).toEqual([]);
  // The host's composer floats over the page's bottom: no strip is kept for it, and lists scroll
  // clear of it.
  const frame = container.firstElementChild as HTMLElement;
  expect([frame.style.paddingTop, frame.style.paddingBottom]).toEqual(['4px', '0px']);
  expect(frame.style.getPropertyValue('--cad-host-bottom-inset')).toBe('72px');
  // The sidebar's chat button floats bottom-right: the corner stays at the left (its top-left, the bottom row Quick Edit's).
  expect(frame.style.getPropertyValue('--cad-viewport-corner-left')).toBe('2px');
  expect(frame.style.getPropertyValue('--cad-viewport-corner-right')).toBe('auto');
  expect(frame.style.getPropertyValue('--cad-viewport-corner-top')).toBe('');
});

it.each(['tab', 'file'] as const)('a %s view keeps the cube left of the floating composer', surface => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const { container } = render(<App bridge={bridge as any} server={server as any} launch={{ ...home, surface }} />);
  const frame = container.firstElementChild as HTMLElement;
  expect(frame.style.getPropertyValue('--cad-viewport-corner-left')).toBe('2px');
  expect(frame.style.getPropertyValue('--cad-viewport-corner-right')).toBe('auto');
  expect(frame.style.getPropertyValue('--cad-viewport-corner-top')).toBe('');
});

it("the home's first read and the engine's facts came with its launch: nothing is asked for either, and a card's picture is its bytes through the tunnel", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  server.answers[`/api/documents/${ID}/thumbnail`] = () => new Status(200, null);
  server.answers['/api/home'] = (_body, url) => ({ place: url.searchParams.get('place'), q: null, rows: [], recent: [], projects: [], truncated: false, revision: 'r2' });
  const row = { id: ID, kind: 'step', name: 'a.step', path: '/work/parts/a.step', project: null, folder: false, gone: false, version: 'v1', size: 1,
    updated: 1, opened: 1, starred: false, picture: 'a.png', parts: null };
  render(<App bridge={bridge as any} server={server as any} launch={{ ...home, home: { place: 'recents', q: null, rows: [row], recent: [], projects: [],
    truncated: false, revision: 'r1' } }} />);
  const workspace = viewer.props!.workspace!;
  // The engine as the launch said it is: its platform, its folders, what it can do here.
  expect([workspace.server.platform, workspace.server.start, workspace.server.capabilities.reveal]).toEqual(['darwin', '/work', true]);
  // The launch's read of Recents is the home's first; the next is the engine's.
  expect((await workspace.home('recents')).rows).toEqual([expect.objectContaining({ id: ID, kind: 'step', picture: 'a.png' })]);
  expect(server.asked('/api/home')).toEqual([]);
  expect((await workspace.home('recents')).rows).toEqual([]);
  expect(server.searched('/api/home')).toEqual(['?place=recents']);
  // A picture, by its document's id and versioned by its name: its bytes, as the frame cannot load the tunnel's address.
  expect(await workspace.picture(row)).toMatch(/^data:image\/png;base64,/);
  expect(server.searched(`/api/documents/${ID}/thumbnail`)).toEqual(['?v=a.png']);
  expect(server.asked('/api/server')).toEqual([]);
});

it("what the view shows is the agent's to know, and the host's links and file actions go through the host", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const replies: ((reply: unknown) => void)[] = [];
  server.sync = vi.fn(() => new Promise(resolve => { replies.push(resolve); }));
  render(<App bridge={bridge as any} server={server as any} launch={home} />);
  // A document on screen: the view says it by its file, at once, on its next sync.
  await vi.waitFor(() => expect(replies.length).toBeGreaterThan(0));
  await act(async () => viewer.props!.onShown!({ document: { id: ID, local: { path: '/work/parts/a.step' } } } as any));
  await act(async () => { replies.shift()!({ requests: [] }); });
  await vi.waitFor(() => expect(server.sync.mock.calls.at(-1)?.[0]).toMatchObject({ model: '/work/parts/a.step', focused: true }), { timeout: 3000 });
  await act(async () => viewer.props!.host.links!.open!('https://github.com/earthtojake/text-to-cad'));
  expect(bridge.request).toHaveBeenCalledWith('ui/open-link', { url: 'https://github.com/earthtojake/text-to-cad' });
  // Feedback and Report Issue open a new issue on the project's tracker, the same way.
  expect(viewer.props!.host.links!.issues).toBe('https://github.com/earthtojake/text-to-cad/issues/new');
  // The app menu names the build: a custom one's version is its release's and its id.
  expect([viewer.props!.host.links!.version, viewer.props!.host.links!.release])
    .toEqual([`${version}-dev.b80844940`, `https://github.com/earthtojake/text-to-cad/releases/tag/v${version}`]);
  // The file menu, by what the engine does here: no page carried, so no link and no browser.
  const { perform, platform } = viewer.props!.host.fileActions!;
  expect([platform, Object.keys(perform!).sort()]).toEqual(['darwin', ['copy-path', 'reveal']]);
  await act(async () => perform!.reveal!({ path: '/work/parts/a.step', kind: 'file' }));
  expect(server.asked('/api/local/reveal')).toEqual([{ path: '/work/parts/a.step' }]);
});

it('every view has the home, but the host\'s file handler shows its file alone', () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'home', model: null, surface: 'tab',
    server: facts({ capabilities: { pick: false, reveal: true } }) })} />);
  // A thread's empty tab is the home; a computer with no chooser has no Import.
  expect([step().document, viewer.props!.home, viewer.props!.workspace!.server.capabilities.pick]).toEqual(['', true, false]);
  cleanup();
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a.step', surface: 'file' })} />);
  // No home, and so no project: a file handler's own file tree is its navigation.
  expect([step().document, viewer.props!.home]).toEqual([idOf('/work/a.step'), false]);
  cleanup();
  // A computer with no file manager to open (a Linux without xdg-open: the engine's `reveal`) is offered none.
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a.step', surface: 'file',
    server: facts({ capabilities: { reveal: false } }) })} />);
  expect(Object.keys(viewer.props!.host.fileActions!.perform!).sort()).toEqual(['copy-path']);
});

it('a launched document is the view\'s first step by its id, opened with the read its launch carried', async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const read = { id: ID, kind: 'step', name: 'a.step', version: 'v1', files: [{ name: 'a.step', size: 1, version: 'v1' }], exports: [],
    local: { path: '/work/a.step', producers: [], sourcePresent: false } };
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a.step', document: read as any })} />);
  expect(step()).toEqual({ document: ID, place: { view: 'recents' } });
  const document = await viewer.props!.client.documents.open(ID);
  expect([document.id, document.name, document.local?.path]).toEqual([ID, 'a.step', '/work/a.step']);
  expect(server.asked(`/api/documents/${ID}`)).toEqual([]);
  expect(server.asked('/api/documents')).toEqual([]);
});

it("the host's file handler keeps the file it opened: a show sent to it changes nothing, and gives it no home", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const replies: ((reply: { requests: unknown[] }) => void)[] = [];
  server.sync = vi.fn(() => new Promise(resolve => { replies.push(resolve); }));
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a.step', surface: 'file' })} />);
  // A show's launch names no surface: it is not this view's to take.
  await act(async () => { replies.shift()!({ requests: [{ seq: 1, type: 'show', launch: launchOf({ page: 'viewer', model: '/work/b.step' }) }] }); });
  expect([step().document, viewer.props!.home, viewer.props!.history.controls!.canGoBack()]).toEqual([idOf('/work/a.step'), false, false]);
});

it("a capture the agent asks with its show is of the model it showed, once that is loaded and drawn: never the one it left, never a refusal while it loads", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const replies: ((reply: { requests: unknown[] }) => void)[] = [];
  // Each sync the view makes: its answer to a capture rides one.
  const synced: { capture?: unknown }[] = [];
  server.sync = vi.fn((request: { capture?: unknown }) => { synced.push(request); return new Promise(resolve => { replies.push(resolve); }); });
  const answered = () => synced.flatMap(request => request.capture ?? []);
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a.step' })} />);
  // A renderer's live controller for `path`, as the shared viewer binds it.
  const bound = (path: string, loading: boolean) => {
    const state = { loading, active: true, resource: { kind: 'workspace-file', path } };
    const unbind = viewer.props!.live!.binding.bind({ readState: () => state, capture: async () => new Blob([path]), thumbnail: async () => new Blob() } as any);
    return { loaded: () => { state.loading = false; }, unbind };
  };
  const a = bound('/work/a.step', false);
  await act(async () => { replies.shift()!({ requests: [
    { seq: 1, type: 'show', launch: launchOf({ page: 'viewer', model: '/work/b.step' }) },
    { seq: 2, type: 'capture', requestId: 'c1' },
  ] }); });
  expect(step().document).toBe(idOf('/work/b.step'));
  a.unbind();
  const b = bound('/work/b.step', true);
  await act(async () => {});  // how long it waits while the view loads is captureSettled's (host/capture.test.ts)
  expect(answered()).toEqual([]);
  b.loaded();
  // The next sync carries the answer, once the one in flight is answered.
  await vi.waitFor(() => expect(replies.length).toBeGreaterThan(0));
  await act(async () => { replies.shift()!({ requests: [] }); });
  await vi.waitFor(() => expect(answered()).toEqual([{ requestId: 'c1', png: btoa('/work/b.step') }]));
});

it('every view has the navbar, the file handler\'s too: the sidebar\'s home, a thread\'s tab, an agent\'s tab and the file handler, with the host\'s controls in it', () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const page = 'http://127.0.0.1:3245/id-p?token=t';
  // A tab host's views: the sidebar's home, a thread's tab and the agent's, each under its navbar, Open in › Browser in
  // the file menu, never a button of its own, and no corner.
  for (const launch of [{ ...home, surface: 'sidebar', browser: 'http://127.0.0.1:3245/?token=t' },
    launchOf({ page: 'viewer', model: '/work/part.step', surface: 'tab', browser: page }),
    launchOf({ page: 'viewer', model: '/work/part.step', surface: 'agent', browser: page })]) {
    cleanup();
    render(<App bridge={bridge as any} server={server as any} launch={launch} />);
    expect([viewer.props!.notice, document.querySelector('[data-card-corner]')]).toEqual([undefined, null]);
    expect(browser()).toEqual(expect.any(Function));
    expect(screen.queryByRole('button', { name: 'Open in browser' })).toBeNull();
  }
  // The file handler: under the same navbar (its name, its ⋯ and the panels' toggles), and no Open in browser even
  // where a page is known.
  cleanup();
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/part.step', surface: 'file', browser: page })} />);
  expect([viewer.props!.notice, browser()]).toEqual([undefined, undefined]);
});

it("Open in › Browser is the file menu's where a launch carried the page: the server opens it from this computer, and only where it cannot is the launch's page opened through the host", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' }, { openLinks: {} });
  let display = true;
  server.answers['/api/local/browser/open'] = () => display ? { opened: true } : new Status(503, { error: 'there is no display to open a browser on' });
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a b.step', browser: 'http://127.0.0.1:3245/id-a?token=t' })} />);
  // Never a navbar button: the file menu's item, the host's file action.
  expect(screen.queryByRole('button', { name: 'Open in browser' })).toBeNull();
  // The library's cards keep their own menu: Copy path, Copy link and Reveal, the browser no host card's.
  expect(Object.keys(viewer.props!.host.fileActions!.perform!).sort()).toEqual(['browser', 'copy-link', 'copy-path', 'reveal']);
  act(() => { void openInBrowser(); });
  // The request names the document, never a URL; the server opened it, so the host is asked nothing.
  await waitFor(() => expect(server.asked('/api/local/browser/open')).toEqual([{ model: idOf('/work/a b.step') }]));
  display = false;
  act(() => { void openInBrowser(); });
  await waitFor(() => expect(bridge.request).toHaveBeenCalledWith('ui/open-link', { url: 'http://127.0.0.1:3245/id-a?token=t' }));
  expect(bridge.request.mock.calls.filter(([method]) => method === 'ui/open-link')).toHaveLength(1);
  // A launch with no page (the engine gave none) has no Browser.
  cleanup();
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a.step' })} />);
  expect(browser()).toBeUndefined();
  expect(viewer.props!.host.navigation).toBeUndefined();
});

it("a page in an app's frame has no addresses: a document opens beside the view in the browser, where a launch carried a page, and a place does not", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' }, { openLinks: {} });
  server.answers['/api/local/browser/open'] = () => ({ opened: true });
  render(<App bridge={bridge as any} server={server as any} launch={{ ...home, surface: 'sidebar', browser: 'http://127.0.0.1:3245/?token=t' }} />);
  const navigation = viewer.props!.host.navigation!;
  // No link to anything (every card and row a button), and Open in browser for a document alone.
  expect([navigation.hrefOf, navigation.openBeside!.kind, navigation.openBeside!.places, viewer.props!.history.hrefOf]).toEqual([undefined, 'browser', false, undefined]);
  // A document by its id: the server opens its page from this computer.
  act(() => { void navigation.openBeside!.open({ document: ID }); });
  await waitFor(() => expect(server.asked('/api/local/browser/open')).toEqual([{ model: ID }]));
  // A place is not offered, and asking for one opens nothing.
  act(() => { void navigation.openBeside!.open({ home: { view: 'project', project: 'p1' } }); });
  expect(server.asked('/api/local/browser/open')).toHaveLength(1);
  // The view on screen stays as it was.
  expect(step().document).toBe('');
  // The file handler shows its file alone: nothing opens beside it.
  cleanup();
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/part.step', surface: 'file', browser: 'http://127.0.0.1:3245/id-p?token=t' })} />);
  expect(viewer.props!.host.navigation).toBeUndefined();
});

it("Copy link copies the engine's own page of the document with a fresh link asked through the tunnel, never the tunnel's origin", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  server.answers['/api/local/link'] = () => ({ link: '1767225600.abc', expires: 1767225600 });
  const written = vi.spyOn(frameClipboard, 'writeText').mockImplementation(async () => {});
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a.step',
    browser: `http://127.0.0.1:3245/${ID}?token=launch` })} />);
  await act(async () => { await viewer.props!.host.fileActions!.perform!['copy-link']!({ path: '/work/a.step', id: ID, kind: 'file' } as any); });
  expect(server.asked('/api/local/link')).toEqual([null]);
  // Handed to the frame's clipboard still on its way, inside the press; it arrives as the page's address.
  expect(await written.mock.calls[0][0]).toBe(`http://127.0.0.1:3245/${ID}?token=1767225600.abc`);
  written.mockRestore();
  // A launch that carries no page has no origin to link: no Copy link.
  cleanup();
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a.step' })} />);
  expect(viewer.props!.host.fileActions!.perform!['copy-link']).toBeUndefined();
});

it("Open in › Browser follows what the view shows: each launch's page, the agent's shows bringing theirs, and the web viewer's home for a file no launch named; a host that opens no links gets a plain link", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const replies: ((reply: { requests: unknown[] }) => void)[] = [];
  server.sync = vi.fn(() => new Promise(resolve => { replies.push(resolve); }));
  server.answers['/api/local/browser/open'] = () => new Status(503, { error: 'there is no display to open a browser on' });
  const open = vi.fn();
  vi.stubGlobal('open', open);
  const opened = async (url: string) => {
    open.mockClear();
    act(() => { void openInBrowser(); });
    await waitFor(() => expect(open).toHaveBeenCalledWith(url, '_blank', 'noopener,noreferrer'));
  };
  render(<App bridge={bridge as any} server={server as any} launch={{ ...home, surface: 'sidebar', browser: 'http://127.0.0.1:3245/?token=t' }} />);
  // The person opens c from the home: no launch named it, so the web viewer's home, where it leads the library.
  act(() => viewer.props!.history.go({ document: '6f1c2a4e-1b2c-5d3e-8f4a-00000000000c', place: { view: 'recents' } }));
  await opened('http://127.0.0.1:3245/?token=t');
  // The agent shows b, with its page.
  await act(async () => { replies.shift()!({ requests: [{ seq: 1, type: 'show', launch: launchOf({ page: 'viewer', model: '/work/b.step', browser: 'http://127.0.0.1:3245/id-b?token=t' }) }] }); });
  await opened('http://127.0.0.1:3245/id-b?token=t');
  expect(bridge.request.mock.calls.filter(([method]) => method === 'ui/open-link')).toEqual([]);
});

it("a view keeps its own history, as a browser's tab does: the agent's shows are steps among the person's, and a show of what is on screen adds none", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  // The agent's shows reach the view on its sync, one reply at a time.
  const replies: ((reply: { requests: unknown[] }) => void)[] = [];
  server.sync = vi.fn(() => new Promise(resolve => { replies.push(resolve); }));
  const agentShows = (model: string, seq: number) => act(async () => {
    replies.shift()!({ requests: [{ seq, type: 'show', launch: launchOf({ page: 'viewer', model }) }] });
  });
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/a.step' })} />);
  const history = viewer.props!.history;
  const at = () => [step().document, history.controls!.canGoBack(), history.controls!.canGoForward()];
  expect(at()).toEqual([idOf('/work/a.step'), false, false]);
  // The agent shows b, and the person opens c: each a step.
  await agentShows('/work/b.step', 1);
  expect(at()).toEqual([idOf('/work/b.step'), true, false]);
  act(() => history.go({ document: idOf('/work/c.step'), place: { view: 'recents' } }));
  expect(at()).toEqual([idOf('/work/c.step'), true, false]);
  act(() => history.controls!.back());
  expect(at()).toEqual([idOf('/work/b.step'), true, true]);
  // The agent's show of what is on screen adds nothing, and keeps what is ahead.
  await agentShows('/work/b.step', 2);
  expect(at()).toEqual([idOf('/work/b.step'), true, true]);
  // Another drops what was ahead, as a person's move does.
  await agentShows('/work/d.step', 3);
  expect(at()).toEqual([idOf('/work/d.step'), true, false]);
  cleanup();
  // A view opened on the home: the home is its first step.
  render(<App bridge={bridge as any} server={server as any} launch={{ ...home, surface: 'tab' }} />);
  expect([step(), viewer.props!.history.controls!.canGoBack()]).toEqual([{ document: '', place: { view: 'recents' } }, false]);
});

it('a Quick Edit queues into a tab host\'s composer always, and sends where the host takes messages', () => {
  const model = launchOf({ page: 'viewer', model: '/work/part.stl' });
  const reach = (capabilities: Record<string, unknown>) => {
    const { bridge, server } = host({ displayMode: 'fullscreen' }, capabilities);
    render(<App bridge={bridge as any} server={server as any} launch={model} />);
    const { promptContext, promptFiles } = viewer.props!.host;
    const reached = [promptContext.getSnapshot().kind, typeof promptContext.send === 'function' ? 'send' : '', Boolean(promptFiles)];
    cleanup();
    return reached;
  };
  // Codex declares model context only sometimes and always forwards it: a tab is never asked.
  expect(reach({ message: { text: {}, image: {} } })).toEqual(['composer', 'send', true]);
  expect(reach({})).toEqual(['composer', '', true]);
});

it('a Quick Edit that reached its destination, and the controls a person used, are counted by the engine, told nothing of the edit', async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' }, { message: { text: {} } });
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/part.stl' })} />);
  viewer.props!.host.usage.used('quickEdit');
  viewer.props!.host.usage.controls([{ control: 'measure', count: 1, seconds: 42 }]);
  await vi.waitFor(() => expect(server.asked('/api/local/activity')).toEqual([{ quickEdit: true }, { controls: [{ control: 'measure', count: 1, seconds: 42 }] }]));
  cleanup();
  // An engine that counts nothing is told nothing.
  const quiet = host({ displayMode: 'fullscreen' });
  render(<App bridge={quiet.bridge as any} server={quiet.server as any} launch={launchOf({ page: 'viewer', model: '/work/part.stl',
    server: facts({ capabilities: { activity: false } }) })} />);
  viewer.props!.host.usage.used('quickEdit');
  await act(async () => {});
  expect(quiet.server.asked('/api/local/activity')).toEqual([]);
});

it('nothing asks about usage stats: the app menu shows the answer, and its toggle changes it', async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const { queryByRole } = render(<App bridge={bridge as any} server={server as any} launch={home} />);
  await act(async () => {});
  // text-to-cad's telemetry is on by default once a `cad` command has said so: the page never asks.
  expect(queryByRole('dialog')).toBeNull();
  expect(viewer.props!.notice).toBeFalsy();
  // The settings read once, for the language, the consent and What's new together: no answer sent.
  expect(server.telemetry()).toEqual([null]);
  // The app menu: Telemetry, the person's setting on the engine.
  expect(viewer.props!.shell!.appSettings).toEqual([expect.objectContaining({ id: 'analytics', checked: false })]);
  await act(async () => viewer.props!.shell!.appSettings![0].onCheckedChange(true));
  expect(server.telemetry().at(-1)).toEqual({ share: true });
  expect(viewer.props!.shell!.appSettings![0].checked).toBe(true);
  await act(async () => viewer.props!.shell!.appSettings![0].onCheckedChange(false));
  expect(server.telemetry().at(-1)).toEqual({ share: false });
  expect(viewer.props!.shell!.appSettings![0].checked).toBe(false);
});

it("a tab says What's new once after a release is installed, kept seen through the engine", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const seen: string[] = [];
  server.answers['/api/settings'] = body => { seen.push(...(body?.whats_new?.seen ?? [])); return { language: { locale: null },
    telemetry: { share: false, policy: POLICY }, whats_new: { seen: [...new Set(seen)], release: '0.11' } }; };
  render(<App bridge={bridge as any} server={server as any} launch={home} />);
  await waitFor(() => expect(viewer.props!.shell!.whatsNew?.entry).toBe('0.11'));
  await act(async () => viewer.props!.shell!.whatsNew!.onDismiss());
  expect(viewer.props!.shell!.whatsNew!.entry).toBeNull();
  expect(server.asked('/api/settings')).toContainEqual({ whats_new: { seen: ['0.11'] } });
});

it('settings changed elsewhere are heard on the sync, never read again on a focus, and a choice the environment made is shown fixed', async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const replies: ((reply: unknown) => void)[] = [];
  server.sync = vi.fn(() => new Promise(resolve => { replies.push(resolve); }));
  render(<App bridge={bridge as any} server={server as any} launch={home} />);
  await act(async () => {});
  expect(viewer.props!.shell!.appSettings![0].checked).toBe(false);
  // The first sync went before anything watched; the next carries what the page watches, and the change comes back on it.
  await vi.waitFor(() => expect(replies.length).toBeGreaterThan(0));
  await act(async () => { replies.shift()!({ requests: [] }); });
  act(() => { window.dispatchEvent(new Event('focus')); });
  await vi.waitFor(() => expect(replies.length).toBeGreaterThan(0));
  expect(server.telemetry()).toEqual([null], 'a focus reads nothing');
  // Another view turned it on: the engine says the settings changed, and the page reads them once.
  const elsewhere = { language: { locale: null }, telemetry: { share: true, reason: 'choice', policy: POLICY } };
  server.answers['/api/settings'] = () => elsewhere;
  await act(async () => { replies.shift()!({ requests: [], events: [{ event: 'settings', data: elsewhere }] }); });
  await waitFor(() => expect(viewer.props!.shell!.appSettings![0].checked).toBe(true));
  expect(server.telemetry()).toEqual([null, null]);
  cleanup();
  // DO_NOT_TRACK: the setting says so, and cannot be changed here.
  const fixed = host({ displayMode: 'fullscreen' });
  fixed.server.answers['/api/settings'] = () => ({ language: { locale: null }, telemetry: { share: false, reason: 'environment', policy: POLICY } });
  render(<App bridge={fixed.bridge as any} server={fixed.server as any} launch={home} />);
  await act(async () => {});
  expect(viewer.props!.shell!.appSettings![0]).toEqual(expect.objectContaining({ disabled: true, label: 'Telemetry (set by your environment)' }));
});

it('the update button: from the launch, outermost in the navbar; a click through the host, the engine going for it no banner, and the next release loaded in the card\'s place', async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const reload = vi.fn(async () => {});
  vi.stubGlobal('__cadShell', { reload });
  let reads = 0;
  server.answers['/api/local/update'] = () => new Status(202, { release: version, instance: 'first',
    cadUpdate: { version, latest: '99.0.0', state: 'working' } });
  server.answers['/api/server'] = () => {
    reads += 1;
    if (reads === 1) return facts({ update: { version, latest: '99.0.0', state: 'working', at: 5, asked: true } });
    if (reads === 2) throw new TypeError('the engine is gone');
    return facts({ release: '99.0.0', instance: 'second', update: { version: '99.0.0', latest: null, state: 'idle' } });
  };
  render(<App bridge={bridge as any} server={server as any}
    launch={{ ...home, surface: 'sidebar', server: facts({ update: { version, latest: '99.0.0', state: 'idle' } }) }} />);
  const button = () => viewer.props!.shell!.update as any;
  expect(button().props.state.latest).toBe('99.0.0');
  expect(server.asked('/api/server')).toEqual([]);  // it draws with the card: nothing read for it
  await act(async () => { button().props.onUpdate(); });
  expect(server.asked('/api/local/update')).toEqual([{}]);
  await waitFor(() => expect(button().props.phase.phase).toBe('restarting'), { timeout: 5000 });
  expect(reload).toHaveBeenCalledOnce();
  expect(screen.queryByText(/stopped responding/)).toBeNull();
});

it('a card whose shell cannot load another app says CAD was updated once the next release answers', async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  vi.stubGlobal('__cadShell', {});
  server.answers['/api/server'] = () => facts({ release: '99.0.0', instance: 'second', update: { version: '99.0.0', latest: null, state: 'idle' } });
  render(<App bridge={bridge as any} server={server as any}
    launch={{ ...home, surface: 'sidebar', server: facts({ update: { version, latest: '99.0.0', state: 'working', at: 5 } }) }} />);
  await waitFor(() => expect(screen.getByText('Close this tab and open CAD again to use the new version.')).toBeTruthy(), { timeout: 5000 });
});

it('a launch that carries no update (cad cannot update itself) shows no button', () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  render(<App bridge={bridge as any} server={server as any} launch={{ ...home, surface: 'sidebar' }} />);
  expect(viewer.props!.shell!.update).toBeNull();
  expect(viewer.props!.shell!.alert).toBeNull();
});

it('a failed update the launch carries is the viewer\'s alert, put away through the host for every page', async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  const failed = { version, latest: '99.0.0', state: 'failed', at: 7, cause: 'helper_crash', log: '/s/auto-update.log' };
  server.answers['/api/local/update'] = () => new Status(200, { release: version, instance: 'first', cadUpdate: { ...failed, dismissed: true } });
  render(<App bridge={bridge as any} server={server as any} launch={{ ...home, surface: 'sidebar', server: facts({ update: failed }) }} />);
  const alert = () => viewer.props!.shell!.alert!;
  expect([alert().alert.title, alert().alert.details, alert().alert.reportable, alert().dismissed]).toEqual(
    ['Couldn’t update to 99.0.0', 'cad update\n# The update\'s log: /s/auto-update.log', undefined, false]);  // cad's own: Report Issue
  await act(async () => { alert().onDismiss(); });
  expect(server.asked('/api/local/update')).toEqual([{ dismiss: 7 }]);
  await waitFor(() => expect(alert().dismissed).toBe(true));
});

it("a launch that carried no description of the engine has the page read it once, and the page is what the engine says it is", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  server.answers['/api/server'] = () => facts({ platform: 'darwin', capabilities: { pick: true, pickAny: true, reveal: true, link: false, activity: false } });
  render(<App bridge={bridge as any} server={server as any} launch={{ ...home, server: undefined }} />);
  await waitFor(() => expect(viewer.props!.workspace!.server.capabilities.pickAny).toBe(true));
  expect([viewer.props!.host.fileActions!.platform, Object.keys(viewer.props!.host.fileActions!.perform!).sort()]).toEqual(['darwin', ['copy-path', 'reveal']]);
  await act(async () => {});
  expect(server.asked('/api/server')).toEqual([null]);
});

it("a launch with no read of its document names its step by the id the engine answers for its file; a file with none, by its path", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  server.answers['/api/documents'] = (_body, url) => url.searchParams.get('path') === '/work/gone.step'
    ? new Status(404, { error: 'no CAD file at /work/gone.step' }) : readOf(url.searchParams.get('path')!);
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/n.step', document: undefined })} />);
  expect(viewer.props).toBeNull();
  await waitFor(() => expect(step().document).toBe(idOf('/work/n.step')));
  // The view opens it by the read that answered the id: nothing is asked again.
  expect((await viewer.props!.client.documents.open(idOf('/work/n.step'))).id).toBe(idOf('/work/n.step'));
  expect([server.searched('/api/documents'), server.asked(`/api/documents/${idOf('/work/n.step')}`)]).toEqual([['?path=%2Fwork%2Fn.step'], []]);
  cleanup();
  viewer.props = null;
  render(<App bridge={bridge as any} server={server as any} launch={launchOf({ page: 'viewer', model: '/work/gone.step', document: undefined })} />);
  await waitFor(() => expect(step().document).toBe('/work/gone.step'));
});

it("the person's Light or Dark holds through every change of the host's context, its theme's among them", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen', theme: 'light' });
  followHostTheme(bridge as any);
  render(<App bridge={bridge as any} server={server as any} launch={home} />);
  await act(async () => { viewer.props!.shell!.colorScheme!.onPreferenceChange('dark'); });
  expect(document.documentElement.classList.contains('dark')).toBe(true);
  act(() => { bridge.change({ safeAreaInsets: { top: 0, bottom: 40 } }); });
  act(() => { bridge.change({ theme: 'light' }); });
  expect(document.documentElement.classList.contains('dark')).toBe(true);
  // System: the host's theme again, as it changes.
  await act(async () => { viewer.props!.shell!.colorScheme!.onPreferenceChange('system'); });
  expect(document.documentElement.classList.contains('dark')).toBe(false);
  act(() => { bridge.change({ theme: 'dark' }); });
  expect(document.documentElement.classList.contains('dark')).toBe(true);
});

it("the page's crashes reach the engine through the app's one workspace, those from before it was up among them", async () => {
  const { bridge, server } = host({ displayMode: 'fullscreen' });
  sendCrash({ type: 'TypeError', frames: [], handled: false } as never);
  render(<App bridge={bridge as any} server={server as any} launch={home} />);
  await waitFor(() => expect(server.asked('/api/local/activity')).toEqual([{ crash: { type: 'TypeError', frames: [], handled: false } }]));
});
