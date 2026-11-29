import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { build } from 'esbuild';
import { JSDOM, VirtualConsole } from 'jsdom';
import { createRequire } from 'node:module';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const temporary = await mkdtemp(join(tmpdir(), 'text-to-cad-web-app-'));
const output = join(temporary, 'app.mjs');
await build({
  stdin: { contents: `export {default as App} from './App.tsx'; export {default as BundleApp} from './BundleApp.tsx'; export {sharePromptSubject} from './host/share.js'; export {EngineStopped} from './EngineStopped.tsx'; export {createWebCadClient} from './host/cadClient.js'; export {act,createElement} from 'react'; export {createRoot} from 'react-dom/client'; export {snapshot} from '@cad/ui/cad-viewer'; export {autoReloadOptions} from './host/useViewerAutoReload.js'; export {createTabStore} from '@cad/ui/tab-store'; export {sessionTabRecord, TAB_RECORD_KEY} from './persistence/tabRecord.ts';`, resolveDir: fileURLToPath(new URL('.', import.meta.url)) },
  bundle: true, platform: 'node', format: 'esm', jsx: 'automatic', outfile: output, loader: { '.css': 'empty', '.svg': 'dataurl' },
  banner: { js: `import {createRequire} from 'node:module'; const require=createRequire(import.meta.url);` },
  plugins: [{ name: 'host-boundaries', setup(plugin) {
    plugin.onResolve({ filter: /^react(?:\/|$)|^react-dom(?:\/|$)/ }, args => ({
      path: args.kind.startsWith('require') ? require.resolve(args.path) : pathToFileURL(require.resolve(args.path)).href,
      external: true,
    }));
    // The shared viewer, reduced to what this host hands it: what it draws is its own suite's.
    plugin.onResolve({ filter: /^@cad\/ui\/cad-viewer$|useViewerAutoReload\.js$|host\/viewerLinks\.js$/ }, args => ({ path: args.path, namespace: 'host-test' }));
    // The tab store the host really uses; nothing else of the shared UI renders here.
    plugin.onResolve({ filter: /^@cad\/ui\/tab-store$/ }, () => ({ path: fileURLToPath(new URL('../../../packages/ui/src/tab-store/index.ts', import.meta.url)) }));
    plugin.onLoad({ filter: /.*/, namespace: 'host-test' }, args => {
      if (args.path.endsWith('/cad-viewer')) return { contents: `let current; export function CadViewer(props){current=props; return null;} export const snapshot=()=>current; export const createCadFileSource=client=>({id:'local',client}); export const normalizePath=path=>String(path||'').trim().replace(/\\\\/g,'/').replace(/(.)\\/+$/,'$1');`, loader: 'js' };
      if (args.path.endsWith('useViewerAutoReload.js')) return { contents: 'let reloadOptions;export const autoReloadOptions=()=>reloadOptions;export const useViewerAutoReload=(_server,options)=>{reloadOptions=options;return false;};', loader: 'js' };
      return { contents: `const links={version:'0.7.4',release:'r',github:'g',discord:'d',issues:'i'}; export const useViewerLinks=()=>links;`, loader: 'js' };
    });
  } }],
});
const { App, BundleApp, sharePromptSubject, EngineStopped, createWebCadClient, act, createElement, createRoot, snapshot, autoReloadOptions, createTabStore, sessionTabRecord,
  TAB_RECORD_KEY } = await import(pathToFileURL(output).href);
after(() => rm(temporary, { recursive: true, force: true }));

/** Awaits `check()`, the page's timers running meanwhile; fails after five seconds. */
async function until(check) {
  const by = Date.now() + 5000;
  while (!check()) {
    if (Date.now() > by) throw new Error(`not met in time: ${check}`);
    await act(() => new Promise(resolve => setTimeout(resolve, 20)));
  }
}

// Each file's document id, as the server derives it from the file's canonical path.
const IDS = { '/m/one.step': '6f1c2a4e-1b2c-5d3e-8f4a-000000000001', '/m/folder/two.step': '6f1c2a4e-1b2c-5d3e-8f4a-000000000002',
  '/m/picked.step': '6f1c2a4e-1b2c-5d3e-8f4a-000000000003' };
const ONE = IDS['/m/one.step'], TWO = IDS['/m/folder/two.step'], PICKED = IDS['/m/picked.step'];
/** Whether `url` (with its `init`) is the catalog's read of one document: by its path, or its id. */
const isCatalog = (url, init = {}) => (init.method ?? 'GET') === 'GET' && (url.startsWith('/api/v1/documents?path=') || /^\/api\/v1\/documents\/[0-9a-f-]{36}$/.test(url));
/** The catalog's answer for one document, asked by its path (envelopes) or its id (its envelope). */
function catalogOf(url) {
  const parsed = new URL(url, 'http://cad.local');
  const file = parsed.searchParams.get('path') || Object.keys(IDS).find(path => IDS[path] === parsed.pathname.split('/').pop());
  const envelope = file && IDS[file] ? { id: IDS[file], kind: 'step', entry: { id: IDS[file], file }, revision: '' } : null;
  return parsed.searchParams.has('path') ? { documents: envelope ? [envelope] : [] } : envelope;
}

test('the web host keeps the URL, the history, the title and the appearance, and hands the rest to the shared viewer', async () => {
  // A link names the document by its id, in the URL's path.
  const dom = new JSDOM('<div id="root"></div>', { url: `http://cad.local/${ONE}` });
  const { window } = dom;
  let systemDark = false;
  const appearanceListeners = new Set();
  const matchMedia = () => ({ get matches() { return systemDark; }, addEventListener(_name, listener) { appearanceListeners.add(listener); }, removeEventListener(_name, listener) { appearanceListeners.delete(listener); } });
  for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, localStorage: window.localStorage, sessionStorage: window.sessionStorage, matchMedia, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  window.matchMedia = matchMedia;
  const serverCalls = [];
  // The library every CAD view shares, written over this Viewer's routes.
  const libraryCalls = [];
  const guards = [];  // the header no page from another site can send, on each analytics answer
  const fetchBefore = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    libraryCalls.push([url, init.body ? JSON.parse(init.body) : null]);
    if (url === '/api/v1/settings' && init.body) guards.push(init.headers?.['x-cad-viewer']);
    const telemetry = init.body ? { share: false, reason: 'choice', policy: 'p' } : { share: false, reason: 'untold', policy: 'p' };
    const reply = isCatalog(url, init) ? catalogOf(url)
      : url === '/api/v1/documents' ? { documents: [] }
      : url === '/api/v1/local/pick' ? (JSON.parse(init.body).any ? { path: '/m/one.step', folder: false } : { path: '/m/picked.step' })
      : url === '/api/v1/local/link' ? { link: '1767225600.abc', expires: 1767225600 }
      : url !== '/api/v1/settings' ? { ok: true }
      : { language: { locale: null }, telemetry, whats_new: { seen: init.body ? ['0.11'] : [], release: '0.11' } };
    return new Response(JSON.stringify(reply), { headers: { 'content-type': 'application/json' } });
  };
  // The page's own client over this Viewer's routes, its server's description answered here.
  const client = { ...createWebCadClient({ document: window.document }), serverInfo: async options => { serverCalls.push(options); return { identityToken: 'restarted', start: '/m/launch' }; } };
  const root = createRoot(window.document.getElementById('root'));
  const tabStore = createTabStore(sessionTabRecord(window.sessionStorage));
  const viewer = () => snapshot();
  try {
    const historyAtStart = window.history.length;
    await act(() => root.render(createElement(App, { client, server: { start: '/m', pick: true, pickAny: true, platform: 'darwin' }, tabStore })));
    // The document the URL names, as it names it; the host's file menu and links; the tab's store
    // for everything the viewer keeps.
    assert.equal(viewer().file, ONE);
    assert.equal(new URL(window.location.href).pathname, `/${ONE}`);
    assert.equal(window.history.length, historyAtStart);
    assert.equal(viewer().host.files.id, 'local');
    assert.equal(viewer().tabStore, tabStore);
    assert.deepEqual(Object.keys(viewer().host.fileActions.perform).sort(), ['copy-link', 'copy-path', 'reveal']);
    // Copy link: this page's origin, the document's id and a fresh link -- the page's own address.
    const copied = [];
    Object.defineProperty(window.navigator, 'clipboard', { configurable: true, value: { writeText: async text => { copied.push(text); } } });
    await viewer().host.fileActions.perform['copy-link']({ path: ONE, kind: 'file' });
    assert.deepEqual(copied, [`http://cad.local/${ONE}?token=1767225600.abc`]);
    assert.equal(viewer().host.fileActions.platform, 'darwin', 'Reveal is labeled for the machine the server runs on');
    await viewer().host.fileActions.perform.reveal({ path: '/m/one.step', kind: 'file' });
    assert.deepEqual(libraryCalls.filter(([url]) => url === '/api/v1/local/reveal'), [['/api/v1/local/reveal', { path: '/m/one.step' }]]);
    // A computer with no file manager to open (a Linux without xdg-open: the server's `reveal`) is offered none.
    const linux = { start: '/m', pick: true, pickAny: false, platform: 'linux', reveal: false };
    await act(() => root.render(createElement(App, { client, server: linux, tabStore })));
    assert.deepEqual(Object.keys(viewer().host.fileActions.perform).sort(), ['copy-link', 'copy-path']);
    await act(() => root.render(createElement(App, { client, server: { start: '/m', pick: true, pickAny: true, platform: 'darwin' }, tabStore })));
    assert.equal(viewer().host.links.version, '0.7.4');
    // Navigation is the shared viewer's: the host only shows what it is asked to. What it adds is what only a page
    // knows: each target's own address, and Open in new tab.
    assert.deepEqual(Object.keys(viewer().host.navigation).sort(), ['hrefOf', 'openBeside']);
    assert.equal(viewer().host.navigation.openBeside.kind, 'tab');
    // The page asks its server who it is, fresh, to tell another process on its port.
    assert.deepEqual(await autoReloadOptions().fetchServerInfo(), { ok: true, identityToken: 'restarted' });
    assert.deepEqual(serverCalls[0], { fresh: true });

    // The appearance is the tab's, resolved against the OS; its control is the app menu's Theme row,
    // over every file and on the home: the host has no light/dark button of its own.
    assert.equal(viewer().colorScheme.preference, 'system');
    assert.equal(viewer().host.environment.colorScheme, 'light');
    await act(() => { systemDark = true; for (const listener of appearanceListeners) listener(); });
    assert.equal(viewer().host.environment.colorScheme, 'dark');
    assert.equal(window.document.documentElement.classList.contains('dark'), true);
    await act(() => viewer().colorScheme.onPreferenceChange('light'));
    assert.equal(viewer().colorScheme.preference, 'light');
    assert.equal(viewer().host.environment.colorScheme, 'light');
    assert.equal(window.document.documentElement.classList.contains('dark'), false);
    // In the tab's record, under no key of its own and in no cookie.
    assert.equal(JSON.parse(window.sessionStorage.getItem(TAB_RECORD_KEY)).settings.appearance, 'light');
    assert.equal(window.localStorage.length, 0);
    assert.equal(window.document.cookie, '');

    // Once the catalog has the file, the page is named after it and it joins the library.
    await act(() => viewer().onShown('/m/one.step', ONE));
    assert.equal(window.document.title, 'one.step');
    assert.deepEqual(libraryCalls.filter(([url]) => url === '/api/v1/documents'), [['/api/v1/documents', { action: 'open', path: '/m/one.step' }]]);
    // CAD's telemetry, as the CAD app's: the person's settings, read once for the consent, the language,
    // What's new together, its answer in the app menu. (The model shown is counted, by
    // its format and only with consent, as it joins the library.)
    assert.deepEqual(libraryCalls.filter(([url]) => url.startsWith('/api/v1/settings')), [['/api/v1/settings', null]]);
    // A Quick Edit copied is counted by this Viewer's server, as a touch is: told nothing of the edit.
    viewer().host.usage.used('quickEdit');
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(libraryCalls.filter(([url]) => url === '/api/v1/local/activity'), [['/api/v1/local/activity', { quickEdit: true }]]);
    libraryCalls.splice(libraryCalls.findIndex(([url]) => url === '/api/v1/local/activity'), 1);
    // So are the controls a person used, as the shared viewer counted them: names and seconds, nothing else.
    viewer().host.usage.controls([{ control: 'display_xray', count: 1, seconds: 0 }]);
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(libraryCalls.filter(([url]) => url === '/api/v1/local/activity'),
      [['/api/v1/local/activity', { controls: [{ control: 'display_xray', count: 1, seconds: 0 }] }]]);
    libraryCalls.splice(libraryCalls.findIndex(([url]) => url === '/api/v1/local/activity'), 1);
    // The app menu: Telemetry, the person's setting on the server.
    assert.deepEqual(viewer().appSettings.map(setting => [setting.label, setting.checked]),
      [['Telemetry', false]]);
    // Nothing asks (a cad command says it once): the viewer has no notice, and the app menu's toggle
    // is the person's answer.
    assert.equal(viewer().notice, undefined);
    await act(() => viewer().appSettings[0].onCheckedChange(false));
    assert.deepEqual(libraryCalls.filter(([url]) => url === '/api/v1/settings').at(-1), ['/api/v1/settings', { telemetry: { share: false } }]);
    // A release with notes: What's new, for the viewer to say over the page, and its
    // dismissal kept seen in the person's settings.
    assert.equal(viewer().whatsNew.entry, '0.11');
    await act(() => viewer().whatsNew.onDismiss());
    assert.equal(viewer().whatsNew.entry, null);
    assert.deepEqual(libraryCalls.filter(([url]) => url === '/api/v1/settings').at(-1), ['/api/v1/settings', { whats_new: { seen: ['0.11'] } }]);
    // A server that says nothing of cad's update (cad cannot update itself here): no update button, and nothing is
    // read for one.
    assert.equal(viewer().update, null);
    assert.equal(viewer().alert, null);
    assert.deepEqual(libraryCalls.filter(([url]) => url === '/api/v1/server' || url.startsWith('/api/v1/local/update')), []);
    assert.deepEqual(guards, ['1', '1']);

    // Showing another file is a navigation, by the file's id: pushed, and undone by Back.
    const historyLength = window.history.length;
    await act(async () => { viewer().onShow('/m/folder\\two.step'); await new Promise(resolve => setTimeout(resolve, 10)); });
    assert.equal(viewer().file, TWO);
    assert.equal(new URL(window.location.href).pathname, `/${TWO}`);
    assert.equal(window.history.length, historyLength + 1);
    await act(async () => { viewer().onShow('/m/folder/two.step'); await new Promise(resolve => setTimeout(resolve, 10)); });
    assert.equal(window.history.length, historyLength + 1, 'the file on screen is no navigation at all');
    await act(() => { window.history.replaceState({}, '', `/${ONE}`); window.dispatchEvent(new window.PopStateEvent('popstate')); });
    assert.equal(viewer().file, ONE);
    // A URL that names no document shows the home: the library every CAD view shares, Open, and
    // the folder of the most recent launch, read again from the server.
    await act(async () => { window.history.replaceState({}, '', '/'); window.dispatchEvent(new window.PopStateEvent('popstate')); await new Promise(resolve => setTimeout(resolve, 10)); });
    assert.equal(viewer().file, '');
    await act(() => viewer().onShown(null));
    assert.equal(window.document.title, 'text-to-cad');
    assert.deepEqual(await viewer().library.list(), []);
    assert.equal(libraryCalls.at(-1)[0], '/api/v1/documents');
    // A picture, by its document's id, versioned by its name.
    assert.equal(await viewer().library.thumbnail({ id: ONE, thumbnail: 'abc.png' }), `/api/v1/documents/${ONE}/thumbnail?v=abc.png`);
    // A model opened from the home, and one picked with Open, are shown here, each a new step.
    await act(() => viewer().library.open({ path: '/m/folder/two.step' }));
    assert.equal(viewer().file, TWO);
    await act(() => viewer().library.pick());
    assert.ok(libraryCalls.some(([url]) => url === '/api/v1/local/pick'));
    assert.equal(viewer().file, PICKED);
    assert.equal(new URL(window.location.href).pathname, `/${PICKED}`);
    // Where one chooser takes a file or a folder (the server's `pickAny`: a Mac's), Import's one chooser: a file chosen is
    // shown here, as one picked with File is.
    let chosen;
    await act(async () => { chosen = await viewer().library.importAny(); });
    assert.deepEqual(chosen, { file: '/m/one.step' });
    assert.deepEqual(libraryCalls.filter(([url]) => url === '/api/v1/local/pick').map(([, body]) => body), [{}, { any: true }]);
    assert.equal(viewer().file, ONE);
    // The way home (the navbar's logo) leads to the bare URL: the home is a step of the browser's history, as a file is,
    // so the browser's Back and Forward walk between them (the page hands no history of its own).
    const beforeHome = window.history.length;
    await act(async () => { viewer().onShow(''); await new Promise(resolve => setTimeout(resolve, 10)); });
    assert.equal(new URL(window.location.href).pathname, '/');
    assert.equal(new URL(window.location.href).search, '');
    assert.equal(window.history.length, beforeHome + 1);
    assert.equal(viewer().history, undefined);
    assert.deepEqual(viewer().place, { view: 'recents' });
  } finally {
    globalThis.fetch = fetchBefore;
    await act(() => root.unmount());
    assert.equal(appearanceListeners.size, 0);
    dom.window.close();
  }
});

test('each place of the home has its own address: a step in the history, kept by a reload, named in the title, and linked for a new tab', async () => {
  // A link to a project's page, carrying the page's link as every address of the page does.
  const dom = new JSDOM('<div id="root"></div>', { url: 'http://cad.local/?project=p1&token=1800000000.mac' });
  const { window } = dom;
  const matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, localStorage: window.localStorage, sessionStorage: window.sessionStorage, matchMedia, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  window.matchMedia = matchMedia;
  const fetchBefore = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => new Response(JSON.stringify(isCatalog(url, init) ? catalogOf(url)
    : url === '/api/v1/settings' ? { language: { locale: null } } : { documents: [] }), { headers: { 'content-type': 'application/json' } });
  const opened = [];
  window.open = (address, name, features) => { opened.push([address, name, features]); return null; };
  const client = { ...createWebCadClient({ document: window.document }), serverInfo: async () => ({ start: '/m' }) };
  const root = createRoot(window.document.getElementById('root'));
  const address = () => `${window.location.pathname}${window.location.search}`;
  const tick = () => new Promise(resolve => setTimeout(resolve, 10));
  try {
    await act(() => root.render(createElement(App, { client, server: { start: '/m' }, tabStore: createTabStore(sessionTabRecord(window.sessionStorage)) })));
    // The address names the place, as a reload of it does: nothing is rewritten, and nothing is pushed.
    assert.deepEqual([snapshot().file, snapshot().place, address()], ['', { view: 'project', project: 'p1' }, '/?project=p1&token=1800000000.mac']);
    // The page's title names the place, as the home says it; before it has, the page's own name.
    assert.equal(window.document.title, 'text-to-cad');
    await act(() => snapshot().onHomeShown({ view: 'project', project: 'p1' }, 'gearbox'));
    assert.equal(window.document.title, 'gearbox · text-to-cad');
    // Another place is a new step, at its own address beside what the page's carries.
    const length = window.history.length;
    await act(async () => { snapshot().onShow('', { view: 'pinned' }); await tick(); });
    assert.deepEqual([snapshot().place, address(), window.history.length], [{ view: 'pinned' }, '/?view=pinned&token=1800000000.mac', length + 1]);
    await act(async () => { snapshot().onShow('', { view: 'pinned' }); await tick(); });
    assert.equal(window.history.length, length + 1, 'the place on screen is no navigation at all');
    await act(async () => { snapshot().onShow('', { view: 'project', project: 'p1', path: 'v3' }); await tick(); });
    assert.equal(address(), '/?project=p1&path=v3&token=1800000000.mac');
    // The home with no place named is Recents, at the bare address.
    await act(async () => { snapshot().onShow(''); await tick(); });
    assert.deepEqual([snapshot().place, address(), window.history.length], [{ view: 'recents' }, '/?token=1800000000.mac', length + 3]);
    // A document's page names no place; Back from it is the place the person left.
    await act(async () => { snapshot().onShow('', { view: 'project', project: 'p 2' }); await tick(); });
    await act(async () => { snapshot().onShow('/m/one.step'); await tick(); });
    assert.deepEqual([snapshot().file, address()], [ONE, `/${ONE}?token=1800000000.mac`]);
    await act(async () => { window.history.replaceState({}, '', '/?project=p+2&token=1800000000.mac'); window.dispatchEvent(new window.PopStateEvent('popstate')); await tick(); });
    assert.deepEqual([snapshot().file, snapshot().place], ['', { view: 'project', project: 'p 2' }]);
    await act(async () => { window.history.replaceState({}, '', '/?view=pinned&token=1800000000.mac'); window.dispatchEvent(new window.PopStateEvent('popstate')); await tick(); });
    assert.deepEqual(snapshot().place, { view: 'pinned' });

    // Every target's address is this origin's: a document's page by its id, a place's on the home. A file named by
    // its path has no address: its page is by its id.
    const { hrefOf, openBeside } = snapshot().host.navigation;
    assert.equal(hrefOf({ document: TWO }), `/${TWO}?token=1800000000.mac`);
    assert.equal(hrefOf({ document: '/m/folder/two.step' }), null);
    assert.deepEqual(['recents', 'pinned'].map(view => hrefOf({ home: { view } })),
      ['/?token=1800000000.mac', '/?view=pinned&token=1800000000.mac']);
    assert.equal(hrefOf({ home: { view: 'project', project: 'p1' } }), '/?project=p1&token=1800000000.mac');
    // Open in new tab: that address, in a tab of this browser cut off from this page.
    await openBeside.open({ home: { view: 'project', project: 'p1' } });
    await openBeside.open({ document: TWO });
    // A file by its path is asked for its id first, as a show of it is: its tab is asked for at once, inside the
    // press, and where the browser gives none back (here), opened once the id is known.
    await openBeside.open({ document: '/m/picked.step' });
    assert.deepEqual(opened, [['http://cad.local/?project=p1&token=1800000000.mac', '_blank', 'noopener'], [`http://cad.local/${TWO}?token=1800000000.mac`, '_blank', 'noopener'],
      ['', '_blank', undefined], [`http://cad.local/${PICKED}?token=1800000000.mac`, '_blank', 'noopener']]);
    // This page stays where it was.
    assert.deepEqual([snapshot().file, snapshot().place], ['', { view: 'pinned' }]);
  } finally {
    globalThis.fetch = fetchBefore;
    await act(() => root.unmount());
    client.dispose?.();
    dom.window.close();
  }
});

test('a document\'s page has its name from its first frame where the boot learned it, and never its id', async () => {
  const MODEL = '906f6bff-80e7-5331-b842-dd377b720a7b';
  const dom = new JSDOM('<div id="root"></div>', { url: `http://cad.local/${MODEL}` });
  const { window } = dom;
  const matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, localStorage: window.localStorage, sessionStorage: window.sessionStorage, matchMedia, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  window.matchMedia = matchMedia;
  const fetchBefore = globalThis.fetch;
  // The model's envelope, answered when the test says.
  let answer = () => {};
  const envelope = { id: MODEL, kind: 'xbf', entry: { id: MODEL, file: MODEL, sourcePath: null, name: 'qdd_actuator' }, revision: '' };
  globalThis.fetch = async (url, init = {}) => {
    if (url === `/api/v1/documents/${MODEL}`) await new Promise(resolve => { answer = resolve; });
    const reply = url === `/api/v1/documents/${MODEL}` ? envelope : url === '/api/v1/settings' ? { language: { locale: null } } : { documents: [] };
    return new Response(JSON.stringify(reply), { headers: { 'content-type': 'application/json' } });
  };
  const page = async (boot) => {
    const client = { ...createWebCadClient({ document: window.document }), serverInfo: async () => ({ start: '/m' }) };
    // The boot's ask (`main.tsx`): the document the URL names, beside the server's description.
    const asked = client.resolveEntry(MODEL).catch(() => {});
    await boot(asked);
    const root = createRoot(window.document.getElementById('root'));
    await act(() => root.render(createElement(App, { client, server: { start: '/m' }, tabStore: createTabStore(sessionTabRecord(window.sessionStorage)) })));
    return { client, root, asked };
  };
  const named = () => [snapshot().name, window.document.title];
  try {
    // Answered before the description: the first render has the name.
    const known = await page(async asked => { answer(); await asked; });
    assert.equal(snapshot().file, MODEL);
    assert.deepEqual(named(), ['qdd_actuator', 'qdd_actuator']);
    await act(() => known.root.unmount());
    known.client.dispose();
    // Not answered yet: no name, never the id, and the page's own title, until the catalog answers.
    window.document.title = 'text-to-cad';
    const later = await page(async () => {});
    assert.deepEqual(named(), ['', 'text-to-cad']);
    await act(async () => { answer(); await later.asked; });
    assert.deepEqual(named(), ['qdd_actuator', 'qdd_actuator']);
    await act(() => later.root.unmount());
    later.client.dispose();
  } finally {
    globalThis.fetch = fetchBefore;
    dom.window.close();
  }
});

test('a page whose engine is gone says so in its language, over the page, until the engine answers', async () => {
  const dom = new JSDOM('<div id="root"></div>', { url: `http://cad.local/${ONE}` });
  const { window } = dom;
  const matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, localStorage: window.localStorage, sessionStorage: window.sessionStorage, matchMedia, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  window.matchMedia = matchMedia;
  const fetchBefore = globalThis.fetch;
  // The catalog's answer: nothing listening (a stopped engine), an engine that does not know this
  // page's token (one started since), or the engine back.
  let catalog = 'back';
  globalThis.fetch = async (url, init = {}) => {
    if (isCatalog(url, init) && catalog === 'stopped') throw new TypeError('Failed to fetch');
    if (isCatalog(url, init) && catalog === 'restarted') {
      return new Response(JSON.stringify({ error: 'engine token required' }), { status: 403, headers: { 'content-type': 'application/json' } });
    }
    const reply = isCatalog(url, init) ? catalogOf(url) : url === '/api/v1/documents' ? { documents: [] }
      : url === '/api/v1/settings' ? { language: { locale: 'ja' }, telemetry: { share: false, reason: 'untold', policy: 'p' } } : { ok: true };
    return new Response(JSON.stringify(reply), { headers: { 'content-type': 'application/json' } });
  };
  const client = { ...createWebCadClient({ document: window.document }), serverInfo: async () => ({ start: '/m' }) };
  const root = createRoot(window.document.getElementById('root'));
  const alert = () => window.document.querySelector('[role="alert"]');
  try {
    await act(() => root.render(createElement(App, { client, server: { start: '/m' }, tabStore: createTabStore(sessionTabRecord(window.sessionStorage)), language: 'ja' })));
    await act(() => client.refresh({ file: ONE }));
    assert.equal(alert() === null, true, 'nothing is said while the engine answers');
    catalog = 'stopped';
    await act(() => client.refresh({ file: ONE }).catch(() => {}));
    assert.match(alert()?.textContent ?? '', /CAD が動いていません。/);
    assert.match(alert()?.textContent ?? '', /次にエージェントが CAD を使うか、CAD アプリを開くと再び起動します。/);
    // The one notice: the page under it, a view's own card among it, is out of reach and unheard.
    assert.equal(window.document.querySelectorAll('[role="alert"]').length, 1);
    const under = alert()?.nextElementSibling;
    assert.deepEqual([under?.hasAttribute('inert'), under?.getAttribute('aria-hidden')], [true, 'true']);
    // Out of sight too: a stacking context of its own under the notice, so no layer of the view (its tool strip, at
    // the notice's own z-50 and later in the page) is drawn over it.
    assert.equal(under?.classList.contains('isolate'), true);
    assert.doesNotMatch(alert()?.textContent ?? '', /Failed to fetch|\{/, 'never the failure itself');
    assert.equal(snapshot() !== undefined, true, 'the page stays under it');
    catalog = 'restarted';
    await act(() => client.refresh({ file: ONE }).catch(() => {}));
    // An engine that refuses the token runs: the page's link was replaced (`cad server --rotate-token`).
    assert.match(alert()?.textContent ?? '', /このリンクは使えなくなりました。/);
    assert.match(alert()?.textContent ?? '', /エージェントにもう一度モデルを開いてもらい、新しいリンクを使ってください。/);
    assert.doesNotMatch(alert()?.textContent ?? '', /engine token required|エンジンが動いていません/);
    catalog = 'back';
    await act(() => client.refresh({ file: ONE }));
    assert.equal(alert() === null, true, 'gone with the first read that answers');
    assert.equal(window.document.querySelector('[inert]'), null, 'the page in reach again');
  } finally {
    globalThis.fetch = fetchBefore;
    await act(() => root.unmount());
    client.dispose();
    dom.window.close();
  }
});

test('the update button: from the server\'s description, a click begins the update, the server going for it is no notice, and the page reloads into the next', async () => {
  // The page's reload, as jsdom says it: it navigates nowhere, and says so.
  const reloads = [];
  const virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', error => { if (/navigation/i.test(String(error?.message))) reloads.push(1); });
  const dom = new JSDOM('<div id="root"></div>', { url: `http://cad.local/${ONE}`, virtualConsole });
  const { window } = dom;
  const matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, localStorage: window.localStorage, sessionStorage: window.sessionStorage, matchMedia, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  window.matchMedia = matchMedia;
  const fetchBefore = globalThis.fetch;
  const posted = [];
  let catalog = 'up';
  globalThis.fetch = async (url, init = {}) => {
    if (url === '/api/v1/local/update') {
      posted.push([JSON.parse(init.body), init.headers?.['x-cad-viewer']]);
      return new Response(JSON.stringify({ release: '0.9.0', instance: 'first', cadUpdate: { version: '0.9.0', latest: '0.9.1', state: 'working' } }),
        { status: 202, headers: { 'content-type': 'application/json' } });
    }
    if (isCatalog(url, init) && catalog === 'stopped') throw new TypeError('Failed to fetch');
    const reply = isCatalog(url, init) ? catalogOf(url) : url === '/api/v1/documents' ? { documents: [] }
      : url === '/api/v1/settings' ? { language: { locale: null }, telemetry: { share: false, reason: 'untold', policy: 'p' } } : { ok: true };
    return new Response(JSON.stringify(reply), { headers: { 'content-type': 'application/json' } });
  };
  // The server's description, read afresh while the page follows the update: gone while it installs, then another
  // start of the server, on the new release.
  const answers = [{ release: '0.9.0', instance: 'first', cadUpdate: { version: '0.9.0', latest: '0.9.1', state: 'working', at: 5, asked: true } },
    null, { release: '0.9.1', instance: 'second', cadUpdate: { version: '0.9.1', latest: null, state: 'idle' } }];
  const client = { ...createWebCadClient({ document: window.document }),
    serverInfo: async () => { const next = answers.shift(); if (!next) throw new TypeError('Failed to fetch'); return next; } };
  const root = createRoot(window.document.getElementById('root'));
  const button = () => snapshot().update;
  try {
    const server = { start: '/m', release: '0.9.0', instance: 'first', cadUpdate: { version: '0.9.0', latest: '0.9.1', state: 'idle' } };
    await act(() => root.render(createElement(App, { client, server, tabStore: createTabStore(sessionTabRecord(window.sessionStorage)) })));
    // The blue button, outermost in the navbar (the shared viewer's to place), from what the server said at the start.
    assert.equal(button().props.state.latest, '0.9.1');
    assert.equal(button().props.phase.phase, 'idle');
    await act(() => button().props.onUpdate());
    assert.deepEqual(posted, [[{}, '1']], 'a person\'s update, behind the guard header');
    assert.equal(button().props.phase.phase, 'working');
    await until(() => button().props.phase.done === 1);  // begun
    catalog = 'stopped';
    await act(() => client.refresh({ file: ONE }).catch(() => {}));
    await until(() => button().props.phase.done === 2);  // the server gone while the release installs
    assert.equal(window.document.querySelector('[role="alert"]'), null, 'the server going for the update is no notice of its own');
    assert.equal(window.sessionStorage.getItem('text-to-cad.update.followed'), '0.9.0', 'the page after the reload follows it still');
    await until(() => button().props.phase.phase === 'restarting' && reloads.length > 0);
    assert.deepEqual(reloads, [1], 'into the server that came back, on the new release, once');
  } finally {
    globalThis.fetch = fetchBefore;
    await act(() => root.unmount());
    dom.window.close();
  }
});

test('a failed update is the viewer\'s alert, from the server\'s description, and is put away on the server', async () => {
  const dom = new JSDOM('<div id="root"></div>', { url: 'http://cad.local/' });
  const { window } = dom;
  const matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, localStorage: window.localStorage, sessionStorage: window.sessionStorage, matchMedia, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  window.matchMedia = matchMedia;
  const fetchBefore = globalThis.fetch;
  const posted = [];
  globalThis.fetch = async (url, init = {}) => {
    if (url === '/api/v1/local/update') posted.push(JSON.parse(init.body));
    const reply = url === '/api/v1/local/update' ? { release: '0.9.0', instance: 'first', cadUpdate: { version: '0.9.0', latest: '0.9.1', state: 'failed',
      at: 42, cause: 'in_use', said: 'in use', dismissed: true } }
      : url === '/api/v1/documents' ? { documents: [] }
      : url === '/api/v1/settings' ? { language: { locale: null }, telemetry: { share: false, reason: 'untold', policy: 'p' } } : { ok: true };
    return new Response(JSON.stringify(reply), { headers: { 'content-type': 'application/json' } });
  };
  const client = createWebCadClient({ document: window.document });
  const root = createRoot(window.document.getElementById('root'));
  try {
    const server = { start: '/m', release: '0.9.0', instance: 'first',
      cadUpdate: { version: '0.9.0', latest: '0.9.1', state: 'failed', at: 42, cause: 'in_use', said: 'in use' } };
    await act(() => root.render(createElement(App, { client, server, tabStore: createTabStore(sessionTabRecord(window.sessionStorage)) })));
    // The shared viewer's alert card says it (`CadViewer`'s `alert`); the button stays as it is offered.
    const { alert } = snapshot();
    assert.deepEqual([alert.alert.title, alert.alert.message, alert.alert.details, alert.alert.retryLabel, alert.alert.reportable, alert.dismissed],
      ['Couldn’t update to 0.9.1', 'A file uv was writing was in use by another program: try again.', 'cad update', 'Try again', false, false]);
    assert.equal(snapshot().update.props.state.latest, '0.9.1');
    await act(() => alert.onDismiss());
    await until(() => posted.length > 0);
    assert.deepEqual(posted, [{ dismiss: 42 }]);
    assert.equal(snapshot().alert.dismissed, true, 'put away, behind its icon: the server keeps it so for every page');
    await act(() => snapshot().alert.onReopen());
    assert.equal(snapshot().alert.dismissed, false);
    await act(() => snapshot().alert.onRetry());
    assert.deepEqual(posted, [{ dismiss: 42 }, {}], 'Try again: a person\'s update');
  } finally {
    globalThis.fetch = fetchBefore;
    await act(() => root.unmount());
    client.dispose();
    dom.window.close();
  }
});

test('the notice says the page reconnects, and how to start the engine', async () => {
  const dom = new JSDOM('<div id="root"></div>');
  for (const [key, value] of Object.entries({ window: dom.window, document: dom.window.document, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  const root = createRoot(dom.window.document.getElementById('root'));
  try {
    await act(() => root.render(createElement(EngineStopped, { locale: 'en' })));
    assert.equal(dom.window.document.querySelector('[role="alert"]')?.textContent,
      'CAD is not running.It starts again when your agent next uses CAD or you open the CAD app; this page reconnects on its own.Reload');
    // The one quiet status screen: words and a small quiet button (the control's height), no icon.
    const screen = dom.window.document.querySelector('[data-status-screen]');
    assert.deepEqual([screen?.querySelector('svg'), screen?.querySelector('button')?.classList.contains('h-control')], [null, true]);
    await act(() => root.render(createElement(EngineStopped, { locale: 'en', refused: true })));
    assert.equal(dom.window.document.querySelector('[role="alert"]')?.textContent,
      "This link no longer works.Ask your agent to open the model again and use the new link.");
  } finally {
    await act(() => root.unmount());
    dom.window.close();
  }
});

test("a share's page hands the viewer what its prompts name the model by, nothing in its navbar, and a file document's files", async () => {
  const id = 'AbCdEfGhIjKlMnOpQrSt_-';
  const dom = new JSDOM('<div id="root"></div>', { url: `https://cad.example/${id}` });
  const { window } = dom;
  const matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, localStorage: window.localStorage, sessionStorage: window.sessionStorage, matchMedia, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  window.matchMedia = matchMedia;
  // A view bundle's service, as far as its host reads it: its one document.
  const client = { manifest: { document: { id: '1024a2f2-2b65-5151-8299-282973f2a9fc', kind: 'xbf', name: 'bracket', version: 'v1' } },
    file: '1024a2f2-2b65-5151-8299-282973f2a9fc' };
  const subject = sharePromptSubject(id);
  const root = createRoot(window.document.getElementById('root'));
  const tabStore = createTabStore(sessionTabRecord(window.sessionStorage));
  try {
    await act(() => root.render(createElement(BundleApp, { client, tabStore, promptSubject: subject })));
    assert.deepEqual(snapshot().host.promptSubject, { resource: { kind: 'url', url: `https://cad.example/${id}` } });
    // What the page offers of the files is its prompt's line: no host action in the navbar, and no file menu.
    assert.deepEqual(['fullSize', 'navbarActions'].filter(name => name in snapshot()), []);
    assert.equal(snapshot().host.fileActions, undefined);
    // No cad serves the page, so there is nothing to update: no update button and no failed update's card.
    assert.deepEqual(['update', 'alert'].filter(name => snapshot()[name] != null), []);
    // A file document's share offers its files' zip, the file and its assets; a kernel document's holds its file
    // alone, which the page's own exports offer as it is: no zip of it.
    const sharedFiles = { url: `https://cad.example/${id}.zip` };
    const mesh = { manifest: { document: { ...client.manifest.document, kind: 'stl', name: 'tetra.stl' } }, file: client.file };
    await act(() => root.render(createElement(BundleApp, { client: mesh, tabStore, promptSubject: subject, sharedFiles })));
    assert.deepEqual(snapshot().host.sharedFiles, sharedFiles);
    const kernel = { ...client, exports: { formats: ['step', 'xbf'], export: async () => new Blob(), dispose() {} } };
    await act(() => root.render(createElement(BundleApp, { client: kernel, tabStore, promptSubject: subject, sharedFiles })));
    assert.equal(snapshot().host.sharedFiles, undefined);
  } finally {
    await act(() => root.unmount());
    dom.window.close();
  }
});
