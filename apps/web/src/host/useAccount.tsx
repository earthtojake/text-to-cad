import { useEffect, useMemo, useState } from 'react';
import { fileLabel } from '@cad/ui/cad-viewer';
import type { AccountPort } from '@cad/ui/host';
import type { LibraryAction, LibraryOptions } from '@cad/ui/library';
import type { HomeRow, Workspace } from '@cad/core/client';
import { useI18n } from '@cad/ui/i18n';
import { AccountWelcome } from '../AccountWelcome';
import type { WebClipboard } from './clipboard';

/**
 * What the page shows of the account it is signed in to, on a service whose documents are one's (the workspace's
 * `account`; nothing where it is null, a computer's): the account in the navbar (`account`: null until it is read,
 * and for a visitor, signed in to no one), and the home as the account's (`library`): its empty home the guide to
 * connecting an agent, and a document's own items where its row says it is an account's (it carries `shared`): its
 * share made and its link copied, its link copied, its share stopped, each change asked first where it is past
 * undoing. A document the people who run the service took down (`takenDown`) says so on its line, and its items say
 * why, and where to contest it, in place of sharing it. What changed is heard on the event socket, as every change is.
 */
/** The service's reasons for a takedown, each said by `hosted.takedown.<reason>`; any other is said as `other`. */
const TAKEDOWN_REASONS = new Set(['illegal', 'copyright', 'malware', 'harassment', 'csam', 'other']);

/** The browser leaves for `href`: the sign-in page once signed out, a letter to the service's address. */
const leave = (href: string) => window.location.assign(href);

export function useAccount(workspace: Workspace, clipboard: Pick<WebClipboard, 'writeText'>,
  go: (href: string) => void = leave): { account: AccountPort | null; library?: LibraryOptions } {
  const { t } = useI18n();
  const of = workspace.account;
  const [account, setAccount] = useState<AccountPort | null>(null);
  useEffect(() => {
    if (!of) return undefined;
    const controller = new AbortController();
    of.who({ signal: controller.signal }).then(read => setAccount(read ? { ...read, signOut: () => of.signOut().then(go) } : null), () => {});
    return () => controller.abort();
  }, [of, go]);
  const library = useMemo<LibraryOptions | undefined>(() => {
    if (!of) return undefined;
    return {
      welcome: <AccountWelcome account={of} />,
      note: (row: HomeRow) => (row.takenDown ? t('hosted.home.takenDown') : row.shared ? t('hosted.home.shared') : null),
      actions(row: HomeRow): LibraryAction[] {
        if (typeof row.shared !== 'boolean') return [];
        const name = fileLabel(row.name);
        const reason = row.takenDown ? (TAKEDOWN_REASONS.has(row.takenDown.reason) ? row.takenDown.reason : 'other') : '';
        return row.takenDown ? [
          { id: 'taken-down', label: t('hosted.home.whyTakenDown'), confirm: { title: t('hosted.home.takenDownTitle', { name }),
            description: t('hosted.home.takenDownBody', { reason: t(`hosted.takedown.${reason}`), address: of.contact }),
            action: t('hosted.home.takenDownAction') },
          perform: () => { go(`mailto:${of.contact}?${new URLSearchParams({ subject: `Takedown of ${row.id}` })}`); } },
        ] : row.shared ? [
          { id: 'copy-link', label: t('hosted.home.copyLink'), perform: () => clipboard.writeText(row.path) },
          { id: 'unshare', label: t('hosted.home.unshare'), confirm: { title: t('hosted.home.unshareTitle', { name }),
            description: t('hosted.home.unshareBody'), action: t('hosted.home.unshareAction') },
          perform: () => of.share(row.id, false).then(() => {}) },
        ] : [
          // The write starts in the press that asked for it (a browser refuses one begun after the share's request),
          // and is filled in with the link the share answers.
          { id: 'share', label: t('hosted.home.share'), perform: () => clipboard.writeText(of.share(row.id, true).then(shared => shared.link)) },
        ];
      },
    };
  }, [of, clipboard, t, go]);
  return { account, library };
}
