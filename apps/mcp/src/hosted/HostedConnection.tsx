import { useSyncExternalStore } from 'react';
import type { HostedAddress } from '@cad/core/client';
import type { Bridge } from '../host/bridge';
import { declaresOpenLinks, type Channel } from '../host/channel';
import type { Server } from '../host/server';
import { viewerPage } from '../host/unreachable.js';
import { noticeTranslator, Unreachable } from '../Notice';
import HostedView from './HostedView';
import type { HostedLaunch } from './launch';

/**
 * The hosted view while its host carries its calls to the MCP server; else the notice the computer's app shows
 * (`Connection.tsx`'s), linking the document's page instead: the host refused a call before any came back.
 */
export default function HostedConnection({ bridge, server, channel, launch, address }: {
  bridge: Bridge; server: Server; channel: Channel; launch: HostedLaunch; address: HostedAddress;
}) {
  const state = useSyncExternalStore(channel.subscribe, () => channel.state, () => channel.state);
  if (state === 'none') {
    const open = declaresOpenLinks(bridge.hostCapabilities)
      ? (url: string) => { void bridge.request('ui/open-link', { url }).catch(() => { window.open(url, '_blank', 'noopener,noreferrer'); }); return true; }
      : undefined;
    return <div className="h-svh">
      <Unreachable page={viewerPage(launch)} model refused={null} open={open} t={noticeTranslator(bridge.hostContext.locale)} />
    </div>;
  }
  return <HostedView bridge={bridge} server={server} address={address} link={launch.model} />;
}
