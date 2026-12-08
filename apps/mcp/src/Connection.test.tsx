import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { CadViewerProps } from '@cad/ui/cad-viewer';
import Connection from './Connection';
import { HostError } from './host/bridge';
import { createChannel, declaresServerTools } from './host/channel';
import { createServer, type Launch } from './host/server';

// The shared viewer, reduced to whether this page mounted it, and with what client.
const viewer = vi.hoisted(() => ({ props: null as CadViewerProps | null }));
vi.mock('@cad/ui/cad-viewer', async original => ({
  ...await original<object>(),
  CadViewer: (props: CadViewerProps) => { viewer.props = props; return null; },
}));

beforeEach(() => vi.stubGlobal('IntersectionObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); viewer.props = null; });

const PAGE = 'http://127.0.0.1:3245/p/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab?token=1893456000.mac';
// A launch as the engine makes it: its description of itself and its document's read with it, so the view names its
// step at once and asks nothing first.
const launch: Launch = { protocol: 11, page: 'viewer', model: '/work/parts/a.step', surface: 'tab', browser: PAGE,
  server: { instance: 'i1', identityToken: 't1', release: '0.12.0', update: null, notices: [], platform: 'darwin',
    capabilities: { pick: true, pickAny: false, reveal: true, link: true, activity: true, account: false, projects: true, openIn: true } },
  document: { id: '6f1c2a4e-1b2c-5d3e-8f4a-000000000001', kind: 'step', name: 'a.step', version: 'd1', files: [{ name: 'a.step', size: 1, version: 'f1' }],
    exports: [] } as never };
// What a host that draws the page and carries none of its calls answers each tools/call with.
const REFUSAL = 'IPC not available for MCP tool call';

/** A host frame whose every tools/call is answered by `callTool`, with the capabilities it declares. */
function host(hostCapabilities: Record<string, unknown>, callTool: (name: string, args: any) => Promise<any>) {
  const bridge = {
    hostContext: {}, hostCapabilities, hostInfo: {}, notify: vi.fn(), request: vi.fn(async () => ({})), callTool: vi.fn(callTool),
    onToolResult: () => () => {}, onTeardown: () => () => {}, onHostContext: () => () => {},
  };
  const channel = createChannel(declaresServerTools(hostCapabilities));
  const server = createServer(bridge, 'app-capability', channel);
  return { bridge, channel, server };
}
const refuse = async () => { throw new HostError(REFUSAL, -32603); };

it('a host that refuses every call before any comes back gets one plain notice, its link and nothing else', async () => {
  const { bridge, server, channel } = host({ openLinks: {} }, refuse);
  const { container } = render(<Connection bridge={bridge as any} server={server} channel={channel} launch={launch} />);
  // The view draws at once, and goes once a call is refused.
  expect(viewer.props).not.toBeNull();
  await waitFor(() => expect(container.querySelector('[data-cad-unreachable]')).not.toBeNull());
  const notice = screen.getByRole('alert');
  expect(notice.textContent).toContain('This chat can\'t connect to CAD\'s engine. Open the model in your browser instead.');
  const link = screen.getByRole('link', { name: 'Open in browser' });
  expect([link.getAttribute('href'), link.getAttribute('target')]).toEqual([PAGE, '_blank']);
  // No home, no library, and never the host's own words.
  expect(container.textContent).not.toMatch(/IPC|library/i);
  expect(channel.state).toBe('none');
  // The host opens links: the link goes through it.
  act(() => link.click());
  expect(bridge.request).toHaveBeenCalledWith('ui/open-link', { url: PAGE });
});

it('a host that declared it carries calls, and refused them anyway, ends on the same notice; a launch with no page says to ask the agent', async () => {
  const { bridge, server, channel } = host({ serverTools: {} }, refuse);
  const { container } = render(<Connection bridge={bridge as any} server={server} channel={channel} launch={{ ...launch, browser: undefined }} />);
  await waitFor(() => expect(container.querySelector('[data-cad-unreachable]')).not.toBeNull());
  expect(container.textContent).toBe('This chat can\'t connect to CAD\'s engine. Ask your agent to open the model in your browser instead.');
  expect(screen.queryByRole('link')).toBeNull();
});

it('a call CAD\'s server refuses for the view\'s capability ends on the notice and its button, never the server\'s words', async () => {
  const said = { capability: 'Only a CAD view calls this tool.', stale: 'This CAD view was opened before CAD restarted: close it and open CAD again.' };
  for (const refused of ['capability', 'stale'] as const) {
    const { bridge, server, channel } = host({ serverTools: {}, openLinks: {} }, async () => ({
      isError: true, content: [{ type: 'text', text: said[refused] }], structuredContent: { refused } }));
    const { container, unmount } = render(<Connection bridge={bridge as any} server={server} channel={channel} launch={launch} />);
    await waitFor(() => expect(container.querySelector('[data-cad-unreachable]')).not.toBeNull());
    expect(container.textContent).toContain(refused === 'stale'
      ? 'This view was opened before CAD restarted, so it can\'t connect. Ask your agent to show the model again, or open it in your browser.'
      : 'This chat can\'t connect to CAD\'s engine. Open the model in your browser instead.');
    expect(container.textContent).not.toContain(said[refused]);
    expect(screen.getByRole('link', { name: 'Open in browser' }).getAttribute('href')).toBe(PAGE);
    expect(channel.refusal).toBe(refused);
    unmount();
  }
});

it('a host that carries calls, declared or not, gets the view at once: nothing is checked first', async () => {
  const answered = async (name: string) => name === 'cad_sync' ? new Promise(() => {})
    : { structuredContent: { status: 200, headers: { 'content-type': 'application/json' }, body: btoa('{}') } };
  for (const declared of [{}, { serverTools: {} }]) {
    const tab = host(declared, answered);
    render(<Connection bridge={tab.bridge as any} server={tab.server} channel={tab.channel} launch={launch} />);
    expect(viewer.props).not.toBeNull();
    expect(tab.bridge.callTool.mock.calls.some(([, args]) => String(args.url).endsWith('/api/server'))).toBe(false);
    cleanup();
    viewer.props = null;
  }
});
