import { afterEach, expect, it, vi } from 'vitest';
import { createPolledEvents } from './documentEvents';

// The CAD app's events port: each document a view watches read again once a second through the tunnel, what moved
// said as the engine's stream says it.
afterEach(() => { vi.useRealTimers(); });

it('says a watched document\'s first state, then each version and build that moves, its going, and the engine away and back', async () => {
  vi.useFakeTimers();
  let answer: () => Response = () => Response.json({ id: 'a', version: 'v1', files: [], build: { state: 'idle', progress: null, failure: null } });
  const fetch = vi.fn(async (url: string) => { expect(url).toBe('http://cad.invalid/api/documents/a'); return answer(); });
  const port = createPolledEvents(fetch as never, { pollMs: 1000 });
  const heard: { event: string; data: any }[] = [];
  const stop = port.subscribe({ documents: ['a'], places: ['recents'] }, event => heard.push(event));
  await vi.advanceTimersByTimeAsync(0);
  expect(heard.map(({ event, data }) => [event, data.version ?? data.state])).toEqual([['document', 'v1'], ['build', 'idle']]);
  await vi.advanceTimersByTimeAsync(1000);
  expect(heard).toHaveLength(2);
  answer = () => Response.json({ id: 'a', version: 'v2', files: [], build: { state: 'building', progress: { stage: 'run' }, failure: null } });
  await vi.advanceTimersByTimeAsync(1000);
  expect(heard.slice(2).map(({ event, data }) => [event, data.version ?? data.state])).toEqual([['document', 'v2'], ['build', 'building']]);
  answer = () => Response.json({ error: 'no document a is here' }, { status: 404 });
  await vi.advanceTimersByTimeAsync(1000);
  expect(heard.at(-1)).toEqual({ event: 'document', data: { id: 'a', gone: true } });
  answer = () => { throw new TypeError('The CAD plugin could not be reached.'); };
  await vi.advanceTimersByTimeAsync(1000);
  expect(heard.at(-1)).toEqual({ event: 'connection', data: { connected: false } });
  answer = () => Response.json({ id: 'a', version: 'v2', files: [] });
  await vi.advanceTimersByTimeAsync(10_000);
  expect(heard.slice(-2)).toEqual([{ event: 'connection', data: { connected: true } }, { event: 'document', data: { id: 'a', version: 'v2', files: [] } }]);
  stop();
  const calls = fetch.mock.calls.length;
  await vi.advanceTimersByTimeAsync(5000);
  expect(fetch.mock.calls.length).toBe(calls);
  port.dispose();
});
