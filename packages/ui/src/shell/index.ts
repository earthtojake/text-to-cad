import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import type { Workspace } from '@cad/core/client';
import { createCadFileActions } from '../cad-viewer/catalog.js';
import { useAnalyticsConsent } from '../consent/useAnalyticsConsent.js';
import type { ClipboardPort, PromptFiles, ViewerHost } from '../host/types.js';
import { useLanguage } from '../i18n/useLanguage.js';
import type { Appearance, TabStore } from '../tab-store/index.js';
import { useUpdate, type UpdateCalls, type UpdateReply } from '../update/useUpdate.js';
import { useWhatsNew } from '../whats-new/useWhatsNew.js';

/**
 * `@cad/ui/shell`: what every page with an engine behind it does the same way, whichever app it is -- ONE
 * implementation over its engine's `Workspace`, each app keeping only what is its own (the web's address, downloads
 * and clipboard; the CAD app's launch, sync and the agent's link). The person's settings (their language, their usage
 * stats answer, What's new, the notices they dismissed), read once and again as they change (the engine's `settings`
 * events), never on a page's focus; cad's update (`useUpdate` over the engine's facts, heard as they change); the
 * appearance (the tab's choice over the system's colour scheme, on the document); and the host's ports a view's
 * engine answers (its file actions, the usage it counts, how a Quick Edit names this computer's files).
 */

/**
 * The appearance: the tab's choice (Light, Dark), else the system's (`system`: the operating system's on the web, the
 * host app's in its frame), on the document -- the class the styles compile against and the property native controls
 * read -- and the app menu's Theme row (`colorScheme`). Every page's, a share's too.
 */
export function useAppearance(tabStore: TabStore, system: 'light' | 'dark') {
  const settings = useSyncExternalStore(tabStore.settings.subscribe, tabStore.settings.getSnapshot, tabStore.settings.getSnapshot);
  const preference: Appearance = settings.appearance;
  const scheme: 'light' | 'dark' = preference === 'light' || preference === 'dark' ? preference : system;
  useEffect(() => {
    document.documentElement.classList.toggle('dark', scheme === 'dark');
    document.documentElement.style.colorScheme = scheme;
  }, [scheme]);
  const colorScheme = useMemo(() => ({ preference, onPreferenceChange: (value: Appearance) => tabStore.settings.update({ appearance: value }) }),
    [preference, tabStore]);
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
}

/** The pieces of a `ViewerHost` a page's engine answers. */
export type ShellHost = Required<Pick<ViewerHost, 'fileActions' | 'usage' | 'promptFiles'>>;

export function useViewerShell({ workspace, tabStore, system, preferred, initialLanguage = null, clipboard, origin = null, update: updates }: {
  workspace: Workspace;
  tabStore: TabStore;
  /** The colour scheme a person's System choice means: the operating system's on the web, the host app's in its frame. */
  system: 'light' | 'dark';
  /** The languages the context prefers, best first (the browser's, the host app's before them). */
  preferred: readonly (string | undefined)[];
  /** The person's language as the host already read it, so the page's first paint is in it. */
  initialLanguage?: string | null;
  /** The host's clipboard, which Copy path and Copy link write to. */
  clipboard: Pick<ClipboardPort, 'writeText'>;
  /** The engine's own origin, which Copy link's address starts with (the page's own on the web; a launch's page's in an app's frame); none: no Copy link. */
  origin?: string | (() => string) | null;
  update: ShellUpdate;
}) {
  // The person's settings, as they change: one subscription for the hooks that read them.
  const settingsChanged = useCallback((onChange: () => void) => workspace.watch({}, change => { if (change.type === 'settings') onChange(); }),
    [workspace]);
  const language = useCallback((locale?: string | null) => (locale === undefined ? workspace.settings.read()
    : workspace.settings.write({ language: { locale } })).then(settings => settings.language), [workspace]);
  const consent = useCallback((share?: boolean) => (share === undefined ? workspace.settings.read()
    : workspace.settings.write({ telemetry: { share } })).then(settings => settings.telemetry), [workspace]);
  const whatsNewCall = useCallback((seen?: readonly string[]) => (seen === undefined ? workspace.settings.read()
    : workspace.settings.write({ whats_new: { seen } })).then(settings => settings.whats_new), [workspace]);
  const dismissals = useCallback((dismissed?: readonly string[]) => (dismissed === undefined ? workspace.settings.read()
    : workspace.settings.write({ notices: { dismissed } })).then(settings => settings.notices.dismissed), [workspace]);
  const { locale, language: languageSetting } = useLanguage(language, { preferred, initial: initialLanguage, changes: settingsChanged });
  useEffect(() => { document.documentElement.lang = locale; }, [locale]);
  const { appSettings } = useAnalyticsConsent(consent, locale, settingsChanged);
  const whatsNew = useWhatsNew(whatsNewCall, settingsChanged);

  // cad's own update: the engine's facts the host started with, then as the engine says them (`engine` events); the
  // host's note of an update followed through a restart is taken as the page starts.
  const [followed] = useState(() => updates.followed?.read() ?? null);
  useEffect(() => { updates.followed?.forget(); }, []);
  const calls = useMemo<UpdateCalls>(() => ({ read: () => workspace.engine.read(), start: () => workspace.engine.update(),
    dismiss: at => workspace.engine.dismissUpdate(at),
    changes: onReply => workspace.watch({}, change => { if (change.type === 'engine') onReply(change.engine); }) }), [workspace]);
  const [initial] = useState(() => workspace.server);
  const updater = useUpdate(calls, initial, { instance: initial.instance, followed, notices: dismissals,
    restartForSkills: updates.restartForSkills ?? false, onRestarted: updates.onRestarted });

  const { colorScheme, scheme } = useAppearance(tabStore, system);

  // The host's ports the engine answers: the file menu's (Copy path, Reveal, Copy link, Open in), what a person used,
  // counted where the engine counts usage, and the folders a Quick Edit names this computer's files from (the folder
  // of the latest launch, else the person's home), read as each is sent.
  const host = useMemo<ShellHost>(() => ({
    fileActions: createCadFileActions({ workspace, clipboard, origin }),
    usage: { used: feature => { if (feature === 'quickEdit') workspace.activity({ quickEdit: true }); },
      controls: counts => workspace.activity({ controls: counts }) },
    promptFiles: { folders: () => workspace.engine.read().then(server => ({ ...(server.start ? { start: server.start } : {}),
      ...(server.home ? { home: server.home } : {}) })) } satisfies PromptFiles,
  }), [workspace, clipboard, origin]);
  return { locale, language: languageSetting, appSettings, whatsNew, updater, colorScheme, scheme, host };
}
