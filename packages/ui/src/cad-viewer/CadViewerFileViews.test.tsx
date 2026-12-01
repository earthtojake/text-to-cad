import { act, cleanup, render } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { unavailablePromptContext } from '@cad/core/prompt';
import type { FileViewerProps } from '../file-viewer/types.js';
// The built package: its renderers' modules are JSX in `.js`, which only the build compiles.
import { CadViewer } from '../../dist/cad-viewer/index.js';
import { createMemoryHistory } from '../../dist/host/history.js';
import { createLiveRegistry } from '../../dist/host/liveRegistry.js';
import { createTabStore, memoryTabRecord } from '../../dist/tab-store/tabStore.js';
import { tabFileKey } from '../../dist/tab-store/tabRecord.js';

// The shared FileViewer, reduced to the file on screen's view as its renderer keeps it: the view it
// opens with (the host's record for it), and its last write as it unmounts. That write is the flush
// every renderer makes when its file is left (`useRendererShell`), a cleanup of the very commit that
// left it. A file opens once its document has loaded, as `useFileDocument`'s does (its stat and its
// preparation are awaited): its renderer mounts after the commit that showed the file, and so after
// that commit's effects, `CadViewer`'s among them.
const key = (path: string) => JSON.stringify([path, 'step']);
// `paths`: a document's id, as a host addresses a file, to the file it names (the renderer keys its view
// by the file's path, whichever way it was addressed).
const viewer = vi.hoisted(() => ({ props: null as FileViewerProps | null, opened: [] as [string, unknown][], paths: {} as Record<string, string> }));
vi.mock('../../dist/file-viewer/FileViewer.js', async () => {
  const { createElement, useEffect, useRef, useState } = await import('react');
  function Renderer({ props }: { props: FileViewerProps }) {
    const latest = useRef(props);
    latest.current = props;
    useEffect(() => {
      const path = viewer.paths[String(latest.current.file)] ?? String(latest.current.file);
      viewer.opened.push([path, latest.current.state.renderers?.[key(path)] ?? null]);
      return () => {
        const { state, onStateChange } = latest.current;
        onStateChange({ ...state, renderers: { ...state.renderers, [key(path)]: { left: path } } });
      };
    }, []);
    return null;
  }
  function FileViewer(props: FileViewerProps) {
    viewer.props = props;
    const [loaded, setLoaded] = useState<string | null>(null);
    // The file's document read as the real one reads it: through the view's file source.
    useEffect(() => {
      let live = true;
      if (props.file) void props.host.files.stat(props.file, { signal: new AbortController().signal }).then(() => { if (live) setLoaded(props.file); });
      return () => { live = false; };
    }, [props.file]);
    return props.file && loaded === props.file ? createElement(Renderer, { key: String(props.file), props }) : null;
  }
  return { FileViewer };
});
afterEach(() => { cleanup(); viewer.props = null; viewer.opened.length = 0; viewer.paths = {}; });
// What a file's load awaits, done.
const settle = () => act(async () => {});

// The page's documents: each by its id, its file at its path.
function documentsClient() {
  return { documents: { open: vi.fn(async (ref: string) => ({ id: ref, kind: 'step', name: `${ref.slice(3)}.step`, version: 'v1',
    files: [{ name: `${ref.slice(3)}.step`, size: 1, version: 'v1' }], read: async () => new Uint8Array(),
    local: { path: `/models/${ref.slice(3)}.step`, project: null, producers: [], sourcePresent: false } })) }, events: null, viewCore: () => null, dispose() {} };
}
const host = { clipboard: { writeText: async () => {}, writeImage: async () => {} }, promptContext: unavailablePromptContext, environment: { colorScheme: 'light' as const } };

test('the tab keeps the file on screen\'s view alone, by its file, which a reload brings back, and a file left for another or for the home opens as it was left when the page shows it again', async () => {
  viewer.paths = { 'id-a': '/models/a.step', 'id-b': '/models/b.step' };
  const client = documentsClient();
  const tabStore = createTabStore(memoryTabRecord());
  tabStore.settings.update({ appearance: 'dark', library: { layout: 'list' } });
  const settings = tabStore.settings.getSnapshot();
  const history = createMemoryHistory({ document: 'id-a', place: { view: 'recents' } });
  const view = () => <CadViewer client={client as never} history={history} host={host} tabStore={tabStore} live={createLiveRegistry()} />;
  const go = (document: string) => act(async () => { history.go({ document, place: { view: 'recents' } }); });
  const opened = () => viewer.opened.at(-1);
  const stored = () => tabStore.getSnapshot().files;
  const [a, b] = ['/models/a.step', '/models/b.step'];

  // A reload: the page goes, the renderer's last write with it, and comes back on the same document, which opens as it
  // was left: the record still holds it as the renderer reads it, after the page has settled what it keeps.
  const page = render(view());
  await settle();
  page.unmount();
  expect(stored()).toEqual({ [tabFileKey(a, 'step')]: { left: a } });
  render(view());
  await settle();
  expect(opened()).toEqual([a, { left: a }]);
  expect(stored()).toEqual({ [tabFileKey(a, 'step')]: { left: a } });

  // Another document and back, in the same page: the tab holds the view of the file on screen alone, and the page
  // gives the file left its view back as it shows it again.
  await go('id-b');
  await settle();
  expect(opened()).toEqual([b, null]);
  expect(stored()).toEqual({});
  await go('id-a');
  await settle();
  expect(opened()).toEqual([a, { left: a }]);
  expect(stored()).toEqual({ [tabFileKey(a, 'step')]: { left: a } });
  await go('id-b');
  await settle();
  expect(opened()).toEqual([b, { left: b }]);

  // The home and back: the same.
  await go('');
  expect(stored()).toEqual({});
  await go('id-a');
  await settle();
  expect(opened()).toEqual([a, { left: a }]);

  // A page of its own (a new tab) has nothing set aside: only what the tab's record holds.
  const record = memoryTabRecord();
  const other = createTabStore(record);
  other.files.write(b, 'step', { left: b });
  other.files.retain(a);
  expect(createTabStore(record).getSnapshot().files).toEqual({});

  // None of it is a setting: the tab's are as they were.
  expect(tabStore.settings.getSnapshot()).toBe(settings);
});
