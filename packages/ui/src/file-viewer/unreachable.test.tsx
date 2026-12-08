// A page whose backend does not answer: the navbar's "Not live" mark, and the one plain line beside the control a
// person used for something only the backend does -- said once, replaced rather than stacked, put away by the next
// press, and never for a failure that is the backend's own answer. A setting changed meanwhile stays on screen and is
// not sent again.
import { act, cleanup, fireEvent, render, renderHook, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { createWorkspace, ViewerRequestError } from '@cad/core/client';
import { sayUnreachable, UnreachableLine, UNREACHABLE_SHOWN_MS } from '../../dist/file-viewer/unreachable.js';
import { NotLiveMark } from '../../dist/file-viewer/navigation/NotLiveMark.js';
import { I18nProvider } from '../../dist/i18n/index.js';
import { useViewerShell } from '../../dist/shell/index.js';
import { createTabStore, memoryTabRecord } from '../../dist/tab-store/index.js';

afterEach(() => { cleanup(); vi.useRealTimers(); });

const away = () => new ViewerRequestError({ operation: 'reveal', url: '/api/local/reveal', method: 'POST', kind: 'network', detail: 'Failed to fetch' });
const NEEDED = 'This needs CAD, which this page can’t reach right now.';
const lines = () => [...document.querySelectorAll<HTMLElement>('[data-unreachable-line]')];

function Page() {
  return <I18nProvider locale="en"><button type="button">Reveal</button><button type="button">Other</button><UnreachableLine /></I18nProvider>;
}

it('says one plain line beside the control used, only where nothing answered, replaces it rather than stacking, and a press puts it away', async () => {
  render(<Page />);
  const reveal = screen.getByRole('button', { name: 'Reveal' });
  reveal.getBoundingClientRect = () => ({ left: 300, right: 340, top: 10, bottom: 38, width: 40, height: 28, x: 300, y: 10, toJSON() {} });
  fireEvent.pointerDown(reveal);
  reveal.focus();
  // The backend's own answer (a refusal, an error of the action) is its caller's, and draws nothing here.
  expect(sayUnreachable(new Error('Could not reveal this file in the file manager.'))).toBe(false);
  expect(sayUnreachable(new ViewerRequestError({ operation: 'link', url: '/api/local/link', method: 'GET', kind: 'http', status: 403, detail: 'engine token required' }))).toBe(false);
  expect(lines()).toEqual([]);
  await act(async () => { expect(sayUnreachable(away())).toBe(true); });
  expect(lines().map(line => [line.textContent, line.getAttribute('role')])).toEqual([[NEEDED, 'status']]);
  // Under its control, 6px off it, as a hint stands.
  expect(lines()[0].style.top).toBe('44px');
  await act(async () => { sayUnreachable(away()); });
  expect(lines()).toHaveLength(1);
  fireEvent.pointerDown(screen.getByRole('button', { name: 'Other' }));
  expect(lines()).toEqual([]);
});

it('goes by itself after a while when nothing is pressed', async () => {
  vi.useFakeTimers();
  render(<Page />);
  await act(async () => { sayUnreachable(away()); });
  expect(lines()).toHaveLength(1);
  await act(async () => { vi.advanceTimersByTime(UNREACHABLE_SHOWN_MS); });
  expect(lines()).toEqual([]);
});

it('marks the page not live in the navbar\'s words, a status with a hint, and nothing to press', () => {
  render(<I18nProvider locale="en"><NotLiveMark /></I18nProvider>);
  const mark = screen.getByRole('status');
  expect([mark.textContent, mark.tagName, mark.querySelector('svg, button')]).toEqual(['Not live', 'SPAN', null]);
});

it('a setting changed while nothing answers stays as shown, is said beside its control, and is not sent again', async () => {
  const SERVER = { instance: 'i1', identityToken: 't1', release: '0.12.0', update: null, notices: [], platform: 'linux',
    capabilities: { pick: false, pickAny: false, reveal: false, link: false, activity: false, account: false, projects: true, openIn: true } };
  const asked: string[] = [];
  let answering = true;
  const fetch = (async (url: RequestInfo | URL, init: RequestInit = {}) => {
    asked.push(`${init.method ?? 'GET'} ${new URL(String(url)).pathname}`);
    if (!answering) throw new TypeError('Failed to fetch');
    return Response.json({ language: { locale: null }, telemetry: { share: false, reason: 'choice', policy: 'p' }, whats_new: { seen: [], release: '0.12' }, notices: { dismissed: [] } });
  }) as typeof globalThis.fetch;
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, events: { subscribe: () => () => {} }, server: SERVER });
  render(<Page />);
  const { result } = renderHook(() => useViewerShell({ workspace, tabStore: createTabStore(memoryTabRecord()), system: 'light', preferred: ['en'],
    clipboard: { writeText: async () => {} }, update: { onRestarted() {} } }));
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });
  answering = false;
  await act(async () => { result.current.viewer.display!.background.onChange('dark'); await new Promise(resolve => setTimeout(resolve, 0)); });
  expect(result.current.viewer.display!.background.value).toBe('dark');
  expect(lines().map(line => line.textContent)).toEqual([NEEDED]);
  expect(asked).toEqual(['GET /api/settings', 'PUT /api/settings']);
});
