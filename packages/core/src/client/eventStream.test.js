// A page's one stream of its engine's events, against a stand-in EventSource: one stream for everything subscribed,
// opened again when that changes, closed while the page is hidden and opened again (a resync) when it is shown, tried
// again after the engine refused it, and every subscriber told when the engine went and came back.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createEventStream } from './eventStream.js';

/** EventSource as the page has it, every one made kept in `made`; a test opens, fails and speaks for it. */
function fakeEventSource() {
  const made = [];
  class FakeSource {
    constructor(url) { this.url = url; this.readyState = 0; this.listeners = new Map(); this.closed = false; made.push(this); }
    addEventListener(name, listener) { this.listeners.set(name, [...(this.listeners.get(name) || []), listener]); }
    close() { this.closed = true; this.readyState = 2; }
    // What the engine does to it:
    answer() { this.readyState = 1; this.onopen?.(); }
    say(name, data) { for (const listener of this.listeners.get(name) || []) listener({ data: JSON.stringify(data) }); }
    drop(gaveUp = false) { this.readyState = gaveUp ? 2 : 0; this.onerror?.(); }
  }
  return { made, FakeSource, live: () => made.filter(source => !source.closed) };
}
const settled = () => new Promise(resolve => setTimeout(resolve, 0));

test('one stream names everything subscribed, and is opened again when that changes; the last to go closes it', async () => {
  const { made, FakeSource, live } = fakeEventSource();
  const port = createEventStream({ origin: 'http://one.test', EventSource: FakeSource });
  const first = [];
  const second = [];
  const stopFirst = port.subscribe({ documents: ['b', 'a'], places: [] }, event => first.push(event));
  const stopSecond = port.subscribe({ documents: ['a'], places: ['recents'], exports: ['job-1'] }, event => second.push(event));
  await settled();
  assert.equal(made.length, 1, 'two subscriptions made at once are one stream');
  assert.equal(live()[0].url, 'http://one.test/api/events?doc=a&doc=b&home=recents&export=job-1');
  live()[0].answer();
  live()[0].say('document', { id: 'a', version: 'v1', files: [] });
  assert.deepEqual([first, second].map(heard => heard.map(({ event, data }) => [event, data.id])), [[['document', 'a']], [['document', 'a']]],
    'every subscriber hears every event (each takes its own)');
  stopFirst();
  await settled();
  assert.equal(live().length, 1);
  assert.equal(live()[0].url, 'http://one.test/api/events?doc=a&home=recents&export=job-1', 'opened again for what is still watched');
  assert.equal(made[0].closed, true);
  stopSecond();
  await settled();
  assert.equal(live().length, 0, 'nothing watched: no stream');
  port.dispose();
});

test('a subscription that names nothing opens the stream with nothing named, and hears the engine, the settings and the connection', async () => {
  const { FakeSource, live } = fakeEventSource();
  const port = createEventStream({ origin: 'http://one.test', EventSource: FakeSource });
  const heard = [];
  const stop = port.subscribe({}, ({ event, data }) => heard.push([event, data?.instance ?? data?.connected ?? null]));
  await settled();
  assert.equal(live()[0].url, 'http://one.test/api/events');
  live()[0].answer();
  live()[0].say('engine', { instance: 'i1' });
  live()[0].say('settings', { language: { locale: null } });
  live()[0].drop();
  assert.deepEqual(heard, [['engine', 'i1'], ['settings', null], ['connection', false]]);
  stop();
  await settled();
  assert.equal(live().length, 0, 'no subscription: no stream');
  port.dispose();
});

test('a subscriber that joins an open stream hears what it said already, as its first events would', async () => {
  const { FakeSource, live } = fakeEventSource();
  const port = createEventStream({ EventSource: FakeSource });
  port.subscribe({ documents: ['a'], places: [] }, () => {});
  await settled();
  live()[0].answer();
  live()[0].say('engine', { instance: 'i1' });
  live()[0].say('document', { id: 'a', version: 'v1' });
  live()[0].say('document', { id: 'a', version: 'v2' });
  const heard = [];
  port.subscribe({ documents: ['a'], places: [] }, event => heard.push(event));
  await settled();
  assert.deepEqual(heard.map(({ event, data }) => [event, data.version ?? data.instance]), [['engine', 'i1'], ['document', 'v2']], 'the latest of each');
  assert.equal(live().length, 1, 'what it names is named already: the same stream');
  port.dispose();
});

test('a hidden page closes its stream and a shown one opens it again: a resync, its first events the state now', async () => {
  const { made, FakeSource, live } = fakeEventSource();
  let hidden = false;
  const listeners = new Set();
  const visibility = { hidden: () => hidden, subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); } };
  const port = createEventStream({ EventSource: FakeSource, visibility });
  const heard = [];
  port.subscribe({ documents: ['a'], places: [] }, event => heard.push(event));
  await settled();
  live()[0].answer();
  hidden = true;
  for (const listener of listeners) listener();
  await settled();
  assert.equal(live().length, 0, 'hidden: the connection is let go');
  hidden = false;
  for (const listener of listeners) listener();
  await settled();
  assert.equal(made.length, 2);
  live()[0].answer();
  live()[0].say('document', { id: 'a', version: 'v9' });
  assert.deepEqual(heard.at(-1), { event: 'document', data: { id: 'a', version: 'v9' } });
  assert.equal(heard.some(({ event }) => event === 'connection'), false, 'a page hidden and shown is no engine gone');
  port.dispose();
  assert.equal(listeners.size, 0);
});

test('an engine away is said once to every subscriber; the stream is tried again, waiting longer, and its coming back is said', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { made, FakeSource, live } = fakeEventSource();
  const port = createEventStream({ EventSource: FakeSource, retryMs: [1000, 5000] });
  const heard = [];
  port.subscribe({ documents: ['a'], places: [] }, event => heard.push(event));
  await Promise.resolve();
  live()[0].answer();
  // The browser trying again by itself: away, and back when it answers.
  live()[0].drop();
  live()[0].answer();
  // Given up (the engine refused the stream): tried again after a second, then five.
  live()[0].drop(true);
  assert.equal(live().length, 0);
  t.mock.timers.tick(999);
  assert.equal(made.length, 1);
  t.mock.timers.tick(1);
  assert.equal(made.length, 2);
  live()[0].drop(true);
  t.mock.timers.tick(4999);
  assert.equal(made.length, 2);
  t.mock.timers.tick(1);
  assert.equal(made.length, 3);
  live()[0].answer();
  assert.deepEqual(heard.map(({ data }) => data.connected), [false, true, false, true]);
  port.dispose();
  assert.equal(live().length, 0);
});

test('an address the engine refuses whole (a 400) is said refused to every subscriber, a later one at once, and not opened again until that changes', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { made, FakeSource, live } = fakeEventSource();
  const asked = [];
  const fetch = async (url) => { asked.push(url); return Response.json({ error: 'no document b is here', hint: 'watch documents that are' }, { status: 400 }); };
  const port = createEventStream({ EventSource: FakeSource, fetch, retryMs: [1000] });
  const first = [];
  port.subscribe({ documents: ['b'] }, event => first.push(event));
  await Promise.resolve();
  live()[0].drop(true);
  for (let turn = 0; turn < 5; turn += 1) await Promise.resolve();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(asked, ['/api/events?doc=b']);
  assert.deepEqual(first.at(-1), { event: 'refused', data: { kind: 'watch', error: 'no document b is here' } });
  t.mock.timers.tick(5000);
  assert.equal(made.length, 1, 'not opened again for the same');
  const later = [];
  port.subscribe({ documents: ['b'] }, event => later.push(event));
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(later.map(({ event }) => event), ['refused']);
  assert.equal(made.length, 1);
  // What is watched changes: the stream is opened for it.
  port.subscribe({ documents: ['c'] }, () => {});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(made.length, 2);
  port.dispose();
});

test('a name the engine does not watch is told to the subscribers naming it alone, a later one at once, and left out of the next address', async () => {
  const { made, FakeSource, live } = fakeEventSource();
  const port = createEventStream({ EventSource: FakeSource, fetch: async () => { throw new Error('not asked'); } });
  const document = [];
  const job = [];
  port.subscribe({ documents: ['a'] }, event => document.push(event));
  port.subscribe({ exports: ['old-job'] }, event => job.push(event));
  await settled();
  assert.equal(live()[0].url, '/api/events?doc=a&export=old-job');
  live()[0].answer();
  live()[0].say('refused', { kind: 'export', name: 'old-job', error: 'no export old-job here' });
  assert.deepEqual([document, job.map(({ event, data }) => [event, data.name])], [[], [['refused', 'old-job']]]);
  const later = [];
  port.subscribe({ exports: ['old-job'], documents: ['b'] }, event => later.push(event));
  await settled();
  assert.deepEqual(later.filter(({ event }) => event === 'refused').map(({ data }) => data.name), ['old-job']);
  assert.equal(live()[0].url, '/api/events?doc=a&doc=b', 'opened again without it');
  assert.equal(made.length, 2);
  port.dispose();
});

test('an export job named is one more name on the stream, which is not opened again when the job is let go; a stream the engine answers otherwise than 400 is let go', async () => {
  const { made, FakeSource, live } = fakeEventSource();
  let cancelled = 0;
  const fetch = async () => new Response(new ReadableStream({ cancel() { cancelled += 1; } }), { status: 503 });
  const port = createEventStream({ EventSource: FakeSource, fetch, setTimeout: () => 1, clearTimeout: () => {} });
  port.subscribe({ documents: ['d1'] }, () => {});
  await settled();
  const states = [];
  const stop = port.subscribe({ exports: ['j1'] }, ({ event, data }) => { if (event === 'export') states.push(data.state); });
  await settled();
  for (const state of ['queued', 'running', 'ready']) live()[0].say('export', { id: 'j1', state });
  stop();
  await settled();
  // Followed again (a caller that watches state by state), and let go: the stream that names it already serves.
  port.subscribe({ exports: ['j1'] }, () => {})();
  await settled();
  assert.deepEqual([states, made.length, live()[0].url], [['queued', 'running', 'ready'], 2, '/api/events?doc=d1&export=j1']);
  live()[0].drop(true);
  await settled();
  await settled();
  assert.equal(cancelled, 1, 'the answer read only to hear a refusal is let go');
  port.dispose();
});

test('an engine that answers and refuses the page\'s token is no engine of the page\'s: said gone, and refused', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { FakeSource, live } = fakeEventSource();
  const fetch = async () => Response.json({ error: 'engine token required', hint: 'open the link again' }, { status: 403 });
  const port = createEventStream({ EventSource: FakeSource, fetch, retryMs: [1000] });
  const heard = [];
  port.subscribe({ places: ['recents'] }, event => heard.push(event));
  await Promise.resolve();
  live()[0].answer();
  live()[0].drop(true);
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(heard.filter(({ event }) => event === 'connection').map(({ data }) => data),
    [{ connected: false }, { connected: false, refused: true }]);
  port.dispose();
});
