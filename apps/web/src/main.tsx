import { StrictMode, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { createCrashReporter, listenForCrashes, openHosted, openShare, provideXbfLookEnvironment, readShareAddress,
  type HostedAddress, type HostedClient } from '@cad/core/client';
import { createTabStore } from '@cad/ui/tab-store';
import { I18nProvider, resolveLocale } from '@cad/ui/i18n';
import { createWebEngine } from './host/cadClient.js';
import { createAddressHistory } from './host/history';
import { keepAddressLink } from './host/addressLink.js';
import { reloadOnStaleBuild } from './host/staleBuild.js';
import { browserLanguage } from './host/browserLanguage.js';
import App from './App';
import BundleApp from './BundleApp';
import HostedApp from './HostedApp';
import { ShareDelete, ShareFailed } from './SharePage';
import { HOSTED_ICON, HOSTED_MARK, hostedFilesUrl, hostedPromptSubject, hostedService, readHostedPage, signinUrl, SIGNED_OUT } from './host/hosted.js';
import { isHostedHome } from './host/hostedHome.js';
import { lookEnvironment } from './host/look.js';
import { shareFilesUrl, sharePromptSubject, shareService } from './host/share.js';
import { StartingView } from './StartingView';
import { sessionTabRecord } from './persistence/tabRecord';
import faviconUrl from './client/assets/favicon.png';
import viewerPackage from '../package.json';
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

// The page is the engine's (the home, `/`, or a document's, `/p/<id>`), a hosted service's home, document or share
// (`/home`, `/d/<id>`, `/p/<id>`, each marked so by the service: an engine's own page at the same path is no hosted
// one), or a share service's share (`/<id>`, or its delete page, `/<id>#delete=<secret>`): chosen here, once.
const home = isHostedHome();
const hosted = home ? null : readHostedPage();
const share = home || hosted ? null : readShareAddress(window.location.href);
// The page's icon: a hosted service's pages wear the service's mark, every other page this build's own.
let icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
if (!icon) { icon = document.createElement('link'); icon.rel = 'icon'; document.head.append(icon); }
if (home || hosted) { icon.type = 'image/svg+xml'; icon.href = HOSTED_ICON; } else { icon.type = 'image/png'; icon.href = faviconUrl; }
if (home) startHostedHome(element);
else if (hosted) startHosted(element, hosted);
else if (share) startShare(element, share);
else startEngine(element);

/** The engine's page: one document at a time by its id, or the home, read from the engine that served it. */
function startEngine(element: HTMLElement) {
  // The tab's one stream of the engine's events, the page's documents and its workspace (`host/cadClient.js`): nothing
  // is asked on a timer, and a hidden tab holds no connection.
  const engine = createWebEngine({ release: viewerPackage.version });
  const { client, workspace } = engine;
  // The page's history is its address (`host/history.ts`).
  const history = createAddressHistory();
  // The address keeps a working link, so it opens this page in another browser on this machine too.
  const stopAddressLink = keepAddressLink({ fetchLink: () => workspace.link() });
  // The page's crashes -- an error nothing caught, or one a view's boundary caught -- told to this engine for its
  // telemetry (`cad/_telemetry/recorder.py`), each once a page and never its message.
  const reportCrash = createCrashReporter(crash => workspace.activity({ crash }));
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
  const opening = history.current().document;
  if (opening) void client.documents.open(opening, { keep: true }).catch(() => {});
  // The person's settings come with the engine's description, so the page's first paint is in their language: read
  // once, here, and handed on (the app reads them again only when the engine says they changed). The opening frame
  // takes their Background as soon as they are read.
  const settingsRead = workspace.settings.read().catch(() => null);
  let started = false;
  void settingsRead.then(settings => {
    if (settings && !started && !controller.signal.aborted) root.render(<StartingView tabStore={tabStore} background={settings.background.mode} />);
  });
  void Promise.all([workspace.engine.read({ signal: controller.signal }), settingsRead]).then(([, settings]) => {
    started = true;
    if (controller.signal.aborted) return;
    root.render(<StrictMode><App client={client} workspace={workspace} history={history} tabStore={tabStore} settings={settings} /></StrictMode>);
  }).catch(error => {
    started = true;
    if (!controller.signal.aborted) root.render(<StartingView error={error} tabStore={tabStore} />);
  });
}

/**
 * A share's page, as a share service serves it at `/<id>`: the view reads the share's manifest and the packs of
 * the document's files from this page's own origin (`shareService`), opens them with the key its id gives
 * (`openShare`) and shows the document
 * (`BundleApp`), its prompts naming the model by the share's link
 * (`sharePromptSubject`), its ⋯ offering a file document's files (`shareFilesUrl`); the delete link (`#delete=<secret>`) is
 * the page that deletes it (`ShareDelete`). The secret is read from the address once, here, and is never written
 * anywhere: not to the address or its history, storage, a log or a request but the DELETE's header. Until the
 * share opens the page is the bar `index.html` drew.
 */
function startShare(element: HTMLElement, address: NonNullable<ReturnType<typeof readShareAddress>>) {
  const root = createRoot(element, { onCaughtError: (error, info) => { console.error(error, info.componentStack); } });
  const controller = new AbortController();
  let client: Awaited<ReturnType<typeof openShare>> | null = null;
  function dispose() { controller.abort(); stopStaleBuild(); root.unmount(); client?.dispose(); window.removeEventListener('pagehide', onPageHide); }
  function onPageHide(event: PageTransitionEvent) { if (!event.persisted) dispose(); }
  window.addEventListener('pagehide', onPageHide);
  if (import.meta.hot) import.meta.hot.dispose(dispose);
  void Promise.resolve(browserLanguage().read()).then(language => {
    const locale = language ?? resolveLocale(navigator.languages ?? [navigator.language]);
    const page = (node: ReactNode) => root.render(<I18nProvider locale={locale}>{node}</I18nProvider>);
    if ('deleteSecret' in address) { page(<ShareDelete id={address.id} secret={address.deleteSecret} locale={locale} />); return; }
    const { id } = address;
    const subject = sharePromptSubject(id);
    const sharedFiles = { url: shareFilesUrl(id) };
    const open = async () => {
      page(<div aria-hidden="true" data-boot-navbar="" />);
      try {
        client = await openShare(id, shareService(id), { signal: controller.signal, release: viewerPackage.version });
      } catch (error) {
        if (!controller.signal.aborted) page(<ShareFailed error={error} locale={locale} onRetry={() => void open()} />);
        return;
      }
      if (controller.signal.aborted) { client.dispose(); return; }
      root.render(<StrictMode><BundleApp client={client} tabStore={tabStore} language={language} promptSubject={subject}
        sharedFiles={sharedFiles} /></StrictMode>);
    };
    void open();
  });
}

/**
 * A hosted service's page: `/d/<id>`, a file of the account the browser is signed in to, or `/p/<id>`, a share. The
 * view reads the revision's manifest and the packs of the document's files from this page's own origin
 * (`hostedService`: a document's with the session's cookie, a share's with none), opens them (`openHosted`) and shows
 * the document, its prompts naming it by its page's link (`hostedPromptSubject`), its ⋯ offering a file document's
 * files (`hostedFilesUrl`): a document's in the account's own frame (`HostedApp`: the home a click away, the account in
 * the sidebar's foot), a share's alone (`BundleApp`), as anyone may open it. A document's page follows its revisions while it is seen (a build or a push
 * moves it on); a share's shows the revision it pins. A document's page a browser not signed in opens goes to the
 * sign-in page, which comes back to it (the service sends it there first; this is for a session that ended since).
 * Until the document opens the page is the bar `index.html` drew.
 */
function startHosted(element: HTMLElement, address: HostedAddress) {
  const root = createRoot(element, { onCaughtError: (error, info) => { console.error(error, info.componentStack); } });
  const controller = new AbortController();
  let client: HostedClient | null = null;
  function dispose() { controller.abort(); stopStaleBuild(); root.unmount(); client?.dispose(); window.removeEventListener('pagehide', onPageHide); }
  function onPageHide(event: PageTransitionEvent) { if (!event.persisted) dispose(); }
  window.addEventListener('pagehide', onPageHide);
  if (import.meta.hot) import.meta.hot.dispose(dispose);
  void Promise.resolve(browserLanguage().read()).then(language => {
    const locale = language ?? resolveLocale(navigator.languages ?? [navigator.language]);
    const page = (node: ReactNode) => root.render(<I18nProvider locale={locale}>{node}</I18nProvider>);
    const subject = hostedPromptSubject(address);
    const sharedFiles = { url: hostedFilesUrl(address) };
    const words = address.kind === 'share' ? 'hosted.share' : 'hosted.document';
    const open = async () => {
      page(<div aria-hidden="true" data-boot-navbar="" />);
      try {
        client = await openHosted(address, hostedService(address), { signal: controller.signal, release: viewerPackage.version });
      } catch (error) {
        if (controller.signal.aborted) return;
        if ((error as { code?: string } | null)?.code === SIGNED_OUT) { window.location.assign(signinUrl(address)); return; }
        page(<ShareFailed error={error} locale={locale} words={words} onRetry={() => void open()} />);
        return;
      }
      if (controller.signal.aborted) { client.dispose(); return; }
      if (address.kind === 'share') {
        root.render(<StrictMode><BundleApp client={client} tabStore={tabStore} language={language} promptSubject={subject}
          sharedFiles={sharedFiles} mark={HOSTED_MARK} /></StrictMode>);
      } else {
        root.render(<StrictMode><HostedApp client={client} tabStore={tabStore} language={language} promptSubject={subject}
          sharedFiles={sharedFiles} /></StrictMode>);
      }
    };
    void open();
  });
}

/**
 * A hosted service's home (`/home`, which the service serves only to a browser signed in, and marks): the account's
 * documents in the viewer's own home, read from this page's origin with the session's cookie (`HostedApp` with no
 * document); a session that ended since goes to sign in, and back.
 */
function startHostedHome(element: HTMLElement) {
  const root = createRoot(element, { onCaughtError: (error, info) => { console.error(error, info.componentStack); } });
  function dispose() { stopStaleBuild(); root.unmount(); window.removeEventListener('pagehide', onPageHide); }
  function onPageHide(event: PageTransitionEvent) { if (!event.persisted) dispose(); }
  window.addEventListener('pagehide', onPageHide);
  if (import.meta.hot) import.meta.hot.dispose(dispose);
  void Promise.resolve(browserLanguage().read()).then(language => {
    root.render(<StrictMode><HostedApp client={null} tabStore={tabStore} language={language} /></StrictMode>);
  });
}
