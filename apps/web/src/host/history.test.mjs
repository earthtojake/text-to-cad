import assert from 'node:assert/strict';
import test from 'node:test';
import { createAddressHistory } from './history.ts';

const ID = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';

/** A page whose address and history a test reads: each entry written, and a popstate it fires. */
function page(pathname = '/', search = '?debug=1&token=1800000000.mac') {
  const listeners = new Set();
  const written = [];
  const at = next => { const url = new URL(next, 'http://cad.local'); window.location = { pathname: url.pathname, search: url.search, hash: '' }; };
  const window = {
    location: { pathname, search, hash: '' },
    history: {
      pushState: (_state, _title, next) => { written.push(['push', next]); at(next); },
      replaceState: (_state, _title, next) => { written.push(['replace', next]); at(next); },
    },
    addEventListener: (_name, listener) => listeners.add(listener),
    removeEventListener: (_name, listener) => listeners.delete(listener),
    back(to) { at(to); for (const listener of listeners) listener(); },
  };
  return { window, written, listeners };
}

test('the web\'s history is the page\'s address: a document\'s /p/<id>, the home\'s place in its query, its link kept', () => {
  const { window, written } = page();
  const history = createAddressHistory(window);
  assert.deepEqual(history.current(), { document: '', place: { view: 'recents' } });
  assert.equal(history.current(), history.current(), 'the same step until the address moves');
  history.go({ document: ID, place: { view: 'recents' } }, 'replace');
  history.go({ document: '', place: { view: 'project', project: 'p1', path: 'parts' } });
  assert.deepEqual(written, [['replace', `/p/${ID}?debug=1&token=1800000000.mac`], ['push', '/?project=p1&path=parts&debug=1&token=1800000000.mac']]);
  assert.deepEqual(history.current(), { document: '', place: { view: 'project', project: 'p1', path: 'parts' } });
  assert.equal(history.hrefOf({ document: ID, place: { view: 'recents' } }), `/p/${ID}?debug=1&token=1800000000.mac`);
  assert.equal(history.controls, undefined, 'the browser\'s own Back and Forward are the page\'s');
});

test('the browser\'s Back is heard, and the step is where the address is', () => {
  const { window, listeners } = page(`/p/${ID}`);
  const history = createAddressHistory(window);
  const heard = [];
  const stop = history.subscribe(() => heard.push(history.current()));
  window.back('/?view=pinned');
  assert.deepEqual(heard, [{ document: '', place: { view: 'pinned' } }]);
  stop();
  assert.equal(listeners.size, 0);
});

test('a place on the home is a step of the history; one already on screen writes nothing, and leaving for a document drops it', () => {
  const { window, written } = page('/', '?token=1.mac');
  const history = createAddressHistory(window);
  history.go({ document: '', place: { view: 'project', project: 'p1' } });
  history.go({ document: '', place: { view: 'project', project: 'p1' } });
  history.go({ document: '', place: { view: 'pinned' } }, 'replace');
  history.go({ document: ID, place: { view: 'pinned' } });
  history.go({ document: '', place: { view: 'recents' } });
  assert.deepEqual(written, [['push', '/?project=p1&token=1.mac'], ['replace', '/?view=pinned&token=1.mac'], ['push', `/p/${ID}?token=1.mac`], ['push', '/?token=1.mac']]);
});

test('a service whose home is not its root (an account\'s, at /home) has its history go home there', () => {
  const { window, written } = page('/home', '');
  const history = createAddressHistory(window, { home: '/home' });
  assert.deepEqual(history.current(), { document: '', place: { view: 'recents' } });
  history.go({ document: ID, place: { view: 'recents' } }, 'push');
  history.go({ document: '', place: { view: 'pinned' } }, 'push');
  assert.deepEqual(written, [['push', `/p/${ID}`], ['push', '/home?view=pinned']]);
  assert.equal(history.hrefOf({ document: '', place: { view: 'recents' } }), '/home');
});
