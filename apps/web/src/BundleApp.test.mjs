import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { build } from 'esbuild';
import { JSDOM } from 'jsdom';
import { createRequire } from 'node:module';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

// The page over a share's view bundle, with the shared viewer reduced to the host it is handed.
const require = createRequire(import.meta.url);
const temporary = await mkdtemp(join(tmpdir(), 'text-to-cad-web-bundle-'));
const output = join(temporary, 'bundle.mjs');
await build({
  stdin: { contents: `export {default as BundleApp} from './BundleApp.tsx'; export {createTabStore, memoryTabRecord} from '@cad/ui/tab-store';
    export {act,createElement} from 'react'; export {createRoot} from 'react-dom/client';`, resolveDir: fileURLToPath(new URL('.', import.meta.url)) },
  bundle: true, platform: 'node', format: 'esm', jsx: 'automatic', outfile: output, loader: { '.css': 'empty', '.svg': 'dataurl' },
  banner: { js: `import {createRequire} from 'node:module'; const require=createRequire(import.meta.url);` },
  plugins: [{ name: 'viewer-and-react', setup(plugin) {
    // The viewer's module as it is, but its CadViewer, which records what it is handed and draws nothing.
    plugin.onResolve({ filter: /^@cad\/ui\/cad-viewer$/ }, args => (args.namespace === 'stub' ? undefined
      : { path: 'cad-viewer', namespace: 'stub' }));
    plugin.onLoad({ filter: /.*/, namespace: 'stub' }, () => ({ loader: 'js', resolveDir: fileURLToPath(new URL('.', import.meta.url)),
      contents: "export * from '@cad/ui/cad-viewer'; export function CadViewer(props) { globalThis.__viewer = props; return null; }" }));
    plugin.onResolve({ filter: /^react(?:\/|$)|^react-dom(?:\/|$)/ }, args => ({
      path: args.kind.startsWith('require') ? require.resolve(args.path) : pathToFileURL(require.resolve(args.path)).href,
      external: true,
    }));
  } }],
});
const { BundleApp, createTabStore, memoryTabRecord, act, createElement, createRoot } = await import(pathToFileURL(output).href);
after(() => rm(temporary, { recursive: true, force: true }));

const { window } = new JSDOM('<div id="root"></div>', { url: 'https://cad.example/AbCdEfGhIjKlMnOpQrSt_-' });
for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator, HTMLElement: window.HTMLElement,
  Element: window.Element, Node: window.Node, localStorage: window.localStorage, IS_REACT_ACT_ENVIRONMENT: true,
  matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) })) {
  Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
}

test("a share's page copies a picture with the browser's own clipboard: no engine stands behind it to ask", async () => {
  const written = [];
  const asked = [];
  Object.defineProperty(window.navigator, 'clipboard', { configurable: true, value: { write: async items => { written.push(...items); } } });
  globalThis.ClipboardItem = class { constructor(items) { this.items = items; } };
  const fetched = globalThis.fetch;
  globalThis.fetch = async url => { asked.push(String(url)); return new Response('{"error":"No such page or file."}', { status: 404 }); };
  const element = window.document.getElementById('root');
  const root = createRoot(element);
  try {
    const client = { manifest: { document: { name: 'bracket' } }, file: 'bracket.step', exports: null };
    await act(() => root.render(createElement(BundleApp, { client, tabStore: createTabStore(memoryTabRecord()),
      promptSubject: { kind: 'link', link: 'https://cad.example/AbCdEfGhIjKlMnOpQrSt_-' } })));
    const png = new Blob([new Uint8Array([137, 80, 78, 71])], { type: 'image/png' });
    await globalThis.__viewer.host.clipboard.writeImage(png);
    assert.deepEqual(asked, [], 'nothing is asked of the service');
    assert.equal(written.length, 1);
    assert.equal(await written[0].items['image/png'], png);
  } finally {
    await act(() => root.unmount());
    globalThis.fetch = fetched;
    delete globalThis.ClipboardItem;
  }
});
