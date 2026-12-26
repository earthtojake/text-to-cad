import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { CadViewer, createCadFileSource, normalizePath } from '@cad/ui/cad-viewer';
import { createCadFileActions } from '@cad/ui/catalog';
import type { ModelLibrarySource } from '@cad/ui/library';
import { createLiveRegistry, type ViewerHost } from '@cad/ui/host';
import type { TabStore, Appearance } from '@cad/ui/tab-store';
import { createHttpPromptFiles, isEngineRefused, type CadClient, type CadServerInfo } from '@cad/core/client';
import { useViewerAutoReload } from './host/useViewerAutoReload.js';
import { useEngineReconnect } from './host/useEngineReconnect.js';
import { reloadWhenClean } from './host/reloadWhenClean.js';
import { followedUpdate, forgetFollowedUpdate, noteFollowedUpdate } from './host/followedUpdate.js';
import { browserNoticeDismissals } from './host/dismissedNotices.js';
import { UpdateButton, useUpdate, type UpdateCalls } from '@cad/ui/update';
import { useAnalyticsConsent } from '@cad/ui/consent';
import { english, translator, useLanguage } from '@cad/ui/i18n';
import { useWhatsNew } from '@cad/ui/whats-new';
import { createBrowserDownloads } from './host/downloads';
import { browserClipboard, browserClipboardSupportsImages } from './host/clipboard';
import { createWebPromptContext } from './host/promptContext';
import { useViewerLinks } from './host/viewerLinks.js';
import * as agentApi from './agent/agentClient.js';
import type { AgentProject, AgentProjectInfo, AgentSource } from '@cad/ui/agent';
import { EngineStopped } from './EngineStopped';
import { documentHref, readDefaultFileParam, readDocumentId, writeDocumentId } from './client/workbench/fileParam.js';
import { applyColorSchemeToDocument, resolveColorSchemeMode } from './client/ui/colorScheme.js';

/** The keyboard the page is typed on — ⌘ on Apple devices, Ctrl elsewhere: the host's one platform answer. */
const keyboardPlatform = () => /Mac|iPhone|iPad/.test(navigator.platform) ? "darwin" : /Win/.test(navigator.platform) ? "win32" : "linux";
const DARK_QUERY = '(prefers-color-scheme: dark)';
const subscribeToSystemDark = (onChange: () => void) => {
  const query = matchMedia(DARK_QUERY);
  query.addEventListener('change', onChange);
  return () => query.removeEventListener('change', onChange);
};
const systemPrefersDark = () => matchMedia(DARK_QUERY).matches;

/** The appearance the tab keeps, resolved against the OS: `light` or `dark`, live. */
export function useTabAppearance(tabStore: TabStore): { preference: Appearance; colorScheme: 'light' | 'dark' } {
  const settings = useSyncExternalStore(tabStore.settings.subscribe, tabStore.settings.getSnapshot, tabStore.settings.getSnapshot);
  const prefersDark = useSyncExternalStore(subscribeToSystemDark, systemPrefersDark, systemPrefersDark);
  return { preference: settings.appearance, colorScheme: resolveColorSchemeMode(settings.appearance, { prefersDark }) as 'light' | 'dark' };
}

const DOCUMENT_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

/** The project the URL's query names (`?project=<id>`), or ''. */
const readProjectId = () => new URLSearchParams(window.location.search).get('project') || '';
/** Write the URL for a document id and project id, preserving other query params. */
function writeUrl(id: string, projectId: string | null, history: 'push' | 'replace' = 'push') {
  const params = new URLSearchParams(window.location.search);
  if (projectId) params.set('project', projectId); else params.delete('project');
  const query = params.toString();
  const next = `/${id || ''}${query ? `?${query}` : ''}${window.location.hash}`;
  if (next === `${window.location.pathname}${window.location.search}${window.location.hash}`) return;
  if (history === 'push') window.history.pushState({}, '', next);
  else window.history.replaceState({}, '', next);
}

/**
 * The viewer's page: one document at a time, by the id its URL's path names (`/<id>`: a model's,
 * or a file's, which the server registers when it is opened), or the home (`/`): the models opened
 * before. A file opened by its path (from Files, or the home's Open) is asked for its id first, and shown by it. The browser's own history is the way back:
 * showing a document or the home is a new entry.
 */
export default function App({ client, server, tabStore, language: chosenLanguage = null }: { client: CadClient; server: CadServerInfo; tabStore: TabStore; language?: string | null }) {
  // Another process answering on this page's port: never loaded into the tab (a dev server's restart
  // alone is followed), and said as the engine being gone.
  const [foreign, setForeign] = useState(false);
  useViewerAutoReload(server, { fetchServerInfo: () => client.serverInfo({ fresh: true }).then(info => ({ ok: true,
    identityToken: String(info.identityToken || '') }), () => ({ ok: false })),
    follow: Boolean(import.meta.env?.DEV), onForeign: () => setForeign(true), reload: () => { reloadWhenClean(() => window.location.reload()); } });
  const downloads = useMemo(() => createBrowserDownloads(), []);
  const source = useMemo(() => createCadFileSource(client), [client]);
  // What the clipboard port says to the person, in the view's language as it is when it speaks.
  const sayRef = useRef<(key: string, params?: Record<string, unknown>) => string>(english);
  const promptContext = useMemo(() => createWebPromptContext(browserClipboard, browserClipboardSupportsImages(),
    (key, params) => sayRef.current(key, params)), []);
  // The file menu: the file's path to the clipboard, Reveal in the file manager of the machine the
  // server runs on, labeled for its platform, Copy link, and Open in's apps there (the server's own table).
  const fileActions = useMemo(() => createCadFileActions({ platform: server.platform, clipboard: browserClipboard,
    reveal: path => client.reveal(path), openIn: client,
    // Copy link: this page's own origin, and a fresh link from the server.
    link: { origin: () => window.location.origin, client } }), [server.platform, client]);
  // A copied Quick Edit's annotation, saved by the server beside it on this machine.
  const promptFiles = useMemo(() => createHttpPromptFiles({ origin: client.origin }), [client]);
  // The view on screen, for the library's pictures of what was opened.
  const live = useMemo(() => createLiveRegistry(), []);
  const links = useViewerLinks();
  // The document the URL names; anything else is the home (an old link's form included), and the
  // URL says `/`.
  const [file, setFile] = useState(() => readDocumentId() || '');
  const shownFile = useRef(file);
  shownFile.current = file;
  // Project mode: `?project=<id>` in the URL. Entering clears the loaded
  // document; showing a document in project mode keeps the query, so the
  // document loads in place and the way home clears the project.
  const [projectId, setProjectId] = useState(() => readProjectId());
  const projectIdRef = useRef(projectId);
  projectIdRef.current = projectId;
  const [project, setProject] = useState<AgentProjectInfo | null>(null);
  useEffect(() => {
    if (!projectId) { setProject(null); return; }
    let live = true;
    agentApi.listProjects().then(list => {
      if (!live) return;
      const found = list.find(candidate => candidate.id === projectId);
      if (found) setProject({ id: found.id, name: found.name });
    }).catch(() => {});
    return () => { live = false; };
  }, [projectId]);
  const asked = useRef(0);
  /** Show a document by its id, a file by its absolute path (asked for its id), or the home (''): a
   * new step in the browser's history, or this one's place (`history: 'replace'`). */
  const show = useCallback(async (next: string, history: 'push' | 'replace' = 'push') => {
    const turn = ++asked.current;
    const wanted = normalizePath(next);
    if (!wanted) {
      if (projectIdRef.current) setProjectId('');
      writeUrl('', null, history);
      if (shownFile.current) setFile('');
      return;
    }
    let id = DOCUMENT_ID.test(wanted) ? wanted : '';
    if (!id) {
      id = await client.resolveEntry(wanted).then(entry => String(entry.id || ''), () => '');
      if (turn !== asked.current) return;
      if (!id) { setFile(wanted); return; }  // a file that is not there says so, by its path
    }
    if (id === shownFile.current) return;
    writeUrl(id, projectIdRef.current || null, history);
    setFile(id);
  }, [client]);
  const enterProject = useCallback((next: AgentProject) => {
    setProject({ id: next.id, name: next.name });
    setProjectId(next.id);
    setFile('');
    writeUrl('', next.id, 'push');
  }, []);
  useEffect(() => {
    if (!file) {
      writeDocumentId('', { history: 'replace' });
      const fallback = readDefaultFileParam();  // a developer's build's default file
      if (fallback) void show(fallback, 'replace');
    }
    const sync = () => { asked.current += 1; setFile(readDocumentId() || ''); setProjectId(readProjectId()); };
    window.addEventListener('popstate', sync);
    return () => window.removeEventListener('popstate', sync);
  }, []);
  // The document's name, never its id: the catalog's row of it (which the boot asks for with the
  // server's description, `main.tsx`, so a document's page has it from its first frame where the server
  // answers in time), else the name it had when it was shown before or on the home's card it was
  // opened from; else none yet, its place in the navbar empty until the catalog answers. A file
  // opened by its path and not found is named by its path's last segment.
  const names = useRef(new Map<string, string>());
  const catalogName = useSyncExternalStore(client.subscribe,
    () => String((file ? client.entryOf?.(normalizePath(file)) : null)?.name || ''), () => '');
  if (file && catalogName) names.current.set(file, catalogName);
  const name = catalogName || names.current.get(file) || '';
  // The file the catalog has on screen, by its own path (a model's document by its id): `onShown`.
  const [shownPath, setShownPath] = useState<string | null>(null);
  // The page is named after it alone ("bracket.step", "juno"; a file with no name of its own, after its
  // path's last segment); the home, or a document whose name is not known yet, is "text-to-cad".
  useEffect(() => {
    const fileName = (path: string | null) => (path && !DOCUMENT_ID.test(path) ? normalizePath(path).split('/').pop() || '' : '');
    document.title = name || fileName(shownPath) || fileName(file) || 'text-to-cad';
  }, [name, shownPath, file]);
  // Once the catalog has the document, the library every CAD view
  // shares says it was opened now: a file joins it (counted, as a code, for analytics), and a model,
  // known by its id alone and in it since its run, has its opened time.
  const shown = useCallback((path: string | null) => {
    setShownPath(path);
    if (path) void client.changeRecents({ action: 'open', path }).catch(() => {});
  }, [client]);
  // The home: the library every CAD view shares, and Open with the desktop's chooser where the
  // server's computer has one. A card's picture is the server's, by name.
  const library = useMemo<ModelLibrarySource>(() => ({
    list: () => client.recents(),
    change: (action, entry) => client.changeRecents({ action, path: entry.path }),
    thumbnail: model => Promise.resolve(client.thumbnailUrl(model)),
    open: async entry => {
      // The card's name is the document's until the catalog says it.
      for (const key of [entry.id, normalizePath(entry.path)]) if (key && entry.name) names.current.set(key, entry.name);
      await show(entry.path);
    },
    ...(server.pick ? { pick: async () => { const picked = await client.pick(); if (picked) await show(picked); } } : {}),
  }), [client, server.pick, show]);
  const appearance = useTabAppearance(tabStore);
  const changeColorScheme = useCallback((value: string) => tabStore.settings.update({ appearance: value as Appearance }), [tabStore]);
  // Settings' Theme, over every file and on the home.
  const colorScheme = useMemo(() => ({ preference: appearance.preference, onPreferenceChange: changeColorScheme }), [appearance.preference, changeColorScheme]);
  useEffect(() => { applyColorSchemeToDocument(appearance.colorScheme, document.documentElement); }, [appearance.colorScheme]);
  // The person's language: inferred from the browser's languages until they choose one in Settings,
  // which their settings keep for every CAD view (`useLanguage`); read with the server's description
  // (`main.tsx`), so the page's first paint is already in it.
  const { locale, language } = useLanguage(client.language, { preferred: navigator.languages ?? [navigator.language], initial: chosenLanguage });
  useEffect(() => { document.documentElement.lang = locale; }, [locale]);
  sayRef.current = translator(locale);
  // The usage stats text-to-cad sends (its telemetry), the same as the CAD app's: nothing asks here (a
  // cad command says it once), and Settings' switch changes it. The answer is the person's,
  // shared with the CAD app.
  const { appSettings } = useAnalyticsConsent(client.consent, locale);
  // What's new: once after a release with notes is installed, over the home or a file's view, kept
  // seen in the person's settings for every CAD view (`@cad/ui/whats-new`).
  const whatsNew = useWhatsNew(client.whatsNew);
  // cad's own update, as the update button (`@cad/ui/update`): the blue icon, outermost in the navbar, while this
  // install is behind, from what the server said as the page started (`main.tsx`). A click updates; meanwhile, and
  // through an automatic update the page finds underway, the page asks where it is, says nothing of the server's
  // going while the release installs, and reloads into the server that comes back on the new release, once nothing
  // on it is unsaved. The tab notes the release it followed the update from (`followedUpdate`), so the page loaded
  // after the restart says it is updated, or, the update failed and the release before started again, why. A
  // failure is the viewer's alert (`updater.alert`, the card every error is said in), from the server's record, so
  // through a reload too; put away, it stays behind its icon in the navbar, for every page. The project's notices
  // for this cad are said in the same card, each until it is dismissed in this browser (`browserNoticeDismissals`).
  const [followed] = useState(() => followedUpdate());
  useEffect(() => { forgetFollowedUpdate(); }, []);
  const reloading = useRef(false);
  const reload = useCallback(() => {
    if (reloading.current) return;
    reloading.current = true;
    reloadWhenClean(() => window.location.reload());
  }, []);
  const updateCalls = useMemo<UpdateCalls>(() => ({ read: () => client.serverInfo({ fresh: true }),
    start: () => client.startUpdate(), dismiss: at => client.dismissUpdate(at) }), [client]);
  const updater = useUpdate(updateCalls, server, { instance: server.instance, followed, notices: browserNoticeDismissals,
    onRestarted: () => { noteFollowedUpdate(String(server.release || '')); reload(); } });
  // The server gone for the install, or back and restarting: the page that reloads after it follows it still.
  const away = updater.phase.phase === 'restarting' || (updater.phase.phase === 'working' && updater.phase.done >= 2);
  const updating = updater.phase.phase !== 'idle';
  useEffect(() => {
    if (away) noteFollowedUpdate(String(server.release || ''));
    else if (!updating) forgetFollowedUpdate();
  }, [away, updating, server.release]);
  // A person touching the page is use (time spent looking at a model makes no other request): said
  // at most every couple of seconds.
  useEffect(() => {
    let last = 0;
    const touched = () => {
      if (Date.now() - last < 2000) return;
      last = Date.now();
      client.reportActivity({ touched: true });
    };
    window.addEventListener('pointerdown', touched, true);
    window.addEventListener('keydown', touched, true);
    return () => { window.removeEventListener('pointerdown', touched, true); window.removeEventListener('keydown', touched, true); };
  }, [client]);
  const host = useMemo<Omit<ViewerHost, 'navigation'>>(() => ({
    downloads, files: source, fileActions, clipboard: browserClipboard, promptContext, promptFiles, links,
    // A Quick Edit copied, counted by this Viewer's server for its telemetry, as a touch is.
    usage: { used: feature => { if (feature === 'quickEdit') client.reportActivity({ quickEdit: true }); },
      // The controls a person used, and how long a tool was up, counted by the shared viewer.
      controls: counts => client.reportActivity({ controls: counts }) },
    environment: { colorScheme: appearance.colorScheme, locale, platform: keyboardPlatform() },
    // Send feedback and Report bug: the report goes to this Viewer's server, which sends it on to text-to-cad's API.
    feedback: { send: report => client.feedback(report), context: () => client.feedbackContext() },
  }), [downloads, client, source, fileActions, promptContext, promptFiles, links, appearance.colorScheme, locale]);
  // The engine gone under the page: said over it, which stays as it was for the engine's return.
  // An update's restart is the button's to say: the server going for it is no notice of its own.
  const engineGone = (useSyncExternalStore(client.subscribe, () => client.getSnapshot().engineGone, () => false) && !updating) || foreign;
  const readRefused = useSyncExternalStore(client.subscribe, () => client.getSnapshot().engineRefused, () => false);
  // Asked again, at the same address with the same token, until an engine answers: a new one reloads the page.
  // An engine that refuses the token runs: the page's link was replaced, which the last ask says once it has asked.
  const askedRefused = useEngineReconnect(engineGone, { instance: server.instance, reload,
    ask: () => client.serverInfo({ fresh: true }).then(info => info, error => (isEngineRefused(error) ? { refused: true } : null)) });
  const refused = askedRefused ?? readRefused;
  // Agent: the viewer's left panel and Settings' Agent section, over the
  // `/api/v1/agent` client; no Agent UI state lives in the page.
  const agent = useMemo<AgentSource>(() => ({
    listProjects: () => agentApi.listProjects(),
    createProject: (name, files = []) => agentApi.createProject(name, files),
    updateProject: (id, change) => agentApi.updateProject(id, change),
    listChats: projectId => agentApi.listChats(projectId),
    createChat: (projectId, title) => agentApi.createChat(projectId, title),
    getChat: id => agentApi.getChat(id),
    runChat: (id, content, attachments) => agentApi.runChat(id, content, attachments),
    runChatStream: (id, content, attachments, onEvent) => agentApi.runChatStream(id, content, attachments, onEvent),
    answerChat: (id, answers) => agentApi.answerChat(id, answers),
    answerChatStream: (id, answers, onEvent) => agentApi.answerChatStream(id, answers, onEvent),
    agentRoot: () => agentApi.agentRoot(),
    browseAgent: path => agentApi.browseAgent(path),
    llm: { load: () => agentApi.getLlmConfig(), save: config => agentApi.putLlmConfig(config),
      test: () => agentApi.testLlmConfig() },
  }), []);
  return <div className="fixed inset-0 flex flex-col overflow-hidden">{engineGone ? <EngineStopped locale={locale} refused={refused} /> : null}
    {/* The engine gone, its notice is the page's one: what is under it (a view's own "can't reach"
        card among it) is out of reach and unheard until it is back, and out of sight: the page is a stacking
        context of its own (`isolate`), so no layer of a view's (its tool strip and Quick Edit's bar stand at
        `z-50`, over the view's panels) paints over the notice. The view stays mounted under it, as it was. */}
    <div className="isolate min-h-0 flex-1" inert={engineGone || undefined} aria-hidden={engineGone || undefined}>
    <CadViewer client={client} host={host} tabStore={tabStore} live={live} file={file} name={name} onShow={next => { void show(next); }} homeHref={documentHref('')} onShown={shown}
      library={library} onThumbnail={client.keepThumbnail} appSettings={appSettings}
      colorScheme={colorScheme} language={language}
      update={updater.shown ? <UpdateButton state={updater.state} phase={updater.phase} onUpdate={updater.update} /> : null}
      alert={updater.alert}
      whatsNew={engineGone || updating ? undefined : { entry: whatsNew.entry, onDismiss: whatsNew.dismiss }} agent={agent}
      project={projectId ? (project?.id === projectId ? project : { id: projectId, name: '' }) : null} onOpenProject={enterProject} />
  </div>
    </div>;
}
