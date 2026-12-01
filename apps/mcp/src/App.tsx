import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type ReactNode } from 'react';
import { useAnalyticsConsent } from '@cad/ui/consent';
import { useWhatsNew } from '@cad/ui/whats-new';
import { translator, useLanguage } from '@cad/ui/i18n';
import { viewerLinks } from '@cad/ui/links';
import { UpdateButton, useUpdate, type UpdateCalls } from '@cad/ui/update';
import { createTabStore, memoryTabRecord } from '@cad/ui/tab-store';
import { normalizePath } from '@cad/ui/cad-viewer';
import { version } from '../package.json';
import type { Bridge, HostContext } from './host/bridge';
import { declaresOpenLinks } from './host/channel';
import { hostDisplayName } from './host/hostName';
import { captureSettled, fitCapture } from './host/capture';
import { frameDocumentStore } from './host/files';
import { createLaunchedReads } from './host/launched';
import { createLiveRegistry, describeView } from './host/live';
import { chatReach } from './host/prompt';
import { followedUpdate, forgetFollowedUpdate, loadNextRelease } from './host/release';
import type { Launch, Server } from './host/server';
import { createViewSync } from './host/sync';
import { createTunnelClient, createTunnelFetch, TUNNEL_ORIGIN } from './host/tunnel';
import ModelView, { type ViewReporter } from './ModelView';
import { Banner } from './Notice';

interface Showing { launch: Launch; sequence: number }

declare const __CAD_BUILD__: string | undefined;
// Which build this page is, where it is not the release's own: vite.config.mjs names it
// (`@cad/ui/build-id`), and the version then reads `<version>-dev.<build>` (`0.8.0-dev.<build>`).
const BUILD = typeof __CAD_BUILD__ === 'string' ? __CAD_BUILD__ : '';

// The host's sandbox need not be a secure context, where randomUUID is missing.
const newViewId = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;

export function useHostContext(bridge: Pick<Bridge, 'hostContext' | 'onHostContext'>): HostContext {
  return useSyncExternalStore(listener => bridge.onHostContext(listener), () => bridge.hostContext, () => bridge.hostContext);
}

// What to do once this view's server has gone -- it answered before, and stopped: the host started
// it, and only the host starts it again. (A chat that never carried a call is another state, with its
// own words: `Unreachable`, `Connection.tsx`.)
// Said by its key in the view's language, naming the host to quit and reopen (`{host}`: what the host
// called itself at `ui/initialize`, as a person knows it; "this app" for one not known).
export function lostNotice(say: (key: string, params?: Record<string, unknown>) => string, hostName: string | null | undefined): string {
  return say('cad.lost.tabs', { host: hostDisplayName(hostName) ?? say('cad.lost.thisApp') });
}

/**
 * The page's full height, the host's composer floating over its bottom: the room it covers, which
 * lists scroll clear of, and the cube kept on the opposite side (its top-left) so a tab's composer or
 * sidebar chat button never covers it. Room for the rest of what the host draws over the page (its
 * `safeAreaInsets`).
 */
function Frame({ context, overlay = null, children }: { context: HostContext; overlay?: ReactNode; children: ReactNode }) {
  const insets = context.safeAreaInsets || {};
  const floating = { '--cad-host-bottom-inset': `${insets.bottom || 0}px`,
    '--cad-viewport-corner-left': '2px', '--cad-viewport-corner-right': 'auto' } as CSSProperties;
  return <div className="flex h-svh flex-col overflow-hidden" style={{ paddingTop: insets.top || 0, paddingRight: insets.right || 0, paddingBottom: 0, paddingLeft: insets.left || 0, ...floating }}>
    <div className="relative min-h-0 flex-1">{children}{overlay}</div>
  </div>;
}

/**
 * The viewer's page of each document a launch named, from its `browser` (`cad_server/mcp/server.py`'s
 * `_reach`, the link a text client's `cad_show` gives): by absolute path, the home's under ''.
 */
type Pages = ReadonlyMap<string, string>;
function withPage(pages: Pages, launch: Launch): Pages {
  if (typeof launch.browser !== 'string') return pages;
  return new Map(pages).set(launch.model ? normalizePath(launch.model) : '', launch.browser);
}

/**
 * The page of what the view shows: the one its launch named, else (a file the person opened from the
 * home, which no launch named) the web viewer's home with the same link, where that file leads
 * the library. Null where no launch carried a page.
 */
export function pageOf(pages: Pages, model: string | null): string | null {
  const known = pages.get(model ?? '');
  if (known) return known;
  const any = pages.values().next().value;
  if (!any) return null;
  try {
    const page = new URL(any);
    const token = page.searchParams.get('token');
    return `${page.origin}/${token ? `?${new URLSearchParams({ token })}` : ''}`;
  } catch {
    return null;
  }
}

/**
 * Open the web viewer's page of `model` (the home's with none) in the person's browser. The server
 * opens it itself, from this computer (`POST /api/v1/local/browser/open`, the app's alone, naming the
 * document and never a URL), as a host may not follow a link to a loopback page (Codex does not);
 * where it cannot (no display, a remote shell), the launch's page goes through the host's open-link
 * request where it offers one, else as a plain link.
 */
async function openBrowserPage({ tunnel, bridge, model, page }: {
  tunnel: typeof fetch; bridge: Bridge; model: string | null; page: string;
}) {
  const response = await tunnel(`${TUNNEL_ORIGIN}/api/v1/local/browser/open`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ model }),
  }).catch(() => null);
  if (response?.ok) return;
  const plain = () => { window.open(page, '_blank', 'noopener,noreferrer'); };
  if (declaresOpenLinks(bridge.hostCapabilities)) await bridge.request('ui/open-link', { url: page }).catch(plain);
  else plain();
}

/** A URL's origin, or null for none or one that does not parse. */
function originOf(url: unknown): string | null {
  if (typeof url !== 'string' || !url) return null;
  try { return new URL(url).origin; } catch { return null; }
}

/**
 * One CAD view. Which page it shows comes from its launch and from what the agent or the user
 * opens next; nothing here asks where the view is.
 */
export default function App({ bridge, server, launch: initial }: { bridge: Bridge; server: Server; launch: Launch }) {
  const surface = initial.surface || initial.page;
  // The host's file handler shows the file it opened, and only that: what the agent shows goes to
  // its thread's tab, never here (the server refuses it too).
  const alone = surface === 'file';
  // A tab names itself.
  const view = useMemo(newViewId, []);
  const live = useMemo(createLiveRegistry, []);
  const tabStore = useMemo(() => createTabStore(memoryTabRecord()), []);
  const context = useHostContext(bridge);
  // The person's theme, from the app menu: System follows the host's; Light or Dark is theirs, over
  // it, for as long as this view is open (its tab store is the view's own).
  const tabSettings = useSyncExternalStore(tabStore.settings.subscribe, tabStore.settings.getSnapshot, tabStore.settings.getSnapshot);
  const preference = tabSettings.appearance;
  const colorScheme = preference === 'light' || preference === 'dark' ? preference : context.theme === 'dark' ? 'dark' : 'light';
  // After every host context too: the page's first theme is the host's (`main.tsx`), and a host
  // change of theme must not undo the person's.
  useEffect(() => {
    document.documentElement.classList.toggle('dark', colorScheme === 'dark');
    document.documentElement.style.colorScheme = colorScheme;
  }, [colorScheme, context]);
  const theme = useMemo(() => ({ preference, onPreferenceChange: (value: typeof preference) => tabStore.settings.update({ appearance: value }) }), [preference, tabStore]);
  const chat = useMemo(() => chatReach(bridge.hostCapabilities), [bridge]);
  const [showing, setShowing] = useState<Showing>({ launch: initial, sequence: 0 });
  // The server stopped answering (its process has gone), or answers refusing this view (what it said):
  // the view keeps its model, and says so.
  const [lost, setLost] = useState<boolean | string>(false);
  const shown = useRef<string | null>(null);
  // The pages the launches carried: the first one's, then each the agent's shows bring.
  const [pages, setPages] = useState<Pages>(() => withPage(new Map(), initial));
  // The document reads the view's launches carried, for whoever opens each document first (`host/launched.ts`).
  const launched = useMemo(() => { const reads = createLaunchedReads(); reads.add(initial); return reads; }, []);
  // The model the agent last showed here, until the view shows it (or anything after it): a capture
  // asked with the show, or right after it, is of that model, not of the one it is leaving.
  const asked = useRef<string | null>(null);
  // This view's one call to the server each second: what it shows, the agent's requests for it,
  // and what changed in what it watches (`host/sync.ts`).
  const sync = useMemo(() => createViewSync(server, { id: view, surface, model: () => shown.current }, {
    show: launch => {
      if (alone) return;
      asked.current = launch.model ? normalizePath(launch.model) : '';
      launched.add(launch);
      setPages(current => withPage(current, launch));
      setShowing(previous => ({ launch, sequence: previous.sequence + 1 }));
    },
    capture: async () => fitCapture(await captureSettled(live, () => asked.current ?? shown.current)),
    state: () => describeView(live.current(), shown.current),
    connection: (connected, refused) => setLost(connected ? false : refused || true),
  }), [server, view, surface, alone, live, launched]);
  const reporter = useMemo<ViewReporter>(() => ({
    showing(model) {
      shown.current = model;
      asked.current = null;
      sync.focus();
    },
  }), [sync]);
  // Everything else the view asks of the server travels as viewer requests over `cad_http`: its
  // model, the library, Open, Reveal and the person's settings. The client polls
  // nothing: the sync carries the engine's events of what the view watches (its documents' `watch`).
  const tunnel = useMemo(() => createTunnelFetch(server), [server]);
  // Its documents' changes come with the sync, their files are kept in the frame, and a launched document is opened with
  // the read its launch carried.
  const client = useMemo(() => createTunnelClient(tunnel, { pollIntervalMs: 0, events: sync, store: frameDocumentStore(), given: launched }),
    [tunnel, sync, launched]);
  useEffect(() => () => client.dispose(), [client]);

  useEffect(() => {
    const lifetime = new AbortController();
    sync.run(lifetime.signal);
    const stop = bridge.onTeardown(() => lifetime.abort());
    // The view a person last touched is the one the agent's tools mean: it says so on a sync now.
    let last = 0;
    const touched = () => {
      if (Date.now() - last < 2000) return;
      last = Date.now();
      sync.focus();
    };
    window.addEventListener('pointerdown', touched, true);
    window.addEventListener('focus', touched);
    return () => { lifetime.abort(); stop(); window.removeEventListener('pointerdown', touched, true); window.removeEventListener('focus', touched); };
  }, [bridge, sync]);

  // The usage stats text-to-cad sends (its telemetry), the same as the browser viewer's: nothing asks here (a
  // cad command says it once), and the app menu's switch changes it.
  // The person's language: inferred from the host's locale (its context's `locale`), else the frame's
  // browser languages, until they choose one in the app menu, which their settings keep for every CAD
  // view (`useLanguage`, the same as the browser viewer's).
  const { locale, language } = useLanguage(client.language, { preferred: [context.locale, ...(navigator.languages ?? [navigator.language])] });
  useEffect(() => { document.documentElement.lang = locale; }, [locale]);
  const { appSettings } = useAnalyticsConsent(client.consent, locale);
  // What's new, once after a release with notes is installed, never while the view says its server is gone.
  const whatsNew = useWhatsNew(client.whatsNew);
  // cad's own update, as the update button (`@cad/ui/update`), the same as the browser viewer's: the blue icon,
  // outermost in the navbar, while this install is behind, from what the launch carried (what the server last knew,
  // so the button draws with the card), read again when the person comes back to the card. A click updates;
  // meanwhile, and through an automatic update the card finds underway, the card asks where it is and says nothing
  // of the server's going while the release installs (the plugin's shim opens a new session with the server that
  // comes back); once a server of another release answers, the card loads that release's app in its own place (the
  // shell a host keeps: `host/shell.ts`'s `reload`), which says it is updated, once, and suggests restarting the
  // host app: it reads a release's skills only as a session starts. A card whose shell cannot load another app says
  // CAD was updated, as a card from another build does. A failure is the viewer's alert (`updater.alert`), from the
  // server's record; put away, it stays behind its icon in the navbar.
  const [followed] = useState(followedUpdate);
  useEffect(() => { forgetFollowedUpdate(); }, []);
  const [stale, setStale] = useState(false);
  const updateCalls = useMemo<UpdateCalls>(() => ({ read: () => client.serverInfo({ fresh: true }),
    start: () => client.startUpdate(), dismiss: at => client.dismissUpdate(at) }), [client]);
  const updater = useUpdate(updateCalls, { release: version, cadUpdate: initial.cadUpdate ?? null }, { followed, restartForSkills: true, notices: client.dismissedNotices,
    onRestarted: () => { if (!loadNextRelease(version)) setStale(true); } });
  const updating = updater.phase.phase !== 'idle';
  // The navbar's links: the same as every app's (Discord, GitHub and a new issue), followed through the
  // host (a frame cannot open one itself).
  const links = useMemo(() => viewerLinks({ version, build: BUILD, open: url => bridge.request('ui/open-link', { url }).then(() => {}) }),
    [bridge]);
  // The document's page in the browser, the file menu's Open in › Browser, where a launch carried a
  // page; never in the file handler, which shows its file alone.
  const browsable = !alone && pages.size > 0;
  // The engine's own HTTP origin, from a page the launches carried: what Copy link's address starts
  // with, never the tunnel's.
  const engineOrigin = useMemo(() => originOf(pages.values().next().value), [pages]);
  const openInBrowser = useMemo(() => browsable ? (model: string) => {
    const page = pageOf(pages, model);
    if (page) void openBrowserPage({ tunnel, bridge, model, page });
  } : undefined, [browsable, pages, tunnel, bridge]);
  const { launch } = showing;
  return <Frame context={context}
    overlay={stale ? <Banner message={translator(locale)('cad.updated.message')} />
      : lost && !updating ? <Banner message={typeof lost === 'string' ? lost : lostNotice(translator(locale), bridge.hostInfo.name)} /> : null}>
    <ModelView launch={launch} sequence={showing.sequence} alone={alone} bridge={bridge} client={client} tunnel={tunnel} launched={launched}
      tabStore={tabStore} live={live} links={links} appSettings={appSettings}
      whatsNew={!lost && !updating ? { entry: whatsNew.entry, onDismiss: whatsNew.dismiss } : undefined}
      update={updater.shown ? <UpdateButton state={updater.state} phase={updater.phase} onUpdate={updater.update} /> : null}
      alert={updater.alert}
      openInBrowser={openInBrowser} engineOrigin={engineOrigin ?? undefined}
      colorScheme={colorScheme} theme={theme} locale={locale} language={language} platform={initial.platform || 'darwin'} reporter={reporter} sync={sync} chat={chat} />
  </Frame>;
}
