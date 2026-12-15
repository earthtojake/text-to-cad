import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';
import { ExportControls } from '../export/ExportControls.js';
import type { CadDocument, CadService, HomeRow, Workspace } from '@cad/core/client';
import { documentTypeId } from '@cad/core/lib/fileFormats.js';
import { FileViewer } from '../file-viewer/FileViewer.js';
import { ViewerLoadingOverlay } from '../file-viewer/presentation.js';
import { EmptyState, StatusAction } from '../file-viewer/navigation/index.js';
import type { FileProject, HostAlert } from '../file-viewer/types.js';
import type { ViewerShell } from '../shell/index.js';
import { I18nProvider, translator } from '../i18n/index.js';
import type { HomeLocation, NavigationTarget, ViewerHost } from '../host/types.js';
import { folderPlace } from '../host/addresses.js';
import { WorkspaceContext } from '../host/context.js';
import { RECENTS_PLACE, useViewerHistory, type HistoryPort } from '../host/history.js';
import type { LiveRegistry } from '../host/liveRegistry.js';
import { ModelLibrary, sortDocuments, type LibraryListing, type LibraryOptions, type LibraryOrigin, type LibraryPanel } from '../library/ModelLibrary.js';
import { importer, isDocument, placeOf, usePlace } from '../library/home.js';
import { useModelThumbnail } from '../library/thumbnails.js';
import { cadRenderers } from './renderers.js';
import type { LibraryLayout, LibrarySort } from '../tab-store/tabRecord.js';
import type { TabStore } from '../tab-store/tabStore.js';
import { useTabViewerState } from '../tab-store/useTabViewerState.js';
import { createCadFileSource, normalizePath } from './catalog.js';
import { MissingCadFile } from './MissingCadFile.js';
import { ControlUsageProvider } from '../usage/controls.js';
import { WhatsNewDialog } from '../whats-new/WhatsNewDialog.js';
import { DocumentSearch, useDocumentSearch } from '../search/DocumentSearch.js';
import { ViewCaptureContext } from '../feedback/screenshots.js';
import { hostAlertSlot } from './hostAlert.js';
import { sayUnreachable, UnreachableLine } from '../file-viewer/unreachable.jsx';
import { NotLiveMark } from '../file-viewer/navigation/NotLiveMark.jsx';
import { DropdownMenuItem } from '../primitives/dropdown-menu.jsx';

/**
 * Whether the page makes and sends the home picture of a document of `kind` (`Workspace.keepPicture`): its view says
 * so (`picture: 'page'`: a board's and a schematic's, which the page's own reader draws). The engine draws every
 * other kind's itself, and refuses the page's.
 */
const pagePictured = (renderers: readonly { types?: readonly string[]; picture?: string }[], kind: string) =>
  renderers.some(each => each.picture === 'page' && Boolean(each.types?.includes(documentTypeId(kind))));

/** One folder of a project, as one word. */
const folderKey = (project: string, path: string) => JSON.stringify([project, path]);

/**
 * A folder's documents (`documents`, in its page's order now) in the order `held` names their ids, held from when the
 * person came to them: a document the folder has gained since comes after them, in the page's order, and one it no
 * longer has is gone.
 */
function heldOrder(documents: readonly HomeRow[], held: readonly string[]): HomeRow[] {
  const at = new Map(held.map((id, index) => [id, index]));
  const rank = (row: HomeRow, index: number) => at.get(row.id) ?? held.length + index;
  return documents.map((row, index) => ({ row, rank: rank(row, index) })).sort((a, b) => a.rank - b.rank).map(({ row }) => row);
}

/** The folder a path is in, `/`-separated. */
const folderOf = (path: string) => path.slice(0, Math.max(path.lastIndexOf('/'), 0)) || '/';

/** What a view shows, as `onShown` says it: a document, read, or the home at a place, named as the person reads it. */
export type ViewerShown = { document: CadDocument } | { home: HomeLocation; name: string };

export interface CadViewerProps {
  /** The page's CAD service: where its documents are read, and their export jobs. */
  client: CadService;
  /**
   * The engine's workspace, where the page has an engine behind it (`@cad/core/client`'s `Workspace`): the home, what a
   * person does to it, this computer's actions. A share's page has none, and so no home, no project and no search.
   */
  workspace?: Workspace | null;
  /**
   * Whether the view has the home (default: where it has a workspace): false for a view that shows its file alone (an
   * app's file handler, whose own file tree is its navigation), which opens no other and has no project or search. The
   * file it shows still joins the home's Recents, with its picture.
   */
  home?: boolean;
  /**
   * How the host's home differs from the engine's (`LibraryOptions`): its documents' own actions and notes, and what it
   * says with nothing in it. Absent: the engine's home.
   */
  library?: LibraryOptions | null;
  /**
   * Where the host keeps the view's history (`HistoryPort`): the browser's address on the web, memory in an app's
   * frame. The view is where it says, and goes elsewhere through it; a step's address, where the host has addresses,
   * is a link's and Open in new tab's.
   */
  history: HistoryPort;
  /**
   * The host's ports: its clipboard, prompt destination, file actions, links and environment. Of a host's navigation
   * it takes only how to open a target beside this view (`openBeside`), where the host can, for the home's links and
   * its menus' Open in new tab (or Open in browser).
   */
  host: Omit<ViewerHost, 'navigation' | 'files'> & { navigation?: Pick<ViewerHost['navigation'], 'openBeside'> };
  /**
   * The tab's one store: the renderers' preferences, the viewer's state, the home's layout, and the
   * view of the file on screen, the only file view the tab keeps: leaving a file sets its view aside
   * for the page, which gives it back as the file is shown again.
   */
  tabStore: TabStore;
  /** The host's handle on the mounted view: its agent reads it, and the home's picture of the file on screen comes through it. */
  live: LiveRegistry;
  /** What the view shows, once it is read: a document, or the home at a place, by the name the person reads (a host titles its page with it). */
  onShown?(shown: ViewerShown): void;
  /**
   * What the host's shell shows (`@cad/ui/shell`'s `useViewerShell().viewer`): Settings' Theme, Language and
   * on/off rows (the navbar's cog, on the home and over a document; the logo too in a view with no home); the update button, the navbar's last control; a failed update or a notice in the viewer's alert card,
   * the one every error is said in (over every file, after the file's own card, which wins, and over the home); and
   * What's new, once something is on screen -- the home, or a file's view, never its loading page. A host leaves out
   * What's new where a dialog has no room, or while a notice of its own covers the view. And Settings' Model view rows
   * (`display`: the Background, the corner's Navigation, Show grid), the same in every file, and its Community
   * (`community`: whether the navbar shows Donate and Discord).
   */
  shell?: ViewerShell;
  /** The host's notice: a file's viewport, top-right, once the file is on screen; never the home. */
  notice?: ReactNode;
  /**
   * Whether the page hears its backend (default true). False: the navbar's "Not live" mark, over a file and over the
   * home, while everything on screen stays as it is and keeps working; the host says true again once it hears it.
   */
  connected?: boolean;
  /**
   * A failure nothing on screen says. One where the backend did not answer an action a person asked for is said
   * beside the control they used (`UnreachableLine`), and not handed on. Without it, the viewer says the rest in its
   * alert card, as a view says an action of its own that failed, over the host's alert until it is put away.
   */
  onError?(error: Error): void;
}

const isPlace = (value: unknown): value is HomeLocation => {
  const view = (value as { view?: unknown } | null | undefined)?.view;
  return view === 'recents' || view === 'pinned'
    || (view === 'project' && typeof (value as { project?: unknown }).project === 'string'
      && ['string', 'undefined'].includes(typeof (value as { path?: unknown }).path));
};

/**
 * The viewer every app shows: the shared FileViewer over one document at a time, named by its id, with its six
 * renderers (a kernel document: an `.xbf` or a STEP; DXF; a KiCad board; a KiCad schematic; a mesh: STL, 3MF, GLB;
 * URDF/SRDF), the home over the engine's workspace wherever no document is open, and the standard loading and "File
 * does not exist" pages. A document is opened by ONE read (its file source's, which its renderer takes), and followed
 * by it (`CadDocument.watch`); the home is read a place at a time and followed by its revision. It keeps a picture of
 * each document it shows for the home, and says it was opened. It goes where the host's history says, and moves it.
 */
export function CadViewer({ client, workspace = null, home: homeAllowed = true, library = null, history: historyPort, host, tabStore, live, onShown,
  shell = {}, notice, connected = true, onError: handed }: CadViewerProps) {
  // An action the backend did not answer is said beside its control; any other failure is the host's, where it takes
  // them, else the alert card's (`failed`).
  const [failed, setFailed] = useState<Error | null>(null);
  const reported = handed ?? setFailed;
  const onError = useCallback((error: Error) => { if (!sayUnreachable(error)) reported(error); }, [reported]);
  const { colorScheme, language, appSettings, update, alert = null, whatsNew, display, community: shellCommunity } = shell;
  // The language the host names: the pages drawn here (the home, a file that will not open) read in it.
  const locale = host.environment.locale;
  const t = translator(locale);
  const preferences = tabStore.settings;
  // One viewer renderer per file family, sharing one client and the tab's preferences; each lazy-loads only its own code.
  const renderers = useMemo(() => cadRenderers(client, preferences, live.binding), [client, preferences, live]);
  const settings = useSyncExternalStore(preferences.subscribe, preferences.getSnapshot, preferences.getSnapshot);
  const { state, onStateChange } = useTabViewerState(tabStore);
  const { step, go, history, hrefOf: stepHref } = useViewerHistory(historyPort);
  const file = step.document;
  const homed = Boolean(workspace) && homeAllowed;
  const place = isPlace(step.place) ? step.place : RECENTS_PLACE;
  const latest = useRef({ onShown, file, onError });
  latest.current = { onShown, file, onError };

  // The document on screen, as its file source read it: its name, its file, its project. Kept while it is the one on
  // screen, after it has gone too (deleted or moved while it was shown): the page still names it and keeps the way back
  // to its project's folder.
  const [opened, setOpened] = useState<{ ref: string; document: CadDocument } | null>(null);
  const source = useMemo(() => createCadFileSource(client.documents, { opened: (ref, document) => setOpened({ ref, document }) }), [client]);
  const shownDocument = opened && opened.ref === file ? opened.document : null;
  const shownPath = shownDocument?.local?.path ? normalizePath(shownDocument.local.path) : null;
  // The names the view knows of documents it opened from a row (a card, a search's row): the navbar's until it is read.
  const names = useRef(new Map<string, string>());
  const name = shownDocument?.name || names.current.get(file) || '';
  // Of a board or a schematic, which the page's own reader draws, its version now, and its own file's, as they move
  // while it is shown (`watch`): what the page's picture of it is taken of, and the version of its file the picture
  // is kept by (the one its home row carries). Every other kind's picture is the engine's, which draws it.
  const pictured = shownDocument && pagePictured(renderers, shownDocument.kind) ? shownDocument : null;
  const [version, setVersion] = useState<{ id: string; version: string; file: string } | null>(null);
  useEffect(() => {
    if (!pictured) return undefined;
    setVersion({ id: pictured.id, version: pictured.version, file: pictured.files[0]?.version ?? '' });
    return pictured.watch?.(change => {
      if (change.type === 'version') setVersion({ id: pictured.id, version: change.version, file: change.files?.[0]?.version ?? '' });
    });
  }, [pictured]);
  const now = pictured && version?.id === pictured.id ? version : null;
  const shownVersion = now ? now.version : pictured?.version ?? '';
  const shownFileVersion = now ? now.file : pictured?.files[0]?.version ?? '';

  // Only the file on screen keeps its view in the tab (`tab-store`): leaving a file -- for another file, or for the
  // home -- sets its view aside for the page, and showing it again in the same page gives it back, as a reload of the
  // tab (which shows the same file) brings back the file on screen's; an update of the model keeps it. A view is kept
  // under its file's own path, which is known once the document is read: until then (a reload, as the page starts),
  // nothing is set aside, or the reload would lose the very view it is meant to bring back.
  useEffect(() => { if (!file || shownPath) tabStore.files.retain(shownPath); }, [tabStore, file, shownPath]);

  // What is on screen, said to the host once it is read: a document joins the home's Recents (counted where usage is).
  // Once each time a document is shown: its read again (a folder imported over it, the view reloaded) is no new showing.
  // Its count of parts is the engine's, and so is its picture but of a kind the page's own reader draws.
  const told = useRef<string | null>(null);
  useEffect(() => {
    if (!shownDocument) { if (!file) told.current = null; return; }
    if (told.current === shownDocument.id) return;
    told.current = shownDocument.id;
    latest.current.onShown?.({ document: shownDocument });
    if (workspace) void workspace.opened(shownDocument.id).catch(() => {});
  }, [shownDocument, file, workspace]);
  // ... and a board's or a schematic's picture, once it has settled, at each version drawn: kept by the version of its
  // own file, and only where what was drawn is what is shown.
  useModelThumbnail(live, workspace && pictured ? shownPath : null, shownVersion,
    (png, drawn) => (workspace && pictured && drawn === shownVersion && shownFileVersion
      ? workspace.keepPicture(pictured.id, png, shownFileVersion) : Promise.resolve()));
  // Something on screen to say What's new over: the home, or a file's view once its renderer is up (past the loading
  // page), never a file that would not open.
  const viewing = useSyncExternalStore(live.subscribe, live.current, live.current);
  const onScreen = !file || Boolean(viewing);
  // The view's own picture, which a picture of the page for a report puts in the view's place (`feedback/pageShot.ts`).
  const captureView = useMemo(() => (file && viewing ? () => viewing.capture() : null), [file, viewing]);

  // The home, at a place on it: a step of the history.
  const home = useCallback((location?: HomeLocation) => {
    // Anything but a place (a press's event, handed on by a button) is the home's first place.
    go({ document: '', place: isPlace(location) ? location : RECENTS_PLACE });
  }, [go]);
  // A document the viewer asks for -- the project's next with ], a row of the home or the search, a file Import chose --
  // is opened by its ref (a row's id, a chosen file's path) through the documents, the read kept for the view's own
  // open of it, and shown by its id: a new step of the history.
  const open = useCallback(async (ref: string, known?: string) => {
    const document = await client.documents.open(ref, { keep: true });
    names.current.set(document.id, known || document.name);
    go({ document: document.id, place: RECENTS_PLACE });
  }, [client, go]);
  const openFile = useCallback((ref: string) => {
    if (ref && ref !== latest.current.file) void open(ref).catch(error => latest.current.onError(error instanceof Error ? error : new Error(String(error))));
  }, [open]);
  // A target's address and how to open one beside this view, where the host has them. A view with no home has neither.
  const hrefOf = useMemo(() => (stepHref ? (target: NavigationTarget) => stepHref('document' in target
    ? { document: target.document, place: RECENTS_PLACE } : { document: '', place: target.home }) : null), [stepHref]);
  const openBeside = host.navigation?.openBeside;
  const links = useMemo(() => ({ ...(hrefOf ? { hrefOf } : {}), ...(openBeside ? { openBeside } : {}) }), [hrefOf, openBeside]);
  // Settings' Model view rows (the Background, the corner's Navigation, Show grid): the shell's, kept by the engine for
  // every file and every CAD view, unless the host hands its own.
  const background = host.background !== undefined ? host.background : display?.background ?? null;
  const navigationGizmo = host.navigationGizmo !== undefined ? host.navigationGizmo : display?.navigation ?? null;
  const showGrid = host.showGrid !== undefined ? host.showGrid : display?.grid ?? null;
  // Settings' Community, the navbar's Donate and Discord: the shell's too, unless the host hands its own.
  const community = host.community !== undefined ? host.community : shellCommunity ?? null;
  const viewerHost = useMemo<ViewerHost>(() => ({ ...host, background, navigationGizmo, showGrid, community, files: source,
    navigation: homed ? { openFile, home, ...links } : {} }), [host, background, navigationGizmo, showGrid, community, source, openFile, home, homed, links]);

  // The project the document on screen is in (its read's, the nearest project above its file), and the folder of it the
  // file is in: the project's name before the document's, which shows that folder on the home with the document just
  // left remembered (`left`: its card is ringed there, and Back and Escape return to it), and the folder's files, in the
  // home's order, which [ and ] move through. A view with no home has neither. The document is remembered until
  // another is shown, or the home is at another place.
  const [left, setLeft] = useState<(LibraryOrigin & { file: string; project: string }) | null>(null);
  const origin = left && !file && place.view === 'project' && place.project === left.project ? left : null;
  const forgotten = Boolean(left) && (file ? file !== left?.file : !origin);
  useEffect(() => { if (forgotten) setLeft(null); }, [forgotten]);
  const back = useCallback(() => { if (left) go({ document: left.file, place: RECENTS_PLACE }); }, [left, go]);
  const knownDocument = opened?.ref === file ? opened.document : null;
  const projectRef = homed ? knownDocument?.local?.project ?? null : null;
  // The folder, read as the home reads a place, and again as its revision moves (`usePlace`).
  const folderLocation = projectRef ? folderPlace(projectRef.id, projectRef.folder ?? '') : null;
  const folderRead = usePlace(workspace, folderLocation ? placeOf(folderLocation) : null);
  // The home's order, by which the folder's files are stepped through as its page lists them.
  const { layout, sort, panel: libraryPanel } = settings.library;
  // `[` and `]` step through the folder in the order its page listed its documents when the person came to them (the
  // page's own, where they left it for one of them: `listed`; else the first read's), held while they stay among them,
  // until the home or a document elsewhere is shown. Opening a document moves it under Last activity, the default
  // order, so an order taken again at every step put the document just opened first and walked back and forth.
  const listed = useRef<{ key: string; documents: readonly string[] } | null>(null);
  const onListed = useCallback((listing: LibraryListing | null) => {
    listed.current = listing ? { key: folderKey(listing.project, listing.path), documents: listing.documents } : null;
  }, []);
  const held = useRef<{ key: string; documents: readonly string[] } | null>(null);
  const stay = projectRef ? folderKey(projectRef.id, projectRef.folder ?? '') : null;
  // Left for the home, or for a document known to be elsewhere; a document yet to be read leaves nothing.
  if (!file || (knownDocument && held.current && held.current.key !== stay)) held.current = null;
  const shownName = name;
  const project = useMemo<FileProject | null>(() => {
    if (!projectRef || !folderLocation) return null;
    const key = folderKey(projectRef.id, projectRef.folder ?? '');
    const stepOrder = (documents: HomeRow[]) => {
      if (held.current?.key !== key) {
        held.current = { key, documents: listed.current?.key === key ? listed.current.documents : documents.map(row => row.id) };
      }
      return heldOrder(documents, held.current.documents);
    };
    const read = folderRead.read;
    return {
      id: projectRef.id, name: projectRef.name, root: projectRef.root,
      // The documents of the folder, each by its id (what `[` and `]` open): a file in it that no page opens is no step.
      documents: read ? stepOrder(sortDocuments(read.rows.filter(isDocument), sort, locale))
        .map(row => ({ path: row.id, id: row.id, name: row.name, folder: folderOf(row.path), missing: row.gone })) : null,
      missing: Boolean(read?.projects.find(found => found.id === projectRef.id)?.missing),
      error: read ? null : folderRead.failed ? folderRead.error : null,
      href: hrefOf?.({ home: folderLocation }) ?? null,
      onShow: () => {
        setLeft({ file, path: shownPath ?? file, id: file, name: shownName, project: projectRef.id });
        home(folderLocation);
      },
    };
  }, [projectRef?.id, projectRef?.name, projectRef?.root, projectRef?.folder, folderRead, sort, locale, hrefOf, home, file, shownPath, shownName]);
  // A document in no project: its ⋯'s Import its folder as a project, the chooser starting at its folder, so the person
  // picks the level; the document is read again, to say the project it is in now. Where the service has a chooser of
  // folders and keeps projects (`importer`'s `folder`), and nowhere else.
  const chooseFolder = useMemo(() => (workspace ? importer(workspace, () => {})?.folder ?? null : null), [workspace]);
  const onImportFolder = useMemo(() => (homed && chooseFolder && shownPath && knownDocument ? () => {
    void chooseFolder(folderOf(shownPath)).then(async imported => {
      if (!imported) return;
      const again = await client.documents.open(knownDocument.id);
      setOpened(current => (current?.document.id === again.id ? { ...current, document: again } : current));
    }).catch(error => onError(error instanceof Error ? error : new Error(String(error))));
  } : null), [homed, chooseFolder, shownPath, knownDocument, client, onError]);

  // The home's layout and its order, the tab's (`tab-store`): kept as the person leaves the home and comes back; and
  // its sidebar as they left it (open or closed, its width), kept there too, as a file's panel is kept in its view.
  const changeLibraryPanel = useCallback((next: LibraryPanel) => {
    const { panel: _previous, ...rest } = preferences.getSnapshot().library;
    preferences.update({ library: { ...rest, ...(Object.keys(next).length ? { panel: next } : null) } });
  }, [preferences]);
  const changeLayout = useCallback((next: LibraryLayout) => preferences.update({ library: { ...preferences.getSnapshot().library, layout: next } }), [preferences]);
  const changeSort = useCallback((next: LibrarySort) => preferences.update({ library: { ...preferences.getSnapshot().library, sort: next } }), [preferences]);
  const placeShown = useCallback((shownAs: string) => { if (!latest.current.file) latest.current.onShown?.({ home: place, name: shownAs }); }, [place]);
  // A file that will not open says why, with the way home where the host has one.
  const goHome = useMemo(() => homed ? <StatusAction onClick={() => home()}>{t("file.goHome")}</StatusAction> : null, [homed, home, t]);
  const lastPath = opened?.ref === file ? opened.document.local?.path ?? '' : '';
  const presentation = useMemo(() => ({
    home: homed && workspace ? <ModelLibrary workspace={workspace} onOpen={open} layout={layout} onLayoutChange={changeLayout} sort={sort} onSortChange={changeSort}
      fileActions={host.fileActions} place={place} onPlaceChange={home} onPlaceShown={placeShown} onListed={onListed} from={origin} onBack={back} navigation={links}
      panel={libraryPanel ?? null} onPanelChange={changeLibraryPanel} options={library} /> : undefined,
    // On the person's Background, as the view's own cover and its picture are: no flash between them.
    loading: <div className="relative h-full"><ViewerLoadingOverlay viewerLoading /></div>,
    // A file that is not there says so by its path, as the page names files: the one the engine says the document was,
    // else the one the page last showed; a document that names nothing here says it is not known. Either opens by
    // itself once its file is there again (a file put back, a model's script run again).
    error: ({ message, missing, error, reload }: { message: string; missing: boolean; error?: unknown; reload?: () => void }) => {
      if (!missing) return <EmptyState title={t("file.openFailed")} description={message} action={goHome} />;
      const said = (error as { path?: unknown } | null)?.path;
      const where = typeof said === 'string' && said ? said : lastPath;
      return <MissingCadFile file={file} events={client.events} reload={reload} action={goHome}
        title={where ? t("file.missing") : t("file.notKnown")} description={where || t("file.notKnownDetail")} />;
    },
  }), [homed, workspace, open, layout, changeLayout, sort, changeSort, file, host.fileActions, place, home, placeShown, onListed, origin, back, links,
    libraryPanel, changeLibraryPanel, library, lastPath, client, goHome, t]);
  // The search of every document (⌘K, and Search documents in a document's ⋯), over a document and the home alike,
  // where the view has the home (`search/`).
  const search = useDocumentSearch();
  const searchCurrent = useMemo(() => ({ id: file || null, path: shownPath,
    project: projectRef ? { id: projectRef.id, name: projectRef.name, folder: projectRef.folder ?? '' } : null }),
  [file, shownPath, projectRef?.id, projectRef?.name, projectRef?.folder]);
  // The host's alert: its card, or put away, the navbar's way back to it (`FileViewer`'s `alert`); a failure no host
  // took is said in the same card first, in a view's words for an action that failed, until it is put away.
  const shownAlert = useMemo<HostAlert | null>(() => (failed ? { alert: { severity: 'error', kind: 'status', blocking: false,
    title: t('alert.actionFailed'), message: failed.message }, dismissed: false, onDismiss: () => setFailed(null), onReopen: () => {} } : alert),
  [failed, alert, t]);
  const hostAlert = useMemo(() => hostAlertSlot(shownAlert, t), [shownAlert, t]);
  // Report, in the document's ⋯ menu, where the host takes reports of its documents: its form, in a new tab.
  const reportHref = file && host.report ? host.report(file) : null;
  const report = useMemo(() => (reportHref ? <DropdownMenuItem data-report-document="" onSelect={() => { window.open(reportHref, '_blank', 'noopener'); }}>
    {t('file.report')}</DropdownMenuItem> : null), [reportHref, t]);
  // What a person does on the screen is counted for the host (`usage/controls.js`).
  return <I18nProvider locale={locale}>
    <WorkspaceContext.Provider value={workspace}>
    <ControlUsageProvider report={host.usage?.controls}>
    <ViewCaptureContext.Provider value={captureView}>
    <ExportControls downloads={host.downloads} file={shownPath ?? file}>{({ menu, overlay }) => <FileViewer update={update} alert={hostAlert}
      fileMenuItems={menu || report ? <>{menu}{report}</> : null}
      overlay={<>{overlay}{homed && workspace ? <DocumentSearch search={search} workspace={workspace} onOpen={open} navigation={viewerHost.navigation} current={searchCurrent} onError={onError} /> : null}</>}
      onSearch={homed ? search.show : null} file={file || null} name={name} filePath={shownPath} host={viewerHost} renderers={renderers} state={state} onStateChange={onStateChange}
      colorScheme={colorScheme} language={language} appSettings={appSettings} history={homed ? history : undefined} project={project} onImportFolder={onImportFolder} notice={notice} onError={onError} presentation={presentation}
      navbarActions={connected ? null : <NotLiveMark />} />}</ExportControls>
    </ViewCaptureContext.Provider>
    </ControlUsageProvider>
    {whatsNew && onScreen ? <WhatsNewDialog entry={whatsNew.entry} onDismiss={whatsNew.onDismiss} /> : null}
    <UnreachableLine />
    </WorkspaceContext.Provider>
  </I18nProvider>;
}
