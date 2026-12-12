import { useMemo, useSyncExternalStore } from 'react';
import { isEngineRefused, type ViewportBackground } from '@cad/core/client';
import { FileViewer } from '@cad/ui/file-viewer';
import { LoadingStep, ViewerLoadingOverlay } from '@cad/ui/file-viewer/presentation';
import { LibraryFrame } from '@cad/ui/library';
import { EmptyState } from '@cad/ui/navigation';
import { I18nProvider, resolveLocale, translateIn } from '@cad/ui/i18n';
import type { TabStore } from '@cad/ui/tab-store';
import { useAppearance } from '@cad/ui/shell';
import { pageAddress, readDocumentId } from './client/workbench/fileParam.js';
import { useSystemScheme } from './App';
import { LinkReplaced } from './LinkReplaced';
import { useViewerLinks } from './host/viewerLinks.js';

// While the page asks the server what it is (`main.tsx`), its own files are not known: a source whose every question
// never answers keeps the file viewer in its opening phase, and asks the server nothing. The page has Copy link, as the
// app's does, so the navbar draws the ⋯ where the app draws it.
const PENDING = () => new Promise<never>(() => {});
const PENDING_FILES = { id: 'starting', stat: PENDING };
const NOTHING = () => {};
// The home's own address, as the app gives it (`App.tsx`): the navbar's logo is the link it will be.
const hrefOf = (target: { home?: { view: string } }) => ('home' in target && target.home ? pageAddress({ place: target.home as never }) : null);
const FILE_ACTIONS = { perform: { 'copy-link': NOTHING } };

/**
 * What the page shows while it asks the server what it is, and if the server does not answer (one that answers and
 * refuses the page's token: its link was replaced, `LinkReplaced`). Asking, it is the app's
 * own frame as the app's first frame draws it — the real file viewer (`FileViewer`), in its opening phase: the navbar
 * at its height with its border, the logo first (the link home it will be), the panel's toggle where it will be, the name's
 * place empty and the ⋯ beside it, and at its right end Donate, Discord and the Settings cog where the app has them; for a document's page the panel's stand-in, open where the file's kept choice and the page's
 * width say, and the loading indicator centred under the navbar on the person's viewport Background (System, the
 * app's theme, until their settings are read) — so nothing appears or moves as the app takes over. The home's address gets the home's navbar (the logo and the sidebar's toggle where
 * the home's are) over the home's own frame (`LibraryFrame`): its sidebar open or shut and as wide as the tab's kept
 * choice and the page's width say, placeholder rows where its places will be, beside the page's
 * background with the one indicator. It is inert (nothing in it can be pressed yet) and asks nothing: what it
 * reads is the URL, this build's links, this tab's store and, once the engine answers, the person's Background. No
 * word it shows depends on the person's language, which comes with the server's description: its words are aria labels and the loading line the page showed before it.
 */
export function StartingView({ error, tabStore, background = null }: { error?: Error; tabStore: TabStore; background?: ViewportBackground | null }) {
  // Before the server answers there is no kept choice to read: the browser's language.
  const locale = resolveLocale(navigator.languages ?? [navigator.language]);
  const record = useSyncExternalStore(tabStore.subscribe, tabStore.getSnapshot, tabStore.getSnapshot);
  // The tab's appearance, which a System Background follows.
  const { scheme } = useAppearance(tabStore, useSystemScheme());
  const file = useMemo(() => readDocumentId(), []);
  // The app's links, which are this build's (no request): the navbar draws its logo where the app's does.
  const links = useViewerLinks();
  const host = useMemo(() => ({ background: { value: background ?? 'system', onChange: NOTHING }, files: PENDING_FILES,
    navigation: { openFile: NOTHING, home: NOTHING, hrefOf }, fileActions: FILE_ACTIONS, links, environment: { locale, colorScheme: scheme } }),
  [background, scheme, locale, links]);
  const presentation = useMemo(() => ({
    // A document's: the cover the app's opening phase draws, on the person's viewport Background.
    loading: <div className="relative h-full"><ViewerLoadingOverlay viewerLoading /></div>,
    // The home's: its frame as the library draws it (the sidebar's stand-in, which says its toggle to the navbar), on
    // the page's own background, and the one indicator in the app's theme where the place will be.
    home: <div className="cad-library flex size-full flex-col bg-background text-ui" data-starting-home="">
      <LibraryFrame places={null} panel={record.settings.library.panel ?? null}>
        <div className="flex min-w-0 flex-1 items-center justify-center px-4"><LoadingStep label={translateIn(locale, 'loading.preparingView')} /></div>
      </LibraryFrame></div>,
  }), [record.settings.library.panel, locale]);
  if (error) return <I18nProvider locale={locale}><div className="fixed inset-0 overflow-hidden bg-background">{isEngineRefused(error)
    ? <LinkReplaced locale={locale} />
    : <EmptyState title={translateIn(locale, 'app.start.notAnswering')} description={error.message} />}</div></I18nProvider>;
  return <div className="fixed inset-0 flex flex-col overflow-hidden" inert data-starting-view="">
    <div className="isolate min-h-0 flex-1">
      <FileViewer file={file} name="" host={host as never} renderers={[]} state={{ renderers: record.files }} onStateChange={NOTHING}
        presentation={presentation} />
    </div>
  </div>;
}
