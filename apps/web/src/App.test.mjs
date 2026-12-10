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
  stdin: { contents: `export {default as App} from './App.tsx'; export {LinkReplaced} from './LinkReplaced.tsx'; export {createAddressHistory} from './host/history.ts'; export {createCadClient, createWorkspace} from '@cad/core/client'; export {act,createElement} from 'react'; export {createRoot} from 'react-dom/client'; export {snapshot} from '@cad/ui/cad-viewer'; export {createTabStore} from '@cad/ui/tab-store'; export {sessionTabRecord, TAB_RECORD_KEY} from './persistence/tabRecord.ts';`, resolveDir: fileURLToPath(new URL('.', import.meta.url)) },
  bundle: true, platform: 'node', format: 'esm', jsx: 'automatic', outfile: output, loader: { '.css': 'empty', '.svg': 'dataurl' },
  banner: { js: `import {createRequire} from 'node:module'; const require=createRequire(import.meta.url);` },
  plugins: [{ name: 'host-boundaries', setup(plugin) {
    plugin.onResolve({ filter: /^react(?:\/|$)|^react-dom(?:\/|$)/ }, args => ({
      path: args.kind.startsWith('require') ? require.resolve(args.path) : pathToFileURL(require.resolve(args.path)).href,
      external: true,
    }));
    // The shared viewer, reduced to what this host hands it: what it draws is its own suite's.
    plugin.onResolve({ filter: /^@cad\/ui\/cad-viewer$|host\/viewerLinks\.js$/ }, args => ({ path: args.path, namespace: 'host-test' }));
    // The tab store the host really uses; nothing else of the shared UI renders here.
    plugin.onResolve({ filter: /^@cad\/ui\/tab-store$/ }, () => ({ path: fileURLToPath(new URL('../../../packages/ui/src/tab-store/index.ts', import.meta.url)) }));
    plugin.onLoad({ filter: /.*/, namespace: 'host-test' }, args => {
      // Its file labels are its own (`@cad/ui/catalog`'s): the page's title reads them.
      if (args.path.endsWith('/cad-viewer')) return { contents: `let current; export function CadViewer(props){current=props; return null;} export const snapshot=()=>current; export const normalizePath=path=>String(path||'').trim().replace(/\\\\/g,'/').replace(/(.)\\/+$/,'$1'); export {fileLabel} from '@cad/ui/catalog';`,
        loader: 'js', resolveDir: fileURLToPath(new URL('.', import.meta.url)) };
      return { contents: `const links={version:'0.7.4',release:'r',github:'g',discord:'d',issues:'i'}; export const useViewerLinks=()=>links;`, loader: 'js' };
    });
  } }],
});
const { App, LinkReplaced, createAddressHistory, createCadClient, createWorkspace, act, createElement, createRoot, snapshot,
  createTabStore, sessionTabRecord, TAB_RECORD_KEY } = await import(pathToFileURL(output).href);
after(() => rm(temporary, { recursive: true, force: true }));

/** Awaits `check()`, the page's timers running meanwhile; fails after five seconds. */
async function until(check) {
  const by = Date.now() + 5000;
  while (!check()) {
    if (Date.now() > by) throw new Error(`not met in time: ${check}`);
    await act(() => new Promise(resolve => setTimeout(resolve, 20)));
  }
}

// Documents' ids, as the engine derives them from their files' canonical paths.
const ONE = '6f1c2a4e-1b2c-5d3e-8f4a-000000000001', TWO = '6f1c2a4e-1b2c-5d3e-8f4a-000000000002';
/** What the engine says of itself (`GET /api/server`), with `more`. */
const serverRead = (more = {}) => ({ instance: 'first', identityToken: 't1', release: '0.9.0', update: null, notices: [], platform: 'linux',
  features: { computer: { pick: true, pickAny: false, reveal: false, link: true }, openIn: {}, projects: {}, update: {}, usage: {} }, ...more });
/** The tab's one socket of the engine's events, as the page's port hears it: what a test says (`say`) is heard. */
function eventsPort() {
  const hearing = new Set();
  return {
    subscribe(watched, onEvent) { const subscription = { watched, onEvent }; hearing.add(subscription); return () => { hearing.delete(subscription); }; },
    say(event, data) { for (const { onEvent } of [...hearing]) onEvent({ event, data }); },
  };
}
/** A JSDOM page at `url`, the globals React and the page read set to it; `dark()` the system's scheme, live. */
function pageAt(url, options = {}) {
  const dom = new JSDOM('<div id="root"></div>', { url, ...options });
  const { window } = dom;
  let systemDark = false;
  const appearanceListeners = new Set();
  const matchMedia = () => ({ get matches() { return systemDark; }, addEventListener(_name, listener) { appearanceListeners.add(listener); }, removeEventListener(_name, listener) { appearanceListeners.delete(listener); } });
  for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, localStorage: window.localStorage, sessionStorage: window.sessionStorage, matchMedia, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  window.matchMedia = matchMedia;
  return { dom, window, appearanceListeners, dark: () => { systemDark = true; for (const listener of appearanceListeners) listener(); } };
}
/** The engine's routes as a test answers them (`answer(url, init)`; none: the default), each call noted. */
function engineFetch(answer = () => undefined) {
  const calls = [];
  // The settings as the engine keeps them: what a change names, kept.
  let seen = [];
  let telemetry = { share: false, reason: 'untold', policy: 'p' };
  const fetch = async (url, init = {}) => {
    calls.push([String(url), init.method ?? 'GET', init.body ? JSON.parse(init.body) : null, init.headers?.['x-cad-viewer'] ?? null]);
    const said = await answer(String(url), init);
    if (said instanceof Response) return said;
    const change = url === '/api/settings' && init.body ? JSON.parse(init.body) : {};
    if (change.telemetry) telemetry = { share: change.telemetry.share, reason: 'choice', policy: 'p' };
    if (change.whats_new) seen = [...new Set([...seen, ...change.whats_new.seen])];
    const reply = said !== undefined ? said
      : url === '/api/local/link' ? { link: '1767225600.abc', expires: 1767225600 }
      : url === '/api/settings' ? { language: { locale: null }, telemetry, whats_new: { seen, release: '0.11' } }
      : { ok: true };
    return new Response(JSON.stringify(reply), { headers: { 'content-type': 'application/json' } });
  };
  return { fetch, calls };
}
/** The page's engine over `fetch`: its documents and its workspace, heard on `events`, started with `server`. */
const engineOver = (fetch, events, server = serverRead()) => ({ client: createCadClient({ origin: '', fetch, events }),
  workspace: createWorkspace({ origin: '', fetch, events, server }) });

test('the web host hands the viewer its documents, its workspace and the browser\'s history, and keeps the title, the appearance and the file menu', async () => {
  // A link names the document by its id, in the URL's path.
  const { dom, window, appearanceListeners, dark } = pageAt(`http://cad.local/p/${ONE}`);
  // What another page made of the settings meanwhile, which the engine answers once it says they changed.
  let elsewhere = null;
  const { fetch, calls } = engineFetch((url, init) => (url === '/api/settings' && !init.body && elsewhere ? elsewhere : undefined));
  const events = eventsPort();
  const { client, workspace } = engineOver(fetch, events, serverRead({ platform: 'darwin', features: { computer: { pick: true, pickAny: true, reveal: true, link: true }, openIn: {}, projects: {}, update: {}, usage: {} } }));
  const history = createAddressHistory(window);
  const root = createRoot(window.document.getElementById('root'));
  const tabStore = createTabStore(sessionTabRecord(window.sessionStorage));
  const viewer = () => snapshot();
  try {
    const historyAtStart = window.history.length;
    await act(() => root.render(createElement(App, { client, workspace, history, tabStore })));
    // The documents, the workspace and the page's history, as they are: where the view is, is the address, which
    // nothing rewrites; the tab's store for everything the viewer keeps.
    assert.deepEqual([viewer().client, viewer().workspace, viewer().history, viewer().tabStore], [client, workspace, history, tabStore]);
    assert.equal(history.current().document, ONE);
    assert.equal(window.history.length, historyAtStart);
    // The file menu, by what the engine can do here: Reveal labeled for the machine it runs on.
    assert.deepEqual(Object.keys(viewer().host.fileActions.perform).sort(), ['copy-link', 'copy-path', 'reveal']);
    assert.equal(viewer().host.fileActions.platform, 'darwin');
    // Copy link: this page's origin, the document's id and a fresh link -- the page's own address.
    const copied = [];
    Object.defineProperty(window.navigator, 'clipboard', { configurable: true, value: { writeText: async text => { copied.push(await text); } } });
    await viewer().host.fileActions.perform['copy-link']({ path: '/m/one.step', id: ONE });
    assert.deepEqual(copied, [`http://cad.local/p/${ONE}?token=1767225600.abc`]);
    await viewer().host.fileActions.perform.reveal({ path: '/m/one.step' });
    assert.deepEqual(calls.filter(([url]) => url === '/api/local/reveal').map(([, , body]) => body), [{ path: '/m/one.step' }]);
    // An engine with no file manager to open (a Linux without xdg-open) is offered none.
    const linux = engineOver(engineFetch().fetch, eventsPort(), serverRead({ features: { computer: { link: true } } }));
    await act(() => root.render(createElement(App, { client: linux.client, workspace: linux.workspace, history, tabStore })));
    assert.deepEqual(Object.keys(viewer().host.fileActions.perform).sort(), ['copy-link', 'copy-path']);
    await act(() => root.render(createElement(App, { client, workspace, history, tabStore })));
    assert.equal(viewer().host.links.version, '0.7.4');
    // What the host adds to the viewer's own navigation is what only a page has: Open in new tab.
    assert.deepEqual(Object.keys(viewer().host.navigation), ['openBeside']);
    assert.equal(viewer().host.navigation.openBeside.kind, 'tab');

    // The appearance is the tab's, resolved against the OS; its control is Settings' Theme row.
    assert.equal(viewer().shell.colorScheme.preference, 'system');
    assert.equal(viewer().host.environment.colorScheme, 'light');
    await act(() => dark());
    assert.equal(viewer().host.environment.colorScheme, 'dark');
    assert.equal(window.document.documentElement.classList.contains('dark'), true);
    await act(() => viewer().shell.colorScheme.onPreferenceChange('light'));
    assert.equal(viewer().shell.colorScheme.preference, 'light');
    assert.equal(viewer().host.environment.colorScheme, 'light');
    assert.equal(window.document.documentElement.classList.contains('dark'), false);
    // In the tab's record, under no key of its own and in no cookie.
    assert.equal(JSON.parse(window.sessionStorage.getItem(TAB_RECORD_KEY)).settings.appearance, 'light');
    assert.equal(window.localStorage.length, 0);
    assert.equal(window.document.cookie, '');

    // The page is named after the document on screen once the view has read it; the home after its place.
    await act(() => viewer().onShown({ document: { id: ONE, name: 'one.step' } }));
    assert.equal(window.document.title, 'one.step');
    // A model by its name alone, as the navbar names it: no .xbf.
    await act(() => viewer().onShown({ document: { id: ONE, name: 'one.xbf' } }));
    assert.equal(window.document.title, 'one');
    await act(() => history.go({ document: '', place: { view: 'project', project: 'p1' } }));
    assert.equal(window.document.title, 'text-to-cad', 'a place not said yet: the page\'s own name');
    await act(() => viewer().onShown({ home: { view: 'project', project: 'p1' }, name: 'gearbox' }));
    assert.equal(window.document.title, 'gearbox · text-to-cad');
    // The person's settings, read once for the language, the consent and What's new together: once each time this is
    // the page's engine (it was handed another one's above, and this one again).
    assert.deepEqual(calls.filter(([url]) => url === '/api/settings'), [['/api/settings', 'GET', null, null], ['/api/settings', 'GET', null, null]]);
    // A Quick Edit copied is counted by the engine, as a touch is: told nothing of the edit; so are the controls a
    // person used, as the shared viewer counted them.
    viewer().host.usage.used('quickEdit');
    viewer().host.usage.controls([{ control: 'display_xray', count: 1, seconds: 0 }]);
    await act(() => { window.dispatchEvent(new window.Event('pointerdown')); });
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(calls.filter(([url]) => url === '/api/local/activity').map(([, , body]) => body),
      [{ quickEdit: true }, { controls: [{ control: 'display_xray', count: 1, seconds: 0 }] }, { touched: true }]);
    // Settings: Telemetry, the person's setting on the engine; nothing asks for it.
    assert.deepEqual(viewer().shell.appSettings.map(setting => [setting.label, setting.checked]), [['Telemetry', false]]);
    // Settings' Community: the navbar's Donate and Discord, shown where the engine says nothing of them.
    assert.deepEqual([viewer().shell.community.donate.value, viewer().shell.community.discord.value], [true, true]);
    assert.equal(viewer().notice, undefined);
    await act(() => viewer().shell.appSettings[0].onCheckedChange(false));
    assert.deepEqual(calls.filter(([url]) => url === '/api/settings').at(-1), ['/api/settings', 'PUT', { telemetry: { share: false } }, '1']);
    // What's new, said over the page, and its dismissal kept seen in the person's settings.
    assert.equal(viewer().shell.whatsNew.entry, '0.11');
    await act(() => viewer().shell.whatsNew.onDismiss());
    assert.equal(viewer().shell.whatsNew.entry, null);
    assert.deepEqual(calls.filter(([url]) => url === '/api/settings').at(-1), ['/api/settings', 'PUT', { whats_new: { seen: ['0.11'] } }, '1']);
    // Settings changed elsewhere: the socket says so, and the page reads them once; never on the page's focus.
    elsewhere = { language: { locale: null }, telemetry: { share: true, reason: 'choice', policy: 'p' }, whats_new: { seen: ['0.11'], release: '0.11' } };
    events.say('settings', elsewhere);
    await until(() => viewer().shell.appSettings[0].checked === true);
    window.dispatchEvent(new window.Event('focus'));
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(calls.filter(([url, method]) => url === '/api/settings' && method === 'GET').length, 3);
    // An engine that says nothing of cad's update: no update button, and nothing is read for one, nor the engine asked who it is.
    assert.equal(viewer().shell.update, null);
    assert.equal(viewer().shell.alert, null);
    assert.deepEqual(calls.filter(([url]) => url === '/api/server' || url.startsWith('/api/local/update')), []);
  } finally {
    await act(() => root.unmount());
    assert.equal(appearanceListeners.size, 0);
    client.dispose();
    dom.window.close();
  }
});

test('Open in new tab opens the target\'s own address, carrying the page\'s link, and leaves this page where it was', async () => {
  const { dom, window } = pageAt('http://cad.local/?project=p1&token=1800000000.mac');
  const { fetch } = engineFetch();
  const { client, workspace } = engineOver(fetch, eventsPort());
  const history = createAddressHistory(window);
  const opened = [];
  window.open = (address, name, features) => { opened.push([address, name, features]); return null; };
  const root = createRoot(window.document.getElementById('root'));
  try {
    await act(() => root.render(createElement(App, { client, workspace, history, tabStore: createTabStore(sessionTabRecord(window.sessionStorage)) })));
    const { openBeside } = snapshot().host.navigation;
    await openBeside.open({ home: { view: 'project', project: 'p1' } });
    await openBeside.open({ document: TWO });
    assert.deepEqual(opened, [['http://cad.local/?project=p1&token=1800000000.mac', '_blank', 'noopener'],
      [`http://cad.local/p/${TWO}?token=1800000000.mac`, '_blank', 'noopener']]);
    assert.deepEqual(history.current(), { document: '', place: { view: 'project', project: 'p1' } });
  } finally {
    await act(() => root.unmount());
    client.dispose();
    dom.window.close();
  }
});

test('a page whose engine is gone keeps its view and is not live until the socket is back; a refused link is said over it, in its language', async () => {
  const { dom, window } = pageAt(`http://cad.local/p/${ONE}`);
  const { fetch, calls } = engineFetch(url => (url === '/api/settings' ? { language: { locale: 'ja' }, telemetry: { share: false, reason: 'untold', policy: 'p' } } : undefined));
  const events = eventsPort();
  const { client, workspace } = engineOver(fetch, events);
  const root = createRoot(window.document.getElementById('root'));
  const alert = () => window.document.querySelector('[role="alert"]');
  try {
    // The person's settings as the page's start read them, handed on.
    const settings = await workspace.settings.read();
    await act(() => root.render(createElement(App, { client, workspace, history: createAddressHistory(window),
      tabStore: createTabStore(sessionTabRecord(window.sessionStorage)), settings })));
    assert.deepEqual([alert(), snapshot().connected], [null, true], 'live, and nothing said, while the engine answers');
    assert.equal(calls.filter(([url]) => url === '/api/settings').length, 1, 'the settings handed on are not read again');
    // The tab's socket lost its engine: nothing over the page, which stays in reach; the viewer is told it is not live.
    const viewer = snapshot();
    await act(() => events.say('connection', { connected: false }));
    assert.deepEqual([alert(), window.document.querySelector('[inert]'), snapshot().connected], [null, null, false]);
    assert.deepEqual([snapshot().client, snapshot().workspace], [viewer.client, viewer.workspace], 'the same view, as it was');
    assert.equal(snapshot().shell, viewer.shell, 'nothing of the shell is taken away');
    await act(() => events.say('connection', { connected: true }));
    assert.equal(snapshot().connected, true, 'live again with the socket back');
    // An engine that answers and refuses the page's token: the page's link was replaced (`cad server --rotate-token`),
    // said over the page, in the person's language, never in the engine's words.
    await act(() => events.say('connection', { connected: false }));
    await act(() => events.say('connection', { connected: false, refused: true }));
    assert.match(alert()?.textContent ?? '', /このリンクは使えなくなりました。/);
    assert.match(alert()?.textContent ?? '', /エージェントにもう一度モデルを開いてもらい、新しいリンクを使ってください。/);
    assert.doesNotMatch(alert()?.textContent ?? '', /engine token required/);
    // The one notice: the page under it, a view's own card among it, is out of reach and unheard.
    assert.equal(window.document.querySelectorAll('[role="alert"]').length, 1);
    const under = alert()?.nextElementSibling;
    assert.deepEqual([under?.hasAttribute('inert'), under?.getAttribute('aria-hidden')], [true, 'true']);
    // Out of sight too: a stacking context of its own under the notice, so no layer of the view is drawn over it.
    assert.equal(under?.classList.contains('isolate'), true);
    assert.equal(snapshot() !== undefined, true, 'the page stays under it');
    // The new link opened beside it leaves the tab its cookie: the socket is back, and so is the page.
    await act(() => events.say('connection', { connected: true }));
    assert.deepEqual([alert(), window.document.querySelector('[inert]'), snapshot().connected], [null, null, true]);
  } finally {
    await act(() => root.unmount());
    client.dispose();
    dom.window.close();
  }
});

test('on a service whose documents are an account\'s: the project\'s own logo, the account, a prompt naming the link, a row\'s own items, and a refused socket a visitor\'s, closed and not live', async () => {
  const { dom, window } = pageAt(`https://cad.example/p/${ONE}`);
  const { fetch, calls } = engineFetch((url, init) => (url === '/v1/account' ? { id: 'a', email: 'me@example.com', name: 'Me', identities: [] }
    : url === `/api/documents/${TWO}/share` ? { id: TWO, shared: init.body && JSON.parse(init.body).shared, link: `https://cad.example/p/${TWO}` }
      : undefined));
  const saved = globalThis.fetch;
  globalThis.fetch = fetch;
  const events = eventsPort();
  const server = serverRead({ platform: null, features: { account: { home: '/home', manage: '/account', read: '/v1/account', signin: '/signin', signout: '/signout',
    report: '/report', contact: 'contact@cad.example', guide: '/site/connect.json', install: '/install' } } });
  const { client, workspace } = engineOver(fetch, events, server);
  const root = createRoot(window.document.getElementById('root'));
  let closed = 0;
  try {
    const settings = await workspace.settings.read();
    await act(() => root.render(createElement(App, { client, workspace, history: createAddressHistory(window, { home: '/home' }),
      tabStore: createTabStore(sessionTabRecord(window.sessionStorage)), settings, closeEvents: () => { closed += 1; } })));
    await until(() => snapshot().host.account);
    const { host, library } = snapshot();
    assert.equal(host.mark, undefined, 'the navbar wears the project\'s own logo, as on a computer');
    assert.deepEqual([host.account.name, host.account.email, host.account.manage, typeof host.account.signOut], ['Me', 'me@example.com', '/account', 'function']);
    assert.deepEqual(host.promptSubject, { resource: { kind: 'url', url: `https://cad.example/p/${ONE}` } }, 'a prompt names the document by its link');
    // The home's rows: an account's (it carries `shared`) has its own items; any other none.
    const row = { id: TWO, name: 'arm.step', path: `https://cad.example/p/${TWO}`, shared: false };
    // (Delete is the home's own item, on every service: `@cad/ui/library`.)
    assert.deepEqual(library.actions(row).map(action => action.id), ['share']);
    assert.deepEqual(library.actions({ ...row, shared: true }).map(action => action.id), ['copy-link', 'unshare']);
    assert.deepEqual(library.actions({ id: TWO, name: 'arm.step', path: '/a/arm.step' }), []);
    assert.equal(library.note({ ...row, shared: true }) !== null && library.note(row) === null, true);
    // Stopping a share is a change of this origin, carrying the header every change carries.
    await library.actions({ ...row, shared: true }).find(action => action.id === 'unshare').perform();
    assert.deepEqual(calls.filter(([url, method]) => method !== 'GET' && url.startsWith(`/api/documents/${TWO}`)),
      [[`/api/documents/${TWO}/share`, 'POST', { shared: false }, '1']]);
    // A document of its own on screen (it has a watch) is live; another account's share (none: read once) is not,
    // though the socket is open; the home again is.
    await act(() => snapshot().onShown({ document: { id: ONE, name: 'arm.step', watch: () => () => {} } }));
    assert.equal(snapshot().connected, true);
    await act(() => snapshot().onShown({ document: { id: ONE, name: 'arm.step' } }));
    assert.equal(snapshot().connected, false, "another account's share is not live for this page");
    assert.equal(window.document.querySelector('[role="alert"]'), null);
    await act(() => snapshot().history.go({ document: '', place: { view: 'recents' } }));
    assert.equal(snapshot().connected, true, 'its home is');
    await act(() => snapshot().history.go({ document: ONE, place: { view: 'recents' } }));
    // The socket refused: a visitor's, never a replaced link; closed for good, the page not live.
    await act(() => events.say('connection', { connected: false }));
    await act(() => events.say('connection', { connected: false, refused: true }));
    assert.equal(window.document.querySelector('[role="alert"]'), null, 'nothing said over the page');
    assert.deepEqual([closed, snapshot().connected], [1, false]);
  } finally {
    globalThis.fetch = saved;
    await act(() => root.unmount());
    client.dispose();
    dom.window.close();
  }
});

test('the update button: from the engine\'s facts, a click begins the update, the engine going for it is no notice, and the page reloads into the next', async () => {
  // The page's reload, as jsdom says it: it navigates nowhere, and says so.
  const reloads = [];
  const virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', error => { if (/navigation/i.test(String(error?.message))) reloads.push(1); });
  const { dom, window } = pageAt(`http://cad.local/p/${ONE}`, { virtualConsole });
  // The engine's facts, read afresh while the page follows the update: gone while it installs, then another start of
  // it, on the new release.
  const answers = [serverRead({ update: { version: '0.9.0', latest: '0.9.1', state: 'working', at: 5, asked: true } }), null,
    serverRead({ release: '0.9.1', instance: 'second', update: { version: '0.9.1', latest: null, state: 'idle' } })];
  const { fetch, calls } = engineFetch(url => {
    if (url === '/api/local/update') return new Response(JSON.stringify({ release: '0.9.0', instance: 'first', update: { version: '0.9.0', latest: '0.9.1', state: 'working' } }),
      { status: 202, headers: { 'content-type': 'application/json' } });
    if (url === '/api/server') { const next = answers.length > 1 ? answers.shift() : answers[0]; if (!next) throw new TypeError('Failed to fetch'); return next; }
    return undefined;
  });
  const events = eventsPort();
  const { client, workspace } = engineOver(fetch, events, serverRead({ update: { version: '0.9.0', latest: '0.9.1', state: 'idle' } }));
  const root = createRoot(window.document.getElementById('root'));
  const button = () => snapshot().shell.update;
  try {
    await act(() => root.render(createElement(App, { client, workspace, history: createAddressHistory(window), tabStore: createTabStore(sessionTabRecord(window.sessionStorage)) })));
    // The blue button, outermost in the navbar (the shared viewer's to place), from what the engine said at the start.
    assert.equal(button().props.state.latest, '0.9.1');
    assert.equal(button().props.phase.phase, 'idle');
    await act(() => button().props.onUpdate());
    assert.deepEqual(calls.filter(([url]) => url === '/api/local/update').map(([, method, body, guard]) => [method, body, guard]), [['POST', {}, '1']],
      'a person\'s update, behind the guard header');
    assert.equal(button().props.phase.phase, 'working');
    await until(() => button().props.phase.done === 2);  // the engine gone while the release installs
    await act(() => events.say('connection', { connected: false }));
    assert.equal(window.document.querySelector('[role="alert"]'), null, 'the engine going for the update is no notice of its own');
    await until(() => button().props.phase.phase === 'restarting' && reloads.length > 0);
    assert.equal(window.sessionStorage.getItem('text-to-cad.update.followed'), '0.9.0', 'the page after the reload follows it still');
    assert.deepEqual(reloads, [1], 'into the engine that came back, on the new release, once');
  } finally {
    await act(() => root.unmount());
    client.dispose();
    dom.window.close();
  }
});

test('a failed update is the viewer\'s alert, from the engine\'s facts, and is put away on the engine', async () => {
  const { dom, window } = pageAt('http://cad.local/');
  const { fetch, calls } = engineFetch(url => (url === '/api/local/update' ? { release: '0.9.0', instance: 'first',
    update: { version: '0.9.0', latest: '0.9.1', state: 'failed', at: 42, cause: 'in_use', said: 'in use', dismissed: true } } : undefined));
  const { client, workspace } = engineOver(fetch, eventsPort(), serverRead({
    update: { version: '0.9.0', latest: '0.9.1', state: 'failed', at: 42, cause: 'in_use', said: 'in use' } }));
  const root = createRoot(window.document.getElementById('root'));
  const posted = () => calls.filter(([url]) => url === '/api/local/update').map(([, , body]) => body);
  try {
    await act(() => root.render(createElement(App, { client, workspace, history: createAddressHistory(window), tabStore: createTabStore(sessionTabRecord(window.sessionStorage)) })));
    // The shared viewer's alert card says it (`CadViewer`'s `alert`); the button stays as it is offered.
    const { alert } = snapshot().shell;
    assert.deepEqual([alert.alert.title, alert.alert.message, alert.alert.details, alert.alert.retryLabel, alert.alert.reportable, alert.dismissed],
      ['Couldn’t update to 0.9.1', 'A file uv was writing was in use by another program: try again.', 'cad update', 'Try again', false, false]);
    assert.equal(snapshot().shell.update.props.state.latest, '0.9.1');
    await act(() => alert.onDismiss());
    await until(() => posted().length > 0);
    assert.deepEqual(posted(), [{ dismiss: 42 }]);
    assert.equal(snapshot().shell.alert.dismissed, true, 'put away, behind its icon: the engine keeps it so for every page');
    await act(() => snapshot().shell.alert.onReopen());
    assert.equal(snapshot().shell.alert.dismissed, false);
    await act(() => snapshot().shell.alert.onRetry());
    assert.deepEqual(posted(), [{ dismiss: 42 }, {}], 'Try again: a person\'s update');
  } finally {
    await act(() => root.unmount());
    client.dispose();
    dom.window.close();
  }
});

test('the notice of a replaced link names the new link, and offers nothing to press', async () => {
  const dom = new JSDOM('<div id="root"></div>');
  for (const [key, value] of Object.entries({ window: dom.window, document: dom.window.document, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  const root = createRoot(dom.window.document.getElementById('root'));
  try {
    await act(() => root.render(createElement(LinkReplaced, { locale: 'en' })));
    assert.equal(dom.window.document.querySelector('[role="alert"]')?.textContent,
      "This link no longer works.Ask your agent to open the model again and use the new link.");
    // The one quiet status screen: words alone, no icon and no button.
    const screen = dom.window.document.querySelector('[data-status-screen]');
    assert.deepEqual([screen?.querySelector('svg'), screen?.querySelector('button')], [null, null]);
  } finally {
    await act(() => root.unmount());
    dom.window.close();
  }
});

