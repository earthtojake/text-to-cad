import { createRoot } from 'react-dom/client';
import { useMemo, useState, useSyncExternalStore } from 'react';
import { FileViewer } from '@cad/ui/file-viewer';
import type { FileSource } from '@cad/ui/file-viewer';
import { createCadClient, createEngineDerived, createEventSocket } from '@cad/core/client';
import { createKicadPlotter } from '@cad/core/lib/kicad/plotWorkerClient.js';
import { ENGINE_ENVIRONMENT } from '@cad/core/lib/xbf/__fixtures__/served.js';
import { provideXbfLookEnvironment } from '@cad/core/lib/xbf/xbfLook.js';
import { createTabStore, memoryTabRecord, useTabViewerState } from '@cad/ui/tab-store';
import type { TabRecordStorage, TabStore } from '@cad/ui/tab-store';
import { createBoardRenderer } from '@cad/ui/renderers/board';
import { createSchematicRenderer } from '@cad/ui/renderers/schematic';
import { createDxfRenderer } from '@cad/ui/renderers/dxf';
import { createMeshRenderer } from '@cad/ui/renderers/mesh';
import { createFieldRenderer } from '@cad/ui/renderers/field';
import { createRobotRenderer } from '@cad/ui/renderers/robot';
import { createXbfRenderer } from '@cad/ui/renderers/xbf';
import { createHarnessRenderer } from '@cad/ui/renderers/shell-harness';
import type { ViewerHost } from '@cad/ui/host';
import { viewerLinks } from '@cad/ui/links';
import type { LiveViewController } from '@cad/ui/renderers/xbf';
import { createCadPreferences, type ViewerCommands as CadCommands } from '@cad/ui/renderers/workspace';
// The module the built renderers publish their export view through (the viewer's ExportControls
// provides it): the same built file, so this harness's provider is the one they reach.
import { ExportContext } from '../../../dist/export/context.js';
import { ModelLibrary, useModelThumbnail } from '@cad/ui/library';
import { createLiveRegistry } from '@cad/ui/host';
import { fakeWorkspace, homeRead, homeRow } from '../../host/testing/workspace.js';
// A kernel document's look is the page's own, as every host's: its environment image, here one texel, provided once.
provideXbfLookEnvironment(async () => ENGINE_ENVIRONMENT);
// `?file=home`: no file, the host's home (Recents, read from an engine's workspace of the harness's own), as the web
// viewer's is, for a look at the home page.
const showHome = new URLSearchParams(location.search).get('file') === 'home';
const HOME_ROWS = ['bracket.step', 'hinge.step', 'blinky.kicad_pcb', 'layered.dxf', 'arm.urdf', 'pair.glb'].map((name, index) =>
  homeRow(`/models/${name}`, { starred: index === 0, updated: Date.now() / 1000 - index * 3600, size: 4096 * (index + 1) }));
const homeWorkspace = fakeWorkspace({ read: async place => homeRead(place, place === 'recents' ? HOME_ROWS : []) });
const homePresentation = showHome ? { home: <ModelLibrary workspace={homeWorkspace} onOpen={async () => {}} onLayoutChange={() => {}} /> } : undefined;

// The one file both panes open, by its absolute path, as a viewer names files: a fixture server
// lists each of its files under `/models`, so `?file=arm.urdf` (for a test whose fixture is not the
// default mesh) is `/models/arm.urdf`.
// `?reader=page`: the first pane plots a KiCad document with the page's own reader, in its real Worker (served beside
// the harness, as a host's build serves it), over the files the engine's document routes list.
// `?reader=spin`: that reader stood in for by one that never answers, held to a deadline of `&deadline=` milliseconds:
// what the page says of a reader stopped at its deadline.
const reader = new URLSearchParams(location.search).get('reader');
const spinningPlotter = reader === 'spin' ? createKicadPlotter({ deadline: () => Number(new URLSearchParams(location.search).get('deadline')) || 1500,
  createWorker: () => new Worker(URL.createObjectURL(new Blob(['onmessage = () => { for (;;) {} };'], { type: 'text/javascript' }))) }) : null;
const requested = new URLSearchParams(location.search).get('file') || 'part.stl';
// A board's and a schematic's renderer suites hand the view the payload the page's KiCad reader makes, their committed
// fixtures, which the fixture server answers at `<pane>/fixtures/kicad/payload` (`sheet`, `index=0`), in the reader's
// place: the views are what they test, their documents read through the engine's document routes as any is. The reader
// itself (`?reader=`) is the KiCad reader suite's (`board/KicadReader.browser.test.mjs`), and over a real viewer the
// viewer's browser suite's (`tests/browser/viewer-e2e.mjs`).
const fixturePlotter = (origin: string) => ({
  async plot({ sheet, index }: { sheet: string | null; index: boolean }, { signal }: { signal?: AbortSignal } = {}) {
    const query = new URLSearchParams({ ...(sheet ? { sheet } : {}), ...(index === false ? { index: '0' } : {}) });
    const answer = await fetch(`${origin}/fixtures/kicad/payload${query.size ? `?${query}` : ''}`, { signal });
    if (!answer.ok) throw new Error((await answer.json().catch(() => ({})))?.error || `the fixture answered ${answer.status}`);
    return answer.json();
  },
});
const file = requested.startsWith('/') ? requested : `/models/${requested}`;
// `?project=1`: the first pane's file is in a project, between two other documents of its folder, as a host's is,
// so `[` and `]` have somewhere to go (the host records the file asked for in `opened`).
const project = new URLSearchParams(location.search).get('project') === '1' ? { id: 'harness', name: 'harness', root: '/models', onShow() {},
  documents: [{ path: '/models/before.step', name: 'before.step' }, { path: file, name: file.split('/').pop()! }, { path: '/models/after.step', name: 'after.step' }] } : null;
// The host's theme: dark, as the viewer opens, unless `?scheme=light` asks for the light one.
const colorScheme = new URLSearchParams(location.search).get('scheme') === 'light' ? 'light' as const : 'dark' as const;
// The language the panes read in (`?locale=ja`): English unless asked.
const locale = new URLSearchParams(location.search).get('locale') || undefined;
const promptMessages: string[] = [];
const captures: { file: string; size: number; type: string; references: unknown }[] = [];
// What a renderer asked the host to open (a mesh a robot description names, say).
const opened: string[] = [];
// What the first pane's renderer handed Export, in order: what a host's Export menu would offer.
const exportViews: unknown[] = [];
const publishExportView = (view: unknown) => { exportViews.push(view); };
// The tab store, as a host builds it: over memory by default (a test seeds it through
// `window.__cadTabRecord`, so "reopen this file" is a real open against a stored record), or over
// this page's sessionStorage (`?store=session`), so a reload of the page is a reload of the tab
// and a new page is a new tab. Nothing under `renderers/` touches either.
const KEY = 'text-to-cad:tab:harness';
const sessionRecord = (): TabRecordStorage => ({
  read: () => JSON.parse(sessionStorage.getItem(KEY) || 'null'),
  write: record => sessionStorage.setItem(KEY, JSON.stringify(record)),
});
const tabStore = createTabStore(new URLSearchParams(location.search).get('store') === 'session'
  ? sessionRecord() : memoryTabRecord((window as unknown as { __cadTabRecord?: unknown }).__cadTabRecord));
const preferences = tabStore.settings;
// The viewport's Background: the scenarios were written for a picture in the host's theme, so the harness starts it
// as the host's colour scheme (`colorScheme`: Dark on a dark host) unless `?background=light|dark` asks for one.
const askedBackground = new URLSearchParams(location.search).get('background');
const initialBackground = askedBackground === 'light' || askedBackground === 'dark' ? askedBackground : colorScheme;
// The person's Background, as a host keeps it for every view (`ViewerHost.background`): both panes', changed as Settings
// would change it, by a spec (`window.__cadViewportBackground`).
const colors = createCadPreferences({ initial: { viewportBackground: initialBackground } });
const readBackground = () => colors.getSnapshot().viewportBackground!;
const changeBackground = (next: NonNullable<ViewerHost['background']>['value']) => colors.update({ viewportBackground: next });
Object.assign(window, { __cadViewportBackground: changeBackground });
// The person's Navigation and Show grid, as a host keeps them (Settings' Model view): `?navigation=cube` opens on the
// view cube, and a spec changes either as Settings would (`window.__cadNavigation('cube')`, `window.__cadShowGrid(true)`).
// Show grid is the host's only where the page asks for it (`?grid=on` or `?grid=off`); else each file keeps its own.
function personSetting<T>(initial: T) {
  let value = initial;
  const listeners = new Set<() => void>();
  return { get: () => value, subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    set(next: T) { value = next; for (const listener of listeners) listener(); } };
}
const navigationSetting = personSetting<'axes' | 'cube'>(new URLSearchParams(location.search).get('navigation') === 'cube' ? 'cube' : 'axes');
const askedGrid = new URLSearchParams(location.search).get('grid');
const gridSetting = personSetting(askedGrid !== 'off');
Object.assign(window, { __cadNavigation: navigationSetting.set, __cadShowGrid: gridSetting.set });
// The second pane is another viewer, and so another tab: a tab keeps the view of the one file it
// shows (`TAB_FILE_LIMIT`), so two viewers sharing one record would drop each other's.
const otherTabStore = createTabStore(memoryTabRecord());
// The keyboard the browser under test types on, as a web host reports it: the drawing
// editor's history keys must be the ones its SDK listens for on this machine.
const keyboardPlatform = /Mac|iPhone|iPad/.test(navigator.platform) ? 'darwin' : /Win/.test(navigator.platform) ? 'win32' : 'linux';
function workspace(id: string, store: TabStore) {
  let snapshot: CadCommands = {};
  const listeners = new Set<() => void>();
  const commands = {
    getSnapshot: () => snapshot,
    acknowledge(kind: keyof CadCommands, key: string | number) {
      if (snapshot[kind]?.key !== key) return;
      snapshot = { ...snapshot, [kind]: null };
      for (const listener of listeners) listener();
    },
    subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; }
  };
  const request = (next: CadCommands) => { snapshot = next; for (const listener of listeners) listener(); };
  const capture = () => request({ captureRequest: { key: Date.now() } });
  const selectReference = (selector: string) => request({ selectReference: { selector, key: Date.now() } });
  // A kernel document and a drawing are read from what the fixture server makes of them (`harness/documents.mjs`), as
  // the viewer's are from what it makes (`/api/derived`).
  const client = createCadClient({ origin: `${location.origin}/${id}`, derived: createEngineDerived({ origin: `${location.origin}/${id}` }),
    // The pane's documents are followed by the fixture server's event socket, as the web's are by the engine's.
    events: createEventSocket({ origin: `${location.origin}/${id}` }) });
  // The first pane's KiCad documents plotted by the page's own reader where `reader=` asks (null: the page's shared
  // one; or one that spins), else by the fixture's payload.
  const kicadPlotter = id === 'one' && reader ? spinningPlotter : fixturePlotter(`${location.origin}/${id}`);
  // The pane's files: the one it shows.
  const source: FileSource = {
    id,
    // A spec may hold the file's stat back (`window.__cadHoldStat`, a promise): the page's own phase, before any view is up.
    stat: async (path) => {
      await (window as unknown as { __cadHoldStat?: Promise<void> }).__cadHoldStat;
      return { path, name: path.split('/').pop() || path, kind: 'file', size: 400, extension: path.split('.').pop() || '' };
    },
  };
  const destination = { kind: (window as unknown as { __cadPromptDestination?: 'clipboard' }).__cadPromptDestination || 'composer' as const, available: true };
  // `?home=1`: a host with a home and the file's ⋯ (Copy path), as the web viewer is, so the navbar's left end is whole.
  // `&links=1`: with its links too, as the web viewer has them (the navbar's Donate and Discord, Settings' About).
  const homed = new URLSearchParams(location.search).get('home') === '1';
  const linked = homed && new URLSearchParams(location.search).get('links') === '1';
  const host: ViewerHost = { files: source, navigation: { openFile(path) { opened.push(path); }, ...(homed ? { home() {} } : null) },
    ...(homed ? { fileActions: { platform: keyboardPlatform, perform: { 'copy-path': async () => {} } } } : null),
    ...(linked ? { links: viewerLinks({ version: '0.7.4' }) } : null), environment: { colorScheme, platform: keyboardPlatform, locale },
    clipboard: { writeText: async text => { promptMessages.push(await text); }, writeImage: async () => {} },
    promptContext: { getSnapshot: () => destination, subscribe: () => () => {}, deliver: async context => {
      const attachment = context.parts.find(part => part.kind === 'attachment');
      if (attachment?.kind === 'attachment') { const blob = await attachment.content; captures.push({ file, size: blob.size, type: blob.type, references: context.parts.filter(part => part.kind === 'reference').map(part => part.reference) }); }
      return { status: 'added', partIds: context.parts.map(part => part.id) };
    } }
  };
  const registry = createLiveRegistry<LiveViewController>();
  const live = registry.binding;
  // One live binding per pane: whichever renderer the file selects binds the mounted view.
  const services = { client, preferences: store.settings, commands, live, kicadPlotter };
  // `harness` is test scaffolding for the shell's own tools; it ships nowhere.
  const renderers = [createBoardRenderer(services), createSchematicRenderer(services), createDxfRenderer(services), createMeshRenderer(services),
    createFieldRenderer(services), createRobotRenderer(services), createXbfRenderer(services), createHarnessRenderer(services)];
  return { client, source, host, renderers, commands, capture, selectReference, registry, get controller() { return registry.current(); } };
}
const a = workspace('one', tabStore), b = workspace('two', otherTabStore);
// `?pictures=1`: the pane keeps a picture of its file as the library does (`useModelThumbnail`), each handed to a
// list the spec reads (`cadHarness.pictures`).
const keepPictures = new URLSearchParams(location.search).get('pictures') === '1';
const pictures: Blob[] = [];
function Pictures() {
  useModelThumbnail(a.registry, keepPictures ? file : null, 'harness', async png => { pictures.push(png); });
  return null;
}
// The person's settings as `ViewerHost` takes them (the Background, the Navigation, Show grid where the page asks for
// it), read live, so a change re-renders the panes.
function usePersonHost(host: ViewerHost): ViewerHost {
  const background = useSyncExternalStore(colors.subscribe, readBackground, readBackground);
  const navigation = useSyncExternalStore(navigationSetting.subscribe, navigationSetting.get);
  const grid = useSyncExternalStore(gridSetting.subscribe, gridSetting.get);
  return useMemo(() => ({ ...host, background: { value: background, onChange: changeBackground },
    navigationGizmo: { value: navigation, onChange: navigationSetting.set },
    ...(askedGrid ? { showGrid: { value: grid, onChange: gridSetting.set } } : {}) }), [host, background, navigation, grid]);
}
function App() {
  // Two panes, two viewers, two tabs: each viewer keeps its own record, settings and file view.
  const { state, onStateChange } = useTabViewerState(tabStore);
  const { state: otherState, onStateChange: onOtherStateChange } = useTabViewerState(otherTabStore);
  const hostA = usePersonHost(a.host), hostB = usePersonHost(b.host);
  const [second, setSecond] = useState(false);
  const [mounted, setMounted] = useState(true);
  Object.assign(window, { cadHarness: { a, b, state, otherState, preferences, tabStore, record: tabStore.getSnapshot(), captures, pictures, promptMessages, opened, exportViews, capture: a.capture, selectReference: a.selectReference, second: setSecond, mounted: setMounted } });
  return <div className="dark" style={{ display: 'flex', width: '1200px', height: '720px' }}>
    <Pictures />
    <section data-testid="one" style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
      {mounted && <ExportContext.Provider value={publishExportView}><FileViewer file={showHome ? null : file} host={hostA} renderers={a.renderers} state={state} onStateChange={onStateChange} presentation={homePresentation} project={project} /></ExportContext.Provider>}
    </section>
    {second && <section data-testid="two" style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
      <FileViewer file={file} host={hostB} renderers={b.renderers} state={otherState} onStateChange={onOtherStateChange} />
    </section>}
  </div>;
}
createRoot(document.getElementById('root')!).render(<App />);
