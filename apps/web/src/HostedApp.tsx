import { useEffect, useMemo, useState } from 'react';
import { Box, KeyRound } from 'lucide-react';
import { CadViewer, fileLabel, type CadViewerProps } from '@cad/ui/cad-viewer';
import { createLiveRegistry, type AccountPort, type HistoryPort, type NavigationTarget, type PromptSubject, type ViewStep } from '@cad/ui/host';
import type { LibraryAction, LibraryOptions, LibraryRow } from '@cad/ui/library';
import type { TabStore } from '@cad/ui/tab-store';
import type { CadDocument, CadService, HostedClient } from '@cad/core/client';
import { Button } from '@cad/ui/primitives/button';
import { translateIn, useI18n } from '@cad/ui/i18n';
import { usePageShell } from './BundleApp';
import { GetStarted, pageGuide } from './GetStarted';
import { createBrowserDownloads } from './host/downloads';
import { pageClipboard } from './host/clipboard';
import { createNewTabOpener } from './host/newTab.js';
import { HOSTED_MARK, SIGNED_OUT } from './host/hosted.js';
import { HOME_PATH, hostedChanges, hostedWorkspace, readAccount, signinFor, signOut } from './host/hostedHome.js';

/** Where the service's page on how to connect an agent is. */
export const INSTALL_PATH = '/install';
/** Where the account's own page is: its tokens, files and shares, and deleting it. */
export const ACCOUNT_PATH = '/account';

type HostedWorkspace = ReturnType<typeof hostedWorkspace>;

/**
 * The page's history over the service's own pages, each a page load of its own: the home at `/home`, a document at
 * `/d/<id>` (the one on screen at the page's own address, as the view names it by its file). Going elsewhere is the
 * browser going there; nothing moves in place, so the browser's Back and Forward are the history.
 */
export function hostedHistory(step: ViewStep, here: string, go: (href: string) => void = href => window.location.assign(href)): HistoryPort {
  const hrefOf = (to: ViewStep) => (to.document ? (to.document === step.document ? here : `/d/${encodeURIComponent(to.document)}`) : HOME_PATH);
  return { current: () => step, subscribe: () => () => {}, go: to => go(hrefOf(to)), hrefOf };
}

/**
 * The page's CAD service: the document's own (a document's page: `client`), and any other the view asks for (a row of
 * the home, of the search) answered by its id alone, read nowhere, since every document opens at its own page and the
 * view goes there as soon as it has it (`hostedHistory`). The home has no document of its own, and nothing to read.
 */
export function pageClient(client: HostedClient | null): CadService {
  const named = (ref: string) => ({ id: ref, name: '' }) as unknown as CadDocument;
  const documents = { open: (ref: string, options?: { signal?: AbortSignal; keep?: boolean }) =>
    (client && ref === client.file ? client.documents.open(ref, options) : Promise.resolve(named(ref))) };
  if (client) return Object.create(client, { documents: { value: documents } }) as CadService;
  return { documents, events: null, viewCore: () => { throw new Error('The home reads no model.'); }, dispose() {} };
}

/**
 * The home with nothing in it, on a page that carries no guide to connecting an agent (`pageGuide`: the service's
 * page carries one, and its home is `GetStarted`): how a person's agent reaches it, in short (a coding agent takes
 * the plugin, a chat app adds the service's server as a connector), the way to the page that says how in full
 * (`/install`), and to a personal token, which a script or CI signs in with (the account's page makes one).
 */
export function HostedWelcome() {
  const { t } = useI18n();
  return <div className="flex flex-col items-center gap-4 p-4 text-center" data-hosted-welcome="">
    <span className="grid size-[calc(var(--cad-control)*2)] place-items-center rounded-lg border border-border bg-card text-muted-foreground" aria-hidden="true">
      <Box className="size-5" /></span>
    <div className="flex max-w-md flex-col gap-1">
      <h2 className="m-0 font-medium text-foreground">{t('hosted.welcome.title')}</h2>
      <p className="m-0 text-muted-foreground">{t('hosted.welcome.body')}</p>
    </div>
    <ul className="m-0 flex max-w-md list-none flex-col gap-1 p-0 text-foreground">
      <li>{t('hosted.welcome.coding')}</li>
      <li>{t('hosted.welcome.chat')}</li>
    </ul>
    <Button asChild variant="outline" size="control"><a href={INSTALL_PATH} className="no-underline" data-hosted-install="">{t('hosted.welcome.install')}</a></Button>
    <p className="m-0 flex flex-wrap items-center justify-center gap-x-2 text-muted-foreground">
      <span>{t('hosted.welcome.token')}</span>
      <a href={ACCOUNT_PATH} className="inline-flex items-center gap-1 text-foreground" data-hosted-token=""><KeyRound className="size-3.5" aria-hidden="true" />
        {t('hosted.welcome.makeToken')}</a>
    </p>
  </div>;
}

/**
 * A document's actions on the home (`LibraryOptions.actions`), as the service takes them from the browser: a shared
 * document's link copied, its share stopped, and the document deleted, each change asked first and the list read
 * again after. Making a share is a computer's (`cad push --share`): the service takes no browser's.
 */
function useLibrary(workspace: HostedWorkspace, onSignedOut: () => void): LibraryOptions {
  const { t } = useI18n();
  const changes = useMemo(() => hostedChanges(), []);
  // The guide to connecting an agent, where the page carries it: with no model yet, the home is how to get the first.
  const guide = useMemo(() => pageGuide(), []);
  return useMemo(() => {
    const after = (done: Promise<void>) => done.then(() => workspace.changed(), (error: { code?: string }) => {
      if (error?.code === SIGNED_OUT) onSignedOut();
      throw error;
    });
    return {
      flat: true,
      welcome: guide ? <GetStarted guide={guide} /> : <HostedWelcome />,
      note: (row: LibraryRow) => (workspace.entry(row.id)?.share ? t('hosted.home.shared') : null),
      actions(row: LibraryRow): LibraryAction[] {
        const share = workspace.entry(row.id)?.share as { id: string; link: string } | null | undefined;
        return [
          ...(share ? [
            { id: 'copy-link', label: t('hosted.home.copyLink'), perform: () => pageClipboard.writeText(share.link) },
            { id: 'unshare', label: t('hosted.home.unshare'), confirm: { title: t('hosted.home.unshareTitle', { name: fileLabel(row.name) }),
              description: t('hosted.home.unshareBody'), action: t('hosted.home.unshareAction') }, perform: () => after(changes.deleteShare(share.id)) },
          ] : []),
          { id: 'delete', label: t('hosted.home.delete'), destructive: true, confirm: { title: t('hosted.home.deleteTitle', { name: fileLabel(row.name) }),
            description: t('hosted.home.deleteBody'), action: t('hosted.home.deleteAction') }, perform: () => after(changes.deleteDocument(row.id)) },
        ];
      },
    };
  }, [workspace, changes, guide, onSignedOut, t]);
}

/**
 * The hosted service's pages of an account's own: its home (`/home`: `client` null) and a document of it (`/d/<id>`,
 * its `client`), the viewer's own home and sidebar over the account (`hostedWorkspace`: its documents, flat, the last
 * changed first, no projects), and the account in the sidebar's foot beside Settings (`readAccount`: who, what it used,
 * its page, Sign out). A document opens at its own page and the logo, the service's mark, goes home, each a page load. What else the page
 * has is a share's (`usePageShell`), and a document's exports and prompts are its, as on a share's page.
 */
export default function HostedApp({ client, tabStore, language = null, promptSubject, sharedFiles }: {
  client: HostedClient | null; tabStore: TabStore; language?: string | null; promptSubject?: PromptSubject; sharedFiles?: { url: string } }) {
  const here = window.location.pathname;
  const toSignin = useMemo(() => () => window.location.assign(signinFor(here)), [here]);
  const workspace = useMemo(() => hostedWorkspace({ onSignedOut: toSignin }), [toSignin]);
  const service = useMemo(() => pageClient(client), [client]);
  const history = useMemo(() => hostedHistory({ document: client?.file ?? '', place: { view: 'recents' } }, here), [client, here]);
  const live = useMemo(() => createLiveRegistry(), []);
  const library = useLibrary(workspace, toSignin);
  const { shell, host: pageHost, locale } = usePageShell(tabStore, language);
  // The account, read once the page is up: until it answers, the foot has none.
  const [account, setAccount] = useState<AccountPort | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    readAccount({ signal: controller.signal }).then(read => setAccount({ ...read, signOut: () => signOut() }), (error: { code?: string }) => {
      if (error?.code === SIGNED_OUT) toSignin();
    });
    return () => controller.abort();
  }, [toSignin]);
  const name = client?.document.name ?? '';
  useEffect(() => { document.title = client ? fileLabel(name) || 'text-to-cad' : translateIn(locale, 'home.place.models'); }, [client, name, locale]);
  const exported = Boolean(client?.document.exports);
  const downloads = useMemo(() => (exported ? createBrowserDownloads() : undefined), [exported]);
  const navigation = useMemo(() => ({ openBeside: { kind: 'tab' as const, places: false,
    open: createNewTabOpener({ hrefOf: (target: NavigationTarget) => ('document' in target ? history.hrefOf!({ document: target.document, place: { view: 'recents' } }) : HOME_PATH) }) } }), [history]);
  const host = useMemo<CadViewerProps['host']>(() => ({
    ...pageHost, mark: HOSTED_MARK, account, navigation, ...(promptSubject ? { promptSubject } : {}),
    ...(client && !exported && sharedFiles ? { sharedFiles } : {}), ...(downloads ? { downloads } : {}),
  }), [pageHost, account, navigation, promptSubject, client, exported, sharedFiles, downloads]);
  return <div className="fixed inset-0 flex flex-col overflow-hidden">
    <div className="isolate min-h-0 flex-1">
      <CadViewer client={service} workspace={workspace} library={library} history={history} host={host} tabStore={tabStore} live={live} shell={shell} />
    </div></div>;
}
