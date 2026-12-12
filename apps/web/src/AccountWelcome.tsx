import { useEffect, useState } from 'react';
import { Box, KeyRound } from 'lucide-react';
import { readConnectGuide, type ConnectGuide } from '@cad/core/connect';
import { Button } from '@cad/ui/primitives/button';
import { useI18n } from '@cad/ui/i18n';
import { GetStarted } from './GetStarted';
import type { WorkspaceAccount } from '@cad/core/client';

/**
 * The home of an account with no model in it yet (`LibraryOptions.welcome`): Get started over the guide to connecting
 * an agent the service keeps (`account.guide`), and, until it is read or where the service keeps none, the short of it
 * (`AccountHelp`).
 */
export function AccountWelcome({ account }: { account: WorkspaceAccount }) {
  const [guide, setGuide] = useState<ConnectGuide | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    account.guide({ signal: controller.signal }).then(text => { if (text) setGuide(readConnectGuide(text)); }, () => {});
    return () => controller.abort();
  }, [account]);
  return guide ? <GetStarted guide={guide} /> : <AccountHelp account={account} />;
}

/**
 * How a person's agent reaches the service, in short (a coding agent takes the plugin, a chat app adds the service's
 * server as a connector), the way to the page that says how in full (`account.install`), and to a personal token,
 * which a script or CI signs in with (the account's page makes one: `account.manage`).
 */
export function AccountHelp({ account }: { account: Pick<WorkspaceAccount, 'install' | 'manage'> }) {
  const { t } = useI18n();
  return <div className="flex flex-col items-center gap-4 p-4 text-center" data-account-help="">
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
    <Button asChild variant="outline" size="control"><a href={account.install} className="no-underline" data-account-install="">{t('hosted.welcome.install')}</a></Button>
    <p className="m-0 flex flex-wrap items-center justify-center gap-x-2 text-muted-foreground">
      <span>{t('hosted.welcome.token')}</span>
      <a href={account.manage} className="inline-flex items-center gap-1 text-foreground" data-account-token=""><KeyRound className="size-3.5" aria-hidden="true" />
        {t('hosted.welcome.makeToken')}</a>
    </p>
  </div>;
}
