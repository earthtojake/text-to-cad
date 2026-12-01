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
