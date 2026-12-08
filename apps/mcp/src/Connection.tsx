import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import App from './App';
import type { Bridge, ToolResult } from './host/bridge';
import { appCapability } from './host/capability';
import { createChannel, declaresOpenLinks, declaresServerTools, type Channel } from './host/channel';
import { resume as resumeLaunch } from './host/resume';
import { viewerPage } from './host/unreachable.js';
import { createServer, type Launch, type Refusal, type Server } from './host/server';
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

/** A launch the page is on, and its way to CAD's server: the channel its calls report to, and the server they go through. */
interface Opened { launch: Launch; channel: Channel; server: Server; turn: number }

function opened(bridge: Bridge, launch: Launch, result: ToolResult, turn: number): Opened {
  // Whether the host carries this page's calls to CAD's server: what it declared, until a call says (`host/channel.ts`).
  const channel = createChannel(declaresServerTools(bridge.hostCapabilities));
  // The page's capability, from the launch's own result (`host/capability.ts`). With none, nothing it asks CAD's
  // server can be answered: as refused as a call would be.
  const token = appCapability(result);
  if (!token) channel.refusedCapability('capability');
  return { launch, channel, server: createServer(bridge, token ?? '', channel), turn };
}

/**
 * The view, while its host carries its calls to CAD's server (`host/channel.ts`), each viewer request a `cad_http`
 * call. Where the server refuses the view's capability (`Channel.refusal`: the result it was launched from carried none,
 * or one this server does not take, as a view a chat draws again from a result an earlier release made), the page asks
 * for its launch again, once (`host/resume.ts`; `resumed`: it was asked already), says nothing meanwhile, and starts
 * on the answer as on a launch: the same document, on a capability the server takes. Else the notice that it cannot
 * connect, which links the viewer's page instead (`Unreachable`): the host refused a call before any came back, or
 * the server refused the capability and gave no other.
 */
export default function Connection({ bridge, launch, result, resumed = false, resume = resumeLaunch }: {
  bridge: Bridge; launch: Launch; result: ToolResult; resumed?: boolean; resume?: typeof resumeLaunch;
}) {
  const [current, setCurrent] = useState(() => opened(bridge, launch, result, 0));
  // The launch asked again (`given`), or asked and not given (`failed`): either way, never asked a second time.
  const [given, setGiven] = useState(resumed);
  const [failed, setFailed] = useState(false);
  const asking = useRef(false);
  const { channel } = current;
  const state = useSyncExternalStore(channel.subscribe, () => channel.state, () => channel.state);
  const refusal = useSyncExternalStore(channel.subscribe, () => channel.refusal, () => channel.refusal);
  useEffect(() => {
    if (!refusal || given || asking.current) return;
    asking.current = true;
    void resume(bridge, current.launch).then(fresh => {
      if (!fresh) { setFailed(true); return; }
      setGiven(true);
      setCurrent(opened(bridge, fresh.launch, fresh.result, current.turn + 1));
    });
  }, [bridge, current, given, refusal, resume]);
  // Refused: whatever was drawn goes, as nothing it asks can be answered; nothing is said while its launch is asked.
  if (refusal) return given || failed ? <Unconnected bridge={bridge} launch={current.launch} refused={refusal} /> : null;
  // The host refused a call before any came back: it carries none.
  if (state === 'none') return <Unconnected bridge={bridge} launch={current.launch} />;
  return <App key={current.turn} bridge={bridge} server={current.server} launch={current.launch} />;
}
