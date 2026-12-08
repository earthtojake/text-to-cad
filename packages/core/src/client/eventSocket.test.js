// A page's one event socket to its engine, against a stand-in WebSocket: one socket for everything subscribed, told
// the whole watch again when that changes, closed while the page is hidden and opened again with its cursor when it is
// shown, tried again while the engine is away, every subscriber told when it went and came back; and the one applier
// of the engine's events behind it (`eventFeed.js`), which the CAD app's sync shares.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createEventFeed } from './eventFeed.js';
import { createEventSocket, eventSocketUrl } from './eventSocket.js';

/** WebSocket as the page has it, every one made kept in `made`; a test opens, closes and speaks for the engine. */
function fakeWebSocket() {
  const made = [];
  class FakeSocket {
    constructor(url) { this.url = url; this.readyState = 0; this.sent = []; this.closedWith = null; made.push(this); }
    send(text) { assert.equal(this.readyState, 1, 'sent only once open'); this.sent.push(JSON.parse(text)); }
    close(code) { this.closedWith = code; this.readyState = 3; }
    // What the engine does to it:
    answer() { this.readyState = 1; this.onopen?.({}); }
    say(batch) { this.onmessage?.({ data: JSON.stringify(batch) }); }
    drop() { this.readyState = 3; this.onerror?.({}); this.onclose?.({ code: 1006 }); }
  }
  return { made, FakeSocket, live: () => made.filter(socket => socket.closedWith === null && socket.readyState !== 3) };
}
const settled = () => new Promise(resolve => setTimeout(resolve, 0));
const BASE = 'http://127.0.0.1:4178/p/x';

test("the socket's address is the events route of the page's origin, as ws: or wss:", () => {
  assert.equal(eventSocketUrl('', BASE), 'ws://127.0.0.1:4178/api/events');
  assert.equal(eventSocketUrl('', 'https://cad.example.org/p/x'), 'wss://cad.example.org/api/events');
  assert.equal(eventSocketUrl('http://one.test/pane', BASE), 'ws://one.test/pane/api/events');
});

test('one socket says everything subscribed, and again, whole, when that changes; the last to go closes it', async () => {
  const { made, FakeSocket, live } = fakeWebSocket();
  const port = createEventSocket({ origin: 'http://one.test', WebSocket: FakeSocket, base: BASE });
  const first = [];
  const second = [];
  const stopFirst = port.subscribe({ documents: ['b', 'a'], places: [] }, event => first.push(event));
  const stopSecond = port.subscribe({ documents: ['a'], places: ['recents'] }, event => second.push(event));
  await settled();
  assert.equal(made.length, 1, 'two subscriptions made at once are one socket');
  assert.equal(made[0].url, 'ws://one.test/api/events');
  made[0].answer();
  assert.deepEqual(made[0].sent, [{ watch: { documents: ['a', 'b'], places: ['recents'] }, cursor: null }]);
  made[0].say({ events: [{ event: 'document', data: { id: 'a', version: 'v1', files: [] } }], cursor: 'c1' });
  assert.deepEqual([first, second].map(heard => heard.map(({ event, data }) => [event, data.id])), [[['document', 'a']], [['document', 'a']]],
    'every subscriber that watches it hears it');
  stopFirst();
  await settled();
  assert.equal(made.length, 1, 'the same socket');
  assert.deepEqual(made[0].sent.at(-1), { watch: { documents: ['a'], places: ['recents'] }, cursor: null },
    'the whole watch again; the cursor was given for another');
  stopSecond();
  await settled();
  assert.equal(live().length, 0, 'nothing watched: no socket');
  assert.equal(made[0].closedWith, 1000);
  port.dispose();
});

test('a subscription that names nothing opens the socket with nothing named, and hears the engine, the settings and the connection', async () => {
  const { FakeSocket, live } = fakeWebSocket();
  const port = createEventSocket({ WebSocket: FakeSocket, base: BASE, setTimeout: () => 1, clearTimeout: () => {} });
  const heard = [];
  const stop = port.subscribe({}, ({ event, data }) => heard.push([event, data?.instance ?? data?.connected ?? null]));
  await settled();
  live()[0].answer();
  assert.deepEqual(live()[0].sent, [{ watch: { documents: [], places: [] }, cursor: null }]);
  live()[0].say({ events: [{ event: 'engine', data: { instance: 'i1' } }, { event: 'settings', data: { language: { locale: null } } }], cursor: 'c1' });
  live()[0].drop();
  assert.deepEqual(heard, [['engine', 'i1'], ['settings', null], ['connection', false]]);
  stop();
  port.dispose();
});

test('what is heard again unchanged is not handed on; a subscriber that joins hears the latest of each at once', async () => {
  const { FakeSocket, live } = fakeWebSocket();
  const port = createEventSocket({ WebSocket: FakeSocket, base: BASE });
  const heard = [];
  port.subscribe({ documents: ['a'] }, event => heard.push(event));
  await settled();
  live()[0].answer();
  const engine = { event: 'engine', data: { instance: 'i1' } };
  live()[0].say({ events: [engine, { event: 'document', data: { id: 'a', version: 'v1' } }], cursor: 'c1' });
  live()[0].say({ events: [{ event: 'document', data: { id: 'a', version: 'v2' } }], cursor: 'c2' });
  live()[0].say({ events: [engine, { event: 'document', data: { id: 'a', version: 'v2' } }], cursor: 'c3' });
  assert.deepEqual(heard.map(({ data }) => data.version ?? data.instance), ['i1', 'v1', 'v2'], 'the current state said again is no news');
  const later = [];
  port.subscribe({ documents: ['a'] }, event => later.push(event));
  await settled();
  assert.deepEqual(later.map(({ data }) => data.version ?? data.instance), ['i1', 'v2']);
  assert.equal(live()[0].sent.length, 1, 'what it names was named already: nothing new to say');
  port.dispose();
});

test('a hidden page closes its socket, and a shown one opens it again with the cursor of its last answer', async () => {
  const { made, FakeSocket, live } = fakeWebSocket();
  let hidden = false;
  const listeners = new Set();
  const visibility = { hidden: () => hidden, subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); } };
  const port = createEventSocket({ WebSocket: FakeSocket, base: BASE, visibility });
  const heard = [];
  port.subscribe({ documents: ['a'] }, event => heard.push(event));
  await settled();
  live()[0].answer();
  live()[0].say({ events: [{ event: 'document', data: { id: 'a', version: 'v1' } }], cursor: 'c1' });
  hidden = true;
  for (const listener of listeners) listener();
  await settled();
  assert.equal(live().length, 0, 'hidden: the connection is let go');
  assert.equal(made[0].closedWith, 1000);
  hidden = false;
  for (const listener of listeners) listener();
  await settled();
  assert.equal(made.length, 2);
  live()[0].answer();
  assert.deepEqual(live()[0].sent, [{ watch: { documents: ['a'], places: [] }, cursor: 'c1' }], 'where it was');
  live()[0].say({ events: [{ event: 'document', data: { id: 'a', version: 'v9' } }], cursor: 'c2' });
  assert.deepEqual(heard.at(-1), { event: 'document', data: { id: 'a', version: 'v9' } });
  assert.equal(heard.some(({ event }) => event === 'connection'), false, 'a page hidden and shown is no engine gone');
  port.dispose();
  assert.equal(listeners.size, 0);
});

test('an engine away is said once to every subscriber; the socket is tried again, waiting longer, and its coming back is said', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { made, FakeSocket, live } = fakeWebSocket();
  const port = createEventSocket({ WebSocket: FakeSocket, base: BASE, retryMs: [1000, 5000], fetch: async () => new Response(null, { status: 426 }) });
  const heard = [];
  port.subscribe({ documents: ['a'] }, event => heard.push(event));
  await Promise.resolve();
  await Promise.resolve();
  live()[0].answer();
  live()[0].say({ events: [{ event: 'document', data: { id: 'a', version: 'v1' } }], cursor: 'c1' });
  live()[0].drop();
  assert.equal(live().length, 0);
  t.mock.timers.tick(999);
  assert.equal(made.length, 1);
  t.mock.timers.tick(1);
  assert.equal(made.length, 2);
  live()[0].drop();  // never opened
  t.mock.timers.tick(4999);
  assert.equal(made.length, 2);
  t.mock.timers.tick(1);
  assert.equal(made.length, 3);
  live()[0].answer();
  assert.deepEqual(live()[0].sent, [{ watch: { documents: ['a'], places: [] }, cursor: 'c1' }]);
  assert.deepEqual(heard.filter(({ event }) => event === 'connection').map(({ data }) => data.connected), [false, true]);
  port.dispose();
  assert.equal(live().length, 0);
});

test('a socket kept open says it is still there every few minutes', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { FakeSocket, live } = fakeWebSocket();
  const port = createEventSocket({ WebSocket: FakeSocket, base: BASE, keepaliveMs: 240_000 });
  port.subscribe({ places: ['recents'] }, () => {});
  await Promise.resolve();
  await Promise.resolve();
  live()[0].answer();
  t.mock.timers.tick(239_999);
  assert.equal(live()[0].sent.length, 1);
  t.mock.timers.tick(1);
  t.mock.timers.tick(240_000);
  assert.deepEqual(live()[0].sent.slice(1), [{ keepalive: true }, { keepalive: true }]);
  port.dispose();
});

test('a name the engine does not watch is told to the subscribers naming it alone, a later one at once', async () => {
  const { FakeSocket, live } = fakeWebSocket();
  const port = createEventSocket({ WebSocket: FakeSocket, base: BASE });
  const document = [];
  const place = [];
  port.subscribe({ documents: ['a'] }, event => document.push(event));
  port.subscribe({ places: ['nowhere'] }, event => place.push(event));
  await settled();
  live()[0].answer();
  live()[0].say({ events: [], cursor: 'c1', refused: [{ kind: 'place', name: 'nowhere', error: 'nowhere is no place of the home' }] });
  assert.deepEqual([document, place.map(({ event, data }) => [event, data.name])], [[], [['refused', 'nowhere']]]);
  const later = [];
  port.subscribe({ places: ['nowhere'], documents: ['b'] }, event => later.push(event));
  await settled();
  assert.deepEqual(later.filter(({ event }) => event === 'refused').map(({ data }) => data.name), ['nowhere']);
  assert.deepEqual(live()[0].sent.at(-1).watch, { documents: ['a', 'b'], places: [] }, 'said again without it');
  // A watch refused whole: once, to everyone.
  live()[0].say({ events: [], cursor: 'c1', refused: [{ kind: 'watch', error: 'a message is ...' }] });
  live()[0].say({ events: [], cursor: 'c1', refused: [{ kind: 'watch', error: 'a message is ...' }] });
  assert.equal(document.filter(({ event }) => event === 'refused').length, 1);
  port.dispose();
});

test("an engine that answers and refuses the page's credential is no engine of the page's: said gone, and refused", async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { FakeSocket, live } = fakeWebSocket();
  const asked = [];
  const fetch = async (url) => { asked.push(url); return Response.json({ error: 'engine token required', hint: 'open the link again' }, { status: 403 }); };
  const port = createEventSocket({ WebSocket: FakeSocket, base: BASE, fetch, retryMs: [1000] });
  const heard = [];
  port.subscribe({ places: ['recents'] }, event => heard.push(event));
  await Promise.resolve();
  await Promise.resolve();
  live()[0].answer();
  live()[0].drop();  // the token replaced: closed
  t.mock.timers.tick(1000);
  live()[0].drop();  // refused at the handshake, which a WebSocket cannot say: asked as a plain request
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(asked, ['/api/events']);
  assert.deepEqual(heard.filter(({ event }) => event === 'connection').map(({ data }) => data),
    [{ connected: false }, { connected: false, refused: true }]);
  port.dispose();
});

test("a service that asks who is asking refuses with a 401, read as refused; any other answer is an engine away", async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  for (const [status, expected] of [[401, [{ connected: false }, { connected: false, refused: true }]], [426, [{ connected: false }]],
    [403, [{ connected: false }]]]) {
    const { FakeSocket, live } = fakeWebSocket();
    const fetch = async () => Response.json({ error: 'no credential came with the request' }, { status });
    const port = createEventSocket({ WebSocket: FakeSocket, base: BASE, fetch, retryMs: [1000] });
    const heard = [];
    port.subscribe({ places: ['recents'] }, event => heard.push(event));
    await Promise.resolve();
    await Promise.resolve();
    live()[0].drop();  // never opened: asked as a plain request
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(heard.filter(({ event }) => event === 'connection').map(({ data }) => data), expected, `status ${status}`);
    port.dispose();
  }
});

test("the feed keeps a cursor for the watch it was given for, and forgets what no one watches", async () => {
  const feed = createEventFeed();
  const heard = [];
  const stop = feed.subscribe({ documents: ['a'] }, event => heard.push(event));
  const asked = feed.request();
  assert.deepEqual(asked, { watch: { documents: ['a'], places: [] }, cursor: null, key: asked.key });
  feed.apply({ events: [{ event: 'document', data: { id: 'a', version: 'v1' } }], cursor: 'c1' }, asked.key);
  assert.equal(feed.request().cursor, 'c1');
  stop();
  assert.equal(feed.request().watch, null);
  const again = [];
  feed.subscribe({ documents: ['a'] }, event => again.push(event));
  await settled();
  assert.deepEqual(again, [], 'forgotten: heard as it is when the engine next says it');
  assert.equal(feed.request().cursor, null, 'asked as it is now: the cursor of the same watch is of one that heard it');
  feed.apply({ events: [{ event: 'document', data: { id: 'a', version: 'v1' } }], cursor: 'c2' }, feed.request().key);
  assert.deepEqual(again.map(({ data }) => data.version), ['v1']);
  assert.deepEqual(heard.map(({ data }) => data.version), ['v1']);
});
