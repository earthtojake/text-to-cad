import { useSyncExternalStore } from 'react';
import App from './App';
import type { Bridge } from './host/bridge';
import { declaresOpenLinks, type Channel } from './host/channel';
import { viewerPage } from './host/unreachable.js';
import type { Launch, Refusal, Server } from './host/server';
import { Unreachable, noticeTranslator } from './Notice';

function Unconnected({ bridge, launch, refused = null }: { bridge: Bridge; launch: Launch; refused?: Refusal | null }) {
  // Through the host where it opens links; else the link opens as an ordinary one.
  const open = declaresOpenLinks(bridge.hostCapabilities)
    ? (url: string) => { void bridge.request('ui/open-link', { url }).catch(() => { window.open(url, '_blank', 'noopener,noreferrer'); }); return true; }
    : undefined;
  return <div className="h-svh">
    <Unreachable page={viewerPage(launch)} model={launch.page === 'viewer'} refused={refused} open={open}
      t={noticeTranslator(bridge.hostContext.locale)} />
  </div>;
}

/**
 * The view, while its host carries its calls to CAD's server (`host/channel.ts`), each viewer request a
 * `cad_http` call; else the notice that it cannot connect, which links the viewer's page instead
 * (`Unreachable`): the host refused a call before any came back, or CAD's server refused the view's
 * capability (`Channel.refusal`), in its own words for a view opened before CAD restarted.
 */
export default function Connection({ bridge, server, channel, launch }: {
  bridge: Bridge; server: Server; channel: Channel; launch: Launch;
}) {
  const state = useSyncExternalStore(channel.subscribe, () => channel.state, () => channel.state);
  const refusal = useSyncExternalStore(channel.subscribe, () => channel.refusal, () => channel.refusal);
  // CAD's server refused the view's capability: whatever was drawn goes, as nothing it asks can be answered.
  if (refusal) return <Unconnected bridge={bridge} launch={launch} refused={refusal} />;
  // The host refused a call before any came back: it carries none.
  if (state === 'none') return <Unconnected bridge={bridge} launch={launch} />;
  return <App bridge={bridge} server={server} launch={launch} />;
}
