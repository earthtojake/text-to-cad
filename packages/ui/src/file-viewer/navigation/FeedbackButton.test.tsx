import React from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { FeedbackButton } from './FeedbackButton.jsx';
import { forgetFeedbackDraft } from '../../feedback/FeedbackDialog.js';
import { ViewerHostContext } from '../../host/context.js';
import { testHost } from '../../host/testing/host.js';
import { ControlUsageProvider } from '../../usage/controls.js';
import { takePageShot } from '../../feedback/pageShot.js';

// The page's picture (`takePageShot`): read at once, drawn never, unless a test holds it.
vi.mock('../../feedback/pageShot.js', () => ({ takePageShot: vi.fn() }));
beforeEach(() => vi.mocked(takePageShot).mockImplementation(() => ({ taken: Promise.resolve(), picture: new Promise<Blob>(() => {}) })));

beforeEach(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); forgetFeedbackDraft(); vi.unstubAllGlobals(); });

const sends = testHost({ feedback: { send: async () => ({ id: '3f2a9c1e-0000-4000-8000-000000000000' }) } });
/** The button in a viewer, with an alert card on the page (`severity`) or none. */
function show({ host = sends as object, severity = null as string | null, report = (_: unknown) => {} } = {}) {
  return render(<ControlUsageProvider report={report}><ViewerHostContext.Provider value={host as never}>
    <div className="text-to-cad-file-viewer">
      {severity ? <div role="alert" data-viewer-alert-card="" data-alert-severity={severity}>A card</div> : null}
      <FeedbackButton />
    </div>
  </ViewerHostContext.Provider></ControlUsageProvider>);
}
const pressed = (name: string) => screen.getByRole('button', { name }).getAttribute('aria-pressed');

it('is the navbar\'s Feedback where the host sends reports: its glyph and word, and the dialog on the person\'s own choice', async () => {
  const reports: { control: string; count: number }[][] = [];
  show({ report: counts => reports.push(counts as { control: string; count: number }[]) });
  const button = screen.getByRole('button', { name: 'Feedback' });
  expect([button.textContent, button.querySelectorAll('svg').length, button.getAttribute('aria-haspopup'), button.getAttribute('aria-expanded')])
    .toEqual(['Feedback', 1, 'dialog', 'false']);
  await act(async () => { fireEvent.click(button); });
  expect(screen.getByRole('dialog', { name: 'Send feedback' })).toBeTruthy();
  expect([button.getAttribute('aria-expanded'), pressed('Other')]).toEqual(['true', 'true']);
  cleanup();
  expect(reports.flat()).toEqual([expect.objectContaining({ control: 'feedback', count: 1 })]);
});

it('opens on Bug while an error\'s card is on the page, not a warning\'s', async () => {
  show({ severity: 'warning' });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Feedback' })); });
  expect(pressed('Other')).toBe('true');
  cleanup();
  show({ severity: 'error' });
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Feedback' })); });
  expect(pressed('Bug')).toBe('true');
  // No card goes with it: the message is still asked for.
  expect(screen.getByLabelText('What happened, and what did you expect?')).toBeTruthy();
  fireEvent.keyDown(document.activeElement!, { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
});

it('is not there where the host sends no reports', () => {
  show({ host: testHost() });
  expect(screen.queryByRole('button', { name: 'Feedback' })).toBeNull();
});

it('takes the page\'s picture first, then opens the dialog over it, the picture still being drawn', async () => {
  let read!: () => void;
  vi.mocked(takePageShot).mockImplementation(() => ({ taken: new Promise<void>(resolve => { read = resolve; }), picture: new Promise<Blob>(() => {}) }));
  show();
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Feedback' })); });
  expect([vi.mocked(takePageShot).mock.calls.length, screen.queryByRole('dialog')]).toEqual([1, null]);
  await act(async () => { read(); });
  const dialog = screen.getByRole('dialog', { name: 'Send feedback' });
  expect(dialog.querySelector('[data-feedback-page]')!.getAttribute('data-feedback-page')).toBe('taking');
});
