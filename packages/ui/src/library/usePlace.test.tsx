// One place of the home on screen over the REAL workspace (`createWorkspace`), its engine a fetch whose reads wait for
// the test to answer them and its events a port the test speaks through: a place moving mid-read, a search hearing its
// place move, a row that is gone, two readers of one place, and a read that fails and is asked again.
import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { createWorkspace } from '@cad/core/client';
import { usePlace } from '../../dist/library/home.js';

afterEach(cleanup);

/** The engine: each read of the home waits until `answer` (its revision, its rows) or `fail`, in the order asked. */
function engine() {
  const waiting: { url: URL; resolve(response: Response): void; reject(error: unknown): void }[] = [];
  const fetch = (url: RequestInfo | URL) => new Promise<Response>((resolve, reject) => waiting.push({ url: new URL(String(url)), resolve, reject }));
  const asked = () => waiting.map(({ url }) => `${url.searchParams.get('place')}${url.searchParams.get('q') ? ` q=${url.searchParams.get('q')}` : ''}`);
  const answer = async (revision: string | null, rows: object[] = []) => {
    const next = waiting.shift()!;
    const place = next.url.searchParams.get('place');
    await act(async () => { next.resolve(Response.json({ place, q: next.url.searchParams.get('q'), rows, recent: [], projects: [], truncated: false,
      revision: next.url.searchParams.get('q') ? null : revision })); await settle(); });
  };
  const fail = async () => { await act(async () => { waiting.shift()!.reject(new TypeError('Failed to fetch')); await settle(); }); };
  return { fetch: fetch as typeof globalThis.fetch, waiting, asked, answer, fail };
}
/** An events port the test speaks through. */
function port() {
  const subscriptions = new Set<{ watched: { places?: string[] }; onEvent(event: { event: string; data: unknown }): void }>();
  return {
    subscriptions,
    subscribe(watched: { places?: string[] }, onEvent: (event: { event: string; data: unknown }) => void) {
      const entry = { watched, onEvent };
      subscriptions.add(entry);
      return () => { subscriptions.delete(entry); };
    },
    say: (event: string, data: unknown) => act(async () => { for (const { onEvent } of [...subscriptions]) onEvent({ event, data }); await settle(); }),
  };
}
const settle = () => new Promise(resolve => setTimeout(resolve, 0));
const row = (id: string, extra: object = {}) => ({ id, kind: 'step', name: `${id}.step`, path: `/w/${id}.step`, project: null, folder: false, gone: false,
  version: 'f1', size: 1, updated: 1, opened: 1, starred: false, picture: null, parts: null, ...extra });

it('a place switched while its read is out shows the new place\'s read alone, and the old read is let go', async () => {
  const engineReads = engine();
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events });
  const { result, rerender } = renderHook(({ place }) => usePlace(workspace, place), { initialProps: { place: 'recents' } });
  await act(settle);
  rerender({ place: 'starred' });
  await act(settle);
  expect(engineReads.asked()).toEqual(['recents', 'starred']);
  await engineReads.answer('R1', [row('a')]);
  expect([result.current.place, result.current.read]).toEqual(['starred', null]);
  await engineReads.answer('S1', [row('b')]);
  expect([result.current.place, result.current.read?.rows.map(each => each.id)]).toEqual(['starred', ['b']]);
  expect([...events.subscriptions].map(({ watched }) => watched.places)).toEqual([['starred']], 'one watch, of the place on screen');
});

it('a revision said while the read is out is asked for once it lands, where the read answered another; the same one is no news', async () => {
  const engineReads = engine();
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events });
  const { result } = renderHook(() => usePlace(workspace, 'recents'));
  await act(settle);
  await events.say('home', { place: 'recents', revision: 'R1' });
  await engineReads.answer('R1', [row('a')]);
  expect(engineReads.waiting).toHaveLength(0);
  await events.say('home', { place: 'recents', revision: 'R1' });
  expect(engineReads.waiting).toHaveLength(0);
  await events.say('home', { place: 'recents', revision: 'R2' });
  expect(engineReads.asked()).toEqual(['recents']);
  await events.say('home', { place: 'recents', revision: 'R3' });
  await engineReads.answer('R2', [row('a'), row('b')]);
  expect(engineReads.asked()).toEqual(['recents'], 'R3 was said while R2\'s read was out: asked again');
  await engineReads.answer('R3', [row('c')]);
  expect(result.current.read?.rows.map(each => each.id)).toEqual(['c']);
  expect(engineReads.waiting).toHaveLength(0);
});

it('a search is asked once typing rests, and again as its place moves, by the one watch of the place', async () => {
  const engineReads = engine();
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events });
  const { result, rerender } = renderHook(({ q }) => usePlace(workspace, 'project/p1', { q }), { initialProps: { q: '' } });
  await act(settle);
  await engineReads.answer('R1', [row('a'), row('b')]);
  const watch = [...events.subscriptions][0];
  for (const q of ['b', 'br']) { rerender({ q }); await act(settle); }
  expect([...events.subscriptions]).toEqual([watch], 'the words do not make the watch again');
  await engineReads.answer(null, [row('b')]);
  await engineReads.answer(null, [row('b')]);
  expect([result.current.words, result.current.read?.rows.map(each => each.id)]).toEqual(['br', ['b']]);
  await events.say('home', { place: 'project/p1', revision: 'R1' });
  expect(engineReads.waiting).toHaveLength(0);
  await events.say('home', { place: 'project/p1', revision: 'R2' });
  expect(engineReads.asked()).toEqual(['project/p1 q=br'], 'the place moved: the search asked again with the words on screen');
  await engineReads.answer(null, [row('b'), row('bracket')]);
  expect(result.current.read?.rows.map(each => each.id)).toEqual(['b', 'bracket']);
});

it('a row that is gone is the engine\'s row as it is, said gone', async () => {
  const engineReads = engine();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events: port() });
  const { result } = renderHook(() => usePlace(workspace, 'starred'));
  await act(settle);
  await engineReads.answer('S1', [row('a', { gone: true, starred: true, picture: 'p' })]);
  expect(result.current.read?.rows.map(each => [each.id, each.gone, each.starred])).toEqual([['a', true, true]]);
});

it('two readers of one place: one reading past the other does not keep the other from hearing the place move', async () => {
  const engineReads = engine();
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events });
  const a = renderHook(() => usePlace(workspace, 'recents'));
  await act(settle);
  await engineReads.answer('R1', [row('a')]);
  const b = renderHook(() => usePlace(workspace, 'recents'));
  await act(settle);
  await engineReads.answer('R2', [row('a'), row('b')]);
  await events.say('home', { place: 'recents', revision: 'R2' });
  expect(engineReads.asked()).toEqual(['recents'], 'A, which shows R1, asks; B, which shows R2, does not');
  await engineReads.answer('R2', [row('a'), row('b')]);
  expect([a.result.current.read?.revision, b.result.current.read?.revision]).toEqual(['R2', 'R2']);
});

it('a read that failed with a revision said during it is asked again; one that fails again is asked on the engine\'s return and as the page is shown', async () => {
  const engineReads = engine();
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events });
  const { result } = renderHook(() => usePlace(workspace, 'recents'));
  await act(settle);
  await events.say('home', { place: 'recents', revision: 'R2' });
  await engineReads.fail();
  expect(engineReads.asked()).toEqual(['recents'], 'asked again at once: the place moved while its read failed');
  await engineReads.fail();
  expect([result.current.failed, engineReads.waiting.length]).toEqual([true, 0]);
  await events.say('connection', { connected: false });
  await events.say('connection', { connected: true });
  expect(engineReads.asked()).toEqual(['recents'], 'the engine back');
  await engineReads.fail();
  await act(async () => { document.dispatchEvent(new Event('visibilitychange')); await settle(); });
  expect(engineReads.asked()).toEqual(['recents'], 'the page shown');
  await engineReads.answer('R3', [row('a')]);
  expect([result.current.failed, result.current.read?.revision]).toEqual([false, 'R3']);
  await events.say('home', { place: 'recents', revision: 'R3' });
  expect(engineReads.waiting).toHaveLength(0);
});
