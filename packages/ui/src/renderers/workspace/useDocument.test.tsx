import { queryObjects } from 'node:v8';
import { act, cleanup, renderHook } from '@testing-library/react';
import { StrictMode, createElement } from 'react';
import { afterEach, expect, it, vi } from 'vitest';
import { useDocument } from './useDocument.js';

// The one document hook, against stand-in documents (a backend whose versions and changes a test sets) and a stand-in
// reader: every way a load goes -- first read, a new version behind the one on screen, failures and Retry, a document
// gone, its build, a preview and its Reset, Stop, a document that never changes, the engine coming back, a value that
// broke after it was drawn.

afterEach(() => { cleanup(); vi.useRealTimers(); vi.clearAllMocks(); });

type Change = { type: string; [key: string]: unknown };
/** A backend of one document, `a`: its version now, and `say(change)` to its watchers. */
function backend({ version = 'v1', watched = true } = {}) {
  const watchers = new Set<(change: Change) => void>();
  const state = { version, missing: false, fail: null as unknown };
  const documentAt = (at: string) => ({
    id: 'a', kind: 'xbf', name: 'a.xbf', version: at, files: [{ name: 'a.xbf', size: 1, version: at }],
    read: vi.fn(async () => new Uint8Array([1])),
    ...(watched ? { watch: (onChange: (change: Change) => void) => { watchers.add(onChange); return () => watchers.delete(onChange); } } : {}),
  });
  const documents = {
    open: vi.fn(async () => {
      if (state.missing) throw Object.assign(new Error('no document a is here'), { status: 404, code: 'cad-file-missing' });
      if (state.fail) { const failure = state.fail; state.fail = null; throw failure; }
      return documentAt(state.version);
    }),
  };
  const say = (change: Change) => { for (const watcher of [...watchers]) watcher(change); };
  return { state, documents, say, watchers, documentAt };
}
/** A document at a version, as a family holds one already. */
const documentAt = (version: string) => ({ id: 'a', kind: 'xbf', name: 'a.xbf', version, files: [{ name: 'a.xbf', size: 1, version }], read: vi.fn() });
type Value = { of: string; preview?: boolean };
/** A reader: each read's answer in turn (a value of the document's version, or a failure), noted with what it was given. */
function reader(...answers: (unknown | ((document: any) => unknown))[]) {
  return vi.fn(async (document: any, context: any) => {
    const next = answers.length ? answers.shift() : undefined;
    const answer = typeof next === 'function' ? await (next as (document: any, context: any) => unknown)(document, context) : next;
    if (answer instanceof Error) throw answer;
    return (answer ?? { of: document.version, ...(context.preview ? { preview: true } : {}) }) as Value;
  });
}
const unreadable = () => Object.assign(new Error('the reader refused its bytes'), { code: 'view-core-unreadable' });

it('reads the document once it is opened, and says nothing failed', async () => {
  const { documents } = backend();
  const read = reader();
  const release = vi.fn();
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read, release }));
  expect(hook.result.current).toMatchObject({ busy: true, value: null, progress: { phase: 'read', label: 'Opening document' } });
  await vi.waitFor(() => expect(hook.result.current.value).toEqual({ of: 'v1' }));
  expect(hook.result.current).toMatchObject({ version: 'v1', busy: false, updating: false, progress: null, failure: null, gone: false,
    drawn: { of: 'v1' }, drawnVersion: 'v1' });
  expect(documents.open).toHaveBeenCalledWith('/m/a.xbf', expect.objectContaining({ signal: expect.any(AbortSignal) }));
  expect(read.mock.calls[0][1].previous).toEqual([]);
  hook.unmount();
  await vi.waitFor(() => expect(release).toHaveBeenCalledWith({ of: 'v1' }));
});

it('reads a new version behind the one on screen, with it as previous, and lets the old one go only once the new is drawn', async () => {
  const { state, documents, say } = backend();
  let land = (_value: Value) => {};
  const read = reader(undefined, () => new Promise(resolve => { land = resolve; }));
  const release = vi.fn();
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read, release }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  const first = hook.result.current.value;
  state.version = 'v2';
  act(() => say({ type: 'version', version: 'v2' }));
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  expect(hook.result.current).toMatchObject({ value: first, version: 'v1', busy: true, updating: true });
  expect(read.mock.calls[1][1].previous).toEqual([first]);
  expect(release).not.toHaveBeenCalled();
  await act(async () => { land({ of: 'v2' }); });
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v2'));
  expect(hook.result.current).toMatchObject({ value: { of: 'v2' }, updating: false });
  expect(release).toHaveBeenCalledWith(first);
  // A version heard that is the one on screen reads nothing.
  act(() => say({ type: 'version', version: 'v2' }));
  await act(async () => {});
  expect(read).toHaveBeenCalledTimes(2);
  hook.unmount();
});

it('says a first failure, and a Retry opens and reads it afresh; an engine that comes back retries one that may pass', async () => {
  const { state, documents, say } = backend();
  state.fail = Object.assign(new TypeError('Failed to fetch'), { failure: { kind: 'network' } });
  const read = reader();
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read }));
  await vi.waitFor(() => expect(hook.result.current.failure).not.toBeNull());
  expect(hook.result.current).toMatchObject({ busy: false, value: null, failure: { version: '', retryable: true, stopped: false } });
  act(() => hook.result.current.retry());
  await vi.waitFor(() => expect(hook.result.current.value).toEqual({ of: 'v1' }));
  expect(hook.result.current.failure).toBeNull();
  // A Retry with a value on screen reads afresh, the value kept meanwhile.
  act(() => hook.result.current.retry());
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  expect(read.mock.calls[1][1].previous).toEqual([{ of: 'v1' }]);
  // A later read that failed in a way that may pass on its own, then the engine back: read again.
  read.mockImplementationOnce(async () => { throw Object.assign(new Error('it went away'), { code: 'view-core-stopped' }); })
    .mockImplementationOnce(async () => { throw Object.assign(new Error('it went away'), { code: 'view-core-stopped' }); });
  state.version = 'v2';
  act(() => say({ type: 'version', version: 'v2' }));
  await vi.waitFor(() => expect(hook.result.current.failure).toMatchObject({ version: 'v2', retryable: true }), { timeout: 4000 });
  act(() => say({ type: 'connection', connected: true }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v2'));
  hook.unmount();
});

it('keeps the value on screen when a later version cannot be read, says which, waits past it, and reads the next', async () => {
  const { state, documents, say } = backend();
  const refused = unreadable();
  const read = reader(undefined, refused);
  const release = vi.fn();
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read, release }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  state.version = 'v2';
  act(() => say({ type: 'version', version: 'v2' }));
  await vi.waitFor(() => expect(hook.result.current.failure).toEqual({ error: refused, version: 'v2', retryable: false, stopped: false }));
  expect(hook.result.current).toMatchObject({ value: { of: 'v1' }, version: 'v1', busy: false });
  expect(release).not.toHaveBeenCalled();
  // The version that failed is not read again; the one after it is, and the failure goes with it.
  act(() => say({ type: 'version', version: 'v2' }));
  await act(async () => {});
  expect(read).toHaveBeenCalledTimes(2);
  state.version = 'v3';
  act(() => say({ type: 'version', version: 'v3' }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v3'));
  expect(hook.result.current.failure).toBeNull();
  hook.unmount();
});

it('reads a version once more when its failure was no word on its bytes, and opens it again when its file moved meanwhile', async () => {
  const { state, documents, say } = backend();
  const stopped = Object.assign(new Error('the reader stopped'), { code: 'view-core-stopped' });
  const moved = Object.assign(new Error('a.xbf changed while it was read.'), { code: 'cad-document-moved' });
  const read = reader(undefined, stopped, undefined, () => { state.version = 'v4'; return moved; });
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  state.version = 'v2';
  act(() => say({ type: 'version', version: 'v2' }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v2'), { timeout: 4000 });
  expect([read.mock.calls.length, hook.result.current.failure]).toEqual([3, null]);
  // The file written again while v3 was read: the document opened again, and read at the version it has then.
  state.version = 'v3';
  act(() => say({ type: 'version', version: 'v3' }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v4'));
  expect(documents.open.mock.calls.length).toBe(4);
  hook.unmount();
});

it('says a document gone, and asks its host once to reload; one that comes back is read again', async () => {
  const { state, documents, say } = backend();
  const onGone = vi.fn();
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read: reader(), onGone }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  act(() => say({ type: 'gone' }));
  expect(hook.result.current).toMatchObject({ gone: true, value: { of: 'v1' } });
  expect(onGone).toHaveBeenCalledTimes(1);
  state.version = 'v2';
  act(() => say({ type: 'version', version: 'v2' }));
  await vi.waitFor(() => expect(hook.result.current).toMatchObject({ gone: false, version: 'v2' }));
  hook.unmount();
  // Opened when it is not there: gone, and no failure said.
  const missing = backend();
  missing.state.missing = true;
  const told = vi.fn();
  const none = renderHook(() => useDocument<Value>({ documents: missing.documents, file: '/m/a.xbf', read: reader(), onGone: told }));
  await vi.waitFor(() => expect(none.result.current.gone).toBe(true));
  expect(none.result.current).toMatchObject({ failure: null, busy: false, value: null });
  expect(told).toHaveBeenCalledTimes(1);
  none.unmount();
});

it('says nothing of a build: one that fails writes no new version, and the value on screen stays as it was', async () => {
  const { documents, say } = backend();
  const read = reader();
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  const shown = hook.result.current.value;
  // What a backend might say of a build is none of the page's: only the file it writes is.
  act(() => say({ type: 'build', build: { state: 'failed', progress: null, failure: { error: 'ValueError: too thick' } } }));
  expect(hook.result.current).toMatchObject({ value: shown, version: 'v1', busy: false, updating: false, failure: null, progress: null });
  expect('build' in hook.result.current).toBe(false);
  expect(read).toHaveBeenCalledTimes(1);
  hook.unmount();
});

it('draws a preview in the document\'s place, read beside what is held, and the document again once it is let go', async () => {
  const { documents } = backend();
  const read = reader();
  const release = vi.fn();
  const preview = (id: string) => ({ id, kind: 'xbf', name: 'a.xbf', version: id, files: [{ name: 'a.xbf', size: 1, version: id }], read: vi.fn() });
  const hook = renderHook(({ shown }: { shown: ReturnType<typeof preview> | null }) => useDocument<Value>({ documents, file: '/m/a.xbf', read, release, preview: shown as never }),
    { initialProps: { shown: null as ReturnType<typeof preview> | null } });
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  const own = hook.result.current.value;
  hook.rerender({ shown: preview('p1') });
  await vi.waitFor(() => expect(hook.result.current.previewing).toBe('p1'));
  expect(hook.result.current).toMatchObject({ value: own, version: 'v1', drawn: { of: 'p1', preview: true }, drawnVersion: 'p1' });
  expect(read.mock.calls[1][1]).toMatchObject({ preview: true, previous: [own] });
  hook.rerender({ shown: preview('p2') });
  await vi.waitFor(() => expect(hook.result.current.previewing).toBe('p2'));
  expect(read.mock.calls[2][1].previous).toEqual([own, { of: 'p1', preview: true }]);
  expect(release).toHaveBeenCalledWith({ of: 'p1', preview: true });
  // Let go (Reset, a build that holds the values): the document's own value again, the preview released.
  hook.rerender({ shown: null });
  await vi.waitFor(() => expect(hook.result.current.previewing).toBeNull());
  expect(hook.result.current).toMatchObject({ drawn: own, drawnVersion: 'v1' });
  expect(release).toHaveBeenCalledWith({ of: 'p2', preview: true });
  expect(release).not.toHaveBeenCalledWith(own);
  // One that cannot be read leaves what is drawn as it is.
  const gone = Object.assign(new Error('no such preview'), { status: 404 });
  read.mockImplementationOnce(async () => { throw gone; });
  hook.rerender({ shown: preview('p3') });
  await vi.waitFor(() => expect(hook.result.current.previewFailure).toBe(gone));
  expect(hook.result.current).toMatchObject({ previewing: null, drawn: own, failure: null });
  hook.unmount();
});

it('offers Stop on a first read that runs long, and Stop ends it, said as stopped', async () => {
  vi.useFakeTimers();
  const { documents } = backend();
  let seen: AbortSignal | null = null;
  const read = reader((_document: any, context: any) => new Promise((_resolve, reject) => {
    seen = context.signal;
    context.nearMemory(true);
    context.signal.addEventListener('abort', () => reject(context.signal.reason), { once: true });
  }));
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read }));
  await act(async () => { await vi.advanceTimersByTimeAsync(11_000); });
  expect(hook.result.current.progress).toMatchObject({ detail: '11 s', nearMemory: true, stop: expect.any(Function) });
  act(() => (hook.result.current.progress as { stop(): void }).stop());
  expect(seen!.aborted).toBe(true);
  expect(hook.result.current).toMatchObject({ busy: false, progress: null, failure: { stopped: true, retryable: true, error: { code: 'view-core-cancelled' } } });
  expect(hook.result.current.failure!.error.message).toBe('You stopped reading a.xbf.');
  hook.unmount();
});

it('reads a document that never changes once, and waits on nothing', async () => {
  const { documents, watchers } = backend({ watched: false });
  const read = reader();
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/a.xbf', read }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  expect([read.mock.calls.length, documents.open.mock.calls.length, watchers.size]).toEqual([1, 1, 0]);
  hook.unmount();
});

it('hears from the value on screen that it broke after it was drawn, until a Retry reads it afresh', async () => {
  const { documents } = backend();
  let fail = (_error: unknown) => {};
  const undo = vi.fn();
  const adopt = vi.fn((_value: Value, _document: unknown, actions: { fail(error: unknown): void }) => { fail = actions.fail; return undo; });
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read: reader(), adopt }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  expect(adopt).toHaveBeenCalledWith({ of: 'v1' }, expect.objectContaining({ id: 'a', version: 'v1' }), expect.anything());
  const lost = new Error('the reader of a.xbf stopped twice');
  act(() => fail(lost));
  expect(hook.result.current.faulted).toBe(lost);
  act(() => hook.result.current.retry());
  await vi.waitFor(() => expect(adopt).toHaveBeenCalledTimes(2));
  expect([hook.result.current.faulted, undo.mock.calls.length]).toEqual([null, 1]);
  hook.unmount();
});

it('says a backend that would not watch the document as its failure, the value on screen kept, and a Retry asks again', async () => {
  const { documents, say, watchers } = backend();
  const read = reader();
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  act(() => say({ type: 'refused', error: 'no document a is here' }));
  expect(hook.result.current).toMatchObject({ value: { of: 'v1' }, failure: { version: '', retryable: true, error: { code: 'cad-watch-refused', message: 'no document a is here' } } });
  act(() => hook.result.current.retry());
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  await vi.waitFor(() => expect(hook.result.current.failure).toBeNull());
  expect(watchers.size).toBe(1);
  hook.unmount();
});

it('keeps following a document whose first read failed, whose file kept moving, or that was gone, and reads its next version', async () => {
  // A first read the reader refused: the next version is read all the same.
  const refused = backend();
  const read = reader(unreadable());
  const hook = renderHook(() => useDocument<Value>({ documents: refused.documents, file: '/m/a.xbf', read }));
  await vi.waitFor(() => expect(hook.result.current.failure).toMatchObject({ version: 'v1', retryable: false }));
  refused.state.version = 'v2';
  act(() => refused.say({ type: 'version', version: 'v2' }));
  await vi.waitFor(() => expect(hook.result.current).toMatchObject({ version: 'v2', failure: null }));
  hook.unmount();
  // A build rewriting the file through a long first read: past the moves it opens again at once, it says so, and the
  // version after is read.
  const moving = backend();
  const moved = () => Object.assign(new Error('moved'), { code: 'cad-document-moved' });
  const reads = reader(moved(), moved(), moved(), moved());
  const busy = renderHook(() => useDocument<Value>({ documents: moving.documents, file: '/m/a.xbf', read: reads }));
  await vi.waitFor(() => expect(busy.result.current.failure?.error?.code).toBe('cad-document-moved'));
  moving.state.version = 'v9';
  act(() => moving.say({ type: 'version', version: 'v9' }));
  await vi.waitFor(() => expect(busy.result.current).toMatchObject({ version: 'v9', failure: null }));
  expect(reads).toHaveBeenCalledTimes(5);
  busy.unmount();
  // Gone, then back at the very version it had: read again.
  const back = backend();
  const again = reader();
  const gone = renderHook(() => useDocument<Value>({ documents: back.documents, file: '/m/a.xbf', read: again }));
  await vi.waitFor(() => expect(gone.result.current.version).toBe('v1'));
  act(() => back.say({ type: 'gone' }));
  act(() => back.say({ type: 'version', version: 'v1' }));
  await vi.waitFor(() => expect(again).toHaveBeenCalledTimes(2));
  await vi.waitFor(() => expect(gone.result.current.gone).toBe(false));
  gone.unmount();
});

it('keeps a refusal heard while a read was under way: a read that lands does not clear it, a new attempt does', async () => {
  const { documents, say } = backend();
  let land = (_value: Value) => {};
  const read = reader(() => new Promise(resolve => { land = resolve as never; }));
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read }));
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(1));
  act(() => say({ type: 'refused', error: 'would not watch' }));
  await act(async () => { land({ of: 'v1' }); });
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  expect(hook.result.current.failure?.error?.code).toBe('cad-watch-refused');
  act(() => hook.result.current.retry());
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  await vi.waitFor(() => expect(hook.result.current.failure).toBeNull());
  hook.unmount();
});

it('reads only the newest version heard: a version heard while another is read ends that read, and one heard while it opens is opened next', async () => {
  const { state, documents, say } = backend();
  const lands: ((value: Value) => void)[] = [];
  const signals: AbortSignal[] = [];
  const read = vi.fn((document: any, context: any) => { signals.push(context.signal); return new Promise<Value>(resolve => lands.push(resolve)); });
  const shown: string[] = [];
  const hook = renderHook(() => { const load = useDocument<Value>({ documents, file: '/m/a.xbf', read }); if (load.value) shown.push(load.value.of); return load; });
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(1));
  await act(async () => { lands[0]({ of: 'v1' }); });
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  state.version = 'v2';
  act(() => say({ type: 'version', version: 'v2' }));
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  state.version = 'v4';
  act(() => say({ type: 'version', version: 'v3' }));
  act(() => say({ type: 'version', version: 'v4' }));
  expect(signals[1].aborted).toBe(true);
  // The ended read that answers all the same is never drawn.
  await act(async () => { lands[1]({ of: 'v2' }); });
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(3));
  await act(async () => { lands[2]({ of: 'v4' }); });
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v4'));
  expect([...new Set(shown)]).toEqual(['v1', 'v4']);
  hook.unmount();
  // A version heard while the document is opened for another stays heard, and is opened and read next.
  const slow = backend();
  const reads = reader();
  const later = renderHook(() => useDocument<Value>({ documents: slow.documents, file: '/m/a.xbf', read: reads }));
  await vi.waitFor(() => expect(later.result.current.version).toBe('v1'));
  let openNow = () => {};
  slow.state.version = 'v2';
  const gate = new Promise<void>(resolve => { openNow = resolve; });
  slow.documents.open.mockImplementationOnce(async () => { const at = slow.state.version; await gate; return slow.documentAt(at); });
  act(() => slow.say({ type: 'version', version: 'v2' }));
  await vi.waitFor(() => expect(slow.documents.open).toHaveBeenCalledTimes(2));
  slow.state.version = 'v3';
  act(() => slow.say({ type: 'version', version: 'v3' }));
  await act(async () => { openNow(); });
  await vi.waitFor(() => expect(later.result.current.version).toBe('v3'));
  later.unmount();
});

it('releases a value only once React has drawn what replaced it, and every value exactly once in Strict Mode', async () => {
  const { state, documents, say } = backend();
  const read = reader();
  const drawn = { value: null as Value | null };
  const early: string[] = [];
  const released: Value[] = [];
  const undone: Value[] = [];
  let leaving = false;
  const release = (value: Value) => { if (drawn.value === value && !leaving) early.push(value.of); released.push(value); };
  const adopt = (value: Value) => () => { undone.push(value); };
  const hook = renderHook(() => { const load = useDocument<Value>({ documents, file: '/m/a.xbf', read, release, adopt }); drawn.value = load.drawn; return load; },
    { wrapper: ({ children }) => createElement(StrictMode, null, children) });
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  for (const version of ['v2', 'v3']) {
    state.version = version;
    act(() => say({ type: 'version', version }));
    await vi.waitFor(() => expect(hook.result.current.version).toBe(version));
  }
  leaving = true;
  hook.unmount();
  await vi.waitFor(() => expect(released).toHaveLength(3));
  expect(early).toEqual([]);
  expect(released.map(value => value.of)).toEqual(['v1', 'v2', 'v3']);
  expect(undone.map(value => value.of)).toEqual(['v1', 'v2', 'v3']);
});

it('draws a value the family holds on the first render, reading only where its document moved; hands each read the documents before; reads again when a value says its file moved', async () => {
  const { state, documents, say } = backend();
  const held = { of: 'v1' };
  const read = reader();
  let moved = () => {};
  const adopt = vi.fn((_value: Value, _document: unknown, actions: { moved(): void }) => { moved = actions.moved; });
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read, adopt, initial: () => ({ document: documentAt('v1'), value: held }) }));
  expect(hook.result.current).toMatchObject({ value: held, version: 'v1', progress: null });
  await vi.waitFor(() => expect(documents.open).toHaveBeenCalledTimes(1));
  await vi.waitFor(() => expect(hook.result.current.busy).toBe(false));
  expect(read).not.toHaveBeenCalled();
  expect(adopt).toHaveBeenCalledWith(held, expect.objectContaining({ version: 'v1' }), expect.anything());
  state.version = 'v2';
  act(() => say({ type: 'version', version: 'v2' }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v2'));
  expect(read.mock.calls[0][1]).toMatchObject({ previous: [held], previousDocuments: [expect.objectContaining({ version: 'v1' })] });
  // A sheet read later found its file moved: opened and read again.
  act(() => moved());
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  expect(documents.open).toHaveBeenCalledTimes(3);
  hook.unmount();
});

it('hands each read callbacks that reach no value read: one kept past its read keeps no version', async () => {
  // A reader may keep what it is handed past the read (a document kept its progress callback): what the hook hands
  // it reaches no value, so the versions let go are gone. Counted after a full collection, not waited on.
  class Read { constructor(readonly of: string) {} }
  const { state, documents, say } = backend();
  const handed: unknown[] = [];
  const read = async (document: any, context: any) => { handed.push(context.onProgress, context.nearMemory); return new Read(document.version); };
  const hook = renderHook(() => useDocument<Read>({ documents, file: '/m/a.xbf', read, release: () => {} }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  for (const version of ['v2', 'v3', 'v4']) {
    state.version = version;
    act(() => say({ type: 'version', version }));
    await vi.waitFor(() => expect(hook.result.current.version).toBe(version));
  }
  expect(handed).toHaveLength(8);
  // One more render, so that React's own copy of the state before holds the version on screen too.
  hook.rerender();
  expect(queryObjects(Read)).toBe(1);
  hook.unmount();
});

it("puts nothing on its view's signal that stays there for each version it waits for, or each read it retries", async () => {
  // A page stays open while a model is changed again and again: what the hook waits on each time goes with the wait.
  // Counted on the signal its document is opened with, the view's own, which lasts as long as the view, from when
  // the first version is on screen.
  const { state, documents, say } = backend();
  const failed = Object.assign(new Error('the read broke'), { code: 'read-broke' });
  // Each version is read once; v3 and v5 break the first time, and are read again after a pause.
  const read = reader(undefined, undefined, failed, undefined, undefined, failed, undefined);
  const hook = renderHook(() => useDocument<Value>({ documents, file: '/m/a.xbf', read, release: () => {} }));
  await vi.waitFor(() => expect(hook.result.current.version).toBe('v1'));
  const signal = (documents.open.mock.calls[0] as unknown as [string, { signal: AbortSignal }])[1].signal;
  const added = vi.spyOn(signal, 'addEventListener');
  const removed = vi.spyOn(signal, 'removeEventListener');
  const on = (spy: typeof added) => spy.mock.calls.filter(([type]) => type === 'abort').length;
  for (const version of ['v2', 'v3', 'v4', 'v5', 'v6']) {
    state.version = version;
    act(() => say({ type: 'version', version }));
    await vi.waitFor(() => expect(hook.result.current.version).toBe(version), { timeout: 5000 });
  }
  await act(async () => {});
  // Each read's own listener came and went; nothing else stays.
  expect([read.mock.calls.length, on(added) >= 7]).toEqual([8, true]);
  expect(on(added) - on(removed)).toBe(0);
  hook.unmount();
});
