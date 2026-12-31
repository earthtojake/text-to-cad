import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';
import { ExportControls } from '../export/ExportControls.js';
import type { CadWorkspaceService } from '@cad/core/client';
import { FileViewer } from '../file-viewer/FileViewer.js';
import { ViewerLoadingOverlay } from '../file-viewer/presentation.js';
import { EmptyState, StatusAction } from '../file-viewer/navigation/index.js';
import type { AppSetting, ColorSchemeSetting, HostAlert, LanguageSetting, ViewerHistory } from '../file-viewer/types.js';
import { I18nProvider, translator } from '../i18n/index.js';
import type { ViewerHost } from '../host/types.js';
import type { LiveRegistry } from '../host/liveRegistry.js';
import { ModelLibrary, type LibraryModel, type ModelLibrarySource } from '../library/ModelLibrary.js';
import { useModelThumbnail } from '../library/thumbnails.js';
import { OffscreenPicture, cadRenderers, type ModelPictureSource } from './OffscreenPicture.js';
import type { LibraryLayout } from '../tab-store/tabRecord.js';
import type { TabStore } from '../tab-store/tabStore.js';
import { useTabViewerState } from '../tab-store/useTabViewerState.js';
import { normalizePath } from './catalog.js';
import { isDocumentId } from '@cad/core/lib/cadRefs.js';
import { MissingCadFile } from './MissingCadFile.js';
import { ControlUsageProvider } from '../usage/controls.js';
import { WhatsNewDialog } from '../whats-new/WhatsNewDialog.js';
import { ViewCaptureContext } from '../feedback/screenshots.js';
import { ConsentCard } from '../consent/ConsentCard.js';
import { useFollow } from '../file-viewer/navigation/NavbarLinks.jsx';
import { hostAlertSlot } from './hostAlert.js';
import { useNavigationGizmo, useShowGrid, useShownButton } from '../renderers/kit/camera/useNavigationGizmo.js';

// A STEP: read by the engine, at a length its size decides (the home's pictures ask first, as
// they do for a model's document, by its id).
const STEP_FILE = /\.(?:step|stp)$/i;
// The title of a model's document the engine does not hold, by the state it names (any other: not held).
const NOT_HELD_TITLES: Record<string, string> = { unsaved: "file.notSaved", detached: "file.detached" };

export interface CadViewerProps<Model extends LibraryModel = LibraryModel> {
  /** The CAD client: the catalog of the files on screen, and every document's resources. */
  client: CadWorkspaceService;
  /**
   * The host's ports: its files (`createCadFileSource`), clipboard, prompt destination, file
   * actions, links and environment. Navigation is this component's: it shows a file through `onShow`.
   */
  host: Omit<ViewerHost, 'navigation'>;
  /**
   * The tab's one store: the renderers' preferences, the viewer's state, the home's layout, and the
   * view of the file on screen, the only file view the tab keeps: leaving a file sets its view aside
   * for the page, which gives it back as the file is shown again.
   */
  tabStore: TabStore;
  /** The host's handle on the mounted view: its agent reads it, and the library's pictures come through it. */
  live: LiveRegistry;
  /** The file on screen, by its absolute path, or a document the engine holds by its id alone (a model's); `''` is none: the home. */
  file: string;
  /**
   * The name of the document `file` names, where the host knows it before the catalog has it (the
   * library's card it was opened from, a document shown before): the navbar's name until the
   * catalog's row names it. Without either, a document named by its id has its name's place empty.
   */
  name?: string;
  /** Show another file (absolute), or the home (`''`). */
  onShow(file: string): void;
  /**
   * The home's own address, where it has one (the web page's `/`): the navbar's logo, Home, is then a real link, so
   * ⌘ or Ctrl and a click open the home in a new tab. Without it the logo is a button.
   */
  homeHref?: string;
  /**
   * The file on screen once the catalog has it, or null (the home, or a file still resolving or
   * missing), and its document's id: what the host names it by (`/<id>`).
   */
  onShown?(file: string | null, id: string | null): void;
  /**
   * The home's library: the models opened before, to open again. A host with one shows it
   * wherever no file is open, and the navbar's logo leads to it from a file. Without one (a host
   * whose own navigation shows one file, as a file handler does) a view has a file and nothing else:
   * no home (the navbar's logo opens Settings) and no link to another file.
   */
  library?: ModelLibrarySource<Model>;
  /**
   * Keep the library's picture of a model: the file on screen once it has settled, and on the home a
   * card's.
   */
  onThumbnail?(png: Blob, file: string): Promise<unknown>;
  /** The person's colour scheme, Settings' Theme over every file and on the home. */
  colorScheme?: ColorSchemeSetting;
  /**
   * The person's language, Settings' Language over every file and on the home: Automatic
   * (what the context infers) or one they chose. The language in force is the host's `environment.locale`.
   */
  language?: LanguageSetting;
  /** The host's on/off settings, Settings' Privacy over every file and on the home (analytics). */
  appSettings?: readonly AppSetting[];
  /** The host's notice: a file's viewport, top-right, once the file is on screen; never the home. */
  notice?: ReactNode;
  /**
   * The view's own history, where the host keeps one rather than a browser (the CAD app's views):
   * Back and Forward in the navbar after its logo, over every file and on the home.
   */
  history?: ViewerHistory;
  /**
   * The host's Full size button, where it shows the view small (inline in a conversation) and can
   * show it full size: the navbar's host action, at its right end, over every file
   * and on the home. (A host's way to open what
   * is shown in a page of its own, the CAD app's browser page, is a file action, `fileActions.perform.browser`:
   * the file menu's Open in › Browser.)
   */
  fullSize?: ReactNode;
  /**
   * The host's update button (`@cad/ui/update`'s `UpdateButton`), while its install is behind or an update is
   * underway: the navbar's last control, outermost, after the host's actions, over every file and
   * over the home.
   */
  update?: ReactNode;
  /**
   * The host's own alert (`@cad/ui/update`'s `useUpdate`: a failed update of cad), in the viewer's alert card, the one
   * every error is said in, wherever the navbar is: over every file -- after the file's own card, which wins -- and
   * over the home, centred over what is under the navbar. Its X or Escape puts it away (`onDismiss`), behind its
   * icon among the navbar's right-hand controls (`onReopen`); Retry is `onRetry`.
   */
  alert?: HostAlert | null;
  /**
   * What's new (`@cad/ui/whats-new`'s `useWhatsNew`): the release whose notes to show, once something
   * is on screen -- the home, or a file's view, never its loading page -- and how they are dismissed.
   * A host leaves it out where a dialog has no room, or while a notice of its own covers the view.
   */
  whatsNew?: { entry: string | null; onDismiss(): void };
  /**
   * The telemetry question (`@cad/ui/consent`'s `useAnalyticsConsent`, its `ask`): a card, top-right under the navbar
   * and over every layer of the view, on the home and over a file alike, while `open` (nobody has answered). Allow is
   * a yes; No thanks and its X are a no. `policy` is the privacy policy's address, followed the host's way (`links`).
   */
  consent?: { open: boolean; policy?: string; onAnswer(share: boolean): void };
  onError?(error: Error): void;
}

const reportError = (error: Error) => console.error(error);

/**
 * The viewer every app shows: the shared FileViewer over one file at a time, by absolute path,
 * with its seven renderers (an engine document, which a STEP opens as; DXF; a KiCad board; a KiCad schematic; GLB; STL/3MF;
 * URDF/SRDF), the host's home (the model
 * library) wherever no file is open, and the standard loading and "File does not exist" pages. It
 * follows the catalog of the file on screen and refreshes it when the page is focused or shown
 * again. It keeps a picture of each model it shows for the library (`onThumbnail`), and on the home
 * draws one for a card that has none or an old one: out of sight, with its own client, one model at a
 * time, and only a model whose display is already built — the home never starts a build. It never
 * navigates: showing a file, or the home, is the host's `onShow`.
 */
export function CadViewer<Model extends LibraryModel = LibraryModel>({ client, host, tabStore, live, file, name, onShow, homeHref, onShown,
  library, onThumbnail, colorScheme, language, appSettings, notice, fullSize, update, alert = null, history, whatsNew, consent, onError = reportError }: CadViewerProps<Model>) {
  // The language the host names: the pages drawn here (the home, a file that will not open) read in it.
  const locale = host.environment.locale;
  const t = translator(locale);
  const preferences = tabStore.settings;
  // One viewer renderer per file family, sharing one client and the tab's preferences; each
  // lazy-loads only its own code.
  const renderers = useMemo(() => cadRenderers(client, preferences, live.binding), [client, preferences, live]);
  const catalog = useSyncExternalStore(client.subscribe, client.getSnapshot, client.getSnapshot);
  const settings = useSyncExternalStore(preferences.subscribe, preferences.getSnapshot, preferences.getSnapshot);
  const { state, onStateChange } = useTabViewerState(tabStore);
  const path = normalizePath(file);
  const latest = useRef({ onShow, onShown, onThumbnail, path, shown: null as string | null });
  latest.current = { onShow, onShown, onThumbnail, path, shown: latest.current.shown };

  // The file on screen once the catalog has it: its row joined by the document's id, so a symlink and
  // its target, or two spellings of one path, are one row (`client.entryOf`).
  const entry = path ? (client.entryOf ? client.entryOf(path) : catalog.entries.find(item => normalizePath(item.file) === path) ?? null) : null;
  // What is on screen by its own name: the file's path, or the id of a document with no file of its
  // own (a model's). `file` may name it either way: a host addresses documents by id.
  const shown = entry ? (entry.sourcePath === null ? path : normalizePath(entry.file)) : null;
  const shownId = entry ? String(entry.id || '') || null : null;
  latest.current.shown = shown;
  useEffect(() => { latest.current.onShown?.(shown, shownId); }, [shown, shownId]);

  // Only the file on screen keeps its view in the tab (`tab-store`): leaving a file — for another
  // file, or for the home — sets its camera, Display settings, pose and the rest aside for the page,
  // and showing it again in the same page gives them back, as a reload of the tab (which shows the
  // same file) brings back the file on screen's; an update of the model keeps them. The departing
  // renderer writes its view once more as it unmounts; that write is a cleanup of the commit that
  // changed `file`, and every cleanup of a commit runs before its effects, this one included, so the
  // view set aside is its last. The file shown has its view back in the record before its renderer
  // reads it: a file opens only once its document has loaded, after this effect. The tab's settings
  // are not a file's, and stay. A view is kept under the file's own name (`shown`), and a host may
  // address the file by its document's id: until the catalog says which file that is (a reload, as
  // the page starts), nothing is set aside, or the reload would lose the very view it is meant to
  // bring back.
  useEffect(() => { if (!path || shown) tabStore.files.retain(shown); }, [tabStore, path, shown]);

  // Refresh the catalog when the person comes back to the page: a model may have been rebuilt meanwhile.
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { void client.refresh({ signal: controller.signal, markRefreshing: false }).catch(() => {}); };
    const visible = () => { if (document.visibilityState !== 'hidden') refresh(); };
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', visible);
    return () => {
      controller.abort();
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [client]);

  // What is on screen joins the library with a picture, once it has settled: a file by its path, a
  // model's document by its id, each at its revision (a model's row's is the build the engine holds),
  // so a model rebuilt while it is open is pictured again as a file written again is.
  useModelThumbnail(live, shown, String(entry?.documentHash || entry?.hash || ''),
    (png, pictured) => latest.current.onThumbnail?.(png, pictured) ?? Promise.resolve());
  // Something on screen to say What's new over: the home, or a file's view once its renderer is up
  // (past the loading page), never a file that would not open.
  const viewing = useSyncExternalStore(live.subscribe, live.current, live.current);
  const onScreen = !path || Boolean(viewing);
  // The view's own picture, which a picture of the page for a report puts in the view's place (`feedback/pageShot.ts`).
  const captureView = useMemo(() => (path && viewing ? () => viewing.capture() : null), [path, viewing]);

  // A file the viewer asks for — a renderer's link — is shown by the host.
  // A view with no library shows its file and nothing else: it opens no other, and has no home.
  const openFile = useCallback((next: string) => {
    const wanted = normalizePath(next);
    if (wanted && wanted !== latest.current.path && wanted !== latest.current.shown) latest.current.onShow(wanted);
  }, []);
  const homed = Boolean(library);
  const home = useCallback(() => latest.current.onShow(''), []);
  // The person's navigation, the axis balls or the view cube in every 3D view's corner: kept in their settings for
  // every CAD view (the client's `navigation`), and changed in Settings' Model view. A host that keeps it
  // itself hands its own.
  const keptGizmo = useNavigationGizmo(client.navigation);
  const navigationGizmo = host.navigationGizmo !== undefined ? host.navigationGizmo : keptGizmo;
  // And whether its 3D views show the floor grid, the same way (the client's `grid`).
  const keptGrid = useShowGrid(client.grid);
  const showGrid = host.showGrid !== undefined ? host.showGrid : keptGrid;
  // And whether the navbar shows its Donate and Discord buttons (the client's `community`), each hidden by Settings'
  // Community, for every CAD view.
  const keptDonate = useShownButton(client.community?.donate);
  const keptDiscord = useShownButton(client.community?.discord);
  const keptCommunity = useMemo(() => (keptDonate || keptDiscord ? { donate: keptDonate, discord: keptDiscord } : null),
    [keptDonate, keptDiscord]);
  const community = host.community !== undefined ? host.community : keptCommunity;
  const viewerHost = useMemo<ViewerHost>(() => ({ ...host, background: client.background, navigationGizmo, showGrid, community, navigation: homed ? { openFile, home, ...(homeHref ? { homeHref } : {}) } : {} }),
    [host, client.background, navigationGizmo, showGrid, community, openFile, home, homed, homeHref]);

  // The home's pictures for cards without a current one, drawn out of sight one at a time and kept as
  // the file on screen's are. A STEP or a model's document the engine does not hold is left to
  // its placeholder: the home never starts the engine's read of a STEP (a large one's is long) nor a
  // model's build, it only asks; a model that is `unsaved` or `detached` is held by none.
  const [drawing, setDrawing] = useState<{ source: ModelPictureSource; done(kept: boolean): void } | null>(null);
  const drawable = Boolean(library && onThumbnail);
  const picture = useMemo(() => (drawable ? async (model: Model) => {
    const file = normalizePath(model.path);
    if (latest.current.path) return false;
    if ((STEP_FILE.test(file) || isDocumentId(file)) && !(await client.engineHolds?.(file).catch(() => false))) return false;
    if (latest.current.path) return false;
    const keep = (png: Blob) => latest.current.onThumbnail?.(png, model.path) ?? Promise.resolve();
    return new Promise<boolean>(done => setDrawing({ source: { client, file, keep }, done }));
  } : undefined), [drawable, client]);
  const inFlight = useRef(drawing);
  inFlight.current = drawing;
  const drawn = useCallback((kept: boolean) => {
    const picturing = inFlight.current;
    if (!picturing) return;
    inFlight.current = null;
    setDrawing(null);
    picturing.done(kept);
  }, []);
  // A file opened meanwhile has the screen, and the GPU, to itself.
  useEffect(() => { if (path) drawn(false); }, [path, drawn]);

  const layout = settings.library.layout;
  const changeLayout = useCallback((next: LibraryLayout) => preferences.update({ library: { layout: next } }), [preferences]);
  // A file that will not open says why, with the way home where the host has one.
  const goHome = useMemo(() => homed ? <StatusAction onClick={home}>{t("file.goHome")}</StatusAction> : null, [homed, home, t]);
  const presentation = useMemo(() => ({
    home: library ? <ModelLibrary library={library} layout={layout} onLayoutChange={changeLayout} picture={picture}
      fileActions={host.fileActions} /> : undefined,
    loading: <div className="relative h-full"><ViewerLoadingOverlay viewerLoading /></div>,
    // A document named by its id that the engine does not hold says why, and the command that
    // builds it again (the engine's words), under a title of the state the engine names; a file
    // that is not there, its path.
    error: ({ message, missing, error, reload }: { message: string; missing: boolean; error?: unknown; reload?: () => void }) => missing
      ? <MissingCadFile file={path} entry={entry} reload={reload} action={goHome}
        title={isDocumentId(path) ? t(NOT_HELD_TITLES[String((error as { state?: unknown } | null)?.state)] ?? "file.notHeld") : t("file.missing")}
        description={isDocumentId(path) ? message : undefined} />
      : <EmptyState title={t("file.openFailed")} description={message} action={goHome} />,
  }), [library, layout, changeLayout, path, picture, host.fileActions, entry, goHome, t]);
  // The host's alert: its card, or put away, the navbar's way back to it (`FileViewer`'s `alert`).
  const hostAlert = useMemo(() => hostAlertSlot(alert, t), [alert, t]);
  // The telemetry question: drawn here, once, in the place under the navbar (`FileViewer`'s overlay, after the view
  // in the page), so it stands top-right on the home and over a file, over the picture, the panel, the strip, Quick
  // Edit and the alert card; popups portalled to the page's end still open over it (the design system's Layering).
  const follow = useFollow(host.links, onError);
  const asking = consent?.open && onScreen
    ? <div className="pointer-events-none absolute top-1 right-1 z-50 flex w-80 max-w-[calc(100%-8px)] flex-col" data-consent-slot="">
      <ConsentCard policy={consent.policy} onAnswer={consent.onAnswer} follow={follow} />
    </div> : null;
  // What a person does on the screen is counted for the host (`usage/controls.js`); never what a picture drawn
  // out of sight does, which is outside it.
  return <I18nProvider locale={locale}>
    <ControlUsageProvider report={host.usage?.controls}>
    <ViewCaptureContext.Provider value={captureView}>
    <ExportControls service={client.exports} downloads={host.downloads} file={shown ?? path}>{({ menu, overlay }) => <FileViewer navbarActions={fullSize} update={update} alert={hostAlert} fileMenuItems={menu} overlay={<>{overlay}{asking}</>} file={path || null} name={String(entry?.name || '') || name} filePath={shown} host={viewerHost} renderers={renderers} state={state} onStateChange={onStateChange}
      colorScheme={colorScheme} language={language} appSettings={appSettings} history={history} notice={notice} onError={onError} presentation={presentation} />}</ExportControls>
    </ViewCaptureContext.Provider>
    </ControlUsageProvider>
    {whatsNew && onScreen ? <WhatsNewDialog entry={whatsNew.entry} onDismiss={whatsNew.onDismiss} /> : null}
    {drawing && !path ? <OffscreenPicture key={drawing.source.file} source={drawing.source} host={host} preferences={preferences} onDone={drawn} /> : null}
  </I18nProvider>;
}
