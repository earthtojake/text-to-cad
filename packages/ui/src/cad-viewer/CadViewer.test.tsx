import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import type { ReactElement } from 'react';
import { afterEach, expect, test, vi } from 'vitest';
import { unavailablePromptContext } from '@cad/core/prompt';
import { ViewerRequestError } from '@cad/core/client';
import type { FileViewerProps } from '../file-viewer/types.js';
// The built package: its renderers' modules are JSX in `.js`, which only the build compiles.
import { CadViewer } from '../../dist/cad-viewer/index.js';
import { createLiveRegistry } from '../../dist/host/liveRegistry.js';
import { createMemoryHistory } from '../../dist/host/history.js';
import { fakeWorkspace, homeRead, homeRow } from '../../dist/host/testing/workspace.js';
import { createTabStore, memoryTabRecord } from '../../dist/tab-store/tabStore.js';
import { viewerLinks } from '../../dist/file-viewer/navigation/links.js';

// The shared FileViewer, reduced to what this composition hands it: the one view, on screen.
const viewer = vi.hoisted(() => ({ props: null as FileViewerProps | null }));
vi.mock('../../dist/file-viewer/FileViewer.js', () => ({ FileViewer: (props: FileViewerProps) => { viewer.props = props; return null; } }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); viewer.props = null; });

const A = '6f1c2a4e-1b2c-5d3e-8f4a-00000000000a';
const B = '6f1c2a4e-1b2c-5d3e-8f4a-00000000000b';
const RECENTS = { view: 'recents' as const };
/** A document as an engine's read answers it: its file (its version another than the document's), its project, and what watching it hears (`say`). */
function documentOf(id: string, path: string, project: object | null = null, { version = 'v1' } = {}) {
  const listeners = new Set<(change: object) => void>();
  return { id, kind: /\.(kicad_pcb|kicad_sch)$/.exec(path)?.[1] ?? 'step', name: path.split('/').pop()!, version, files: [{ name: path.split('/').pop()!, size: 4, version: `file-${version}` }], read: async () => new Uint8Array(),
    local: { path, project },
    watch(onChange: (change: object) => void) { listeners.add(onChange); return () => { listeners.delete(onChange); }; },
    say(change: object) { for (const listener of [...listeners]) listener(change); } };
}
/** The page's CAD service: its documents by id or by path, each open noted, and its events port. */
function cadClient(documents: ReturnType<typeof documentOf>[] = []) {
  const missing = (ref: string) => Object.assign(new Error(`no document ${ref} is here`), { code: 'cad-file-missing', status: 404, path: '' });
  const subscriptions = new Set<{ watched: unknown; onEvent: (event: object) => void }>();
  return {
    documents: { open: vi.fn(async (ref: string, _options?: object) => {
      const found = documents.find(document => document.id === ref || document.local.path === ref);
      if (!found) throw missing(ref);
      // Each open its own read, as an engine's is.
      return { ...found };
    }) },
    events: { subscribe(watched: unknown, onEvent: (event: object) => void) { const entry = { watched, onEvent }; subscriptions.add(entry); return () => { subscriptions.delete(entry); }; } },
    subscriptions,
    dispose() {},
  };
}
const ports = (extra: object = {}) => ({ clipboard: { writeText: async () => {}, writeImage: async () => {} },
  promptContext: unavailablePromptContext, environment: { colorScheme: 'light' as const }, ...extra });
const props = () => viewer.props!;
/** The file viewer opens the file it was handed, as it does: through the view's own file source. */
const opened = () => act(async () => { await props().host.files.stat(props().file!, { signal: new AbortController().signal }); });

test('the viewer shows the document its history is at, by its id, opened by one read; what it asks for is a step of the history', async () => {
  const a = documentOf(A, '/models/a.step'), b = documentOf(B, '/models/b.step');
  const client = cadClient([a, b]);
  const workspace = fakeWorkspace();
  const tabStore = createTabStore(memoryTabRecord());
  const history = createMemoryHistory({ document: A, place: RECENTS });
  const shown: unknown[] = [];
  const view = (home = true) => <CadViewer client={client as never} workspace={workspace} home={home} history={history} host={ports()} tabStore={tabStore}
    live={createLiveRegistry()} onShown={next => shown.push(next)} />;
  const { rerender } = render(view());
  // One renderer per file family, every one reading the tab's settings; a STEP opens as an .xbf does.
  expect(props().renderers.map(renderer => renderer.id)).toEqual(['dxf', 'board', 'schematic', 'mesh', 'field', 'robot', 'xbf']);
  // The document by its id, named as nothing yet: never by its id.
  expect([props().file, props().name, props().filePath]).toEqual([A, '', null]);
  await opened();
  // ONE read, kept for its renderer's own open; the host hears it, and it joins the home's Recents.
  expect(client.documents.open.mock.calls).toEqual([[A, { signal: expect.any(AbortSignal), keep: true }]]);
  expect([props().name, props().filePath, shown, workspace.changed]).toEqual(['a.step', '/models/a.step', [{ document: a }], [['opened', A]]]);
  // A document the viewer asks for (the project's previous or next) is opened through the documents, and shown by its id:
  // a new step; the one on screen is shown already.
  await act(async () => props().host.navigation.openFile!(B));
  await act(async () => props().host.navigation.openFile!(B));
  expect(history.current()).toEqual({ document: B, place: RECENTS });
  // The navbar's logo leads home, a step of its own; Back returns.
  act(() => props().host.navigation.home!());
  expect(history.current()).toEqual({ document: '', place: RECENTS });
  expect(props().file).toBeNull();
  act(() => props().history!.back());
  expect(props().file).toBe(B);
  // A view with no home (a file handler's) shows its file and nothing else: no home to lead to, no other file, no history.
  rerender(view(false));
  expect([props().host.navigation.home, props().host.navigation.openFile, props().history]).toEqual([undefined, undefined, undefined]);
});

test("the home's layout and order are the tab's, kept beside each other and across a document shown meanwhile", () => {
  const tabStore = createTabStore(memoryTabRecord());
  const history = createMemoryHistory({ document: '', place: RECENTS });
  render(<CadViewer client={cadClient() as never} workspace={fakeWorkspace()} history={history} host={ports()} tabStore={tabStore} live={createLiveRegistry()} />);
  const home = () => props().presentation!.home as { props: { layout: string; sort: string; onLayoutChange(layout: string): void; onSortChange(sort: string): void } };
  expect([home().props.layout, home().props.sort]).toEqual(['grid', 'activity']);
  act(() => home().props.onLayoutChange('list'));
  act(() => home().props.onSortChange('viewed'));
  expect(tabStore.settings.getSnapshot().library).toEqual({ layout: 'list', sort: 'viewed' });
  act(() => history.go({ document: A, place: RECENTS }));
  act(() => history.controls!.back());
  expect([home().props.layout, home().props.sort]).toEqual(['list', 'viewed']);
});

test('a document that is not there says so by its path, watched until it is back; any other failure says why; each with the way home where the view has one', async () => {
  const client = cadClient();
  const history = createMemoryHistory({ document: A, place: RECENTS });
  const view = (home: boolean, locale?: string) => <CadViewer client={client as never} workspace={fakeWorkspace()} home={home} history={history}
    host={ports({ environment: { colorScheme: 'light', locale } })} tabStore={createTabStore(memoryTabRecord())} live={createLiveRegistry()} />;
  const { rerender } = render(view(true));
  const failure = (missing: boolean, path = '/models/gone.step') => render(<>{props().presentation!.error!({ message: 'The viewer stopped', missing,
    error: Object.assign(new Error('gone'), { path }), reload: () => {} })}</>);
  const missing = failure(true);
  expect([missing.getByText('File does not exist'), missing.getByText('/models/gone.step')]).toHaveLength(2);
  // Watched by its id on the events port, so it opens again once its file is back.
  expect([...client.subscriptions].map(({ watched }) => watched)).toContainEqual({ documents: [A] });
  fireEvent.click(missing.getByRole('button', { name: 'Go home' }));
  expect(history.current()).toEqual({ document: '', place: RECENTS });
  missing.unmount();
  act(() => history.controls!.back());
  // An id nothing here knows: not known, never in the engine's words.
  const unknown = failure(true, '');
  expect([unknown.getByText('This document is not known'), unknown.queryByText('The viewer stopped')]).toEqual([expect.anything(), null]);
  unknown.unmount();
  const broken = failure(false);
  expect([broken.getByText('Could not open that file'), broken.getByText('The viewer stopped'), broken.getByRole('button', { name: 'Go home' })]).toHaveLength(3);
  broken.unmount();
  // In the language the host names.
  rerender(view(true, 'zh-CN'));
  const zh = failure(true);
  expect([zh.getByText('文件不存在'), zh.getByRole('button', { name: '返回主页' })].every(Boolean)).toBe(true);
  zh.unmount();
  rerender(view(false));
  expect(failure(true).queryByRole('button', { name: 'Go home' })).toBeNull();
});

test('a document gone from under the page keeps its name and its project, and its page names the file it was', async () => {
  const project = { id: 'p1', name: 'parts', root: '/models', folder: 'real' };
  const client = cadClient([documentOf(A, '/models/real/a.step', project)]);
  const workspace = fakeWorkspace({ read: async place => homeRead(place, [], { projects: [{ id: 'p1', name: 'parts', root: '/models', created: 1, opened: 1, missing: false }] }) });
  render(<CadViewer client={client as never} workspace={workspace} history={createMemoryHistory({ document: A, place: RECENTS })} host={ports()}
    tabStore={createTabStore(memoryTabRecord())} live={createLiveRegistry()} />);
  await opened();
  // Its file gone: its view opens it again, and the open fails; the page still names it and its project.
  client.documents.open.mockImplementationOnce(async () => { throw Object.assign(new Error('gone'), { code: 'cad-file-missing', path: '' }); });
  await act(async () => { await props().host.files.stat(A, { signal: new AbortController().signal }).catch(() => {}); });
  expect([props().name, props().project?.name]).toEqual(['a.step', 'parts']);
  const gone = render(<>{props().presentation!.error!({ message: 'gone', missing: true, error: Object.assign(new Error('gone'), { path: '' }) })}</>);
  expect([gone.getByText('File does not exist'), gone.getByText('/models/real/a.step')].every(Boolean)).toBe(true);
});

test("a model on screen is said opened once, and the page takes no picture of it nor counts it: the engine draws and counts what it serves", async () => {
  const a = documentOf(A, '/models/a.step');
  const workspace = fakeWorkspace();
  const live = createLiveRegistry();
  render(<CadViewer client={cadClient([a]) as never} workspace={workspace} history={createMemoryHistory({ document: A, place: RECENTS })} host={ports()}
    tabStore={createTabStore(memoryTabRecord())} live={live} />);
  await opened();
  const shot = vi.fn(async () => new Blob(['png']));
  await act(async () => { live.binding.bind({ readState: () => ({ active: true, loading: false, resource: { kind: 'workspace-file', path: '/models/a.step' }, revision: 'v1' }),
    capture: async () => new Blob(), thumbnail: shot }); });
  await act(async () => a.say({ type: 'version', version: 'v2', files: [{ name: 'a.step', size: 4, version: 'file-v2' }] }));
  await vi.waitFor(() => expect(workspace.changed).toContainEqual(['opened', A]));
  expect([shot.mock.calls.length, workspace.changed]).toEqual([0, [['opened', A]]]);
});


test("a board on screen is pictured by the page once it settles, at each version its view draws, kept by its own file's version, never of a version not shown", async () => {
  const board = documentOf(A, '/models/a.kicad_pcb');
  const workspace = fakeWorkspace();
  const live = createLiveRegistry();
  render(<CadViewer client={cadClient([board]) as never} workspace={workspace} history={createMemoryHistory({ document: A, place: RECENTS })} host={ports()}
    tabStore={createTabStore(memoryTabRecord())} live={live} />);
  await opened();
  let drawn = 'v1';
  const shot = vi.fn(async () => new Blob(['png']));
  await act(async () => { live.binding.bind({ readState: () => ({ active: true, loading: false, resource: { kind: 'workspace-file', path: '/models/a.kicad_pcb' }, revision: drawn }),
    capture: async () => new Blob(), thumbnail: shot }); });
  await vi.waitFor(() => expect(workspace.changed).toContainEqual(['picture', A, 'file-v1']));
  // A new version heard: pictured again, once it is drawn, by its file's new version.
  drawn = 'v2';
  await act(async () => board.say({ type: 'version', version: 'v2', files: [{ name: 'a.kicad_pcb', size: 4, version: 'file-v2' }] }));
  await vi.waitFor(() => expect(workspace.changed).toContainEqual(['picture', A, 'file-v2']));
  expect(shot).toHaveBeenCalledTimes(2);
  // A version heard while the view still draws the one before: its picture is of that one, and is not kept.
  await act(async () => board.say({ type: 'version', version: 'v3', files: [{ name: 'a.kicad_pcb', size: 4, version: 'file-v3' }] }));
  await vi.waitFor(() => expect(shot).toHaveBeenCalledTimes(3));
  expect(workspace.changed.filter(([what]) => what === 'picture')).toEqual([['picture', A, 'file-v1'], ['picture', A, 'file-v2']]);
});

test("the person's settings and the host's links go to the file viewer for Settings; the home has no links of its own", async () => {
  const appSettings = [{ id: 'analytics', label: 'Share anonymous usage data', checked: false, onCheckedChange: () => {} }];
  render(<CadViewer client={cadClient() as never} workspace={fakeWorkspace()} history={createMemoryHistory({ document: '', place: RECENTS })}
    host={ports({ links: viewerLinks({ version: '0.7.4' }) })} tabStore={createTabStore(memoryTabRecord())} live={createLiveRegistry()} shell={{ appSettings }} />);
  expect(props().appSettings).toBe(appSettings);
  expect(props().host.links).toEqual(expect.objectContaining({ version: '0.7.4' }));
  const home = render(props().presentation!.home as ReactElement);
  await home.findByRole('heading', { level: 1, name: 'Recents' });
  expect(home.queryByRole('link')).toBeNull();
});

test("Settings' Model view rows and its Community go to the file viewer as the host's: the shell's, unless the host hands its own; with neither, none", () => {
  const display = { background: { value: 'dark' as const, onChange: vi.fn() }, navigation: { value: 'cube' as const, onChange: vi.fn() },
    grid: { value: false, onChange: vi.fn() } };
  const community = { donate: { value: false, onChange: vi.fn() }, discord: { value: true, onChange: vi.fn() } };
  const view = (host: object, shell: object = {}) => <CadViewer client={cadClient() as never} workspace={fakeWorkspace()}
    history={createMemoryHistory({ document: '', place: RECENTS })} host={ports(host)} tabStore={createTabStore(memoryTabRecord())}
    live={createLiveRegistry()} shell={shell} />;
  const { rerender } = render(view({}, { display, community }));
  expect([props().host.background, props().host.navigationGizmo, props().host.showGrid, props().host.community])
    .toEqual([display.background, display.navigation, display.grid, community]);
  const own = { value: 'axes', onChange() {} };
  rerender(view({ navigationGizmo: own, community: null }, { display, community }));
  expect([props().host.background, props().host.navigationGizmo, props().host.community]).toEqual([display.background, own, null]);
  rerender(view({}));
  expect([props().host.background, props().host.navigationGizmo, props().host.showGrid, props().host.community]).toEqual([null, null, null, null]);
});

test("the home's sidebar is kept in the tab's settings: the person's choice and its width, handed back to the home each time and after a reload", () => {
  const storage = memoryTabRecord();
  const page = (tabStore: ReturnType<typeof createTabStore>) => <CadViewer client={cadClient() as never} workspace={fakeWorkspace()}
    history={createMemoryHistory({ document: '', place: RECENTS })} host={ports()} tabStore={tabStore} live={createLiveRegistry()} />;
  const home = () => props().presentation!.home as { props: { panel: object | null; onPanelChange(panel: object): void } };
  const tabStore = createTabStore(storage);
  const { unmount } = render(page(tabStore));
  expect([home().props.panel, tabStore.settings.getSnapshot().library]).toEqual([null, { layout: 'grid', sort: 'activity' }]);
  act(() => home().props.onPanelChange({ open: false, width: 304 }));
  expect(tabStore.settings.getSnapshot().library).toEqual({ layout: 'grid', sort: 'activity', panel: { open: false, width: 304 } });
  unmount();
  const reloaded = createTabStore(storage);
  render(page(reloaded));
  expect(home().props.panel).toEqual({ open: false, width: 304 });
  act(() => home().props.onPanelChange({}));
  expect(reloaded.settings.getSnapshot().library).toEqual({ layout: 'grid', sort: 'activity' });
});

test("Export is the file menu's, never the navbar's, and not there without downloads; What's new waits for something on screen", () => {
  const live = createLiveRegistry();
  const history = createMemoryHistory({ document: '', place: RECENTS });
  const whatsNew = { entry: '0.11', onDismiss: vi.fn() };
  render(<CadViewer client={cadClient() as never} workspace={fakeWorkspace()} history={history} host={ports()} tabStore={createTabStore(memoryTabRecord())}
    live={live} shell={{ whatsNew }} />);
  expect([props().navbarActions ?? null, props().fileMenuItems ?? null]).toEqual([null, null]);
  expect(screen.getByRole('dialog').getAttribute('data-whats-new')).toBe('0.11');
  act(() => history.go({ document: A, place: RECENTS }));
  expect(screen.queryByRole('dialog')).toBeNull();  // the file's loading page: its renderer is not up
  act(() => { live.binding.bind({ readState: () => ({}), capture: async () => new Blob(), thumbnail: async () => new Blob() }); });
  expect(screen.getByRole('dialog')).toBeTruthy();
});

test("a host that takes reports offers Report in a document's ⋯ menu, opening its form for that document in a new tab", async () => {
  const opens: unknown[][] = [];
  vi.stubGlobal('open', (...args: unknown[]) => { opens.push(args); return null; });
  const history = createMemoryHistory({ document: A, place: RECENTS });
  const host = ports({ report: (id: string) => `/report?link=${id}` });
  render(<CadViewer client={cadClient([documentOf(A, '/models/a.step')]) as never} workspace={fakeWorkspace()} history={history} host={host}
    tabStore={createTabStore(memoryTabRecord())} live={createLiveRegistry()} />);
  const items = props().fileMenuItems as ReactElement<{ children: (ReactElement<{ onSelect(): void; children: unknown }> | null)[] }>;
  const report = items.props.children.find(child => child?.props && 'data-report-document' in (child.props as object))!;
  expect(report.props.children).toBe('Report…');
  act(() => report.props.onSelect());
  expect(opens).toEqual([[`/report?link=${A}`, '_blank', 'noopener']]);
  // The home has no document to report, and a host with no reports offers none.
  act(() => history.go({ document: '', place: RECENTS }));
  expect(props().fileMenuItems ?? null).toBeNull();
});

test("a failure handed on is the host's where it takes them, else the alert card's, over the host's own alert until put away; one the backend did not answer is neither", () => {
  const notice = { alert: { severity: 'warning' as const, title: 'A notice' }, dismissed: false, onDismiss: vi.fn(), onReopen: vi.fn() };
  const view = (onError?: (error: Error) => void) => <CadViewer client={cadClient([documentOf(A, '/models/a.step')]) as never} workspace={fakeWorkspace()}
    history={createMemoryHistory({ document: A, place: RECENTS })} host={ports()} tabStore={createTabStore(memoryTabRecord())} live={createLiveRegistry()}
    shell={{ alert: notice }} onError={onError} />;
  type Card = ReactElement<{ alert: { severity: string; title: string; message?: string }; onDismiss(): void }>;
  const card = () => (props().alert?.card as Card | null)?.props ?? null;
  const { rerender } = render(view());
  expect(card()?.alert.title).toBe('A notice');
  // Reveal refused where no file manager can be opened: the engine's words and what to do, in the card.
  const refused = new Error("No file manager can be opened on this computer. copy the file's path and open its folder another way");
  act(() => props().onError!(refused));
  expect(card()?.alert).toEqual({ severity: 'error', kind: 'status', blocking: false, title: 'Couldn’t complete the action', message: refused.message });
  act(() => card()!.onDismiss());
  expect([card()?.alert.title, notice.onDismiss.mock.calls.length]).toEqual(['A notice', 0]);
  // Nothing answered: said beside the control used, never in the card.
  act(() => props().onError!(new ViewerRequestError({ operation: 'reveal', url: '/api/local/reveal', method: 'POST', kind: 'network', detail: 'Failed to fetch' })));
  expect(card()?.alert.title).toBe('A notice');
  // A host that takes failures has them.
  const taken = vi.fn();
  rerender(view(taken));
  act(() => props().onError!(refused));
  expect([taken.mock.calls, card()?.alert.title]).toEqual([[[refused]], 'A notice']);
});

type HomeProps = { place: unknown; from: { path: string; id: string | null; name: string } | null; onBack(): void; onPlaceChange(place: unknown): void;
  onPlaceShown(name: string): void; navigation: { hrefOf?: unknown; openBeside?: unknown } };
const homeProps = () => (props().presentation!.home as { props: HomeProps }).props;

test("a document in a project has its project's name before its own and its folder's files, read as the home reads that place and again as it moves; the name shows that folder with the document just left remembered", async () => {
  const project = { id: 'p1', name: 'parts', root: '/models/parts', folder: 'v3' };
  const client = cadClient([documentOf(A, '/models/parts/v3/a.step', project)]);
  let rows = [homeRow('/models/parts/v3/a.step', { id: A, project: { id: 'p1', path: 'v3/a.step' } })];
  const workspace = fakeWorkspace({ read: async place => homeRead(place, rows, { projects: [{ id: 'p1', name: 'parts', root: '/models/parts', created: 1, opened: 1, missing: false }] }) });
  const history = createMemoryHistory({ document: A, place: RECENTS });
  render(<CadViewer client={client as never} workspace={workspace} history={history} host={ports()} tabStore={createTabStore(memoryTabRecord())} live={createLiveRegistry()} />);
  expect(props().project).toBeNull();
  await opened();
  // Its name from its read; the files of its folder by their ids, which [ and ] step through.
  expect(props().project?.name).toBe('parts');
  await vi.waitFor(() => expect(props().project?.documents?.map(row => row.id)).toEqual([A]));
  expect(workspace.asked).toContainEqual(['project/p1/v3', '']);
  // The folder moved: read again, never on a timer.
  rows = [...rows, homeRow('/models/parts/v3/b.step', { id: B, project: { id: 'p1', path: 'v3/b.step' } })];
  act(() => workspace.say({ type: 'home', place: 'project/p1/v3', revision: 'r2' }));
  await vi.waitFor(() => expect(props().project?.documents?.map(row => row.id)).toEqual([A, B]));
  // A host with no addresses: the name is no link.
  expect(props().project?.href).toBeNull();
  // Its name shows the home at that project's page, at the folder the document is in, the document just left ringed.
  act(() => props().project!.onShow());
  expect(history.current()).toEqual({ document: '', place: { view: 'project', project: 'p1', path: 'v3' } });
  expect(homeProps().from).toMatchObject({ path: '/models/parts/v3/a.step', id: A, name: 'a.step' });
  act(() => homeProps().onBack());
  expect(history.current().document).toBe(A);
  // Another place forgets it, for good.
  act(() => history.controls!.back());
  act(() => history.go({ document: '', place: RECENTS }));
  act(() => history.go({ document: '', place: { view: 'project', project: 'p1' } }));
  expect(homeProps().from).toBeNull();
});

test("the home's place is the history's, and the host hears each place's name", async () => {
  const history = createMemoryHistory({ document: '', place: RECENTS });
  const shown: unknown[] = [];
  render(<CadViewer client={cadClient() as never} workspace={fakeWorkspace()} history={history} host={ports()} tabStore={createTabStore(memoryTabRecord())}
    live={createLiveRegistry()} onShown={next => shown.push(next)} />);
  expect(homeProps().place).toEqual(RECENTS);
  act(() => homeProps().onPlaceChange({ view: 'pinned' }));
  expect([homeProps().place, history.current()]).toEqual([{ view: 'pinned' }, { document: '', place: { view: 'pinned' } }]);
  // The navbar's logo leads to the home's first place; a press's event is no place.
  act(() => (props().host.navigation.home as (event?: unknown) => void)({ view: window, type: 'click' }));
  expect(homeProps().place).toEqual(RECENTS);
  // The home says its place's name, as the person reads it, for the host's page title.
  act(() => homeProps().onPlaceShown('Recents'));
  expect(shown).toEqual([{ home: RECENTS, name: 'Recents' }]);
  // A place the home no longer has, asked for, is Recents.
  act(() => props().host.navigation.home!({ view: 'standalone' } as never));
  expect(history.current()).toEqual({ document: '', place: RECENTS });
});

test("each step's address and the host's Open in new tab reach the home, the project's name and the viewer's navigation; a view with no home has neither", async () => {
  const project = { id: 'p1', name: 'parts', root: '/models/parts', folder: '' };
  const history = { ...createMemoryHistory({ document: A, place: RECENTS }),
    hrefOf: (step: { document: string; place: { view: string; project?: string } }) => step.document ? `/${step.document}` : `/?project=${step.place.project}` };
  const openBeside = { kind: 'tab' as const, open() {} };
  const view = (home = true) => <CadViewer client={cadClient([documentOf(A, '/models/parts/a.step', project)]) as never} workspace={fakeWorkspace()} home={home}
    history={history as never} host={ports({ navigation: { openBeside } })} tabStore={createTabStore(memoryTabRecord())} live={createLiveRegistry()} />;
  const { rerender } = render(view());
  await opened();
  expect([typeof props().host.navigation.hrefOf, props().host.navigation.openBeside, typeof props().host.navigation.home]).toEqual(['function', openBeside, 'function']);
  expect(props().host.navigation.hrefOf!({ document: B })).toBe(`/${B}`);
  expect(props().project?.href).toBe('/?project=p1');
  rerender(view(false));
  expect(props().host.navigation).toEqual({});
});

test("a document in no project offers to import its folder as a project, the chooser starting at its folder, and is read again to say its project, which is no new opening", async () => {
  const client = cadClient([documentOf(A, '/models/parts/a.step')]);
  const workspace = fakeWorkspace({ features: { computer: { pick: true } }, pick: async () => '/models/parts' });
  const shown: unknown[] = [];
  render(<CadViewer client={client as never} workspace={workspace} history={createMemoryHistory({ document: A, place: RECENTS })} host={ports()}
    tabStore={createTabStore(memoryTabRecord())} live={createLiveRegistry()} onShown={next => shown.push(next)} />);
  await opened();
  client.documents.open.mockClear();
  await act(async () => { props().onImportFolder!(); });
  expect(workspace.changed).toEqual(expect.arrayContaining([['pick', 'folder', '/models/parts'], ['add', '/models/parts']]));
  expect(client.documents.open.mock.calls.map(([ref]) => ref)).toEqual([A]);
  expect([workspace.changed.filter(([what]) => what === 'opened'), shown.length]).toEqual([[['opened', A]], 1]);
});

test("mounts the search of every document once, over a document and the home, with the document on screen and its project; a view with no home has none", async () => {
  const project = { id: 'p1', name: 'parts', root: '/models/parts', folder: '' };
  const history = createMemoryHistory({ document: A, place: RECENTS });
  const workspace = fakeWorkspace();
  const view = (home = true) => <CadViewer client={cadClient([documentOf(A, '/models/parts/a.step', project)]) as never} workspace={workspace} home={home}
    history={history} host={ports()} tabStore={createTabStore(memoryTabRecord())} live={createLiveRegistry()} />;
  const { rerender } = render(view());
  await opened();
  const search = () => [props().overlay].flat().flatMap(node => ((node as ReactElement)?.props as { children?: unknown })?.children ?? [])
    .flat().find(node => (node as ReactElement | null)?.props && 'search' in ((node as ReactElement).props as object)) as ReactElement<any> | undefined;
  expect(search()!.props).toMatchObject({ workspace, current: { id: A, path: '/models/parts/a.step', project: { id: 'p1', name: 'parts' } } });
  expect(search()!.props.navigation).toBe(props().host.navigation);
  expect(search()!.props.search.open).toBe(false);
  act(() => props().onSearch!());
  expect(search()!.props.search.open).toBe(true);
  act(() => history.go({ document: '', place: RECENTS }));
  expect(search()!.props.current).toMatchObject({ id: null, path: null, project: null });
  rerender(view(false));
  expect([props().onSearch, search()]).toEqual([null, undefined]);
});
