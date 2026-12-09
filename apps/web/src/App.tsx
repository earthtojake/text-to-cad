import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { CadViewer, fileLabel, normalizePath, type CadViewerProps, type ViewerShown } from '@cad/ui/cad-viewer';
import { createLiveRegistry, type HistoryPort, type NavigationTarget } from '@cad/ui/host';
import { useViewerShell } from '@cad/ui/shell';
import type { TabStore } from '@cad/ui/tab-store';
import type { CadClient, CadSettings, Workspace } from '@cad/core/client';
import { reloadWhenClean } from './host/reloadWhenClean.js';
import { followedUpdate, forgetFollowedUpdate, noteFollowedUpdate } from './host/followedUpdate.js';
import { english, translator } from '@cad/ui/i18n';
import { createBrowserDownloads } from './host/downloads';
import { createNewTabOpener } from './host/newTab.js';
import { browserClipboard, browserClipboardSupportsImages } from './host/clipboard';
import { createWebPromptContext } from './host/promptContext';
import { useViewerLinks } from './host/viewerLinks.js';
import { useEngine } from './host/useEngine';
import { LinkReplaced } from './LinkReplaced';
import { reportFor, SERVICE_MARK } from './host/account.js';
import { useAccount } from './host/useAccount';
import { readDefaultFileParam } from './client/workbench/fileParam.js';

/** The keyboard the page is typed on — ⌘ on Apple devices, Ctrl elsewhere: the host's one platform answer. */
export const keyboardPlatform = () => /Mac|iPhone|iPad/.test(navigator.platform) ? "darwin" : /Win/.test(navigator.platform) ? "win32" : "linux";
const DARK_QUERY = '(prefers-color-scheme: dark)';
const subscribeToSystemDark = (onChange: () => void) => {
  const query = matchMedia(DARK_QUERY);
  query.addEventListener('change', onChange);
  return () => query.removeEventListener('change', onChange);
};
const systemPrefersDark = () => matchMedia(DARK_QUERY).matches;
// The tab's note of an update the page it reloaded from followed (`host/followedUpdate.js`).
const FOLLOWED = { read: () => followedUpdate(), forget: () => forgetFollowedUpdate() };

/** The operating system's colour scheme, live: what a person's System appearance means on the web. */
export function useSystemScheme(): 'light' | 'dark' {
  return useSyncExternalStore(subscribeToSystemDark, systemPrefersDark, systemPrefersDark) ? 'dark' : 'light';
}

/**
 * The viewer's page: one document at a time, by the id its URL's path names (`/p/<id>`), or the home (`/`) at the place
 * its query names (`fileParam.js`: Recents, `?view=pinned` Starred, `?project=<id>&path=<folder>`), over the engine that
 * served it: its documents (`client`) and its workspace (the home, the person's settings, the engine itself), both
 * heard on the tab's one event socket. The browser's own history is the way back (`history`: the page's address), and
 * every document and place has an address of its own, for a link and for Open in new tab. What both apps do alike is
 * the shared shell's (`@cad/ui/shell`); the page's own is its address, its downloads, its clipboard and its engine's
 * comings and goings: gone, the page keeps everything it shows, marked not live until the engine is back.
 */
export default function App({ client, workspace, history, tabStore, settings = null, closeEvents }: {
  client: CadClient; workspace: Workspace; history: HistoryPort; tabStore: TabStore; settings?: CadSettings | null; closeEvents?: () => void }) {
  const reloading = useRef(false);
  const reload = useCallback(() => {
    if (reloading.current) return;
    reloading.current = true;
    reloadWhenClean(() => window.location.reload());
  }, []);
  // cad's own update, the person's settings, the appearance and the host's engine ports: the shared shell's. An update
  // followed through the engine's restart reloads the page into the release that comes back, the tab noting the
  // release it followed it from (`host/followedUpdate.js`), so the page loaded there says it is updated, or why not.
  const system = useSystemScheme();
  const [startedOn] = useState(() => String(workspace.server.release || ''));
  const shell = useViewerShell({ workspace, tabStore, system, preferred: navigator.languages ?? [navigator.language],
    settings, clipboard: browserClipboard, origin: () => window.location.origin,
    update: { followed: FOLLOWED, onRestarted: () => { noteFollowedUpdate(startedOn); reload(); } } });
  const { locale, updater } = shell;
  // The engine under the page, as its socket says it: gone, refused, back, restarted, replaced by another process.
  const engine = useEngine(workspace, { follow: Boolean(import.meta.env?.DEV), reload });
  // On a service whose documents are an account's: the account in the navbar, beside Settings, the home as the account's.
  const accounts = workspace.server.capabilities.account;
  const { account, library } = useAccount(workspace, browserClipboard);
  // There, the socket refused is a visitor's (signed in to no one, on a shared document's page): it is closed for good,
  // and the page shows what it read, not live, never saying its link stopped working. A visitor signed in to another
  // account keeps its own socket, and the share on screen is read once (`readOnce`, below). A session that ended is
  // sent to sign in by the reads it refuses (`signinOnRefusal`).
  const visitor = accounts && engine.refused;
  useEffect(() => { if (visitor) closeEvents?.(); }, [visitor, closeEvents]);
  const downloads = useMemo(() => createBrowserDownloads(), []);
  // What the clipboard port says to the person, in the view's language as it is when it speaks.
  const sayRef = useRef<(key: string, params?: Record<string, unknown>) => string>(english);
  sayRef.current = translator(locale);
  const promptContext = useMemo(() => createWebPromptContext(browserClipboard, browserClipboardSupportsImages(),
    (key, params) => sayRef.current(key, params)), []);
  // The view on screen, for the home's pictures of what was opened.
  const live = useMemo(() => createLiveRegistry(), []);
  const links = useViewerLinks();
  // A developer's build's default file (an absolute path), shown in place of the home it opens at: its id asked once.
  useEffect(() => {
    const fallback = history.current().document ? null : readDefaultFileParam();
    if (fallback) void client.documents.open(normalizePath(fallback), { keep: true })
      .then(document => history.go({ document: document.id, place: history.current().place }, 'replace'), () => {});
  }, []);
  // The page is named after the document on screen alone, by its label (`fileLabel`: "bracket.step", "juno",
  // "bracket" for bracket.xbf); the home after its place ("Recents · text-to-cad", "gearbox · text-to-cad"), so a tab
  // of each tells them apart; a document not read yet, or the home before it has said, is "text-to-cad".
  const step = useSyncExternalStore(history.subscribe, history.current, history.current);
  const [shown, setShown] = useState<ViewerShown | null>(null);
  useEffect(() => {
    const named = shown && 'document' in shown ? (shown.document.id === step.document ? fileLabel(shown.document.name) : '')
      : shown && !step.document ? `${shown.name} · text-to-cad` : '';
    document.title = named || 'text-to-cad';
  }, [shown, step]);
  // A touch on the page is use (time spent looking at a model makes no other request): said at most every two seconds.
  useEffect(() => {
    let last = 0;
    const touched = () => {
      if (Date.now() - last < 2000) return;
      last = Date.now();
      workspace.activity({ touched: true });
    };
    window.addEventListener('pointerdown', touched, true);
    window.addEventListener('keydown', touched, true);
    return () => { window.removeEventListener('pointerdown', touched, true); window.removeEventListener('keydown', touched, true); };
  }, [workspace]);
  // Open in new tab: a tab of this browser at the target's own address, which the session cookie admits in it as it
  // admits a download.
  const navigation = useMemo(() => ({ openBeside: { kind: 'tab' as const, open: createNewTabOpener({ hrefOf: (target: NavigationTarget) => history.hrefOf?.(
    'document' in target ? { document: target.document, place: { view: 'recents' } } : { document: '', place: target.home }) ?? null }) } }), [history]);
  // A prompt names a document of an account's service by its page's link, which an agent signed in to it reads (`cad
  // clone`, its MCP server); a computer's names its file.
  const promptSubject = useMemo(() => (accounts && step.document
    ? { resource: { kind: 'url' as const, url: `${window.location.origin}${history.hrefOf?.({ document: step.document, place: { view: 'recents' } })?.split(/[?#]/)[0] ?? ''}` } }
    : undefined), [accounts, step.document, history]);
  const host = useMemo<CadViewerProps['host']>(() => ({
    ...shell.host, downloads, clipboard: browserClipboard, promptContext, links, navigation,
    environment: { colorScheme: shell.scheme, locale, platform: keyboardPlatform() },
    // A service's document, whoever reads it, is reported from its ⋯ menu by the service's form (`/report`).
    ...(accounts ? { mark: SERVICE_MARK, account, report: (id: string) => reportFor(id) } : {}), ...(promptSubject ? { promptSubject } : {}),
  }), [shell.host, downloads, promptContext, links, navigation, shell.scheme, locale, accounts, account, promptSubject]);
  // The engine gone under the page: the page keeps all it shows and does by itself, and the navbar says it is not live
  // until the socket is back (an update's restart is the button's to say). An engine that answers and is not the
  // page's (its token refused, another process) is said over the page, which stays as it was under it.
  const updating = updater.phase.phase !== 'idle';
  const replaced = (engine.refused && !updating && !accounts) || engine.foreign;
  // On an account's service, a document on screen with no watch is a share another account owns: read once, and not
  // live for this page whatever its socket hears, as it is not for a visitor signed in to no one.
  const readOnce = Boolean(accounts && shown && 'document' in shown && shown.document.id === step.document && !shown.document.watch);
  const connected = (!engine.gone || updating) && !readOnce;
  // What's new is not said over the notice.
  const viewerShell = useMemo(() => (replaced ? { ...shell.viewer, whatsNew: undefined } : shell.viewer), [replaced, shell.viewer]);
  return <div className="fixed inset-0 flex flex-col overflow-hidden">{replaced ? <LinkReplaced locale={locale} /> : null}
    {/* The notice is the page's one: what is under it is out of reach and unheard until it is gone, and out of sight:
        the page is a stacking context of its own (`isolate`), so no layer of a view's (its tool strip and Quick Edit's
        bar stand at `z-50`, over the view's panels) paints over the notice. The view stays mounted under it, as it was. */}
    <div className="isolate min-h-0 flex-1" inert={replaced || undefined} aria-hidden={replaced || undefined}>
    <CadViewer client={client} workspace={workspace} history={history} host={host} tabStore={tabStore} live={live} connected={connected} onShown={setShown}
      shell={viewerShell} library={library} />
  </div></div>;
}
