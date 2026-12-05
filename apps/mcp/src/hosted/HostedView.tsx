import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createViewCoreAt, openHosted, type HostedAddress, type HostedClient, type HostedVisibility, type NavigationGizmo,
  type ViewportBackground } from '@cad/core/client';
import { unavailablePromptContext } from '@cad/core/prompt';
import { CadViewer, type CadViewerProps } from '@cad/ui/cad-viewer';
import { createLiveRegistry, createMemoryHistory } from '@cad/ui/host';
import { translator, useLanguage } from '@cad/ui/i18n';
import { viewerLinks } from '@cad/ui/links';
import { useAppearance } from '@cad/ui/shell';
import { createTabStore, memoryTabRecord } from '@cad/ui/tab-store';
import { version } from '../../package.json';
import { useHostContext } from '../App';
import type { Bridge } from '../host/bridge';
import { declaresOpenLinks } from '../host/channel';
import { frameClipboard } from '../host/clipboard';
import { frameDocumentStore } from '../host/files';
import { hostDisplayName } from '../host/hostName';
import { createChatPromptContext, chatReach } from '../host/prompt';
import type { Server } from '../host/server';
import { createTunnelFetch, TUNNEL_ORIGIN } from '../host/tunnel';
import Notice, { Banner } from '../Notice';
import { addressOf } from './launch';
import { tunnelHostedService } from './service';
import { createHostedSync } from './sync';

const newViewId = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
const keyboardPlatform = () => /Mac|iPhone|iPad/.test(navigator.platform) ? 'darwin' : /Win/.test(navigator.platform) ? 'win32' : 'linux';
// The document's page asks after its next revision only when the sync says there is one (`nudge`), never on a timer.
const NEVER = 2 ** 31 - 1;

/**
 * Whether the view is seen, as `openHosted` asks before it asks after a document's next revision: the frame's own
 * visibility, and `nudge`, which tells it the view was seen again, so it asks now. The sync nudges it when a
 * document's revision moves on.
 */
function syncedVisibility(): HostedVisibility & { nudge(): void } {
  const listeners = new Set<() => void>();
  return {
    visible: () => globalThis.document?.visibilityState !== 'hidden',
    onChange(listener) {
      listeners.add(listener);
      globalThis.document?.addEventListener('visibilitychange', listener);
      return () => { listeners.delete(listener); globalThis.document?.removeEventListener('visibilitychange', listener); };
    },
    nudge() { for (const listener of [...listeners]) listener(); },
  };
}

type Opened = { address: HostedAddress; link: string; client: HostedClient } | { address: HostedAddress; link: string; error: string };

/**
 * The CAD app's view on the hosted service's MCP server: the shared viewer over one document of the account or one
 * share, as the web viewer's page of it shows it (`apps/web`'s `BundleApp`), read through the MCP server (`cad_http`:
 * `service.ts`) and opened by `@cad/core`'s `openHosted`, its view core's module read the same way and kept in the
 * frame. It syncs once a second (`cad_sync`: `sync.ts`): the agent's `cad_show` switches it to another document, and a
 * new revision of the one on screen (a build) is read behind it and replaces it when drawn. A page in an app's frame
 * has no address: its history is one step, and Open in browser is the document's page, through the host.
 */
export default function HostedView({ bridge, server, address: initial, link: initialLink }: {
  bridge: Bridge; server: Server; address: HostedAddress; link: string;
}) {
  const context = useHostContext(bridge);
  const view = useMemo(newViewId, []);
  const tunnel = useMemo(() => createTunnelFetch(server), [server]);
  const store = useMemo(() => frameDocumentStore(), []);
  const visibility = useMemo(syncedVisibility, []);
  const [shown, setShown] = useState<{ address: HostedAddress; link: string }>({ address: initial, link: initialLink });
  const [opened, setOpened] = useState<Opened | null>(null);
  const [lost, setLost] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const current = useRef<Opened | null>(null);
  current.current = opened;

  // The document shown, opened; another shown in its place closes it.
  useEffect(() => {
    const controller = new AbortController();
    let client: HostedClient | null = null;
    setOpened(null);
    const viewCore = () => createViewCoreAt({ origin: TUNNEL_ORIGIN, fetch: tunnel, keep: true });
    openHosted(shown.address, tunnelHostedService(shown.address, tunnel), { signal: controller.signal, visibility, every: NEVER,
      store, viewCore, release: version }).then(made => {
      client = made;
      if (controller.signal.aborted) { made.dispose(); return; }
      setOpened({ ...shown, client: made });
    }, error => {
      if (!controller.signal.aborted) setOpened({ ...shown, error: error instanceof Error ? error.message : String(error) });
    });
    return () => { controller.abort(); client?.dispose(); };
  }, [shown, tunnel, store, visibility, attempt]);

  // The view's sync: the agent's shows, and the revisions of the document it follows.
  const nudged = useRef<string | null>(null);
  const sync = useMemo(() => createHostedSync(bridge, view, {
    document: () => shownRef.current.address.id,
    watch: () => (shownRef.current.address.kind === 'document' ? [shownRef.current.address.id] : []),
  }, {
    show(asked) {
      const address = addressOf(asked.link);
      if (address) setShown({ address, link: asked.link });
    },
    revisions(revisions) {
      const now = current.current;
      if (!now || !('client' in now) || now.address.kind !== 'document') return;
      const said = revisions[now.address.id];
      // Gone (deleted, or no longer the account's) or moved on: asked once for each news.
      const news = said === undefined ? 'gone' : String(said);
      if (news === now.client.revision) { nudged.current = null; return; }
      if (nudged.current === news) return;
      nudged.current = news;
      visibility.nudge();
    },
    connection: connected => setLost(!connected),
  }), [bridge, view, visibility]);
  const shownRef = useRef(shown);
  shownRef.current = shown;
  useEffect(() => { sync.now(); }, [shown, sync]);
  useEffect(() => {
    const lifetime = new AbortController();
    void sync.run(lifetime.signal);
    const stop = bridge.onTeardown(() => lifetime.abort());
    return () => { lifetime.abort(); stop(); };
  }, [bridge, sync]);

  const tabStore = useMemo(() => createTabStore(memoryTabRecord()), []);
  const live = useMemo(createLiveRegistry, []);
  const { colorScheme, scheme } = useAppearance(tabStore, context.theme === 'dark' ? 'dark' : 'light');
  const [choice, setChoice] = useState<string | null>(null);
  const choose = useCallback((locale: string | null) => setChoice(locale), []);
  const { locale, language } = useLanguage(choice, choose, { preferred: [context.locale, ...(navigator.languages ?? [navigator.language])] });
  useEffect(() => { document.documentElement.lang = locale; }, [locale]);
  const sayRef = useRef(translator(locale));
  sayRef.current = translator(locale);
  const chat = useMemo(() => chatReach(bridge.hostCapabilities), [bridge]);
  const chatContext = useMemo(() => createChatPromptContext(bridge, { reach: chat, t: (key, params) => sayRef.current(key, params) }),
    [bridge, chat]);
  useEffect(() => () => chatContext.dispose(), [chatContext]);
  const [background, setBackground] = useState<ViewportBackground>('system');
  const [gizmo, setGizmo] = useState<NavigationGizmo>('axes');
  const [grid, setGrid] = useState(true);
  const display = useMemo(() => ({ background: { value: background, onChange: setBackground }, navigation: { value: gizmo, onChange: setGizmo },
    grid: { value: grid, onChange: setGrid } }), [background, gizmo, grid]);
  const shell = useMemo(() => ({ colorScheme, language, display }), [colorScheme, language, display]);
  const openLink = useCallback((url: string) => {
    const plain = () => { window.open(url, '_blank', 'noopener,noreferrer'); };
    if (declaresOpenLinks(bridge.hostCapabilities)) void bridge.request('ui/open-link', { url }).catch(plain); else plain();
  }, [bridge]);
  const links = useMemo(() => viewerLinks({ version, open: url => bridge.request('ui/open-link', { url }).then(() => {}) }), [bridge]);
  const link = opened?.link ?? shown.link;
  const host = useMemo<CadViewerProps['host']>(() => ({
    clipboard: frameClipboard, promptContext: chatContext ?? unavailablePromptContext, links,
    // A prompt names the model by its page's link, which the agent's tools take as its source.
    promptSubject: { resource: { kind: 'url', url: link } },
    navigation: { openBeside: { kind: 'browser', places: false, open: () => openLink(link) } },
    environment: { colorScheme: scheme, locale, platform: keyboardPlatform() },
  }), [chatContext, links, link, openLink, scheme, locale]);

  const insets = context.safeAreaInsets || {};
  const t = translator(locale);
  let body;
  if (!opened) body = <div aria-hidden="true" data-boot-navbar="" />;
  else if ('error' in opened) {
    body = <Notice title={t('cad.couldNotOpenTitle')} message={opened.error} details={opened.link} t={t} />;
  } else {
    body = <Opened key={opened.client.file + opened.address.id} client={opened.client} host={host} tabStore={tabStore} live={live} shell={shell} />;
  }
  return <div className="flex h-svh flex-col overflow-hidden" style={{ paddingTop: insets.top || 0, paddingRight: insets.right || 0, paddingLeft: insets.left || 0 }}>
    <div className="relative isolate min-h-0 flex-1">
      {body}
      {lost ? <Banner message={t('cad.lost.tabs', { host: hostDisplayName(bridge.hostInfo.name) ?? t('cad.lost.thisApp') })} /> : null}
      {opened && 'error' in opened ? <button type="button" className="sr-only" onClick={() => setAttempt(value => value + 1)}>retry</button> : null}
    </div>
  </div>;
}

function Opened({ client, host, tabStore, live, shell }: { client: HostedClient; host: CadViewerProps['host'];
  tabStore: CadViewerProps['tabStore']; live: CadViewerProps['live']; shell: CadViewerProps['shell'] }) {
  // Its one document, and nowhere else to go: a history of one step.
  const history = useMemo(() => createMemoryHistory({ document: client.file, place: { view: 'recents' } }), [client]);
  return <CadViewer client={client} history={history} host={host} tabStore={tabStore} live={live} shell={shell} />;
}
