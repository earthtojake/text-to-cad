import { useEffect, useMemo, useRef, useState } from 'react';
import type { CadClient, CadDocuments, Workspace } from '@cad/core/client';
import { unavailablePromptContext } from '@cad/core/prompt';
import { CadViewer, normalizePath, type CadViewerProps, type ViewerShown } from '@cad/ui/cad-viewer';
import { createMemoryHistory, sameStep, type HistoryPort, type NavigationTarget, type ViewerLinks, type ViewStep } from '@cad/ui/host';
import type { ShellHost, ViewerShell } from '@cad/ui/shell';
import type { TabStore } from '@cad/ui/tab-store';
import type { Bridge } from './host/bridge';
import { frameClipboard } from './host/clipboard';
import type { LiveRegistry } from './host/live';
import { createChatPromptContext, type ChatReach } from './host/prompt';
import { translator } from '@cad/ui/i18n';
import type { Launch } from './host/server';

const RECENTS = { view: 'recents' as const };

export interface ViewReporter {
  /** This view now shows `model` (its file's absolute path), or nothing. */
  showing(model: string | null): void;
}

/**
 * Where a launch shows the view: its document, by its id -- the one its read carries, else the one the engine answers
 * for the file it names (`documents.open`, its read kept for the view's own open) -- or the home. Only a file the engine
 * has no document for is named by its path, so the view says it is not there.
 */
const knownStep = (launch: Launch): ViewStep | null => (launch.document?.id ? { document: launch.document.id, place: RECENTS }
  : !launch.model ? { document: '', place: RECENTS } : null);
async function launchedStep(launch: Launch, documents: CadDocuments): Promise<ViewStep> {
  const known = knownStep(launch);
  if (known) return known;
  try {
    return { document: (await documents.open(normalizePath(launch.model!), { keep: true })).id, place: RECENTS };
  } catch {
    return { document: normalizePath(launch.model!), place: RECENTS };
  }
}

/**
 * One view: the shared viewer over this host — the model a launch names, or with none, the home — under the navbar: its
 * logo (the way home: a button, as a page in an app's frame has no address), the panel's toggle, Back and Forward,
 * the file's name and menus (its ⋯: Copy path, and Open in › Browser and the file manager), and at the right the
 * host's Full size. The links (GitHub, Discord, Send feedback) and Settings (Language, Telemetry, Theme) are the foot of
 * the sidebar, on the home and over a document. A view shows what is opened in place, and adds what it shows to the
 * home's Recents. A page in an app's frame has no address of its own: its history is the view's own, in memory
 * (`createMemoryHistory`), a step each document and each place on the home the person went to, the agent's shows
 * among them; and a document's Open in browser is its page in the web viewer. Everything differs by data -- what a
 * Quick Edit can do in the chat, whether the view has a home -- never by where the view is.
 *
 * Codex's file handler (`surface: file`, `alone`) shows its file alone, under the same navbar: the host's own file
 * tree is its navigation, so it has no home, no explorer and no Back or Forward, and no Open in › Browser; its navbar
 * holds the logo, which opens the app's menu there (a view with no home has no foot in its panel), the panel's toggle,
 * the file's name, its ⋯ and Full size where the host offers it.
 */
export default function ModelView({ launch, sequence, alone = false, bridge, client, workspace, shellHost, shell, tabStore, live, links, colorScheme, locale,
  platform, reporter, chat, openInBrowser }: {
  launch: Launch; sequence: number; bridge: Bridge; tabStore: TabStore; live: LiveRegistry; links: ViewerLinks;
  /** The view shows the one file its host opened, and nothing else (Codex's file handler): no home, no history, no link to another file. */
  alone?: boolean;
  /** The view's documents, over `cad_http`. */
  client: CadClient;
  /** The engine's workspace, over `cad_http`: the home, the settings, the engine. */
  workspace: Workspace;
  /** The host's ports the engine answers (the shared shell's): file actions, usage, the Quick Edit folders. */
  shellHost: ShellHost;
  /** What the shared shell shows in the viewer: the app menu's settings, the update's button and card, What's new. */
  shell: ViewerShell;
  colorScheme: 'light' | 'dark'; platform: string; reporter: ViewReporter;
  /** The language the view reads in. */
  locale?: string;
  /** What the chat takes from a Quick Edit: context for the next message, a message now, or neither (Copy Prompt alone). */
  chat: ChatReach;
  /**
   * Open a document's page (by its id) in the person's browser, where a launch carried a page: the file menu's Open in ›
   * Browser (`fileActions.perform.browser`). Never in the file handler.
   */
  openInBrowser?: (document: string) => void;
}) {
  // The view's own history, as a browser keeps a tab's: what it showed -- documents, by their ids, and the home at
  // each place the person went to on it -- the agent's shows and the person's own moves alike.
  // Made once the launch's step is known (at once where its launch carried its read, or names no document): the view
  // shows nothing before.
  const held = useRef<HistoryPort | null>(null);
  const [, setStarted] = useState(false);
  if (!held.current) { const known = knownStep(launch); if (known) held.current = createMemoryHistory(known); }
  // The agent's show of a document is a step in the view's history, as a person's is; a show of what is on screen adds
  // none. Its step is known once the document's id is; a later show before it is known goes in its place.
  const first = useRef(true);
  useEffect(() => {
    const started = first.current;
    first.current = false;
    if (started && held.current) return undefined;
    let current = true;
    void launchedStep(launch, client.documents).then(next => {
      if (!current) return;
      if (!held.current) { held.current = createMemoryHistory(next); setStarted(true); }
      else if (!sameStep(held.current.current(), next)) held.current.go(next);
    });
    return () => { current = false; };
  }, [launch, sequence]);
  const history = held.current;
  // What the chat's port says to the person, in the view's language as it is when it speaks.
  const sayRef = useRef(translator(locale));
  sayRef.current = translator(locale);
  const chatContext = useMemo(() => chat.queue || chat.send
    ? createChatPromptContext(bridge, { reach: chat, t: (key, params) => sayRef.current(key, params) }) : null,
    [chat.queue, chat.send, bridge]);
  useEffect(() => () => chatContext?.dispose(), [chatContext]);
  const promptContext = chatContext ?? unavailablePromptContext;
  // The file menu, with the document's page in the browser (Open in › Browser) in a view with a home.
  const fileActions = useMemo(() => (!alone && openInBrowser
    ? { ...shellHost.fileActions, perform: { ...shellHost.fileActions.perform, browser: (entry: { path: string; id?: string }) => openInBrowser(entry.id ?? entry.path) } }
    : shellHost.fileActions), [shellHost.fileActions, alone, openInBrowser]);
  // A page in an app's frame has no address. Where a launch carried a page, a document opens beside the view in the
  // person's browser, its page in the web viewer (Open in browser); the server opens that page by the document's name
  // and nothing else, so a place on the home is not offered.
  const navigation = useMemo(() => (!alone && openInBrowser ? { openBeside: { kind: 'browser' as const, places: false,
    open: (target: NavigationTarget) => { if ('document' in target) openInBrowser(target.document); } } } : undefined), [alone, openInBrowser]);
  const host = useMemo<CadViewerProps['host']>(() => ({
    ...shellHost, fileActions, clipboard: frameClipboard, promptContext, links, ...(navigation ? { navigation } : {}),
    environment: { colorScheme, locale, platform },
  }), [shellHost, fileActions, promptContext, links, navigation, colorScheme, locale, platform]);
  // What the view shows, for the agent: a document's file, or nothing.
  const onShown = useMemo(() => (shown: ViewerShown) => reporter.showing('document' in shown ? shown.document.local?.path ?? shown.document.id : null),
    [reporter]);
  useEffect(() => history?.subscribe(() => { if (!history.current().document) reporter.showing(null); }), [history, reporter]);

  // Every view is under the navbar, the file handler's too: it carries the host's controls and the panels' toggles.
  if (!history) return null;
  return <CadViewer client={client} workspace={workspace} home={!alone} history={history} host={host} tabStore={tabStore} live={live}
    onShown={onShown} shell={shell} />;
}
