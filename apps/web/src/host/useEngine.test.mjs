// The engine under the web page, as its event stream says it: gone and back, refused, restarted, replaced by another
// process -- against a stand-in workspace whose watch a test speaks through. Nothing is asked on a timer.
import assert from 'node:assert/strict';
import test from 'node:test';
import { act, createElement } from 'react';
import { createRoot } from 'react-dom/client';
import { JSDOM } from 'jsdom';
import { useEngine } from './useEngine.ts';

function stage() {
  const dom = new JSDOM('<div id="root"></div>', { url: 'http://127.0.0.1:3245/' });
  const previous = new Map(['window', 'document', 'IS_REACT_ACT_ENVIRONMENT'].map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
  for (const [key, value] of Object.entries({ window: dom.window, document: dom.window.document, IS_REACT_ACT_ENVIRONMENT: true })) Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  const listeners = new Set();
  const workspace = { server: { instance: 'a', identityToken: 'code-1' },
    watch(_watched, onChange) { listeners.add(onChange); return () => listeners.delete(onChange); } };
  const say = change => act(() => { for (const listener of [...listeners]) listener(change); });
  const root = createRoot(dom.window.document.getElementById('root'));
  const restore = async () => { await act(() => root.unmount()); for (const [key, value] of previous) value ? Object.defineProperty(globalThis, key, value) : delete globalThis[key]; };
  return { workspace, say, root, listeners, restore };
}

test('an engine gone is said, refused where one answers without the page\'s token, and back where it comes back; a new start of it reloads the page', async () => {
  const { workspace, say, root, listeners, restore } = stage();
  const seen = [];
  const reloads = [];
  function Probe() { seen.push(useEngine(workspace, { reload: () => reloads.push('reload') })); return null; }
  try {
    await act(() => root.render(createElement(Probe)));
    assert.equal(listeners.size, 1, 'one watch, nothing asked');
    await say({ type: 'connection', connected: false });
    assert.deepEqual(seen.at(-1), { gone: true, refused: false, foreign: false });
    await say({ type: 'connection', connected: false, refused: true });
    assert.deepEqual(seen.at(-1), { gone: true, refused: true, foreign: false });
    await say({ type: 'connection', connected: true });
    await say({ type: 'engine', engine: { instance: 'a', identityToken: 'code-1' } });
    assert.deepEqual(seen.at(-1), { gone: false, refused: false, foreign: false }, 'the same start: a blip');
    assert.deepEqual(reloads, []);
    await say({ type: 'engine', engine: { instance: 'b', identityToken: 'code-1' } });
    assert.deepEqual(reloads, ['reload'], 'another start of the engine: the page reloads into it');
  } finally { await restore(); }
});

test('another process\'s engine is never loaded into the tab, but a dev server\'s rebuild is followed', async () => {
  for (const follow of [false, true]) {
    const { workspace, say, root, restore } = stage();
    const seen = [];
    const reloads = [];
    function Probe() { seen.push(useEngine(workspace, { follow, reload: () => reloads.push('reload') })); return null; }
    try {
      await act(() => root.render(createElement(Probe)));
      await say({ type: 'engine', engine: { instance: 'a', identityToken: 'code-2' } });
      if (follow) assert.deepEqual(reloads, ['reload']);
      else {
        assert.deepEqual(seen.at(-1), { gone: true, refused: false, foreign: true });
        await say({ type: 'connection', connected: true });
        assert.equal(seen.at(-1).gone, true, 'for good');
        assert.deepEqual(reloads, []);
      }
    } finally { await restore(); }
  }
});
