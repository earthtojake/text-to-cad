import { expect, it, vi } from 'vitest';
import { HostError } from './bridge';
import { APP_ROUTE, Unconnected, loadApp, unconnected, viaTunnel } from './shell';

const encode = (text: string) => btoa(text);

it('the shell reads the engine\'s app through the call the host carries, a part at a time for a long one', async () => {
  const code = 'x'.repeat(10);
  // A body longer than one part is answered a part at a time (`cad/_mcp/tunnel.py`), each naming the body it continues.
  const ranges: string[] = [];
  const callTool = vi.fn(async (_name: string, args: Record<string, any>) => {
    const range = args.headers.range as string;
    ranges.push(range);
    const [first] = /bytes=(\d+)-/.exec(range)!.slice(1).map(Number);
    const last = Math.min(first + 3, code.length - 1);
    return { structuredContent: { status: 206, body: encode(code.slice(first, last + 1)),
      headers: { 'content-range': `bytes ${first}-${last}/${code.length}`, etag: '"e1"' } } };
  });
  // The tunnel asks for 4 MiB a part: here a part is four bytes, as the server cuts them.
  const text = await viaTunnel({ callTool } as any, 'capability');
  expect(text).toBe(code);
  expect(callTool.mock.calls[0][0]).toBe('cad_http');
  expect(callTool.mock.calls[0][1]).toMatchObject({ method: 'GET', url: `http://cad.invalid${APP_ROUTE}`,
    headers: { 'x-cad-app': 'capability' } });
  expect(callTool.mock.calls.slice(1).every(([, args]) => args.headers['if-range'] === '"e1"')).toBe(true);
  expect(ranges[0]).toBe(`bytes=0-${4 * 1024 * 1024 - 1}`);
});

it('a part of another body fails the read, as the tunnel fails it: the app changed while it was read', async () => {
  // The second part names another etag (the engine's app was rebuilt between the two), or is not the next range.
  for (const later of [{ etag: '"e2"', first: 4 }, { etag: '"e1"', first: 5 }]) {
    const callTool = vi.fn(async (_name: string, args: Record<string, any>) => {
      const at = /bytes=(\d+)-/.exec(args.headers.range)![1] === '0' ? { etag: '"e1"', first: 0 } : later;
      return { structuredContent: { status: 206, body: encode('abcd'), headers: { 'content-range': `bytes ${at.first}-${at.first + 3}/10`, etag: at.etag } } };
    });
    await expect(viaTunnel({ callTool } as any, 't')).rejects.toThrow('CAD could not load its app: it changed while it was read.');
  }
  // A first part that is not a part (no range it names) is the route's own failure.
  const missing = { structuredContent: { status: 404, body: '', headers: {} } };
  await expect(viaTunnel({ callTool: async () => missing } as any, 't')).rejects.toThrow('CAD could not load its app (HTTP 404).');
});

it('a whole body comes in one reply, and a refusal of the server\'s is said', async () => {
  const whole = { structuredContent: { status: 200, body: encode('app()'), headers: {} } };
  expect(await viaTunnel({ callTool: async () => whole } as any, 't')).toBe('app()');
  const refused = { isError: true, content: [{ type: 'text', text: 'That view is not open.' }] };
  await expect(viaTunnel({ callTool: async () => refused } as any, 't')).rejects.toThrow('That view is not open.');
});

it('a page its host carries no call for says so and links the page (#797)', async () => {
  // A host that draws the page and refuses its cad_http: the page once showed the fetch's own "Failed to fetch".
  const launch = { protocol: 9, page: 'viewer' as const, model: 'd5e6', browser: 'http://127.0.0.1:3245/p/d5e6?token=day-link' };
  const refused = { callTool: async () => { throw new HostError('IPC not available for MCP tool call'); } };
  await expect(loadApp({ bridge: refused as any, result: {} })).rejects.toBeInstanceOf(Unconnected);
  // A call the host did not refuse (it timed out) is no proof of a chat without a channel: not this notice.
  const slow = { callTool: async () => { throw new HostError('tools/call timed out', undefined, 'timeout'); } };
  await expect(loadApp({ bridge: slow as any, result: {} })).rejects.toThrow('tools/call timed out');

  const root = document.createElement('div');
  const request = vi.fn(async () => ({}));
  const bridge = { hostContext: { locale: 'ja-JP' }, hostCapabilities: { openLinks: {} }, request };
  unconnected(bridge as any, launch, root);
  expect(root.querySelector('[data-cad-unreachable] p')?.textContent).toBe(
    'このチャットでは CAD のエンジンに接続できません。代わりにブラウザーでモデルを開いてください。');
  const open = root.querySelector('a')!;
  expect(open.getAttribute('href')).toBe(launch.browser);
  open.click();
  expect(request).toHaveBeenCalledWith('ui/open-link', { url: launch.browser });
  // No page in the launch: the agent is asked to open one, and nothing is linked.
  unconnected({ ...bridge, hostContext: {}, hostCapabilities: {} } as any, { ...launch, browser: undefined }, root);
  expect(root.textContent).toBe("This chat can't connect to CAD's engine. Ask your agent to open the model in your browser instead.");
  expect(root.querySelector('a')).toBeNull();
});

it('a call an earlier CAD\'s server refuses for the shell\'s capability is the can\'t-connect notice, in the stale words where it was', async () => {
  const launch = { protocol: 9, page: 'viewer' as const, model: 'd5e6', browser: 'http://127.0.0.1:3245/p/d5e6?token=day-link' };
  for (const refused of ['capability', 'stale'] as const) {
    const answer = { isError: true, content: [{ type: 'text', text: 'Only a CAD view calls this tool.' }], structuredContent: { refused } };
    const error = await loadApp({ bridge: { callTool: async () => answer, hostContext: {} } as any, result: {} }).catch(caught => caught);
    expect([error instanceof Unconnected, error.refused]).toEqual([true, refused]);
  }
  const root = document.createElement('div');
  const bridge = { hostContext: {}, hostCapabilities: {}, request: vi.fn() };
  unconnected(bridge as any, launch, root, 'stale');
  expect(root.querySelector('.cad-notice .cad-notice-line')?.textContent).toBe(
    'CAD no longer recognizes this view, and it couldn\'t reconnect by itself. Ask your agent to show the model again, or open it in your browser.');
  expect(root.querySelector('a.cad-notice-button')?.getAttribute('href')).toBe(launch.browser);
  expect(root.textContent).not.toContain('Only a CAD view');
});

it('the shell takes its capability from the launch\'s own metadata alone', async () => {
  const seen: string[] = [];
  const callTool = async (_name: string, args: Record<string, any>) => {
    seen.push(args.headers['x-cad-app']);
    return { structuredContent: { status: 200, body: btoa('void 0'), headers: {} } };
  };
  // A launching tool's metadata is not where the capability rides: the call carries none.
  const tool = { toolInfo: { id: 'toolu_1', tool: { name: 'cad_show', meta: { ui: {}, 'dev.texttocad/httpToken': 'from-the-tool' } } } };
  await loadApp({ bridge: { callTool, hostContext: tool } as any, result: {} }).catch(() => {});
  await loadApp({ bridge: { callTool, hostContext: tool } as any, result: { _meta: { 'dev.texttocad/httpToken': 'from-the-launch' } } })
    .catch(() => {});
  expect(seen).toEqual(['', 'from-the-launch']);
});
