import React, { useState } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { FeedbackDialog, feedbackReference, forgetFeedbackDraft } from './FeedbackDialog.js';
import type { FeedbackRequest } from './FeedbackDialog.js';
import { ViewCaptureContext, remadeScreenshot } from './screenshots.js';
import { takePageShot } from './pageShot.js';
import { ViewerHostContext } from '../host/context.js';
import { testHost } from '../host/testing/host.js';

// Each image is made afresh in the page (`remadeScreenshot`): here, as it came, a GIF refused as a browser's would be.
vi.mock('./screenshots.js', async importOriginal => {
  const actual = await importOriginal<typeof import('./screenshots.js')>();
  return { ...actual, remadeScreenshot: vi.fn(async (image: Blob) => {
    if (!(actual.SCREENSHOT_TYPES as readonly string[]).includes(image.type)) throw new actual.ScreenshotRefused('type');
    return { type: image.type === 'image/png' ? 'image/png' : 'image/jpeg', blob: image };
  }) };
});

// The page's picture (`takePageShot`): here, one that is ready at once, a PNG of two bytes, unless a test says otherwise.
vi.mock('./pageShot.js', () => ({ takePageShot: vi.fn(() => pageShot()) }));
function pageShot(bytes = [0x89, 0x50], fails = false) {
  return { taken: Promise.resolve(), picture: fails ? Promise.reject(new Error('no picture')) : Promise.resolve(new Blob([new Uint8Array(bytes)], { type: 'image/png' })) };
}

const ID = '3f2a9c1e-7b4d-4c2a-9e1f-0a1b2c3d4e5f';
const BUG: FeedbackRequest = { kind: 'bug', alert: { title: 'Couldn’t load the model', message: 'No model', reason: 'EOFError', details: 'File: gear.step', file: 'gear.step' } };
const png = (name = 'shot.png', bytes = [0x89, 0x50, 0x4e, 0x47]) => new File([new Uint8Array(bytes)], name, { type: 'image/png' });

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  let made = 0;
  URL.createObjectURL = vi.fn(() => `blob:shot-${++made}`);
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => { cleanup(); forgetFeedbackDraft(); vi.unstubAllGlobals(); vi.mocked(remadeScreenshot).mockClear(); vi.mocked(takePageShot).mockClear(); });

/** The dialog as an entry point mounts it: open, its Cancel or Escape closing it, Reopen opening it again. */
function Opener({ request, capture = null }: { request?: FeedbackRequest; capture?: (() => Promise<Blob>) | null }) {
  const [open, setOpen] = useState(true);
  return <ViewCaptureContext.Provider value={capture}>
    <button type="button" onClick={() => setOpen(true)}>Reopen</button>
    <FeedbackDialog open={open} onOpenChange={setOpen} request={request} />
  </ViewCaptureContext.Provider>;
}
function show({ send = vi.fn(async (_report: unknown) => ({ id: ID })), context, request, capture, writeText = vi.fn(async () => {}) }: {
  send?: (report: unknown) => Promise<{ id: string }>; context?: () => Promise<object>; request?: FeedbackRequest;
  capture?: (() => Promise<Blob>) | null; writeText?: (text: string) => Promise<void>;
} = {}) {
  const host = testHost({ environment: { colorScheme: 'light', locale: 'en', platform: 'darwin' },
    clipboard: { writeText, writeImage: async () => {} }, feedback: { send, ...(context ? { context } : {}) } as never });
  render(<ViewerHostContext.Provider value={host}><Opener request={request} capture={capture} /></ViewerHostContext.Provider>);
  return { send, writeText };
}
const dialog = () => screen.getByRole('dialog');
const message = () => dialog().querySelector<HTMLTextAreaElement>('[data-feedback-message]')!;
const sendButton = () => within(dialog()).getByRole('button', { name: 'Send' });
const write = (text: string) => fireEvent.change(message(), { target: { value: text } });
const sent = (name: string) => dialog().querySelector(`[data-feedback-sent="${name}"]`)?.textContent ?? null;
const thumbnails = () => [...dialog().querySelectorAll('[data-feedback-thumbnail] img')].map(image => image.getAttribute('alt'));
const note = () => dialog().querySelector('[data-feedback-shot-note]')!.textContent;
async function pick(...files: File[]) {
  await act(async () => { fireEvent.change(dialog().querySelector('[data-feedback-picker]')!, { target: { files } }); });
}
async function press(name: string) {
  await act(async () => { fireEvent.click(within(dialog()).getByRole('button', { name })); });
}

it('opens on the message, Other unless it is asked for, Send only once something is written; each type asks in its own words', async () => {
  show();
  expect(screen.getByRole('dialog', { name: 'Send feedback' }).getAttribute('aria-describedby')).toBeTruthy();
  expect(within(dialog()).getByRole('button', { name: 'Other' }).getAttribute('aria-pressed')).toBe('true');
  await waitFor(() => expect(document.activeElement).toBe(message()));
  expect(screen.getByLabelText('What’s on your mind?')).toBe(message());
  expect([message().required, message().maxLength]).toEqual([true, 5000]);
  expect(sendButton().hasAttribute('disabled')).toBe(true);
  write('   ');
  expect(sendButton().hasAttribute('disabled')).toBe(true);  // only spaces is nothing written
  write('Mirror a sketch');
  expect(sendButton().hasAttribute('disabled')).toBe(false);
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Idea' }));
  expect(screen.getByLabelText('What would you like text-to-cad to do?')).toBe(message());
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Bug' }));
  expect(screen.getByLabelText('What happened, and what did you expect?')).toBe(message());
  expect(message().value).toBe('Mirror a sketch');  // what was written stays as the type changes
  // The email is optional, said so, and only for a reply.
  expect(screen.getByLabelText('Email (optional)').getAttribute('type')).toBe('email');
  expect(dialog().textContent).toContain('Only if you’d like a reply');
  // Near the limit, how much is left is counted.
  expect(dialog().querySelector('[data-feedback-count]')).toBeNull();
  write('x'.repeat(4600));
  expect(dialog().querySelector('[data-feedback-count]')!.textContent).toBe('4600/5000');
});

it('sends the report with what the person wrote and, under Include diagnostics, the language; thanks them with its reference, which Copy copies', async () => {
  const { send, writeText } = show({ context: async () => ({ version: '0.9.1', platform: 'macos', app: 'claude-code' }) });
  // What's sent, before it goes: the sender's version, platform and agent app, and the page's language.
  await waitFor(() => expect(sent('version')).toBe('0.9.1'));
  expect(['platform', 'app', 'language'].map(sent)).toEqual(['macos', 'claude-code', 'en']);
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Idea' }));
  write('  Mirror a sketch  ');
  fireEvent.change(screen.getByLabelText('Email (optional)'), { target: { value: ' ada@example.com ' } });
  await press('Send');
  expect(send).toHaveBeenCalledWith({ kind: 'idea', message: 'Mirror a sketch', email: 'ada@example.com', include_context: true, language: 'en' });
  expect([screen.getByRole('dialog', { name: 'Feedback sent' }).textContent]).toEqual([expect.stringContaining('Thanks! Your reference is 3F2A9C1E.')]);
  await waitFor(() => expect(document.activeElement?.textContent).toBe('Close'));
  await press('Copy reference');
  expect(writeText).toHaveBeenCalledWith('3F2A9C1E');
  await press('Close');
  // Sent, the draft is gone: opened again, it is empty.
  fireEvent.click(screen.getByRole('button', { name: 'Reopen' }));
  expect([message().value, (screen.getByLabelText('Email (optional)') as HTMLInputElement).value]).toEqual(['', '']);
  expect(feedbackReference('3f2a9c1e-7b4d')).toBe('3F2A9C1E');
});

it('opened from an error, is on Bug with the card attached and shown; diagnostics left out, none of it goes', async () => {
  const { send } = show({ request: BUG, context: async () => ({ version: '0.9.1', platform: 'macos' }) });
  expect(within(dialog()).getByRole('button', { name: 'Bug' }).getAttribute('aria-pressed')).toBe('true');
  await waitFor(() => expect(sent('version')).toBe('0.9.1'));
  expect(['error-title', 'error-message', 'error-reason', 'error-file', 'error-details'].map(sent))
    .toEqual(['Couldn’t load the model', 'No model', 'EOFError', 'gear.step', 'File: gear.step']);
  // The card is a bug's: on Idea it is not sent, nor shown.
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Idea' }));
  expect(sent('error-title')).toBeNull();
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Bug' }));
  // Include diagnostics off: What's sent says only what they write goes.
  const include = within(dialog()).getByRole('checkbox', { name: 'Include diagnostics' });
  expect(include.getAttribute('aria-checked')).toBe('true');
  fireEvent.click(include);
  expect([sent('version'), sent('error-title'), sent('nothing')]).toEqual([null, null, 'No diagnostics: only what you write and add is sent.']);
  write('It would not open.');
  await press('Send');
  expect(send).toHaveBeenCalledWith({ kind: 'bug', message: 'It would not open.', include_context: false });
});

it('a bug that carries its error card needs no message: Send goes with none; without the card the message is required again', async () => {
  const { send } = show({ request: BUG });
  const field = screen.getByLabelText('Anything to add? (optional)') as HTMLTextAreaElement;
  expect([field, field.placeholder, field.required]).toEqual([message(), 'What were you doing when it happened?', false]);
  expect(sendButton().hasAttribute('disabled')).toBe(false);
  // On Idea, or with diagnostics left out, the card does not go: the message is asked for, and required.
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Idea' }));
  expect([screen.getByLabelText('What would you like text-to-cad to do?') === message(), message().placeholder, sendButton().hasAttribute('disabled')])
    .toEqual([true, '', true]);
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Bug' }));
  fireEvent.click(within(dialog()).getByRole('checkbox', { name: 'Include diagnostics' }));
  expect([screen.getByLabelText('What happened, and what did you expect?') === message(), sendButton().hasAttribute('disabled')]).toEqual([true, true]);
  fireEvent.click(within(dialog()).getByRole('checkbox', { name: 'Include diagnostics' }));
  write('   ');
  await press('Send');
  expect(send).toHaveBeenCalledWith({ kind: 'bug', include_context: true, language: 'en', alert: BUG.alert });
});

it('a report not taken is said in the dialog, what was written kept: offline, too many, or the status', async () => {
  const failures = [Object.assign(new Error('unreachable'), { status: 0, error: 'unreachable' }),
    Object.assign(new Error('unreachable'), { status: 502, error: 'unreachable' }),
    Object.assign(new Error('busy'), { status: 429, retryAfter: 60 }),
    Object.assign(new Error('refused'), { status: 503 })];
  const send = vi.fn(async () => { throw failures.shift(); });
  show({ send });
  write('It would not open.');
  const said = [];
  for (let attempt = 0; attempt < 4; attempt += 1) {
    await press('Send');
    said.push(dialog().querySelector('[data-feedback-failure]')!.textContent);
    expect([message().value, sendButton().hasAttribute('disabled')]).toEqual(['It would not open.', false]);
  }
  expect(said).toEqual(['Couldn’t send. Check your connection and try again.', 'Couldn’t send. Check your connection and try again.',
    'Too many reports. Try again in a minute.', 'Couldn’t send (503). Try again.']);
  expect(dialog().querySelector('[data-feedback-failure]')!.getAttribute('role')).toBe('alert');
});

it('keeps the draft, whatever it was opened from, until it is sent; ⌘/Ctrl+Enter sends; an email that is none is said before it goes', async () => {
  const { send } = show();
  fireEvent.click(within(dialog()).getByRole('button', { name: 'Idea' }));
  write('Mirror a sketch');
  fireEvent.click(within(dialog()).getByRole('checkbox', { name: 'Include diagnostics' }));
  await press('Cancel');
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  fireEvent.click(screen.getByRole('button', { name: 'Reopen' }));
  expect([message().value, within(dialog()).getByRole('button', { name: 'Idea' }).getAttribute('aria-pressed'),
    within(dialog()).getByRole('checkbox', { name: 'Include diagnostics' }).getAttribute('aria-checked')]).toEqual(['Mirror a sketch', 'true', 'false']);
  // Escape closes it as Cancel does, the draft kept.
  fireEvent.keyDown(message(), { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  cleanup();
  // Another entry point, an error's, opens it on Bug with the same words.
  show({ request: BUG, send });
  expect([message().value, within(dialog()).getByRole('button', { name: 'Bug' }).getAttribute('aria-pressed')]).toEqual(['Mirror a sketch', 'true']);
  fireEvent.change(screen.getByLabelText('Email (optional)'), { target: { value: 'ada@' } });
  await act(async () => { fireEvent.keyDown(message(), { key: 'Enter', ctrlKey: true }); });
  expect(send).not.toHaveBeenCalled();
  expect(dialog().textContent).toContain('Enter an email address, or leave it empty.');
  expect(screen.getByLabelText('Email (optional)').getAttribute('aria-invalid')).toBe('true');
  fireEvent.change(screen.getByLabelText('Email (optional)'), { target: { value: '' } });
  await act(async () => { fireEvent.keyDown(message(), { key: 'Enter', metaKey: true }); });
  expect(send).toHaveBeenCalledOnce();
});

it('adds screenshots picked, each made afresh, up to three, each with its Remove; they go whatever diagnostics say', async () => {
  const { send } = show();
  expect(note()).toBe('Select a screenshot to mark it up or crop it.');
  const picker = dialog().querySelector<HTMLInputElement>('[data-feedback-picker]')!;
  expect([picker.accept, picker.multiple]).toEqual(['image/png,image/jpeg,image/webp', true]);
  await pick(png('a.png'), new File([new Uint8Array([0xff, 0xd8, 0xff])], 'b.webp', { type: 'image/webp' }));
  expect(remadeScreenshot).toHaveBeenCalledTimes(2);
  expect(thumbnails()).toEqual(['Screenshot 1', 'Screenshot 2']);
  // A fourth past the third is not added, and said so.
  await pick(png('c.png'), png('d.png'));
  expect(thumbnails()).toEqual(['Screenshot 1', 'Screenshot 2', 'Screenshot 3']);
  expect(note()).toBe('You can add up to 3 screenshots.');
  expect(within(dialog()).getByRole('button', { name: 'Add screenshot' }).hasAttribute('disabled')).toBe(true);
  await press('Remove Screenshot 3');
  expect(thumbnails()).toEqual(['Screenshot 1', 'Screenshot 2']);
  expect(URL.revokeObjectURL).toHaveBeenCalled();
  // An image of a type the API does not take.
  await pick(new File([new Uint8Array([0x47, 0x49, 0x46])], 'e.gif', { type: 'image/gif' }));
  expect([thumbnails().length, note()]).toEqual([2, 'Add a PNG, JPEG or WebP image.']);
  // Listed under What's sent, with diagnostics or without.
  fireEvent.click(within(dialog()).getByRole('checkbox', { name: 'Include diagnostics' }));
  expect(sent('screenshots')).toBe('2 screenshots');
  write('The edge is wrong.');
  await press('Send');
  expect(send).toHaveBeenCalledWith({ kind: 'other', message: 'The edge is wrong.', include_context: false,
    screenshots: [{ type: 'image/png', data: 'iVBORw==' }, { type: 'image/jpeg', data: '/9j/' }] });
});

it('adds a pasted image, but leaves a paste of text into a field to the field; a dropped one too', async () => {
  show();
  const paste = (target: Element, types: string[], files: File[]) => act(async () => {
    fireEvent.paste(target, { clipboardData: { types, files, getData: () => 'words' } });
  });
  // Text and an image together (a copy from a document), into the message: the text's.
  await paste(message(), ['text/plain', 'Files'], [png()]);
  expect(thumbnails()).toEqual([]);
  // An image alone, wherever it is pasted.
  await paste(message(), ['Files'], [png()]);
  expect(thumbnails()).toEqual(['Screenshot 1']);
  await paste(dialog(), ['text/plain', 'Files'], [png()]);
  expect(thumbnails()).toEqual(['Screenshot 1', 'Screenshot 2']);
  await act(async () => { fireEvent.drop(dialog(), { dataTransfer: { types: ['Files'], files: [png()] } }); });
  expect(thumbnails()).toEqual(['Screenshot 1', 'Screenshot 2', 'Screenshot 3']);
  // Kept with the draft: closed and opened again, they are there.
  await press('Cancel');
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  fireEvent.click(screen.getByRole('button', { name: 'Reopen' }));
  expect(thumbnails()).toEqual(['Screenshot 1', 'Screenshot 2', 'Screenshot 3']);
});

const pressKind = (name: string) => act(async () => { fireEvent.click(within(dialog()).getByRole('button', { name, exact: true })); });
const take = () => within(dialog()).getByRole('button', { name: 'Take screenshot' });
const aside = () => [dialog(), document.querySelector('[data-slot="dialog-overlay"]')!].map(element => element.classList.contains('opacity-0'));
// The picture as the page reads it (jsdom draws none: what it holds is the browser test's, `ScreenshotEditor.browser.test.mjs`).
function drawable() {
  vi.stubGlobal('createImageBitmap', async () => ({ width: 40, height: 30, close() {} }));
  return vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
}

it('opens at once with no picture of the page: none is taken until Take screenshot is pressed, whatever it was opened from', async () => {
  show({ request: BUG });
  await waitFor(() => expect(document.activeElement).toBe(message()));
  expect([vi.mocked(takePageShot).mock.calls.length, thumbnails(), aside()]).toEqual([0, [], [false, false]]);
  expect(within(dialog()).getByRole('button', { name: 'Add screenshot' })).toBeTruthy();
  expect(take().hasAttribute('disabled')).toBe(false);
});

it('Take screenshot puts the dialog aside while the page is read, then opens the picture in the editor; Cancel keeps it as taken', async () => {
  vi.stubGlobal('requestAnimationFrame', (next: FrameRequestCallback) => { next(0); return 0; });
  const drawn = drawable();
  const capture = vi.fn(async () => new Blob([new Uint8Array([1])], { type: 'image/png' }));
  const { send } = show({ capture });
  write('The edge is wrong.');
  let read!: () => void, done!: (blob: Blob) => void;
  vi.mocked(takePageShot).mockReturnValueOnce({ taken: new Promise<void>(resolve => { read = resolve; }), picture: new Promise<Blob>(resolve => { done = resolve; }) });
  await press('Take screenshot');
  // Out of sight, overlay and all, while the page is read, with the view's own capture to put in its place.
  expect(aside()).toEqual([true, true]);
  expect(vi.mocked(takePageShot).mock.calls[0][0]).toEqual({ view: capture });
  expect([take().getAttribute('aria-busy'), take().hasAttribute('disabled'), sendButton().hasAttribute('disabled')]).toEqual(['true', true, true]);
  await act(async () => { read(); });
  expect(aside()).toEqual([false, false]);
  // Drawn, it is added and opened straight in the editor.
  await act(async () => { done(new Blob([new Uint8Array([0x89, 0x50, 0x4e])], { type: 'image/png' })); });
  await waitFor(() => expect(within(dialog()).getByRole('heading', { name: 'Mark up screenshot' })).toBeTruthy());
  expect(within(dialog()).getByRole('group', { name: 'Tool' })).toBeTruthy();
  expect(['Box', 'Pen', 'Crop'].map(name => within(dialog()).getByRole('button', { name }).getAttribute('aria-pressed'))).toEqual(['true', 'false', 'false']);
  expect(within(dialog()).getByRole('button', { name: 'Undo' }).hasAttribute('disabled')).toBe(true);
  await press('Cancel');
  expect([thumbnails(), message().value, sent('screenshots')]).toEqual([['Screenshot 1'], 'The edge is wrong.', '1 screenshot']);
  // The type has nothing to do with it: it goes as Idea too.
  await pressKind('Idea');
  expect(thumbnails()).toEqual(['Screenshot 1']);
  await press('Send');
  expect((send as ReturnType<typeof vi.fn>).mock.calls[0][0].screenshots).toEqual([{ type: 'image/png', data: 'iVBO' }]);
  drawn.mockRestore();
});

it('Take screenshot adds another each time, up to three with those added; one that cannot be taken is said', async () => {
  vi.stubGlobal('requestAnimationFrame', (next: FrameRequestCallback) => { next(0); return 0; });
  const drawn = drawable();
  show();
  await pick(png('a.png'));
  for (const expected of [['Screenshot 1', 'Screenshot 2'], ['Screenshot 1', 'Screenshot 2', 'Screenshot 3']]) {
    await press('Take screenshot');
    await waitFor(() => expect(within(dialog()).getByRole('heading', { name: 'Mark up screenshot' })).toBeTruthy());
    await press('Cancel');
    expect(thumbnails()).toEqual(expected);
  }
  expect([take().hasAttribute('disabled'), within(dialog()).getByRole('button', { name: 'Add screenshot' }).hasAttribute('disabled')]).toEqual([true, true]);
  expect(vi.mocked(takePageShot)).toHaveBeenCalledTimes(2);
  await press('Remove Screenshot 3');
  vi.mocked(takePageShot).mockReturnValueOnce(pageShot([], true));
  await press('Take screenshot');
  await waitFor(() => expect(note()).toBe('Couldn’t take a screenshot of this page.'));
  expect([thumbnails().length, aside(), take().hasAttribute('disabled')]).toEqual([2, [false, false], false]);
  drawn.mockRestore();
});

it('a screenshot pressed opens it to be marked up in the dialog; Cancel and Escape go back to the form, the report kept', async () => {
  const drawn = drawable();
  show({ request: BUG });
  await pick(png('a.png'));
  write('Look here.');
  await press('Mark up Screenshot 1');
  expect(within(dialog()).getByRole('heading', { name: 'Mark up screenshot' })).toBeTruthy();
  await press('Cancel');
  expect([message().value, thumbnails()]).toEqual(['Look here.', ['Screenshot 1']]);
  await press('Mark up Screenshot 1');
  fireEvent.keyDown(document.activeElement ?? dialog(), { key: 'Escape' });
  await waitFor(() => expect(dialog().querySelector('[data-feedback-form]')).toBeTruthy());
  expect([screen.getAllByRole('dialog').length, message().value]).toEqual([1, 'Look here.']);
  drawn.mockRestore();
});

it('offers nothing where the host sends no reports', () => {
  render(<ViewerHostContext.Provider value={testHost()}><FeedbackDialog open onOpenChange={() => {}} /></ViewerHostContext.Provider>);
  expect(screen.queryByRole('dialog')).toBeNull();
});
