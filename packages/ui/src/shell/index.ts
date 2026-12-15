import { createElement, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';
import type { CadSettings, CadSettingsChange, NavigationGizmo, ViewportBackground, Workspace } from '@cad/core/client';
import { createCadFileActions } from '../cad-viewer/catalog.js';
import { sayUnreachable } from '../file-viewer/unreachable.jsx';
import { useAnalyticsConsent, type AnalyticsConsent } from '../consent/useAnalyticsConsent.js';
import type { AppSetting, ColorSchemeSetting, HostAlert } from '../file-viewer/types.js';
import type { ClipboardPort, ViewerHost } from '../host/types.js';
import { useLanguage, type LanguageSetting } from '../i18n/useLanguage.js';
import { translator } from '../i18n/core.js';
import type { Appearance, TabStore } from '../tab-store/index.js';
import { UpdateButton } from '../update/UpdateButton.js';
import { useUpdate, type UpdateCalls, type UpdateReply } from '../update/useUpdate.js';
import { useWhatsNew } from '../whats-new/useWhatsNew.js';

/**
 * `@cad/ui/shell`: what every page with an engine behind it does the same way, whichever app it is -- ONE
 * implementation over its engine's `Workspace`, each app keeping only what is its own (the web's address, downloads
 * and clipboard; the CAD app's launch, sync and the agent's link). The person's settings (their language, their theme,
 * their usage stats answer, whether sharing is on and cad updates itself, What's new, the notices they dismissed,
 * the Background, Navigation and Show grid, the same in every view, and whether the navbar shows Donate and Discord), read once and again as they change (the engine's `settings` events), never on a page's focus; cad's update (`useUpdate` over the engine's facts, heard as they change); the
 * appearance (the person's theme over the system's colour scheme, on the document); and the host's ports a view's
 * engine answers (its file actions, the usage it counts, Send feedback where the engine offers it to the person, how a
 * Quick Edit names this computer's files).
 */

/** The person's theme as the engine keeps it, for `useAppearance`: `mode` undefined until read, null where none is chosen. */
export interface PersonTheme {
  mode: Appearance | null | undefined;
  write(mode: Appearance): void;
}

/**
 * The appearance: the theme (System, Light, Dark), else the system's (`system`: the operating system's on the web, the
 * host app's in its frame), on the document -- the class the styles compile against and the property native controls
 * read -- and Settings' Theme row (`colorScheme`). Every page's, a share's too. Where the engine keeps the person's
 * theme (`person`) it is theirs, the same in every view of both apps; the tab's record keeps a copy, which the page's
 * first paint reads (`index.html`) and which stands until the person's is read. A person with none kept yet whose tab
 * holds a choice an earlier release kept there (Light or Dark) has it carried over, once. With no engine (a share's
 * page), or one that keeps no theme (an earlier release's), the theme is the tab's.
 */
export function useAppearance(tabStore: TabStore, system: 'light' | 'dark', person: PersonTheme | null = null) {
  const settings = useSyncExternalStore(tabStore.settings.subscribe, tabStore.settings.getSnapshot, tabStore.settings.getSnapshot);
  const tab: Appearance = settings.appearance;
  const kept = person?.mode;
  const preference: Appearance = kept === undefined ? tab : kept ?? 'system';
  const scheme: 'light' | 'dark' = preference === 'light' || preference === 'dark' ? preference : system;
  useEffect(() => {
    document.documentElement.classList.toggle('dark', scheme === 'dark');
    document.documentElement.style.colorScheme = scheme;
  }, [scheme]);
  // The tab's copy follows the person's theme; a tab's own choice is carried over where they have none, once a page.
  const carried = useRef(false);
  const write = person?.write;
  useEffect(() => {
    if (kept === undefined || !write) return;
    if (kept === null) {
      if (tab !== 'system' && !carried.current) { carried.current = true; write(tab); }
      return;
    }
    if (tab !== kept) tabStore.settings.update({ appearance: kept });
  }, [kept, tab, write, tabStore]);
  const colorScheme = useMemo(() => ({ preference, onPreferenceChange: (value: Appearance) => {
    carried.current = true;
    tabStore.settings.update({ appearance: value });
    write?.(value);
  } }), [preference, tabStore, write]);
  return { colorScheme, scheme };
}

/**
 * The host's note that the page before this one followed an update through its engine's restart, and the release it
 * followed it from (the tab's session storage on the web; the realm an app's shell shares, else the frame's session
 * storage, in the CAD app): read once as the page starts, then forgotten.
 */
export interface FollowedUpdateNote {
  /** The release the page this one replaced followed an update from, or null. Only read: React renders twice in strict mode. */
  read(): string | null;
  /** The note gone: taken by the page loaded. */
  forget(): void;
}

/** What the host says of the update the page followed through its engine's restart, and what to do once one answers on another release. */
export interface ShellUpdate {
  /** The host's note of an update the page before this one followed, which the page goes on following. */
  followed?: FollowedUpdateNote;
  /** The engine answered on another release after an update the page followed: the host loads the page again into it. */
  onRestarted(reply: UpdateReply): void;
  /** A host app that reads a release's skills only in a new session suggests restarting it. */
  restartForSkills?: boolean;
  /** False where the host started with no description of the engine (a launch that carried none): it is read once. */
  described?: boolean;
  /**
   * False where the host shows no update button (the CAD app: cad updates itself by its hourly check, and a person
   * asks with `cad update`); an update underway is followed and a failed one is the alert all the same.
   */
  button?: boolean;
}

/**
 * The pieces of a `ViewerHost` a page's engine answers: its file actions and the usage it counts, and Send feedback
 * only where the engine offers it to whoever asks (`feedbackOf`), so no Feedback, Send feedback or Report bug is shown
 * where pressing it would be refused.
 */
export type ShellHost = Required<Pick<ViewerHost, 'fileActions' | 'usage'>> & Pick<ViewerHost, 'feedback'>;

/**
 * Where a person's report goes (`ViewerHost.feedback`): the workspace's Send feedback while its service names the
 * feature for whoever asks (`GET /api/server`'s `features.feedback`: a computer's service always; the hosted one to a
 * signed-in account, on a deployment that names its API), else none.
 */
export function feedbackOf(workspace: Pick<Workspace, 'feedback'>): ViewerHost['feedback'] {
  const port = workspace.feedback;
  return port ? { send: report => port.send(report), context: () => port.context() } : undefined;
}

/** The person's settings as the shell holds them (`useEngineSettings`): null before they are read. */
interface ShellSettings {
  settings: CadSettings | null;
  /** The settings could not be read, and none are held. */
  unread: boolean;
  /** A change of them, shown at once and kept by the engine. */
  write(change: CadSettingsChange): void;
}

// A change shown before the engine answers it: its values in place, what is added to (`seen`, `dismissed`) added to.
function changed(settings: CadSettings, change: CadSettingsChange): CadSettings {
  return {
    background: change.background ? { mode: change.background.mode } : settings.background,
    navigation: change.navigation ? { gizmo: change.navigation.gizmo } : settings.navigation,
    grid: change.grid ? { show: change.grid.show } : settings.grid,
    language: change.language ? { locale: change.language.locale } : settings.language,
    theme: change.theme ? { mode: change.theme.mode } : settings.theme,
    telemetry: change.telemetry && settings.telemetry ? { ...settings.telemetry, share: change.telemetry.share } : settings.telemetry,
    auto_update: change.auto_update && settings.auto_update ? { on: change.auto_update.on } : settings.auto_update,
    share: change.share && settings.share ? { on: change.share.on } : settings.share,
    community: change.community ? { ...(settings.community ?? { donate: true, discord: true }), ...change.community } : settings.community,
    whats_new: change.whats_new && settings.whats_new
      ? { ...settings.whats_new, seen: [...new Set([...settings.whats_new.seen, ...change.whats_new.seen])] } : settings.whats_new,
    notices: change.notices ? { dismissed: [...new Set([...settings.notices.dismissed, ...change.notices.dismissed])] } : settings.notices,
  };
}

/**
 * The person's settings, ONE state for the page: read once (or as the host already read them, for its first paint),
 * written through the engine, and read again when the engine says they changed elsewhere (a `settings` event other than what is held). An older value never replaces a
 * newer one: what is shown is replaced only by the answer of the request started last (a read or a write; an earlier
 * one's answer is let go), a `settings` event is never taken as a value (a replay of the stream's last event to a new
 * watch may be older than a write answered since), only as a reason to read, and that read waits for a write under way
 * to be answered, so it is started after the write is kept. Writes are sent one after another, in the order they were
 * made, so the engine keeps the last of rapid choices. A write that fails is read back.
 */
function useEngineSettings(workspace: Workspace, initial: CadSettings | null): ShellSettings {
  const [settings, setSettings] = useState<CadSettings | null>(initial);
  const [unread, setUnread] = useState(false);
  const held = useRef<CadSettings | null>(initial);
  // The workspace whose settings the host handed: not read again for it (a change since is the stream's to say).
  const handed = useRef<Workspace | null>(initial ? workspace : null);
  const turn = useRef(0);
  const writing = useRef(0);
  const stale = useRef(false);
  const writes = useRef<Promise<unknown>>(Promise.resolve());
  const show = useCallback((next: CadSettings) => { held.current = next; setSettings(next); }, []);
  const read = useCallback(() => {
    if (writing.current) { stale.current = true; return; }
    stale.current = false;
    const mine = ++turn.current;
    void workspace.settings.read().then(next => { if (mine === turn.current) show(next); }, () => { if (!held.current) setUnread(true); });
  }, [workspace, show]);
  useEffect(() => {
    if (handed.current !== workspace) read();
    return workspace.watch({}, change => {
      if (change.type === 'settings' && JSON.stringify(change.settings) !== JSON.stringify(held.current)) read();
    });
  }, [workspace, read]);
  const write = useCallback((change: CadSettingsChange) => {
    const mine = ++turn.current;
    writing.current += 1;
    if (held.current) show(changed(held.current, change));
    const sent = writes.current.then(() => workspace.settings.write(change));
    writes.current = sent.catch(() => {});
    // A backend that did not answer kept nothing: the change stays on this page, as it is shown, and the line beside
    // the control the person used says it needs the backend (`sayUnreachable`); the backend's own settings come back
    // with it. Any other failure is read again.
    void sent.then(next => { if (mine === turn.current) show(next); }, error => { if (!sayUnreachable(error)) stale.current = true; })
      .finally(() => { writing.current -= 1; if (!writing.current && stale.current) read(); });
  }, [workspace, show, read]);
  return useMemo(() => ({ settings, unread, write }), [settings, unread, write]);
}

const EMPTY: readonly string[] = Object.freeze([]);

/** One of the person's Settings rows as the viewer takes it: the value, and its change. */
export interface DisplaySetting<Value> { value: Value; onChange(value: Value): void }
/**
 * Settings' Model view rows: the model area's Background, the corner's Navigation and Show grid. Each
 * is the person's for every file and every CAD view of both apps, kept by the engine (`/api/settings`), at its default
 * until the settings are read: System, the axis balls, the grid shown.
 */
export interface ViewerDisplay {
  background: DisplaySetting<ViewportBackground>;
  navigation: DisplaySetting<NavigationGizmo>;
  grid: DisplaySetting<boolean>;
}

/** Settings' Community: whether the navbar shows Donate and Discord, each the person's for every CAD view, shown by default. */
export interface ViewerCommunity {
  donate: DisplaySetting<boolean>;
  discord: DisplaySetting<boolean>;
}

/** What the viewer shows of the shell (`CadViewerProps.shell`): Settings' rows and the update's button and card. */
export interface ViewerShell {
  /** The host's own on/off settings, Settings' switches: Telemetry, Share by link, Automatic updates. */
  appSettings?: readonly AppSetting[];
  /** The person's Theme: Settings' Theme row. */
  colorScheme?: ColorSchemeSetting;
  /** The person's language: Settings' Language row. */
  language?: LanguageSetting;
  /** The update button, outermost in the navbar. */
  update?: ReactNode;
  /** A failed update, or a notice, in the viewer's alert card. */
  alert?: HostAlert | null;
  /** What's new, where the view has the page to say it over. */
  whatsNew?: { entry: string | null; onDismiss(): void };
  /** Settings' Model view rows (Background, Navigation, Show grid). Absent: System, the axis balls and each file's own grid, with no row for the last two. */
  display?: ViewerDisplay;
  /** Whether the navbar shows its Donate and Discord buttons: Settings' Community. Absent: both shown, with no Community section. */
  community?: ViewerCommunity;
}

/** cad's update of itself, where the service runs one (`Workspace.update`); refused in a sentence where it runs none. */
const updateOf = async (workspace: Workspace) => workspace.update ?? Promise.reject(new Error('This service does not update cad.'));

export function useViewerShell({ workspace, tabStore, system, preferred, settings: handed = null, clipboard, origin = null, update: updates }: {
  workspace: Workspace;
  tabStore: TabStore;
  /** The colour scheme a person's System choice means: the operating system's on the web, the host app's in its frame. */
  system: 'light' | 'dark';
  /** The languages the context prefers, best first (the browser's, the host app's before them). */
  preferred: readonly (string | undefined)[];
  /** The person's settings as the host already read them, so the page's first paint is in their language: not read again. */
  settings?: CadSettings | null;
  /** The host's clipboard, which Copy path and Copy link write to. */
  clipboard: Pick<ClipboardPort, 'writeText'>;
  /** The engine's own origin, which Copy link's address starts with (the page's own on the web; a launch's page's in an app's frame); none: no Copy link. */
  origin?: string | (() => string) | null;
  update: ShellUpdate;
}) {
  // The person's settings: one state, and Settings' rows and What's new over it.
  const { settings, unread, write } = useEngineSettings(workspace, handed);
  const choose = useCallback((locale: string | null) => write({ language: { locale } }), [write]);
  const { locale, language } = useLanguage(settings ? settings.language.locale : undefined, choose, { preferred });
  useEffect(() => { document.documentElement.lang = locale; }, [locale]);
  const answer = useCallback((share: boolean) => write({ telemetry: { share } }), [write]);
  const { appSettings: telemetry } = useAnalyticsConsent((settings?.telemetry ?? null) as AnalyticsConsent | null, answer, locale);
  // Settings' other switches the engine keeps: whether sharing is on (Privacy), and whether cad updates itself
  // (Updates), each where the engine says it (none where cad cannot update itself, or for the CAD app).
  const sharing = settings?.share ?? null;
  const automatic = settings?.auto_update ?? null;
  const appSettings = useMemo<AppSetting[] | undefined>(() => {
    const t = translator(locale);
    const rows: AppSetting[] = [...(telemetry ?? []),
      ...(sharing ? [{ id: 'sharing', section: 'privacy' as const, label: t('settings.sharing'), info: t('settings.sharingInfo'), checked: sharing.on,
        onCheckedChange: (on: boolean) => write({ share: { on } }) }] : []),
      ...(automatic ? [{ id: 'autoUpdate', section: 'updates' as const, label: t('settings.autoUpdate'), info: t('settings.autoUpdateInfo'),
        checked: automatic.on, onCheckedChange: (on: boolean) => write({ auto_update: { on } }) }] : [])];
    return rows.length ? rows : undefined;
  }, [telemetry, sharing, automatic, locale, write]);
  const see = useCallback((seen: readonly string[]) => write({ whats_new: { seen } }), [write]);
  const whatsNew = useWhatsNew(settings?.whats_new ?? null, see);
  // The notices dismissed: none where the settings cannot be read (a notice is said rather than lost).
  const dismissed = settings ? settings.notices.dismissed : unread ? EMPTY : null;
  const notices = useMemo(() => ({ dismissed, dismiss: (id: string) => write({ notices: { dismissed: [id] } }) }), [dismissed, write]);
  // Settings' Model view rows: their defaults until the settings are read, a change shown at once and kept.
  const backgroundMode = settings?.background.mode ?? 'system';
  const gizmo = settings?.navigation.gizmo ?? 'axes';
  const showGrid = settings?.grid.show ?? true;
  const display = useMemo<ViewerDisplay>(() => ({
    background: { value: backgroundMode, onChange: mode => write({ background: { mode } }) },
    navigation: { value: gizmo, onChange: next => write({ navigation: { gizmo: next } }) },
    grid: { value: showGrid, onChange: show => write({ grid: { show } }) },
  }), [backgroundMode, gizmo, showGrid, write]);
  // Settings' Community: the navbar's Donate and Discord, each shown until the person hides it (and where the engine
  // does not say).
  const donate = settings?.community?.donate ?? true;
  const discord = settings?.community?.discord ?? true;
  const community = useMemo<ViewerCommunity>(() => ({
    donate: { value: donate, onChange: shown => write({ community: { donate: shown } }) },
    discord: { value: discord, onChange: shown => write({ community: { discord: shown } }) },
  }), [donate, discord, write]);

  // cad's own update: the engine's facts the host started with (none: it is read once, here), then as the engine says
  // them (`engine` events); the host's note of an update followed through a restart is taken as the page starts.
  const [followed] = useState(() => updates.followed?.read() ?? null);
  useEffect(() => { updates.followed?.forget(); }, []);
  const [server, setServer] = useState(() => (updates.described === false ? null : workspace.server));
  const calls = useMemo<UpdateCalls>(() => ({ read: () => workspace.engine.read().then(read => { setServer(read); return read; }),
    start: () => updateOf(workspace).then(update => update.run()), dismiss: at => updateOf(workspace).then(update => update.dismiss(at)),
    changes: onReply => workspace.watch({}, change => { if (change.type === 'engine') onReply(change.engine); }) }), [workspace]);
  const [initial] = useState(() => server);
  const updater = useUpdate(calls, initial, { instance: initial?.instance, followed, notices,
    restartForSkills: updates.restartForSkills ?? false, onRestarted: updates.onRestarted });

  // The theme: the person's, which a tab's choice an earlier release kept is carried over to; the tab's alone where
  // the engine keeps none (an earlier engine's).
  const kept = settings === null ? undefined : settings.theme;
  const keepsTheme = kept !== null;
  const themeMode = kept ? kept.mode as Appearance | null : undefined;
  const writeTheme = useCallback((mode: Appearance) => write({ theme: { mode } }), [write]);
  const person = useMemo<PersonTheme | null>(() => (keepsTheme ? { mode: themeMode, write: writeTheme } : null), [keepsTheme, themeMode, writeTheme]);
  const { colorScheme, scheme } = useAppearance(tabStore, system, person);

  // The host's ports the engine answers: the file menu's (Copy path, Reveal, Copy link, Open in), what a person
  // used, counted where the engine counts usage, and Send feedback and Report bug, which an engine forwards to
  // text-to-cad's API (the CAD app's frame reaches nothing else) where it offers them to this person (`feedbackOf`);
  // made again once the engine's description is.
  const host = useMemo<ShellHost>(() => {
    const feedback = feedbackOf(workspace);
    return {
      fileActions: createCadFileActions({ workspace, clipboard, origin }),
      usage: { used: feature => { if (feature === 'quickEdit') workspace.usage?.activity({ quickEdit: true }); },
        controls: counts => workspace.usage?.activity({ controls: counts }) },
      ...(feedback ? { feedback } : {}),
    };
  }, [workspace, clipboard, origin, server]);
  const updating = updater.phase.phase !== 'idle';
  const offered = updates.button !== false && workspace.update !== null;
  const button = useMemo(() => (offered && updater.shown ? createElement(UpdateButton, { state: updater.state, phase: updater.phase, onUpdate: updater.update }) : null),
    [offered, updater.shown, updater.state, updater.phase, updater.update]);
  const viewer = useMemo<ViewerShell>(() => ({ appSettings, colorScheme, language, update: button, alert: updater.alert, display, community,
    ...(updating ? {} : { whatsNew: { entry: whatsNew.entry, onDismiss: whatsNew.dismiss } }) }),
  [appSettings, colorScheme, language, button, updater.alert, display, community, updating, whatsNew.entry, whatsNew.dismiss]);
  return { settings, write, locale, updater, scheme, host, viewer };
}
