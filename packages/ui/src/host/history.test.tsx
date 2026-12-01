import { act, renderHook } from '@testing-library/react';
import { expect, it } from 'vitest';
import { createMemoryHistory, useViewerHistory } from '../../dist/host/history.js';

const RECENTS = { view: 'recents' as const };

it("a page with no address keeps its view's history in memory: a step each, Back and Forward, at most its limit, the oldest going first", () => {
  const history = createMemoryHistory({ document: '', place: RECENTS }, { limit: 3 });
  const { result } = renderHook(() => useViewerHistory(history));
  expect([result.current.step, result.current.history?.canGoBack, result.current.hrefOf]).toEqual([{ document: '', place: RECENTS }, false, null]);
  act(() => result.current.go({ document: 'a', place: RECENTS }));
  // Where it is already: nothing added, as a press on what is on screen adds nothing.
  act(() => result.current.go({ document: 'a', place: RECENTS }));
  act(() => result.current.go({ document: '', place: { view: 'project', project: 'p1', path: 'v3' } }));
  expect([result.current.step.place, result.current.history?.canGoBack, result.current.history?.canGoForward]).toEqual([{ view: 'project', project: 'p1', path: 'v3' }, true, false]);
  act(() => result.current.history!.back());
  expect([result.current.step.document, result.current.history?.canGoForward]).toEqual(['a', true]);
  // A move after a Back drops what was ahead; the oldest goes past the limit.
  act(() => result.current.go({ document: 'b', place: RECENTS }));
  act(() => result.current.go({ document: 'c', place: RECENTS }));
  expect(result.current.history?.canGoForward).toBe(false);
  act(() => result.current.history!.back());
  act(() => result.current.history!.back());
  expect([result.current.step.document, result.current.history?.canGoBack]).toEqual(['a', false]);
  // This step's place in its place: no new step.
  act(() => result.current.go({ document: 'z', place: RECENTS }, 'replace'));
  expect([result.current.step.document, result.current.history?.canGoBack]).toEqual(['z', false]);
});
