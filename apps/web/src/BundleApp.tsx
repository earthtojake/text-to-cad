import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { CadViewer, fileLabel, type CadViewerProps } from '@cad/ui/cad-viewer';
import { createLiveRegistry, createMemoryHistory, type PromptSubject } from '@cad/ui/host';
import { useAppearance } from '@cad/ui/shell';
import type { TabStore } from '@cad/ui/tab-store';
import type { CadFilesClient, HostedClient, NavigationGizmo, ViewportBackground } from '@cad/core/client';
import { english, translator, useLanguage } from '@cad/ui/i18n';
import { browserClipboardSupportsImages, pageClipboard } from './host/clipboard';
import { createWebPromptContext } from './host/promptContext';
import { browserLanguage } from './host/browserLanguage.js';
import { useViewerLinks } from './host/viewerLinks.js';
import { createBrowserDownloads } from './host/downloads';
import { keyboardPlatform, useSystemScheme } from './App';


/**
 * The viewer's page over one document read from its files, a share's (`main.tsx`'s `/<id>`, or a hosted service's
 * `/s/<id>`; a hosted document of the account's own is `HostedApp`'s): that document and nothing else, read from its files alone with no engine behind the page. It is the shared
 * viewer with no library (no home, no Recents, no explorer, no link to another file) and only the host's
 * ports that need no engine: the browser's own clipboard (Quick Edit's Copy, a picture's copy), this build's links, the tab's appearance and
 * the person's language, kept in this browser (`host/browserLanguage.js`); Display's person-wide rows (the Background,
 * the corner's Navigation, Show grid) at their defaults, a change kept for the page alone, as there is no engine to keep it. Everything the engine answered
 * is left out where the viewer reads it: its document has no parameters to preview (a model's are read only), no
 * exports but a kernel document's, which the view core makes in the page (STEP, STL, 3MF, GLB and the file), and
 * changes only where a hosted document's page follows its revisions (the client's own), and the host no file actions, no folders to name files
 * from, no Telemetry and no What's new. A Quick Edit carries its snapshot packet as on any page (the page makes it). A
 * prompt from the page names the document by the share's link, not as the view does (`promptSubject`): the host's.
 * A hosted service's share wears the service's mark as its navbar's logo (`mark`). The document's ⋯ offers a file document's files, the share's zip of the file and its assets (`sharedFiles`), where the
 * page is a share's; a kernel document's file is offered by its exports as it is.
 */
export default function BundleApp({ client, tabStore, language: chosenLanguage = null, promptSubject, sharedFiles, mark }: { client: CadFilesClient | HostedClient; tabStore: TabStore;
  language?: string | null; promptSubject: PromptSubject; sharedFiles?: { url: string }; mark?: string }) {
  // Its one document, and nowhere else to go: a history of one step.
  const history = useMemo(() => createMemoryHistory({ document: client.file, place: { view: 'recents' } }), [client]);
  const live = useMemo(() => createLiveRegistry(), []);
  const name = client.document.name;
  useEffect(() => { document.title = fileLabel(name) || 'text-to-cad'; }, [name]);
  const { shell, host: pageHost } = usePageShell(tabStore, chosenLanguage);
  // A document's exports are made in the page (its document's `exports`), and saved as any download.
  const exported = Boolean(client.document.exports);
  const downloads = useMemo(() => (exported ? createBrowserDownloads() : undefined), [exported]);
  const host = useMemo<CadViewerProps['host']>(() => ({
    ...pageHost, promptSubject, ...(mark ? { mark } : {}), ...(exported ? {} : { sharedFiles }), ...(downloads ? { downloads } : {}),
  }), [pageHost, promptSubject, mark, exported, sharedFiles, downloads]);
  return <div className="fixed inset-0 flex flex-col overflow-hidden">
    <div className="isolate min-h-0 flex-1">
      <CadViewer client={client} history={history} host={host} tabStore={tabStore} live={live} shell={shell} />
    </div></div>;
}

/**
 * What every page with no engine behind it has alike (a share's, a hosted service's): the browser's own clipboard and
 * Quick Edit's, this build's links, the tab's appearance, the person's language, kept in this browser
 * (`host/browserLanguage.js`), and Display's person-wide rows at their defaults, a change kept for the page alone. The
 * shell the viewer is drawn in, and the host's ports of them.
 */
export function usePageShell(tabStore: TabStore, chosenLanguage: string | null = null) {
  const sayRef = useRef<(key: string, params?: Record<string, unknown>) => string>(english);
  const promptContext = useMemo(() => createWebPromptContext(pageClipboard, browserClipboardSupportsImages(),
    (key, params) => sayRef.current(key, params)), []);
  const links = useViewerLinks();
  const { colorScheme, scheme } = useAppearance(tabStore, useSystemScheme());
  const kept = useMemo(() => browserLanguage(), []);
  const [choice, setChoice] = useState(() => kept.read());
  const choose = useCallback((locale: string | null) => { kept.write(locale); setChoice(locale); }, [kept]);
  const { locale, language } = useLanguage(choice, choose, { preferred: navigator.languages ?? [navigator.language], initial: chosenLanguage });
  useEffect(() => { document.documentElement.lang = locale; }, [locale]);
  sayRef.current = translator(locale);
  const [background, setBackground] = useState<ViewportBackground>('system');
  const [gizmo, setGizmo] = useState<NavigationGizmo>('axes');
  const [grid, setGrid] = useState(true);
  const display = useMemo(() => ({ background: { value: background, onChange: setBackground }, navigation: { value: gizmo, onChange: setGizmo },
    grid: { value: grid, onChange: setGrid } }), [background, gizmo, grid]);
  const shell = useMemo(() => ({ colorScheme, language, display }), [colorScheme, language, display]);
  const host = useMemo<CadViewerProps['host']>(() => ({
    clipboard: pageClipboard, promptContext, links, environment: { colorScheme: scheme, locale, platform: keyboardPlatform() },
  }), [promptContext, links, scheme, locale]);
  return { shell, host, locale };
}
