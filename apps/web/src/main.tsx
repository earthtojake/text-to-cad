import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createCrashReporter, listenForCrashes, provideXbfLookEnvironment } from '@cad/core/client';
import { createTabStore } from '@cad/ui/tab-store';
import { createWebEngine } from './host/cadClient.js';
import { createAddressHistory } from './host/history';
import { keepAddressLink } from './host/addressLink.js';
import { reloadOnStaleBuild } from './host/staleBuild.js';
import { signinOnRefusal } from './host/account.js';
import { lookEnvironment } from './host/look.js';
import { readDocumentId } from './client/workbench/fileParam.js';
import App from './App';
import { StartingView } from './StartingView';
import { sessionTabRecord } from './persistence/tabRecord';
import faviconUrl from './client/assets/favicon.png';
import './client/styles/globals.css';

// The tab's one store, over this tab's sessionStorage: everything the viewer keeps lives in it,
// survives a reload and goes with the tab (`docs/storage.md`).
const tabStore = createTabStore(sessionTabRecord(window.sessionStorage));

const element = document.getElementById('root');
if (!element) throw new Error('Missing #root mount point.');
document.title = 'text-to-cad';
// A chunk of the build this page was served, gone from the server since (a new release, a rebuilt bundle):
// the page reloads into the build the server has now, rather than a view saying it could not display.
const stopStaleBuild = reloadOnStaleBuild();

// A kernel document's regular modes are drawn in the page's own look, its environment image this build's own file, on
// every page this build serves (`host/look.js`): no engine is asked for it.
provideXbfLookEnvironment(lookEnvironment);

// The page's icon: the project's C, this build's own file, on a computer's page and a service's alike.
let icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
if (!icon) { icon = document.createElement('link'); icon.rel = 'icon'; document.head.append(icon); }
icon.type = 'image/png'; icon.href = faviconUrl;
startEngine(element, icon);

/**
 * The engine's page: one document at a time by its id, or the home, read from the service that served it -- a
 * computer's viewer, or a hosted service whose documents are an account's (the workspace's `account`), the same page
 * over the same wire. There, a read refused for want of a session goes to sign in and back (`signinOnRefusal`), the
 * home is at the account's (`account.home`), and a socket refused is a visitor's of a shared document: closed for
 * good, the page showing what it read (`App`).
 */
function startEngine(element: HTMLElement, icon: HTMLLinkElement) {
  // The tab's one socket of the engine's events, the page's documents and its workspace (`host/cadClient.js`): nothing
  // is asked on a timer, and a hidden tab holds no connection.
  // What the service is, read once as the page starts: a refused read waits for it to know whose the documents are.
  let described: Promise<unknown> = Promise.resolve();
  const engine = createWebEngine({ fetch: signinOnRefusal(globalThis.fetch.bind(globalThis),
    { account: () => described.then(() => engine.workspace.account, () => null) }) });
  const { client, workspace } = engine;
  // The address keeps a working link, where the engine gives one (`computer.link`), so it opens this page in
  // another browser on this machine too.
  let stopAddressLink = () => {};
  // The page's crashes -- an error nothing caught, or one a view's boundary caught -- told to this engine for its
  // telemetry (`cad/_telemetry/recorder.py`), each once a page and never its message.
  const reportCrash = createCrashReporter(crash => workspace.usage?.activity({ crash }));
  const stopCrashes = listenForCrashes(reportCrash);
  const root = createRoot(element, {
    // Logged as React logs one, and counted: the page went on, with the view's "could not display".
    onCaughtError: (error, info) => { console.error(error, info.componentStack); reportCrash(error, { handled: true }); },
  });
  const controller = new AbortController();
  function dispose() {
    controller.abort(); stopAddressLink(); stopStaleBuild(); root.unmount(); engine.dispose(); window.removeEventListener('pagehide', onPageHide);
    stopCrashes();
  }
  function onPageHide(event: PageTransitionEvent) { if (!event.persisted) dispose(); }
  window.addEventListener('pagehide', onPageHide);
  if (import.meta.hot) import.meta.hot.dispose(dispose);
  // The app's frame from the first paint (`StartingView`: the file viewer in its opening phase), while the engine says
  // what it is.
  root.render(<StartingView tabStore={tabStore} />);
  // The document the address names is opened beside the description, its read kept for the view's own open of it (one
  // read), so its page's first frame has its name where the engine answers in time; the paint never waits for it.
  const serverRead = workspace.engine.read({ signal: controller.signal });
  described = serverRead;
  const opening = readDocumentId(window.location.pathname);
  if (opening) void client.documents.open(opening, { keep: true }).catch(() => {});
  // The person's settings come with the engine's description, so the page's first paint is in their language: read
  // once, here, and handed on (the app reads them again only when the engine says they changed). The opening frame
  // takes their Background as soon as they are read.
  const settingsRead = workspace.settings.read().catch(() => null);
  let started = false;
  void settingsRead.then(settings => {
    if (settings && !started && !controller.signal.aborted) root.render(<StartingView tabStore={tabStore} background={settings.background.mode} />);
  });
  void Promise.all([serverRead, settingsRead]).then(([, settings]) => {
    started = true;
    if (controller.signal.aborted) return;
    const link = workspace.computer?.link;
    if (link) stopAddressLink = keepAddressLink({ fetchLink: link });
    // The page's history is its address (`host/history.ts`), the home an account's own where the documents are one's.
    const history = createAddressHistory(window, { home: workspace.account?.home ?? '/' });
    root.render(<StrictMode><App client={client} workspace={workspace} history={history} tabStore={tabStore} settings={settings}
      closeEvents={engine.closeEvents} /></StrictMode>);
  }).catch(error => {
    started = true;
    if (!controller.signal.aborted) root.render(<StartingView error={error} tabStore={tabStore} />);
  });
}
