import { queryObjects } from 'node:v8';
import { afterEach, expect, it, vi } from 'vitest';
import { loadXbfDocument } from '@cad/core/lib/xbf/xbfDocument.js';
import { releaseXbf, xbfReader } from './xbfReader.js';

// The kernel document's reader: a new version read with the one on screen as `previous`; a model's preview of other
// values of its parameters read beside the document's parts and the preview's before it, with the document's word on
// its parameters, and never the document itself. No geometry: the reads and the scenes are stand-ins.
vi.mock('@cad/core/lib/xbf/xbfDocument.js', async importOriginal => ({
  ...await importOriginal(), loadXbfDocument: vi.fn(),
}));
vi.mock('@cad/core/lib/xbf/xbfScene.js', () => ({
  createXbfScene: (_three: unknown, document: { version: string }) => ({ of: document.version, dispose: vi.fn() }),
}));

afterEach(() => { vi.clearAllMocks(); });

const part = (key: string) => ({ key, retain: vi.fn(), release: vi.fn() });
const read = (version: string, keys: string[]) => ({
  version, source: { doc: 'one', kind: 'xbf' }, structure: { instances: [{}], parameters: [{ name: 'wall', writable: true }] },
  parts: new Map(keys.map(key => [key, part(key)])), look: {}, load: {}, release: vi.fn(),
});
const context = (previous: unknown[], preview = false) => ({ previous, preview, signal: new AbortController().signal, onProgress: vi.fn(), nearMemory: vi.fn() });
const document = (version: string) => ({ id: 'one', kind: 'xbf', name: 'one.xbf', version, files: [{ name: 'one.xbf', size: 1, version }], read: vi.fn() });

it('reads a new version with the one on screen as previous, and draws it as one scene', async () => {
  const core = { id: 'core', nearBudget: vi.fn(() => true) };
  const v1 = read('v1', ['plate']);
  vi.mocked(loadXbfDocument).mockImplementationOnce((async (_document: unknown, options: any) => { options.onRead({ bytes: 9 }); return v1; }) as never);
  const reader = xbfReader(core as never);
  const nearMemory = vi.fn();
  const value = await reader(document('v1') as never, { ...context([]), nearMemory });
  expect(value).toMatchObject({ document: v1, scene: { of: 'v1' } });
  expect(vi.mocked(loadXbfDocument).mock.calls[0][1]).toMatchObject({ core, previous: null });
  expect([core.nearBudget.mock.calls[0], nearMemory.mock.calls[0]]).toEqual([[9, 'xbf'], [true]]);
  vi.mocked(loadXbfDocument).mockResolvedValueOnce(read('v2', ['plate']) as never);
  await reader(document('v2') as never, context([value]));
  expect(vi.mocked(loadXbfDocument).mock.calls[1][1]).toMatchObject({ previous: v1 });
  expect(vi.mocked(loadXbfDocument).mock.calls[1][1]).not.toHaveProperty('live');
  releaseXbf(value as never);
  expect([(value.scene as any).dispose.mock.calls.length, v1.release.mock.calls.length]).toEqual([1, 1]);
});

it('reads a preview beside the document\'s parts and the preview\'s before it, with the document\'s word on its parameters', async () => {
  const core = { id: 'core' };
  const reader = xbfReader(core as never);
  const base = { document: read('v1', ['plate', 'rib']), scene: {} };
  const before = { document: read('p1', ['plate', 'rib-2']), scene: {} };
  vi.mocked(loadXbfDocument).mockResolvedValueOnce(read('p2', ['plate', 'rib-3']) as never);
  const value = await reader(document('one~preview-2') as never, context([base, before], true));
  const options = vi.mocked(loadXbfDocument).mock.calls[0][1] as any;
  expect([...options.previous.parts.keys()]).toEqual(['plate', 'rib', 'rib-2']);
  expect(options.previous.structure).toBe(base.document.structure);
  expect(options.live).toEqual({ parameters: base.document.structure.parameters });
  expect(value.scene).toMatchObject({ of: 'p2' });
  expect(base.document.release).not.toHaveBeenCalled();
});

it('hands the read of a new version nothing that reaches the version before it', async () => {
  // A document may keep what its read was handed: what the reader hands one reaches no earlier version, so a page
  // that holds the version on screen holds no other through it. Counted after a full collection, not waited on.
  class Version { version = 'v1'; source = { doc: 'one', kind: 'xbf' }; structure = { instances: [{}] }; parts = new Map(); look = {}; load = {}; release() {} }
  const reader = xbfReader({ id: 'core', nearBudget: () => false } as never);
  vi.mocked(loadXbfDocument).mockResolvedValueOnce(new Version() as never);
  let value: { document: unknown, scene: unknown } | null = await reader(document('v1') as never, context([]));
  vi.mocked(loadXbfDocument).mockImplementationOnce((async (_document: unknown, options: any) => (
    { ...read('v2', []), handed: [options.onProgress, options.onRead] })) as never);
  const next = await reader(document('v2') as never, context([value]));
  releaseXbf(value as never);
  value = null;
  vi.mocked(loadXbfDocument).mockClear();
  expect(queryObjects(Version)).toBe(0);
  expect(next.document).toHaveProperty('version', 'v2');
});
