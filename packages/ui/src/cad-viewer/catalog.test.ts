import { expect, test, vi } from 'vitest';
import { baseName, createCadFileActions, createCadFileSource, joinPath, normalizePath } from './catalog.js';

const ID = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
// A document as an engine's read answers it, with what this computer knows of it.
const read = (extra: Record<string, unknown> = {}) => ({ id: ID, kind: 'step', name: 'Probe.STEP', version: 'v1',
  files: [{ name: 'Probe.STEP', size: 128, version: 'f1' }], read: async () => new Uint8Array(),
  local: { path: '/models/parts/Probe.STEP', project: null }, ...extra });
// A page's documents as the source opens them.
function documentsOf(documents: Record<string, unknown>[]) {
  const missing = Object.assign(new Error('File does not exist: /models/gone.step'), { code: 'cad-file-missing' });
  return { missing, open: vi.fn(async (ref: string, _options?: { keep?: boolean }) => {
    const found = documents.find(item => item.id === ref);
    if (!found) throw missing;
    return found as never;
  }) };
}
// A workspace as the file menu reaches it: its features' members, each null where the service has none of it.
const workspaceOf = (has: { reveal?: boolean; link?: boolean; openIn?: boolean } = {}, platform = 'darwin') => {
  const reveal = vi.fn(async () => {}), link = vi.fn(async () => ({ link: '1767225600.abc', expires: 1767225600 }));
  const openIn = { apps: vi.fn(async () => ({ targets: [] })), open: vi.fn(async () => {}) };
  return { server: { platform }, reveal, link, apps: openIn,
    computer: { pick: null, pickAny: false, reveal: has.reveal ? reveal : null, link: has.link ? link : null },
    openIn: has.openIn === false ? null : openIn };
};

test('a path has one spelling in every app: forward slashes, and no trailing one but the top of a filesystem\'s', () => {
  expect(['C:\\models\\a.step', '/models/parts/', '/', 'C:\\', ''].map(normalizePath)).toEqual(['C:/models/a.step', '/models/parts', '/', 'C:/', '']);
  expect([baseName('/models/parts/a.step'), baseName('C:\\models\\a.step'), baseName('/')]).toEqual(['a.step', 'a.step', '/']);
  expect([joinPath('/', 'models'), joinPath('C:/', 'models'), joinPath('/models/', 'a.step')]).toEqual(['/models', 'C:/models', '/models/a.step']);
});

test('the source opens a document by the ref its view names it by, ONE read kept for the view\'s own open, and describes its file', async () => {
  const documents = documentsOf([read()]);
  const opened: [string, unknown][] = [];
  const source = createCadFileSource(documents as never, { id: 'a', opened: (ref, document) => opened.push([ref, document]) });
  const options = { signal: new AbortController().signal };
  expect(await source.stat(ID, options)).toEqual({ path: '/models/parts/Probe.STEP', name: 'Probe.STEP', kind: 'file', size: 128,
    extension: 'step', mediaType: 'cad', revision: 'v1' });
  expect(documents.open.mock.calls).toEqual([[ID, { signal: options.signal, keep: true }]]);
  expect(opened.map(([ref]) => ref)).toEqual([ID]);
  // A document that is not there fails as the documents say, so the viewer can say it does not exist.
  await expect(source.stat('gone', options)).rejects.toBe(documents.missing);
  // Moving between files is a project's: the source lists and searches no folder.
  expect(Object.keys(source).sort()).toEqual(['id', 'stat']);
  // A share's document has no path on this computer: its file is the ref.
  expect((await createCadFileSource(documentsOf([read({ id: '/part.step', local: undefined })]) as never).stat('/part.step', options)).path).toBe('/part.step');
});

test('the file menu copies a file\'s absolute path, and reveals it only where the engine\'s computer can', async () => {
  const copied: string[] = [];
  const clipboard = { writeText: async (text: string | Promise<string>) => { copied.push(await text); } };
  const workspace = workspaceOf({ reveal: true });
  const actions = createCadFileActions({ workspace: workspace as never, clipboard });
  await actions.perform!['copy-path']!({ path: 'C:\\models\\a.step', kind: 'file' });
  await actions.perform!.reveal!({ path: '/models/a.step', kind: 'file' });
  expect([copied, workspace.reveal.mock.calls, actions.platform]).toEqual([['C:/models/a.step'], [['/models/a.step']], 'darwin']);
  // A computer that cannot reveal copies, and that is all.
  const plain = createCadFileActions({ workspace: workspaceOf({}, 'linux') as never, clipboard });
  expect([Object.keys(plain.perform!), plain.platform]).toEqual([['copy-path'], 'linux']);
});

test('Copy link copies the page\'s own address with a fresh link: the given origin, the document\'s id, the link', async () => {
  const copied: string[] = [];
  // The host's clipboard is handed the address still on its way, and writes it once it comes.
  const clipboard = { writeText: async (text: string | Promise<string>) => { copied.push(await text); } };
  const workspace = workspaceOf({ link: true });
  const actions = createCadFileActions({ workspace: workspace as never, clipboard, origin: () => 'http://127.0.0.1:3245/' });
  await actions.perform!['copy-link']!({ path: '/models/a.step', kind: 'file', id: ID });
  expect(copied).toEqual([`http://127.0.0.1:3245/p/${ID}?token=1767225600.abc`]);
  // One with no id has no page to link: it says so, and nothing is copied.
  await expect(actions.perform!['copy-link']!({ path: '/models/gone.step', kind: 'file' })).rejects.toThrow(/no page/);
  // An engine that makes no link, or a host that knows no origin of the engine's, offers no Copy link.
  expect('copy-link' in createCadFileActions({ workspace: workspaceOf() as never, clipboard, origin: 'http://x' }).perform!).toBe(false);
  expect('copy-link' in createCadFileActions({ workspace: workspace as never, clipboard }).perform!).toBe(false);
});

test('Open in asks the engine for a document\'s apps by its id, and opens one by it', async () => {
  const workspace = workspaceOf();
  const actions = createCadFileActions({ workspace: workspace as never, clipboard: { writeText: async () => {} } });
  const signal = new AbortController().signal;
  expect(await actions.apps!({ path: '/models/a.step', kind: 'file', id: ID }, { signal })).toEqual({ targets: [] });
  // A file named by no id has none to ask by: no apps, and nothing asked.
  expect(await actions.apps!({ path: '/models/unknown.step', kind: 'file' })).toBeNull();
  expect(workspace.apps.apps.mock.calls).toEqual([[ID, { signal }]]);
  await actions.openApp!({ path: '/models/a.step', kind: 'file', id: ID }, 'source', 'freecad');
  expect(workspace.apps.open).toHaveBeenCalledWith(ID, 'source', 'freecad');
  // A service that opens nothing in an app of the asker's (a hosted one: no `openIn`) offers no Open in.
  const none = createCadFileActions({ workspace: workspaceOf({ openIn: false }) as never, clipboard: { writeText: async () => {} } });
  expect([none.apps, none.openApp]).toEqual([undefined, undefined]);
  // One that is no computer of the asker's (no `computer`) has no path to copy, no file manager and no link: nothing.
  const hosted = createCadFileActions({ workspace: { ...workspaceOf({ openIn: false }), computer: null } as never,
    clipboard: { writeText: async () => {} }, origin: 'https://service.test' });
  expect([Object.keys(hosted.perform!), hosted.apps]).toEqual([[], undefined]);
});
