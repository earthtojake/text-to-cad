import { StrictMode } from 'react';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { CadViewerProps } from '@cad/ui/cad-viewer';
import Connection from './Connection';
import { HostError } from './host/bridge';
import type { Launch } from './host/server';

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
    features: { computer: { pick: true, pickAny: false, reveal: true, link: true }, openIn: {}, projects: {}, update: {}, usage: {}, feedback: {} } },
  document: { id: '6f1c2a4e-1b2c-5d3e-8f4a-000000000001', kind: 'step', name: 'a.step', version: 'd1', files: [{ name: 'a.step', size: 1, version: 'f1' }],
    exports: [] } as never };
// What a host that draws the page and carries none of its calls answers each tools/call with.
const REFUSAL = 'IPC not available for MCP tool call';

/** A host frame whose every tools/call is answered by `callTool`, with the capabilities it declares. */
function host(hostCapabilities: Record<string, unknown>, callTool: (name: string, args: any) => Promise<any>) {
  return {
    hostContext: {}, hostCapabilities, hostInfo: {}, notify: vi.fn(), request: vi.fn(async () => ({})), callTool: vi.fn(callTool),
    onToolResult: () => () => {}, onTeardown: () => () => {}, onHostContext: () => () => {},
  };
}
// The result the view was launched from: its capability in its UI-only metadata.
const result = { structuredContent: { launch }, _meta: { 'dev.texttocad/httpToken': 'app-capability' } };
const refuse = async () => { throw new HostError(REFUSAL, -32603); };
// The capability each of the page's own calls carried (`cad_sync`'s `app`, `cad_http`'s header), in order.
const carried = (bridge: ReturnType<typeof host>) => bridge.callTool.mock.calls
  .filter(([name]) => name === 'cad_sync' || name === 'cad_http').map(([, args]) => args.app ?? args.headers?.['x-cad-app']);

it('a host that refuses every call before any comes back gets one plain notice and nothing else, no link among it', async () => {
  const bridge = host({ openLinks: {} }, refuse);
  const { container } = render(<Connection bridge={bridge as any} launch={launch} result={result} />);
  // The view draws at once, and goes once a call is refused.
  expect(viewer.props).not.toBeNull();
  await waitFor(() => expect(container.querySelector('[data-cad-unreachable]')).not.toBeNull());
  const notice = screen.getByRole('alert');
  expect(notice.textContent).toBe('This chat can\'t connect to CAD\'s engine. Open the model with `cad viewer` on your computer instead.');
  // The launch's page of the viewer is not offered, though the host opens links: the CAD app opens no other page.
  expect(screen.queryByRole('link')).toBeNull();
  expect(screen.queryByRole('button')).toBeNull();
  expect(bridge.request).not.toHaveBeenCalledWith('ui/open-link', expect.anything());
  // No home, no library, and never the host's own words; nothing asked again of a host that carries no call.
  expect(container.textContent).not.toMatch(/IPC|library|browser/i);
  expect(bridge.callTool.mock.calls.some(([name]) => name === 'cad_resume')).toBe(false);
});

it('a host that declared it carries calls, and refused them anyway, ends on the same notice; the home\'s says to open CAD', async () => {
  const bridge = host({ serverTools: {} }, refuse);
  const home: Launch = { ...launch, page: 'home', model: null, document: undefined };
  const { container } = render(<Connection bridge={bridge as any} launch={home} result={result} />);
  await waitFor(() => expect(container.querySelector('[data-cad-unreachable]')).not.toBeNull());
  expect(container.textContent).toBe('This chat can\'t connect to CAD\'s engine. Open CAD with `cad viewer` on your computer instead.');
  expect(screen.queryByRole('link')).toBeNull();
});

it('a view whose capability CAD\'s server refuses asks for its launch again, once, and goes on with it: the same document', async () => {
  // A chat drew the view again from a result an earlier release made: its capability was that process's own.
  const fresh = { ...launch, browser: `${PAGE}&again` };
  const resumed = { structuredContent: { launch: fresh }, _meta: { 'dev.texttocad/httpToken': 'the-user-s',
    'dev.texttocad/document': launch.document } };
  const bridge = host({ serverTools: {} }, async (name, args) => {
    if (name === 'cad_resume') return resumed;
    if ((args.app ?? args.headers?.['x-cad-app']) !== 'the-user-s') {
      return { isError: true, content: [{ type: 'text', text: 'not this CAD\'s' }], structuredContent: { refused: 'stale' } };
    }
    return name === 'cad_sync' ? new Promise(() => {})
      : { structuredContent: { status: 200, headers: { 'content-type': 'application/json' }, body: btoa('{}') } };
  });
  const { container } = render(<StrictMode><Connection bridge={bridge as any} launch={launch} result={result} /></StrictMode>);
  await waitFor(() => expect(carried(bridge).at(-1)).toBe('the-user-s'));
  // It said what its launch said, and nothing else; it was asked once, StrictMode's second effect included.
  const asked = bridge.callTool.mock.calls.filter(([name]) => name === 'cad_resume');
  expect(asked.map(([, args]) => args)).toEqual([{ page: 'viewer', model: launch.model, surface: 'tab' }]);
  expect(carried(bridge)[0]).toBe('app-capability');
  // The view is drawn again on the launch that came, and no notice was ever said.
  await waitFor(() => expect(viewer.props).not.toBeNull());
  expect(container.querySelector('[data-cad-unreachable]')).toBeNull();
  expect(container.textContent).not.toContain('not this CAD\'s');
});

it('a view refused whose launch does not come, or is refused again, ends on the notice in its own words', async () => {
  const said = { capability: 'Only a CAD view calls this tool.', stale: 'This CAD view\'s capability is not one CAD takes now.' };
  const words = {
    capability: 'This chat can\'t connect to CAD\'s engine. Open the model with `cad viewer` on your computer instead.',
    stale: 'CAD no longer recognizes this view, and it couldn\'t reconnect by itself. Ask your agent to show the model again, or open it with `cad viewer` on your computer.',
  };
  // The host answers the ask with an error, with no metadata (no capability), or with one refused again.
  const answers = [
    { isError: true, content: [{ type: 'text', text: 'unknown tool' }] },
    { structuredContent: { launch } },
    { structuredContent: { launch }, _meta: { 'dev.texttocad/httpToken': 'refused-too' } },
  ];
  for (const refused of ['capability', 'stale'] as const) {
    for (const answer of answers) {
      const bridge = host({ serverTools: {}, openLinks: {} }, async name => name === 'cad_resume' ? answer
        : { isError: true, content: [{ type: 'text', text: said[refused] }], structuredContent: { refused } });
      const { container, unmount } = render(<Connection bridge={bridge as any} launch={launch} result={result} />);
      await waitFor(() => expect(container.querySelector('[data-cad-unreachable]')).not.toBeNull());
      expect(container.textContent).toContain(words[refused]);
      expect(container.textContent).not.toContain(said[refused]);
      expect(screen.queryByRole('link')).toBeNull();
      expect(bridge.callTool.mock.calls.filter(([name]) => name === 'cad_resume')).toHaveLength(1);
      unmount();
    }
  }
  // A launch whose result carried no capability asks at once, before any call of its own; one the page asked for
  // already (`resumed`: its protocol was another's) is not asked for again.
  const none = host({ serverTools: {} }, async () => answers[0]);
  const { container, unmount } = render(<Connection bridge={none as any} launch={launch} result={{ structuredContent: { launch } }} />);
  await waitFor(() => expect(container.querySelector('[data-cad-unreachable]')).not.toBeNull());
  expect(none.callTool.mock.calls.map(([name]) => name)).toEqual(['cad_resume']);
  unmount();
  const once = host({ serverTools: {} }, async () => answers[0]);
  const again = render(<Connection bridge={once as any} launch={launch} result={{ structuredContent: { launch } }} resumed />);
  expect(again.container.textContent).toContain(words.capability);
  expect(once.callTool).not.toHaveBeenCalled();
});

it('a host that carries calls, declared or not, gets the view at once: nothing is checked first', async () => {
  const answered = async (name: string) => name === 'cad_sync' ? new Promise(() => {})
    : { structuredContent: { status: 200, headers: { 'content-type': 'application/json' }, body: btoa('{}') } };
  for (const declared of [{}, { serverTools: {} }]) {
    const tab = host(declared, answered);
    render(<Connection bridge={tab as any} launch={launch} result={result} />);
    expect(viewer.props).not.toBeNull();
    expect(tab.callTool.mock.calls.some(([, args]) => String(args.url).endsWith('/api/server'))).toBe(false);
    cleanup();
    viewer.props = null;
  }
});
