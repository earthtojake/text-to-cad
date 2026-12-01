import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { useDocument } from '../../../dist/renderers/workspace/useDocument.js';
import { heldRobot, rememberRobot, robotOpening, robotReader } from '../../../dist/renderers/robot/robotReader.js';
import { fixtureBytes, fixtureRefusal } from './__tests__/robotFixtures.js';

// The robot family's reader under the document hook, over a stand-in backend of one robot document: its files (the
// fixtures' descriptions and link mesh) each at the version a test sets, read as every backend's are, and its changes
// said to its watchers. What these hold is the robot's load as a person sees it -- its counted stages, the robot
// published once and whole, a mesh that fails it, an SRDF with no URDF, a later version read behind the one on
// screen with only what moved read again -- not how a backend reads (the core's tests).

type Files = Record<string, { bytes: Uint8Array; version: string }>;

let documentIds = 0;
/**
 * One robot document, `name` (its own file first among `files()`), as a backend answers it now, and `change()` to say a
 * new version. Each its own id: the page keeps what it decoded of a file by its document, its name and its version.
 */
function backend(name: string, files: () => Files, { hold = null as Promise<void> | null } = {}) {
  const reads: string[] = [];
  const watchers = new Set<(change: unknown) => void>();
  const id = `robot-${++documentIds}`;
  const documentNow = () => {
    const now = Object.entries(files());
    return {
      id, kind: name.split('.').pop(), name, version: now.map(([file, { version }]) => `${file}:${version}`).join('|'),
      files: now.map(([file, { bytes, version }]) => ({ name: file, size: bytes.byteLength, version })),
      async read(file: string) {
        reads.push(file);
        if (hold && file.startsWith('meshes/')) await hold;
        const found = files()[file];
        if (!found) throw Object.assign(new Error(`no ${file}`), { status: 404 });
        return found.bytes;
      },
      watch: (onChange: (change: unknown) => void) => { watchers.add(onChange); return () => watchers.delete(onChange); },
    };
  };
  const documents = { open: async () => documentNow() };
  const change = () => act(() => { for (const watcher of [...watchers]) watcher({ type: 'version', version: documentNow().version }); });
  return { documents, reads, change };
}

const fixture = (file: string) => new Uint8Array(fixtureBytes(file));
const armFiles = (): Files => ({ 'arm.urdf': { bytes: fixture('arm.urdf'), version: '1' }, 'meshes/head.glb': { bytes: fixture('meshes/head.glb'), version: '1' } });
const robotHook = (file: string, documents: unknown) => renderHook(() => useDocument({ documents, file: `/models/${file}`,
  read: robotReader({ file: `/models/${file}` }), opening: robotOpening(`/models/${file}`) }));

afterEach(() => { cleanup(); });

it('reads the description, then every mesh it names, counting them, and publishes the robot once, whole', async () => {
  let deliver = () => {};
  const meshes = new Promise<void>((resolve) => { deliver = resolve; });
  const { documents, reads } = backend('arm.urdf', armFiles, { hold: meshes });
  const hook = robotHook('arm.urdf', documents);
  expect(hook.result.current).toMatchObject({ value: null, busy: true, progress: { label: 'Loading URDF', determinate: false } });
  // Its primitives are meshed from the page's memory as its link mesh is held back: the count stops short of the whole.
  // (The file's first robot waits on the loaders' modules too.)
  await waitFor(() => expect(hook.result.current.progress).toMatchObject({ label: 'Loading meshes', determinate: true }), { timeout: 4000 });
  const counted = hook.result.current.progress as { done: number; total: number };
  expect(counted.total).toBeGreaterThan(1);
  expect(counted.done).toBeLessThan(counted.total);
  expect(hook.result.current.value).toBeNull();
  deliver();
  await waitFor(() => expect(hook.result.current.value).not.toBeNull(), { timeout: 4000 });
  expect(hook.result.current).toMatchObject({ busy: false, progress: null, failure: null });
  const { robot, parts } = hook.result.current.value as any;
  expect(robot.name).toBe('arm');
  expect(robot.articulation.controls.map((control: any) => control.id)).toContain('shoulder');
  expect(parts.some((part: any) => part.link === 'head')).toBe(true);
  expect(reads).toEqual(['arm.urdf', 'meshes/head.glb']);
});

it('a mesh that cannot be read fails the robot, naming its link; a refused description is said in the resolver\'s words', async () => {
  const broken = backend('arm.urdf', () => ({ ...armFiles(), 'meshes/head.glb': { bytes: new TextEncoder().encode('no GLB at all'), version: '1' } }));
  const failed = robotHook('arm.urdf', broken.documents);
  await waitFor(() => expect(failed.result.current.failure).not.toBeNull());
  expect(failed.result.current).toMatchObject({ value: null, busy: false });
  expect(String(failed.result.current.failure!.error.message)).toMatch(/^Link “head” mesh “meshes\/head\.glb”: /);
  failed.unmount();

  const gone = backend('gone.urdf', () => ({ 'gone.urdf': { bytes: fixture('gone.urdf'), version: '1' } }));
  const refused = robotHook('gone.urdf', gone.documents);
  await waitFor(() => expect(refused.result.current.failure).not.toBeNull());
  expect(refused.result.current.failure!.error.message).toBe(fixtureRefusal('gone.urdf'));
});

it('an SRDF the resolver could not pair says what it looked for, around the resolver\'s sentence', async () => {
  const lonely = backend('lonely.srdf', () => ({ 'lonely.srdf': { bytes: fixture('lonely.srdf'), version: '1' },
    'arm.urdf': { bytes: fixture('arm.urdf'), version: '1' } }));
  const hook = robotHook('lonely.srdf', lonely.documents);
  await waitFor(() => expect(hook.result.current.failure).not.toBeNull());
  const { error } = hook.result.current.failure!;
  expect(error.alert.title).toBe('No URDF beside this SRDF');
  expect(error.alert.message).toContain('in “/models” for exactly one .urdf file with the same <robot name>');
  expect(error.alert.message).toContain("declares <robot name='nobody'>");
  expect(error.alert.recovery).toMatch(/^Put the robot's URDF next to this SRDF/);
  expect(error.alertIn((key: string) => key).title).toBe('alert.srdf.title');
  expect(error.message).toContain('/models/lonely.srdf');
});

it('a new version is read behind the robot on screen, only what moved read again; a refused one stays beside it until the next', async () => {
  let files = armFiles();
  const { documents, reads, change } = backend('arm.urdf', () => files);
  const hook = robotHook('arm.urdf', documents);
  await waitFor(() => expect(hook.result.current.value).not.toBeNull());
  const first = hook.result.current.value as any;
  // The link mesh is saved again: the description is not resolved again, and only the mesh is read.
  reads.length = 0;
  files = { ...files, 'meshes/head.glb': { bytes: fixture('meshes/head.glb'), version: '2' } };
  await change();
  await waitFor(() => expect(hook.result.current.value).not.toBe(first));
  expect(reads).toEqual(['meshes/head.glb']);
  expect((hook.result.current.value as any).resolution).toBe(first.resolution);
  // A description that will not read: the robot on screen stays, the failure beside it, and the version after it reads.
  const shown = hook.result.current.value;
  files = { ...files, 'arm.urdf': { bytes: new TextEncoder().encode('<robot name="broken"><link'), version: '2' } };
  await change();
  await waitFor(() => expect(hook.result.current.failure?.version).toBeTruthy(), { timeout: 4000 });
  expect(hook.result.current.value).toBe(shown);
  expect(String(hook.result.current.failure!.error.message)).toMatch(/invalid_xml/);
  files = { ...files, 'arm.urdf': { bytes: new TextEncoder().encode(new TextDecoder().decode(fixture('arm.urdf')).replace('<robot name="arm"', '<robot name="arm2"')), version: '3' } };
  await change();
  await waitFor(() => expect((hook.result.current.value as any).robot.name).toBe('arm2'), { timeout: 4000 });
  expect(hook.result.current.failure).toBeNull();
});

it('a robot opened again is on screen on the first render, as it was last drawn, and nothing of it is read', async () => {
  const { documents, reads } = backend('arm.urdf', armFiles);
  const file = '/models/arm.urdf';
  const open = () => renderHook(() => useDocument({ documents, file, read: robotReader({ file }), opening: robotOpening(file),
    adopt: (value: unknown, document: unknown) => { rememberRobot(documents, file, document, value); }, initial: () => heldRobot(documents, file) }));
  const first = open();
  await waitFor(() => expect(first.result.current.value).not.toBeNull());
  const robot = first.result.current.value;
  first.unmount();
  reads.length = 0;
  const again = open();
  expect(again.result.current.value).toBe(robot);
  expect(again.result.current.progress).toBeNull();
  await waitFor(() => expect(again.result.current.busy).toBe(false));
  expect(again.result.current.value).toBe(robot);
  expect(reads).toEqual([]);
  // Another backend's file of the same name is not this one's.
  expect(heldRobot({ open: async () => null }, file)).toBeNull();
});
