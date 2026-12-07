import React from 'react';
import { act, cleanup, fireEvent, render, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import FlatPanel, { FLAT_PANEL_DEFAULT_WIDTH } from '../../../dist/renderers/kit/shell/FlatPanel.js';
import XbfParametersSection, { useXbfParameters } from '../../../dist/renderers/xbf/XbfParametersSection.js';
import { xbfPanelSections } from '../../../dist/renderers/xbf/XbfRenderer.js';
import QuickEdit from '../../../dist/renderers/kit/tools/quick-edit/QuickEdit.js';
import { ViewerHostContext } from '../../../dist/host/context.js';
import { testHost } from '../../../dist/host/testing/host.js';

// The Parameters tab of an engine document's panel: a model's declared numbers as the structure
// serves them, edited as drafts shown on screen as they move (a preview the engine builds for this page
// alone, nothing written), and carried to the agent by Quick Edit's Params chip.

Object.assign(globalThis, { React });
beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  Element.prototype.scrollIntoView ||= () => {};
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const ID = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
// The model's own two, ranged and not, one of another module's, and one its code computes.
const structureOf = ({ wall = 2, holes = 6 } = {}) => ({ parameters: [
  { name: 'wall', value: wall, kind: 'float', min: 1, max: 5, step: 0.5, unit: 'mm', writable: true, reason: null, source: '/work/bracket.py' },
  { name: 'holes', value: holes, kind: 'int', min: null, max: null, step: null, unit: null, writable: true, reason: null, source: '/work/bracket.py' },
  { name: 'pitch', value: 30, kind: 'float', min: null, max: null, step: null, unit: 'deg', writable: false, reason: 'shared', source: '/work/lib/spec.py' },
  { name: 'gap', value: 0.5, kind: 'float', min: 0, max: 1, step: null, unit: null, writable: false, reason: 'expression', source: '/work/bracket.py' },
] });
const modelDocument = (structure: object) => ({ source: { kind: 'xbf', doc: ID }, structure });
const resource = { kind: 'workspace-file', path: '/work/bracket.xbf' } as const;
const face = { resource, target: { kind: 'cad-selector', selectors: ['base/f:base.extrude1.2'] } } as const;

function Tab({ held, document, copied = null, drawn = null, onEdit = null, host: given = null }: { held: any, document: any, copied?: string[] | null, drawn?: (string | null)[] | null, onEdit?: (() => void) | null, host?: object | null }) {
  // The scene's side: what the tab hands it to draw, drawn at once (`useDocument`'s `preview`).
  const onPreview = React.useCallback((preview: { id: string } | null) => { drawn?.push(preview?.id ?? null); }, [drawn]);
  const parameters = useXbfParameters({ parameters: held, document, onPreview, onEdit });
  const host = React.useMemo(() => testHost({ clipboard: { writeText: async (text: string | Promise<string>) => { copied?.push(await text); },
    readText: async () => '', writeImage: async () => {} }, ...given }), [copied, given]);
  return <ViewerHostContext.Provider value={host}>
    <FlatPanel mode="docked" open onClose={() => {}} label="Model panel" searchLabel="Search the model"
      sections={<XbfParametersSection parameters={parameters} />} tab="parameters" onTabChange={() => {}} width={FLAT_PANEL_DEFAULT_WIDTH} maxWidth={480}
      onWidthChange={() => {}} focusSearch={0} />
    {copied ? <div data-slot="cad-file-view"><QuickEdit resource={resource} references={[face]} parameters={parameters.prompt} /></div> : null}
  </ViewerHostContext.Provider>;
}

const tab = () => document.querySelector<HTMLElement>('[data-flat-panel-section="parameters"]')!;
// Each parameter: its name, its control, the value it shows, and why it is off where it is its own reason (its hint).
const rows = () => [...tab().querySelectorAll<HTMLElement>('[data-parameter]')].map(row => [row.getAttribute('data-parameter'),
  row.getAttribute('data-parameter-control'), row.querySelector<HTMLInputElement>('input')?.value, row.getAttribute('aria-description')]);
// Which controls are off: a field disabled, a slider's root marked so.
const off = () => [...tab().querySelectorAll<HTMLElement>('[data-parameter]')].map(row => Boolean(row.querySelector('input:disabled, [data-slot="slider"][data-disabled]')));
// A document's parameters whose previews are asked and never answered: the tab's controls are live.
// What the live worker says of each parameter (whether a preview may set it, why not, its file): the document's rows.
const ROWS = structureOf().parameters.map(({ name, writable, reason, source }) => ({ name, writable, reason, source }));
const waiting = () => ({ rows: ROWS, preview: vi.fn(() => new Promise(() => {})) });
const valueField = (name: string) => within(tab()).getByLabelText(`${name} value`) as HTMLInputElement;
const reset = () => within(tab()).getByRole('button', { name: 'Reset' }) as HTMLButtonElement;
const status = () => tab().querySelector('[data-parameters-status]')!.textContent;
const statusReason = () => tab().querySelector('[data-parameters-status]')!.getAttribute('data-parameters-status-reason');
async function type(user: ReturnType<typeof userEvent.setup>, name: string, text: string) {
  await user.clear(valueField(name));
  await user.type(valueField(name), `${text}{Enter}`);
}

it('is a slider over a declared range, a number field without one, and one the code holds elsewhere is off, its hint saying why, under its file\'s name', async () => {
  const user = userEvent.setup({ pointerEventsCheck: 0 });
  render(<Tab held={waiting()} document={modelDocument(structureOf())} />);
  // One tab is a title, not a pill.
  expect([document.querySelector('[role=tablist]'), document.querySelector('[data-flat-panel-heading]')!.textContent]).toEqual([null, 'Params']);
  // From two files: the model's own first, with no heading, then the other file's under its path from the script's folder.
  expect(rows()).toEqual([
    ['wall', 'slider', '2.0', null],
    ['holes', 'number', '6', null],
    ['gap', 'slider', '0.50', 'Calculated in the code.'],
    ['pitch', 'number', '30°', 'Set in lib/spec.py.'],
  ]);
  const heading = tab().querySelector<HTMLElement>('[data-parameters-file]')!;
  expect([[...tab().querySelectorAll('[data-parameters-file]')].map(element => element.textContent),
    Boolean(heading.compareDocumentPosition(tab().querySelector('[data-parameter="pitch"]')!) & Node.DOCUMENT_POSITION_FOLLOWING),
    Boolean(heading.compareDocumentPosition(tab().querySelector('[data-parameter="gap"]')!) & Node.DOCUMENT_POSITION_PRECEDING)]).toEqual([['lib/spec.py'], true, true]);
  // Shown short, from the script's folder; the file whole on hover.
  expect([heading.dataset.parametersFile, heading.title]).toEqual(['/work/lib/spec.py', '/work/lib/spec.py']);
  expect(off()).toEqual([false, false, true, true]);
  // No line of text says it: the off control's hint does, on hover.
  expect(tab().querySelector('[role=alert]')).toBeNull();
  await user.hover(tab().querySelector('[data-parameter="pitch"]')!);
  expect((await within(document.body).findByRole('tooltip')).textContent).toContain('Set in lib/spec.py.');
  // The slider spans the declared range, by the declared step; nothing is drafted, so nothing is to reset.
  const thumb = within(tab()).getByRole('slider', { name: 'wall' });
  expect([thumb.getAttribute('aria-valuemin'), thumb.getAttribute('aria-valuemax'), thumb.getAttribute('aria-valuenow')]).toEqual(['1', '5', '2']);
  expect([reset().disabled, status()]).toEqual([true, '']);
  // No Save: Reset is the tab's last row, under the list, in its foot (kept at the panel's bottom edge as a long list scrolls).
  expect(within(tab()).queryByRole('button', { name: 'Save' })).toBeNull();
  const foot = tab().querySelector<HTMLElement>('[data-parameters-foot]')!;
  const last = [...tab().querySelectorAll('[data-parameter]')].at(-1)!;
  expect([foot.contains(reset()), Boolean(last.compareDocumentPosition(foot) & Node.DOCUMENT_POSITION_FOLLOWING), foot.classList.contains('sticky')]).toEqual([true, true, true]);
});

it('the tab is there only while a live worker holds the model: none with no worker, and it goes when a preview finds the worker gone', async () => {
  const counted = (held: any, document: any) => {
    const seen: number[] = [];
    function Probe({ held: given, document: shown }: { held: any, document: any }) {
      const parameters = useXbfParameters({ parameters: given, document: shown });
      seen.push(parameters.parameters.length);
      return null;
    }
    return { seen, Probe, element: <Probe held={held} document={document} /> };
  };
  // No worker holds the script's run (an `.xbf` opened as a file, a model whose worker went, a page with no engine):
  // the document's read carries no `parameters`, so there are none, and no tab, whatever the file records.
  const none = counted(null, modelDocument(structureOf()));
  render(none.element);
  expect([none.seen.at(-1), xbfPanelSections({ parts: 1, posable: false, parameters: none.seen.at(-1)! })]).toEqual([0, ['model']]);
  cleanup();
  // A worker found: the rows it says, and the tab.
  const { held, pending, answer } = previewClient();
  const { rerender } = render(<Tab held={held} document={modelDocument(structureOf())} />);
  expect(rows().map(row => row[0])).toEqual(['wall', 'holes', 'gap', 'pitch']);
  // A preview that finds the worker gone (`no_worker`): the tab goes, with its drafts, until the document is read again
  // with a worker's rows.
  moveWall(1);
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer(Object.assign(new Error('no worker holds bracket'), { code: 'no_worker', hint: 'run the script' }));
  await waitFor(() => expect(document.querySelectorAll('[data-parameter]')).toHaveLength(0));
  rerender(<Tab held={{ ...held }} document={modelDocument(structureOf())} />);
  await waitFor(() => expect(document.querySelectorAll('[data-parameter]')).toHaveLength(4));
  expect(valueField('wall').value).toBe('2.0');
});

it('edits are drafts, each a whole number for an integer, a value typed back to the document\'s no draft; Reset drops them', async () => {
  const user = userEvent.setup({ pointerEventsCheck: 0 });
  render(<Tab held={waiting()} document={modelDocument(structureOf())} />);
  fireEvent.keyDown(within(tab()).getByRole('slider', { name: 'wall' }), { key: 'ArrowRight' });
  expect([valueField('wall').value, status(), reset().disabled]).toEqual(['2.5', '', false]);
  await user.click(reset());
  expect([valueField('wall').value, status(), reset().disabled]).toEqual(['2.0', '', true]);
  await type(user, 'holes', '7.6');
  await type(user, 'wall', '3');
  await type(user, 'wall', '2');
  await type(user, 'wall', '3.5');
  expect([valueField('holes').value, valueField('wall').value, status(), reset().disabled]).toEqual(['8', '3.5', '', false]);
  await user.click(reset());
  expect([valueField('holes').value, valueField('wall').value, reset().disabled]).toEqual(['6', '2.0', true]);
});

it('the Model tab is first wherever there is a part: a part file\'s one row, then its Params and Joints', () => {
  // A part file: its one row, then Parameters, then Position, as an assembly's.
  expect(xbfPanelSections({ parts: 1, posable: false, parameters: 2 })).toEqual(['model', 'parameters']);
  expect(xbfPanelSections({ parts: 1, posable: false, parameters: 0 })).toEqual(['model']);
  expect(xbfPanelSections({ parts: 1, posable: true, parameters: 1 })).toEqual(['model', 'parameters', 'position']);
  expect(xbfPanelSections({ parts: 3, posable: true, parameters: 1 })).toEqual(['model', 'parameters', 'position']);
  expect(xbfPanelSections({ parts: 3, posable: false, parameters: 0 })).toEqual(['model']);
  // Nothing in the tree, nothing recorded: no panel.
  expect(xbfPanelSections({ parts: 0, posable: false, parameters: 0 })).toEqual([]);
});

// A document's parameters whose previews the test answers (`answer`), each request the values it was for.
function previewClient() {
  const pending: { values: Record<string, number>, resolve: (value: unknown) => void, reject: (error: unknown) => void }[] = [];
  const preview = vi.fn((values: Record<string, number>) =>
    new Promise((resolve, reject) => { pending.push({ values, resolve, reject }); }));
  const answer = async (outcome?: unknown) => {
    const next = pending.shift()!;
    await act(async () => {
      if (outcome instanceof Error) next.reject(outcome);
      else next.resolve(outcome ?? (Object.keys(next.values).length
        ? { document: { id: `${ID}~preview-${JSON.stringify(next.values)}`, version: 'p', read: async () => new Uint8Array() } }
        : { document: null }));
    });
    return next;
  };
  return { preview, held: { rows: ROWS, preview }, pending, answer };
}
const moveWall = (times: number, key = 'ArrowRight') => {
  for (let at = 0; at < times; at += 1) fireEvent.keyDown(within(tab()).getByRole('slider', { name: 'wall' }), { key });
};

it('a slider moved shows the model at its values as fast as they build, one request out, the newest next, nothing written', async () => {
  const drawn: (string | null)[] = [];
  const { preview: preview, held, pending, answer } = previewClient();
  render(<Tab held={held} document={modelDocument(structureOf())} drawn={drawn} />);
  moveWall(1);
  await waitFor(() => expect(preview).toHaveBeenCalledTimes(1));
  // Moved on while it builds: nothing more goes out until it is answered, then the newest values at once.
  moveWall(3);
  expect(preview).toHaveBeenCalledTimes(1);
  const first = await answer();
  expect(first.values).toEqual({ wall: 2.5 });
  expect(drawn).toEqual([`${ID}~preview-{"wall":2.5}`]);
  await waitFor(() => expect(preview).toHaveBeenCalledTimes(2));
  expect(pending[0].values).toEqual({ wall: 4 });
  await answer();
  expect(drawn).toEqual([`${ID}~preview-{"wall":2.5}`, `${ID}~preview-{"wall":4}`]);
  // The model on screen is the drafts': Reset is on, and no count says so.
  expect([status(), reset().disabled]).toEqual(['', false]);
  expect(preview).toHaveBeenCalledTimes(2);
});

it('Reset draws the document again at once and lets the preview go; a version that holds the drafts lets it go too', async () => {
  const user = userEvent.setup({ pointerEventsCheck: 0 });
  const drawn: (string | null)[] = [];
  const { preview: preview, held, pending, answer } = previewClient();
  const { rerender } = render(<Tab held={held} document={modelDocument(structureOf())} drawn={drawn} />);
  moveWall(2);
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer();
  await waitFor(() => expect(pending).toHaveLength(1)); // the newest values, once that was answered
  await answer();
  await user.click(reset());
  expect([drawn.at(-1), valueField('wall').value, status()]).toEqual([null, '2.0', '']);
  await waitFor(() => expect(pending).toHaveLength(1));
  expect(pending[0].values).toEqual({}); // the engine told it may let it go
  await answer();
  // Edited again: the preview stays on screen until the version that holds the values (the agent's run) arrives,
  // then the document is drawn, the preview let go, the draft gone.
  await type(user, 'wall', '3');
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer();
  expect(drawn.at(-1)).toBe(`${ID}~preview-{"wall":3}`);
  rerender(<Tab held={held} document={modelDocument(structureOf({ wall: 3 }))} drawn={drawn} />);
  await waitFor(() => expect(drawn.at(-1)).toBeNull());
  expect([valueField('wall').value, status(), reset().disabled]).toEqual(['3.0', '', true]);
});

it('a preview refused says why in the foot and keeps the last one that built; a busy model is asked again; a changed script says so and takes nothing back', async () => {
  const drawn: (string | null)[] = [];
  const { preview: preview, held, pending, answer } = previewClient();
  const { rerender } = render(<Tab held={held} document={modelDocument(structureOf())} drawn={drawn} />);
  moveWall(1);
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer();
  moveWall(4);
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer(Object.assign(new Error('bracket does not build at these values: ValueError: too thick'),
    { code: 'build_failed', hint: 'try other values' }));
  // The foot's one short line says why, never the engine's message, and the view keeps the last values that built.
  expect([status(), statusReason()]).toEqual(['These values don’t build.', 'build_failed']);
  expect(tab().querySelector('[role=alert]')).toBeNull();
  expect(drawn).toEqual([`${ID}~preview-{"wall":2.5}`]);
  // A build of the script under way: asked again, said nothing (an edit clears the last refusal).
  moveWall(1, 'ArrowLeft');
  expect(status()).toBe('');
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer(Object.assign(new Error('/work/bracket.py is building now'), { code: 'busy', hint: '' }));
  expect(status()).toBe('');
  await waitFor(() => expect(pending).toHaveLength(1), { timeout: 2000 });
  expect(pending[0].values).toEqual({ wall: 4 });
  await answer();
  expect(drawn.at(-1)).toBe(`${ID}~preview-{"wall":4}`);
  // Moved back to the document's own value: drawn at once, the engine told after (once the first value the
  // slider passed is answered).
  moveWall(4, 'ArrowLeft');
  await waitFor(() => expect(drawn.at(-1)).toBeNull());
  expect(status()).toBe('');
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer();
  await waitFor(() => expect(pending).toHaveLength(1));
  expect(pending[0].values).toEqual({});
  await answer();
  // The script changed by hand since it ran: the preview refused says so in the foot, and nothing snaps back or
  // locks: the slider stays where it was dragged, every control live, the view keeps what it drew.
  moveWall(2);
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer(Object.assign(new Error('/work/bracket.py changed since its last run'), { code: 'script_changed', hint: 'run the script first' }));
  await waitFor(() => expect(status()).toBe('Script changed. Run it again.'));
  expect([valueField('wall').value, off(), drawn.at(-1), pending.length]).toEqual(['3.0', [false, false, true, true], null, 0]);
  // Moved again: the slider follows, and nothing more is asked until the script runs again.
  const asked = preview.mock.calls.length;
  moveWall(1);
  expect([valueField('wall').value, status(), preview.mock.calls.length]).toEqual(['3.5', 'Script changed. Run it again.', asked]);
  // Its next version: the drafts on screen are asked for again.
  rerender(<Tab held={held} document={modelDocument(structureOf())} drawn={drawn} />);
  await waitFor(() => expect(pending).toHaveLength(1));
  expect([pending[0].values, status()]).toEqual([{ wall: 3.5 }, '']);
  // A code this page does not know, and a value out of range: each its own short line.
  await answer(Object.assign(new Error('the script is locked'), { code: 'locked', hint: 'try again' }));
  await waitFor(() => expect(status()).toBe('Couldn’t show these values.'));
  moveWall(1);
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer(Object.assign(new Error('wall takes 1 to 5'), { code: 'out_of_range', hint: '' }));
  await waitFor(() => expect(status()).toBe('A value is out of range.'));
});

it('values chosen are Quick Edit\'s Params chip and its line of the prompt: copied, it stays; sent, it goes until they change; its X puts them back', async () => {
  const user = userEvent.setup({ pointerEventsCheck: 0 });
  const copied: string[] = [];
  const sent: any[] = [];
  const send = async (context: any) => { sent.push(context); return { status: 'sent' as const, partIds: [] }; };
  const destination = { kind: 'clipboard', available: true };
  const host = { promptContext: { getSnapshot: () => destination, subscribe: () => () => {}, deliver: send, send } };
  const { preview: preview, held, pending, answer } = previewClient();
  render(<Tab held={held} document={modelDocument(structureOf())} copied={copied} host={host} />);
  const chip = () => document.querySelector('[data-quick-edit-box] [data-quick-edit-parameters]');
  expect(chip()).toBeNull();
  await type(user, 'wall', '3.5');
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer();
  // The chip, its name the tab's; Copy Prompt carries the values' line, every time, and the chip stays.
  await waitFor(() => expect(chip()).not.toBeNull());
  expect(document.querySelector('[data-quick-edit-context]')!.textContent).toContain('Params');
  const copy = async (count: number) => {
    fireEvent.click(document.querySelector<HTMLElement>('[data-quick-edit-action="copy"]')!);
    await waitFor(() => expect(copied).toHaveLength(count));
  };
  await copy(1);
  await copy(2);
  const line = 'Parameters chosen in the viewer: wall 2 -> 3.5 (/work/bracket.py); set these values in the code and run the script again';
  expect([copied[0].includes(line), copied[1].includes(line), chip() !== null]).toEqual([true, true, true]);
  // Sent with a note: the line goes in it, after what was written, and the chip goes; the preview stays.
  const note = document.querySelector<HTMLElement>('[data-quick-edit-note]')!;
  note.textContent = 'Thicker.';
  fireEvent.input(note);
  fireEvent.click(document.querySelector<HTMLElement>('[data-quick-edit-action="send"]')!);
  await waitFor(() => expect(sent).toHaveLength(1));
  await waitFor(() => expect(chip()).toBeNull());
  expect(valueField('wall').value).toBe('3.5');
  // Changed again: the chip is back, with the new values; its X puts every value back, as Reset does.
  await type(user, 'wall', '4');
  await waitFor(() => expect(chip()).not.toBeNull());
  await copy(3);
  expect(copied[2]).toContain('wall 2 -> 4 (/work/bracket.py)');
  fireEvent.click(within(document.querySelector<HTMLElement>('[data-quick-edit-context]')!).getByRole('button', { name: 'Remove Params' }));
  await waitFor(() => expect(chip()).toBeNull());
  expect([valueField('wall').value, reset().disabled]).toEqual(['2.0', true]);
});

// ---- the cadence: a fast model follows the slider, a slow one is sent the value the person comes to -----------
// Time is the test's (fake timers, the clock the hook measures a preview by included): a request answered after
// `advance(ms)` took that long.
const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const useClock = () => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date', 'performance'] });
// A pointer on the wall slider (1 to 5 over a 100px track): down, moves and up at a value, as Radix reads them.
function wallPointer() {
  const root = tab().querySelector<HTMLElement>('[data-parameter="wall"] [data-slider-field-track]')!;
  root.getBoundingClientRect = () => ({ left: 0, right: 100, width: 100, top: 0, bottom: 12, height: 12, x: 0, y: 0, toJSON() {} }) as DOMRect;
  const at = (value: number) => ({ pointerId: 1, button: 0, clientX: ((value - 1) / 4) * 100, clientY: 6 });
  return {
    down: (value: number) => fireEvent.pointerDown(root, at(value)),
    move: (value: number) => fireEvent.pointerMove(root, at(value)),
    up: (value: number) => fireEvent.pointerUp(root, at(value)),
  };
}
// A value typed and committed (Enter), as the field takes it.
const typeIn = (name: string, text: string) => {
  fireEvent.change(valueField(name), { target: { value: text } });
  fireEvent.keyDown(valueField(name), { key: 'Enter' });
};
// Nothing says a preview builds: the foot's status never reads "Building", and no row carries a note.
const building = () => /Building/.test(tab().textContent ?? '') ? tab().textContent : null;
const thumb = () => within(tab()).getByRole('slider', { name: 'wall' });
// A slow model: its first preview (a keyboard step, sent at once while nothing is measured) answered in `ms`.
async function measured(preview: any, answer: (outcome?: unknown) => Promise<unknown>, ms = 800) {
  moveWall(1);
  await advance(0);
  expect(preview).toHaveBeenCalledTimes(1);
  await advance(ms);
  await answer();
}

describe('the preview cadence', () => {
  beforeEach(() => {
    useClock();
    Object.assign(Element.prototype, {
      setPointerCapture(this: any, id: number) { this.captured = id; },
      hasPointerCapture(this: any, id: number) { return this.captured === id; },
      releasePointerCapture(this: any) { delete this.captured; },
    });
  });
  afterEach(() => { vi.useRealTimers(); });

  it('a fast model streams while a slider is dragged: the newest values go as each answer arrives', async () => {
    const { preview: preview, held, pending, answer } = previewClient();
    render(<Tab held={held} document={modelDocument(structureOf())} />);
    const pointer = wallPointer();
    pointer.down(2.5);
    await advance(0);
    expect(pending.map(request => request.values)).toEqual([{ wall: 2.5 }]);
    pointer.move(3);
    pointer.move(3.5);
    await advance(60);
    await answer(); // 60 ms: fast
    await advance(0);
    // Still held down: the newest value went at once.
    expect(pending.map(request => request.values)).toEqual([{ wall: 3.5 }]);
    pointer.move(4);
    await advance(60);
    await answer();
    await advance(0);
    expect(pending.map(request => request.values)).toEqual([{ wall: 4 }]);
    pointer.up(4);
    await advance(60);
    await answer();
    await advance(1000);
    expect(preview.mock.calls.map(call => call[0])).toEqual([{ wall: 2.5 }, { wall: 3.5 }, { wall: 4 }]);
  });

  it('a slow model is sent nothing mid-drag: once on release, once on a 300 ms rest, once on a typed value', async () => {
    const { preview: preview, held, pending, answer } = previewClient();
    render(<Tab held={held} document={modelDocument(structureOf())} />);
    await measured(preview, answer); // 800 ms: slow
    const sent = () => preview.mock.calls.slice(1).map(call => call[0]);
    const pointer = wallPointer();
    // A drag: every move under the rest, nothing sent while it moves; the value let go is sent, once.
    pointer.down(3);
    for (const value of [3.5, 4, 4.5, 4, 3.5]) { await advance(100); pointer.move(value); }
    await advance(100);
    expect(sent()).toEqual([]);
    expect([thumb().getAttribute('aria-valuenow'), valueField('wall').value]).toEqual(['3.5', '3.5']);
    pointer.up(3.5);
    await advance(0);
    expect(sent()).toEqual([{ wall: 3.5 }]);
    await advance(800);
    await answer();
    await advance(1000);
    expect(sent()).toEqual([{ wall: 3.5 }]);
    // Held still mid-drag for 300 ms: the value it rests on is sent, once, the pointer still down.
    pointer.down(4);
    await advance(100);
    pointer.move(4.5);
    await advance(299);
    expect(sent()).toEqual([{ wall: 3.5 }]);
    await advance(1);
    expect(sent()).toEqual([{ wall: 3.5 }, { wall: 4.5 }]);
    await advance(800);
    await answer();
    pointer.up(4.5); // let go where it rested: that value is drawn already, nothing more is sent
    await advance(1000);
    expect(sent()).toEqual([{ wall: 3.5 }, { wall: 4.5 }]);
    // A value typed: sent at once.
    typeIn('wall', '2');
    await advance(0);
    expect(sent()).toEqual([{ wall: 3.5 }, { wall: 4.5 }, {}]);
    await answer();
    typeIn('wall', '3');
    await advance(0);
    expect(sent()).toEqual([{ wall: 3.5 }, { wall: 4.5 }, {}, { wall: 3 }]);
    expect(pending).toHaveLength(1);
  });

  it('says nothing of a building preview, in the foot or on a row, and the slider stays live', async () => {
    const { preview: preview, held, pending, answer } = previewClient();
    render(<Tab held={held} document={modelDocument(structureOf())} />);
    moveWall(1);
    await advance(400);
    expect(pending).toHaveLength(1);
    expect([building(), tab().querySelector('[data-parameters-status]')?.textContent]).toEqual([null, '']);
    moveWall(2);
    expect([thumb().hasAttribute('data-disabled'), thumb().getAttribute('aria-valuenow')]).toEqual([false, '3.5']);
    await advance(400);
    await answer();
    await advance(0);
    expect(building()).toBeNull();
  });
});

// A parameter edit lets go of what holds the model (the view's motion: `onEdit`) as it is made, before any preview is
// asked for: a preview the engine refuses leaves no clip in charge, and the Joints tab nothing locked.
it('every edit tells the view first, so a motion holding the model is let go of whether or not its preview builds', async () => {
  const { preview: preview, held, pending, answer } = previewClient();
  const onEdit = vi.fn();
  render(<Tab held={held} document={modelDocument(structureOf())} onEdit={onEdit} />);
  moveWall(4);
  expect(onEdit).toHaveBeenCalled();
  const edits = onEdit.mock.calls.length;
  await waitFor(() => expect(pending).toHaveLength(1));
  await answer(Object.assign(new Error('bracket does not build at these values'), { code: 'build_failed', hint: '' }));
  // Refused, and the next edit is told as well.
  moveWall(1, 'ArrowLeft');
  expect(onEdit.mock.calls.length).toBeGreaterThan(edits);
});

// The Params tab's "changed" dot: on exactly while its Reset is (a draft off the document), from the same state.
it("the Params tab's dot is on exactly while its Reset is", async () => {
  const user = userEvent.setup({ pointerEventsCheck: 0 });
  render(<Tab held={waiting()} document={modelDocument(structureOf())} />);
  const heading = () => document.querySelector<HTMLElement>('[data-flat-panel-heading]')!;
  const state = () => [!reset().disabled, heading().hasAttribute('data-changed'), Boolean(heading().querySelector('[data-tool-changed]'))];
  expect(state()).toEqual([false, false, false]);
  fireEvent.keyDown(within(tab()).getByRole('slider', { name: 'wall' }), { key: 'ArrowRight' });
  expect([...state(), heading().getAttribute('aria-label')]).toEqual([true, true, true, 'Params, changed']);
  await user.click(reset());
  expect(state()).toEqual([false, false, false]);
});
